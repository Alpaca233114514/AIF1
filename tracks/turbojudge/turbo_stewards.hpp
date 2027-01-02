// TurboJudge: Native C++17 RoadSpace + DefenseReview + BluePairs + SportingReview + Duels.commands.
// including return_review, vsc_start, q_cool_pass, corner_review, and braking_review.
#pragma once

#include "turbo_step.hpp"
#include <algorithm>
#include <set>
#include <tuple>
#include <vector>

namespace turbo {

// Bitmask of INVALID reasons from road_space.py L12-13:
// {"contact", "wall", "off", "track_limits", "slip", "gate", "pit", "guard", "lateral", "rollover", "wheel_loss"}
enum ReasonBits : uint32_t {
    RB_NONE         = 0,
    RB_CONTACT      = 1u << 0,
    RB_WALL         = 1u << 1,
    RB_OFF          = 1u << 2,
    RB_TRACK_LIMITS = 1u << 3,
    RB_SLIP         = 1u << 4,
    RB_GATE         = 1u << 5,
    RB_PIT          = 1u << 6,
    RB_GUARD        = 1u << 7,
    RB_LATERAL      = 1u << 8,
    RB_ROLLOVER     = 1u << 9,
    RB_WHEEL_LOSS   = 1u << 10,
};

inline uint32_t extract_reason_bits(PyObject* reasons_set) {
    if (!reasons_set || PySet_GET_SIZE(reasons_set) == 0) return 0;
    // Ultra-fast check: if size == 1 and contains "driver", zero invalid bits
    if (PySet_GET_SIZE(reasons_set) == 1 && PySet_Contains(reasons_set, K.r_driver) == 1) return 0;
    uint32_t bits = 0;
    PyObject* it = PyObject_GetIter(reasons_set);
    if (!it) { PyErr_Clear(); return 0; }
    PyObject* item = nullptr;
    while ((item = PyIter_Next(it)) != nullptr) {
        if (item == K.r_slip) bits |= RB_SLIP;
        else if (item == K.r_off) bits |= RB_OFF;
        else if (item == K.r_track_limits) bits |= RB_TRACK_LIMITS;
        else if (item == K.r_wall) bits |= RB_WALL;
        else if (item == K.r_contact) bits |= RB_CONTACT;
        else if (item == K.r_gate) bits |= RB_GATE;
        else if (item == K.r_pit) bits |= RB_PIT;
        else if (item == K.r_guard) bits |= RB_GUARD;
        else if (item == K.r_lateral) bits |= RB_LATERAL;
        else if (item == K.r_rollover) bits |= RB_ROLLOVER;
        else if (item == K.r_wheel_loss) bits |= RB_WHEEL_LOSS;
        else if (PyUnicode_CheckExact(item)) {
            string_view sv;
            if (ascii_view(item, sv)) {
                if (sv == "slip") bits |= RB_SLIP;
                else if (sv == "off") bits |= RB_OFF;
                else if (sv == "track_limits") bits |= RB_TRACK_LIMITS;
                else if (sv == "wall") bits |= RB_WALL;
                else if (sv == "contact") bits |= RB_CONTACT;
                else if (sv == "gate") bits |= RB_GATE;
                else if (sv == "pit") bits |= RB_PIT;
                else if (sv == "guard") bits |= RB_GUARD;
                else if (sv == "lateral") bits |= RB_LATERAL;
                else if (sv == "rollover") bits |= RB_ROLLOVER;
                else if (sv == "wheel_loss") bits |= RB_WHEEL_LOSS;
            }
        }
        Py_DECREF(item);
    }
    Py_DECREF(it);
    return bits;
}

inline double rc_gap_s(double s_a, double s_b, double circuit) {
    const double d = s_a - s_b;
    if (circuit > 0.0) {
        return py_mod(d + circuit * 0.5, circuit) - circuit * 0.5;
    }
    return d;
}

inline double next_gate_s(double length, double s, const std::vector<double>& gates) {
    const double u = py_mod(s, length);
    auto it = std::upper_bound(gates.begin(), gates.end(), u);
    const double g_val = (it != gates.end()) ? *it : (length + gates[0]);
    return (s - u) + g_val;
}

// ============================================================================
// 1. Native C++17 RoadSpace + DefenseReview State (owned inside TurboSession)
// ============================================================================
struct PoseC {
    double s = 0.0, x = 0.0, length = 0.0, width = 0.0, axle = 0.0, edge = 0.0;
    bool present = false;
};

struct NearbyC {
    double s = 0.0, x = 0.0;
    uint32_t allowed = 0;
    bool present = false;
};

struct BendC {
    double entry = 0.0, apex = 0.0, end = 0.0;
    int inside = 1;
};

struct CornerClaimC {
    bool active = false;
    int challenger = -1;
    double apex = 0.0, end = 0.0;
    int direction = 0;
};

struct DefSampleC {
    int tick = 0;
    double x = 0.0, y = 0.0, gap = 0.0, closing = 0.0, half = 0.0, width = 0.0;
    double room_left = 0.0, room_right = 0.0, brake = 0.0;
    bool slowing = false;
    inline double room(int sign) const { return (sign > 0) ? room_left : room_right; }
};

struct PursuitC {
    // Ring of up to 9 (front, rear)
    double rx[9]{}, ry[9]{};
    int r_count = 0;
    bool has_opening = false;
    int op_start = 0, op_sign = 0;
    double op_origin = 0.0, op_lead = 0.0, op_attack = 0.0;
    // Ring of up to 3 (turn, sign)
    int cov_turn[3]{}, cov_sign[3]{};
    int cov_count = 0;

    void push_recent(double f, double r) {
        if (r_count < 9) {
            rx[r_count] = f; ry[r_count] = r; ++r_count;
        } else {
            for (int k = 0; k < 8; ++k) { rx[k] = rx[k + 1]; ry[k] = ry[k + 1]; }
            rx[8] = f; ry[8] = r;
        }
    }
    void push_cover(int t, int s) {
        if (cov_count < 3) {
            cov_turn[cov_count] = t; cov_sign[cov_count] = s; ++cov_count;
        } else {
            cov_turn[0] = cov_turn[1]; cov_sign[0] = cov_sign[1];
            cov_turn[1] = cov_turn[2]; cov_sign[1] = cov_sign[2];
            cov_turn[2] = t; cov_sign[2] = s;
        }
    }
    bool step(int turn, double front, double rear) {
        const double delta = rear - front;
        if (!has_opening && std::fabs(delta) >= 1.4) {
            const int sign = (delta > 0.0) ? 1 : -1;
            for (int k = 0; k < r_count; ++k) {
                if (std::fabs(ry[k] - rx[k]) <= 0.95 && std::fabs(front - rx[k]) <= 0.65 &&
                    sign * (rear - ry[k]) >= 1.2) {
                    has_opening = true;
                    op_start = turn; op_sign = sign; op_origin = rx[k]; op_lead = front; op_attack = rear;
                    break;
                }
            }
        }
        const double last_x = (r_count > 0) ? rx[r_count - 1] : front;
        const double last_y = (r_count > 0) ? ry[r_count - 1] : rear;
        push_recent(front, rear);
        if (!has_opening) return false;
        if (op_sign * (rear - op_attack) > 0.0) op_attack = rear;
        if (turn - op_start > 22 || op_sign * (rear - op_attack) < -0.6 || op_sign * (front - op_lead) < -0.6) {
            has_opening = false;
            return false;
        }
        if (std::fabs(delta) > 0.95 || op_sign * (front - op_origin) < 1.25 ||
            op_sign * (front - op_lead) < 0.8 ||
            op_sign * (front - last_x) <= std::max(0.04, op_sign * (last_y - rear))) {
            return false;
        }
        const int sgn = op_sign;
        has_opening = false;
        r_count = 1;
        rx[0] = front; ry[0] = rear;
        if (cov_count > 0 && cov_sign[cov_count - 1] == sgn) cov_count = 0;
        push_cover(turn, sgn);
        return (cov_count == 3 && turn - cov_turn[0] <= 80);
    }
};

struct DuelC {
    int i = -1, j = -1;
    DefSampleC frames[23]{};
    int n_frames = 0;
    PursuitC pursuit{};
    bool has_braking = false;
    int braking_tick = 0;
    int coasting = 0;

    void add(const DefSampleC& pt) {
        if (pt.slowing) {
            if (!has_braking && n_frames > 0 && frames[n_frames - 1].slowing) {
                has_braking = true;
                braking_tick = frames[n_frames - 1].tick;
            }
            coasting = 0;
        } else {
            ++coasting;
            if (coasting >= 3) has_braking = false;
        }
        if (n_frames < 23) {
            frames[n_frames++] = pt;
        } else {
            std::memmove(frames, frames + 1, 22 * sizeof(DefSampleC));
            frames[22] = pt;
        }
    }
};

struct DefenseMarkC {
    bool active = false;
    int tick = 0, other = -1, sign = 0;
    double origin = 0.0, until = 0.0;
    bool returned = false;
};

struct ChargedMarkC {
    bool active = false;
    int tick = 0;
    double until = 0.0;
};

struct PendingNoteC {
    bool active = false;
    int start_tick = 0, other = -1, seconds = 0;
    double s = 0.0;
    string reason;
    PyObject* fields = nullptr;  // owned reference while active
};

struct StewardsEngine {
    bool enabled = false;
    bool corner_review = false;
    bool pair_aware = false;
    bool braking_review = false;
    bool return_review = false;
    bool q_cool_pass = false;
    int max_ticks = 30000;
    double susp_a[MAX_CARS]{};

    // Static track bends & gates
    std::vector<BendC> bends;        // sorted by entry
    std::vector<double> bend_entries;
    std::vector<double> cp_entries;  // all entry checkpoints
    std::vector<double> turn_gates;  // g.track["turns"]

