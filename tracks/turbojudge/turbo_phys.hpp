// Physics helpers shared by the grid and pit implementations.
#pragma once
#include "turbo_common.hpp"

namespace turbo_physics {
using turbo::Body;
using turbo::Input;
using turbo::Output;
using turbo::Wheel;
using turbo::Knot;
using turbo::py_pow;
using turbo::py_sum4;
using turbo::decimal_round;
using turbo::py_round_exact;

inline double clamp_d(double x, double lo, double hi) {
    return x < lo ? lo : (x > hi ? hi : x);
}

// Cached interned PyObject* keys for zero-overhead PyDict_SetItem / PyDict_GetItem
struct Keys {
    PyObject *k_off, *k_track_limits, *k_wall, *k_edge, *k_kerb, *k_shift, *k_slip, *k_grip, *k_driver;
    PyObject *k_impact_mps, *k_outside_free, *k_controller, *k_DRIVER, *k_target_left;
    PyObject *k_throttle, *k_brake, *k_brake_n, *k_motor_kw, *k_drag_n, *k_draft, *k_relief, *k_resist, *k_scrub;
    PyObject *k_floor_n, *k_dirty_air, *k_unloaded_samples;
    PyObject *k_wall_slip, *k_wheel_load, *k_wheel_grip, *k_stroke_mm, *k_slip_ratio, *k_slip_angle, *k_wheel_speed;
    PyObject *k_vertical_v, *k_heave, *k_pitch, *k_roll, *k_steer, *k_yaw, *k_yaw_rate, *k_lateral_v;
    PyObject *k_fy_front, *k_fy_rear, *k_ay, *k_line_target, *k_aero_front, *k_aero_rear;
    PyObject *k_gear, *k_shift_ms, *k_hold_ms, *k_shift_from_rpm;
    PyObject *k_energy_kj, *k_regen_kw, *k_deployment_kw, *k_overtake;
    PyObject *k_allowance_kj, *k_recharge_left_kj, *k_power_kw, *k_derate, *k_temperature, *k_boost;
    PyObject *k_slip_front, *k_slip_rear, *k_v, *k_s, *k_left, *k_aero_damage, *k_straight, *k_attack_ticks;
    PyObject *k_pedal, *k_lane, *k_TRACK, *k_completed, *k_reverse;
    // Tyres attribute names
    PyObject *a_life, *a_overrun, *a_skin, *a_core, *a_damage, *a_grip;
    PyObject *a_peak, *a_km, *a_opt, *a_tau, *a_compound, *a_slick_peak, *a_distance, *a_brake, *a_drive, *a_corner, *a_kind;
    // Motion / TyreWork constructors (registered from Python)
    PyObject *cls_Motion = nullptr;
    PyObject *cls_TyreWork = nullptr;
    bool ready = false;

