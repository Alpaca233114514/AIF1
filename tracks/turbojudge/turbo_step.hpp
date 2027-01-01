// TurboJudge: Fused C++17 Physics + Commit + Weather-Passage + ERS-Update + Prepare.
#pragma once

#include "turbo_wire.hpp"
#include <array>

namespace turbo {

inline void set_f(PyObject* d, PyObject* k, double v) {
    PyObject* o = PyFloat_FromDouble(v);
    PyDict_SetItem(d, k, o);
    Py_DECREF(o);
}

inline void set_i(PyObject* d, PyObject* k, int64_t v) {
    PyObject* o = PyLong_FromLongLong(v);
    PyDict_SetItem(d, k, o);
    Py_DECREF(o);
}

inline void set_b(PyObject* d, PyObject* k, bool v) {
    PyDict_SetItem(d, k, v ? Py_True : Py_False);
}

inline void set_list4_round(PyObject* d, PyObject* k, const double vals[4], int dec) {
    PyObject* lst = PyList_New(4);
    for (int i = 0; i < 4; ++i) {
        PyList_SET_ITEM(lst, i, PyFloat_FromDouble(py_round_exact(vals[i], dec)));
    }
    PyDict_SetItem(d, k, lst);
    Py_DECREF(lst);
}

inline double clamp_d(double x, double lo, double hi) {
    return x < lo ? lo : (x > hi ? hi : x);
}

// Exact C++ port of grip20.departure(g, width, s, left, path)
inline bool compute_departure(const TurboSession& S, double width, double s, double left,
                              const double path[4][3], double& out_first, double& out_last) {
    bool has_first = false;
    double first = 0.0, last = 0.0;
    double margin = std::fabs(left) - 0.5 * width - S.half_width(s);
    for (int k = 0; k < 4; ++k) {
        const double end = path[k][0];
        const double y = path[k][1];
        const double after = std::fabs(y) - 0.5 * width - S.half_width(end);
        if (margin > 0.0 || after > 0.0) {
            double edge = 0.0;
            if ((margin > 0.0) != (after > 0.0)) {
                edge = s + (end - s) * margin / (margin - after);
            }
            if (!has_first) {
                first = (margin > 0.0) ? s : edge;
                has_first = true;
            }
            last = (after > 0.0) ? end : edge;
        }
        s = end;
        margin = after;
    }
    if (!has_first) return false;
    out_first = first;
    out_last = last;
    return true;
}

// Exact C++ port of Tyres.update() + Tyres.refresh() directly from Output& y (ZERO TyreWork tuple)
inline double tyre_update_fused(const TurboSession& S, PyObject* tyre,
                                double ds, double speed, const Output& y,
                                double sf, double sr, int seat, int& out_kind) {
    PyObject* o_life = PyObject_GetAttr(tyre, K.life);
    PyObject* o_over = PyObject_GetAttr(tyre, K.overrun);
    PyObject* o_skin = PyObject_GetAttr(tyre, K.skin);
    PyObject* o_core = PyObject_GetAttr(tyre, K.core);
    PyObject* o_dmg  = PyObject_GetAttr(tyre, K.damage);
    PyObject* o_grip = PyObject_GetAttr(tyre, K.grip);
    PyObject* o_peak = PyObject_GetAttr(tyre, K.peak);
    PyObject* o_km   = PyObject_GetAttr(tyre, K.km);
    PyObject* o_opt  = PyObject_GetAttr(tyre, K.opt);
    PyObject* o_tau  = PyObject_GetAttr(tyre, K.tau);
    PyObject* o_comp = PyObject_GetAttr(tyre, K.compound);
    PyObject* o_sp   = PyObject_GetAttr(tyre, K.slick_peak);
    PyObject* o_dist = PyObject_GetAttr(tyre, K.distance);
    PyObject* o_kind = PyObject_GetAttr(tyre, K.kind);

    out_kind = int(PyLong_AsLongLong(o_kind));
    const double peak = PyFloat_AS_DOUBLE(o_peak);
    const double km = PyFloat_AS_DOUBLE(o_km);
    const double opt = PyFloat_AS_DOUBLE(o_opt);
    const double tau = PyFloat_AS_DOUBLE(o_tau);
    const bool has_comp = (o_comp != Py_None) && (PyObject_IsTrue(o_comp) > 0);
    const bool has_sp = (o_sp != Py_None);
    const double slick_peak = has_sp ? PyFloat_AS_DOUBLE(o_sp) : 0.0;
    const double dist = PyFloat_AS_DOUBLE(o_dist) + ds;

    double life[4], over[4], skin[4], core[4], dmg[4];
    for (int j = 0; j < 4; ++j) {
        life[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(o_life, j));
        over[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(o_over, j));
        skin[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(o_skin, j));
        core[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(o_core, j));
        dmg[j]  = PyFloat_AS_DOUBLE(PyList_GET_ITEM(o_dmg, j));
    }

    const double total_load = py_sum4(y.mean_load);
    double scrub = S.has_machines ? S.mach_scrub[seat] : 1.0;
    if (S.strategy && has_comp) {
        const double mass = S.has_machines ? S.mach_mass[seat] : 800.0;
        scrub *= 1.0 + 0.12 * std::max(0.0, total_load / (mass * 9.81) - 1.0);
    }

    const double lateral = std::min(2.0, y.lateral / 25.0);
    const double brake = std::min(1.2, y.brake / 32.0);
    const double power = std::min(1.3, y.drive / 16.0);
    const double scale = S.wear_scale;
    const bool coupled = S.coupled;
    const bool refined = S.refined;
    const bool prog = S.progressive_grip;
    const double base_heat = 35.0 + std::min(1.0, speed / 22.0) * 31.0;
    const double slip_heat = prog ? std::min(0.42, 0.08 * ds) : 1.1;
    const double inv_1000km = 1000.0 * km;

    double grip[4];
    double min_life = 1.0;
    for (int j = 0; j < 4; ++j) {
        const double load = (total_load != 0.0) ? (4.0 * y.mean_load[j] / total_load) : 0.0;
        const double stress = load * (0.52 + 0.80 * lateral + ((j < 2) ? 0.66 : 0.42) * brake + ((j >= 2) ? 0.49 * power : 0.0));
        if (coupled) {
            const double area = (j < 2) ? 1.0 : 1.30;
            const double skin_cap = area * 2050.0;
            const double core_cap = area * 6200.0;
            const double conduct = (skin[j] - core[j]) * skin_cap * 0.1 * 3.0 / tau;
            const double road = (skin[j] - 35.0) * (11.0 + 0.29 * speed) * std::min(1.5, y.mean_load[j] / 2000.0);
            const double air = (skin[j] - 24.0) * (15.0 + 0.8 * speed);
            const double lost = (air + road) * area * 0.1 * 0.975;
            const double rolling = 120.0 * ds * load * 0.25;
            skin[j] += (0.52 * y.work[j] - lost - conduct) / skin_cap + y.exchange[j];
            core[j] += (rolling + y.disc_transfer[j] + conduct) / core_cap;
        } else {
            const double heat_s = prog ? (stress - 0.38 * std::max(0.0, stress - 1.15)) : stress;
            const double target = base_heat + 35.0 * (heat_s - 0.48) + 0.16 * speed;
            const double friction = std::min(3.0, y.work[j] / 9000.0);
            skin[j] += (target - skin[j]) * 0.1 / tau + friction;
            if (refined) skin[j] += y.exchange[j];
            core[j] += (skin[j] - core[j]) * 0.1 / (2.0 * tau);
        }
        const double hot = std::max(0.0, skin[j] - opt - 14.0);
        dmg[j] = std::min(0.10, dmg[j] + hot * 0.000002 * scale);
        const double abrasion = y.work[j] / 5000.0;
        double wear = (ds * stress * (1.0 + hot * 0.025) + abrasion) * scrub * scale;
        if (refined) wear *= (1.0 + y.wear[j]);
        const double remaining = life[j] - wear / inv_1000km;
        if (has_comp && remaining < 0.0) over[j] -= remaining;
        life[j] = std::max(0.0, remaining);
        if (j == 0 || life[j] < min_life) min_life = life[j];

        // refresh()
        const double delta = 0.62 * skin[j] + 0.38 * core[j] - opt;
        const double heat_g = std::min(0.19, 0.00013 * py_pow(delta, 2.0));
        const double pk = has_sp ? (slick_peak + (peak - slick_peak) * life[j]) : peak;
        if (has_comp) {
            const double loss = 0.065 * (1.0 - life[j]) + 0.19 * py_pow(std::max(0.0, 1.0 - life[j] / 0.38), 2.0) + std::min(0.14, over[j] * 0.7);
            grip[j] = pk * std::max(0.60, 1.0 - heat_g - loss - dmg[j]);
        } else {
            const double loss = 0.045 * (1.0 - life[j]) + 0.45 * py_pow(std::max(0.0, 0.36 - life[j]), 1.65) + 0.82 * std::max(0.0, 0.15 - life[j]);
            grip[j] = (life[j] > 0.0) ? (pk * std::max(0.48, 1.0 - heat_g - loss - dmg[j])) : 0.30;
        }
    }
    (void)sf; (void)sr; (void)slip_heat;

    // Write back to Tyres object
    for (int j = 0; j < 4; ++j) {
        auto set_elem = [](PyObject* lst, int idx, double v) {
            PyObject* nf = PyFloat_FromDouble(v);
            PyObject* old = PyList_GET_ITEM(lst, idx);
            PyList_SET_ITEM(lst, idx, nf);
            Py_DECREF(old);
        };
        set_elem(o_life, j, life[j]);
        set_elem(o_over, j, over[j]);
        set_elem(o_skin, j, skin[j]);
        set_elem(o_core, j, core[j]);
        set_elem(o_dmg, j, dmg[j]);
        set_elem(o_grip, j, grip[j]);
    }
    PyObject* nd = PyFloat_FromDouble(dist);
    PyObject_SetAttr(tyre, K.distance, nd); Py_DECREF(nd);

    const double b_grip = std::min(1.04, 0.33 * (grip[0] + grip[1]) + 0.17 * (grip[2] + grip[3]));
    const double d_grip = std::min(1.04, (grip[2] + grip[3]) * 0.5);
    const double gl = grip[0] + grip[2];
    const double gr = grip[1] + grip[3];
    PyObject* ob = PyFloat_FromDouble(b_grip);
    PyObject* od = PyFloat_FromDouble(d_grip);
    PyObject* oc = PyTuple_New(2);
    PyTuple_SET_ITEM(oc, 0, PyFloat_FromDouble(std::sqrt(0.34 * gl + 0.16 * gr)));
    PyTuple_SET_ITEM(oc, 1, PyFloat_FromDouble(std::sqrt(0.16 * gl + 0.34 * gr)));
    PyObject_SetAttr(tyre, K.brake, ob); Py_DECREF(ob);
    PyObject_SetAttr(tyre, K.drive, od); Py_DECREF(od);
    PyObject_SetAttr(tyre, K.corner, oc); Py_DECREF(oc);

    Py_DECREF(o_life); Py_DECREF(o_over); Py_DECREF(o_skin); Py_DECREF(o_core);
    Py_DECREF(o_dmg); Py_DECREF(o_grip); Py_DECREF(o_peak); Py_DECREF(o_km);
    Py_DECREF(o_opt); Py_DECREF(o_tau); Py_DECREF(o_comp); Py_DECREF(o_sp);
    Py_DECREF(o_dist); Py_DECREF(o_kind);
    return min_life;
}

// ============================================================================
// 1. Fused Physics + Commit + Weather-Passage + Advance
// Returns:
//   (0, None)   -> ALL active cars committed in C++.
//   (1, states) -> check_pairs fired (grip20_step ran & start snapshots saved); Python runs combine/contacts/commit
//   (2, states) -> rare wall/rollover/terminal/damage/gate-miss after grip20_step; Python runs publish/commit
//   (3, None)   -> rare pitting/reverse/duels.recovery tick BEFORE grip20_step; Python runs standard path
// ============================================================================
inline PyObject* fused_physics_commit(
    TurboSession& S, int turn, double dt,
    PyObject* orders_dict, PyObject* previous_list, PyObject* active_list, PyObject* traces_list,
    PyObject* cars_list, PyObject* pits_list, PyObject* rubber_list,
    PyObject* film_removed, bool film_declared, int film_end,
    PyObject* crossings_list, PyObject* peak_list, PyObject* departures_dict,
    PyObject* ers_eligible, PyObject* ers_chasing, bool ers_enabled,
    bool rc_vsc, PyObject* rc_free_left, PyObject* rc_accelerating, bool has_duels, bool has_recovery)
{
    const Py_ssize_t na = PyList_GET_SIZE(active_list);
    if (na == 0 || na > MAX_CARS || has_recovery) {
        PyObject* r = PyTuple_New(2);
        PyTuple_SET_ITEM(r, 0, PyLong_FromLong(3));
        Py_INCREF(Py_None); PyTuple_SET_ITEM(r, 1, Py_None);
        return r;
    }

    int act_idx[MAX_CARS];
    PyObject* cmds[MAX_CARS];
    PyObject* cars_a[MAX_CARS];
    double ps[MAX_CARS], pl[MAX_CARS], pv[MAX_CARS];
    double targets[MAX_CARS];
    int reqs[MAX_CARS];
    int pit_phase_flag[MAX_CARS]{}; // 0=normal, 1=CLEARED, 2=COMMITTED

    // Pre-scan: bail out cleanly BEFORE mutating anything if any car is reversing
    for (Py_ssize_t k = 0; k < na; ++k) {
        const int i = int(PyLong_AsLongLong(PyList_GET_ITEM(active_list, k)));
        act_idx[k] = i;
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        cars_a[k] = c;
        PyObject* pc = PyList_GET_ITEM(previous_list, i);
        ps[k] = dict_dbl(pc, K.s);
        pl[k] = dict_dbl(pc, K.left);
        pv[k] = dict_dbl(pc, K.v);

        PyObject* py_i = PyList_GET_ITEM(active_list, k);
        PyObject* cmd = PyDict_GetItem(orders_dict, py_i);
        cmds[k] = cmd;

        if (dict_int(c, K.gear, 1) == -1) {
            PyObject* r = PyTuple_New(2);
            PyTuple_SET_ITEM(r, 0, PyLong_FromLong(3));
            Py_INCREF(Py_None); PyTuple_SET_ITEM(r, 1, Py_None);
            return r;
        }
        if (cmd && dict_bool(cmd, K.reverse, false)) {
            PyObject* r = PyTuple_New(2);
            PyTuple_SET_ITEM(r, 0, PyLong_FromLong(3));
            Py_INCREF(Py_None); PyTuple_SET_ITEM(r, 1, Py_None);
            return r;
        }
        if (S.multi) {
            PyObject* p_dict = PyList_GET_ITEM(pits_list, i);
            PyObject* ph = PyDict_GetItem(p_dict, K.phase);
            if (str_eq(ph, K.CLEARED, "CLEARED")) {
                pit_phase_flag[k] = 1;
            } else if (str_eq(ph, K.COMMITTED, "COMMITTED")) {
                // If push_braking is present, let Python handle exact pit_times
                if (PyDict_GetItemString(p_dict, "push_braking") != nullptr) {
                    PyObject* r = PyTuple_New(2);
                    PyTuple_SET_ITEM(r, 0, PyLong_FromLong(3));
                    Py_INCREF(Py_None); PyTuple_SET_ITEM(r, 1, Py_None);
                    return r;
                }
                pit_phase_flag[k] = 2;
            }
        }
        double pedal = cmd ? dict_dbl(cmd, K.pedal, 0.0) : 0.0;
        targets[k] = S.direct ? (pedal > 0.0 ? 96.0 : 0.0) : (cmd ? dict_dbl(cmd, K.v, 0.0) : 0.0);
        PyObject* req_obj = nullptr;
        if (cmd) {
            req_obj = PyDict_GetItem(cmd, K.ers);
            if (!req_obj) req_obj = PyDict_GetItem(cmd, K.boost);
        }
        reqs[k] = (req_obj && PyObject_IsTrue(req_obj) > 0) ? 1 : 0;
    }

    // Step 1: Fused dynamics.control + grid.prepare for all active cars
    bool st_straight[MAX_CARS];
    int64_t st_atk[MAX_CARS];
    const double L = S.length;

    for (Py_ssize_t k = 0; k < na; ++k) {
        const int i = act_idx[k];
        PyObject* c = cars_a[k];
        PyObject* cmd = cmds[k];
        const double cs = dict_dbl(c, K.s);
        const double cl = dict_dbl(c, K.left);
        const double cv = dict_dbl(c, K.v);
        const double target = targets[k];

        const int p_idx = S.track_index(cs);
        const bool straight = (cv >= 34.0) && (S.straights_u8[p_idx] != 0) && (target >= cv - 0.1);
        double draft = 0.0, relief = 0.0;
        bool close = false;
        for (Py_ssize_t kj = 0; kj < na; ++kj) {
            if (k == kj) continue;
            double gap = ps[kj] - cs;
            if (S.multi) gap = py_mod(gap, L);
            if (gap <= 0.0 || gap > 100.0) continue;
            if (gap <= cv && pv[kj] > 20.0 && ps[kj] > cs && (!S.balanced || std::fabs(cl - pl[kj]) <= 4.0)) {
                close = true;
            }
        }
        int64_t old_atk = dict_int(c, K.attack_ticks, 0);
        int64_t ticks = straight ? std::max<int64_t>(0, old_atk - 1) : 0;
        if (straight && close) ticks = 15;
        st_straight[k] = straight;
        st_atk[k] = ticks;

        const double energy = dict_dbl(c, K.energy_kj, 0.0);
        const bool boost_ok = (reqs[k] != 0) && (target > cv) && (energy > 0.0);

        // Populate Input[i] directly
        Input& a = S.in_rw_ptr[i];
        a.active = 1.0;
        a.until = 2.0;
        a.s = cs;
        a.left = cl;
        a.speed = cv;
        a.side = dict_dbl(c, K.lateral_v);
        a.yaw = dict_dbl(c, K.yaw);
        a.rate = dict_dbl(c, K.yaw_rate);
        a.steer = dict_dbl(c, K.steer);
        a.heave = dict_dbl(c, K.heave);
        a.pitch = dict_dbl(c, K.pitch);
        a.roll = dict_dbl(c, K.roll);
        a.pedal = cmd ? dict_dbl(cmd, K.pedal, 0.0) : 0.0;
        a.request = cmd ? dict_dbl(cmd, K.steer, 0.0) : 0.0;
        a.draft = draft;
        a.relief = relief;
        a.damage = dict_dbl(c, K.aero_damage);
        a.straight = straight ? 1.0 : 0.0;
        a.attack = double(ticks);
        a.boost = boost_ok ? 1.0 : 0.0;

        if (S.has_ers) {
            int ers_mode = 0;
            bool ers_chase_flag = false;
            if (boost_ok) {
                const bool car_ers_racing =
                    car_running(c) && str_eq(PyDict_GetItem(c, K.lane), K.TRACK, "TRACK") &&
                    !dict_bool(c, K.ghost) && dict_int(c, K.gear, 1) != -1 &&
                    str_eq(PyDict_GetItem(c, K.race_flag), K.GREEN, "GREEN");
                const bool avail = ers_enabled && car_ers_racing && ers_eligible && (PyObject_IsTrue(PyList_GET_ITEM(ers_eligible, i)) > 0);
                PyObject* m_obj = cmd ? PyDict_GetItem(cmd, K.ers) : nullptr;
                if (m_obj && m_obj != Py_None) {
                    ers_mode = int(PyLong_AsLongLong(m_obj));
                } else {
                    ers_mode = (cmd && dict_bool(cmd, K.boost, false)) ? (avail ? 3 : 2) : 0;
                }
                if (ers_mode == 3 && !avail) ers_mode = 2;
                if (ers_mode == 2) {
                    ers_chase_flag = ers_enabled && car_ers_racing && ers_chasing && (PyObject_IsTrue(PyList_GET_ITEM(ers_chasing, i)) > 0);
                }
            }
            a.boost = ers_mode ? double(ers_mode + 1) : 0.0;
            if (ers_mode == 2 && ers_chase_flag) a.boost = 5.0;
            else if (ers_mode == 3 && S.ers_cur_version) a.boost = 6.0;
            a.attack = (ers_mode == 3) ? 1.0 : 0.0;
        }
        a.vsc = rc_vsc ? 1.0 : 0.0;
        a.derate = clamp_d((dict_dbl(c, K.temperature, 80.0) - 108.0) * 0.018, 0.0, 0.45);
        a.energy = energy;
        a.allowance = dict_dbl(c, K.allowance_kj, 800.0);
        a.recharge = dict_dbl(c, K.recharge_left_kj, 800.0);

        int gear = int(dict_int(c, K.gear, 1));
        if (turn == 0 && gear == 1 && a.speed >= S.gearbox_speeds[0]) {
            int add = 0;
            for (int g_i = 0; g_i < 7; ++g_i) {
                if (a.speed >= S.gearbox_speeds[g_i]) ++add;
            }
            gear += add;
        }
        a.gear = double(gear);
        a.shift = dict_dbl(c, K.shift_ms);
        a.hold = dict_dbl(c, K.hold_ms);
        a.from_rpm = dict_dbl(c, K.shift_from_rpm);

        PyObject* tyre = PyList_GET_ITEM(rubber_list, i);
        PyObject* tg = PyObject_GetAttr(tyre, K.grip);
        for (int j = 0; j < 4; ++j) a.grip[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(tg, j));
        Py_DECREF(tg);
        if (S.refined) {
            PyObject* tk = PyObject_GetAttr(tyre, K.kind);
            PyObject* to = PyObject_GetAttr(tyre, K.opt);
            PyObject* ts = PyObject_GetAttr(tyre, K.skin);
            PyObject* tc = PyObject_GetAttr(tyre, K.core);
            PyObject* tl = PyObject_GetAttr(tyre, K.life);
            a.kind = PyFloat_AsDouble(tk);
            a.optimum = PyFloat_AS_DOUBLE(to);
            for (int j = 0; j < 4; ++j) {
                a.skin[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(ts, j));
                a.core[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(tc, j));
                a.life[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(tl, j));
            }
            Py_DECREF(tk); Py_DECREF(to); Py_DECREF(ts); Py_DECREF(tc); Py_DECREF(tl);
        }
        if (pit_phase_flag[k] != 0) {
            const int64_t comp_i = dict_int(c, K.completed);
            a.entry = double(comp_i + 1) * L + S.entry;
            a.depth = S.entry_depth;
            a.inner = S.entry_inner;
            a.pit_side = S.side;
            a.pit_speed = S.cap;
        } else {
            a.pit_side = 0.0;
        }
    }

    // Step 2: Snapshot & call official grip20_step DIRECTLY in C++
    const bool check = S.refined && (na > 1);
    if (check) {
        std::memcpy(S.start_in_ptr, S.in_rw_ptr, size_t(S.n_cars) * sizeof(Input));
        std::memcpy(S.start_bd_ptr, S.bd_rw_ptr, size_t(S.n_cars) * sizeof(Body));
    }
    const int g_err = S.grip20_step_fn(
        S.rows_native_ptr, S.rows_native_count, S.ds, S.rules_rw_ptr,
        S.machines_native_ptr, S.in_rw_ptr, S.bd_rw_ptr, S.out_rw_ptr, S.n_cars);
    if (g_err != 0) {
        PyErr_Format(PyExc_ArithmeticError, "Grip-20 non-finite state on turn %d, seat %d", turn, g_err - 1);
        return nullptr;
    }

    // Materialize the states dict only when returning to Python.
    auto build_states = [&]() -> PyObject* {
        PyObject* states = PyDict_New();
        for (Py_ssize_t k = 0; k < na; ++k) {
            PyObject* copy = PyDict_Copy(cars_a[k]);
            set_b(copy, K.straight, st_straight[k]);
            set_i(copy, K.attack_ticks, st_atk[k]);
            PyDict_SetItem(states, PyList_GET_ITEM(active_list, k), copy);
            Py_DECREF(copy);
        }
        return states;
    };

    if (check && S.out_rw_ptr[0].check_pairs != 0.0) {
        PyObject* r = PyTuple_New(2);
        PyTuple_SET_ITEM(r, 0, PyLong_FromLong(1));
        PyTuple_SET_ITEM(r, 1, build_states());
        return r;
    }

    // Pre-scan outputs for any rare wall / rollover / terminal / damage / gate-miss BEFORE mutating g.cars
    int64_t next_passed[MAX_CARS];
    for (Py_ssize_t k = 0; k < na; ++k) {
        const int i = act_idx[k];
        const Input& a = S.in_rw_ptr[i];
        const Body& b = S.bd_rw_ptr[i];
        const Output& y = S.out_rw_ptr[i];
        if (y.impact >= 0.0 || y.rollover != 0.0 || y.terminal != 0.0 || y.damage != 0.0) {
            PyObject* r = PyTuple_New(2);
            PyTuple_SET_ITEM(r, 0, PyLong_FromLong(2));
            PyTuple_SET_ITEM(r, 1, build_states());
            return r;
        }
        const double ds_m = b.s - a.s;
        PyObject* c = cars_a[k];
        const int64_t comp = dict_int(c, K.completed);
        // If a CLEARED car crosses commit line OR a COMMITTED car reaches pit entry zone, finish via Python
        if (pit_phase_flag[k] == 1) {
            const double pline = dict_dbl(PyList_GET_ITEM(pits_list, i), K.line);
            if (b.s >= pline + S.entry - S.commit_m || b.s >= a.entry) {
                PyObject* r = PyTuple_New(2);
                PyTuple_SET_ITEM(r, 0, PyLong_FromLong(2));
                PyTuple_SET_ITEM(r, 1, build_states());
                return r;
            }
        } else if (pit_phase_flag[k] == 2) {
            if (b.s >= a.entry || a.s >= a.entry) {
                PyObject* r = PyTuple_New(2);
                PyTuple_SET_ITEM(r, 0, PyLong_FromLong(2));
                PyTuple_SET_ITEM(r, 1, build_states());
                return r;
            }
        }
        int64_t passed = dict_int(c, K.passed);
        const double start_lap = a.s - double(comp) * L;
        if (!(ds_m >= 0.0 && ds_m <= 12.0 + 1.e-9) || (passed > 0 && start_lap < S.cps[passed - 1].s)) {
            PyObject* r = PyTuple_New(2);
            PyTuple_SET_ITEM(r, 0, PyLong_FromLong(2));
            PyTuple_SET_ITEM(r, 1, build_states());
            return r;
        }
        while (passed < S.n_cp) {
            const double gs = S.cps[passed].s;
            if (start_lap >= gs) {
                PyObject* r = PyTuple_New(2);
                PyTuple_SET_ITEM(r, 0, PyLong_FromLong(2));
                PyTuple_SET_ITEM(r, 1, build_states());
                return r;
            }
            if (start_lap + ds_m < gs) break;
            ++passed;
        }
        next_passed[k] = passed;
    }

    // Step 3: Fused Publish + Commit + Tyre + Weather-Passage + Advance
    if (PyDict_Size(departures_dict) > 0) PyDict_Clear(departures_dict);
    if (has_duels && rc_free_left && PyDict_CheckExact(rc_free_left)) PyDict_Clear(rc_free_left);

    for (Py_ssize_t k = 0; k < na; ++k) {
        const int i = act_idx[k];
        Input& a = S.in_rw_ptr[i];
        const Body& b = S.bd_rw_ptr[i];
        const Output& y = S.out_rw_ptr[i];
        PyObject* c = cars_a[k];
        PyObject* old_c = PyList_GET_ITEM(previous_list, i);
        PyObject* tr = PyList_GET_ITEM(traces_list, i);
        PyObject* reasons = PyDict_GetItem(tr, K.reasons);

        const double old_s = a.s;
        const double old_v = a.speed;
        const double ds_m = b.s - old_s;
        const double new_v = b.speed;
        const double new_left = b.left;
        const double cw = dict_dbl(c, K.width);

        // Reasons + departure + trace
        if (y.off != 0.0) PySet_Add(reasons, K.r_off);
        if (y.outside != 0.0) {
            PySet_Add(reasons, K.r_track_limits);
            double d0 = 0.0, d1 = 0.0;
            if (compute_departure(S, cw, old_s, a.left, y.path, d0, d1)) {
                PyObject* tup = PyTuple_New(2);
                PyTuple_SET_ITEM(tup, 0, PyFloat_FromDouble(d0));
                PyTuple_SET_ITEM(tup, 1, PyFloat_FromDouble(d1));
                PyDict_SetItem(departures_dict, PyList_GET_ITEM(active_list, k), tup);
                Py_DECREF(tup);
            } else {
                PyDict_SetItem(departures_dict, PyList_GET_ITEM(active_list, k), Py_None);
            }
            PyDict_SetItem(tr, K.outside_free, Py_True);
        }
        if (y.slide > 0.08) {
            PySet_Add(reasons, K.r_slip);
            PySet_Add(reasons, K.r_grip);
        }
        if (a.pedal < 0.0 && old_v != 0.0) {
            PySet_Add(reasons, K.r_driver);
        }

        const double thr_r = decimal_round(y.throttle, 4);
        const double brk_r = decimal_round(y.pressure, 4);
        set_f(tr, K.throttle, thr_r);
        set_f(tr, K.brake, brk_r);

        if (S.record_telemetry) {
            if (y.kerb != 0.0) PyDict_SetItem(tr, K.r_kerb, Py_True);
            if (y.shifted != 0.0) PyDict_SetItem(tr, K.k_shift, Py_True);
            if (S.multi) {
                PyDict_SetItem(tr, K.k_controller, K.k_DRIVER);
                set_f(tr, K.k_target_left, new_left);
            }
            const double mass = S.mach_mass[i];
            set_i(tr, K.k_brake_n, int64_t(py_round_exact(y.brake * mass, 0)));
            set_f(tr, K.motor_kw, py_round_exact(y.motor, 3));
            set_f(tr, K.k_drag_n, py_round_exact(y.drag, 2));
            set_f(tr, K.k_draft, py_round_exact(a.draft, 5));
            set_f(tr, K.k_relief, py_round_exact(a.relief, 5));
            set_f(tr, K.k_resist, py_round_exact(y.resistance, 4));
            set_f(tr, K.k_scrub, py_round_exact(y.scrub, 4));
            if (y.bottom != 0.0) set_f(tr, K.k_floor_n, py_round_exact(y.bottom, 2));
            if (S.refined && a.draft != 0.0) {
                PyObject* da = PyList_New(3);
                PyList_SET_ITEM(da, 0, PyFloat_FromDouble(py_round_exact(a.dirty_l, 4)));
                PyList_SET_ITEM(da, 1, PyFloat_FromDouble(py_round_exact(a.dirty_r, 4)));
                PyList_SET_ITEM(da, 2, PyFloat_FromDouble(py_round_exact(a.dirty_rear, 4)));
                PyDict_SetItem(tr, K.k_dirty_air, da); Py_DECREF(da);
            }
            if (y.lifted != 0.0) set_i(tr, K.k_unloaded_samples, int64_t(y.lifted));
        }

        // physics.commit: track_limits at endpoint
        if (std::fabs(new_left) - 0.5 * cw > S.half_width(old_s + ds_m)) {
            PySet_Add(reasons, K.r_track_limits);
        }

        // slides & passed
        const bool m_slide = (y.slide > 0.08) || (y.off != 0.0 && new_v != 0.0);
        if (m_slide) set_i(c, K.slides, dict_int(c, K.slides) + 1);
        set_i(c, K.passed, next_passed[k]);

        // wall_slip decay
        double wall_slip = 0.0;
        PyObject* ws_obj = PyDict_GetItem(c, K.wall_slip);
        if (ws_obj) {
            wall_slip = std::max(0.0, PyFloat_AS_DOUBLE(ws_obj) - dt / 3.0);
            set_f(c, K.wall_slip, wall_slip);
        }

        // Update g.cars[i] in-place (ZERO copy, ZERO update)
        set_b(c, K.straight, st_straight[k]);
        set_i(c, K.attack_ticks, st_atk[k]);
        set_list4_round(c, K.wheel_load, y.load, 2);
        set_list4_round(c, K.wheel_grip, y.limit, 2);
        {
            double mm[4] = {y.travel[0] * 1000.0, y.travel[1] * 1000.0, y.travel[2] * 1000.0, y.travel[3] * 1000.0};
            set_list4_round(c, K.stroke_mm, mm, 3);
        }
        set_list4_round(c, K.slip_ratio, y.ratio, 5);
        set_list4_round(c, K.slip_angle, y.alpha, 5);
        {
            double ws[4] = {b.wheel[0].omega, b.wheel[1].omega, b.wheel[2].omega, b.wheel[3].omega};
            set_list4_round(c, K.wheel_speed, ws, 3);
        }
        set_f(c, K.vertical_v, y.vertical);
        set_f(c, K.heave, y.heave);
        set_f(c, K.pitch, y.pitch);
        set_f(c, K.roll, y.roll);
        set_f(c, K.steer, b.steer);
        set_f(c, K.yaw, b.yaw);
        set_f(c, K.yaw_rate, b.rate);
        set_f(c, K.lateral_v, b.side);
        set_f(c, K.fy_front, S.endpoint_forces ? y.fy_front : y.mean_fy_front);
        set_f(c, K.fy_rear, S.endpoint_forces ? y.fy_rear : y.mean_fy_rear);
        set_f(c, K.ay, y.mean_fy_front + y.mean_fy_rear);
        set_f(c, K.line_target, new_left);
        set_f(c, K.aero_front, y.front);
        set_f(c, K.aero_rear, y.rear);
        set_i(c, K.gear, int64_t(a.gear));
        set_i(c, K.shift_ms, int64_t(a.shift));
        set_i(c, K.hold_ms, int64_t(a.hold));
        set_i(c, K.shift_from_rpm, int64_t(a.from_rpm));
        set_f(c, K.energy_kj, a.energy);
        set_f(c, K.regen_kw, y.regen / dt);
        set_f(c, K.deployment_kw, y.electric / dt);
        set_b(c, K.overtake, (y.electric != 0.0 && a.attack != 0.0));

        if (PyDict_GetItem(c, K.allowance_kj) != nullptr) set_f(c, K.allowance_kj, a.allowance);
        if (PyDict_GetItem(c, K.recharge_left_kj) != nullptr) set_f(c, K.recharge_left_kj, a.recharge);
        if (S.has_machines) {
            set_f(c, K.power_kw, y.power);
            set_f(c, K.derate, a.derate);
            const double cur_t = dict_dbl(c, K.temperature, 80.0);
            const double air_v = a.speed * (1.0 - 0.32 * a.draft);
            const double r_kw = y.heat / 650.0;
            const double new_t = cur_t + dt * (2.45 * py_pow(r_kw, 2.0) - S.mach_cool[i] * (0.4 + air_v / 95.0) * (cur_t - 25.0));
            set_f(c, K.temperature, new_t);
        }
        set_f(c, K.boost, py_round_exact(a.energy / (S.mach_draw[i] * dt), 5));

        const double sf = std::max(y.slip[0], y.slip[1]);
        const double sr = std::max(y.slip[2], y.slip[3]);
        set_f(c, K.slip_front, sf);
        set_f(c, K.slip_rear, sr);
        set_f(c, K.slip, std::max({sf, sr, wall_slip}));

        // commit + engine.publish: v, left, travel, ax
        set_f(c, K.v, new_v);
        set_f(c, K.left, new_left);
        set_f(c, K.travel, dict_dbl(old_c, K.travel) + y.travel_m);
        set_f(c, K.ax, (new_v - old_v) / dt);

        // Tyre update + wear
        int t_kind = 2;
        const double min_life = tyre_update_fused(S, PyList_GET_ITEM(rubber_list, i), y.travel_m, new_v, y, sf, sr, i, t_kind);
        if (S.multi || S.has_machines) {
            set_f(c, K.wear, std::min(S.multi ? 1.0 : 0.12, 1.0 - min_life));
        }
        if (S.record_telemetry && new_v == 0.0) {
            PyObject* ts = PyList_New(2);
            PyList_SET_ITEM(ts, 0, PyFloat_FromDouble(sf));
            PyList_SET_ITEM(ts, 1, PyFloat_FromDouble(sr));
            PyDict_SetItem(tr, K.tyre_slip, ts); Py_DECREF(ts);
            set_list4_round(tr, K.tyre_load, y.mean_load, 2);
        }

        // weather.check_entry: film.passage + wet_distance (note s = old_s, left = new_left)
        if (S.is_weather && ds_m > 0.0 && py_sum4(y.mean_load) > 0.0) {
            const double w_road = S.rows_w[S.track_index(old_s)];
            if (film_end != 0 && std::fabs(new_left) <= w_road) {
                const double cpm = S.rules_ptr->cells_per_m;
                const double at = (old_s + 0.5 * ds_m) * cpm;
                const double fi = std::floor(at);
                const int sec0 = int(fi);
                const double t_frac = at - fi;
                const double denom = (0.6 * w_road > 1.0) ? (0.6 * w_road) : 1.0;
                double d_lat = std::fabs(new_left) / denom;
                if (d_lat > 1.0) d_lat = 1.0;
                const int lane_col = (new_left > 0.0) ? 2 : 0;
                const double amount = ds_m * cpm * ((t_kind >= 5) ? 4100.0 : 2900.0);
                for (int step_s = 0; step_s < 2; ++step_s) {
                    const int sec = (step_s == 0) ? sec0 : (sec0 + 1);
                    const double wgt = (step_s == 0) ? (1.0 - t_frac) : t_frac;
                    const int base_k = (sec & 63) * 3;
                    const int64_t add_c = int64_t(decimal_round(amount * wgt * (1.0 - d_lat), 0));
                    const int64_t add_l = int64_t(decimal_round(amount * wgt * d_lat, 0));
                    if (add_c) {
                        PyObject* cur = PyList_GET_ITEM(film_removed, base_k + 1);
                        PyObject* nxt = PyLong_FromLongLong(PyLong_AsLongLong(cur) + add_c);
                        PyList_SET_ITEM(film_removed, base_k + 1, nxt);
                        Py_DECREF(cur);
                    }
                    if (add_l) {
                        PyObject* cur = PyList_GET_ITEM(film_removed, base_k + lane_col);
                        PyObject* nxt = PyLong_FromLongLong(PyLong_AsLongLong(cur) + add_l);
                        PyList_SET_ITEM(film_removed, base_k + lane_col, nxt);
                        Py_DECREF(cur);
                    }
                }
            }
            if (film_declared && t_kind >= 5 && py_sum4(y.water) >= 4.0 * 0.18) {
                set_f(c, K.wet_distance, dict_dbl(c, K.wet_distance) + ds_m);
            }
        }

        // grand_prix.check_entry: used + peak
        if (S.multi) {
            if (ds_m > 0.0) {
                PyObject* comp_str = PyDict_GetItem(c, K.compound);
                PyObject* used_lst = PyDict_GetItem(c, K.used);
                Py_ssize_t nu = PyList_GET_SIZE(used_lst);
                bool found = false;
                for (Py_ssize_t u = 0; u < nu; ++u) {
                    PyObject* item = PyList_GET_ITEM(used_lst, u);
                    if (item == comp_str || PyObject_RichCompareBool(item, comp_str, Py_EQ) == 1) {
                        found = true; break;
                    }
                }
                if (!found) {
                    PyObject* nused = PyList_New(nu + 1);
                    for (Py_ssize_t u = 0; u < nu; ++u) {
                        PyObject* it = PyList_GET_ITEM(used_lst, u);
                        Py_INCREF(it);
                        PyList_SET_ITEM(nused, u, it);
                    }
                    Py_INCREF(comp_str);
                    PyList_SET_ITEM(nused, nu, comp_str);
                    PyDict_SetItem(c, K.used, nused);
                    Py_DECREF(nused);
                }
            }
            PyObject* pk_old = PyList_GET_ITEM(peak_list, i);
            if (new_v > PyFloat_AS_DOUBLE(pk_old)) {
                PyObject* npk = PyFloat_FromDouble(new_v);
                PyList_SET_ITEM(peak_list, i, npk);
                Py_DECREF(pk_old);
            }
        }

        // grand_prix.advance(i, ds_m)
        const double new_s = old_s + ds_m;
        set_f(c, K.s, new_s);
        const int64_t comp = dict_int(c, K.completed);
        for (int gi = 0; gi < S.n_gates; ++gi) {
            const double gate = S.gates_arr[gi];
            const double where = double(comp) * L + gate;
            if (old_s < where && where <= new_s) {
                const double when = py_round_exact((double(turn) + (where - old_s) / ds_m) * dt, 6);
                PyObject* splits = PyDict_GetItem(c, K.splits);
                PyObject* w_obj = PyFloat_FromDouble(when);
                PyList_Append(splits, w_obj);
                if (gate == L) {
                    const double lap_start = dict_dbl(c, K.lap_start);
                    const double lap_t = py_round_exact(when - lap_start, 6);
                    set_i(c, K.completed, comp + 1);
                    set_i(c, K.age, dict_int(c, K.age) + 1);
                    set_f(c, K.lap_start, when);
                    set_f(c, K.last_lap, lap_t);
                    PyObject* bl = PyDict_GetItem(c, K.best_lap);
                    double best_v = (bl && bl != Py_None) ? std::min(PyFloat_AS_DOUBLE(bl), lap_t) : lap_t;
                    set_f(c, K.best_lap, best_v);
                    if (S.has_recharge && comp + 1 < S.total_laps) {
                        set_f(c, K.recharge_left_kj, 1000.0);
                    }
                    PyObject* cr = PyTuple_New(2);
                    Py_INCREF(w_obj);
                    PyTuple_SET_ITEM(cr, 0, w_obj);
                    PyTuple_SET_ITEM(cr, 1, PyLong_FromLong(i));
                    PyList_Append(crossings_list, cr);
                    Py_DECREF(cr);
                    Py_DECREF(w_obj);
                    break;
                }
                Py_DECREF(w_obj);
            }
        }

        // rc.free_left
        if (has_duels && rc_free_left && PyDict_CheckExact(rc_free_left)) {
            PyObject* lf = PyFloat_FromDouble(new_left);
            PyDict_SetItem(rc_free_left, PyList_GET_ITEM(active_list, k), lf);
            Py_DECREF(lf);
        }

        // Clear active flag
        a.active = 0.0;
    }

    // rc.accelerating for ALL n_cars (matches physics.py L364-366)
    if (S.separate_reviews && rc_accelerating && PyList_CheckExact(rc_accelerating)) {
        for (int i = 0; i < S.n_cars; ++i) {
            PyObject* tr = PyList_GET_ITEM(traces_list, i);
            const double thr = dict_dbl(tr, K.throttle, 0.0);
            const double brk = dict_dbl(tr, K.brake, 0.0);
            const bool pushing = (thr >= 0.8 && brk == 0.0);
            PyObject* cur = PyList_GET_ITEM(rc_accelerating, i);
            const int64_t nxt_v = pushing ? (PyLong_AsLongLong(cur) + 1) : 0;
            PyObject* nxt = PyLong_FromLongLong(nxt_v);
            PyList_SET_ITEM(rc_accelerating, i, nxt);
            Py_DECREF(cur);
        }
    }

    PyObject* r = PyTuple_New(2);
    PyTuple_SET_ITEM(r, 0, PyLong_FromLong(0));
    Py_INCREF(Py_None);
    PyTuple_SET_ITEM(r, 1, Py_None);
    return r;
}

// ============================================================================
// 2. RaceERS._update_v2() + attack_ticks update
// ============================================================================
inline bool ers_update_v2_fast(const TurboSession& S, int turn, bool enabled,
                               PyObject* previous_list, PyObject* cars_list,
                               PyObject* seen_list, PyObject* pending_list,
                               PyObject* eligible_list, PyObject* chasing_list,
                               PyObject* next_chase_list, PyObject* history_list,
                               PyObject* lap_bonus_list) {
    if (!enabled) {
        const Py_ssize_t nl = PyList_GET_SIZE(history_list);
        for (Py_ssize_t z = 0; z < nl; ++z) {
            PyObject* empty = PyList_New(0);
            PyObject* old = PyList_GET_ITEM(history_list, z);
            PyList_SET_ITEM(history_list, z, empty);
            Py_DECREF(old);
        }
    }
    auto set_bool_idx = [](PyObject* lst, int idx, bool val) {
        PyObject* o = val ? Py_True : Py_False;
        Py_INCREF(o);
        PyObject* old = PyList_GET_ITEM(lst, idx);
        PyList_SET_ITEM(lst, idx, o);
        Py_DECREF(old);
    };
    auto is_ers_racing = [](PyObject* c) -> bool {
        return car_running(c) && str_eq(PyDict_GetItem(c, K.lane), K.TRACK, "TRACK") &&
               !dict_bool(c, K.ghost) && dict_int(c, K.gear, 1) != -1 &&
               str_eq(PyDict_GetItem(c, K.race_flag), K.GREEN, "GREEN");
    };

    struct ErsEvt { int zi; double frac; int seat; };
    ErsEvt evts[MAX_CARS * 2];
    int nevt = 0;
    const int n_lines = int(S.ers_lines.size());
    const double L = S.length;

    for (int i = 0; i < S.n_cars; ++i) {
        PyObject* old_c = PyList_GET_ITEM(previous_list, i);
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        if (!enabled || !is_ers_racing(c) || !is_ers_racing(old_c)) {
            set_bool_idx(pending_list, i, false);
            set_bool_idx(eligible_list, i, false);
            set_bool_idx(next_chase_list, i, false);
            set_bool_idx(chasing_list, i, false);
            continue;
        }
        const int64_t lap = dict_int(old_c, K.completed);
        const double old_s = dict_dbl(old_c, K.s);
        const double new_s = dict_dbl(c, K.s);
        const double ds = new_s - old_s;
        if (ds <= 0.0) continue;
        PyObject* seen_t = PyList_GET_ITEM(seen_list, i);
        int64_t seen_lap = PyLong_AsLongLong(PyTuple_GET_ITEM(seen_t, 0));
        int64_t seen_zi = PyLong_AsLongLong(PyTuple_GET_ITEM(seen_t, 1));
        for (int zi = 0; zi < n_lines; ++zi) {
            const double line = double(lap) * L + S.ers_lines[zi];
            if (old_s < line && line <= new_s && (lap > seen_lap || (lap == seen_lap && zi > seen_zi))) {
                seen_lap = lap;
                seen_zi = zi;
                PyObject* nt = PyTuple_New(2);
                PyTuple_SET_ITEM(nt, 0, PyLong_FromLongLong(lap));
                PyTuple_SET_ITEM(nt, 1, PyLong_FromLong(zi));
                PyObject* old_t = PyList_GET_ITEM(seen_list, i);
                PyList_SET_ITEM(seen_list, i, nt);
                Py_DECREF(old_t);
                evts[nevt++] = {zi, (line - old_s) / ds, i};
            }
        }
    }

    if (nevt > 1) {
        std::stable_sort(evts, evts + nevt, [](const ErsEvt& a, const ErsEvt& b) {
            if (a.zi != b.zi) return a.zi < b.zi;
            return a.frac < b.frac;
        });
    }
    for (int e = 0; e < nevt; ++e) {
        const int zi = evts[e].zi;
        const int i = evts[e].seat;
        const int64_t us = int64_t(py_round_exact((double(turn) + evts[e].frac) * 100000.0, 0));
        PyObject* hist = PyList_GET_ITEM(history_list, zi);
        const Py_ssize_t nh = PyList_GET_SIZE(hist);
        bool has_ref = false;
        int64_t ref_us = 0;
        for (Py_ssize_t k = nh - 1; k >= 0; --k) {
            PyObject* item = PyList_GET_ITEM(hist, k);
            const int prev_i = int(PyLong_AsLongLong(PyTuple_GET_ITEM(item, 1)));
            if (prev_i != i && is_ers_racing(PyList_GET_ITEM(cars_list, prev_i))) {
                ref_us = PyLong_AsLongLong(PyTuple_GET_ITEM(item, 0));
                has_ref = true;
                break;
            }
        }
        PyObject* rec = PyTuple_New(2);
        PyTuple_SET_ITEM(rec, 0, PyLong_FromLongLong(us));
        PyTuple_SET_ITEM(rec, 1, PyLong_FromLong(i));
        PyList_Append(hist, rec);
        Py_DECREF(rec);
        if (PyList_GET_SIZE(hist) > 16) {
            PySequence_DelSlice(hist, 0, PyList_GET_SIZE(hist) - 16);
        }
        if (turn < 250 || !has_ref) {
            set_bool_idx(eligible_list, i, false);
            set_bool_idx(chasing_list, i, false);
        } else {
            const int64_t gap = us - ref_us;
            const bool elig = (gap > 0 && gap < 1000000);
            const bool chas = (gap >= 1000000 && gap < 2000000);
            set_bool_idx(eligible_list, i, elig);
            set_bool_idx(chasing_list, i, chas);
            if (elig || chas) {
                const double target_kj = elig ? 500.0 : 200.0;
                PyObject* c = PyList_GET_ITEM(cars_list, i);
                const int64_t cur_lap = dict_int(c, K.completed);
                PyObject* lb = PyList_GET_ITEM(lap_bonus_list, i);
                const int64_t prev_lap = PyLong_AsLongLong(PyTuple_GET_ITEM(lb, 0));
                double awarded = (prev_lap == cur_lap) ? PyFloat_AS_DOUBLE(PyTuple_GET_ITEM(lb, 1)) : 0.0;
                const double delta = std::max(0.0, target_kj - awarded);
                if (delta > 0.0) {
                    PyObject* alw = PyDict_GetItem(c, K.allowance_kj);
                    if (alw && alw != Py_None) set_f(c, K.allowance_kj, PyFloat_AS_DOUBLE(alw) + delta);
                    PyObject* rch = PyDict_GetItem(c, K.recharge_left_kj);
                    if (rch && rch != Py_None) set_f(c, K.recharge_left_kj, PyFloat_AS_DOUBLE(rch) + delta);
                    PyObject* nlb = PyTuple_New(2);
                    PyTuple_SET_ITEM(nlb, 0, PyLong_FromLongLong(cur_lap));
                    PyTuple_SET_ITEM(nlb, 1, PyFloat_FromDouble(awarded + delta));
                    PyList_SET_ITEM(lap_bonus_list, i, nlb);
                    Py_DECREF(lb);
                }
            }
        }
    }

    for (int i = 0; i < S.n_cars; ++i) {
        const bool el = PyObject_IsTrue(PyList_GET_ITEM(eligible_list, i)) > 0;
        set_i(PyList_GET_ITEM(cars_list, i), K.attack_ticks, el ? 1 : 0);
    }
    return true;
}

// ============================================================================
// 3. grand_prix.prepare() for clean racing ticks (returns list or None for fallback)
// ============================================================================
inline PyObject* gp_prepare_fast(const TurboSession& S, int turn,
                                 PyObject* active_list, PyObject* previous_list,
                                 PyObject* orders_dict, PyObject* cars_list,
                                 PyObject* pits_list, PyObject* tickets_list) {
    if (turn == 0 || S.is_q) Py_RETURN_NONE;
    const Py_ssize_t na = PyList_GET_SIZE(active_list);
    if (na == 0 || na > MAX_CARS) Py_RETURN_NONE;

    int road[MAX_CARS];
    double road_s[MAX_CARS], road_l[MAX_CARS], road_key[MAX_CARS];
    int nr = 0;
    const double L = S.length;

    // Verify ALL active cars are in clean RACING state far from pit entry window
    for (Py_ssize_t k = 0; k < na; ++k) {
        const int i = int(PyLong_AsLongLong(PyList_GET_ITEM(active_list, k)));
        PyObject* c = PyList_GET_ITEM(cars_list, i);
        PyObject* p = PyList_GET_ITEM(pits_list, i);
        if (!str_eq(PyDict_GetItem(c, K.lane), K.TRACK, "TRACK")) Py_RETURN_NONE;
        if (!str_eq(PyDict_GetItem(p, K.phase), K.RACING, "RACING")) Py_RETURN_NONE;
        PyObject* den = PyDict_GetItem(p, K.denial);
        if (den && den != Py_None) Py_RETURN_NONE;
        if (dict_int(p, K.request, 0) != 0) Py_RETURN_NONE;
        PyObject* tlist = PyList_GET_ITEM(tickets_list, i);
        if (PyList_GET_SIZE(tlist) > 0) Py_RETURN_NONE;

        PyObject* cmd = PyDict_GetItem(orders_dict, PyList_GET_ITEM(active_list, k));
        if (cmd && dict_int(cmd, K.pit, 0) != 0) Py_RETURN_NONE;

        PyObject* pc = PyList_GET_ITEM(previous_list, i);
        const double d = double(dict_int(pc, K.completed) + 1) * L + S.entry - dict_dbl(pc, K.s);
        if (d <= 120.0 && d >= -S.entry_depth) Py_RETURN_NONE;
        if (d >= S.deadline_pit && d <= 120.0) Py_RETURN_NONE;

        road[nr] = i;
        road_s[nr] = dict_dbl(c, K.s);
        road_l[nr] = dict_dbl(c, K.left);
        // Exact Python sort key: (-c["s"] % L, c["left"])
        road_key[nr] = py_mod(-road_s[nr], L);
        ++nr;
    }

    // Update purpose="NORMAL", penalty_id=None only if needed (already NORMAL/None on clean racing)
    // Exact sort & largest-gap ring cut matching grand_prix.py L394-397
    int order[MAX_CARS];
    for (int j = 0; j < nr; ++j) order[j] = j;
    std::stable_sort(order, order + nr, [&](int a, int b) {
        if (road_key[a] != road_key[b]) return road_key[a] < road_key[b];
        return road_l[a] < road_l[b];
    });
    int best_start = 0;
    double best_gap = -1.0;
    for (int j = 0; j < nr; ++j) {
        const int prev_j = (j == 0) ? (nr - 1) : (j - 1);
        const double gap = py_mod(road_s[order[prev_j]] - road_s[order[j]], L);
        if (gap > best_gap) {
            best_gap = gap;
            best_start = j;
        }
    }
    PyObject* out = PyList_New(nr);
    for (int j = 0; j < nr; ++j) {
        const int idx = order[(best_start + j) % nr];
        PyList_SET_ITEM(out, j, PyLong_FromLong(road[idx]));
    }
    return out;
}

} // namespace turbo
