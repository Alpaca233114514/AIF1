// TurboJudge: Unified CPython C++17 native engine (_turbojudge).
#define PY_SSIZE_T_CLEAN
#include "turbo_common.hpp"
#include "turbo_wire.hpp"
#include "turbo_phys.hpp"
#include "turbo_step.hpp"
#include "turbo_stewards.hpp"
#include "turbo_pit.hpp"
#include <atomic>
#include <condition_variable>
#include <mutex>
#include <thread>

namespace {
using namespace turbo;

static const char* CAPSULE_NAME = "turbo.Session";

// Lightweight persistent C++ worker pool for safe multi-threaded bot dispatch (opt-in threads > 1).
// Serialize seats that share an answer function, including static reply buffers.
struct BotPool {
    struct Task {
        const char* (*fn)(void*, const char*);
        void* ptr;
        const char* wire;
        char reply_buf[256];
        string reply_overflow;
        bool has_reply;
        int seat;

        inline void invoke() {
            const char* r = fn(ptr, wire);
            if (!r) {
                reply_buf[0] = '\0';
                reply_overflow.clear();
                has_reply = false;
                return;
            }
            const size_t n = std::strlen(r);
            if (n < sizeof(reply_buf)) {
                std::memcpy(reply_buf, r, n + 1);
                reply_overflow.clear();
            } else {
                reply_overflow.assign(r, n);
            }
            has_reply = true;
        }
        inline const char* reply_cstr() const {
            if (!has_reply) return nullptr;
            return reply_overflow.empty() ? reply_buf : reply_overflow.c_str();
        }
    };
    struct Group {
        uintptr_t fn_key;
        int indices[MAX_CARS];
        int count;
    };
    std::vector<std::thread> workers;
    std::mutex mu;
    std::condition_variable cv_start, cv_done;
    Task* tasks = nullptr;
    Group* groups = nullptr;
    int epoch_groups = 0;
    int epoch_workers = 0;
    std::atomic<int> ready_groups{0};
    std::atomic<int> next_group{0};
    std::atomic<bool> aborted{false};
    std::atomic<int> active_workers{0};
    uint64_t gen = 0;
    bool stop = false;

    inline void drain_available(int my_lim) {
        for (;;) {
            const int g = next_group.fetch_add(1, std::memory_order_acq_rel);
            if (g >= my_lim) break;
            // Spin-wait until main thread publishes group g
            while (ready_groups.load(std::memory_order_acquire) <= g) {
                if (aborted.load(std::memory_order_acquire) &&
                    ready_groups.load(std::memory_order_acquire) <= g) {
                    return;
                }
#if defined(__x86_64__) || defined(_M_X64)
                __builtin_ia32_pause();
#else
                std::this_thread::yield();
#endif
            }
            const Group& grp = groups[g];
            for (int k = 0; k < grp.count; ++k) {
                tasks[grp.indices[k]].invoke();
            }
        }
    }

    void ensure(int n_workers) {
        if (n_workers < 1) n_workers = 1;
        if (n_workers > 8) n_workers = 8;
        if (int(workers.size()) >= n_workers) return;
        std::lock_guard<std::mutex> lk(mu);
        if (stop) return;
        const uint64_t init_gen = gen;
        while (int(workers.size()) < n_workers) {
            const int slot = int(workers.size());
            workers.emplace_back([this, init_gen, slot]() {
                uint64_t my_gen = init_gen;
                for (;;) {
                    int my_lim = 0;
                    {
                        std::unique_lock<std::mutex> lk2(mu);
                        cv_start.wait(lk2, [&]() { return stop || gen != my_gen; });
                        if (stop) return;
                        my_gen = gen;
                        // Idle workers may skip epochs. Only counted slots participate.
                        if (slot >= epoch_workers) continue;
                        my_lim = epoch_groups;
                    }
                    drain_available(my_lim);
                    if (active_workers.fetch_sub(1, std::memory_order_acq_rel) == 1) {
                        std::lock_guard<std::mutex> lk3(mu);
                        cv_done.notify_one();
                    }
                }
            });
        }
    }

    void begin_stream(Task* t_arr, Group* g_arr, int ng, int n_threads) {
        ensure(std::min(n_threads, ng) - 1);
        {
            std::lock_guard<std::mutex> lk(mu);
            tasks = t_arr;
            groups = g_arr;
            epoch_groups = ng;
            ready_groups.store(0, std::memory_order_release);
            next_group.store(0, std::memory_order_release);
            aborted.store(false, std::memory_order_release);
            // The producer drains groups too. A prior, larger batch must not
            // increase this batch's requested concurrency.
            epoch_workers = std::min(int(workers.size()), std::min(n_threads, ng) - 1);
            active_workers.store(epoch_workers, std::memory_order_release);
            ++gen;
        }
        cv_start.notify_all();
    }

    inline void publish_group(int count_ready) {
        ready_groups.store(count_ready, std::memory_order_release);
    }

    void finish_stream() {
        drain_available(epoch_groups);
        for (int sp = 0; sp < 400 && active_workers.load(std::memory_order_acquire) > 0; ++sp) {
#if defined(__x86_64__) || defined(_M_X64)
            __builtin_ia32_pause();
#else
            std::this_thread::yield();
#endif
        }
        if (active_workers.load(std::memory_order_acquire) > 0) {
            std::unique_lock<std::mutex> lk(mu);
            cv_done.wait(lk, [&]() { return active_workers.load(std::memory_order_acquire) == 0; });
        }
    }

    void abort_stream(int published_count, int /*orig_ng*/) {
        ready_groups.store(published_count, std::memory_order_release);
        aborted.store(true, std::memory_order_release);
        finish_stream();
    }

    void shutdown() {
        std::vector<std::thread> to_join;
        {
            std::lock_guard<std::mutex> lk(mu);
            stop = true;
            ++gen;
            to_join.swap(workers);
        }
        cv_start.notify_all();
        for (auto& w : to_join) if (w.joinable()) w.join();
    }