    // RoadSpace state (exact 7-frame ring buffers, indexed 0..hist_len-1 oldest..newest)
    PoseC hist[7][MAX_CARS]{};
    PoseC slip_hist[7][MAX_CARS]{};
    NearbyC nearby_hist[7][MAX_CARS]{};
    bool has_any_slip[7]{};
    int hist_len = 0;

    CornerClaimC approach[MAX_CARS][MAX_CARS]{};
    CornerClaimC priority[MAX_CARS][MAX_CARS]{};

    // DefenseReview state
    DefenseMarkC defended[MAX_CARS]{};
    ChargedMarkC charged[MAX_CARS]{};
    PendingNoteC pending[MAX_CARS]{};
    std::vector<DuelC> pairs;
    std::vector<DuelC> prev_pairs;

    // BluePairs C++ shadow state (exact mirror of blue_pairs.py)
    std::set<std::tuple<int, int, int>> bp_active;
    std::set<std::tuple<int, int, int>> bp_guarded;
    uint32_t bp_mask[MAX_CARS]{};
    uint32_t bp_passable[MAX_CARS]{};

    // Cached Pose Python class for rare on-demand space.hit() sync
    PyObject* cls_Pose = nullptr;

    void clear_pending_refs() {
        for (int i = 0; i < MAX_CARS; ++i) {
            Py_XDECREF(pending[i].fields);
            pending[i].fields = nullptr;
            pending[i].active = false;
        }
    }

    ~StewardsEngine() {
        clear_pending_refs();
        Py_XDECREF(cls_Pose);
    }

