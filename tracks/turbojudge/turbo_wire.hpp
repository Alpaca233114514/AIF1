// TurboJudge: Zero-Dict C++17 Wire Serializer + C++ Action Decoder + Direct DLL Bot Dispatch.
// Observation encoding and command decoding for the supported sessions.
#pragma once

#include "turbo_common.hpp"
#include <cstdlib>

namespace turbo {

static constexpr int MAX_CARS = 32;

struct CpFrag {
    double s = 0.0;
    string pre;
    string post;
};

struct CarSnap {
    double s, left, v, lat_v, yaw, width, length, h_len, h_span, half_w;
    bool on_track;
};

struct PoseMini {
    double s, x, len;
    bool present;
};

struct StewardsEngine;
struct PitTrackC;

struct TurboSession {
    int n_cars = 0;
    int n_rows = 0;
    int n_cp = 0;
    double length = 0.0;
    double ds = 2.0;
    double entry = 0.0;
    double exit_m = 0.0;
    double side = -1.0;
    double exit_side = -1.0;
    double cap = 22.22;
    double transit = 0.0;
    double commit_m = 60.0;
    double deadline_pit = 60.0;
    double solid = 0.0;
    double entry_inner = 0.0;
    double space_extent = 0.0;

    bool is_weather = false;
    bool is_q = false;
    bool has_ers = false;
    bool is_ers_v1 = false;
    bool has_space = false;
    bool has_blue_pairs = false;
    bool has_penalties = true;
    bool service_review = false;
    bool optional_stop = false;
    bool race_safety = false;
    bool geometric_progress = true;
    bool balanced = true;
    bool has_water_cells = false;
    int q_attempts = 2;
    int q_cut = 0;
    int q_deadline = 4800;
    string q_stage;

    std::vector<double> rows_w;
    std::vector<string> rows_k_json;
    std::vector<string> rows_prev_item;
    std::vector<string> preview_cache;
    std::vector<CpFrag> cps;
    std::vector<string> box_json;
    string cap_json;
    string transit_json;
    string entry_inner_json;
    string energy_cap_json;
    std::vector<double> ers_lines;

    // Static JSON skeleton segments (exact key order matched at init)
    string seg_pre_turn;       // {"dry_softest":4,"physics":"grip-20","turn":
    string seg_after_seat;     // ,"track":"...","length":...,"vehicle_model":"...",[aero_model,][hot_start,]"control":
    string seg_after_control;  // ,"dt":0.1,"car":
    string seg_after_car;      // ,"stride":10.0,"cars":
    string seg_after_k;        // ,"checkpointCount":N,"nextCheckpoint":
    string seg_after_preview;  // ,"gates":[...],"rules":"...","step_ms":...,"first_ms":...,"match_ms":...
    string seg_mode_pre_lap;   // ,"mode":"...","total_laps":N,"lap":
    string seg_after_lap;      // ,"wear_scale":...,["optional_stop":true,]"pit_side":...,"hot_start":false
    string seg_driving_tail;   // ,"driving":"direct-1","reverse":true[,"ers":{...}]

    // Raw pointers to native grip20 ctypes arrays (validated via object identity in Python)
    const Input* in_ptr = nullptr;
    const Body* bd_ptr = nullptr;
    const Output* out_ptr = nullptr;
    const Rules* rules_ptr = nullptr;

    // Read-write native pointers & direct grip20_step C function pointer
    using Grip20StepFn = int (*)(const Sample*, int, double, const Rules*, const Machine*, Input*, Body*, Output*, int);
    const Sample* rows_native_ptr = nullptr;
    int rows_native_count = 0;
    Rules* rules_rw_ptr = nullptr;
    const Machine* machines_native_ptr = nullptr;
    Input* in_rw_ptr = nullptr;
    Input* start_in_ptr = nullptr;
    Body* bd_rw_ptr = nullptr;
    Body* start_bd_ptr = nullptr;
    Output* out_rw_ptr = nullptr;
    Grip20StepFn grip20_step_fn = nullptr;

    double mach_mass[MAX_CARS]{};
    double mach_cool[MAX_CARS]{};
    double mach_draw[MAX_CARS]{};
    double mach_scrub[MAX_CARS]{};
    bool has_machines = true;
    bool refined = true;
    bool coupled = true;
    bool endpoint_forces = false;
    bool multi = true;
    bool direct = true;
    bool wake = false;
    bool native_wake = true;
    bool progressive_grip = true;
    bool strategy = true;
    bool live_pit_penalties = true;
    bool current_physics = true;
    bool current_pits = true;
    bool sporting = true;
    bool separate_reviews = true;
    bool record_telemetry = false;
    bool ers_cur_version = true;
    double wear_scale = 1.0;
    double entry_depth = 12.0;
    bool has_recharge = false;
    int total_laps = 12;
    std::vector<uint8_t> straights_u8;
    double gates_arr[4]{};
    int n_gates = 0;
    double gearbox_speeds[8]{};

    // Per-tick cache
    int cached_turn = -1;
    string cached_control_json;
    string cached_cars_json;
    int cached_film_second = -999999;
    string cached_film_prefix;
    bool cached_ers_enabled = false;
    bool cached_vsc = false;

    string cached_q_prefix;
    string cached_q_cut_suffix;
    int cached_rank[MAX_CARS]{};
    int64_t cached_best_ms[MAX_CARS]{};
    bool cached_best_has[MAX_CARS]{};

    uint32_t cached_blue_mask[MAX_CARS]{};
    uint32_t cached_blue_pass[MAX_CARS]{};

    CarSnap snaps[MAX_CARS]{};
    PoseMini hist[2][MAX_CARS]{};
    bool has_hist2 = false;
    int prio_winner[MAX_CARS][MAX_CARS]{};
    uint32_t defended_mask = 0;

    // Native C++ Stewards (RoadSpace + DefenseReview + BluePairs)
    StewardsEngine* stewards = nullptr;
    PitTrackC* pit_track = nullptr;
    bool use_cpp_stewards = false;
    string static_green_control_json;

    // Reusable output buffers (per-seat for MT bot dispatch)
    string wire_buf;
    string wire_bufs[MAX_CARS];
    // Per-car splits JSON cache (splits grow only at sector boundaries)
    Py_ssize_t cached_splits_len[MAX_CARS]{};
    uint64_t cached_splits_last_bits[MAX_CARS]{};
    string cached_splits_json[MAX_CARS];

    // Inline track helpers matching game.py bit-for-bit
    inline int track_index(double s) const {
        int idx = int(std::floor(s / ds)) % n_rows;
        if (idx < 0) idx += n_rows;
        return idx;
    }

    inline double half_width(double s) const {
        const double u = s / ds;
        const double fi = std::floor(u);
        int i = int(fi) % n_rows;
        if (i < 0) i += n_rows;
        const double w = rows_w[i];
        if (!geometric_progress) return w;
        const int nxt = (i + 1 == n_rows) ? 0 : (i + 1);
        return w + (rows_w[nxt] - w) * (u - fi);
    }

    const string& get_preview(int p) {
        string& slot = preview_cache[p];
        if (slot.empty()) {
            slot.reserve(1024);
            slot.append("\"preview\":[");
            for (int k = 0; k < 155; k += 5) {
                if (k) slot.push_back(',');
                slot.append(rows_prev_item[(p + k) % n_rows]);
            }
            slot.push_back(']');
        }
        return slot;
    }