    ~BotPool() {
        // Never join() inside Windows DllMain(DLL_PROCESS_DETACH) to prevent loader-lock deadlock;
        // normal interpreter exit joins cleanly via Py_AtExit(shutdown_bot_pool) beforehand.
        for (auto& w : workers) if (w.joinable()) w.detach();
    }
};

static BotPool g_bot_pool;

static void shutdown_bot_pool() {
    g_bot_pool.shutdown();
}

static void capsule_destructor(PyObject* cap) {
    auto* s = static_cast<TurboSession*>(PyCapsule_GetPointer(cap, CAPSULE_NAME));
    if (s) {
        delete s->stewards;
        delete s->pit_track;
        delete s;
    }
}

// Fast C++-to-C++ sync of StewardsEngine -> TurboWire tick cache (zero Python deque/Pose/dict reads)
static inline void sync_wire_from_cpp_stewards(TurboSession& S) {
    const StewardsEngine& E = *S.stewards;
    const int n = S.n_cars;
    if (S.has_blue_pairs) {
        for (int i = 0; i < n; ++i) {
            S.cached_blue_mask[i] = E.bp_mask[i];
            S.cached_blue_pass[i] = E.bp_passable[i];
        }
    }
    if (S.has_space) {
        S.has_hist2 = (E.hist_len >= 2);
        if (S.has_hist2) {
            for (int slot = 0; slot < 2; ++slot) {
                const PoseC* src = E.hist[E.hist_len - 2 + slot];
                for (int i = 0; i < n; ++i) {
                    S.hist[slot][i] = {src[i].s, src[i].x, src[i].length, src[i].present};
                }
            }
        }
        for (int a = 0; a < n; ++a) {
            for (int b = 0; b < n; ++b) S.prio_winner[a][b] = -1;
        }
        for (int lo = 0; lo < n; ++lo) {
            for (int hi = lo + 1; hi < n; ++hi) {
                if (E.priority[lo][hi].active) {
                    S.prio_winner[lo][hi] = S.prio_winner[hi][lo] = E.priority[lo][hi].challenger;
                }
            }
        }
        uint32_t dm = 0;
        for (int i = 0; i < n; ++i) {
            if (E.defended[i].active) dm |= (1u << i);
        }
        S.defended_mask = dm;
    }
}

static bool copy_str(PyObject* obj, string& out) {
    string_view sv;
    if (!ascii_view(obj, sv)) return false;
    out.assign(sv.data(), sv.size());
    return true;
}

static PyObject* py_create_session(PyObject*, PyObject* args) {
    PyObject *cfg_dict, *rows_w_list, *rows_k_list, *rows_b_list;
    PyObject *cp_list, *box_json_list, *ers_lines_list;
    Py_buffer in_buf, bd_buf, out_buf, rules_buf;
    if (!PyArg_ParseTuple(
            args, "OOOOOOOy*y*y*y*",
            &cfg_dict, &rows_w_list, &rows_k_list, &rows_b_list,
            &cp_list, &box_json_list, &ers_lines_list,
            &in_buf, &bd_buf, &out_buf, &rules_buf)) {
        return nullptr;
    }

    auto* S = new TurboSession();
    auto cleanup = [&]() {
        PyBuffer_Release(&in_buf);
        PyBuffer_Release(&bd_buf);
        PyBuffer_Release(&out_buf);
        PyBuffer_Release(&rules_buf);
    };

    auto get_i = [&](const char* k, int def = 0) {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return (v && v != Py_None) ? int(PyLong_AsLongLong(v)) : def;
    };
    auto get_d = [&](const char* k, double def = 0.0) {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return (v && v != Py_None) ? PyFloat_AsDouble(v) : def;
    };
    auto get_b = [&](const char* k, bool def = false) {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return v ? (PyObject_IsTrue(v) > 0) : def;
    };
    auto get_s = [&](const char* k, string& dst) -> bool {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return v && copy_str(v, dst);
    };

    S->n_cars = get_i("n_cars");
    S->n_rows = int(PyList_GET_SIZE(rows_w_list));
    S->n_cp = int(PyList_GET_SIZE(cp_list));
    if (S->n_cars <= 0 || S->n_cars > MAX_CARS) {
        cleanup(); delete S;
        PyErr_SetString(PyExc_ValueError, "unsupported n_cars");
        return nullptr;
    }
    if (size_t(in_buf.len) < size_t(S->n_cars) * sizeof(Input) ||
        size_t(bd_buf.len) < size_t(S->n_cars) * sizeof(Body) ||
        size_t(out_buf.len) < size_t(S->n_cars) * sizeof(Output) ||
        size_t(rules_buf.len) < sizeof(Rules)) {
        cleanup(); delete S;
        PyErr_SetString(PyExc_ValueError, "native buffer too small");
        return nullptr;
    }
    S->in_ptr = static_cast<const Input*>(in_buf.buf);
    S->bd_ptr = static_cast<const Body*>(bd_buf.buf);
    S->out_ptr = static_cast<const Output*>(out_buf.buf);
    S->rules_ptr = static_cast<const Rules*>(rules_buf.buf);
    S->has_water_cells = (S->rules_ptr->cells_per_m != 0.0);
    cleanup();

    S->length = get_d("length");
    S->ds = get_d("ds", 2.0);
    S->entry = get_d("entry");
    S->exit_m = get_d("exit");
    S->side = get_d("side", -1.0);
    S->exit_side = get_d("exit_side", -1.0);
    S->cap = get_d("cap", 22.22);
    S->transit = get_d("transit", 22.22);
    S->commit_m = get_d("commit", 60.0);
    S->deadline_pit = get_d("deadline_pit", 60.0);
    S->solid = get_d("solid");
    S->entry_inner = get_d("entry_inner");
    S->space_extent = get_d("space_extent");

    S->is_weather = get_b("is_weather");
    S->is_q = get_b("is_q");
    S->has_ers = get_b("has_ers");
    S->is_ers_v1 = get_b("is_ers_v1");
    S->has_space = get_b("has_space");
    S->has_blue_pairs = get_b("has_blue_pairs");
    S->has_penalties = get_b("has_penalties", true);
    S->service_review = get_b("service_review");
    S->optional_stop = get_b("optional_stop");
    S->race_safety = get_b("race_safety");
    S->geometric_progress = get_b("geometric_progress", true);
    S->balanced = get_b("balanced", true);
    S->q_attempts = get_i("q_attempts", 2);
    S->q_cut = get_i("q_cut", 0);
    S->q_deadline = get_i("q_deadline", 4800);

    bool ok = true;
    ok &= get_s("q_stage", S->q_stage);
    ok &= get_s("cap_json", S->cap_json);
    ok &= get_s("transit_json", S->transit_json);
    ok &= get_s("entry_inner_json", S->entry_inner_json);
    ok &= get_s("energy_cap_json", S->energy_cap_json);
    ok &= get_s("seg_pre_turn", S->seg_pre_turn);
    ok &= get_s("seg_after_seat", S->seg_after_seat);
    ok &= get_s("seg_after_control", S->seg_after_control);
    ok &= get_s("seg_after_car", S->seg_after_car);
    ok &= get_s("seg_after_k", S->seg_after_k);
    ok &= get_s("seg_after_preview", S->seg_after_preview);
    ok &= get_s("seg_mode_pre_lap", S->seg_mode_pre_lap);
    ok &= get_s("seg_after_lap", S->seg_after_lap);
    ok &= get_s("seg_driving_tail", S->seg_driving_tail);
    get_s("static_green_control_json", S->static_green_control_json);
    if (!ok) {
        delete S;
        PyErr_SetString(PyExc_ValueError, "missing ASCII config string");
        return nullptr;
    }

    S->rows_w.resize(S->n_rows);
    S->rows_k_json.resize(S->n_rows);
    S->rows_prev_item.resize(S->n_rows);
    S->preview_cache.resize(S->n_rows);
    for (int i = 0; i < S->n_rows; ++i) {
        S->rows_w[i] = PyFloat_AsDouble(PyList_GET_ITEM(rows_w_list, i));
        copy_str(PyList_GET_ITEM(rows_k_list, i), S->rows_k_json[i]);
        copy_str(PyList_GET_ITEM(rows_b_list, i), S->rows_prev_item[i]);
    }

    S->cps.resize(S->n_cp);
    for (int i = 0; i < S->n_cp; ++i) {
        PyObject* tup = PyList_GET_ITEM(cp_list, i);
        S->cps[i].s = PyFloat_AsDouble(PyTuple_GET_ITEM(tup, 0));
        copy_str(PyTuple_GET_ITEM(tup, 1), S->cps[i].pre);
        copy_str(PyTuple_GET_ITEM(tup, 2), S->cps[i].post);
    }

    S->box_json.resize(S->n_cars);
    for (int i = 0; i < S->n_cars; ++i) {
        copy_str(PyList_GET_ITEM(box_json_list, i), S->box_json[i]);
    }

    Py_ssize_t nel = PyList_GET_SIZE(ers_lines_list);
    S->ers_lines.resize(nel);
    for (Py_ssize_t i = 0; i < nel; ++i) {
        S->ers_lines[i] = PyFloat_AsDouble(PyList_GET_ITEM(ers_lines_list, i));
    }

    S->wire_buf.reserve(20480);
    return PyCapsule_New(S, CAPSULE_NAME, capsule_destructor);
}

static PyObject* py_encode_seat(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    // (sess, g, turn, seat, cars, pits, tickets, rubber, stock, control, previous, ers_elig, ers_chas, as_bytes)
    if (nargs != 14) {
        PyErr_SetString(PyExc_TypeError, "encode_seat expects 14 args");
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S) return nullptr;
    PyObject* g = args[1];
    int turn = int(PyLong_AsLongLong(args[2]));
    const long seat = PyLong_AsLong(args[3]);
    if (PyErr_Occurred()) return nullptr;
    if (seat < 0 || seat >= S->n_cars) {
        PyErr_SetString(PyExc_IndexError, "Invalid seat");
        return nullptr;
    }
    PyObject* cars = args[4];
    PyObject* pits = args[5];
    PyObject* tickets = args[6];
    PyObject* rubber = args[7];
    PyObject* stock = args[8];
    PyObject* control = args[9];
    PyObject* previous = (args[10] == Py_None) ? nullptr : args[10];
    PyObject* ers_elig = (args[11] == Py_None) ? nullptr : args[11];
    PyObject* ers_chas = (args[12] == Py_None) ? nullptr : args[12];
    bool as_bytes = (PyObject_IsTrue(args[13]) > 0);

    if (S->cached_turn != turn) {
        if (!refresh_tick_cache(*S, g, turn, cars, pits, tickets, control, previous)) {
            if (PyErr_Occurred()) return nullptr;
            Py_RETURN_NONE;
        }
        if (S->use_cpp_stewards && S->stewards) sync_wire_from_cpp_stewards(*S);
    }
    if (!encode_seat_to_buf(*S, g, turn, seat, cars, pits, tickets, rubber, stock, ers_elig, ers_chas)) {
        if (PyErr_Occurred()) return nullptr;
        Py_RETURN_NONE;
    }
    if (as_bytes) {
        return PyBytes_FromStringAndSize(S->wire_buf.data(), Py_ssize_t(S->wire_buf.size()));
    }
    return PyUnicode_DecodeASCII(S->wire_buf.data(), Py_ssize_t(S->wire_buf.size()), "strict");
}

static PyObject* py_decode_action(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 2) {
        PyErr_SetString(PyExc_TypeError, "decode_action expects 2 args");
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S) return nullptr;
    const char* cstr = nullptr;
    if (PyUnicode_CheckExact(args[1]) && PyUnicode_IS_ASCII(args[1])) {
        cstr = reinterpret_cast<const char*>(PyUnicode_1BYTE_DATA(args[1]));
    } else if (PyBytes_CheckExact(args[1])) {
        cstr = PyBytes_AS_STRING(args[1]);
    } else {
        Py_RETURN_NONE;
    }
    PyObject* res = decode_action_fast(*S, cstr);
    if (!res) {
        if (PyErr_Occurred()) return nullptr;
        Py_RETURN_NONE;
    }
    return res;
}

