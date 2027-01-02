// TurboJudge: Common bit-exact CPython/Grip-20 C++17 primitives & ABI mirrors.
#pragma once

#define PY_SSIZE_T_CLEAN
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#endif
#include <Python.h>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <limits>
#include <utility>
#include <charconv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>

namespace turbo {

using std::string;
using std::string_view;

// ============================================================================
// 1. Use the CPython math runtime on Windows
// ============================================================================
inline double (*g_ucrt_pow)(double, double) = nullptr;
inline double (*g_ucrt_cos)(double) = nullptr;
inline double (*g_ucrt_sin)(double) = nullptr;
inline double (*g_ucrt_asin)(double) = nullptr;
inline double (*g_ucrt_atan)(double) = nullptr;
inline double (*g_ucrt_tanh)(double) = nullptr;

inline void init_ucrt_math() {
#ifdef _WIN32
    HMODULE h = GetModuleHandleA("ucrtbase.dll");
    if (!h) h = LoadLibraryA("ucrtbase.dll");
    if (h) {
        g_ucrt_pow = reinterpret_cast<double (*)(double, double)>(reinterpret_cast<void*>(GetProcAddress(h, "pow")));
        g_ucrt_cos = reinterpret_cast<double (*)(double)>(reinterpret_cast<void*>(GetProcAddress(h, "cos")));
        g_ucrt_sin = reinterpret_cast<double (*)(double)>(reinterpret_cast<void*>(GetProcAddress(h, "sin")));
        g_ucrt_asin = reinterpret_cast<double (*)(double)>(reinterpret_cast<void*>(GetProcAddress(h, "asin")));
        g_ucrt_atan = reinterpret_cast<double (*)(double)>(reinterpret_cast<void*>(GetProcAddress(h, "atan")));
        g_ucrt_tanh = reinterpret_cast<double (*)(double)>(reinterpret_cast<void*>(GetProcAddress(h, "tanh")));
    }
#endif
}

inline double py_pow(double a, double b) { return g_ucrt_pow ? g_ucrt_pow(a, b) : std::pow(a, b); }
inline double py_cos(double a) { return g_ucrt_cos ? g_ucrt_cos(a) : std::cos(a); }
inline double py_sin(double a) { return g_ucrt_sin ? g_ucrt_sin(a) : std::sin(a); }
inline double py_asin(double a) { return g_ucrt_asin ? g_ucrt_asin(a) : std::asin(a); }
inline double py_atan(double a) { return g_ucrt_atan ? g_ucrt_atan(a) : std::atan(a); }
inline double py_tanh(double a) { return g_ucrt_tanh ? g_ucrt_tanh(a) : std::tanh(a); }
// Compensated two-argument hypot for the range of in-game velocities (Borges).
inline double py_hypot(double x, double y) {
    double a = std::fabs(x), b = std::fabs(y);
    if (a < b) std::swap(a, b);
    if (b == 0.0 || !std::isfinite(a)) return a;
    if (a > 1e150 || a < 1e-150) return std::hypot(a, b);
    const double h = std::sqrt(std::fma(a, a, b * b));
    const double h_sq = h * h;
    const double a_sq = a * a;
    const double err = std::fma(-b, b, h_sq - a_sq) + std::fma(h, h, -h_sq) - std::fma(a, a, -a_sq);
    return h - err / (2.0 * h);
}

// Matches CPython 3.12+ builtin sum() Neumaier compensated summation bit-for-bit.
inline double py_sum4(const double a[4]) {
#if PY_VERSION_HEX < 0x030C0000
    // Python 3.10 and 3.11 accumulate sum() in input order.
    return ((a[0] + a[1]) + a[2]) + a[3];
#else
    double s = 0.0, c = 0.0;
    for (int i = 0; i < 4; ++i) {
        double x = a[i];
        double t = s + x;
        if (std::fabs(s) >= std::fabs(x)) {
            c += (s - t) + x;
        } else {
            c += (x - t) + s;
        }
        s = t;
    }
    return s + c;
#endif
}

// Matches CPython float % positive_y bit-for-bit (including negative x and -0.0).
inline double py_mod(double x, double y) {
    double r = std::fmod(x, y);
    if (r != 0.0) {
        if (r < 0.0) {
            r += y;
        }
    } else {
        r = 0.0;
    }
    return r;
}

// Exact binary64 decimal rounding with ties-to-even (matches CPython round(float, d) for d in 0..6, |v|<1e9).
inline double decimal_round(double v, int d) {
    static constexpr uint64_t pow5[] = {1, 5, 25, 125, 625, 3125, 15625};
    static constexpr double scale[] = {1., 10., 100., 1000., 10000., 100000., 1000000.};
    const double x = std::fabs(v);
    if (x == 0.0) return v;
    uint64_t bits = 0;
    std::memcpy(&bits, &x, 8);
    const int shift = 1075 - int(bits >> 52) - d;
    if (shift <= 0) return v;
    if (shift >= 69) return std::copysign(0.0, v);
    const uint64_t m = (uint64_t(1) << 52) | (bits & ((uint64_t(1) << 52) - 1));
    using U = unsigned __int128;
    const U numerator = U(m) * pow5[d];
    const auto lower = uint64_t(numerator >> shift);
    const U rem = numerator - (U(lower) << shift);
    const U half = U(1) << (shift - 1);
    const uint64_t n = lower + uint64_t(rem > half || (rem == half && (lower & 1)));
    return std::copysign(double(n) / scale[d], v);
}

inline double py_round_exact(double v, int d) {
    if (std::isfinite(v) && std::fabs(v) < 1e9 && d >= 0 && d <= 6) {
        return decimal_round(v, d);
    }
    PyObject* f = PyFloat_FromDouble(v);
    PyObject* nd = PyLong_FromLong(d);
    PyObject* args = PyTuple_Pack(2, f, nd);
    PyObject* r = PyObject_CallObject(PyDict_GetItemString(PyEval_GetBuiltins(), "round"), args);
    Py_DECREF(args);
    Py_DECREF(f);
    Py_DECREF(nd);
    double out = v;
    if (r) {
        out = PyFloat_AsDouble(r);
        Py_DECREF(r);
    }
    return out;
}

// ============================================================================
// 2. Exact CPython JSON Value Formatter
// ============================================================================
inline bool ascii_view(PyObject* obj, string_view& ret) {
    if (!PyUnicode_CheckExact(obj) || !PyUnicode_IS_ASCII(obj)) return false;
    ret = {reinterpret_cast<const char*>(PyUnicode_1BYTE_DATA(obj)), size_t(PyUnicode_GET_LENGTH(obj))};
    return true;
}

inline bool is_simple_ascii(string_view s) {
    for (unsigned char c : s) {
        if (c < 32 || c >= 127 || c == '"' || c == '\\') return false;
    }
    return true;
}

inline void write_uint(string& buf, uint64_t n) {
    char tmp[32];
    auto out = std::to_chars(tmp, tmp + sizeof(tmp), n);
    buf.append(tmp, size_t(out.ptr - tmp));
}

inline void write_int(string& buf, int64_t n) {
    if (n < 0) {
        buf.push_back('-');
        write_uint(buf, uint64_t(0) - uint64_t(n));
    } else {
        write_uint(buf, uint64_t(n));
    }
}

inline void write_bool(string& buf, bool b) {
    if (b) buf.append("true", 4);
    else buf.append("false", 5);
}

inline void write_quote(string& buf, string_view s) {
    buf.push_back('"');
    buf.append(s);
    buf.push_back('"');
}

// Exact match for CPython finite float repr (same algorithm verified across 3.57 GB wire data).
inline bool write_float(string& buf, double x) {
    if (!std::isfinite(x)) return false;
    if (std::signbit(x)) {
        buf.push_back('-');
        x = -x;
    }
    if (x < 1e16 && static_cast<double>(uint64_t(x)) == x) {
        write_uint(buf, uint64_t(x));
        buf.append(".0", 2);
        return true;
    }
    char text[40];
    auto result = std::to_chars(text, text + sizeof(text), x, std::chars_format::scientific);
    if (result.ec != std::errc{}) return false;
    char* end = result.ptr;
    char* epos = end - 4;
    if (*epos != 'e') --epos;
    if (*epos != 'e') return false;
    int exponent = 0;
    for (auto p = epos + 2; p != end; ++p) exponent = 10 * exponent + (*p - '0');
    if (epos[1] == '-') exponent = -exponent;
    if (exponent < -4 || exponent >= 16) {
        buf.append(text, size_t(end - text));
        return true;
    }
    if (epos != text + 1) text[1] = text[0];
    char* digits = (epos == text + 1) ? text : (text + 1);
    const int n = int(epos - digits);
    const int k = exponent + 1;
    if (k <= 0) {
        buf.append("0.", 2);
        buf.append(size_t(-k), '0');
        buf.append(digits, size_t(n));
    } else if (k >= n) {
        buf.append(digits, size_t(n));
        buf.append(size_t(k - n), '0');
        buf.append(".0", 2);
    } else {
        buf.append(digits, size_t(k));
        buf.push_back('.');
        buf.append(digits + k, size_t(n - k));
    }
    return true;
}

inline bool write_pyobj(string& buf, PyObject* obj, int depth = 0) {
    if (depth > 48) return false;
    if (obj == Py_None) { buf.append("null", 4); return true; }
    if (obj == Py_True) { buf.append("true", 4); return true; }
    if (obj == Py_False) { buf.append("false", 5); return true; }
    if (PyFloat_CheckExact(obj)) return write_float(buf, PyFloat_AS_DOUBLE(obj));
    if (PyLong_CheckExact(obj)) {
        int overflow = 0;
        long long n = PyLong_AsLongLongAndOverflow(obj, &overflow);
        if (overflow) return false;
        write_int(buf, int64_t(n));
        return true;
    }
    if (PyUnicode_CheckExact(obj)) {
        string_view s;
        if (!ascii_view(obj, s) || !is_simple_ascii(s)) return false;
        write_quote(buf, s);
        return true;
    }
    if (PyList_CheckExact(obj) || PyTuple_CheckExact(obj)) {
        const bool is_list = PyList_CheckExact(obj);
        Py_ssize_t n = is_list ? PyList_GET_SIZE(obj) : PyTuple_GET_SIZE(obj);
        buf.push_back('[');
        for (Py_ssize_t i = 0; i < n; ++i) {
            if (i) buf.push_back(',');
            PyObject* item = is_list ? PyList_GET_ITEM(obj, i) : PyTuple_GET_ITEM(obj, i);
            if (!write_pyobj(buf, item, depth + 1)) return false;
        }
        buf.push_back(']');
        return true;
    }
    if (PyDict_CheckExact(obj)) {
        buf.push_back('{');
        PyObject *key, *val;
        Py_ssize_t pos = 0;
        bool first = true;
        while (PyDict_Next(obj, &pos, &key, &val)) {
            if (!first) buf.push_back(',');
            first = false;
            string_view s;
            if (!ascii_view(key, s) || !is_simple_ascii(s)) return false;
            write_quote(buf, s);
            buf.push_back(':');
            if (!write_pyobj(buf, val, depth + 1)) return false;
        }
        buf.push_back('}');
        return true;
    }
    return false;
}

// ============================================================================
// 3. Exact POD Mirrors of official grip20/native.py ctypes structs
// ============================================================================
struct Sample {
    double p[3], f[3];
    double curvature, width, bound, wall_l, wall_r, bump;
};

struct Rules {
    double shift_speed[8];
    double shift_rpm, idle, shift_ms, capacity, cells_per_m;
    double water[64][3];
    double coupled, geometric_progress, open_speed;
#ifdef TURBO_EXTENDED_RULES
    double wing_cushion, stable_spin;
#endif
};

struct Machine {
    double mass, front, height, width, spring;
    double damping[2];
    double gap, wings, bias, floor, shift, sensitivity, drag, mu, rough, engine, motor, deploy;
};

struct Wheel {
    double z, dz, omega, angle, sx, sy, disc, flat, flat_x, flat_y, flat_x2, flat_y2, grain, blister;
};

struct Knot {
    double p[3], v[3], w[3], q[4], s, left;
};

struct Impact {
    double a, b, time, closing, impulse, part_a, part_b;
    double normal[3], point[3];
};

struct Body {
    double p[3], v[3], w[3], q[4];
    Wheel wheel[4];
    double steer, s, left, speed, side, yaw, rate, ready;
    double trail[24][5];
    double head, samples;
    double damage[6];
};

struct Input {
    double active, s, left, speed, side, yaw, rate, steer, heave, pitch, roll;
    double pedal, request, draft, relief, damage, straight, attack, boost, vsc;
    double derate, energy, allowance, recharge, gear, shift, hold, from_rpm;
    double grip[4];
    double entry, depth, inner, pit_side, pit_speed, refined, rolling_cleanup, front_conduction, kind, optimum;
    double skin[4], core[4], life[4];
    double dirty_l, dirty_r, dirty_rear, lap, front_loss, rear_loss, until, reverse_floor, blue_mask;
};

struct Output {
    double load[4], mean_load[4], limit[4], travel[4], slip[4], work[4], ratio[4], alpha[4], fx[4], fy[4], gap[4], hub[4];
    double path[4][3];
    double pitch, roll, heave, vertical, front, rear, lateral, fy_front, fy_rear;
    double brake, drive, mean_fy_front, mean_fy_rear, drag, resistance, scrub, electric, regen, power, motor, heat, shifted, throttle, pressure;
    double off, outside, kerb, impact, slide, bottom, lifted, travel_m, rollover;
    double toe[4], camber[4], dx[4], dy[4], shock[4], transfer[4], brake_j[4], exchange[4], wear[4], water[4], aquaplane[4], disc_transfer[4];
    Knot path3d[5];
    double terminal, wall_part, wall_impulse, wall_time, damage;
    double wall_point[3], check_pairs, detached[6], released[6][3];
};

// ============================================================================
// 4. Pre-Interned Python String Keys (Zero allocation on hot dict lookups)
// ============================================================================
struct Keys {
    PyObject *s, *left, *v, *finish, *splits, *slides, *boost, *passed, *misses;
    PyObject *temperature, *energy_kj, *power_kw, *derate, *wear, *penalty_s;
    PyObject *width, *length, *flag, *strikes, *reason, *race_flag, *vsc_delta;
    PyObject *vsc_reference, *blue_for, *limits_count, *wheel_load, *stroke_mm;
    PyObject *slip, *aero_damage, *slip_front, *slip_rear, *yaw, *yaw_rate, *steer;
    PyObject *fy_front, *fy_rear, *aero_front, *aero_rear, *lateral_v, *ax, *ay;
    PyObject *travel, *straight, *attack_ticks, *deployment_kw, *regen_kw, *overtake;
    PyObject *shift_from_rpm, *gear, *shift_ms, *hold_ms, *rpm, *vertical_v;
    PyObject *wheel_speed, *slip_ratio, *slip_angle, *heave, *pitch, *roll;
    PyObject *finish_adjustment_s, *completed, *lap, *last_lap, *best_lap, *lap_start;
    PyObject *stops, *lane, *compound, *age, *used, *classified, *wet_distance;
    PyObject *ghost, *lap_type, *attempts_left, *flying_us, *invalid, *release_turn;
    PyObject *wheel_grip, *line_target, *allowance_kj, *recharge_left_kj;
    // Pit dict keys
    PyObject *phase, *request, *wait, *serving, *repair, *purpose, *penalty_id;
    PyObject *denial, *line, *guide_s, *release, *type, *status, *id, *crossings_remaining;
    // Order dict keys
    PyObject *pedal, *ers, *pit, *reverse, *q;
    // Tyre attr names
    PyObject *name, *distance, *life, *skin, *core, *damage, *grip, *kind, *opt, *km, *tau;
    PyObject *peak, *slick_peak, *overrun, *brake, *drive, *corner;
    // Pose / Control / Game attr names
    PyObject *x, *axle, *edge;
    // String constants
    PyObject *TRACK, *GREEN, *BLACK, *RETIRED, *COMMITTED, *EXIT_LANE, *MERGING, *NORMAL;
    PyObject *PENDING, *SERVING, *TIME, *CLEARED, *RACING, *REQUESTED;
    // Reasons / trace keys
    PyObject *reasons, *throttle, *wall_slip, *outside_free, *impact_mps;
    PyObject *r_slip, *r_kerb, *r_off, *r_wall, *r_edge, *r_impact, *r_bottom, *r_lifted, *r_contact, *r_wheel_loss, *r_rollover, *r_track_limits;
    PyObject *r_grip, *r_driver, *k_shift, *k_controller, *k_DRIVER, *k_target_left;
    PyObject *r_gate, *r_pit, *r_guard, *r_lateral;
    PyObject *k_brake_n, *k_drag_n, *k_draft, *k_relief, *k_resist, *k_scrub, *k_floor_n, *k_dirty_air, *k_unloaded_samples;
    PyObject *motor_kw, *thermal_kw, *electric_kj, *regen_kj, *brake_bar, *drag_kn, *roll_kn, *scrub_kw;
    PyObject *tyre_slip, *tyre_load;
    // Keys retained once for racing-space and penalty observations.
    PyObject *key_alongside, *key_apex_m, *key_at, *key_braking;
    PyObject *key_clearance_m, *key_closing_mps, *key_defense_used, *key_evading;
    PyObject *key_first, *key_first_other, *key_gap, *key_give_room_mask;
    PyObject *key_lead_m, *key_left_mask, *key_limit_m, *key_max_left;
    PyObject *key_min_left, *key_origin_m, *key_other_shift_m, *key_overlap_m;
    PyObject *key_pit_brake, *key_priority, *key_priority_mask, *key_protected_mask;
    PyObject *key_rear_m, *key_required_m, *key_right_mask, *key_risk_mask;
    PyObject *key_room_m, *key_samples, *key_shift_m, *key_slip_samples;
    PyObject *key_start, *key_traction_recovery;
    bool ready = false;