    inline double film_sample(double s, double left, double width) const {
        const double cpm = rules_ptr->cells_per_m;
        const double cell = s * cpm;
        const double fi = std::floor(cell);
        const int i = int(fi);
        const double t = cell - fi;
        const double denom = (0.6 * width > 1.0) ? (0.6 * width) : 1.0;
        double v = std::fabs(left) / denom;
        if (v > 1.0) v = 1.0;
        const int side_col = (left > 0.0) ? 2 : 0;
        const auto& r0 = rules_ptr->water[i & 63];
        const auto& r1 = rules_ptr->water[(i + 1) & 63];
        const double l0 = r0[1] + v * (r0[side_col] - r0[1]);
        const double l1 = r1[1] + v * (r1[side_col] - r1[1]);
        return l0 * (1.0 - t) + l1 * t;
    }

    inline double ers_detection_distance(double s) const {
        if (is_ers_v1 || ers_lines.size() == 1) {
            return py_mod(ers_lines[0] - s, length);
        }
        double best = py_mod(ers_lines[0] - s, length);
        for (size_t k = 1; k < ers_lines.size(); ++k) {
            double d = py_mod(ers_lines[k] - s, length);
            if (d < best) best = d;
        }
        return best;
    }
};

// Exact conflict() matching road_space.py L22-34 bit-for-bit
inline bool road_conflict(double ds, double dx, double vs, double vx, double length, double width) {
    double lo = 0.0, hi = 0.5;
    // Axis 0: (ds, vs, length)
    if (std::fabs(vs) < 1.e-9) {
        if (std::fabs(ds) > length) return false;
    } else {
        double a = (-length - ds) / vs;
        double b = (length - ds) / vs;
        if (a > b) std::swap(a, b);
        if (a > lo) lo = a;
        if (b < hi) hi = b;
        if (lo > hi) return false;
    }
    // Axis 1: (dx, vx, width)
    if (std::fabs(vx) < 1.e-9) {
        if (std::fabs(dx) > width) return false;
    } else {
        double a = (-width - dx) / vx;
        double b = (width - dx) / vx;
        if (a > b) std::swap(a, b);
        if (a > lo) lo = a;
        if (b < hi) hi = b;
        if (lo > hi) return false;
    }
    return true;
}

inline bool write_sensor_vec(string& buf, const char* key, const double* data, size_t stride_bytes, int n, int dec, bool is_part_damage) {
    // Exact bit-zero fast path (preserves -0.0 strictly since signbit != 0)
    bool all_pos_zero = true;
    for (int i = 0; i < n; ++i) {
        uint64_t bits;
        std::memcpy(&bits, reinterpret_cast<const char*>(data) + size_t(i) * stride_bytes, 8);
        if (bits != 0) { all_pos_zero = false; break; }
    }
    if (all_pos_zero) {
        buf.push_back(',');
        write_quote(buf, key);
        if (n == 4) { buf.append(":[0.0,0.0,0.0,0.0]", 18); return true; }
        if (n == 6) { buf.append(":[0.0,0.0,0.0,0.0,0.0,0.0]", 26); return true; }
        if (n == 3) { buf.append(":[0.0,0.0,0.0]", 14); return true; }
    }
    buf.push_back(',');
    write_quote(buf, key);
    buf.append(":[", 2);
    for (int i = 0; i < n; ++i) {
        if (i) buf.push_back(',');
        double x;
        std::memcpy(&x, reinterpret_cast<const char*>(data) + size_t(i) * stride_bytes, 8);
        if (!(std::fabs(x) < 1e9)) return false;
        double r = decimal_round(x, dec);
        if (is_part_damage) {
            r = (x >= 1.0) ? 1.0 : std::min(0.99999, r);
        }
        if (!write_float(buf, r)) return false;
    }
    buf.push_back(']');
    return true;
}

inline bool write_sensors_direct(string& buf, const TurboSession& S, int seat) {
    const Body& bd = S.bd_ptr[seat];
    const Input& inp = S.in_ptr[seat];
    const Output& out = S.out_ptr[seat];
    constexpr size_t WSTRIDE = sizeof(Wheel);
    if (!write_sensor_vec(buf, "brake_temp", &bd.wheel[0].disc, WSTRIDE, 4, 1, false)) return false;
    if (S.has_water_cells) {
        if (!write_sensor_vec(buf, "wheel_water", out.water, 8, 4, 5, false)) return false;
        if (!write_sensor_vec(buf, "aquaplane", out.aquaplane, 8, 4, 5, false)) return false;
    }
    if (!write_sensor_vec(buf, "part_damage", bd.damage, 8, 6, 5, true)) return false;
    if (!write_sensor_vec(buf, "dirty_air", &inp.dirty_l, 8, 3, 4, false)) return false;
    if (!write_sensor_vec(buf, "flat_spot", &bd.wheel[0].flat, WSTRIDE, 4, 5, false)) return false;
    if (!write_sensor_vec(buf, "graining", &bd.wheel[0].grain, WSTRIDE, 4, 5, false)) return false;
    if (!write_sensor_vec(buf, "blistering", &bd.wheel[0].blister, WSTRIDE, 4, 5, false)) return false;
    if (!write_sensor_vec(buf, "wheel_steer", out.toe, 8, 4, 5, false)) return false;
    if (!write_sensor_vec(buf, "camber", out.camber, 8, 4, 5, false)) return false;
    return true;
}

inline bool write_tyre_4(string& buf, const char* key, PyObject* lst, int dec) {
    if (!lst || !PyList_CheckExact(lst) || PyList_GET_SIZE(lst) != 4) return false;
    buf.push_back(',');
    write_quote(buf, key);
    buf.append(":[", 2);
    for (int i = 0; i < 4; ++i) {
        if (i) buf.push_back(',');
        PyObject* item = PyList_GET_ITEM(lst, i);
        double x = PyFloat_CheckExact(item) ? PyFloat_AS_DOUBLE(item) : PyFloat_AsDouble(item);
        if (!(std::fabs(x) < 1e9)) return false;
        if (!write_float(buf, decimal_round(x, dec))) return false;
    }
    buf.push_back(']');
    return true;
}

inline bool write_right_of_way(string& buf, const TurboSession& S, int i) {
    const CarSnap& a = S.snaps[i];
    uint32_t left = 0, right = 0, prot = 0, risk = 0, give = 0, earned = 0;
    const double span = a.h_span;
    double hi = a.half_w - span;
    double lo = -hi;
    if (a.on_track) {
        const double own_len = a.h_len;
        const double limit = S.space_extent;
        for (int j = 0; j < S.n_cars; ++j) {
            if (i == j) continue;
            const CarSnap& b = S.snaps[j];
            const double ds = b.s - a.s;
            if (std::fabs(ds) > 65.0) continue;
            const double speed = b.v - a.v;
            if ((ds > limit && ds + speed * 0.5 > limit) ||
                (ds < -limit && ds + speed * 0.5 < -limit) ||
                !b.on_track) {
                continue;
            }
            const double dx = b.left - a.left;
            const double len_ab = own_len + b.h_len;
            const double wid_ab = span + b.h_span;
            const uint32_t bit = 1u << j;
            if (road_conflict(ds, dx, speed, b.lat_v - a.lat_v, len_ab + 0.20, wid_ab + 0.20)) {
                risk |= bit;
            }
            if (std::fabs(ds) < len_ab) {
                if (dx >= 0.0) {
                    left |= bit;
                    const double cand = b.left - wid_ab - 0.20;
                    if (cand < hi) hi = cand;
                }
                if (dx <= 0.0) {
                    right |= bit;
                    const double cand = b.left + wid_ab + 0.20;
                    if (cand > lo) lo = cand;
                }
                if (S.has_hist2) {
                    const PoseMini& p0a = S.hist[0][i];
                    const PoseMini& p0b = S.hist[0][j];
                    const PoseMini& p1a = S.hist[1][i];
                    const PoseMini& p1b = S.hist[1][j];
                    if (p0a.present && p0b.present && p1a.present && p1b.present) {
                        if ((p0a.len + p0b.len - std::fabs(p0a.s - p0b.s) >= 1.0) &&
                            (p1a.len + p1b.len - std::fabs(p1a.s - p1b.s) >= 1.0)) {
                            const int s0 = (p0b.x > p0a.x) ? 1 : -1;
                            const int s1 = (p1b.x > p1a.x) ? 1 : -1;
                            if (s0 == s1) prot |= bit;
                        }
                    }
                }
            }
            const int w = S.prio_winner[i][j];
            if (w >= 0) {
                if (w == i) earned |= bit;
                else give |= bit;
            }
        }
    }
    buf.append("{\"left_mask\":"); write_uint(buf, left);
    buf.append(",\"right_mask\":"); write_uint(buf, right);
    buf.append(",\"protected_mask\":"); write_uint(buf, prot);
    buf.append(",\"risk_mask\":"); write_uint(buf, risk);
    buf.append(",\"give_room_mask\":"); write_uint(buf, give);
    buf.append(",\"priority_mask\":"); write_uint(buf, earned);
    buf.append(",\"min_left\":"); if (!write_float(buf, decimal_round(lo, 4))) return false;
    buf.append(",\"max_left\":"); if (!write_float(buf, decimal_round(hi, 4))) return false;
    buf.append(",\"defense_used\":"); write_bool(buf, (S.defended_mask & (1u << i)) != 0);
    buf.push_back('}');
    return true;
}

// PitControl.pending exposes committed tickets until service finishes.
inline bool is_pending_status(PyObject* status) {
    return str_eq(status, K.PENDING, "PENDING") ||
           str_eq(status, K.COMMITTED, "COMMITTED") ||
           str_eq(status, K.SERVING, "SERVING");
}

// Refresh once-per-tick shared caches (control, cars, road_space snapshot, blue_pairs, film prefix, Q header)
inline bool refresh_tick_cache(TurboSession& S, PyObject* g, int turn,
                               PyObject* cars_list, PyObject* pits_list, PyObject* tickets_list,
                               PyObject* control_obj, PyObject* previous_list) {
    S.cached_turn = turn;

    // 1. VSC flag
    PyObject* vsc_obj = PyObject_GetAttrString(control_obj, "vsc");
    S.cached_vsc = (vsc_obj && PyObject_IsTrue(vsc_obj) > 0);
    Py_XDECREF(vsc_obj);

    // 2. control JSON (fast static path on clean green ticks when C++ stewards active)
    bool used_fast_ctrl = false;
    if (S.use_cpp_stewards && !S.cached_vsc && !S.static_green_control_json.empty()) {
        PyObject* ending = PyObject_GetAttrString(control_obj, "ending");
        PyObject* zones = PyObject_GetAttrString(control_obj, "zones");
        PyObject* trev = PyObject_GetAttrString(control_obj, "tick_reviews");
        PyObject* duels = PyObject_GetAttrString(control_obj, "duels");
        PyObject* dpend = (duels && duels != Py_None) ? PyObject_GetAttrString(duels, "pending") : nullptr;
        PyObject* bp = S.has_blue_pairs ? PyObject_GetAttrString(g, "blue_pairs") : nullptr;
        PyObject* bpa = bp ? PyObject_GetAttrString(bp, "active") : nullptr;
        PyObject* bpg = bp ? PyObject_GetAttrString(bp, "guarded") : nullptr;
        bool clean = (!ending || PyLong_AsLongLong(ending) == 0)
                  && (!zones || PyDict_Size(zones) == 0)
                  && (!trev || PyList_GET_SIZE(trev) == 0)
                  && (!dpend || PyDict_Size(dpend) == 0)
                  && (!bpa || PySet_GET_SIZE(bpa) == 0)
                  && (!bpg || PySet_GET_SIZE(bpg) == 0);
        Py_XDECREF(ending); Py_XDECREF(zones); Py_XDECREF(trev); Py_XDECREF(duels); Py_XDECREF(dpend);
        Py_XDECREF(bp); Py_XDECREF(bpa); Py_XDECREF(bpg);
        if (clean) {
            S.cached_control_json = S.static_green_control_json;
            used_fast_ctrl = true;
        }
    }
    if (!used_fast_ctrl) {
        PyObject* ctrl_state = PyObject_CallMethod(control_obj, "state", nullptr);
        if (!ctrl_state) return false;
        S.cached_control_json.clear();
        bool ok_ctrl = write_pyobj(S.cached_control_json, ctrl_state, 0);
        Py_DECREF(ctrl_state);
        if (!ok_ctrl) return false;
    }

    // 3. Qualifying shared fields
    if (S.is_q) {
        PyObject* order_list = PyObject_GetAttrString(g, "order");
        PyObject* best_list = PyObject_GetAttrString(g, "best");
        PyObject* queue_list = PyObject_GetAttrString(g, "queue");
        PyObject* next_rel_obj = PyObject_GetAttrString(g, "next_release");
        if (!order_list || !best_list || !queue_list || !next_rel_obj) {
            Py_XDECREF(order_list); Py_XDECREF(best_list); Py_XDECREF(queue_list); Py_XDECREF(next_rel_obj);
            return false;
        }
        int next_rel = int(PyLong_AsLongLong(next_rel_obj));
        for (int r = 0; r < S.n_cars; ++r) {
            int seat_id = int(PyLong_AsLongLong(PyList_GET_ITEM(order_list, r)));
            S.cached_rank[seat_id] = r + 1;
            PyObject* b = PyList_GET_ITEM(best_list, r);
            if (b == Py_None) { S.cached_best_has[r] = false; S.cached_best_ms[r] = 0; }
            else { S.cached_best_has[r] = true; S.cached_best_ms[r] = PyLong_AsLongLong(b); }
        }
        S.cached_q_prefix.clear();
        S.cached_q_prefix.append(",\"qualifying\":{\"stage\":");
        write_quote(S.cached_q_prefix, S.q_stage);
        S.cached_q_prefix.append(",\"remaining_ms\":");
        write_int(S.cached_q_prefix, int64_t(std::max(0, S.q_deadline - turn)) * 100);
        S.cached_q_prefix.append(",\"queue\":");
        if (!write_pyobj(S.cached_q_prefix, queue_list, 0)) {
            Py_DECREF(order_list); Py_DECREF(best_list); Py_DECREF(queue_list); Py_DECREF(next_rel_obj);
            return false;
        }
        S.cached_q_prefix.append(",\"next_release_ms\":");
        write_int(S.cached_q_prefix, int64_t(std::max(0, next_rel - turn)) * 100);
        S.cached_q_prefix.append(",\"best_ms\":");

        S.cached_q_cut_suffix.clear();
        if (S.q_cut > 0) {
            int cut_seat = int(PyLong_AsLongLong(PyList_GET_ITEM(order_list, S.q_cut - 1)));
            S.cached_q_cut_suffix.append(",\"advance\":");
            write_int(S.cached_q_cut_suffix, S.q_cut);
            S.cached_q_cut_suffix.append(",\"cut_ms\":");
            if (S.cached_best_has[cut_seat]) write_int(S.cached_q_cut_suffix, S.cached_best_ms[cut_seat]);
            else S.cached_q_cut_suffix.append("null", 4);
        }
        Py_DECREF(order_list); Py_DECREF(best_list); Py_DECREF(queue_list); Py_DECREF(next_rel_obj);
    }

    // 4. Weather film prefix + ERS enabled flag
    if (S.is_weather) {
        PyObject* film = PyObject_GetAttrString(g, "film");
        if (!film) return false;
        PyObject* sec_obj = PyObject_GetAttrString(film, "second");
        int sec = int(PyLong_AsLongLong(sec_obj));
        Py_DECREF(sec_obj);
        if (sec != S.cached_film_second) {
            S.cached_film_second = sec;
            PyObject* pref = PyObject_GetAttrString(film, "prefix");
            string_view sv;
            if (!pref || !ascii_view(pref, sv)) { Py_XDECREF(pref); Py_DECREF(film); return false; }
            S.cached_film_prefix.assign(sv.data(), sv.size());
            Py_DECREF(pref);
        }
        if (S.has_ers) {
            if (S.cached_vsc) {
                S.cached_ers_enabled = false;
            } else {
                PyObject* avg_obj = PyObject_GetAttrString(film, "average");
                double avg = PyFloat_AsDouble(avg_obj);
                Py_DECREF(avg_obj);
                if (avg >= 0.1) {
                    S.cached_ers_enabled = false;
                } else {
                    PyObject* rain_tup = PyObject_GetAttrString(film, "rain");
                    bool any_rain = false;
                    if (rain_tup && PyTuple_CheckExact(rain_tup)) {
                        Py_ssize_t rn = PyTuple_GET_SIZE(rain_tup);
                        for (Py_ssize_t k = 0; k < rn; ++k) {
                            if (PyLong_AsLongLong(PyTuple_GET_ITEM(rain_tup, k)) != 0) { any_rain = true; break; }
                        }
                    }
                    Py_XDECREF(rain_tup);
                    S.cached_ers_enabled = !any_rain;
                }
            }
        }
        Py_DECREF(film);
    }

    // 5. Blue pairs masks
    if (S.has_blue_pairs && !S.use_cpp_stewards) {
        PyObject* bp = PyObject_GetAttrString(g, "blue_pairs");
        PyObject* ml = bp ? PyObject_GetAttrString(bp, "mask") : nullptr;
        PyObject* pl = bp ? PyObject_GetAttrString(bp, "passable") : nullptr;
        if (!ml || !pl) { Py_XDECREF(bp); Py_XDECREF(ml); Py_XDECREF(pl); return false; }
        for (int i = 0; i < S.n_cars; ++i) {
            S.cached_blue_mask[i] = uint32_t(PyLong_AsUnsignedLong(PyList_GET_ITEM(ml, i)));
            S.cached_blue_pass[i] = uint32_t(PyLong_AsUnsignedLong(PyList_GET_ITEM(pl, i)));
        }
        Py_DECREF(ml); Py_DECREF(pl); Py_DECREF(bp);
    }

    // 6. CarSnap[n_cars] + shared "cars":[...] JSON (ONE pass over n_cars)
    S.cached_cars_json.clear();
    S.cached_cars_json.reserve(4096);
    S.cached_cars_json.push_back('[');
    for (int i = 0; i < S.n_cars; ++i) {
        if (i) S.cached_cars_json.push_back(',');
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        PyObject* p = PyList_GET_ITEM(pits_list, i);
        PyObject* tlist = PyList_GET_ITEM(tickets_list, i);

        const double s = dict_dbl(c, K.s);
        const double left = dict_dbl(c, K.left);
        const double v = dict_dbl(c, K.v);
        const double len = dict_dbl(c, K.length);
        const double wid = dict_dbl(c, K.width);

        if (S.has_space) {
            CarSnap& sn = S.snaps[i];
            sn.s = s; sn.left = left; sn.v = v;
            sn.lat_v = dict_dbl(c, K.lateral_v);
            sn.yaw = dict_dbl(c, K.yaw);
            sn.width = wid; sn.length = len;
            const double cy = std::fabs(py_cos(sn.yaw));
            const double sy = std::fabs(py_sin(sn.yaw));
            sn.h_span = 0.5 * (cy * wid + sy * len);
            sn.h_len = 0.5 * (cy * len + sy * wid);
            sn.half_w = S.half_width(s);
            sn.on_track = car_on_track(c);
        }

        double s_pub = s;
        double v_pub = v;
        if (S.race_safety) {
            s_pub = decimal_round(s, 1);
            double v_prev = v;
            if (previous_list && PyList_CheckExact(previous_list) && PyList_GET_SIZE(previous_list) == S.n_cars) {
                v_prev = dict_dbl(PyList_GET_ITEM(previous_list, i), K.v);
            }
            double dv = v - v_prev;
            if (dv > 0.0) {
                double lag = dv * 0.5;
                if (lag > 0.5) lag = 0.5;
                v_pub -= lag;
            }
            v_pub = decimal_round(v_pub, 0);
        }

        string& b = S.cached_cars_json;
        b.append("{\"s\":"); if (!write_float(b, s_pub)) return false;
        b.append(",\"left\":"); if (!write_float(b, left)) return false;
        b.append(",\"v\":"); if (!write_float(b, v_pub)) return false;
        b.append(",\"length\":"); if (!write_float(b, len)) return false;
        b.append(",\"width\":"); if (!write_float(b, wid)) return false;
        b.append(",\"flag\":"); if (!write_pyobj(b, PyDict_GetItem(c, K.flag))) return false;
        b.append(",\"finish\":"); if (!write_pyobj(b, PyDict_GetItem(c, K.finish))) return false;
        b.append(",\"lap\":"); write_int(b, dict_int(c, K.lap));
        b.append(",\"completed\":"); write_int(b, dict_int(c, K.completed));
        b.append(",\"last_lap\":"); if (!write_pyobj(b, PyDict_GetItem(c, K.last_lap))) return false;
        b.append(",\"compound\":"); if (!write_pyobj(b, PyDict_GetItem(c, K.compound))) return false;
        b.append(",\"age\":"); write_int(b, dict_int(c, K.age));
        b.append(",\"lane\":"); if (!write_pyobj(b, PyDict_GetItem(c, K.lane))) return false;
        b.append(",\"stops\":"); write_int(b, dict_int(c, K.stops));
        b.append(",\"strikes\":"); write_int(b, dict_int(c, K.strikes));
        b.append(",\"reason\":"); if (!write_pyobj(b, PyDict_GetItem(c, K.reason))) return false;
        if (S.has_penalties) {
            b.append(",\"penalty_s\":");
            if (!write_pyobj(b, PyDict_GetItem(c, K.penalty_s))) return false;
        }
        // Protected corridor fields (COMMITTED or EXIT_LANE; CLEARED excluded because balanced=True)
        PyObject* ph = PyDict_GetItem(p, K.phase);
        const bool is_exit_lane = str_eq(ph, K.EXIT_LANE, "EXIT_LANE");
        const bool is_committed = !is_exit_lane && str_eq(ph, K.COMMITTED, "COMMITTED");
        if (is_exit_lane || is_committed) {
            b.append(",\"phase\":");
            write_quote(b, is_exit_lane ? "EXIT_LANE" : "COMMITTED");
            b.append(",\"corridor\":");
            write_quote(b, is_exit_lane ? "EXIT" : "ENTRY");
            b.append(",\"corridor_range\":[");
            PyObject* pline_obj = PyDict_GetItem(p, K.line);
            const bool pline_int = pline_obj && PyLong_CheckExact(pline_obj);
            const double pline = pline_int ? double(PyLong_AsLongLong(pline_obj)) : dict_dbl(p, K.line);
            if (is_exit_lane) {
                if (pline_int && std::floor(S.exit_m) == S.exit_m) write_int(b, int64_t(pline) + int64_t(S.exit_m));
                else if (!write_float(b, pline + S.exit_m)) return false;
                b.push_back(',');
                if (pline_int && std::floor(S.solid) == S.solid) write_int(b, int64_t(pline) + int64_t(S.solid));
                else if (!write_float(b, pline + S.solid)) return false;
            } else {
                PyObject* gs_obj = PyDict_GetItem(p, K.guide_s);
                if (!write_pyobj(b, gs_obj)) return false;
                b.push_back(',');
                if (pline_int && std::floor(S.entry) == S.entry) write_int(b, int64_t(pline) + int64_t(S.entry));
                else if (!write_float(b, pline + S.entry)) return false;
            }
            b.push_back(']');
        }
        b.append(",\"penalties\":[");
        Py_ssize_t nt = PyList_GET_SIZE(tlist);
        bool first_pen = true;
        for (Py_ssize_t k = 0; k < nt; ++k) {
            PyObject* t = PyList_GET_ITEM(tlist, k);
            PyObject* st = PyDict_GetItem(t, K.status);
            if (is_pending_status(st)) {
                if (!first_pen) b.push_back(',');
                first_pen = false;
                if (!write_pyobj(b, PyDict_GetItem(t, K.type))) return false;
            }
        }
        b.push_back(']');
        if (S.is_q) {
            b.append(",\"lap_type\":"); if (!write_pyobj(b, PyDict_GetItem(c, K.lap_type))) return false;
            b.append(",\"best_ms\":");
            if (S.cached_best_has[i]) write_int(b, S.cached_best_ms[i]);
            else b.append("null", 4);
            b.append(",\"rank\":"); write_int(b, S.cached_rank[i]);
            b.append(",\"attempts_left\":"); write_int(b, dict_int(c, K.attempts_left));
        }
        b.push_back('}');
    }
    S.cached_cars_json.push_back(']');

    // 7. Extract road_space.history[-2:], space.priority, weaving.defended ONCE per tick
    if (S.has_space && !S.use_cpp_stewards) {
        PyObject* space_obj = PyObject_GetAttrString(control_obj, "space");
        PyObject* weaving_obj = PyObject_GetAttrString(control_obj, "weaving");
        if (!space_obj || !weaving_obj) { Py_XDECREF(space_obj); Py_XDECREF(weaving_obj); return false; }

        // history[-2:]
        PyObject* hist_obj = PyObject_GetAttrString(space_obj, "history");
        Py_ssize_t hlen = hist_obj ? PyObject_Length(hist_obj) : 0;
        S.has_hist2 = (hlen >= 2);
        if (S.has_hist2) {
            for (int slot = 0; slot < 2; ++slot) {
                for (int c_i = 0; c_i < S.n_cars; ++c_i) S.hist[slot][c_i].present = false;
                PyObject* idx_obj = PyLong_FromSsize_t(hlen - 2 + slot);
                PyObject* row_dict = PyObject_GetItem(hist_obj, idx_obj);
                Py_DECREF(idx_obj);
                if (row_dict && PyDict_CheckExact(row_dict)) {
                    PyObject *k, *val;
                    Py_ssize_t pos = 0;
                    while (PyDict_Next(row_dict, &pos, &k, &val)) {
                        int seat = int(PyLong_AsLongLong(k));
                        if (seat >= 0 && seat < S.n_cars) {
                            PyObject* ps = PyObject_GetAttr(val, K.s);
                            PyObject* px = PyObject_GetAttr(val, K.x);
                            PyObject* pl = PyObject_GetAttr(val, K.length);
                            S.hist[slot][seat] = {PyFloat_AS_DOUBLE(ps), PyFloat_AS_DOUBLE(px), PyFloat_AS_DOUBLE(pl), true};
                            Py_DECREF(ps); Py_DECREF(px); Py_DECREF(pl);
                        }
                    }
                }
                Py_XDECREF(row_dict);
            }
        }
        Py_XDECREF(hist_obj);

        // priority dict
        for (int a = 0; a < S.n_cars; ++a)
            for (int b = 0; b < S.n_cars; ++b)
                S.prio_winner[a][b] = -1;
        PyObject* prio_dict = PyObject_GetAttrString(space_obj, "priority");
        if (prio_dict && PyDict_CheckExact(prio_dict) && PyDict_Size(prio_dict) > 0) {
            PyObject *k, *val;
            Py_ssize_t pos = 0;
            while (PyDict_Next(prio_dict, &pos, &k, &val)) {
                int i0 = int(PyLong_AsLongLong(PyTuple_GET_ITEM(k, 0)));
                int i1 = int(PyLong_AsLongLong(PyTuple_GET_ITEM(k, 1)));
                int win = int(PyLong_AsLongLong(PyTuple_GET_ITEM(val, 0)));
                if (i0 >= 0 && i0 < S.n_cars && i1 >= 0 && i1 < S.n_cars) {
                    S.prio_winner[i0][i1] = win;
                    S.prio_winner[i1][i0] = win;
                }
            }
        }
        Py_XDECREF(prio_dict);

        // weaving.defended dict
        S.defended_mask = 0;
        PyObject* def_dict = PyObject_GetAttrString(weaving_obj, "defended");
        if (def_dict && PyDict_CheckExact(def_dict) && PyDict_Size(def_dict) > 0) {
            PyObject *k, *val;
            Py_ssize_t pos = 0;
            while (PyDict_Next(def_dict, &pos, &k, &val)) {
                int seat = int(PyLong_AsLongLong(k));
                if (seat >= 0 && seat < S.n_cars) S.defended_mask |= (1u << seat);
            }
        }
        Py_XDECREF(def_dict);
        Py_DECREF(space_obj);
        Py_DECREF(weaving_obj);
    }
    return true;
}

// Write exact JSON wire for seat `i` straight into *out_buf_ptr (or S.wire_buf; ends with '\n', zero Python dicts created)
inline bool encode_seat_to_buf(TurboSession& S, PyObject* /*g*/, int turn, int i,
                               PyObject* cars_list, PyObject* pits_list, PyObject* tickets_list,
                               PyObject* rubber_list, PyObject* stock_list,
                               PyObject* ers_eligible, PyObject* ers_chasing,
                               string* out_buf_ptr = nullptr) {
    PyObject* c = PyList_GET_ITEM(cars_list, i);
    PyObject* p = PyList_GET_ITEM(pits_list, i);
    PyObject* tlist = PyList_GET_ITEM(tickets_list, i);
    PyObject* rubber = PyList_GET_ITEM(rubber_list, i);
    PyObject* stock = PyList_GET_ITEM(stock_list, i);

    const double s = dict_dbl(c, K.s);
    const double actual_left = dict_dbl(c, K.left);
    const int64_t completed = dict_int(c, K.completed);
    const int64_t lap_num = dict_int(c, K.lap);
    const int64_t passed = dict_int(c, K.passed);
    PyObject* lane_obj = PyDict_GetItem(c, K.lane);
    const bool on_track_lane = str_eq(lane_obj, K.TRACK, "TRACK");

    string& buf = out_buf_ptr ? *out_buf_ptr : S.wire_buf;
    buf.clear();
    if (buf.capacity() < 12288) buf.reserve(12288);

    // 1..6: prefix + turn + seat + track/length/vm + control + dt + "car":
    buf.append(S.seg_pre_turn);
    write_int(buf, turn);
    buf.append(",\"seat\":", 8);
    write_int(buf, i);
    buf.append(S.seg_after_seat);
    buf.append(S.cached_control_json);
    buf.append(S.seg_after_control);

    // 8: "car":{ ... } directly from g.cars[i] (ZERO dict copy)
    buf.push_back('{');
    PyObject *key, *val;
    Py_ssize_t pos = 0;
    bool first = true;
    while (PyDict_Next(c, &pos, &key, &val)) {
        if (key == K.wheel_grip || key == K.line_target) continue;
        string_view ks;
        if (!ascii_view(key, ks)) return false;
        if (ks == "wheel_grip" || ks == "line_target") continue;
        if (!first) buf.push_back(',');
        first = false;
        write_quote(buf, ks);
        buf.push_back(':');
        if (!on_track_lane && (key == K.left || ks == "left")) {
            buf.append("0.0", 3);
        } else if ((key == K.splits || ks == "splits") && PyList_CheckExact(val)) {
            const Py_ssize_t slen = PyList_GET_SIZE(val);
            if (slen == 0) {
                buf.append("[]", 2);
                S.cached_splits_len[i] = 0;
                S.cached_splits_json[i].clear();
            } else {
                PyObject* last_item = PyList_GET_ITEM(val, slen - 1);
                uint64_t lbits = 0;
                bool is_flt = PyFloat_CheckExact(last_item);
                if (is_flt) {
                    double dv = PyFloat_AS_DOUBLE(last_item);
                    std::memcpy(&lbits, &dv, 8);
                }
                if (is_flt && slen == S.cached_splits_len[i] &&
                    lbits == S.cached_splits_last_bits[i] && !S.cached_splits_json[i].empty()) {
                    buf.append(S.cached_splits_json[i]);
                } else {
                    const size_t start_off = buf.size();
                    if (!write_pyobj(buf, val, 1)) return false;
                    if (is_flt) {
                        S.cached_splits_len[i] = slen;
                        S.cached_splits_last_bits[i] = lbits;
                        S.cached_splits_json[i].assign(buf, start_off, buf.size() - start_off);
                    }
                }
            }
        } else {
            if (!write_pyobj(buf, val, 1)) return false;
        }
    }

    // tyres (directly from g.rubber[i] attributes, no grip)
    {
        PyObject* tname = PyObject_GetAttr(rubber, K.name);
        PyObject* tdist = PyObject_GetAttr(rubber, K.distance);
        PyObject* tlife = PyObject_GetAttr(rubber, K.life);
        PyObject* tskin = PyObject_GetAttr(rubber, K.skin);
        PyObject* tcore = PyObject_GetAttr(rubber, K.core);
        PyObject* tdmg = PyObject_GetAttr(rubber, K.damage);
        bool ok = (tname && tdist && tlife && tskin && tcore && tdmg);
        if (ok) {
            buf.append(",\"tyres\":{\"compound\":");
            ok = write_pyobj(buf, tname);
            if (ok) {
                buf.append(",\"distance\":");
                double dval = PyFloat_CheckExact(tdist) ? PyFloat_AS_DOUBLE(tdist) : PyFloat_AsDouble(tdist);
                ok = (std::fabs(dval) < 1e9) && write_float(buf, decimal_round(dval, 2));
            }
            if (ok) ok = write_tyre_4(buf, "life", tlife, 5);
            if (ok) ok = write_tyre_4(buf, "temperature", tskin, 1);
            if (ok) ok = write_tyre_4(buf, "core", tcore, 1);
            if (ok) ok = write_tyre_4(buf, "damage", tdmg, 5);
            buf.push_back('}');
        }
        Py_XDECREF(tname); Py_XDECREF(tdist); Py_XDECREF(tlife);
        Py_XDECREF(tskin); Py_XDECREF(tcore); Py_XDECREF(tdmg);
        if (!ok) return false;
    }

    // available_sets
    buf.append(",\"available_sets\":{\"SOFT\":");
    write_int(buf, PyLong_AsLongLong(PyList_GET_ITEM(stock, 0)));
    buf.append(",\"MEDIUM\":");
    write_int(buf, PyLong_AsLongLong(PyList_GET_ITEM(stock, 1)));
    buf.append(",\"HARD\":");
    write_int(buf, PyLong_AsLongLong(PyList_GET_ITEM(stock, 2)));
    if (S.is_weather) {
        buf.append(",\"INTER\":");
        write_int(buf, PyLong_AsLongLong(PyList_GET_ITEM(stock, 4)));
        buf.append(",\"WET\":");
        write_int(buf, PyLong_AsLongLong(PyList_GET_ITEM(stock, 5)));
    }
    buf.push_back('}');

    // pit (exact key order; skips edge/conflict/guide/merge that direct._observe discards)
    {
        PyObject* ph = PyDict_GetItem(p, K.phase);
        const bool is_committed = str_eq(ph, K.COMMITTED, "COMMITTED");
        const bool is_exit_or_merge = str_eq(ph, K.EXIT_LANE, "EXIT_LANE") || str_eq(ph, K.MERGING, "MERGING");
        const double pline = dict_dbl(p, K.line);
        const double entry_dist = on_track_lane
            ? ((double(completed + 1) * S.length + S.entry) - s)
            : ((pline + S.entry) - s);

        // Find oldest(i) and bound(i) from tickets[i]
        PyObject* oldest_t = nullptr;
        PyObject* bound_t = nullptr;
        Py_ssize_t nt = PyList_GET_SIZE(tlist);
        if (nt > 0) {
            if (on_track_lane && !is_committed && !S.cached_vsc) {
                for (Py_ssize_t k = 0; k < nt; ++k) {
                    PyObject* t = PyList_GET_ITEM(tlist, k);
                    if (!str_eq(PyDict_GetItem(t, K.type), K.TIME, "TIME") &&
                        str_eq(PyDict_GetItem(t, K.status), K.PENDING, "PENDING")) {
                        oldest_t = t;
                        break;
                    }
                }
            }
            if (oldest_t) {
                bound_t = oldest_t;
            } else {
                PyObject* pid = PyDict_GetItem(p, K.penalty_id);
                if (pid && pid != Py_None) {
                    int64_t pid_v = PyLong_AsLongLong(pid);
                    for (Py_ssize_t k = 0; k < nt; ++k) {
                        PyObject* t = PyList_GET_ITEM(tlist, k);
                        if (dict_int(t, K.id, -1) == pid_v) { bound_t = t; break; }
                    }
                }
            }
        }
        PyObject* purp_obj = oldest_t ? PyDict_GetItem(oldest_t, K.type) : PyDict_GetItem(p, K.purpose);
        PyObject* pen_id_obj = oldest_t ? PyDict_GetItem(oldest_t, K.id) : PyDict_GetItem(p, K.penalty_id);
        const int mandatory = (oldest_t != nullptr || (is_committed && !str_eq(PyDict_GetItem(p, K.purpose), K.NORMAL, "NORMAL"))) ? 1 : 0;

        buf.append(",\"pit\":{\"state\":");
        if (!write_pyobj(buf, lane_obj)) return false;
        buf.append(",\"requested\":"); write_int(buf, dict_int(p, K.request));
        buf.append(",\"wait\":"); write_int(buf, dict_int(p, K.wait));
        buf.append(",\"entry_distance\":"); if (!write_float(buf, entry_dist)) return false;
        buf.append(",\"speed_limit\":"); buf.append(S.cap_json);
        buf.append(",\"transit\":"); buf.append(S.transit_json);
        buf.append(",\"box\":"); buf.append(S.box_json[i]);
        buf.append(",\"serving\":"); write_int(buf, dict_int(p, K.serving));
        if (S.service_review) {
            buf.append(",\"repair\":"); write_int(buf, dict_int(p, K.repair));
        }
        buf.append(",\"phase\":"); if (!write_pyobj(buf, ph)) return false;
        buf.append(",\"purpose\":"); if (!write_pyobj(buf, purp_obj)) return false;
        buf.append(",\"side\":"); write_int(buf, int64_t(is_exit_or_merge ? S.exit_side : S.side));
        buf.append(",\"penalty_id\":"); if (!write_pyobj(buf, pen_id_obj)) return false;
        buf.append(",\"denial\":"); if (!write_pyobj(buf, PyDict_GetItem(p, K.denial))) return false;
        buf.append(",\"controller\":"); write_quote(buf, on_track_lane ? "DRIVER" : "CONTROLLER");
        buf.append(",\"ghost\":"); write_bool(buf, dict_bool(c, K.ghost));
        buf.append(",\"min_offset\":"); buf.append(S.entry_inner_json);
        buf.append(",\"distances\":{\"deadline\":");
        if (!write_float(buf, entry_dist - S.deadline_pit)) return false;
        buf.append(",\"commit\":");
        if (!write_float(buf, entry_dist - S.commit_m)) return false;
        buf.append(",\"speed_start\":");
        if (!write_float(buf, entry_dist)) return false;
        buf.append("},\"mandatory\":");
        write_int(buf, mandatory);
        if (bound_t) {
            buf.append(",\"crossings_remaining\":");
            if (!write_pyobj(buf, PyDict_GetItem(bound_t, K.crossings_remaining))) return false;
        }
        if (!on_track_lane) {
            buf.append(",\"release\":"); if (!write_pyobj(buf, PyDict_GetItem(p, K.release))) return false;
            buf.append(",\"handoff_distance\":");
            if (!write_float(buf, (pline + S.exit_m) - s)) return false;
        }
        buf.push_back('}');
    }

    // lane_offset (inserted right after pit when lane != "TRACK")
    if (!on_track_lane) {
        buf.append(",\"lane_offset\":");
        if (!write_float(buf, actual_left)) return false;
    }

    // pending_penalties
    buf.append(",\"pending_penalties\":[");
    {
        Py_ssize_t nt = PyList_GET_SIZE(tlist);
        bool first_p = true;
        for (Py_ssize_t k = 0; k < nt; ++k) {
            PyObject* t = PyList_GET_ITEM(tlist, k);
            PyObject* st = PyDict_GetItem(t, K.status);
            if (is_pending_status(st)) {
                if (!first_p) buf.push_back(',');
                first_p = false;
                if (!write_pyobj(buf, t, 1)) return false;
            }
        }
    }
    buf.push_back(']');

    // Direct C-buffer sensors (zero Python objects)
    if (!write_sensors_direct(buf, S, i)) return false;

    // ERS per-car fields
    if (S.has_ers) {
        const bool car_ers_racing =
            car_running(c) && on_track_lane && !dict_bool(c, K.ghost) &&
            dict_int(c, K.gear) != -1 && str_eq(PyDict_GetItem(c, K.race_flag), K.GREEN, "GREEN");
        const bool elig = ers_eligible && PyObject_IsTrue(PyList_GET_ITEM(ers_eligible, i)) > 0;
        const bool chas = ers_chasing && PyObject_IsTrue(PyList_GET_ITEM(ers_chasing, i)) > 0;
        const bool ov_avail = elig && S.cached_ers_enabled && car_ers_racing;
        const bool ch_avail = chas && S.cached_ers_enabled && car_ers_racing;
        const bool ov_active = dict_bool(c, K.overtake);
        buf.append(",\"energy_capacity_kj\":");
        buf.append(S.energy_cap_json);
        buf.append(",\"overtake_available\":");
        write_bool(buf, ov_avail);
        buf.append(",\"chase_available\":");
        write_bool(buf, ch_avail);
        buf.append(",\"overtake_active\":");
        write_bool(buf, ov_active);
        buf.append(",\"detection_distance\":");
        if (!write_float(buf, S.ers_detection_distance(s))) return false;
    }

    // End of "car" object -> "stride", "cars", "halfWidth", "curvature"
    buf.push_back('}');
    buf.append(S.seg_after_car);
    buf.append(S.cached_cars_json);

    const int p_idx = S.track_index(s);
    const double hw = S.has_space ? S.snaps[i].half_w : S.half_width(s);
    buf.append(",\"halfWidth\":"); if (!write_float(buf, hw)) return false;
    buf.append(",\"curvature\":"); buf.append(S.rows_k_json[p_idx]);

    // checkpointCount + nextCheckpoint
    buf.append(S.seg_after_k);
    if (passed >= 0 && passed < S.n_cp) {
        const CpFrag& cp = S.cps[passed];
        buf.append(cp.pre);
        // Exact Python addition order: (gate["s"] - c["s"]) + self.length * c["completed"]
        const double dist = (cp.s - s) + S.length * double(completed);
        if (!write_float(buf, dist)) return false;
        buf.append(cp.post);
    } else {
        buf.append("null", 4);
    }

    // preview + gates/rules/budgets
    buf.push_back(',');
    buf.append(S.get_preview(p_idx));
    buf.append(S.seg_after_preview);

    // right_of_way
    if (S.has_space) {
        buf.append(",\"right_of_way\":");
        if (!write_right_of_way(buf, S, i)) return false;
    }

    // mode, total_laps, lap, wear_scale, [optional_stop], pit_side, hot_start
    buf.append(S.seg_mode_pre_lap);
    write_int(buf, lap_num);
    buf.append(S.seg_after_lap);

    // qualifying
    if (S.is_q) {
        buf.append(S.cached_q_prefix);
        if (S.cached_best_has[i]) write_int(buf, S.cached_best_ms[i]);
        else buf.append("null", 4);
        buf.append(",\"rank\":"); write_int(buf, S.cached_rank[i]);
        buf.append(",\"attempts\":"); write_int(buf, S.q_attempts);
        buf.append(S.cached_q_cut_suffix);
        buf.push_back('}');
    }

    // driving, reverse, [ers header]
    buf.append(S.seg_driving_tail);

    // non_contact_mask, blue_pass_mask
    if (S.has_blue_pairs) {
        buf.append(",\"non_contact_mask\":"); write_uint(buf, S.cached_blue_mask[i]);
        buf.append(",\"blue_pass_mask\":"); write_uint(buf, S.cached_blue_pass[i]);
    }

    // surface (WeatherRace)
    if (S.is_weather) {
        buf.push_back(',');
        buf.append(S.cached_film_prefix);
        const double w0 = decimal_round(S.film_sample(s, actual_left, S.rows_w[p_idx]), 5);
        const double s100 = s + 100.0;
        const double w100 = decimal_round(S.film_sample(s100, actual_left, S.rows_w[S.track_index(s100)]), 5);
        const double s300 = s + 300.0;
        const double w300 = decimal_round(S.film_sample(s300, actual_left, S.rows_w[S.track_index(s300)]), 5);
        buf.append("\"local\":"); if (!write_float(buf, w0)) return false;
        buf.append(",\"ahead_100\":"); if (!write_float(buf, w100)) return false;
        buf.append(",\"ahead_300\":"); if (!write_float(buf, w300)) return false;
        buf.push_back('}');
    }

    buf.append("}\n", 2);
    return true;
}

// Fast C++ Direct Action Decoder (returns new PyDict* on success, nullptr -> fallback to Python g.decode)
inline PyObject* decode_action_fast(const TurboSession& S, const char* line) {
    if (!line) return nullptr;
    const char* p = line;
    auto skip_ws = [&]() {
        while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;
    };
    auto next_tok = [&](const char*& tok, size_t& len) -> bool {
        skip_ws();
        if (!*p) return false;
        tok = p;
        while (*p && *p != ' ' && *p != '\t' && *p != '\r' && *p != '\n') ++p;
        len = size_t(p - tok);
        return true;
    };
    const char* toks[7];
    size_t lens[7];
    int ntok = 0;
    while (ntok < 7 && next_tok(toks[ntok], lens[ntok])) ++ntok;
    if (ntok < 5 || ntok > 6) return nullptr;
    if (lens[0] != 1) return nullptr;
    const char code = toks[0][0];
    const bool is_D = (code == 'D');
    const bool is_R = (code == 'R');
    const bool is_E = (code == 'E') && S.has_ers;
    if (!is_D && !is_R && !is_E) return nullptr;

    // Reject non-decimal literals and let Direct.decode handle uncommon spellings.
    for (int k = 1; k <= 2; ++k) {
        if (std::memchr(toks[k], 'x', lens[k]) || std::memchr(toks[k], 'X', lens[k])) return nullptr;
    }
    char tmp1[64], tmp2[64];
    if (lens[1] >= 63 || lens[2] >= 63) return nullptr;
    std::memcpy(tmp1, toks[1], lens[1]); tmp1[lens[1]] = '\0';
    std::memcpy(tmp2, toks[2], lens[2]); tmp2[lens[2]] = '\0';
    char* e1 = nullptr; char* e2 = nullptr;
    // Use CPython's locale-independent decimal parser for correctly rounded pedals.
    const double pedal = PyOS_string_to_double(tmp1, &e1, nullptr);
    if (PyErr_Occurred()) {
        if (PyErr_ExceptionMatches(PyExc_ValueError)) PyErr_Clear();
        return nullptr;
    }
    const double steer = PyOS_string_to_double(tmp2, &e2, nullptr);
    if (PyErr_Occurred()) {
        if (PyErr_ExceptionMatches(PyExc_ValueError)) PyErr_Clear();
        return nullptr;
    }
    if (e1 != tmp1 + lens[1] || e2 != tmp2 + lens[2]) return nullptr;
    if (!(pedal >= -1.0 && pedal <= 1.0 && steer >= -0.55 && steer <= 0.55)) return nullptr;

    // Parse boost/ers (single ASCII digit)
    if (lens[3] != 1) return nullptr;
    const int boost_v = toks[3][0] - '0';
    if (is_E) { if (boost_v < 0 || boost_v > 3) return nullptr; }
    else { if (boost_v != 0 && boost_v != 1) return nullptr; }

    // Parse pit code (single ASCII digit)
    if (lens[4] != 1) return nullptr;
    const char pit_c = toks[4][0];
    const int pit_v = pit_c - '0';
    if (S.is_weather) {
        if (pit_v < 0 || pit_v > 6) return nullptr;
    } else {
        if (pit_v < 0 || pit_v > 4) return nullptr;
    }
    if (is_R && (boost_v != 0 || pit_v != 0)) return nullptr;

    int q_v = -1;
    int repair_v = -1;
    if (S.is_q) {
        if (ntok != 6 || lens[5] != 1) return nullptr;
        q_v = toks[5][0] - '0';
        if (q_v < 0 || q_v > 2) return nullptr;
    } else if (ntok == 6) {
        if (!S.service_review || is_R) return nullptr;
        if (!(pit_v == 1 || pit_v == 2 || pit_v == 3 || pit_v == 5 || pit_v == 6)) return nullptr;
        int rv = 0;
        for (size_t k = 0; k < lens[5]; ++k) {
            char ch = toks[5][k];
            if (ch < '0' || ch > '9') return nullptr;
            rv = rv * 10 + (ch - '0');
            if (rv > 127) return nullptr;
        }
        repair_v = rv;
    }

    PyObject* d = PyDict_New();
    if (!d) return nullptr;
    PyObject* vp = PyFloat_FromDouble(pedal);
    PyObject* vs = PyFloat_FromDouble(steer);
    PyObject* vb = PyLong_FromLong(boost_v);
    PyObject* vpit = PyLong_FromLong(pit_v);
    PyDict_SetItem(d, K.pedal, vp); Py_DECREF(vp);
    PyDict_SetItem(d, K.steer, vs); Py_DECREF(vs);
    if (is_E) {
        PyDict_SetItem(d, K.pit, vpit); Py_DECREF(vpit);
        PyDict_SetItem(d, K.ers, vb); Py_DECREF(vb);
    } else {
        PyDict_SetItem(d, K.boost, vb); Py_DECREF(vb);
        PyDict_SetItem(d, K.pit, vpit); Py_DECREF(vpit);
    }
    if (is_R) {
        PyObject* v1 = PyLong_FromLong(1);
        PyDict_SetItem(d, K.reverse, v1); Py_DECREF(v1);
    }
    if (q_v >= 0) {
        PyObject* vq = PyLong_FromLong(q_v);
        PyDict_SetItem(d, K.q, vq); Py_DECREF(vq);
    }
    if (repair_v >= 0) {
        PyObject* vr = PyLong_FromLong(repair_v);
        PyDict_SetItem(d, K.repair, vr); Py_DECREF(vr);
    }
    return d;
}

} // namespace turbo