using BotAnswerFn = const char* (*)(void*, const char*);

static bool fallback_encode_seat(PyObject* fb_encode, int seat, string& dst) {
    if (!fb_encode || fb_encode == Py_None) return false;
    PyObject* py_i = PyLong_FromLong(seat);
    if (!py_i) return false;
    PyObject* s_obj = PyObject_CallOneArg(fb_encode, py_i);
    Py_DECREF(py_i);
    if (!s_obj) return false;
    Py_ssize_t len = 0;
    const char* utf8 = PyUnicode_AsUTF8AndSize(s_obj, &len);
    if (!utf8) { Py_DECREF(s_obj); return false; }
    dst.assign(utf8, size_t(len));
    Py_DECREF(s_obj);
    return true;
}

static PyObject* py_tick_bots(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    // (sess, g, turn, cars, pits, tickets, rubber, stock, control, previous, ers_elig, ers_chas, fn_addrs, bot_ptrs, fallback_decode_fn[, fallback_encode_fn])
    if (nargs != 15 && nargs != 16) {
        PyErr_SetString(PyExc_TypeError, "tick_bots expects 15 or 16 args");
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S) return nullptr;
    PyObject* g = args[1];
    int turn = int(PyLong_AsLongLong(args[2]));
    PyObject* cars = args[3];
    PyObject* pits = args[4];
    PyObject* tickets = args[5];
    PyObject* rubber = args[6];
    PyObject* stock = args[7];
    PyObject* control = args[8];
    PyObject* previous = (args[9] == Py_None) ? nullptr : args[9];
    PyObject* ers_elig = (args[10] == Py_None) ? nullptr : args[10];
    PyObject* ers_chas = (args[11] == Py_None) ? nullptr : args[11];
    PyObject* fn_addrs = args[12];
    PyObject* bot_ptrs = args[13];
    PyObject* fb_decode = args[14];
    PyObject* fb_encode = (nargs >= 16 && args[15] != Py_None) ? args[15] : nullptr;

    if (S->cached_turn != turn) {
        if (!refresh_tick_cache(*S, g, turn, cars, pits, tickets, control, previous)) {
            if (PyErr_Occurred()) return nullptr;
            Py_RETURN_NONE;
        }
        if (S->use_cpp_stewards && S->stewards) sync_wire_from_cpp_stewards(*S);
    }

    PyObject* orders = PyDict_New();
    if (!orders) return nullptr;
    bool invoked_any = false;

    for (int i = 0; i < S->n_cars; ++i) {
        PyObject* c = PyList_GET_ITEM(cars, i);
        if (!car_running(c)) continue;
        if (!encode_seat_to_buf(*S, g, turn, i, cars, pits, tickets, rubber, stock, ers_elig, ers_chas)) {
            if (PyErr_Occurred()) { Py_DECREF(orders); return nullptr; }
            if (!fallback_encode_seat(fb_encode, i, S->wire_buf)) {
                Py_DECREF(orders);
                if (PyErr_Occurred()) return nullptr;
                if (invoked_any) {
                    PyErr_SetString(PyExc_RuntimeError, "mid-tick encode fallback unavailable after invoking earlier seat");
                    return nullptr;
                }
                Py_RETURN_NONE;
            }
        }
        auto fn_int = static_cast<uintptr_t>(PyLong_AsUnsignedLongLong(PyList_GET_ITEM(fn_addrs, i)));
        auto ptr_int = static_cast<uintptr_t>(PyLong_AsUnsignedLongLong(PyList_GET_ITEM(bot_ptrs, i)));
        auto fn = reinterpret_cast<BotAnswerFn>(fn_int);
        auto ptr = reinterpret_cast<void*>(ptr_int);
        invoked_any = true;
        const char* reply = fn(ptr, S->wire_buf.c_str());
        PyObject* act = decode_action_fast(*S, reply);
        if (!act) {
            if (PyErr_Occurred()) { Py_DECREF(orders); return nullptr; }
            PyObject* py_i = PyLong_FromLong(i);
            PyObject* py_rep = PyUnicode_FromString(reply ? reply : "");
            if (!py_i || !py_rep) {
                Py_XDECREF(py_i); Py_XDECREF(py_rep); Py_DECREF(orders);
                return nullptr;
            }
            act = PyObject_CallFunctionObjArgs(fb_decode, py_i, py_rep, nullptr);
            Py_DECREF(py_i); Py_DECREF(py_rep);
            if (!act) { Py_DECREF(orders); return nullptr; }
        }
        PyObject* py_i = PyLong_FromLong(i);
        PyDict_SetItem(orders, py_i, act);
        Py_DECREF(py_i);
        Py_DECREF(act);
    }
    return orders;
}