    void init() {
        if (ready) return;
        auto I = [](const char* str) -> PyObject* { return PyUnicode_InternFromString(str); };
        key_alongside = I("alongside"); key_apex_m = I("apex_m"); key_at = I("at");
        key_braking = I("braking"); key_clearance_m = I("clearance_m"); key_closing_mps = I("closing_mps");
        key_defense_used = I("defense_used"); key_evading = I("evading"); key_first = I("first");
        key_first_other = I("first_other"); key_gap = I("gap"); key_give_room_mask = I("give_room_mask");
        key_lead_m = I("lead_m"); key_left_mask = I("left_mask"); key_limit_m = I("limit_m");
        key_max_left = I("max_left"); key_min_left = I("min_left"); key_origin_m = I("origin_m");
        key_other_shift_m = I("other_shift_m"); key_overlap_m = I("overlap_m"); key_pit_brake = I("pit_brake");
        key_priority = I("priority"); key_priority_mask = I("priority_mask"); key_protected_mask = I("protected_mask");
        key_rear_m = I("rear_m"); key_required_m = I("required_m"); key_right_mask = I("right_mask");
        key_risk_mask = I("risk_mask"); key_room_m = I("room_m"); key_samples = I("samples");
        key_shift_m = I("shift_m"); key_slip_samples = I("slip_samples"); key_start = I("start");
        key_traction_recovery = I("traction_recovery");
        s = I("s"); left = I("left"); v = I("v"); finish = I("finish"); splits = I("splits");
        slides = I("slides"); boost = I("boost"); passed = I("passed"); misses = I("misses");
        temperature = I("temperature"); energy_kj = I("energy_kj"); power_kw = I("power_kw");
        derate = I("derate"); wear = I("wear"); penalty_s = I("penalty_s");
        width = I("width"); length = I("length"); flag = I("flag"); strikes = I("strikes");
        reason = I("reason"); race_flag = I("race_flag"); vsc_delta = I("vsc_delta");
        vsc_reference = I("vsc_reference"); blue_for = I("blue_for"); limits_count = I("limits_count");
        wheel_load = I("wheel_load"); stroke_mm = I("stroke_mm"); slip = I("slip");
        aero_damage = I("aero_damage"); slip_front = I("slip_front"); slip_rear = I("slip_rear");
        yaw = I("yaw"); yaw_rate = I("yaw_rate"); steer = I("steer");
        fy_front = I("fy_front"); fy_rear = I("fy_rear"); aero_front = I("aero_front"); aero_rear = I("aero_rear");
        lateral_v = I("lateral_v"); ax = I("ax"); ay = I("ay"); travel = I("travel");
        straight = I("straight"); attack_ticks = I("attack_ticks");
        deployment_kw = I("deployment_kw"); regen_kw = I("regen_kw"); overtake = I("overtake");
        shift_from_rpm = I("shift_from_rpm"); gear = I("gear"); shift_ms = I("shift_ms");
        hold_ms = I("hold_ms"); rpm = I("rpm"); vertical_v = I("vertical_v");
        wheel_speed = I("wheel_speed"); slip_ratio = I("slip_ratio"); slip_angle = I("slip_angle");
        heave = I("heave"); pitch = I("pitch"); roll = I("roll");
        finish_adjustment_s = I("finish_adjustment_s"); completed = I("completed");
        lap = I("lap"); last_lap = I("last_lap"); best_lap = I("best_lap"); lap_start = I("lap_start");
        stops = I("stops"); lane = I("lane"); compound = I("compound"); age = I("age");
        used = I("used"); classified = I("classified"); wet_distance = I("wet_distance");
        ghost = I("ghost"); lap_type = I("lap_type"); attempts_left = I("attempts_left");
        flying_us = I("flying_us"); invalid = I("invalid"); release_turn = I("release_turn");
        wheel_grip = I("wheel_grip"); line_target = I("line_target");
        allowance_kj = I("allowance_kj"); recharge_left_kj = I("recharge_left_kj");
        phase = I("phase"); request = I("request"); wait = I("wait"); serving = I("serving");
        repair = I("repair"); purpose = I("purpose"); penalty_id = I("penalty_id");
        denial = I("denial"); line = I("line"); guide_s = I("guide_s"); release = I("release");
        type = I("type"); status = I("status"); id = I("id"); crossings_remaining = I("crossings_remaining");
        pedal = I("pedal"); ers = I("ers"); pit = I("pit"); reverse = I("reverse"); q = I("q");
        name = I("name"); distance = I("distance"); life = I("life"); skin = I("skin");
        core = I("core"); damage = I("damage"); grip = I("grip"); kind = I("kind");
        opt = I("opt"); km = I("km"); tau = I("tau"); peak = I("peak"); slick_peak = I("slick_peak");
        overrun = I("overrun"); brake = I("brake"); drive = I("drive"); corner = I("corner");
        x = I("x"); axle = I("axle"); edge = I("edge");
        TRACK = I("TRACK"); GREEN = I("GREEN"); BLACK = I("BLACK"); RETIRED = I("RETIRED");
        COMMITTED = I("COMMITTED"); EXIT_LANE = I("EXIT_LANE"); MERGING = I("MERGING"); NORMAL = I("NORMAL");
        PENDING = I("PENDING"); SERVING = I("SERVING"); TIME = I("TIME");
        CLEARED = I("CLEARED"); RACING = I("RACING"); REQUESTED = I("REQUESTED");
        reasons = I("reasons"); throttle = I("throttle"); wall_slip = I("wall_slip");
        outside_free = I("outside_free"); impact_mps = I("impact_mps");
        r_slip = I("slip"); r_kerb = I("kerb"); r_off = I("off"); r_wall = I("wall");
        r_edge = I("edge"); r_impact = I("impact"); r_bottom = I("bottom"); r_lifted = I("lifted");
        r_contact = I("contact"); r_wheel_loss = I("wheel_loss"); r_rollover = I("rollover");
        r_track_limits = I("track_limits");
        r_grip = I("grip"); r_driver = I("driver"); k_shift = I("shift");
        r_gate = I("gate"); r_pit = I("pit"); r_guard = I("guard"); r_lateral = I("lateral");
        k_controller = I("controller"); k_DRIVER = I("DRIVER"); k_target_left = I("target_left");
        k_brake_n = I("brake_n"); k_drag_n = I("drag_n"); k_draft = I("draft");
        k_relief = I("relief"); k_resist = I("resist"); k_scrub = I("scrub");
        k_floor_n = I("floor_n"); k_dirty_air = I("dirty_air"); k_unloaded_samples = I("unloaded_samples");
        motor_kw = I("motor_kw"); thermal_kw = I("thermal_kw"); electric_kj = I("electric_kj");
        regen_kj = I("regen_kj"); brake_bar = I("brake_bar"); drag_kn = I("drag_kn");
        roll_kn = I("roll_kn"); scrub_kw = I("scrub_kw"); tyre_slip = I("tyre_slip"); tyre_load = I("tyre_load");
        ready = true;
    }
};

inline Keys K;

inline double dict_dbl(PyObject* d, PyObject* key, double def = 0.0) {
    PyObject* v = PyDict_GetItem(d, key);
    if (!v || v == Py_None) return def;
    if (PyFloat_CheckExact(v)) return PyFloat_AS_DOUBLE(v);
    if (PyLong_CheckExact(v)) return double(PyLong_AsLongLong(v));
    return PyFloat_AsDouble(v);
}

inline int64_t dict_int(PyObject* d, PyObject* key, int64_t def = 0) {
    PyObject* v = PyDict_GetItem(d, key);
    if (!v || v == Py_None) return def;
    if (PyLong_CheckExact(v)) return PyLong_AsLongLong(v);
    if (PyFloat_CheckExact(v)) return int64_t(PyFloat_AS_DOUBLE(v));
    return def;
}

inline bool dict_bool(PyObject* d, PyObject* key, bool def = false) {
    PyObject* v = PyDict_GetItem(d, key);
    if (!v) return def;
    return PyObject_IsTrue(v) > 0;
}

inline bool str_eq(PyObject* obj, PyObject* target, const char* cstr) {
    if (!obj || !PyUnicode_CheckExact(obj)) return false;
    if (obj == target) return true;
    return PyUnicode_CompareWithASCIIString(obj, cstr) == 0;
}

inline bool car_running(PyObject* c) {
    PyObject* fin = PyDict_GetItem(c, K.finish);
    if (fin && fin != Py_None) return false;
    PyObject* fl = PyDict_GetItem(c, K.flag);
    if (!fl || fl == Py_None) return true;
    return !str_eq(fl, K.BLACK, "BLACK") && !str_eq(fl, K.RETIRED, "RETIRED");
}

inline bool car_on_track(PyObject* c) {
    if (!car_running(c)) return false;
    PyObject* ln = PyDict_GetItem(c, K.lane);
    if (ln && !str_eq(ln, K.TRACK, "TRACK")) return false;
    PyObject* gh = PyDict_GetItem(c, K.ghost);
    if (gh && PyObject_IsTrue(gh) > 0) return false;
    return true;
}

} // namespace turbo