    static inline int side_of(const PoseC& a, const PoseC& b) {
        return (b.x > a.x) ? 1 : -1;
    }
    static inline double overlap_of(const PoseC& a, const PoseC& b) {
        return a.length + b.length - std::fabs(a.s - b.s);
    }
    inline bool reserved_at(int end_exclusive, int i, int j) const {
        if (end_exclusive < 2) return false;
        const PoseC& a0 = hist[end_exclusive - 2][i];
        const PoseC& b0 = hist[end_exclusive - 2][j];
        const PoseC& a1 = hist[end_exclusive - 1][i];
        const PoseC& b1 = hist[end_exclusive - 1][j];
        if (!a0.present || !b0.present || !a1.present || !b1.present) return false;
        if (overlap_of(a0, b0) < 1.0 || overlap_of(a1, b1) < 1.0) return false;
        return side_of(a1, b1) == side_of(a0, b0);
    }
    inline uint32_t passable_bits(int seat) const {
        return pair_aware ? bp_passable[seat] : 0u;
    }
};

// Lightweight per-tick car info struct extracted once for all stewards logic
struct LiveCar {
    double s, left, v, lat_v, yaw, width, length, ax, wear, aero_dmg, slip_f, slip_r;
    int completed, gear, blue_for;
    bool running, on_track, lane_track, ghost, green_flag, no_flag, finish_none;
    bool pit_racing_or_req, pit_racing, pit_in_slow_phases;
    uint32_t reason_bits;
    double brake, free_left;
    bool has_free_left;
};

inline bool in_traffic_c(const StewardsEngine& E, const LiveCar* lc, int n, double L, int i, int j) {
    for (int k = 0; k < n; ++k) {
        if (k == i || k == j || !lc[k].on_track) continue;
        const int seats[2] = {i, j};
        for (int s_idx = 0; s_idx < 2; ++s_idx) {
            const int seat = seats[s_idx];
            if (E.passable_bits(seat) & (1u << k)) continue;
            if (std::fabs(lc[k].left - lc[seat].left) < 3.0 &&
                std::fabs(rc_gap_s(lc[k].s, lc[seat].s, L)) < 8.0) {
                return true;
            }
        }
    }
    return false;
}

inline int penalty_seconds_for(const string& reason) {
    if (reason == "braking_move" || reason == "unsafe_block") return 10;
    return 5;
}

// ============================================================================
// 2. Exact C++17 BluePairs.update() (including q_cool_pass)
// ============================================================================
inline void blue_pairs_update_c(TurboSession& S, StewardsEngine& E, int turn, bool rc_vsc,
                                PyObject* cars_list, PyObject* pits_list, PyObject* bp_obj,
                                PyObject* mask_list, PyObject* pass_list) {
    const int n = S.n_cars;
    const double L = S.length;
    struct BpCar {
        double s, v;
        bool live, green, pit_racing, is_fly, is_cool, invalid;
        int blue_for, completed, attempts_left;
    };
    BpCar bc[MAX_CARS];
    bool any_blue = false;
    for (int i = 0; i < n; ++i) {
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        bc[i].s = dict_dbl(c, K.s);
        bc[i].v = dict_dbl(c, K.v);
        bc[i].live = car_on_track(c);
        bc[i].green = str_eq(PyDict_GetItem(c, K.race_flag), K.GREEN, "GREEN");
        PyObject* bf = PyDict_GetItem(c, K.blue_for);
        if (bf && bf != Py_None) {
            bc[i].blue_for = int(PyLong_AsLongLong(bf));
            any_blue = true;
        } else {
            bc[i].blue_for = -1;
        }
        if (E.q_cool_pass) {
            bc[i].pit_racing = str_eq(PyDict_GetItem(PyList_GET_ITEM(pits_list, i), K.phase), K.RACING, "RACING");
            PyObject* lt = PyDict_GetItem(c, K.lap_type);
            bc[i].is_fly = lt && PyUnicode_CheckExact(lt) && PyUnicode_CompareWithASCIIString(lt, "FLY") == 0;
            bc[i].is_cool = lt && PyUnicode_CheckExact(lt) && PyUnicode_CompareWithASCIIString(lt, "COOL") == 0;
            PyObject* inv = PyDict_GetItem(c, K.invalid);
            bc[i].invalid = inv && inv != Py_None && PyObject_IsTrue(inv) > 0;
            bc[i].completed = int(dict_int(c, K.completed));
            bc[i].attempts_left = int(dict_int(c, K.attempts_left));
        }
    }

    std::set<std::tuple<int, int, int>> fresh;
    if (any_blue && !rc_vsc) {
        for (int i = 0; i < n; ++i) {
            const int owner = bc[i].blue_for;
            if (owner < 0 || !bc[i].live || !bc[i].green) continue;
            for (int j = 0; j < n; ++j) {
                if (i == j || !bc[j].live || !bc[j].green) continue;
                const int laps = int(decimal_round((bc[j].s - bc[i].s) / L, 0));
                if (laps < 1) continue;
                const double gap = bc[i].s - bc[j].s + double(laps) * L;
                if (gap > 0.0 && gap < 1.2 * bc[j].v && (j == owner || bc[j].v > bc[i].v)) {
                    fresh.emplace(i, j, laps);
                }
            }
        }
    }

    uint32_t new_mask[MAX_CARS]{};
    uint32_t new_pass[MAX_CARS]{};
    std::set<std::tuple<int, int, int>> new_active;

    auto process_key = [&](const std::tuple<int, int, int>& key, bool is_fresh) {
        const int i = std::get<0>(key), j = std::get<1>(key), laps = std::get<2>(key);
        if (laps == 0) return;
        if (!bc[i].live || !bc[j].live) return;
        const double gap = bc[i].s - bc[j].s + double(laps) * L;
        const bool green = !rc_vsc && bc[i].green && bc[j].green;
        if (!is_fresh) {
            if (!green) {
                if (std::fabs(gap) >= 20.0) return;
            } else if (gap <= -std::max(20.0, 0.8 * bc[j].v) ||
                       gap >= std::max(26.0, 1.45 * std::max(bc[i].v, bc[j].v))) {
                return;
            }
        }
        new_active.insert(key);
        new_mask[i] |= (1u << j);
        new_mask[j] |= (1u << i);
        if (green) {
            new_pass[i] |= (1u << j);
            new_pass[j] |= (1u << i);
        }
    };
    for (const auto& k : E.bp_active) process_key(k, fresh.count(k) > 0);
    for (const auto& k : fresh) if (!E.bp_active.count(k)) process_key(k, true);

    std::set<std::tuple<int, int, int>> new_guarded;
    int road_i[MAX_CARS];
    double road_s[MAX_CARS];
    int nr = 0;
    for (int i = 0; i < n; ++i) {
        if (bc[i].live) { road_i[nr] = i; road_s[nr] = bc[i].s; ++nr; }
    }
    for (int pos = 0; pos < nr; ++pos) {
        const int i = road_i[pos];
        const double s = road_s[pos];
        for (int k = 0; k < pos; ++k) {
            const int j = road_i[k];
            const double dist = s - road_s[k];
            if (std::fabs(dist) < L - 20.0 || (new_mask[i] & (1u << j))) continue;
            const int laps = int(decimal_round(dist / L, 0));
            if (std::fabs(dist - double(laps) * L) > 20.0) continue;
            if (laps > 0) new_guarded.emplace(j, i, laps);
            else new_guarded.emplace(i, j, -laps);
            new_mask[i] |= (1u << j);
            new_mask[j] |= (1u << i);
        }
    }

    if (E.q_cool_pass) {
        std::set<std::tuple<int, int, int>> prior;
        for (const auto& k : E.bp_active) if (std::get<2>(k) == 0) prior.insert(k);
        for (const auto& k : E.bp_guarded) if (std::get<2>(k) == 0) prior.insert(k);
        int green_seats[MAX_CARS], ng = 0;
        int fly_seats[MAX_CARS], nf = 0;
        if (!rc_vsc) {
            for (int i = 0; i < n; ++i) {
                if (bc[i].live && bc[i].green && bc[i].pit_racing) {
                    green_seats[ng++] = i;
                    if (bc[i].is_fly && !bc[i].invalid) fly_seats[nf++] = i;
                }
            }
        }
        const double reachable = double(std::max(0, S.q_deadline - turn)) * 12.0;
        for (int gi = 0; gi < ng; ++gi) {
            const int i = green_seats[gi];
            if (!bc[i].is_cool) continue;
            const double rem = double(bc[i].completed + 1) * L - bc[i].s;
            if (bc[i].attempts_left && rem <= reachable) continue;
            for (int fi = 0; fi < nf; ++fi) {
                const int j = fly_seats[fi];
                const auto key = std::make_tuple(i, j, 0);
                const double gap = bc[i].s - bc[j].s;
                if (!((gap > 0.0 && gap <= std::max(35.0, 1.2 * bc[j].v)) ||
                      (prior.count(key) && std::fabs(gap) < 20.0))) {
                    continue;
                }
                new_active.insert(key);
                new_mask[i] |= (1u << j);
                new_mask[j] |= (1u << i);
                new_pass[i] |= (1u << j);
                new_pass[j] |= (1u << i);
            }
        }
        for (const auto& key : prior) {
            if (new_active.count(key)) continue;
            const int i = std::get<0>(key), j = std::get<1>(key);
            if (bc[i].live && bc[j].live && std::fabs(bc[i].s - bc[j].s) < 20.0 && !(new_mask[i] & (1u << j))) {
                new_guarded.insert(key);
                new_mask[i] |= (1u << j);
                new_mask[j] |= (1u << i);
            }
        }
    }

    bool mask_changed = false;
    bool pass_changed = false;
    for (int i = 0; i < n; ++i) {
        if (new_mask[i] != E.bp_mask[i]) mask_changed = true;
        if (new_pass[i] != E.bp_passable[i]) pass_changed = true;
    }
    const bool active_changed = (new_active != E.bp_active);
    const bool guarded_changed = (new_guarded != E.bp_guarded);

    if (mask_changed) {
        for (int i = 0; i < n; ++i) {
            E.bp_mask[i] = new_mask[i];
            S.in_rw_ptr[i].blue_mask = double(new_mask[i]);
            PyObject* nm = PyLong_FromUnsignedLong(new_mask[i]);
            PyObject* old = PyList_GET_ITEM(mask_list, i);
            PyList_SET_ITEM(mask_list, i, nm);
            Py_DECREF(old);
        }
    }
    if (pass_changed) {
        for (int i = 0; i < n; ++i) {
            E.bp_passable[i] = new_pass[i];
            PyObject* np = PyLong_FromUnsignedLong(new_pass[i]);
            PyObject* old = PyList_GET_ITEM(pass_list, i);
            PyList_SET_ITEM(pass_list, i, np);
            Py_DECREF(old);
        }
    }
    if (active_changed) {
        E.bp_active = std::move(new_active);
        PyObject* aset = PySet_New(nullptr);
        for (const auto& t : E.bp_active) {
            PyObject* tup = PyTuple_New(3);
            PyTuple_SET_ITEM(tup, 0, PyLong_FromLong(std::get<0>(t)));
            PyTuple_SET_ITEM(tup, 1, PyLong_FromLong(std::get<1>(t)));
            PyTuple_SET_ITEM(tup, 2, PyLong_FromLong(std::get<2>(t)));
            PySet_Add(aset, tup);
            Py_DECREF(tup);
        }
        PyObject_SetAttrString(bp_obj, "active", aset);
        Py_DECREF(aset);
    }
    if (guarded_changed) {
        E.bp_guarded = std::move(new_guarded);
        PyObject* gset = PySet_New(nullptr);
        for (const auto& t : E.bp_guarded) {
            PyObject* tup = PyTuple_New(3);
            PyTuple_SET_ITEM(tup, 0, PyLong_FromLong(std::get<0>(t)));
            PyTuple_SET_ITEM(tup, 1, PyLong_FromLong(std::get<1>(t)));
            PyTuple_SET_ITEM(tup, 2, PyLong_FromLong(std::get<2>(t)));
            PySet_Add(gset, tup);
            Py_DECREF(tup);
        }
        PyObject_SetAttrString(bp_obj, "guarded", gset);
        Py_DECREF(gset);
    }
}

// ============================================================================
// 3. Exact C++17 RoadSpace.sample + corners + near_misses + DefenseReview.review
// ============================================================================
inline void defense_note(StewardsEngine& E, int turn, int i, int j, double car_s,
                         const string& reason, PyObject* fields_owned) {
    if (E.charged[i].active) {
        if (turn - E.charged[i].tick <= 10 || reason == "second_block" || reason == "weaving") {
            Py_DECREF(fields_owned);
            return;
        }
    }
    const int sec = penalty_seconds_for(reason);
    if (E.pending[i].active && E.pending[i].seconds >= sec) {
        Py_DECREF(fields_owned);
        return;
    }
    const int start = E.pending[i].active ? E.pending[i].start_tick : turn;
    Py_XDECREF(E.pending[i].fields);
    E.pending[i].active = true;
    E.pending[i].start_tick = start;
    E.pending[i].other = j;
    E.pending[i].seconds = sec;
    E.pending[i].s = car_s;
    E.pending[i].reason = reason;
    E.pending[i].fields = fields_owned;  // steals ownership
}

inline void defense_review_c(TurboSession& S, StewardsEngine& E,
                             int turn, bool rc_vsc, bool rc_yellow, bool g_done,
                             PyObject* rc_obj, PyObject* cars_list, PyObject* pits_list,
                             PyObject* traces_list, PyObject* rc_free_left,
                             PyObject* rc_touching, PyObject* duels_pending) {
    const int n = S.n_cars;
    const double L = S.length;

    // Extract live car state + touching + duels.pending into compact stack arrays
    LiveCar lc[MAX_CARS]{};
    for (int i = 0; i < n; ++i) {
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        PyObject* p = PyList_GET_ITEM(pits_list, i);
        PyObject* tr = PyList_GET_ITEM(traces_list, i);
        LiveCar& r = lc[i];
        r.s = dict_dbl(c, K.s);
        r.left = dict_dbl(c, K.left);
        r.v = dict_dbl(c, K.v);
        r.yaw = dict_dbl(c, K.yaw);
        r.width = dict_dbl(c, K.width);
        r.length = dict_dbl(c, K.length);
        r.ax = dict_dbl(c, K.ax);
        r.slip_f = dict_dbl(c, K.slip_front);
        r.slip_r = dict_dbl(c, K.slip_rear);
        r.running = car_running(c);
        PyObject* ln = PyDict_GetItem(c, K.lane);
        r.lane_track = !ln || str_eq(ln, K.TRACK, "TRACK");
        r.ghost = dict_bool(c, K.ghost);
        r.on_track = r.running && r.lane_track && !r.ghost;
        r.green_flag = str_eq(PyDict_GetItem(c, K.race_flag), K.GREEN, "GREEN");
        PyObject* fl = PyDict_GetItem(c, K.flag);
        r.no_flag = (!fl || fl == Py_None || PyObject_IsTrue(fl) == 0);
        PyObject* bf = PyDict_GetItem(c, K.blue_for);
        r.blue_for = (bf && bf != Py_None) ? int(PyLong_AsLongLong(bf)) : -1;
        PyObject* ph = PyDict_GetItem(p, K.phase);
        r.pit_racing = str_eq(ph, K.RACING, "RACING");
        r.pit_racing_or_req = r.pit_racing || str_eq(ph, K.REQUESTED, "REQUESTED");
        r.reason_bits = extract_reason_bits(PyDict_GetItem(tr, K.reasons));
        r.brake = dict_dbl(tr, K.brake, 0.0);
        r.has_free_left = false;
        r.free_left = r.left;
    }

    if (rc_free_left && PyDict_CheckExact(rc_free_left)) {
        PyObject *k, *v;
        Py_ssize_t pos = 0;
        while (PyDict_Next(rc_free_left, &pos, &k, &v)) {
            int seat = int(PyLong_AsLongLong(k));
            if (seat >= 0 && seat < n) {
                lc[seat].has_free_left = true;
                lc[seat].free_left = PyFloat_AS_DOUBLE(v);
            }
        }
    }

    bool touching_mat[MAX_CARS][MAX_CARS]{};
    if (rc_touching && PySet_Check(rc_touching) && PySet_GET_SIZE(rc_touching) > 0) {
        PyObject* it = PyObject_GetIter(rc_touching);
        if (it) {
            PyObject* item = nullptr;
            while ((item = PyIter_Next(it)) != nullptr) {
                if (PyTuple_CheckExact(item) && PyTuple_GET_SIZE(item) == 2) {
                    PyObject* a = PyTuple_GET_ITEM(item, 0);
                    PyObject* b = PyTuple_GET_ITEM(item, 1);
                    if (a != Py_None && b != Py_None) {
                        int ia = int(PyLong_AsLongLong(a)), ib = int(PyLong_AsLongLong(b));
                        if (ia >= 0 && ia < n && ib >= 0 && ib < n) {
                            touching_mat[ia][ib] = touching_mat[ib][ia] = true;
                        }
                    }
                }
                Py_DECREF(item);
            }
            Py_DECREF(it);
        } else {
            PyErr_Clear();
        }
    }

    bool duel_pend[MAX_CARS][MAX_CARS]{};
    uint32_t duel_pend_seat = 0;
    if (duels_pending && PyDict_CheckExact(duels_pending) && PyDict_Size(duels_pending) > 0) {
        PyObject *k, *v; Py_ssize_t pos = 0;
        while (PyDict_Next(duels_pending, &pos, &k, &v)) {
            if (PyTuple_CheckExact(k) && PyTuple_GET_SIZE(k) == 2) {
                int ia = int(PyLong_AsLongLong(PyTuple_GET_ITEM(k, 0)));
                int ib = int(PyLong_AsLongLong(PyTuple_GET_ITEM(k, 1)));
                if (ia >= 0 && ia < n && ib >= 0 && ib < n) {
                    duel_pend[ia][ib] = duel_pend[ib][ia] = true;
                    duel_pend_seat |= (1u << ia) | (1u << ib);
                }
            }
        }
    }

    // ---- PART A: RoadSpace.sample() ----
    if (E.hist_len == 7) {
        std::memmove(E.hist, E.hist + 1, 6 * sizeof(E.hist[0]));
        std::memmove(E.slip_hist, E.slip_hist + 1, 6 * sizeof(E.slip_hist[0]));
        std::memmove(E.nearby_hist, E.nearby_hist + 1, 6 * sizeof(E.nearby_hist[0]));
        std::memmove(E.has_any_slip, E.has_any_slip + 1, 6 * sizeof(bool));
        E.hist_len = 6;
    }
    const int cur = E.hist_len++;
    E.has_any_slip[cur] = false;
    for (int i = 0; i < n; ++i) {
        E.hist[cur][i].present = false;
        E.slip_hist[cur][i].present = false;
        E.nearby_hist[cur][i].present = false;
        const LiveCar& r = lc[i];
        if (E.corner_review && r.on_track) {
            E.nearby_hist[cur][i] = {r.s, r.left, E.passable_bits(i), true};
        }
        const bool is_clean_car = r.on_track && r.v >= 8.0 && std::fabs(r.yaw) < 0.35 &&
                                  r.green_flag && !rc_vsc && r.pit_racing_or_req;
        if (!is_clean_car) continue;
        if (r.reason_bits == 0) {
            const double cy = py_cos(r.yaw);
            const double acy = std::fabs(cy);
            const double asy = std::fabs(py_sin(r.yaw));
            E.hist[cur][i] = {
                r.s, r.left,
                0.5 * (acy * r.length + asy * r.width),
                0.5 * (acy * r.width + asy * r.length),
                r.s + E.susp_a[i] * cy,
                S.half_width(r.s),
                true,
            };
        } else if (E.corner_review && r.reason_bits == RB_SLIP && r.slip_f > r.slip_r) {
            const double cy = py_cos(r.yaw);
            const double acy = std::fabs(cy);
            const double asy = std::fabs(py_sin(r.yaw));
            E.slip_hist[cur][i] = {
                r.s, r.left,
                0.5 * (acy * r.length + asy * r.width),
                0.5 * (acy * r.width + asy * r.length),
                r.s + E.susp_a[i] * cy,
                S.half_width(r.s),
                true,
            };
            E.has_any_slip[cur] = true;
        }
    }

    // ---- PART B: RoadSpace.corners() ----
    if (E.hist_len >= 2 && !E.bend_entries.empty()) {
        const PoseC* prev = E.hist[E.hist_len - 2];
        const PoseC* now = E.hist[E.hist_len - 1];
        for (int i = 0; i < n; ++i) {
            if (!now[i].present || !prev[i].present) continue;
            const double base = now[i].s - py_mod(now[i].s, L);
            const double u = now[i].s - base;
            auto it = std::upper_bound(E.bend_entries.begin(), E.bend_entries.end(), u);
            const int bk = int(it - E.bend_entries.begin()) - 1;
            if (bk < 0) continue;
            const BendC& bend = E.bends[bk];
            if (prev[i].s >= base + bend.entry) continue;
            const double t_cross = (base + bend.entry - prev[i].s) / (now[i].s - prev[i].s);
            for (int j = 0; j < n; ++j) {
                if (i == j || !now[j].present || !prev[j].present) continue;
                const int lo = (i < j) ? i : j;
                const int hi = (i < j) ? j : i;
                if (E.approach[lo][hi].active || E.priority[lo][hi].active) continue;
                const double other = prev[j].s + t_cross * (now[j].s - prev[j].s);
                const double diff = base + bend.entry - other;
                if (diff > 0.0 && diff <= 25.0) {
                    E.approach[lo][hi] = {true, j, base + bend.apex, base + bend.end, bend.inside};
                }
            }
        }

        // Update approach & priority
        for (int pass = 0; pass < 2; ++pass) {
            auto& tbl = (pass == 0) ? E.approach : E.priority;
            for (int lo = 0; lo < n; ++lo) {
                for (int hi = lo + 1; hi < n; ++hi) {
                    CornerClaimC& cl = tbl[lo][hi];
                    if (!cl.active) continue;
                    if (!now[lo].present || !now[hi].present ||
                        std::max(now[lo].s, now[hi].s) >= cl.end ||
                        std::fabs(now[lo].s - now[hi].s) > 25.0 ||
                        duel_pend[lo][hi] ||
                        in_traffic_c(E, lc, n, L, lo, hi)) {
                        cl.active = false;
                        continue;
                    }
                    if (pass == 1) {
                        if (!E.reserved_at(E.hist_len, lo, hi) ||
                            StewardsEngine::side_of(now[lo], now[hi]) != cl.direction) {
                            cl.active = false;
                        }
                        continue;
                    }
                    if (std::max(now[lo].s, now[hi].s) < cl.apex) continue;
                    const CornerClaimC saved = cl;
                    cl.active = false;
                    if (E.hist_len < 3 || !E.reserved_at(E.hist_len, lo, hi) ||
                        !E.reserved_at(E.hist_len - 1, lo, hi)) {
                        continue;
                    }
                    const int j = saved.challenger;
                    const int i = (hi == j) ? lo : hi;
                    double t_ap = 1e9;
                    if (now[lo].s >= saved.apex) t_ap = std::min(t_ap, (saved.apex - prev[lo].s) / (now[lo].s - prev[lo].s));
                    if (now[hi].s >= saved.apex) t_ap = std::min(t_ap, (saved.apex - prev[hi].s) / (now[hi].s - prev[hi].s));
                    const double at_j_axle = prev[j].axle + t_ap * (now[j].axle - prev[j].axle);
                    bool earned = false;
                    if (StewardsEngine::side_of(now[i], now[j]) == saved.direction) {
                        const double at_i_s = prev[i].s + t_ap * (now[i].s - prev[i].s);
                        earned = (prev[j].axle >= prev[i].s + 0.5 && at_j_axle >= at_i_s + 0.5);
                    } else {
                        const double at_i_axle = prev[i].axle + t_ap * (now[i].axle - prev[i].axle);
                        earned = (at_j_axle > at_i_axle);
                    }
                    if (earned) {
                        E.priority[lo][hi] = {true, j, saved.apex, saved.end, StewardsEngine::side_of(now[lo], now[hi])};
                    }
                }
            }
        }
    }

    // ---- PART C: RoadSpace.near_misses() ----
    if (E.hist_len >= 4) {
        const PoseC* now = E.hist[E.hist_len - 1];
        // C1: corner_cut (ONLY runs if a car slipped cleanly in the latest frame)
        if (E.corner_review && E.has_any_slip[E.hist_len - 1] && !E.bend_entries.empty()) {
            const PoseC* slip_now = E.slip_hist[E.hist_len - 1];
            for (int si = 0; si < n; ++si) {
                if (!slip_now[si].present) continue;
                for (int sj = 0; sj < n; ++sj) {
                    if (!now[sj].present) continue;
                    if (StewardsEngine::overlap_of(slip_now[si], now[sj]) < 1.0) continue;
                    const int lo = (si < sj) ? si : sj;
                    const int hi = (si < sj) ? sj : si;
                    // Check corner_cut(key=(lo, hi), at_impact=None)
                    bool ok_all = true;
                    for (int idx = 0; idx < E.hist_len && ok_all; ++idx) {
                        const int pair2[2] = {lo, hi};
                        for (int q = 0; q < 2 && ok_all; ++q) {
                            const int seat = pair2[q];
                            if (!E.hist[idx][seat].present && !E.slip_hist[idx][seat].present) { ok_all = false; break; }
                            const NearbyC& nb = E.nearby_hist[idx][seat];
                            for (int k = 0; k < n; ++k) {
                                if (k == lo || k == hi || !E.nearby_hist[idx][k].present) continue;
                                if (!(nb.allowed & (1u << k)) &&
                                    std::fabs(E.nearby_hist[idx][k].x - nb.x) < 3.0 &&
                                    std::fabs(rc_gap_s(E.nearby_hist[idx][k].s, nb.s, L)) < 8.0) {
                                    ok_all = false; break;
                                }
                            }
                        }
                    }
                    if (!ok_all || (duel_pend_seat & ((1u << lo) | (1u << hi)))) continue;
                    if ((lc[lo].blue_for >= 0 && !(E.passable_bits(lo) & (1u << lc[lo].blue_for))) ||
                        (lc[hi].blue_for >= 0 && !(E.passable_bits(hi) & (1u << lc[hi].blue_for)))) continue;
                    const double smax = std::max(lc[lo].s, lc[hi].s);
                    const double base = smax - py_mod(smax, L);
                    auto it = std::upper_bound(E.bend_entries.begin(), E.bend_entries.end(), smax - base);
                    const int bk = int(it - E.bend_entries.begin()) - 1;
                    if (bk < 0) continue;
                    const BendC& bend = E.bends[bk];
                    if (smax >= base + bend.end) continue;
                    int ci = lo, cj = hi;
                    if (-bend.inside * lc[hi].left < -bend.inside * lc[lo].left) { ci = hi; cj = lo; }
                    if (!slip_now[ci].present) continue;
                    // Build restored poses for (ci, cj)
                    PoseC ri[7], rj[7];
                    for (int idx = 0; idx < E.hist_len; ++idx) {
                        ri[idx] = E.slip_hist[idx][ci].present ? E.slip_hist[idx][ci] : E.hist[idx][ci];
                        rj[idx] = E.hist[idx][cj];
                    }
                    // reserved(restored, ci, cj)
                    const int H = E.hist_len;
                    if (!ri[H - 2].present || !rj[H - 2].present || !ri[H - 1].present || !rj[H - 1].present) continue;
                    if (StewardsEngine::overlap_of(ri[H - 2], rj[H - 2]) < 1.0 ||
                        StewardsEngine::overlap_of(ri[H - 1], rj[H - 1]) < 1.0 ||
                        StewardsEngine::side_of(ri[H - 1], rj[H - 1]) != StewardsEngine::side_of(ri[H - 2], rj[H - 2])) continue;
                    const int sign = -bend.inside;
                    const double fin0 = lc[ci].left, fin1 = lc[cj].left;
                    for (int age = H - 1; age >= 3; --age) {
                        const int w0 = H - age - 1;
                        int slip_cnt = 0;
                        for (int idx = H - age; idx < H; ++idx) if (E.slip_hist[idx][ci].present) ++slip_cnt;
                        if (slip_cnt == 0) continue;
                        bool win_ok = true;
                        for (int idx = w0; idx < H; ++idx) {
                            if (!ri[idx].present || !rj[idx].present ||
                                StewardsEngine::side_of(ri[idx], rj[idx]) != sign ||
                                StewardsEngine::overlap_of(ri[idx], rj[idx]) < 1.0 ||
                                std::min(ri[idx].s, rj[idx].s) < base + bend.entry) {
                                win_ok = false; break;
                            }
                        }
                        if (!win_ok) continue;
                        const PoseC& a = ri[w0 + 1];
                        const PoseC& b = rj[w0 + 1];
                        const double clear = sign * (b.x - a.x) - a.width - b.width;
                        if (clear < 0.10) continue;
                        bool mono_ok = true;
                        for (int idx = w0 + 1; idx < H - 1; ++idx) {
                            if (sign * (ri[idx + 1].x - ri[idx].x) < -0.04 ||
                                sign * (rj[idx].x - rj[idx + 1].x) > 0.10) { mono_ok = false; break; }
                        }
                        if (!mono_ok) continue;
                        const double delta = sign * (fin0 - a.x);
                        const double other = sign * (b.x - fin1);
                        if (delta < 0.50 || delta + other < 0.35 || other > std::min(0.15, 0.25 * delta)) continue;
                        bool any_close = false;
                        for (int idx = w0 + 1; idx < H; ++idx) {
                            if (sign * (b.x - rj[idx].x) > 0.20) { any_close = true; break; }
                        }
                        if (any_close) continue;
                        if (delta < 0.80 || other > -0.40 || delta - clear < 0.10 ||
                            std::fabs(rj[w0].x - b.x) > 0.10) continue;
                        bool mid_ok = false;
                        for (int idx = w0 + 2; idx < H - 1; ++idx) {
                            if (sign * (ri[idx].x - a.x) >= 0.20 && std::fabs(rj[idx].x - b.x) <= 0.10) {
                                mid_ok = true; break;
                            }
                        }
                        if (!mid_ok) continue;
                        PyObject* fd = PyDict_New();
                        set_i(fd, K.key_at, turn);
                        set_i(fd, K.key_start, turn - age + 1);
                        set_b(fd, K.key_evading, true);
                        PyObject* ctx = PyUnicode_FromString("corner_squeeze");
                        PyDict_SetItemString(fd, "context", ctx); Py_DECREF(ctx);
                        set_i(fd, K.key_samples, age);
                        set_f(fd, K.key_apex_m, decimal_round(base + bend.apex, 4));
                        set_f(fd, K.key_clearance_m, decimal_round(clear, 4));
                        set_f(fd, K.key_shift_m, decimal_round(delta, 4));
                        set_f(fd, K.key_other_shift_m, decimal_round(other, 4));
                        PyObject* sd = PyUnicode_FromString(sign > 0 ? "left" : "right");
                        PyDict_SetItemString(fd, "side", sd); Py_DECREF(sd);
                        set_f(fd, K.key_overlap_m, decimal_round(StewardsEngine::overlap_of(ri[H - 1], rj[H - 1]), 4));
                        set_i(fd, K.key_slip_samples, slip_cnt);
                        defense_note(E, turn, ci, cj, lc[ci].s, "unsafe_block", fd);
                        break;
                    }
                }
            }
        }

        // C2: near_misses avoidance
        int clean_seats[MAX_CARS], nc = 0;
        for (int i = 0; i < n; ++i) if (now[i].present) clean_seats[nc++] = i;
        std::sort(clean_seats, clean_seats + nc, [&](int a, int b) { return now[a].s < now[b].s; });
        for (int p = 0; p < nc; ++p) {
            const int i = clean_seats[p];
            for (int q = p + 1; q < nc; ++q) {
                const int j = clean_seats[q];
                if (now[j].s - now[i].s > 7.0) break;
                if (!E.reserved_at(E.hist_len, i, j) || duel_pend[i][j] ||
                    in_traffic_c(E, lc, n, L, i, j)) continue;
                const int dirs[2][2] = {{i, j}, {j, i}};
                for (int d = 0; d < 2; ++d) {
                    const int ai = dirs[d][0], bj = dirs[d][1];
                    const PoseC& pp = now[ai];
                    const PoseC& qq = now[bj];
                    const int sign = StewardsEngine::side_of(pp, qq);
                    const int lo = (ai < bj) ? ai : bj;
                    const int hi = (ai < bj) ? bj : ai;
                    const CornerClaimC& claim = E.priority[lo][hi];
                    const double lane = lc[bj].width;
                    const double room = pp.edge - double(sign) * pp.x - pp.width;
                    const int H = E.hist_len;
                    for (int age = 2; age < H; ++age) {
                        const PoseC& oa = E.hist[H - age - 1][ai];
                        const PoseC& ob = E.hist[H - age - 1][bj];
                        if (!oa.present || !ob.present) break;
                        if (StewardsEngine::side_of(oa, ob) != sign ||
                            StewardsEngine::overlap_of(oa, ob) < 1.0) break;
                        const double shift = double(sign) * (pp.x - oa.x);
                        if (shift < 0.60) continue;
                        bool back_move = false;
                        for (int idx = H - age; idx < H; ++idx) {
                            if (double(sign) * (E.hist[idx][bj].x - ob.x) < -0.20) { back_move = true; break; }
                        }
                        if (back_move) continue;
                        if (claim.active && claim.challenger == bj &&
                            oa.edge - double(sign) * oa.x - oa.width >= lane &&
                            room < lane - 1.e-8) {
                            PyObject* fd = PyDict_New();
                            set_i(fd, K.key_at, turn);
                            set_i(fd, K.key_start, turn - age);
                            set_i(fd, K.key_priority, bj);
                            set_f(fd, K.key_apex_m, decimal_round(claim.apex, 4));
                            set_f(fd, K.key_room_m, decimal_round(room, 4));
                            set_f(fd, K.key_required_m, decimal_round(lane, 4));
                            defense_note(E, turn, ai, bj, lc[ai].s, "no_space", fd);
                            break;
                        }
                        if (double(sign) * (ob.x - oa.x) >= oa.width + ob.width + 0.10 &&
                            double(sign) * (ob.x - pp.x) <= oa.width + ob.width - 0.10 &&
                            shift >= 0.80 && double(sign) * (qq.x - ob.x) >= 0.40) {
                            bool mid = false;
                            for (int idx = H - age; idx < H - 1; ++idx) {
                                if (double(sign) * (E.hist[idx][ai].x - oa.x) >= 0.20 &&
                                    std::fabs(E.hist[idx][bj].x - ob.x) <= 0.10) { mid = true; break; }
                            }
                            if (mid) {
                                PyObject* fd = PyDict_New();
                                set_i(fd, K.key_at, turn);
                                set_i(fd, K.key_start, turn - age);
                                set_b(fd, K.key_evading, true);
                                set_f(fd, K.key_shift_m, decimal_round(shift, 4));
                                set_f(fd, K.key_overlap_m, decimal_round(StewardsEngine::overlap_of(pp, qq), 4));
                                defense_note(E, turn, ai, bj, lc[ai].s, "unsafe_block", fd);
                                break;
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- PART D: DefenseReview expiry + pair observation ----
    for (int i = 0; i < n; ++i) {
        if (E.defended[i].active && (!lc[i].on_track || lc[i].s >= E.defended[i].until)) {
            E.defended[i].active = false;
        }
        if (E.charged[i].active && (!lc[i].on_track || lc[i].s >= E.charged[i].until)) {
            E.charged[i].active = false;
        }
    }

    E.prev_pairs.swap(E.pairs);
    E.pairs.clear();

    if (!rc_yellow) {
        struct LineEnt { double mod_s; int seat; };
        LineEnt line[MAX_CARS];
        int nl = 0;
        for (int i = 0; i < n; ++i) {
            if (lc[i].on_track) line[nl++] = {py_mod(lc[i].s, L), i};
        }
        std::sort(line, line + nl, [](const LineEnt& a, const LineEnt& b) {
            if (a.mod_s != b.mod_s) return a.mod_s < b.mod_s;
            return a.seat < b.seat;
        });

        auto neighbor = [&](int pos, int step) -> int {
            const uint32_t allowed = E.passable_bits(line[pos].seat);
            if (!allowed) return (pos + step + nl) % nl;
            for (int off = 1; off < nl; ++off) {
                int k = (pos + step * off) % nl;
                if (k < 0) k += nl;
                if (!(allowed & (1u << line[k].seat))) return k;
            }
            return pos;
        };

        auto is_racing = [&](int idx) -> bool {
            const LiveCar& r = lc[idx];
            if (r.blue_for >= 0 && !(E.passable_bits(idx) & (1u << r.blue_for))) return false;
            return r.no_flag && r.v >= 25.0 && r.pit_racing_or_req && r.reason_bits == 0;
        };

        auto is_crowded = [&](int front_pos, int rear_pos) -> bool {
            if (nl < 3) return false;
            const int ps_arr[2] = {front_pos, rear_pos};
            const int st_arr[2] = {1, -1};
            const double gp_arr[2] = {25.0, 8.0};
            for (int q = 0; q < 2; ++q) {
                const int k = neighbor(ps_arr[q], st_arr[q]);
                if (k == front_pos || k == rear_pos) continue;
                const LiveCar& car = lc[line[ps_arr[q]].seat];
                const LiveCar& oth = lc[line[k].seat];
                const double dist = py_mod(double(st_arr[q]) * (oth.s - car.s), L);
                if (dist < gp_arr[q] && std::fabs(oth.left - car.left) < 3.0) return true;
            }
            return false;
        };

        for (int pos = 0; pos < nl; ++pos) {
            const int i = line[pos].seat;
            const int rear_pos = neighbor(pos, -1);
            const int j = line[rear_pos].seat;
            const LiveCar& a = lc[i];
            const LiveCar& b = lc[j];
            const double gap_ab = a.s - b.s;
            if (!(gap_ab > 0.0 && gap_ab <= std::min(45.0, 0.9 * b.v))) continue;
            if (neighbor(rear_pos, 1) != pos || !a.has_free_left || !b.has_free_left ||
                !is_racing(i) || !is_racing(j) || is_crowded(pos, rear_pos) ||
                duel_pend[i][j]) {
                continue;
            }
            const int pi = S.track_index(a.s);
            const int qi = S.track_index(b.s);
            DuelC* existing = nullptr;
            for (auto& d : E.prev_pairs) {
                if (d.i == i && d.j == j) { existing = &d; break; }
            }
            if (S.straights_u8[pi] && S.straights_u8[qi]) {
                if (existing) E.pairs.push_back(*existing);
                else { DuelC nd{}; nd.i = i; nd.j = j; E.pairs.push_back(nd); }
            } else {
                if (!existing) continue;
                // Check max(abs(rows_k[pi]), abs(rows_k[qi])) >= 0.0018
                const double kpi = std::fabs(S.rows_native_ptr[pi].curvature);
                const double kqi = std::fabs(S.rows_native_ptr[qi].curvature);
                if (std::max(kpi, kqi) >= 0.0018) continue;
                E.pairs.push_back(*existing);
            }

            // ---- _observe(i, j, pair) ----
            DuelC& pair = E.pairs.back();
            const double x = a.free_left, y = b.free_left;
            const double ac_a = std::fabs(py_cos(a.yaw)), as_a = std::fabs(py_sin(a.yaw));
            const double ac_b = std::fabs(py_cos(b.yaw)), as_b = std::fabs(py_sin(b.yaw));
            const double span = 0.5 * (ac_a * a.width + as_a * a.length);
            const double rear_sp = 0.5 * (ac_b * b.width + as_b * b.length);
            const double half = 0.5 * (ac_a * a.length + as_a * a.width) + 0.5 * (ac_b * b.length + as_b * b.width);
            const double edge = S.half_width(a.s) - span;
            DefSampleC pt{turn, x, y, a.s - b.s, b.v - a.v, half, span + rear_sp,
                          edge - x, edge + x, b.brake, a.ax <= -3.0};
            pair.add(pt);

            DefenseMarkC& first = E.defended[i];
            if (first.active && double(first.sign) * (x - first.origin) <= 0.45) {
                first.returned = true;
            }

            // pair.cover()
            bool has_cover = false;
            int cov_sign = 0, cov_start = 0;
            double cov_origin = 0.0;
            bool cov_triple = false;
            {
                const int op_start_sv = pair.pursuit.op_start;
                const int op_sign_sv = pair.pursuit.op_sign;
                const double op_origin_sv = pair.pursuit.op_origin;
                const bool triple = pair.pursuit.step(pt.tick, pt.x, pt.y);
                if (pair.pursuit.cov_count > 0 && pair.pursuit.cov_turn[pair.pursuit.cov_count - 1] == pt.tick) {
                    has_cover = true;
                    cov_sign = op_sign_sv; cov_origin = op_origin_sv; cov_start = op_start_sv; cov_triple = triple;
                } else if (pair.n_frames >= 4 && std::fabs(pt.y - pt.x) <= 0.95) {
                    const DefSampleC& prev_f = pair.frames[pair.n_frames - 2];
                    if (std::fabs(prev_f.y - prev_f.x) > 0.95) {
                        const int sgn = (prev_f.y > prev_f.x) ? 1 : -1;
                        if (double(sgn) * (pt.x - prev_f.x) > std::max(0.04, double(sgn) * (prev_f.y - pt.y))) {
                            for (int fi = 0; fi < pair.n_frames; ++fi) {
                                const DefSampleC& old_f = pair.frames[fi];
                                if (pt.tick - old_f.tick < 3) break;
                                if (double(sgn) * (old_f.y - old_f.x) >= 1.65 &&
                                    double(sgn) * (pt.x - old_f.x) >= 1.25) {
                                    bool all_stat = true;
                                    for (int fk = fi; fk < pair.n_frames; ++fk) {
                                        if (std::fabs(pair.frames[fk].y - old_f.y) > 0.35) { all_stat = false; break; }
                                    }
                                    if (all_stat) {
                                        has_cover = true;
                                        cov_sign = sgn; cov_origin = old_f.x; cov_start = old_f.tick; cov_triple = false;
                                        break;
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // pair.danger()
            const bool approach = (next_gate_s(L, a.s, E.cp_entries) - a.s) <= 180.0;
            string ev_reason;
            PyObject* ev_fields = nullptr;
            if (pair.n_frames >= 4) {
                const int NF = pair.n_frames;
                const DefSampleC& pf = pair.frames[NF - 1];
                const int max_age = std::min(6, NF - 1);
                for (int age = max_age; age >= 2; --age) {
                    const DefSampleC& old_f = pair.frames[NF - age - 1];
                    const int sgn = (old_f.y > old_f.x) ? 1 : -1;
                    const double move = double(sgn) * (pf.x - old_f.x);
                    if (move < 0.60 || double(sgn) * (pf.y - old_f.y) < -0.25) continue;
                    bool lunged = false;
                    for (int fk = NF - age; fk < NF; ++fk) {
                        if (double(sgn) * (pair.frames[fk].y - old_f.y) < -0.25) { lunged = true; break; }
                    }
                    if (lunged) continue;
                    const double clear = double(sgn) * (old_f.y - old_f.x) - old_f.width;
                    const double room = pf.room(sgn);
                    const bool alongside = (old_f.gap <= old_f.half - 1.0 &&
                                            pair.frames[NF - age].gap <= pair.frames[NF - age].half - 1.0 &&
                                            clear >= -0.10);
                    const bool returning = (first.active && first.sign == -sgn && approach &&
                                            old_f.tick >= first.tick && double(sgn) * (old_f.y - old_f.x) >= 1.4);
                    if ((alongside || returning) && old_f.room(sgn) >= b.width && room < b.width - 1.e-8) {
                        if (!E.return_review || alongside) {
                            ev_reason = "no_space";
                            ev_fields = PyDict_New();
                            set_i(ev_fields, K.key_start, old_f.tick);
                            set_f(ev_fields, K.key_room_m, decimal_round(room, 4));
                            set_f(ev_fields, K.key_required_m, decimal_round(b.width, 4));
                            set_b(ev_fields, K.key_alongside, alongside);
                            break;
                        }
                        // return_review path (rings-0101-r1)
                        int st_idx = -1;
                        for (int fk = NF - age; fk < NF; ++fk) {
                            if (double(sgn) * (pair.frames[fk].x - old_f.x) >= 0.15) { st_idx = fk; break; }
                        }
                        if (st_idx >= 0) {
                            const DefSampleC& started = pair.frames[st_idx];
                            bool evading = false;
                            for (int fk = NF - age; fk < NF; ++fk) {
                                const DefSampleC& qf = pair.frames[fk];
                                if (qf.tick > started.tick &&
                                    (double(sgn) * (qf.y - started.y) >= 0.40 ||
                                     qf.brake >= std::max(0.35, started.brake + 0.25))) {
                                    evading = true; break;
                                }
                            }
                            const double closing = std::max({0.0, old_f.closing, pf.closing});
                            const double net = pf.gap - pf.half;
                            const double lim = std::max({15.0, 0.25 * b.v, (evading ? 1.5 : 1.0) * closing});
                            if (net <= lim) {
                                ev_reason = "no_space";
                                ev_fields = PyDict_New();
                                set_i(ev_fields, K.key_start, old_f.tick);
                                set_f(ev_fields, K.key_room_m, decimal_round(room, 4));
                                set_f(ev_fields, K.key_required_m, decimal_round(b.width, 4));
                                set_b(ev_fields, K.key_alongside, alongside);
                                PyObject* ctx = PyUnicode_FromString("defense_return");
                                PyDict_SetItemString(ev_fields, "context", ctx); Py_DECREF(ctx);
                                set_f(ev_fields, K.key_clearance_m, decimal_round(net, 4));
                                set_f(ev_fields, K.key_closing_mps, decimal_round(closing, 4));
                                set_b(ev_fields, K.key_evading, evading);
                                set_f(ev_fields, K.key_limit_m, decimal_round(lim, 4));
                                break;
                            }
                        }
                    }
                    if (move < 0.8 || clear < 0.10 || double(sgn) * (old_f.y - pf.x) > old_f.width - 0.10) continue;
                    int st_idx = -1;
                    for (int fk = NF - age; fk < NF; ++fk) {
                        if (double(sgn) * (pair.frames[fk].x - old_f.x) >= 0.15) { st_idx = fk; break; }
                    }
                    if (st_idx < 0) continue;
                    const DefSampleC& started = pair.frames[st_idx];
                    if (std::fabs(started.y - old_f.y) > 0.15) continue;
                    bool evading = (double(sgn) * (pf.y - started.y) >= 0.40);
                    if (!evading) {
                        for (int fk = 0; fk < NF; ++fk) {
                            const DefSampleC& qf = pair.frames[fk];
                            if (qf.tick > started.tick && qf.brake >= std::max(0.35, started.brake + 0.25)) {
                                evading = true; break;
                            }
                        }
                    }
                    if (!evading && double(sgn) * (pf.y - pf.x) > pf.width - 0.10) continue;
                    if (pair.has_braking && old_f.tick >= pair.braking_tick && NF >= age + 4) {
                        const DefSampleC& before = pair.frames[NF - age - 4];
                        if (std::fabs(old_f.x - before.x) <= 0.25 && pf.gap <= 25.0) {
                            if (!E.braking_review) {
                                ev_reason = "braking_move";
                                ev_fields = PyDict_New();
                                set_i(ev_fields, K.key_start, old_f.tick);
                                set_i(ev_fields, K.key_braking, pair.braking_tick);
                                set_f(ev_fields, K.key_shift_m, decimal_round(move, 4));
                                break;
                            }
                            const double clearance = pf.gap - pf.half;
                            const double closing = std::max({0.0, old_f.closing, pf.closing});
                            const double horizon = evading ? 1.5 : 1.0;
                            if (clearance <= std::max(1.0, horizon * closing)) {
                                ev_reason = "braking_move";
                                ev_fields = PyDict_New();
                                set_i(ev_fields, K.key_start, old_f.tick);
                                set_i(ev_fields, K.key_braking, pair.braking_tick);
                                set_f(ev_fields, K.key_shift_m, decimal_round(move, 4));
                                set_f(ev_fields, K.key_clearance_m, decimal_round(clearance, 4));
                                set_f(ev_fields, K.key_closing_mps, decimal_round(closing, 4));
                                set_b(ev_fields, K.key_evading, evading);
                                break;
                            }
                        }
                    }
                    const double net = pf.gap - pf.half;
                    const bool imminent = (net <= 0.0) || (old_f.closing > 0.0 && net <= 0.65 * old_f.closing);
                    if (imminent) {
                        ev_reason = "unsafe_block";
                        ev_fields = PyDict_New();
                        set_i(ev_fields, K.key_start, old_f.tick);
                        set_f(ev_fields, K.key_clearance_m, decimal_round(net, 4));
                        set_f(ev_fields, K.key_closing_mps, decimal_round(old_f.closing, 4));
                        set_b(ev_fields, K.key_evading, evading);
                        break;
                    }
                }
            }

            const bool had_first = first.active;
            const DefenseMarkC first_snap = first;
            if (has_cover) {
                if (!first.active) {
                    first = {true, turn, j, cov_sign, cov_origin, next_gate_s(L, a.s, E.turn_gates), false};
                } else if (ev_reason.empty()) {
                    const bool crossed = double(first.sign) * (x - first.origin) <= -0.60;
                    const bool repeated = first.returned && (cov_sign == first.sign);
                    if (crossed || repeated || cov_triple) {
                        ev_reason = (crossed || repeated) ? "second_block" : "weaving";
                        ev_fields = PyDict_New();
                        set_i(ev_fields, K.key_start, cov_start);
                        set_f(ev_fields, K.key_origin_m, decimal_round(first.origin, 4));
                        PyObject* covs = PyList_New(pair.pursuit.cov_count);
                        for (int ck = 0; ck < pair.pursuit.cov_count; ++ck) {
                            PyList_SET_ITEM(covs, ck, PyLong_FromLong(pair.pursuit.cov_turn[ck]));
                        }
                        PyDict_SetItemString(ev_fields, "covers", covs);
                        Py_DECREF(covs);
                    }
                }
            }

            if (!ev_reason.empty() && ev_fields) {
                if (had_first) {
                    set_i(ev_fields, K.key_first, first_snap.tick);
                    set_i(ev_fields, K.key_first_other, first_snap.other);
                }
                // Exact defense.py key order: at, gap, lead_m, rear_m, **fields
                PyObject* ordered = PyDict_New();
                set_i(ordered, K.key_at, turn);
                set_f(ordered, K.key_gap, decimal_round(pt.gap, 4));
                set_f(ordered, K.key_lead_m, decimal_round(x, 4));
                set_f(ordered, K.key_rear_m, decimal_round(y, 4));
                PyDict_Update(ordered, ev_fields);
                Py_DECREF(ev_fields);
                defense_note(E, turn, i, j, a.s, ev_reason, ordered);
            }
        }
    }

    // ---- PART E: DefenseReview._resolve() ----
    for (int i = 0; i < n; ++i) {
        PendingNoteC& pn = E.pending[i];
        if (!pn.active) continue;
        const int j = pn.other;
        if (touching_mat[i][j] || duel_pend[i][j]) {
            Py_XDECREF(pn.fields); pn.fields = nullptr; pn.active = false;
            continue;
        }
        if (turn - pn.start_tick < 3 && turn < E.max_ticks && !g_done && lc[i].on_track && lc[j].on_track) {
            continue;
        }
        // Issue penalty via official rc.record + rc.warn
        PyObject* fields = pn.fields;
        pn.fields = nullptr;
        pn.active = false;
        PyObject* rec_fn = PyObject_GetAttrString(rc_obj, "record");
        PyObject* warn_fn = PyObject_GetAttrString(rc_obj, "warn");
        if (rec_fn && warn_fn) {
            PyObject* py_i = PyLong_FromLong(i);
            PyObject* py_s = PyFloat_FromDouble(pn.s);
            PyObject* py_rsn = PyUnicode_FromString(pn.reason.c_str());
            PyObject* py_dec = PyUnicode_FromString("penalty");
            // Exact defense.py key order: other=j, **fields
            PyObject* rec_kw = PyDict_New();
            PyObject* py_j = PyLong_FromLong(j);
            PyDict_SetItemString(rec_kw, "other", py_j);
            Py_DECREF(py_j);
            PyDict_Update(rec_kw, fields);
            PyObject* r_args = PyTuple_Pack(4, py_i, py_s, py_rsn, py_dec);
            PyObject* r_res = PyObject_Call(rec_fn, r_args, rec_kw);
            Py_XDECREF(r_res); Py_DECREF(r_args); Py_DECREF(rec_kw);
            PyObject* py_sec = PyLong_FromLong(pn.seconds);
            PyObject* w_res = PyObject_CallFunctionObjArgs(warn_fn, py_i, PyList_GET_ITEM(cars_list, i), py_rsn, py_sec, nullptr);
            Py_XDECREF(w_res);
            Py_DECREF(py_i); Py_DECREF(py_s); Py_DECREF(py_rsn); Py_DECREF(py_dec); Py_DECREF(py_sec);
        }
        Py_XDECREF(rec_fn); Py_XDECREF(warn_fn);
        Py_XDECREF(fields);
        E.charged[i] = {true, turn, next_gate_s(L, pn.s, E.turn_gates)};
    }
}

// ============================================================================
// 4. On-Demand Sync of C++ RoadSpace -> Python space (for contact ticks and handoff to Python)
// ============================================================================
inline bool sync_space_to_python(const TurboSession& S, const StewardsEngine& E, PyObject* space_obj) {
    PyObject* hist_dq = PyObject_GetAttrString(space_obj, "history");
    PyObject* chist_dq = PyObject_GetAttrString(space_obj, "corner_history");
    PyObject* prio_dict = PyObject_GetAttrString(space_obj, "priority");
    if (!hist_dq || !prio_dict) {
        Py_XDECREF(hist_dq); Py_XDECREF(chist_dq); Py_XDECREF(prio_dict);
        return false;
    }
    auto make_pose = [&](const PoseC& p) -> PyObject* {
        PyObject* args[6] = {
            PyFloat_FromDouble(p.s), PyFloat_FromDouble(p.x),
            PyFloat_FromDouble(p.length), PyFloat_FromDouble(p.width),
            PyFloat_FromDouble(p.axle), PyFloat_FromDouble(p.edge),
        };
        PyObject* obj = PyObject_Vectorcall(E.cls_Pose, args, 6, nullptr);
        for (int k = 0; k < 6; ++k) Py_DECREF(args[k]);
        return obj;
    };
    PyObject* m_clear = PyUnicode_FromString("clear");
    PyObject* m_append = PyUnicode_FromString("append");
    Py_XDECREF(PyObject_CallMethodNoArgs(hist_dq, m_clear));
    if (chist_dq && chist_dq != Py_None) Py_XDECREF(PyObject_CallMethodNoArgs(chist_dq, m_clear));
    for (int h = 0; h < E.hist_len; ++h) {
        PyObject* row = PyDict_New();
        for (int i = 0; i < S.n_cars; ++i) {
            if (!E.hist[h][i].present) continue;
            PyObject* pi = PyLong_FromLong(i);
            PyObject* po = make_pose(E.hist[h][i]);
            if (po) {
                PyDict_SetItem(row, pi, po);
                Py_DECREF(po);
            }
            Py_DECREF(pi);
        }
        Py_XDECREF(PyObject_CallMethodOneArg(hist_dq, m_append, row));
        Py_DECREF(row);
        if (chist_dq && chist_dq != Py_None) {
            PyObject* srow = PyDict_New();
            PyObject* nrow = PyDict_New();
            for (int i = 0; i < S.n_cars; ++i) {
                if (E.slip_hist[h][i].present) {
                    PyObject* pi = PyLong_FromLong(i);
                    PyObject* po = make_pose(E.slip_hist[h][i]);
                    if (po) {
                        PyDict_SetItem(srow, pi, po);
                        Py_DECREF(po);
                    }
                    Py_DECREF(pi);
                }
                if (E.nearby_hist[h][i].present) {
                    PyObject* pi = PyLong_FromLong(i);
                    PyObject* tup = PyTuple_New(3);
                    PyTuple_SET_ITEM(tup, 0, PyFloat_FromDouble(E.nearby_hist[h][i].s));
                    PyTuple_SET_ITEM(tup, 1, PyFloat_FromDouble(E.nearby_hist[h][i].x));
                    PyTuple_SET_ITEM(tup, 2, PyLong_FromUnsignedLong(E.nearby_hist[h][i].allowed));
                    PyDict_SetItem(nrow, pi, tup);
                    Py_DECREF(pi); Py_DECREF(tup);
                }
            }
            PyObject* ctup = PyTuple_Pack(2, srow, nrow);
            Py_XDECREF(PyObject_CallMethodOneArg(chist_dq, m_append, ctup));
            Py_DECREF(ctup); Py_DECREF(srow); Py_DECREF(nrow);
        }
    }
    Py_DECREF(m_clear);
    Py_DECREF(m_append);
    PyDict_Clear(prio_dict);
    for (int lo = 0; lo < S.n_cars; ++lo) {
        for (int hi = lo + 1; hi < S.n_cars; ++hi) {
            const CornerClaimC& cl = E.priority[lo][hi];
            if (!cl.active) continue;
            PyObject* k = PyTuple_New(2);
            PyTuple_SET_ITEM(k, 0, PyLong_FromLong(lo));
            PyTuple_SET_ITEM(k, 1, PyLong_FromLong(hi));
            PyObject* v = PyTuple_New(4);
            PyTuple_SET_ITEM(v, 0, PyLong_FromLong(cl.challenger));
            PyTuple_SET_ITEM(v, 1, PyFloat_FromDouble(cl.apex));
            PyTuple_SET_ITEM(v, 2, PyFloat_FromDouble(cl.end));
            PyTuple_SET_ITEM(v, 3, PyLong_FromLong(cl.direction));
            PyDict_SetItem(prio_dict, k, v);
            Py_DECREF(k); Py_DECREF(v);
        }
    }
    Py_DECREF(hist_dq); Py_XDECREF(chist_dq); Py_DECREF(prio_dict);
    return true;
}

// ============================================================================
// 5. Fast-Exact C++17 SportingControl.review()
// Returns 1 if handled by the native path (including blue_for, blue_pairs, defense!), 0 -> fallback to Python
// ============================================================================
inline int sporting_review_fast_c(
    TurboSession& S, StewardsEngine& E,
    int turn, bool g_done,
    PyObject* rc_obj, PyObject* active_list, PyObject* cars_list, PyObject* previous_list,
    PyObject* pits_list, PyObject* traces_list, PyObject* orders_dict,
    PyObject* slow_list, PyObject* stat_list, PyObject* obstr_list,
    PyObject* debt_list, PyObject* rec_until_list,
    PyObject* pace_ticks_list, PyObject* rc_free_left,
    PyObject* bp_obj, PyObject* bp_mask_list, PyObject* bp_pass_list,
    bool has_blue_obj, PyObject* blue_windows, bool has_weaving_defense)
{
    const int n = S.n_cars;
    const double L = S.length;
    const Py_ssize_t na = PyList_GET_SIZE(active_list);

    // Pre-scan all active cars to verify clean green-flag fast-path preconditions
    for (Py_ssize_t k = 0; k < na; ++k) {
        const int i = int(PyLong_AsLongLong(PyList_GET_ITEM(active_list, k)));
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        PyObject* fl = PyDict_GetItem(c, K.flag);
        if (str_eq(fl, K.BLACK, "BLACK") || str_eq(fl, K.RETIRED, "RETIRED")) return 0;
        PyObject* fin = PyDict_GetItem(c, K.finish);
        if (fin && fin != Py_None) return 0;
        PyObject* ln = PyDict_GetItem(c, K.lane);
        if (ln && !str_eq(ln, K.TRACK, "TRACK")) return 0;
        PyObject* tr = PyList_GET_ITEM(traces_list, i);
        const uint32_t rb = extract_reason_bits(PyDict_GetItem(tr, K.reasons));
        if (rb & (RB_ROLLOVER | RB_WHEEL_LOSS | RB_TRACK_LIMITS | RB_WALL)) return 0;
        const double v = dict_dbl(c, K.v);
        if (v < 3.0) return 0;
        if (v < 12.0 && std::fabs(py_sin(dict_dbl(c, K.yaw))) >= 0.707) return 0;
        // Check slow_driving precondition (if turn > 50 and car slow or has existing ticks)
        if (pace_ticks_list && turn > 50) {
            const int64_t pt = PyLong_AsLongLong(PyList_GET_ITEM(pace_ticks_list, i));
            if (pt != 0) return 0;
            if (v < 15.0) {
                PyObject* cmd = orders_dict ? PyDict_GetItem(orders_dict, PyList_GET_ITEM(active_list, k)) : nullptr;
                const double ped = cmd ? dict_dbl(cmd, K.pedal, 0.0) : 0.0;
                if (ped <= 0.25) return 0;
            }
        }
    }
    // Check non-active cars for pace_review too if turn > 50
    if (pace_ticks_list && turn > 50) {
        for (int i = 0; i < n; ++i) {
            if (PyLong_AsLongLong(PyList_GET_ITEM(pace_ticks_list, i)) != 0) return 0;
        }
    }

    // 1. Update slow, stationary, obstructing, slow_debt, recovery_until for active cars (all v >= 3.0)
    auto set_lst_i = [](PyObject* lst, int idx, int64_t val) {
        PyObject* cur = PyList_GET_ITEM(lst, idx);
        if (PyLong_AsLongLong(cur) == val) return;
        PyObject* nv = PyLong_FromLongLong(val);
        PyList_SET_ITEM(lst, idx, nv);
        Py_DECREF(cur);
    };
    for (Py_ssize_t k = 0; k < na; ++k) {
        const int i = int(PyLong_AsLongLong(PyList_GET_ITEM(active_list, k)));
        set_lst_i(slow_list, i, 0);
        set_lst_i(stat_list, i, 0);
        set_lst_i(obstr_list, i, 0);
        const int64_t debt = PyLong_AsLongLong(PyList_GET_ITEM(debt_list, i));
        if (debt > 0) {
            const int64_t nd = debt - 1;
            set_lst_i(debt_list, i, nd);
            if (nd == 0) {
                set_lst_i(rec_until_list, i, 0);
            } else if (dict_int(PyList_GET_ITEM(cars_list, i), K.gear, 1) != -1 &&
                       PyLong_AsLongLong(PyList_GET_ITEM(rec_until_list, i)) != 0) {
                set_lst_i(rec_until_list, i, -1);
            }
        } else {
            set_lst_i(rec_until_list, i, 0);
        }
    }

    // 2. Giant O(N^2) race_flag + blue_for + vsc_delta + vsc_reference loop (ZERO Python running() calls)
    struct BfSnap {
        double s, v;
        bool road, ghost;
        int prev_blue_for;
    };
    BfSnap bf[MAX_CARS];
    bool any_blue_assigned = false;
    for (int i = 0; i < n; ++i) {
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        bf[i].s = dict_dbl(c, K.s);
        bf[i].v = dict_dbl(c, K.v);
        PyObject* ln = PyDict_GetItem(c, K.lane);
        bf[i].road = car_running(c) && (!ln || str_eq(ln, K.TRACK, "TRACK"));
        bf[i].ghost = dict_bool(c, K.ghost);
        PyObject* pbf = PyDict_GetItem(PyList_GET_ITEM(previous_list, i), K.blue_for);
        bf[i].prev_blue_for = (pbf && pbf != Py_None) ? int(PyLong_AsLongLong(pbf)) : -1;
    }

    for (int i = 0; i < n; ++i) {
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        PyDict_SetItem(c, K.race_flag, K.GREEN);
        int best_j = -1;
        double best_gap = 1e18;
        if (bf[i].road && L > 0.0) {
            for (int j = 0; j < n; ++j) {
                if (!bf[j].road || bf[j].s <= bf[i].s) continue;
                if (has_blue_obj && (bf[i].ghost || bf[j].ghost)) continue;
                const double g_ij = rc_gap_s(bf[i].s, bf[j].s, L);
                if (!(g_ij > 0.0 && g_ij < 1.2 * bf[j].v)) continue;
                const bool faster = (bf[j].v > bf[i].v) ||
                                    (has_blue_obj && bf[i].prev_blue_for == j &&
                                     bf[j].v >= bf[i].v - 0.2 && g_ij < 0.8 * bf[j].v);
                if (!faster) continue;
                if (best_j < 0 || g_ij < best_gap || (g_ij == best_gap && j < best_j)) {
                    best_gap = g_ij;
                    best_j = j;
                }
            }
        }
        if (best_j >= 0) {
            set_i(c, K.blue_for, best_j);
            any_blue_assigned = true;
        } else {
            PyDict_SetItem(c, K.blue_for, Py_None);
        }
        PyDict_SetItem(c, K.vsc_delta, Py_None);
        PyDict_SetItem(c, K.vsc_reference, Py_None);
    }

    // 3. BluePairs.update() natively in C++
    if (bp_obj && bp_obj != Py_None) {
        blue_pairs_update_c(S, E, turn, false, cars_list, pits_list, bp_obj, bp_mask_list, bp_pass_list);
    }

    // 4. BlueFlags.review(): if any blue_for or existing windows, let Python handle it cleanly
    if (has_blue_obj && (any_blue_assigned || (blue_windows && PyDict_Size(blue_windows) > 0))) {
        PyObject* blue_obj = PyObject_GetAttrString(rc_obj, "blue");
        if (blue_obj && blue_obj != Py_None) {
            PyObject* rev_fn = PyObject_GetAttrString(blue_obj, "review");
            if (rev_fn) {
                PyObject* res = PyObject_CallFunctionObjArgs(rev_fn, rc_obj, traces_list, nullptr);
                Py_XDECREF(res);
                Py_DECREF(rev_fn);
            }
        }
        Py_XDECREF(blue_obj);
    }

    // 5. DefenseReview.review() (includes RoadSpace.sample + corners + near_misses) natively in C++
    if (has_weaving_defense) {
        defense_review_c(S, E, turn, false, false, g_done,
                         rc_obj, cars_list, pits_list, traces_list, rc_free_left, nullptr, nullptr);
    }
    return 1;
}

} // namespace turbo