static PyObject* py_bind_step(PyObject*, PyObject* args) {
    PyObject *sess_cap, *cfg_dict, *straights_list, *gates_list, *gb_speeds_list;
    PyObject *mass_list, *cool_list, *draw_list, *scrub_list;
    Py_buffer rows_buf, mach_buf, start_in_buf, start_bd_buf;
    unsigned long long step_fn_addr;
    if (!PyArg_ParseTuple(
            args, "OOOOOOOOOy*y*y*y*K",
            &sess_cap, &cfg_dict, &straights_list, &gates_list, &gb_speeds_list,
            &mass_list, &cool_list, &draw_list, &scrub_list,
            &rows_buf, &mach_buf, &start_in_buf, &start_bd_buf, &step_fn_addr)) {
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(sess_cap, CAPSULE_NAME));
    if (!S) {
        PyBuffer_Release(&rows_buf); PyBuffer_Release(&mach_buf);
        PyBuffer_Release(&start_in_buf); PyBuffer_Release(&start_bd_buf);
        return nullptr;
    }
    S->rows_native_ptr = static_cast<const Sample*>(rows_buf.buf);
    S->rows_native_count = int(rows_buf.len / sizeof(Sample));
    S->machines_native_ptr = static_cast<const Machine*>(mach_buf.buf);
    S->start_in_ptr = static_cast<Input*>(start_in_buf.buf);
    S->start_bd_ptr = static_cast<Body*>(start_bd_buf.buf);
    S->in_rw_ptr = const_cast<Input*>(S->in_ptr);
    S->bd_rw_ptr = const_cast<Body*>(S->bd_ptr);
    S->out_rw_ptr = const_cast<Output*>(S->out_ptr);
    S->rules_rw_ptr = const_cast<Rules*>(S->rules_ptr);
    S->grip20_step_fn = reinterpret_cast<TurboSession::Grip20StepFn>(uintptr_t(step_fn_addr));
    PyBuffer_Release(&rows_buf); PyBuffer_Release(&mach_buf);
    PyBuffer_Release(&start_in_buf); PyBuffer_Release(&start_bd_buf);

    auto get_b = [&](const char* k, bool def = false) {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return v ? (PyObject_IsTrue(v) > 0) : def;
    };
    auto get_d = [&](const char* k, double def = 0.0) {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return (v && v != Py_None) ? PyFloat_AsDouble(v) : def;
    };
    auto get_i = [&](const char* k, int def = 0) {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return (v && v != Py_None) ? int(PyLong_AsLongLong(v)) : def;
    };

    S->has_machines = get_b("has_machines", true);
    S->refined = get_b("refined", true);
    S->coupled = get_b("coupled", true);
    S->endpoint_forces = get_b("endpoint_forces", false);
    S->multi = get_b("multi", true);
    S->direct = get_b("direct", true);
    S->wake = get_b("wake", false);
    S->native_wake = get_b("native_wake", true);
    S->progressive_grip = get_b("progressive_grip", true);
    S->strategy = get_b("strategy", true);
    S->live_pit_penalties = get_b("live_pit_penalties", true);
    S->current_physics = get_b("current_physics", true);
    S->current_pits = get_b("current_pits", true);
    S->sporting = get_b("sporting", true);
    S->separate_reviews = get_b("separate_reviews", true);
    S->record_telemetry = get_b("record_telemetry", false);
    S->ers_cur_version = get_b("ers_cur_version", true);
    S->has_recharge = get_b("has_recharge", false);
    S->total_laps = get_i("total_laps", 12);
    S->wear_scale = get_d("wear_scale", 1.0);
    S->entry_depth = get_d("entry_depth", 12.0);

    for (int i = 0; i < S->n_cars; ++i) {
        S->mach_mass[i] = PyFloat_AsDouble(PyList_GET_ITEM(mass_list, i));
        S->mach_cool[i] = PyFloat_AsDouble(PyList_GET_ITEM(cool_list, i));
        S->mach_draw[i] = PyFloat_AsDouble(PyList_GET_ITEM(draw_list, i));
        S->mach_scrub[i] = PyFloat_AsDouble(PyList_GET_ITEM(scrub_list, i));
    }
    S->straights_u8.resize(PyList_GET_SIZE(straights_list));
    for (Py_ssize_t i = 0; i < PyList_GET_SIZE(straights_list); ++i) {
        S->straights_u8[i] = PyObject_IsTrue(PyList_GET_ITEM(straights_list, i)) ? 1 : 0;
    }
    S->n_gates = int(PyList_GET_SIZE(gates_list));
    for (int i = 0; i < S->n_gates && i < 4; ++i) {
        S->gates_arr[i] = PyFloat_AsDouble(PyList_GET_ITEM(gates_list, i));
    }
    for (int i = 0; i < 8; ++i) {
        S->gearbox_speeds[i] = PyFloat_AsDouble(PyList_GET_ITEM(gb_speeds_list, i));
    }
    Py_RETURN_NONE;
}

static PyObject* py_fused_physics_commit(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 24) {
        PyErr_SetString(PyExc_TypeError, "fused_physics_commit expects 24 args");
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S) return nullptr;
    return fused_physics_commit(
        *S,
        int(PyLong_AsLongLong(args[1])),
        PyFloat_AsDouble(args[2]),
        args[3], args[4], args[5], args[6],
        args[7], args[8], args[9],
        args[10] == Py_None ? nullptr : args[10],
        PyObject_IsTrue(args[11]) > 0,
        int(PyLong_AsLongLong(args[12])),
        args[13], args[14], args[15],
        args[16] == Py_None ? nullptr : args[16],
        args[17] == Py_None ? nullptr : args[17],
        PyObject_IsTrue(args[18]) > 0,
        PyObject_IsTrue(args[19]) > 0,
        args[20] == Py_None ? nullptr : args[20],
        args[21] == Py_None ? nullptr : args[21],
        PyObject_IsTrue(args[22]) > 0,
        PyObject_IsTrue(args[23]) > 0);
}

static PyObject* py_ers_update_v2(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 12) {
        PyErr_SetString(PyExc_TypeError, "ers_update_v2 expects 12 args");
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S) return nullptr;
    ers_update_v2_fast(
        *S, int(PyLong_AsLongLong(args[1])), PyObject_IsTrue(args[2]) > 0,
        args[3], args[4], args[5], args[6], args[7], args[8], args[9], args[10], args[11]);
    Py_RETURN_NONE;
}

static PyObject* py_gp_prepare_fast(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 8) {
        PyErr_SetString(PyExc_TypeError, "gp_prepare_fast expects 8 args");
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S) return nullptr;
    return gp_prepare_fast(
        *S, int(PyLong_AsLongLong(args[1])),
        args[2], args[3], args[4], args[5], args[6], args[7]);
}