    void init() {
        if (ready) return;
#define K(name, str) name = PyUnicode_InternFromString(str)
        K(k_off, "off"); K(k_track_limits, "track_limits"); K(k_wall, "wall"); K(k_edge, "edge");
        K(k_kerb, "kerb"); K(k_shift, "shift"); K(k_slip, "slip"); K(k_grip, "grip"); K(k_driver, "driver");
        K(k_impact_mps, "impact_mps"); K(k_outside_free, "outside_free"); K(k_controller, "controller");
        K(k_DRIVER, "DRIVER"); K(k_target_left, "target_left");
        K(k_throttle, "throttle"); K(k_brake, "brake"); K(k_brake_n, "brake_n"); K(k_motor_kw, "motor_kw");
        K(k_drag_n, "drag_n"); K(k_draft, "draft"); K(k_relief, "relief"); K(k_resist, "resist"); K(k_scrub, "scrub");
        K(k_floor_n, "floor_n"); K(k_dirty_air, "dirty_air"); K(k_unloaded_samples, "unloaded_samples");
        K(k_wall_slip, "wall_slip"); K(k_wheel_load, "wheel_load"); K(k_wheel_grip, "wheel_grip");
        K(k_stroke_mm, "stroke_mm"); K(k_slip_ratio, "slip_ratio"); K(k_slip_angle, "slip_angle");
        K(k_wheel_speed, "wheel_speed"); K(k_vertical_v, "vertical_v"); K(k_heave, "heave");
        K(k_pitch, "pitch"); K(k_roll, "roll"); K(k_steer, "steer"); K(k_yaw, "yaw");
        K(k_yaw_rate, "yaw_rate"); K(k_lateral_v, "lateral_v"); K(k_fy_front, "fy_front"); K(k_fy_rear, "fy_rear");
        K(k_ay, "ay"); K(k_line_target, "line_target"); K(k_aero_front, "aero_front"); K(k_aero_rear, "aero_rear");
        K(k_gear, "gear"); K(k_shift_ms, "shift_ms"); K(k_hold_ms, "hold_ms"); K(k_shift_from_rpm, "shift_from_rpm");
        K(k_energy_kj, "energy_kj"); K(k_regen_kw, "regen_kw"); K(k_deployment_kw, "deployment_kw");
        K(k_overtake, "overtake"); K(k_allowance_kj, "allowance_kj"); K(k_recharge_left_kj, "recharge_left_kj");
        K(k_power_kw, "power_kw"); K(k_derate, "derate"); K(k_temperature, "temperature"); K(k_boost, "boost");
        K(k_slip_front, "slip_front"); K(k_slip_rear, "slip_rear"); K(k_v, "v"); K(k_s, "s"); K(k_left, "left");
        K(k_aero_damage, "aero_damage"); K(k_straight, "straight"); K(k_attack_ticks, "attack_ticks");
        K(k_pedal, "pedal"); K(k_lane, "lane"); K(k_TRACK, "TRACK"); K(k_completed, "completed"); K(k_reverse, "reverse");
        K(a_life, "life"); K(a_overrun, "overrun"); K(a_skin, "skin"); K(a_core, "core");
        K(a_damage, "damage"); K(a_grip, "grip"); K(a_peak, "peak"); K(a_km, "km"); K(a_opt, "opt");
        K(a_tau, "tau"); K(a_compound, "compound"); K(a_slick_peak, "slick_peak"); K(a_distance, "distance");
        K(a_brake, "brake"); K(a_drive, "drive"); K(a_corner, "corner"); K(a_kind, "kind");
#undef K
        ready = true;
    }
};
static Keys G;

inline int set_f(PyObject* d, PyObject* k, double v) {
    PyObject* o = PyFloat_FromDouble(v);
    if (!o) return -1;
    int r = PyDict_SetItem(d, k, o);
    Py_DECREF(o);
    return r;
}

inline int set_i(PyObject* d, PyObject* k, long long v) {
    PyObject* o = PyLong_FromLongLong(v);
    if (!o) return -1;
    int r = PyDict_SetItem(d, k, o);
    Py_DECREF(o);
    return r;
}

inline int set_b(PyObject* d, PyObject* k, bool v) {
    return PyDict_SetItem(d, k, v ? Py_True : Py_False);
}

inline PyObject* make_rounded_list4(const double arr[4], int digits, double mul = 1.0) {
    PyObject* lst = PyList_New(4);
    if (!lst) return nullptr;
    for (int i = 0; i < 4; ++i) {
        PyObject* v = PyFloat_FromDouble(py_round_exact(arr[i] * mul, digits));
        if (!v) { Py_DECREF(lst); return nullptr; }
        PyList_SET_ITEM(lst, i, v);
    }
    return lst;
}

inline PyObject* make_tuple4(const double arr[4]) {
    PyObject* t = PyTuple_New(4);
    if (!t) return nullptr;
    for (int i = 0; i < 4; ++i) {
        PyObject* v = PyFloat_FromDouble(arr[i]);
        if (!v) { Py_DECREF(t); return nullptr; }
        PyTuple_SET_ITEM(t, i, v);
    }
    return t;
}

inline double dict_get_d(PyObject* d, PyObject* k, double defv = 0.0) {
    PyObject* o = PyDict_GetItem(d, k);
    if (!o) return defv;
    if (PyFloat_CheckExact(o)) return PyFloat_AS_DOUBLE(o);
    return PyFloat_AsDouble(o);
}

static PyObject* py_init_types(PyObject*, PyObject* args) {
    PyObject *m_cls, *tw_cls;
    if (!PyArg_ParseTuple(args, "OO", &m_cls, &tw_cls)) return nullptr;
    G.init();
    Py_XDECREF(G.cls_Motion);
    Py_XDECREF(G.cls_TyreWork);
    Py_INCREF(m_cls); G.cls_Motion = m_cls;
    Py_INCREF(tw_cls); G.cls_TyreWork = tw_cls;
    Py_RETURN_NONE;
}

// Exact C++ replacement for grip20/__init__.py:Grid.publish() core loop
// Returns (need_pit_times_bool, need_outside_check_bool, Motion, TyreWork)
static PyObject* py_grid_publish(PyObject*, PyObject* args) {
    Py_buffer v_in, v_body, v_out;
    double mass, cool, draw, dt;
    int has_machine, multi, refined, coupled, endpoint_forces, hits_nonzero, geom_prog;
    PyObject *c_dict, *trace_dict, *reasons_set;
    if (!PyArg_ParseTuple(args, "y*y*y*ddiiiiiiiddOOO",
                          &v_in, &v_body, &v_out,
                          &mass, &cool,
                          &has_machine, &multi, &refined, &coupled, &endpoint_forces, &hits_nonzero, &geom_prog,
                          &draw, &dt, &c_dict, &trace_dict, &reasons_set)) {
        return nullptr;
    }
    if (v_in.len != (Py_ssize_t)sizeof(Input) || v_body.len != (Py_ssize_t)sizeof(Body) || v_out.len != (Py_ssize_t)sizeof(Output)) {
        PyBuffer_Release(&v_in); PyBuffer_Release(&v_body); PyBuffer_Release(&v_out);
        PyErr_SetString(PyExc_ValueError, "buffer size mismatch");
        return nullptr;
    }
    const Input& a = *static_cast<const Input*>(v_in.buf);
    const Body& b = *static_cast<const Body*>(v_body.buf);
    const Output& y = *static_cast<const Output*>(v_out.buf);

    int need_pit = (a.pit_side != 0.0) ? 1 : 0;
    int need_outside = (y.outside != 0.0 || (geom_prog && hits_nonzero)) ? 1 : 0;

    if (y.off != 0.0) PySet_Add(reasons_set, G.k_off);
    if (y.impact >= 0.0) {
        PySet_Add(reasons_set, G.k_wall);
        PySet_Add(reasons_set, G.k_edge);
        set_f(trace_dict, G.k_impact_mps, y.impact);
    }
    if (y.kerb != 0.0) set_b(trace_dict, G.k_kerb, true);
    if (y.shifted != 0.0) set_b(trace_dict, G.k_shift, true);
    if (y.slide > 0.08) {
        PySet_Add(reasons_set, G.k_slip);
        PySet_Add(reasons_set, G.k_grip);
    }
    if (a.pedal < 0.0 && dict_get_d(c_dict, G.k_v, 0.0) != 0.0) {
        PySet_Add(reasons_set, G.k_driver);
    }
    PyObject* ws_obj = PyDict_GetItem(c_dict, G.k_wall_slip);
    double wall_slip = 0.0;
    if (ws_obj) {
        wall_slip = std::max(0.0, PyFloat_AsDouble(ws_obj) - dt / 3.0);
        set_f(c_dict, G.k_wall_slip, wall_slip);
    }
    if (multi) {
        PyDict_SetItem(trace_dict, G.k_controller, G.k_DRIVER);
        set_f(trace_dict, G.k_target_left, b.left);
    }

    // Exact trace.update(...) with Python round semantics
    set_f(trace_dict, G.k_throttle, py_round_exact(y.throttle, 4));
    set_f(trace_dict, G.k_brake, py_round_exact(y.pressure, 4));
    // Note: round(y.brake * mass) returns an int in Python
    {
        double bm = y.brake * mass;
        long long bm_i = (long long)py_round_exact(bm, 0);
        set_i(trace_dict, G.k_brake_n, bm_i);
    }
    set_f(trace_dict, G.k_motor_kw, py_round_exact(y.motor, 3));
    set_f(trace_dict, G.k_drag_n, py_round_exact(y.drag, 2));
    set_f(trace_dict, G.k_draft, py_round_exact(a.draft, 5));
    set_f(trace_dict, G.k_relief, py_round_exact(a.relief, 5));
    set_f(trace_dict, G.k_resist, py_round_exact(y.resistance, 4));
    set_f(trace_dict, G.k_scrub, py_round_exact(y.scrub, 4));
    if (y.bottom != 0.0) set_f(trace_dict, G.k_floor_n, py_round_exact(y.bottom, 2));
    if (refined && a.draft != 0.0) {
        PyObject* da = PyList_New(3);
        PyList_SET_ITEM(da, 0, PyFloat_FromDouble(py_round_exact(a.dirty_l, 4)));
        PyList_SET_ITEM(da, 1, PyFloat_FromDouble(py_round_exact(a.dirty_r, 4)));
        PyList_SET_ITEM(da, 2, PyFloat_FromDouble(py_round_exact(a.dirty_rear, 4)));
        PyDict_SetItem(trace_dict, G.k_dirty_air, da);
        Py_DECREF(da);
    }
    if (y.lifted != 0.0) set_i(trace_dict, G.k_unloaded_samples, (long long)y.lifted);

    // Build wheel lists (fresh lists every step, zero aliasing)
    {
        PyObject* wl = make_rounded_list4(y.load, 2);
        PyObject* wg = make_rounded_list4(y.limit, 2);
        PyObject* st = make_rounded_list4(y.travel, 3, 1000.0);
        PyObject* sr = make_rounded_list4(y.ratio, 5);
        PyObject* sa = make_rounded_list4(y.alpha, 5);
        double om[4] = {b.wheel[0].omega, b.wheel[1].omega, b.wheel[2].omega, b.wheel[3].omega};
        PyObject* ws = make_rounded_list4(om, 3);
        PyDict_SetItem(c_dict, G.k_wheel_load, wl); Py_DECREF(wl);
        PyDict_SetItem(c_dict, G.k_wheel_grip, wg); Py_DECREF(wg);
        PyDict_SetItem(c_dict, G.k_stroke_mm, st); Py_DECREF(st);
        PyDict_SetItem(c_dict, G.k_slip_ratio, sr); Py_DECREF(sr);
        PyDict_SetItem(c_dict, G.k_slip_angle, sa); Py_DECREF(sa);
        PyDict_SetItem(c_dict, G.k_wheel_speed, ws); Py_DECREF(ws);
    }
    set_f(c_dict, G.k_vertical_v, y.vertical);
    set_f(c_dict, G.k_heave, y.heave);
    set_f(c_dict, G.k_pitch, y.pitch);
    set_f(c_dict, G.k_roll, y.roll);
    set_f(c_dict, G.k_steer, b.steer);
    set_f(c_dict, G.k_yaw, b.yaw);
    set_f(c_dict, G.k_yaw_rate, b.rate);
    set_f(c_dict, G.k_lateral_v, b.side);
    set_f(c_dict, G.k_fy_front, endpoint_forces ? y.fy_front : y.mean_fy_front);
    set_f(c_dict, G.k_fy_rear, endpoint_forces ? y.fy_rear : y.mean_fy_rear);
    set_f(c_dict, G.k_ay, y.mean_fy_front + y.mean_fy_rear);
    set_f(c_dict, G.k_line_target, b.left);
    set_f(c_dict, G.k_aero_front, y.front);
    set_f(c_dict, G.k_aero_rear, y.rear);
    set_i(c_dict, G.k_gear, (long long)a.gear);
    set_i(c_dict, G.k_shift_ms, (long long)a.shift);
    set_i(c_dict, G.k_hold_ms, (long long)a.hold);
    set_i(c_dict, G.k_shift_from_rpm, (long long)a.from_rpm);
    set_f(c_dict, G.k_energy_kj, a.energy);
    set_f(c_dict, G.k_regen_kw, y.regen / dt);
    set_f(c_dict, G.k_deployment_kw, y.electric / dt);
    set_b(c_dict, G.k_overtake, (y.electric != 0.0 && a.attack != 0.0));

    if (PyDict_Contains(c_dict, G.k_allowance_kj) == 1) set_f(c_dict, G.k_allowance_kj, a.allowance);
    if (PyDict_Contains(c_dict, G.k_recharge_left_kj) == 1) set_f(c_dict, G.k_recharge_left_kj, a.recharge);
    if (has_machine) {
        set_f(c_dict, G.k_power_kw, y.power);
        set_f(c_dict, G.k_derate, a.derate);
        double cur_t = dict_get_d(c_dict, G.k_temperature, 80.0);
        double air_v = a.speed * (1.0 - 0.32 * a.draft);
        double r_kw = y.heat / 650.0;
        double new_t = cur_t + dt * (2.45 * py_pow(r_kw, 2.0) - cool * (0.4 + air_v / 95.0) * (cur_t - 25.0));
        set_f(c_dict, G.k_temperature, new_t);
    }
    set_f(c_dict, G.k_boost, py_round_exact(a.energy / (draw * dt), 5));

    double sf = std::max(y.slip[0], y.slip[1]);
    double sr_v = std::max(y.slip[2], y.slip[3]);
    set_f(c_dict, G.k_slip_front, sf);
    set_f(c_dict, G.k_slip_rear, sr_v);
    set_f(c_dict, G.k_slip, std::max({sf, sr_v, wall_slip}));

    // Build Motion(b.speed, b.left, b.s-a.s, bool(y.slide>.08 or y.off and b.speed), int(y.electric>0.))
    bool m_slide = (y.slide > 0.08) || (y.off != 0.0 && b.speed != 0.0);
    int m_boost = (y.electric > 0.0) ? 1 : 0;
    PyObject* m_args[5] = {
        PyFloat_FromDouble(b.speed),
        PyFloat_FromDouble(b.left),
        PyFloat_FromDouble(b.s - a.s),
        m_slide ? Py_True : Py_False,
        PyLong_FromLong(m_boost)
    };
    PyObject* motion = PyObject_Vectorcall(G.cls_Motion, m_args, 5, nullptr);
    Py_DECREF(m_args[0]); Py_DECREF(m_args[1]); Py_DECREF(m_args[2]); Py_DECREF(m_args[4]);

    // Build TyreWork(tuple(y.mean_load), slip, y.lateral, y.brake, y.drive, tuple(y.work), thermal, transfer)
    PyObject* ml_t = make_tuple4(y.mean_load);
    PyObject* sl_t = PyTuple_New(2);
    PyTuple_SET_ITEM(sl_t, 0, PyFloat_FromDouble(sf));
    PyTuple_SET_ITEM(sl_t, 1, PyFloat_FromDouble(sr_v));
    PyObject* wk_t = make_tuple4(y.work);
    PyObject* th_obj = Py_None;
    if (refined) {
        PyObject* ex_t = make_tuple4(y.exchange);
        PyObject* wr_t = make_tuple4(y.wear);
        th_obj = PyTuple_New(2);
        PyTuple_SET_ITEM(th_obj, 0, ex_t);
        PyTuple_SET_ITEM(th_obj, 1, wr_t);
    } else {
        Py_INCREF(Py_None);
    }
    PyObject* tr_obj = coupled ? make_tuple4(y.disc_transfer) : (Py_INCREF(Py_None), Py_None);

    PyObject* tw_args[8] = {
        ml_t, sl_t,
        PyFloat_FromDouble(y.lateral),
        PyFloat_FromDouble(y.brake),
        PyFloat_FromDouble(y.drive),
        wk_t, th_obj, tr_obj
    };
    PyObject* twork = PyObject_Vectorcall(G.cls_TyreWork, tw_args, 8, nullptr);
    for (int k = 0; k < 8; ++k) Py_DECREF(tw_args[k]);

    PyBuffer_Release(&v_in); PyBuffer_Release(&v_body); PyBuffer_Release(&v_out);

    PyObject* ret = PyTuple_New(4);
    PyTuple_SET_ITEM(ret, 0, PyLong_FromLong(need_pit));
    PyTuple_SET_ITEM(ret, 1, PyLong_FromLong(need_outside));
    PyTuple_SET_ITEM(ret, 2, motion);
    PyTuple_SET_ITEM(ret, 3, twork);
    return ret;
}

// Exact C++ replacement for Tyres.update() + Tyres.refresh() for Grip-20 (forces != None, loads != None)
static PyObject* py_tyre_update(PyObject*, PyObject* args) {
    PyObject *tyre, *loads_obj, *slide_obj, *pw_obj, *th_obj, *dt_obj;
    double ds, speed, lateral_f, braking_f, drive_f, scrub, scale;
    int progressive;
    if (!PyArg_ParseTuple(args, "OdddddddiOOOOO",
                          &tyre, &ds, &speed, &lateral_f, &braking_f, &drive_f, &scrub, &scale, &progressive,
                          &loads_obj, &slide_obj, &pw_obj, &th_obj, &dt_obj)) {
        return nullptr;
    }

    PyObject* o_life = PyObject_GetAttr(tyre, G.a_life);
    PyObject* o_over = PyObject_GetAttr(tyre, G.a_overrun);
    PyObject* o_skin = PyObject_GetAttr(tyre, G.a_skin);
    PyObject* o_core = PyObject_GetAttr(tyre, G.a_core);
    PyObject* o_dmg  = PyObject_GetAttr(tyre, G.a_damage);
    PyObject* o_grip = PyObject_GetAttr(tyre, G.a_grip);
    PyObject* o_peak = PyObject_GetAttr(tyre, G.a_peak);
    PyObject* o_km   = PyObject_GetAttr(tyre, G.a_km);
    PyObject* o_opt  = PyObject_GetAttr(tyre, G.a_opt);
    PyObject* o_tau  = PyObject_GetAttr(tyre, G.a_tau);
    PyObject* o_comp = PyObject_GetAttr(tyre, G.a_compound);
    PyObject* o_sp   = PyObject_GetAttr(tyre, G.a_slick_peak);
    PyObject* o_dist = PyObject_GetAttr(tyre, G.a_distance);

    double peak = PyFloat_AsDouble(o_peak);
    double km   = PyFloat_AsDouble(o_km);
    double opt  = PyFloat_AsDouble(o_opt);
    double tau  = PyFloat_AsDouble(o_tau);
    bool has_comp = (o_comp != Py_None) && PyObject_IsTrue(o_comp);
    bool has_sp   = (o_sp != Py_None);
    double slick_peak = has_sp ? PyFloat_AsDouble(o_sp) : 0.0;
    double dist = PyFloat_AsDouble(o_dist) + ds;

    double life[4], over[4], skin[4], core[4], dmg[4], loads[4];
    for (int i = 0; i < 4; ++i) {
        life[i] = PyFloat_AsDouble(PyList_GET_ITEM(o_life, i));
        over[i] = PyFloat_AsDouble(PyList_GET_ITEM(o_over, i));
        skin[i] = PyFloat_AsDouble(PyList_GET_ITEM(o_skin, i));
        core[i] = PyFloat_AsDouble(PyList_GET_ITEM(o_core, i));
        dmg[i]  = PyFloat_AsDouble(PyList_GET_ITEM(o_dmg, i));
        loads[i] = PyFloat_AsDouble(PyTuple_GET_ITEM(loads_obj, i));
    }
    double total_load = py_sum4(loads);

    bool slide_is_tuple = PyTuple_Check(slide_obj);
    double sl_arr[2] = {0.0, 0.0};
    if (slide_is_tuple) {
        sl_arr[0] = PyFloat_AsDouble(PyTuple_GET_ITEM(slide_obj, 0));
        sl_arr[1] = PyFloat_AsDouble(PyTuple_GET_ITEM(slide_obj, 1));
    } else {
        sl_arr[0] = sl_arr[1] = PyFloat_AsDouble(slide_obj);
    }

    bool has_pw = (pw_obj != Py_None);
    double pw[4] = {};
    if (has_pw) for (int i = 0; i < 4; ++i) pw[i] = PyFloat_AsDouble(PyTuple_GET_ITEM(pw_obj, i));

    bool has_th = (th_obj != Py_None);
    double th0[4] = {}, th1[4] = {};
    if (has_th) {
        PyObject* t0 = PyTuple_GET_ITEM(th_obj, 0);
        PyObject* t1 = PyTuple_GET_ITEM(th_obj, 1);
        for (int i = 0; i < 4; ++i) {
            th0[i] = PyFloat_AsDouble(PyTuple_GET_ITEM(t0, i));
            th1[i] = PyFloat_AsDouble(PyTuple_GET_ITEM(t1, i));
        }
    }

    bool has_dt = (dt_obj != Py_None);
    double dtr[4] = {};
    if (has_dt) for (int i = 0; i < 4; ++i) dtr[i] = PyFloat_AsDouble(PyTuple_GET_ITEM(dt_obj, i));

    double lateral = std::min(2.0, lateral_f / 25.0);
    double brake = std::min(1.2, braking_f / 32.0);
    double power = std::min(1.3, drive_f / 16.0);
    double base_heat = 35.0 + std::min(1.0, speed / 22.0) * 31.0;
    double slip_heat = progressive ? std::min(0.42, 0.08 * ds) : 1.1;

    double grip[4];
    for (int i = 0; i < 4; ++i) {
        double sliding = sl_arr[i / 2];
        double load = (total_load != 0.0) ? (4.0 * loads[i] / total_load) : 0.0;
        double stress = load * (0.52 + 0.80 * lateral + (i < 2 ? 0.66 : 0.42) * brake + (i >= 2 ? 0.49 * power : 0.0));
        if (has_dt) {
            double area = (i < 2) ? 1.0 : 1.30;
            double skin_cap = area * 2050.0;
            double core_cap = area * 6200.0;
            double conduct = (skin[i] - core[i]) * skin_cap * 0.1 * 3.0 / tau;
            double road = (skin[i] - 35.0) * (11.0 + 0.29 * speed) * std::min(1.5, loads[i] / 2000.0);
            double air = (skin[i] - 24.0) * (15.0 + 0.8 * speed);
            double lost = (air + road) * area * 0.1 * 0.975;
            double rolling = 120.0 * ds * load * 0.25;
            skin[i] += (0.52 * pw[i] - lost - conduct) / skin_cap + th0[i];
            core[i] += (rolling + dtr[i] + conduct) / core_cap;
        } else {
            double heat = progressive ? (stress - 0.38 * std::max(0.0, stress - 1.15)) : stress;
            double target = base_heat + 35.0 * (heat - 0.48) + 0.16 * speed;
            double friction = has_pw ? std::min(3.0, pw[i] / 9000.0) : (slip_heat * sliding * load);
            skin[i] += (target - skin[i]) * 0.1 / tau + friction;
            if (has_th) skin[i] += th0[i];
            core[i] += (skin[i] - core[i]) * 0.1 / (2.0 * tau);
        }
        double hot = std::max(0.0, skin[i] - opt - 14.0);
        dmg[i] = std::min(0.10, dmg[i] + hot * 0.000002 * scale);
        double slide_dist = slide_is_tuple ? (ds * sliding) : (32.0 * sliding);
        double abrasion = has_pw ? (pw[i] / 5000.0) : (slide_dist * load);
        double wear = (ds * stress * (1.0 + hot * 0.025) + abrasion) * scrub * scale;
        if (has_th) wear *= 1.0 + th1[i];
        double remaining = life[i] - wear / (1000.0 * km);
        if (has_comp && remaining < 0.0) over[i] -= remaining;
        life[i] = std::max(0.0, remaining);

        // refresh() — use py_pow (host ucrtbase.dll pow) to match CPython ** bit-for-bit
        double delta = 0.62 * skin[i] + 0.38 * core[i] - opt;
        double h_pen = std::min(0.19, 0.00013 * py_pow(delta, 2.0));
        double pk = has_sp ? (slick_peak + (peak - slick_peak) * life[i]) : peak;
        if (has_comp) {
            double t_w = std::max(0.0, 1.0 - life[i] / 0.38);
            double loss = 0.065 * (1.0 - life[i]) + 0.19 * py_pow(t_w, 2.0) + std::min(0.14, over[i] * 0.7);
            grip[i] = pk * std::max(0.60, 1.0 - h_pen - loss - dmg[i]);
        } else {
            double d36 = std::max(0.0, 0.36 - life[i]);
            double loss = 0.045 * (1.0 - life[i]) + 0.45 * py_pow(d36, 1.65) + 0.82 * std::max(0.0, 0.15 - life[i]);
            grip[i] = (life[i] > 0.0) ? (pk * std::max(0.48, 1.0 - h_pen - loss - dmg[i])) : 0.30;
        }
    }

    // Write back in-place to the 4-element lists
    for (int i = 0; i < 4; ++i) {
        PyObject* nl = PyFloat_FromDouble(life[i]); Py_DECREF(PyList_GET_ITEM(o_life, i)); PyList_SET_ITEM(o_life, i, nl);
        PyObject* no = PyFloat_FromDouble(over[i]); Py_DECREF(PyList_GET_ITEM(o_over, i)); PyList_SET_ITEM(o_over, i, no);
        PyObject* ns = PyFloat_FromDouble(skin[i]); Py_DECREF(PyList_GET_ITEM(o_skin, i)); PyList_SET_ITEM(o_skin, i, ns);
        PyObject* nc = PyFloat_FromDouble(core[i]); Py_DECREF(PyList_GET_ITEM(o_core, i)); PyList_SET_ITEM(o_core, i, nc);
        PyObject* nd = PyFloat_FromDouble(dmg[i]);  Py_DECREF(PyList_GET_ITEM(o_dmg, i));  PyList_SET_ITEM(o_dmg, i, nd);
        PyObject* ng = PyFloat_FromDouble(grip[i]); Py_DECREF(PyList_GET_ITEM(o_grip, i)); PyList_SET_ITEM(o_grip, i, ng);
    }

    double brk = std::min(1.04, 0.33 * (grip[0] + grip[1]) + 0.17 * (grip[2] + grip[3]));
    double drv = std::min(1.04, (grip[2] + grip[3]) * 0.5);
    double lf_g = grip[0] + grip[2];
    double rt_g = grip[1] + grip[3];
    PyObject* c_tup = PyTuple_New(2);
    PyTuple_SET_ITEM(c_tup, 0, PyFloat_FromDouble(std::sqrt(0.34 * lf_g + 0.16 * rt_g)));
    PyTuple_SET_ITEM(c_tup, 1, PyFloat_FromDouble(std::sqrt(0.16 * lf_g + 0.34 * rt_g)));

    PyObject* f_dist = PyFloat_FromDouble(dist);
    PyObject* f_brk  = PyFloat_FromDouble(brk);
    PyObject* f_drv  = PyFloat_FromDouble(drv);
    PyObject_SetAttr(tyre, G.a_distance, f_dist);
    PyObject_SetAttr(tyre, G.a_brake, f_brk);
    PyObject_SetAttr(tyre, G.a_drive, f_drv);
    PyObject_SetAttr(tyre, G.a_corner, c_tup);
    Py_DECREF(f_dist); Py_DECREF(f_brk); Py_DECREF(f_drv); Py_DECREF(c_tup);

    Py_DECREF(o_life); Py_DECREF(o_over); Py_DECREF(o_skin); Py_DECREF(o_core);
    Py_DECREF(o_dmg); Py_DECREF(o_grip); Py_DECREF(o_peak); Py_DECREF(o_km);
    Py_DECREF(o_opt); Py_DECREF(o_tau); Py_DECREF(o_comp); Py_DECREF(o_sp); Py_DECREF(o_dist);
    Py_RETURN_NONE;
}

static PyObject* py_grid_prepare_v2(PyObject*, PyObject* args) {
    Py_buffer v_in;
    PyObject *c_dict, *cmd_dict, *tyre_obj;
    double draft, relief, vsc, length, entry_depth, entry_inner, pit_side, pit_cap, rev_floor, pit_entry_m;
    int boost, has_ers, ers_mode, ers_chase, ers_cur_ver, refined, multi, turn, pitting, rev_allowed, rev_req;
    if (!PyArg_ParseTuple(args, "y*OOOdiddiiiiiiiiiiddddddd",
                          &v_in, &c_dict, &cmd_dict, &tyre_obj,
                          &draft, &boost, &relief, &vsc,
                          &has_ers, &ers_mode, &ers_chase, &ers_cur_ver,
                          &refined, &multi, &turn, &pitting, &rev_allowed, &rev_req,
                          &length, &pit_entry_m, &entry_depth, &entry_inner, &pit_side, &pit_cap, &rev_floor)) {
        return nullptr;
    }
    if (v_in.len != (Py_ssize_t)sizeof(Input)) {
        PyBuffer_Release(&v_in);
        PyErr_SetString(PyExc_ValueError, "Input buffer size mismatch");
        return nullptr;
    }
    Input& a = *static_cast<Input*>(v_in.buf);
    a.active = 1.0;
    a.until = 2.0;
    a.s = dict_get_d(c_dict, G.k_s);
    a.left = dict_get_d(c_dict, G.k_left);
    a.speed = dict_get_d(c_dict, G.k_v);
    a.side = dict_get_d(c_dict, G.k_lateral_v);
    a.yaw = dict_get_d(c_dict, G.k_yaw);
    a.rate = dict_get_d(c_dict, G.k_yaw_rate);
    a.steer = dict_get_d(c_dict, G.k_steer);
    a.heave = dict_get_d(c_dict, G.k_heave);
    a.pitch = dict_get_d(c_dict, G.k_pitch);
    a.roll = dict_get_d(c_dict, G.k_roll);
    a.pedal = dict_get_d(cmd_dict, G.k_pedal, 0.0);
    a.request = dict_get_d(cmd_dict, G.k_steer, 0.0);
    a.draft = draft;
    a.relief = relief;
    a.damage = dict_get_d(c_dict, G.k_aero_damage);
    a.straight = dict_get_d(c_dict, G.k_straight);
    a.attack = dict_get_d(c_dict, G.k_attack_ticks);
    a.boost = double(boost);
    if (has_ers) {
        int mode = boost ? ers_mode : 0;
        a.boost = mode ? double(mode + 1) : 0.0;
        if (mode == 2 && ers_chase) a.boost = 5.0;
        else if (mode == 3 && ers_cur_ver) a.boost = 6.0;
        a.attack = (mode == 3) ? 1.0 : 0.0;
    }
    a.vsc = vsc;
    double temp = dict_get_d(c_dict, G.k_temperature, 80.0);
    a.derate = clamp_d((temp - 108.0) * 0.018, 0.0, 0.45);
    a.energy = dict_get_d(c_dict, G.k_energy_kj);
    a.allowance = dict_get_d(c_dict, G.k_allowance_kj, 800.0);
    a.recharge = dict_get_d(c_dict, G.k_recharge_left_kj, 800.0);
    a.gear = dict_get_d(c_dict, G.k_gear);

    if (a.gear == -1.0 || rev_req) {
        bool requested = (rev_allowed && rev_req);
        if (requested != (a.gear == -1.0)) {
            if (a.speed > 0.35) a.pedal = -0.45;
            else a.gear = requested ? -1.0 : 1.0;
        }
        a.boost = 0.0;
        if (a.gear == -1.0) {
            a.reverse_floor = rev_floor;
        } else if (rev_req && !rev_allowed) {
            a.pedal = std::min(0.0, a.pedal);
        }
    }
    if (!turn && a.gear == 1.0) {
        static constexpr double spds[7] = {105./3.6, 142./3.6, 177./3.6, 211./3.6, 242./3.6, 274./3.6, 305./3.6};
        if (a.speed >= spds[0]) {
            int add = 0;
            for (int k = 0; k < 7; ++k) if (a.speed >= spds[k]) ++add;
            a.gear += double(add);
        }
    }
    a.shift = dict_get_d(c_dict, G.k_shift_ms);
    a.hold = dict_get_d(c_dict, G.k_hold_ms);
    a.from_rpm = dict_get_d(c_dict, G.k_shift_from_rpm);

    PyObject* o_grip = PyObject_GetAttr(tyre_obj, G.a_grip);
    for (int k = 0; k < 4; ++k) a.grip[k] = PyFloat_AsDouble(PyList_GET_ITEM(o_grip, k));
    Py_DECREF(o_grip);
    if (refined) {
        PyObject* o_kind = PyObject_GetAttr(tyre_obj, G.a_kind);
        PyObject* o_opt  = PyObject_GetAttr(tyre_obj, G.a_opt);
        PyObject* o_skin = PyObject_GetAttr(tyre_obj, G.a_skin);
        PyObject* o_core = PyObject_GetAttr(tyre_obj, G.a_core);
        PyObject* o_life = PyObject_GetAttr(tyre_obj, G.a_life);
        a.kind = PyFloat_AsDouble(o_kind);
        a.optimum = PyFloat_AsDouble(o_opt);
        for (int k = 0; k < 4; ++k) {
            a.skin[k] = PyFloat_AsDouble(PyList_GET_ITEM(o_skin, k));
            a.core[k] = PyFloat_AsDouble(PyList_GET_ITEM(o_core, k));
            a.life[k] = PyFloat_AsDouble(PyList_GET_ITEM(o_life, k));
        }
        Py_DECREF(o_kind); Py_DECREF(o_opt); Py_DECREF(o_skin); Py_DECREF(o_core); Py_DECREF(o_life);
    }
    a.pit_side = 0.0;
    if (multi && pitting) {
        double comp = dict_get_d(c_dict, G.k_completed, 0.0);
        a.entry = (comp + 1.0) * length + pit_entry_m;
        a.depth = entry_depth;
        a.inner = entry_inner;
        a.pit_side = pit_side;
        a.pit_speed = pit_cap;
    }
    PyBuffer_Release(&v_in);
    Py_RETURN_NONE;
}

// Exact C++ replacement for dynamics.py:control() for refined Grip-20
static PyObject* py_control_batch(PyObject*, PyObject* args) {
    // Runs control() for all `active` cars in ONE C++ call (avoiding N Python->C calls & N*N dict lookups)
    PyObject *prev_list, *active_list, *straights_list, *states_dict, *targets_list, *reqs_list;
    double length, ds;
    int yellow, multi, balanced, wake, native_wake;
    if (!PyArg_ParseTuple(args, "OOOOOOddiiiii",
                          &prev_list, &active_list, &straights_list, &states_dict,
                          &targets_list, &reqs_list,
                          &length, &ds, &yellow, &multi, &balanced, &wake, &native_wake)) {
        return nullptr;
    }
    Py_ssize_t na = PyList_GET_SIZE(active_list);
    Py_ssize_t nrows = PyList_GET_SIZE(straights_list);
    double ps[24], pl[24], pv[24];
    if (na > 24) { PyErr_SetString(PyExc_ValueError, "too many cars"); return nullptr; }
    for (Py_ssize_t k = 0; k < na; ++k) {
        int idx = (int)PyLong_AsLong(PyList_GET_ITEM(active_list, k));
        PyObject* pc = PyList_GET_ITEM(prev_list, idx);
        ps[k] = dict_get_d(pc, G.k_s);
        pl[k] = dict_get_d(pc, G.k_left);
        pv[k] = dict_get_d(pc, G.k_v);
    }

    PyObject* out = PyList_New(na);
    for (Py_ssize_t ki = 0; ki < na; ++ki) {
        PyObject* key_i = PyList_GET_ITEM(active_list, ki);
        PyObject* c = PyDict_GetItem(states_dict, key_i);
        double cs = dict_get_d(c, G.k_s);
        double cl = dict_get_d(c, G.k_left);
        double cv = dict_get_d(c, G.k_v);
        double target = PyFloat_AsDouble(PyList_GET_ITEM(targets_list, ki));
        int req_truthy = PyObject_IsTrue(PyList_GET_ITEM(reqs_list, ki));

        // Match game.index(s): int(floor(s / ds)) % nrows
        long long p_raw = (long long)std::floor(cs / ds);
        long long p = p_raw % nrows;
        if (p < 0) p += nrows;
        bool is_str_row = PyObject_IsTrue(PyList_GET_ITEM(straights_list, p));
        bool straight = (!yellow) && (cv >= 34.0) && is_str_row && (target >= cv - 0.1);
        double draft = 0.0, relief = 0.0;
        bool close = false;
        if (!yellow) {
            for (Py_ssize_t kj = 0; kj < na; ++kj) {
                if (ki == kj) continue;
                double gap = ps[kj] - cs;
                if (multi) {
                    gap = std::fmod(gap, length);
                    if (gap < 0.0) gap += length;
                    if (gap >= length) gap = 0.0;
                }
                if (wake && !native_wake) {
                    double sgn = (multi && gap > length * 0.5) ? (gap - length) : gap;
                    if (sgn > -18.0 && sgn < 55.0) {
                        double align = std::max(0.0, 1.0 - std::fabs(cl - pl[kj]) / 2.8);
                        double mv = std::min(std::min(cv, pv[kj]), 40.0) / 40.0;
                        double strg = align * std::min(1.0, std::fabs(sgn) / 5.394) * (mv * mv);
                        if (sgn > 0.0) draft = std::max(draft, strg * clamp_d((55.0 - sgn) / 42.0, 0.0, 1.0));
                        else relief = std::max(relief, strg * clamp_d((18.0 + sgn) / 12.0, 0.0, 1.0));
                    }
                }
                if (gap <= 0.0 || gap > 100.0) continue;
                if (gap <= cv && pv[kj] > 20.0 && ps[kj] > cs && (!balanced || std::fabs(cl - pl[kj]) <= 4.0)) {
                    close = true;
                }
                if (!wake && !native_wake) {
                    double align = std::max(0.0, 1.0 - std::fabs(cl - pl[kj]) / 2.8);
                    draft = std::max(draft, align * clamp_d((55.0 - gap) / 42.0, 0.0, 1.0));
                }
            }
        }
        long long old_atk = (long long)dict_get_d(c, G.k_attack_ticks, 0.0);
        long long ticks = straight ? std::max(0LL, old_atk - 1) : 0LL;
        if (straight && close) ticks = 15;
        set_b(c, G.k_straight, straight);
        set_i(c, G.k_attack_ticks, ticks);

        bool boost_ok = req_truthy && (!yellow) && (target > cv) && (dict_get_d(c, G.k_energy_kj, 0.0) > 0.0);
        PyObject* tup = PyTuple_New(3);
        PyTuple_SET_ITEM(tup, 0, PyFloat_FromDouble(draft));
        PyTuple_SET_ITEM(tup, 1, PyBool_FromLong(boost_ok ? 1 : 0));
        PyTuple_SET_ITEM(tup, 2, PyFloat_FromDouble(relief));
        PyList_SET_ITEM(out, ki, tup);
    }
    return out;
}


} // namespace turbo_physics