static PyObject* py_bind_stewards(PyObject*, PyObject* args) {
    PyObject *sess_cap, *cfg_dict, *susp_a_list, *bends_list, *cp_entries_list, *turn_gates_list, *cls_pose;
    if (!PyArg_ParseTuple(
            args, "OOOOOOO",
            &sess_cap, &cfg_dict, &susp_a_list, &bends_list, &cp_entries_list, &turn_gates_list, &cls_pose)) {
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(sess_cap, CAPSULE_NAME));
    if (!S) return nullptr;
    delete S->stewards;
    auto* E = new StewardsEngine();
    S->stewards = E;

    auto get_b = [&](const char* k, bool def = false) {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return v ? (PyObject_IsTrue(v) > 0) : def;
    };
    auto get_i = [&](const char* k, int def = 0) {
        PyObject* v = PyDict_GetItemString(cfg_dict, k);
        return (v && v != Py_None) ? int(PyLong_AsLongLong(v)) : def;
    };
    E->enabled = true;
    E->corner_review = get_b("corner_review");
    E->pair_aware = get_b("pair_aware");
    E->braking_review = get_b("braking_review");
    E->return_review = get_b("return_review");
    E->q_cool_pass = get_b("q_cool_pass");
    E->max_ticks = get_i("max_ticks", 30000);
    Py_INCREF(cls_pose);
    E->cls_Pose = cls_pose;

    for (int i = 0; i < S->n_cars; ++i) {
        E->susp_a[i] = PyFloat_AsDouble(PyList_GET_ITEM(susp_a_list, i));
    }
    const Py_ssize_t nb = PyList_GET_SIZE(bends_list);
    E->bends.resize(nb);
    E->bend_entries.resize(nb);
    for (Py_ssize_t k = 0; k < nb; ++k) {
        PyObject* tup = PyList_GET_ITEM(bends_list, k);
        E->bends[k] = {
            PyFloat_AsDouble(PyTuple_GET_ITEM(tup, 0)),
            PyFloat_AsDouble(PyTuple_GET_ITEM(tup, 1)),
            PyFloat_AsDouble(PyTuple_GET_ITEM(tup, 2)),
            int(PyLong_AsLongLong(PyTuple_GET_ITEM(tup, 3))),
        };
        E->bend_entries[k] = E->bends[k].entry;
    }
    const Py_ssize_t ne = PyList_GET_SIZE(cp_entries_list);
    E->cp_entries.resize(ne);
    for (Py_ssize_t k = 0; k < ne; ++k) {
        E->cp_entries[k] = PyFloat_AsDouble(PyList_GET_ITEM(cp_entries_list, k));
    }
    const Py_ssize_t nt = PyList_GET_SIZE(turn_gates_list);
    E->turn_gates.resize(nt);
    for (Py_ssize_t k = 0; k < nt; ++k) {
        E->turn_gates[k] = PyFloat_AsDouble(PyList_GET_ITEM(turn_gates_list, k));
    }
    S->use_cpp_stewards = true;
    Py_RETURN_NONE;
}

static PyObject* py_blue_pairs_update(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 8) { PyErr_SetString(PyExc_TypeError, "blue_pairs_update expects 8 args"); return nullptr; }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S || !S->stewards) return nullptr;
    blue_pairs_update_c(
        *S, *S->stewards,
        int(PyLong_AsLongLong(args[1])), PyObject_IsTrue(args[2]) > 0,
        args[3], args[4], args[5], args[6], args[7]);
    Py_RETURN_NONE;
}

static PyObject* py_defense_review(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 12) { PyErr_SetString(PyExc_TypeError, "defense_review expects 12 args"); return nullptr; }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S || !S->stewards) return nullptr;
    PyObject* rc_touching = args[10] == Py_None ? nullptr : args[10];
    defense_review_c(
        *S, *S->stewards,
        int(PyLong_AsLongLong(args[1])),
        PyObject_IsTrue(args[2]) > 0,
        PyObject_IsTrue(args[3]) > 0,
        PyObject_IsTrue(args[4]) > 0,
        args[5], args[6], args[7], args[8],
        args[9] == Py_None ? nullptr : args[9],
        rc_touching,
        args[11] == Py_None ? nullptr : args[11]);
    Py_RETURN_NONE;
}

static PyObject* py_sporting_review_fast(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 22) { PyErr_SetString(PyExc_TypeError, "sporting_review_fast expects 22 args"); return nullptr; }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S || !S->stewards) return nullptr;
    int handled = sporting_review_fast_c(
        *S, *S->stewards,
        int(PyLong_AsLongLong(args[1])),
        PyObject_IsTrue(args[2]) > 0,
        args[3], args[4], args[5], args[6], args[7], args[8],
        args[9] == Py_None ? nullptr : args[9],
        args[10], args[11], args[12], args[13], args[14],
        args[15] == Py_None ? nullptr : args[15],
        args[16] == Py_None ? nullptr : args[16],
        args[17] == Py_None ? nullptr : args[17],
        args[18] == Py_None ? nullptr : args[18],
        args[19] == Py_None ? nullptr : args[19],
        PyObject_IsTrue(args[20]) > 0,
        args[21] == Py_None ? nullptr : args[21],
        S->has_space);
    return PyLong_FromLong(handled);
}

// Export the small rolling review windows once, when a caller leaves the context.
// A paused race may subsequently continue with the stock Python methods.
static PyObject* py_review_state(PyObject*, PyObject* cap) {
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(cap, CAPSULE_NAME));
    if (!S || !S->stewards) return nullptr;
    const StewardsEngine& E = *S->stewards;
    PyObject* result = Py_BuildValue("([][][][][])");
    if (!result) return nullptr;
    auto append = [](PyObject* list, PyObject* item) {
        if (!item) return false;
        const bool ok = PyList_Append(list, item) == 0;
        Py_DECREF(item);
        return ok;
    };
    auto section = [result](int i) { return PyTuple_GET_ITEM(result, i); };
    for (int i = 0; i < S->n_cars; ++i) {
        for (int j = i + 1; j < S->n_cars; ++j) {
            const auto& c = E.approach[i][j];
            if (c.active && !append(section(0), Py_BuildValue("((ii)(iddi))", i, j,
                    c.challenger, c.apex, c.end, c.direction))) goto fail;
        }
        const auto& m = E.defended[i];
        if (m.active && !append(section(1), Py_BuildValue("(i(iiiddO))", i, m.tick, m.other,
                m.sign, m.origin, m.until, m.returned ? Py_True : Py_False))) goto fail;
        const auto& c = E.charged[i];
        if (c.active && !append(section(2), Py_BuildValue("(i(id))", i, c.tick, c.until))) goto fail;
        const auto& p = E.pending[i];
        if (p.active && !append(section(3), Py_BuildValue("(i(iidsO))", i, p.start_tick,
                p.other, p.s, p.reason.c_str(), p.fields))) goto fail;
    }
    for (const auto& duel : E.pairs) {
        const auto& p = duel.pursuit;
        PyObject* opening = p.has_opening ?
            Py_BuildValue("(iiddd)", p.op_start, p.op_sign, p.op_origin, p.op_lead, p.op_attack) :
            Py_NewRef(Py_None);
        if (!opening) goto fail;
        PyObject* row = Py_BuildValue("((ii)iiN[][][])", duel.i, duel.j,
                duel.has_braking ? duel.braking_tick : -1, duel.coasting, opening);
        if (!append(section(4), row)) goto fail;
        // section(4) retains row while its three lists are populated.
        for (int k = 0; k < duel.n_frames; ++k) {
            const auto& f = duel.frames[k];
            if (!append(PyTuple_GET_ITEM(row, 4), Py_BuildValue("(idddddddddO)", f.tick,
                    f.x, f.y, f.gap, f.closing, f.half, f.width, f.room_left, f.room_right,
                    f.brake, f.slowing ? Py_True : Py_False))) goto fail;
        }
        for (int k = 0; k < p.r_count; ++k) {
            if (!append(PyTuple_GET_ITEM(row, 5), Py_BuildValue("(dd)", p.rx[k], p.ry[k]))) goto fail;
        }
        for (int k = 0; k < p.cov_count; ++k) {
            if (!append(PyTuple_GET_ITEM(row, 6), Py_BuildValue("(ii)", p.cov_turn[k], p.cov_sign[k]))) goto fail;
        }
    }
    return result;
fail:
    Py_DECREF(result);
    return nullptr;
}

static PyObject* py_sync_space_to_py(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 2) { PyErr_SetString(PyExc_TypeError, "sync_space_to_py expects 2 args"); return nullptr; }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S || !S->stewards) return nullptr;
    if (!sync_space_to_python(*S, *S->stewards, args[1])) return nullptr;
    Py_RETURN_NONE;
}

static PyObject* py_space_observe_dict(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 3) { PyErr_SetString(PyExc_TypeError, "space_observe_dict expects 3 args"); return nullptr; }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S || !S->stewards) return nullptr;
    const long i = PyLong_AsLong(args[1]);
    if (PyErr_Occurred()) return nullptr;
    if (i < 0 || i >= S->n_cars) {
        PyErr_SetString(PyExc_IndexError, "Invalid seat");
        return nullptr;
    }
    PyObject* cars_list = args[2];
    const int n = S->n_cars;
    for (int k = 0; k < n; ++k) {
        PyObject* c = PyList_GET_ITEM(cars_list, k);
        CarSnap& sn = S->snaps[k];
        sn.s = dict_dbl(c, K.s);
        sn.left = dict_dbl(c, K.left);
        sn.v = dict_dbl(c, K.v);
        sn.lat_v = dict_dbl(c, K.lateral_v);
        sn.yaw = dict_dbl(c, K.yaw);
        sn.width = dict_dbl(c, K.width);
        sn.length = dict_dbl(c, K.length);
        const double cy = std::fabs(py_cos(sn.yaw));
        const double sy = std::fabs(py_sin(sn.yaw));
        sn.h_span = 0.5 * (cy * sn.width + sy * sn.length);
        sn.h_len = 0.5 * (cy * sn.length + sy * sn.width);
        sn.half_w = S->half_width(sn.s);
        sn.on_track = car_on_track(c);
    }
    sync_wire_from_cpp_stewards(*S);
    const CarSnap& a = S->snaps[i];
    uint32_t left = 0, right = 0, prot = 0, risk = 0, give = 0, earned = 0;
    const double span = a.h_span;
    double hi = a.half_w - span, lo = -hi;
    if (a.on_track) {
        const double own_len = a.h_len, limit = S->space_extent;
        for (int j = 0; j < n; ++j) {
            if (i == j) continue;
            const CarSnap& b = S->snaps[j];
            const double ds = b.s - a.s;
            if (std::fabs(ds) > 65.0) continue;
            const double speed = b.v - a.v;
            if ((ds > limit && ds + speed * 0.5 > limit) ||
                (ds < -limit && ds + speed * 0.5 < -limit) || !b.on_track) continue;
            const double dx = b.left - a.left;
            const double len_ab = own_len + b.h_len;
            const double wid_ab = span + b.h_span;
            const uint32_t bit = 1u << j;
            if (road_conflict(ds, dx, speed, b.lat_v - a.lat_v, len_ab + 0.20, wid_ab + 0.20)) risk |= bit;
            if (std::fabs(ds) < len_ab) {
                if (dx >= 0.0) { left |= bit; hi = std::min(hi, b.left - wid_ab - 0.20); }
                if (dx <= 0.0) { right |= bit; lo = std::max(lo, b.left + wid_ab + 0.20); }
                if (S->stewards->reserved_at(S->stewards->hist_len, i, j)) prot |= bit;
            }
            const int w = S->prio_winner[i][j];
            if (w >= 0) { if (w == i) earned |= bit; else give |= bit; }
        }
    }
    PyObject* d = PyDict_New();
    set_i(d, K.key_left_mask, left);
    set_i(d, K.key_right_mask, right);
    set_i(d, K.key_protected_mask, prot);
    set_i(d, K.key_risk_mask, risk);
    set_i(d, K.key_give_room_mask, give);
    set_i(d, K.key_priority_mask, earned);
    set_f(d, K.key_min_left, decimal_round(lo, 4));
    set_f(d, K.key_max_left, decimal_round(hi, 4));
    set_b(d, K.key_defense_used, S->stewards->defended[i].active);
    return d;
}

static PyObject* py_tick_bots_mt(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    // Same 15 args as tick_bots + 16th arg: n_threads (int) [+ optional 17th arg: fb_encode]
    if (nargs != 16 && nargs != 17) {
        PyErr_SetString(PyExc_TypeError, "tick_bots_mt expects 16 or 17 args");
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S) return nullptr;
    PyObject* g = args[1];
    int turn = int(PyLong_AsLongLong(args[2]));
    PyObject* cars = args[3];
    PyObject* pits = args[4];
    PyObject* tickets = args[5];
    PyObject* rubber = args[6];
    PyObject* stock = args[7];
    PyObject* control = args[8];
    PyObject* previous = (args[9] == Py_None) ? nullptr : args[9];
    PyObject* ers_elig = (args[10] == Py_None) ? nullptr : args[10];
    PyObject* ers_chas = (args[11] == Py_None) ? nullptr : args[11];
    PyObject* fn_addrs = args[12];
    PyObject* bot_ptrs = args[13];
    PyObject* fb_decode = args[14];
    int n_threads = int(PyLong_AsLongLong(args[15]));
    PyObject* fb_encode = (nargs >= 17 && args[16] != Py_None) ? args[16] : nullptr;

    if (S->cached_turn != turn) {
        if (!refresh_tick_cache(*S, g, turn, cars, pits, tickets, control, previous)) {
            if (PyErr_Occurred()) return nullptr;
            Py_RETURN_NONE;
        }
        if (S->use_cpp_stewards && S->stewards) sync_wire_from_cpp_stewards(*S);
    }

    BotPool::Task tasks[MAX_CARS];
    BotPool::Group groups[MAX_CARS];
    int nt = 0, ng = 0;

    // 1. Pre-group active seats by DLL fn_addr (identical DLLs NEVER run concurrently)
    for (int i = 0; i < S->n_cars; ++i) {
        PyObject* c = PyList_GET_ITEM(cars, i);
        if (!car_running(c)) continue;
        auto fn_int = static_cast<uintptr_t>(PyLong_AsUnsignedLongLong(PyList_GET_ITEM(fn_addrs, i)));
        auto ptr_int = static_cast<uintptr_t>(PyLong_AsUnsignedLongLong(PyList_GET_ITEM(bot_ptrs, i)));
        int tid = nt++;
        tasks[tid].fn = reinterpret_cast<BotAnswerFn>(fn_int);
        tasks[tid].ptr = reinterpret_cast<void*>(ptr_int);
        tasks[tid].wire = nullptr;
        tasks[tid].reply_buf[0] = '\0';
        tasks[tid].reply_overflow.clear();
        tasks[tid].has_reply = false;
        tasks[tid].seat = i;
        int g_found = -1;
        for (int gi = 0; gi < ng; ++gi) {
            if (groups[gi].fn_key == fn_int) { g_found = gi; break; }
        }
        if (g_found < 0) {
            g_found = ng++;
            groups[g_found].fn_key = fn_int;
            groups[g_found].count = 0;
        }
        groups[g_found].indices[groups[g_found].count++] = tid;
    }

    // 2. Pipelined streaming dispatch: sort largest groups FIRST so multi-seat DLLs
    // start running on worker threads immediately while main thread encodes remaining seats
    if (nt > 0) {
        if (ng > 1 && n_threads > 1) {
            std::stable_sort(groups, groups + ng, [](const BotPool::Group& a, const BotPool::Group& b) {
                return a.count > b.count;
            });
            g_bot_pool.begin_stream(tasks, groups, ng, n_threads);
            for (int gi = 0; gi < ng; ++gi) {
                const BotPool::Group& grp = groups[gi];
                for (int k = 0; k < grp.count; ++k) {
                    const int tid = grp.indices[k];
                    const int seat = tasks[tid].seat;
                    if (!encode_seat_to_buf(*S, g, turn, seat, cars, pits, tickets, rubber, stock, ers_elig, ers_chas, &S->wire_bufs[seat])) {
                        if (PyErr_Occurred() || !fallback_encode_seat(fb_encode, seat, S->wire_bufs[seat])) {
                            Py_BEGIN_ALLOW_THREADS
                            g_bot_pool.abort_stream(gi, ng);
                            Py_END_ALLOW_THREADS
                            if (PyErr_Occurred()) return nullptr;
                            if (gi > 0) {
                                PyErr_SetString(PyExc_RuntimeError, "mid-tick MT encode fallback unavailable after invoking earlier group");
                                return nullptr;
                            }
                            Py_RETURN_NONE;
                        }
                    }
                    tasks[tid].wire = S->wire_bufs[seat].c_str();
                }
                g_bot_pool.publish_group(gi + 1);
            }
            Py_BEGIN_ALLOW_THREADS
            g_bot_pool.finish_stream();
            Py_END_ALLOW_THREADS
        } else {
            for (int tid = 0; tid < nt; ++tid) {
                const int seat = tasks[tid].seat;
                if (!encode_seat_to_buf(*S, g, turn, seat, cars, pits, tickets, rubber, stock, ers_elig, ers_chas, &S->wire_bufs[seat])) {
                    if (PyErr_Occurred()) return nullptr;
                    if (!fallback_encode_seat(fb_encode, seat, S->wire_bufs[seat])) {
                        if (PyErr_Occurred()) return nullptr;
                        if (tid > 0) {
                            PyErr_SetString(PyExc_RuntimeError, "mid-tick encode fallback unavailable after invoking earlier seat");
                            return nullptr;
                        }
                        Py_RETURN_NONE;
                    }
                }
                tasks[tid].wire = S->wire_bufs[seat].c_str();
                tasks[tid].invoke();
            }
        }
    }

    // 3. Decode all replies back into orders dict under GIL in deterministic seat order
    PyObject* orders = PyDict_New();
    if (!orders) return nullptr;
    for (int tid = 0; tid < nt; ++tid) {
        const int i = tasks[tid].seat;
        const char* reply = tasks[tid].reply_cstr();
        PyObject* act = decode_action_fast(*S, reply);
        if (!act) {
            if (PyErr_Occurred()) { Py_DECREF(orders); return nullptr; }
            PyObject* py_i = PyLong_FromLong(i);
            PyObject* py_rep = PyUnicode_FromString(reply ? reply : "");
            if (!py_i || !py_rep) {
                Py_XDECREF(py_i); Py_XDECREF(py_rep); Py_DECREF(orders);
                return nullptr;
            }
            act = PyObject_CallFunctionObjArgs(fb_decode, py_i, py_rep, nullptr);
            Py_DECREF(py_i); Py_DECREF(py_rep);
            if (!act) { Py_DECREF(orders); return nullptr; }
        }
        PyObject* py_i = PyLong_FromLong(i);
        PyDict_SetItem(orders, py_i, act);
        Py_DECREF(py_i);
        Py_DECREF(act);
    }
    return orders;
}

static PyObject* py_bind_pit(PyObject*, PyObject* args) {
    PyObject *sess_cap, *rows_k_list, *rows_grade_list, *bumps_list, *mach_list;
    int has_machines, aero_energy;
    if (!PyArg_ParseTuple(
            args, "OOOOOii",
            &sess_cap, &rows_k_list, &rows_grade_list, &bumps_list, &mach_list,
            &has_machines, &aero_energy)) {
        return nullptr;
    }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(sess_cap, CAPSULE_NAME));
    if (!S) return nullptr;
    delete S->pit_track;
    auto* PT = new PitTrackC();
    S->pit_track = PT;
    PT->has_machines = (has_machines != 0);
    PT->aero_energy = (aero_energy != 0);
    const int nr = int(PyList_GET_SIZE(rows_k_list));
    PT->rows_k.resize(nr);
    PT->rows_grade.resize(nr);
    PT->bumps.resize(nr);
    for (int i = 0; i < nr; ++i) {
        PT->rows_k[i] = PyFloat_AsDouble(PyList_GET_ITEM(rows_k_list, i));
        PT->rows_grade[i] = PyFloat_AsDouble(PyList_GET_ITEM(rows_grade_list, i));
        PT->bumps[i] = PyFloat_AsDouble(PyList_GET_ITEM(bumps_list, i));
    }
    for (int i = 0; i < S->n_cars; ++i) {
        PyObject* d = PyList_GET_ITEM(mach_list, i);
        auto gd = [&](const char* k, double def = 0.0) {
            PyObject* v = PyDict_GetItemString(d, k);
            return (v && v != Py_None) ? PyFloat_AsDouble(v) : def;
        };
        auto gb = [&](const char* k) {
            PyObject* v = PyDict_GetItemString(d, k);
            return v && (PyObject_IsTrue(v) > 0);
        };
        PitMachineC& M = PT->mach[i];
        M.present = gb("present");
        M.legacy = gb("legacy");
        M.mass = gd("mass", 800.0);
        M.engine_kw = gd("engine_kw", 620.0);
        M.motor = gd("motor", 100.0);
        M.deploy = gd("deploy", 1.0);
        M.draw = gd("draw", 100.0);
        M.drag = gd("drag", 1.4);
        M.wings = gd("wings", 1.2);
        M.floor = gd("floor", 1.2);
        M.aero_bias = gd("aero_bias", 0.0);
        M.floor_shift = gd("floor_shift", 0.0);
        M.sensitivity = gd("sensitivity", 1.0);
        M.gap = gd("gap", 40.0);
        M.bump_loss = gd("bump_loss", 0.0);
        M.spring = gd("spring", 0.0);
        M.damper = gd("damper", 0.0);
        M.balance = gd("balance", 0.0);
        M.cool = gd("cool", 0.0);
        M.front = gd("front", 0.48);
        M.a = gd("a", 3.4 * 0.52);
        M.b = gd("b", 3.4 * 0.48);
        M.cg_height = gd("cg_height", 0.29);
        M.susp_k = gd("susp_k", 3000.0 * 65.0);
        PyObject* sp = PyDict_GetItemString(d, "sprung");
        PyObject* sd = PyDict_GetItemString(d, "susp_d");
        for (int j = 0; j < 4; ++j) {
            M.sprung[j] = PyFloat_AsDouble(PyList_GET_ITEM(sp, j));
            M.susp_d[j] = PyFloat_AsDouble(PyList_GET_ITEM(sd, j));
        }
    }
    PT->ready = true;
    Py_RETURN_NONE;
}

static PyObject* py_pit_integrate(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 20) { PyErr_SetString(PyExc_TypeError, "pit_integrate expects 20 args"); return nullptr; }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S || !S->pit_track || !S->pit_track->ready) return nullptr;
    return pit_integrate_c(
        *S, *S->pit_track,
        int(PyLong_AsLongLong(args[1])),
        int(PyLong_AsLongLong(args[2])),
        PyFloat_AsDouble(args[3]),
        args[4],
        PyFloat_AsDouble(args[5]),
        PyFloat_AsDouble(args[6]),
        PyObject_IsTrue(args[7]) > 0,
        args[8], args[9], args[10],
        PyFloat_AsDouble(args[11]),
        PyFloat_AsDouble(args[12]),
        PyFloat_AsDouble(args[13]),
        PyFloat_AsDouble(args[14]),
        PyObject_IsTrue(args[15]) > 0,
        PyFloat_AsDouble(args[16]),
        PyFloat_AsDouble(args[17]),
        args[18], args[19]);
}

static PyObject* py_film_update(PyObject*, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 13) { PyErr_SetString(PyExc_TypeError, "film_update expects 13 args"); return nullptr; }
    auto* S = static_cast<TurboSession*>(PyCapsule_GetPointer(args[0], CAPSULE_NAME));
    if (!S) return nullptr;
    int ws = int(PyLong_AsLongLong(args[11]));
    bool decl = PyObject_IsTrue(args[12]) > 0;
    film_update_c(
        *S,
        int(PyLong_AsLongLong(args[1])),
        int(PyLong_AsLongLong(args[2])),
        int(PyLong_AsLongLong(args[3])),
        PyFloat_AsDouble(args[4]),
        PyFloat_AsDouble(args[5]),
        PyFloat_AsDouble(args[6]),
        PyFloat_AsDouble(args[7]),
        PyFloat_AsDouble(args[8]),
        args[9], args[10], ws, decl);
    PyObject* ret = PyTuple_New(2);
    PyTuple_SET_ITEM(ret, 0, PyLong_FromLong(ws));
    PyTuple_SET_ITEM(ret, 1, decl ? (Py_INCREF(Py_True), Py_True) : (Py_INCREF(Py_False), Py_False));
    return ret;
}

static PyObject* py_check_layout_all(PyObject*, PyObject* args) {
    Py_ssize_t s_sample, s_rules, s_mach, s_in, s_bd, s_out, s_wh, s_kn, sz_impact;
    Py_ssize_t o_dirty, o_dmg, o_disc, o_wat, o_rules_wat;
    if (!PyArg_ParseTuple(
            args, "nnnnnnnnnnnnnn",
            &s_sample, &s_rules, &s_mach, &s_in, &s_bd, &s_out, &s_wh, &s_kn, &sz_impact,
            &o_dirty, &o_dmg, &o_disc, &o_wat, &o_rules_wat)) {
        return nullptr;
    }
    bool ok =
        s_sample == Py_ssize_t(sizeof(Sample)) &&
        s_rules == Py_ssize_t(sizeof(Rules)) &&
        s_mach == Py_ssize_t(sizeof(Machine)) &&
        s_in == Py_ssize_t(sizeof(Input)) &&
        s_bd == Py_ssize_t(sizeof(Body)) &&
        s_out == Py_ssize_t(sizeof(Output)) &&
        s_wh == Py_ssize_t(sizeof(Wheel)) &&
        s_kn == Py_ssize_t(sizeof(Knot)) &&
        sz_impact == Py_ssize_t(sizeof(Impact)) &&
        o_dirty == Py_ssize_t(offsetof(Input, dirty_l)) &&
        o_dmg == Py_ssize_t(offsetof(Body, damage)) &&
        o_disc == Py_ssize_t(offsetof(Output, disc_transfer)) &&
        o_wat == Py_ssize_t(offsetof(Output, water)) &&
        o_rules_wat == Py_ssize_t(offsetof(Rules, water));
    if (ok) Py_RETURN_TRUE;
    Py_RETURN_FALSE;
}

static PyMethodDef methods[] = {
    {"check_layout", py_check_layout_all, METH_VARARGS, "Verify full grip20.native struct layout."},
    {"init_types", turbo_physics::py_init_types, METH_VARARGS, "Register Motion and TyreWork classes."},
    {"create_session", py_create_session, METH_VARARGS, "Create TurboSession C++ state capsule."},
    {"bind_step", py_bind_step, METH_VARARGS, "Bind step native buffers & grip20_step pointer."},
    {"fused_physics_commit", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_fused_physics_commit)), METH_FASTCALL, "Fused C++ control+prepare+grip20+publish+commit+tyre+weather+advance."},
    {"ers_update_v2", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_ers_update_v2)), METH_FASTCALL, "Exact C++ RaceERS._update_v2."},
    {"gp_prepare_fast", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_gp_prepare_fast)), METH_FASTCALL, "Fast C++ grand_prix.prepare for clean racing ticks."},
    {"bind_stewards", py_bind_stewards, METH_VARARGS, "Bind C++ RoadSpace/Defense/BluePairs engine."},
    {"blue_pairs_update", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_blue_pairs_update)), METH_FASTCALL, "Exact C++ BluePairs.update."},
    {"defense_review", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_defense_review)), METH_FASTCALL, "Exact C++ RoadSpace.sample+corners+near_misses+DefenseReview.review."},
    {"sporting_review_fast", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_sporting_review_fast)), METH_FASTCALL, "Fast-exact C++ SportingControl.review."},
    {"review_state", py_review_state, METH_O, "Return the rolling defense state for a handoff to Python."},
    {"sync_space_to_py", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_sync_space_to_py)), METH_FASTCALL, "Sync C++ RoadSpace to Python for rare contact space.hit()."},
    {"space_observe_dict", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_space_observe_dict)), METH_FASTCALL, "Fast C++ RoadSpace.observe returning Python dict."},
    {"encode_seat", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_encode_seat)), METH_FASTCALL, "Zero-dict C++ wire serializer."},
    {"decode_action", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_decode_action)), METH_FASTCALL, "Fast C++ direct action decoder."},
    {"tick_bots", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_tick_bots)), METH_FASTCALL, "Zero-Python-str C++ wire+bot+decode dispatch."},
    {"tick_bots_mt", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_tick_bots_mt)), METH_FASTCALL, "Safe multi-threaded C++ wire+bot+decode dispatch (DLL-grouped)."},
    {"bind_pit", py_bind_pit, METH_VARARGS, "Bind pit-lane machine/track tables."},
    {"pit_integrate", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_pit_integrate)), METH_FASTCALL, "Exact C++ pit-lane physics.integrate()."},
    {"film_update", reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(py_film_update)), METH_FASTCALL, "Exact C++ weather.Film.update()."},
    {"grid_publish", turbo_physics::py_grid_publish, METH_VARARGS, "Exact C++ grip20.Grid.publish."},
    {"tyre_update", turbo_physics::py_tyre_update, METH_VARARGS, "Exact C++ Tyres.update+refresh."},
    {"grid_prepare", turbo_physics::py_grid_prepare_v2, METH_VARARGS, "Exact C++ grip20.Grid.prepare."},
    {"control_batch", turbo_physics::py_control_batch, METH_VARARGS, "Exact C++ dynamics.control batch."},
    {nullptr, nullptr, 0, nullptr}
};

static PyModuleDef mod = {
    PyModuleDef_HEAD_INIT, "_turbojudge", nullptr, -1, methods, nullptr, nullptr, nullptr, nullptr
};

} // namespace

PyMODINIT_FUNC PyInit__turbojudge() {
    turbo::init_ucrt_math();
    turbo::K.init();
    turbo_physics::G.init();
    Py_AtExit(shutdown_bot_pool);
    return PyModule_Create(&mod);
}
