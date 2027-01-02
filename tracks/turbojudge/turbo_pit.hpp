// TurboJudge: pit-lane integration and weather.Film.update.
#pragma once

#include "turbo_stewards.hpp"

namespace turbo {

// Steering clamp matching steering.py L18-20 (preserves exact tie order including signed zero)
inline double steer_clamp(double x, double lo, double hi) {
    double bounded = (x < hi) ? x : hi;
    return (bounded > lo) ? bounded : lo;
}

// Machine params needed for pit-lane physics.integrate (extracted once per seat at bind_pit)
struct PitMachineC {
    bool present = false;
    bool legacy = false;
    double mass = 800.0;
    double engine_kw = 620.0;
    double motor = 100.0;
    double deploy = 1.0;
    double draw = 100.0;
    double drag = 1.4;
    double wings = 1.2;
    double floor = 1.2;
    double aero_bias = 0.0;
    double floor_shift = 0.0;
    double sensitivity = 1.0;
    double gap = 40.0;
    double bump_loss = 0.0;
    double spring = 0.0;
    double damper = 0.0;
    double balance = 0.0;
    double cool = 0.0;
    double front = 0.48;
    double a = 3.4 * 0.52;
    double b = 3.4 * 0.48;
    double cg_height = 0.29;
    double susp_k = 3000.0 * 65.0;
    double sprung[4]{};
    double susp_d[4]{};
};

struct PitTrackC {
    std::vector<double> rows_k;
    std::vector<double> rows_grade;
    std::vector<double> bumps;
    PitMachineC mach[MAX_CARS]{};
    bool has_machines = false;
    bool aero_energy = false;
    bool ready = false;
};

// Exact C++17 port of weather.Film.update(second) modifying rules.water[64][3] in-place
inline bool film_update_c(TurboSession& S, int second,
                          int f_start, int f_end, double f_centre, double f_width,
                          double f_intensity, double f_drift, double f_wind,
                          PyObject* drain_list, PyObject* removed_list,
                          int& wet_seconds, bool& declared) {
    if (f_end == 0) return true;
    auto unit = [](double x) { return std::min(1.0, std::max(0.0, x)); };
    const double span = double(f_end - f_start);
    const bool in_rain = (second >= f_start && second < f_end);
    double t = 0.0, centre = 0.0, width = 0.0, denom_w = 1.0, pulse = 0.0, ramp = 0.0;
    if (in_rain) {
        t = double(second - f_start) / span;
        centre = f_centre + f_drift * t;
        width = f_width * (0.72 + 0.28 * std::min({1.0, 5.0 * t, 6.0 * (1.0 - t)}));
        denom_w = std::min(0.11, width * 0.25);
        pulse = 0.8 + 0.2 * std::fabs(1.0 - py_mod(t * 6.0, 2.0));
        ramp = std::min({1.0, double(second - f_start) / 28.0, double(f_end - second) / 25.0});
    }

    int wet = 0;
    for (int i = 0; i < 64; ++i) {
        double rain = 0.0;
        if (in_rain) {
            const double dist = std::fabs(py_mod(double(i) / 64.0 - centre + 0.5, 1.0) - 0.5);
            const double edge = unit((0.5 * width - dist) / denom_w);
            rain = f_intensity * pulse * edge * ramp;
        }
        PyObject* drow = PyList_GET_ITEM(drain_list, i);
        double* row = S.rules_rw_ptr->water[i];
        double rsum = 0.0;
        for (int j = 0; j < 3; ++j) {
            const double w = row[j];
            const double dr = PyFloat_AS_DOUBLE(PyList_GET_ITEM(drow, j));
            const int64_t rem = PyLong_AsLongLong(PyList_GET_ITEM(removed_list, 3 * i + j));
            const double add = 0.013 * rain * (1.0 - 0.36 * w) * (1.0 + double(j - 1) * f_wind);
            const double drain = dr * (0.00115 + 0.002 * w + 0.003 * w * w) * (1.0 - 0.7 * rain);
            const double disp = std::min(0.045, double(rem) * 1.e-6) * w;
            const double nw = unit(w + add - drain - disp);
            row[j] = nw;
            rsum += nw;
        }
        if (rsum / 3.0 >= 0.28) ++wet;
    }
    // Zero removed[:]
    PyObject* zero = PyLong_FromLong(0);
    for (int k = 0; k < 192; ++k) {
        Py_INCREF(zero);
        PyObject* old = PyList_GET_ITEM(removed_list, k);
        PyList_SET_ITEM(removed_list, k, zero);
        Py_DECREF(old);
    }
    Py_DECREF(zero);

    wet_seconds = (wet >= 16) ? (wet_seconds + 1) : 0;
    if (wet_seconds >= 20) declared = true;
    return true;
}

// Exact C++17 port of physics.integrate(..., draft=0, boost=False, dt=0.1, trace, route=pit_route)
// Returns (Motion, TyreWork, route_peak) with 0-ULP parity against Python
inline PyObject* pit_integrate_c(
    const TurboSession& S, const PitTrackC& PT, int seat, int turn, double dt,
    PyObject* c_dict, double cmd_v, double cmd_left, bool rc_vsc,
    PyObject* tyre_obj, PyObject* susp_obj, PyObject* trace_dict,
    double rt_start, double rt_end, double rt_origin, double rt_length,
    bool rt_has_tangent, double rt_tangent, double rt_peak_init,
    PyObject* cls_Motion, PyObject* cls_TyreWork)
{
    constexpr double WHEELBASE = 3.4;
    constexpr double TRACK = 1.62;
    constexpr double INERTIA = 1.48 * 1.48;
    constexpr double LONGITUDINAL_WEIGHT = 0.35;
    constexpr double CAPACITY = 800.0;
    constexpr double FRONT = 0.48;
    constexpr double SETTLE = 14.0;
    constexpr double SHIFT_RPM = 12000.0;
    constexpr double IDLE = 3800.0;
    constexpr double SHIFT_MS = 175.0;

    const PitMachineC& M = PT.mach[seat];
    const double mass = M.mass;
    const double target = cmd_v;
    double offset = cmd_left;
    double v = dict_dbl(c_dict, K.v);
    double left = dict_dbl(c_dict, K.left);
    double side = dict_dbl(c_dict, K.lateral_v);
    const double c_s0 = dict_dbl(c_dict, K.s);
    const double c_aero_dmg = dict_dbl(c_dict, K.aero_damage);
    const bool c_straight = dict_bool(c_dict, K.straight);
    const int64_t c_atk = dict_int(c_dict, K.attack_ticks);
    double c_slip = dict_dbl(c_dict, K.slip);
    double c_energy = dict_dbl(c_dict, K.energy_kj);
    double c_yaw = dict_dbl(c_dict, K.yaw);
    double c_yaw_rate = dict_dbl(c_dict, K.yaw_rate);
    double c_steer = dict_dbl(c_dict, K.steer);
    double c_fy_front = dict_dbl(c_dict, K.fy_front);
    double c_fy_rear = dict_dbl(c_dict, K.fy_rear);
    double c_aero_front = dict_dbl(c_dict, K.aero_front);
    double c_aero_rear = dict_dbl(c_dict, K.aero_rear);
    double c_slip_front = dict_dbl(c_dict, K.slip_front);
    double c_slip_rear = dict_dbl(c_dict, K.slip_rear);
    const bool has_wall_slip = (PyDict_GetItem(c_dict, K.wall_slip) != nullptr);
    double c_wall_slip = has_wall_slip ? dict_dbl(c_dict, K.wall_slip) : 0.0;
    const bool has_allow = (PyDict_GetItem(c_dict, K.allowance_kj) != nullptr);
    double c_allow = has_allow ? dict_dbl(c_dict, K.allowance_kj) : 0.0;
    const bool has_rech = (PyDict_GetItem(c_dict, K.recharge_left_kj) != nullptr);
    double c_rech = has_rech ? dict_dbl(c_dict, K.recharge_left_kj) : 0.0;
    const bool has_gears = (PyDict_GetItem(c_dict, K.gear) != nullptr);
    const bool smooth_gear = (PyDict_GetItem(c_dict, K.shift_from_rpm) != nullptr);
    int64_t c_gear = has_gears ? dict_int(c_dict, K.gear, 1) : 1;
    double c_shift_ms = has_gears ? dict_dbl(c_dict, K.shift_ms) : 0.0;
    double c_hold_ms = has_gears ? dict_dbl(c_dict, K.hold_ms) : 0.0;
    double c_from_rpm = smooth_gear ? dict_dbl(c_dict, K.shift_from_rpm) : 0.0;
    const bool dynamic_steer = (PyDict_GetItem(c_dict, K.wheel_load) != nullptr);

    if (has_gears && turn == 0 && c_gear == 1 && v >= S.gearbox_speeds[0]) {
        int add = 0;
        for (int g_i = 0; g_i < 7; ++g_i) if (v >= S.gearbox_speeds[g_i]) ++add;
        c_gear = 1 + add;
    }

    // Read tyre grip, brake, drive
    PyObject* tg = PyObject_GetAttr(tyre_obj, K.grip);
    PyObject* tb = PyObject_GetAttr(tyre_obj, K.brake);
    PyObject* td = PyObject_GetAttr(tyre_obj, K.drive);
    double tyre_grip[4];
    for (int j = 0; j < 4; ++j) tyre_grip[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(tg, j));
    const double tyre_brake = PyFloat_AS_DOUBLE(tb);
    const double tyre_drive = PyFloat_AS_DOUBLE(td);
    Py_DECREF(tg); Py_DECREF(tb); Py_DECREF(td);

    // Read suspension state z[4], dz[4], drive
    PyObject* o_sz = PyObject_GetAttrString(susp_obj, "z");
    PyObject* o_sdz = PyObject_GetAttrString(susp_obj, "dz");
    PyObject* o_sdrv = PyObject_GetAttrString(susp_obj, "drive");
    double sz[4], sdz[4];
    for (int j = 0; j < 4; ++j) {
        sz[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(o_sz, j));
        sdz[j] = PyFloat_AS_DOUBLE(PyList_GET_ITEM(o_sdz, j));
    }
    double s_drive = PyFloat_AS_DOUBLE(o_sdrv);
    Py_DECREF(o_sdrv);

    const double base_kw = M.present ? M.engine_kw : 620.0;
    const double normal_motor = M.present ? (M.motor * M.deploy) : 100.0;
    const double derate = clamp_d((dict_dbl(c_dict, K.temperature, 80.0) - 108.0) * 0.018, 0.0, 0.45);
    const bool neutral = S.balanced && rc_vsc;
    const double regen_cap = 125.0;  // pit route, off the racing surface
    const double h = dt / 4.0;
    const double step_ms = double(int64_t(decimal_round(h * 1000.0, 0)));
    const double spacing = S.ds;
    const int count = S.n_rows;

    double heat_work = 0.0, dist = 0.0, work = 0.0, electric = 0.0, recovery = 0.0, ay = 0.0;
    double gas = 0.0, pressure = 0.0, drag_loss = 0.0, scrub_loss = 0.0;
    double lateral_work = 0.0, braking_work = 0.0, drive_work = 0.0, slide_f = 0.0, slide_r = 0.0;
    double loads_acc[4] = {0.0, 0.0, 0.0, 0.0};
    double last_loads[4] = {0.0, 0.0, 0.0, 0.0};
    double last_limits[4] = {0.0, 0.0, 0.0, 0.0};
    double last_drag = 0.0;
    double rt_peak = rt_peak_init;
    bool slide = false;
    bool shifted_flag = false;
    bool reason_grip = false, reason_slip = false, reason_trac_rec = false;

    auto shaft_rpm_fn = [&](double spd, double rem) -> double {
        double tgt = std::max(IDLE, SHIFT_RPM * spd / S.gearbox_speeds[c_gear - 1]);
        if (rem == 0.0) return tgt;
        double t = rem / SHIFT_MS;
        return tgt + (c_from_rpm - tgt) * t * t * (3.0 - 2.0 * t);
    };

    for (int step = 0; step < 4; ++step) {
        const double s = c_s0 + dist;
        const double sample = s / spacing;
        const int p = S.track_index(s);
        const int p_nxt = (p + 1 == count) ? 0 : (p + 1);
        const double frac = py_mod(sample, 1.0);
        const double k = PT.rows_k[p] + frac * (PT.rows_k[p_nxt] - PT.rows_k[p]);
        const double ratio = clamp_d(1.0 - left * k, 0.8, 1.2);
        const double bump = M.present ? PT.bumps[p] : 0.0;

        // aero(c, machine, v, bump, draft=0, relief=0, wake=updated)
        double raw_drag, raw_down, front_ld;
        if (M.present) {
            const double q = 0.6 * v * v;
            raw_drag = q * M.drag;
            const double movement = bump * (6.0 + M.bump_loss - 2.0 * M.spring - 1.5 * M.damper);
            double loss_a;
            if (M.legacy) {
                loss_a = (std::fabs(M.gap - 37.0) + movement) * M.sensitivity / 45.0;
            } else {
                const double comp = 0.6 * v * v * (M.wings + M.floor) / (780.0 + 360.0 * M.spring);
                const double clr = M.gap - comp - movement;
                const double opt_c = 24.0 + 5.0 * M.sensitivity;
                loss_a = (clr - opt_c) * M.sensitivity / ((clr < opt_c) ? 13.0 : 24.0);
            }
            const double area_a = M.wings + M.floor / (1.0 + py_pow(loss_a, 2.0));
            raw_down = q * area_a;
            const double fl_ld = raw_down - q * M.wings;
            front_ld = std::max(0.0, std::min(raw_down, FRONT * raw_down + q * M.aero_bias - M.floor_shift * fl_ld));
        } else {
            raw_drag = 0.84 * v * v;
            raw_down = 1.44 * v * v;
            front_ld = FRONT * raw_down;
        }
        const double dmg_loss = 0.65 * c_aero_dmg;
        const double aero_scale = (1.0 - dmg_loss) * (c_straight ? 0.70 : 1.0);
        c_aero_front = front_ld * aero_scale;
        c_aero_rear = raw_down * aero_scale - c_aero_front;
        const double drag = raw_drag * (1.0 + dmg_loss) * (c_straight ? 0.78 : 1.0);
        const double down = raw_down * aero_scale;
        last_drag = drag;

        const double resist = (drag + 120.0) / mass + 9.81 * PT.rows_grade[p];
        const double mu = M.present
            ? (2.08 * (1.0 - 0.035 * py_pow(M.spring, 2.0) - 0.025 * py_pow(M.damper, 2.0)
                       - 0.09 * bump * (1.0 + 0.65 * M.spring + 0.3 * M.damper) - 0.035 * M.balance))
            : 2.0;

        // suspension.step(c, h, mu, tyre.grip, road=(0,0,0,0))
        double front_ax, rear_ax;
        {
            const double mh = mass * M.cg_height;
            const double pitch_f = s_drive * mass * M.cg_height / WHEELBASE;
            const double roll_f = c_fy_front * mh / TRACK;
            const double roll_r = c_fy_rear * mh / TRACK;
            const double f_t = (c_aero_front - pitch_f) * 0.5;
            const double r_t = (c_aero_rear + pitch_f) * 0.5;
            const double tgts[4] = {f_t - roll_f, f_t + roll_f, r_t - roll_r, r_t + roll_r};
            for (int j = 0; j < 4; ++j) {
                const double mj = M.sprung[j];
                const double kj = M.susp_k, dj = M.susp_d[j];
                const double vv = (mj * sdz[j] + h * (tgts[j] - kj * sz[j])) / (mj + h * (dj + h * kj));
                sdz[j] = vv;
                sz[j] += h * vv;
                last_loads[j] = std::max(0.0, 9.81 * mj + kj * sz[j] + dj * vv);
            }
            const double total_n = 9.81 * mass + c_aero_front + c_aero_rear;
            const double sc_l = total_n / py_sum4(last_loads);
            for (int j = 0; j < 4; ++j) {
                last_loads[j] *= sc_l;
                const double sens = 1.0 - 0.105 * (last_loads[j] * 4.0 / total_n - 1.0);
                last_limits[j] = mu * tyre_grip[j] * last_loads[j] * sens;
                loads_acc[j] += last_loads[j] / 4.0;
            }
            front_ax = std::max(0.001, (last_limits[0] + last_limits[1]) / mass);
            rear_ax = std::max(0.001, (last_limits[2] + last_limits[3]) / mass);
        }

        const double braking_cap = std::min(46.0, mu * (9.81 + down / mass)) * tyre_brake;
        const double requested = (target - v) / (double(4 - step) * h);
        double engine_kw = base_kw;
        if (has_gears) {
            const bool is_brk = (requested + resist < 0.0);
            int64_t g_cur = c_gear;
            if (v < 2.0) {
                c_gear = 1; c_shift_ms = 0.0; c_hold_ms = 0.0; g_cur = 1;
            } else if (c_hold_ms == 0.0) {
                const double down_r = smooth_gear ? (is_brk ? 0.74 : 0.80) : 0.91;
                if (g_cur < 8 && v >= S.gearbox_speeds[g_cur - 1] && !(smooth_gear && is_brk)) ++g_cur;
                else if (g_cur > 1 && v < down_r * S.gearbox_speeds[g_cur - 2]) --g_cur;
                if (g_cur != c_gear) {
                    if (smooth_gear) c_from_rpm = double(int64_t(decimal_round(shaft_rpm_fn(v, 0.0), 0)));
                    c_gear = g_cur;
                    c_shift_ms = smooth_gear ? SHIFT_MS : 100.0;
                    c_hold_ms = 200.0;
                }
            }
            double coupling = 1.0, fraction = 0.0;
            if (smooth_gear) {
                const double rem = (c_shift_ms != 0.0) ? std::max(0.0, c_shift_ms - 0.5 * step_ms) : 0.0;
                fraction = shaft_rpm_fn(v, rem) / SHIFT_RPM;
                if (rem != 0.0) {
                    const double phase = (SHIFT_MS - rem) / SHIFT_MS;
                    const double tt = std::min(phase / 0.35, (1.0 - phase) / 0.65);
                    coupling = 1.0 - 0.8 * tt * tt * (3.0 - 2.0 * tt);
                }
            } else {
                fraction = v / S.gearbox_speeds[g_cur - 1];
                if (c_shift_ms != 0.0) coupling = 0.30;
            }
            const double pwr = std::min({1.0, 0.72 + 0.32 * fraction, std::max(0.0, 1.0 - 5.0 * std::max(0.0, fraction - 1.0))});
            if (c_shift_ms != 0.0) c_shift_ms = std::max(0.0, c_shift_ms - step_ms);
            if (c_hold_ms != 0.0) c_hold_ms = std::max(0.0, c_hold_ms - step_ms);
            engine_kw *= pwr * coupling;
            if (coupling < 1.0) shifted_flag = true;
        }

        // power_limit(v, mass, down, engine_kw, deployment=0, derate, tyre)
        const double kw = engine_kw * (1.0 - derate);
        const double traction = (0.89 + kw / 1800.0) * (9.81 + 0.42 * down / mass);
        double thrust = std::min(kw * 1000.0 / (mass * std::max(35.0, v)), traction * tyre_drive);
        thrust = std::min(rear_ax, thrust * (1.0 - 0.72 * c_slip));

        const double demand = (target != 0.0) ? (requested + resist) : std::min(0.0, requested + resist);
        const double stop_lim = std::max(0.0, v / h - resist);
        double longitudinal = clamp_d(demand, -std::min({braking_cap, stop_lim, front_ax + rear_ax}), thrust);
        if (S.progressive_grip && longitudinal > 0.0) {
            const double reserve = std::sqrt(std::max(0.0, rear_ax * rear_ax - py_pow(c_fy_rear, 2.0)));
            if (reserve < longitudinal) {
                reason_grip = true;
                longitudinal = reserve;
            }
        }

        const double look = (s + 0.105 * v) / spacing;
        int j_lk = int(std::floor(look)) % count;
        if (j_lk < 0) j_lk += count;
        const int j_nxt = (j_lk + 1 == count) ? 0 : (j_lk + 1);
        const double ahead = PT.rows_k[j_lk] + py_mod(look, 1.0) * (PT.rows_k[j_nxt] - PT.rows_k[j_lk]);

        // route.sample(s, v, ratio)
        double goal, guid_vel, guid_acc;
        {
            const double u = (s - rt_origin) / rt_length;
            const double tt = clamp_d(u, 0.0, 1.0);
            double dd = rt_end - rt_start;
            double line_r, slope_r, bend_r;
            if (rt_has_tangent) {
                dd += rt_tangent * (s - rt_origin - rt_length - SETTLE);
                const double wgt = py_pow(tt, 3.0) * (10.0 - 15.0 * tt + 6.0 * tt * tt);
                const double rate = 30.0 * tt * tt * py_pow(1.0 - tt, 2.0) / rt_length;
                line_r = rt_start + dd * wgt;
                slope_r = dd * rate + rt_tangent * wgt;
                bend_r = dd * 60.0 * tt * (1.0 - tt) * (1.0 - 2.0 * tt) / py_pow(rt_length, 2.0) + 2.0 * rt_tangent * rate;
            } else {
                line_r = rt_start + dd * tt * tt * (3.0 - 2.0 * tt);
                slope_r = dd * 6.0 * tt * (1.0 - tt) / rt_length;
                bend_r = (u >= 0.0 && u < 1.0) ? (dd * 6.0 * (1.0 - 2.0 * tt) / py_pow(rt_length, 2.0)) : 0.0;
            }
            const double nrm = py_hypot(ratio, slope_r);
            goal = line_r;
            guid_vel = v * slope_r / nrm;
            guid_acc = v * v * ratio * bend_r / py_pow(nrm, 3.0);
        }
        offset = goal;

        // steering.turn(..., combined=True, longitudinal=longitudinal, guidance=(guid_vel, guid_acc), limit_gain=False, direct_steer=None)
        double side1, lateral, sf_t, sr_t, loss_t;
        if (v < 0.1) {
            c_yaw = 0.0; c_yaw_rate = 0.0; c_steer = 0.0; c_fy_front = 0.0; c_fy_rear = 0.0;
            c_slip_front = 0.0; c_slip_rear = 0.0;
            side1 = 0.0; lateral = 0.0; sf_t = 1.0; sr_t = 1.0; loss_t = 0.0;
        } else {
            const double share = M.front, ga = M.a, gb = M.b;
            const double err = goal - left;
            const double curv_r = k / ratio;
            const double ahead_r = ahead / ratio;
            const double speed_s = std::max(2.0, v);
            double course = py_asin(steer_clamp(side / v, -1.0, 1.0));
            const double beta = course - c_yaw;

            const double lim_lat = std::min(front_ax / share, rear_ax / (1.0 - share));
            const double resp = std::min(0.24 * v, 6.1 - 0.014 * v);
            const double effect = c_fy_front + c_fy_rear - v * v * curv_r;
            const double predicted = side + 0.095 * effect;
            const double cap_lat = std::min(0.95 * lim_lat, 21.0);
            const double gain = dynamic_steer ? (5.0 + 2.0 * steer_clamp((std::fabs(err) - 1.5) / 1.0, 0.0, 1.0)) : 8.0;
            const double desired = steer_clamp(guid_vel + 2.7 * err, -0.65 * v, 0.65 * v) + guid_acc / gain;
            const double req_lat = cap_lat * py_tanh((desired - predicted) * gain / cap_lat);
            const double dem_lat = steer_clamp(v * v * ahead_r + req_lat, -lim_lat, lim_lat);
            const double rate_d = dem_lat / speed_s;
            double wheel_d = py_atan(WHEELBASE * rate_d / speed_s) + dem_lat * (share / front_ax - (1.0 - share) / rear_ax) / 15.0;
            const double tgt_beta = gb * rate_d / speed_s - dem_lat * (1.0 - share) / rear_ax / 15.0;
            if (dynamic_steer) {
                const double se = beta - tgt_beta;
                const double rec = steer_clamp((std::fabs(se) - 0.025) * 14.0, 0.0, 1.0);
                wheel_d += (0.065 + 0.08 * rec) * (rate_d - c_yaw_rate) + (0.24 + 0.76 * rec) * se;
            } else {
                wheel_d += 0.105 * (rate_d - c_yaw_rate) + 0.46 * (beta - tgt_beta);
            }
            const double angle = steer_clamp(wheel_d, -0.55, 0.55);
            c_steer += steer_clamp((angle - c_steer) * h / (0.034 + h), -1.7 * h, 1.7 * h);

            // steering.tyres(c, v, beta, front_ax, rear_ax, h, longitudinal, geometry)
            const double relax = v * h / (1.45 + v * h);
            const double cf = relax * front_ax * 15.0;
            const double cr = relax * rear_ax * 15.0;
            const double rr_yaw = c_yaw_rate;
            const double ft = h - ga / v;
            const double gt = h + gb / v;
            const double tx = (1.0 - relax) * c_fy_front + cf * (c_steer - beta + ft * rr_yaw);
            const double ty = (1.0 - relax) * c_fy_rear + cr * (-beta + gt * rr_yaw);
            const double ff = 1.0 + cf * h * (1.0 / v - ft * ga / INERTIA);
            const double fr = cf * h * (1.0 / v + ft * gb / INERTIA);
            const double rf = cr * h * (1.0 / v - gt * ga / INERTIA);
            const double rr_m = 1.0 + cr * h * (1.0 / v + gt * gb / INERTIA);
            const double brk_w = LONGITUDINAL_WEIGHT * std::max(0.0, -longitudinal) / (front_ax + rear_ax);
            const double drv_w = LONGITUDINAL_WEIGHT * std::max(0.0, longitudinal) / rear_ax;
            const double f_lim = front_ax / py_hypot(1.0, brk_w);
            const double r_lim = rear_ax / py_hypot(1.0, brk_w + drv_w);
            double fa = (tx * rr_m - ty * fr) / (ff * rr_m - fr * rf);
            fa = steer_clamp(fa, -f_lim, f_lim);
            const double ra = steer_clamp((ty - rf * fa) / rr_m, -r_lim, r_lim);
            fa = steer_clamp((tx - fr * ra) / ff, -f_lim, f_lim);
            const bool full_f = (std::fabs(fa) >= f_lim);
            const bool full_r = (std::fabs(ra) >= r_lim);

            const double r_new = c_yaw_rate + h * (ga * fa - gb * ra) / INERTIA;
            c_yaw_rate = r_new; c_fy_front = fa; c_fy_rear = ra;
            const double beta_end = beta + h * ((fa + ra) / v - r_new);
            const double slip_f_v = c_steer - beta_end - ga * r_new / v;
            const double slip_r_v = -beta_end + gb * r_new / v;
            c_slip_front = full_f ? steer_clamp(15.0 * std::fabs(slip_f_v) - 1.0, 0.0, 1.0) : 0.0;
            c_slip_rear = full_r ? steer_clamp(15.0 * std::fabs(slip_r_v) - 1.0, 0.0, 1.0) : 0.0;
            const double road_r = std::sqrt(std::max(0.0, v * v - side * side)) * curv_r;
            c_yaw += (r_new - road_r) * h;
            course = steer_clamp(course + h * ((fa + ra) / v - road_r), -1.5, 1.5);
            sf_t = std::sqrt(std::max(0.0, 1.0 - py_pow(fa / front_ax, 2.0)));
            sr_t = std::sqrt(std::max(0.0, 1.0 - py_pow(ra / rear_ax, 2.0)));
            loss_t = std::max(0.0, fa * slip_f_v) + std::max(0.0, ra * slip_r_v);
            side1 = v * py_sin(course);
            lateral = fa + ra;
            (void)resp;
        }

        const double force = clamp_d(longitudinal, -front_ax * sf_t - rear_ax * sr_t, rear_ax * sr_t);
        s_drive = force;
        if (std::fabs(force - longitudinal) > 1.e-6) reason_grip = true;
        ay += lateral / 4.0;
        lateral_work += std::fabs(lateral) / 4.0;
        const double braking_force = (force < 0.0) ? -force : 0.0;
        const double drive_force = (force > 0.0) ? force : 0.0;
        braking_work += braking_force / 4.0;
        drive_work += drive_force / 4.0;

        const double overload = std::max(c_slip_front, c_slip_rear);
        if (overload > 0.08) slide = true;
        slide_f += c_slip_front / 4.0;
        slide_r += c_slip_rear / 4.0;
        if (S.progressive_grip) {
            if (c_wall_slip > 0.0) c_wall_slip = std::max(0.0, c_wall_slip - h / 3.0);
            c_slip = std::max({overload, c_slip - h / 0.65, c_wall_slip});
            if (overload > 0.08) reason_slip = true;
            else if (c_slip > 0.08 && demand > 0.0) reason_trac_rec = true;
        } else {
            c_slip = std::max(overload, c_slip - h / 3.0);
            if (c_slip != 0.0 && demand > 0.0) reason_slip = true;
        }

        const double scrub = std::min(36.0, loss_t);
        double v1 = clamp_d(v + h * (force - resist - scrub), 0.0, 96.0);
        rt_peak = std::max({rt_peak, v, v1});
        if (v1 < 1.e-10) v1 = 0.0;
        const double throttle = drive_force / std::max(0.01, thrust);
        gas += throttle;
        pressure += braking_force / braking_cap;
        drag_loss += resist;
        scrub_loss += scrub;
        double recovered = std::min(CAPACITY - c_energy, h * std::min(regen_cap, std::max(0.0, -force) * mass * (v + v1) * 0.00024));
        if (neutral) recovered = 0.0;
        if (has_rech) {
            recovered = std::min(recovered, c_rech);
            c_rech -= recovered;
        }
        c_energy = clamp_d(c_energy + recovered, 0.0, CAPACITY);
        work += kw * throttle * h;
        if (M.present && S.balanced) heat_work += std::max(0.0, kw) * throttle * h;
        recovery += recovered;

        side1 = (v != 0.0) ? clamp_d(side1 * v1 / v, -v1, v1) : 0.0;
        const double lateral_step = 0.5 * (side + side1) * h;
        left += lateral_step;
        const double step_d = 0.5 * (v + v1) * h;
        dist += std::sqrt(std::max(0.0, py_pow(step_d, 2.0) - py_pow(lateral_step, 2.0))) / ratio;
        v = v1;
        side = side1;
    }

    // Write back suspension state & publish
    for (int j = 0; j < 4; ++j) {
        PyObject* nz = PyFloat_FromDouble(sz[j]);
        PyObject* oz = PyList_GET_ITEM(o_sz, j);
        PyList_SET_ITEM(o_sz, j, nz); Py_DECREF(oz);
        PyObject* ndz = PyFloat_FromDouble(sdz[j]);
        PyObject* odz = PyList_GET_ITEM(o_sdz, j);
        PyList_SET_ITEM(o_sdz, j, ndz); Py_DECREF(odz);
    }
    Py_DECREF(o_sz); Py_DECREF(o_sdz);
    PyObject* o_ndrv = PyFloat_FromDouble(s_drive);
    PyObject_SetAttrString(susp_obj, "drive", o_ndrv); Py_DECREF(o_ndrv);
    {
        PyObject* l_lst = PyList_New(4);
        PyObject* lim_lst = PyList_New(4);
        PyObject* rd_tup = PyTuple_New(4);
        for (int j = 0; j < 4; ++j) {
            PyList_SET_ITEM(l_lst, j, PyFloat_FromDouble(last_loads[j]));
            PyList_SET_ITEM(lim_lst, j, PyFloat_FromDouble(last_limits[j]));
            PyTuple_SET_ITEM(rd_tup, j, PyFloat_FromDouble(0.0));
        }
        PyObject_SetAttrString(susp_obj, "loads", l_lst); Py_DECREF(l_lst);
        PyObject_SetAttrString(susp_obj, "limits", lim_lst); Py_DECREF(lim_lst);
        PyObject_SetAttrString(susp_obj, "road", rd_tup); Py_DECREF(rd_tup);
    }

    // suspension.publish(c) + attitude(c)
    double stroke_mm[4];
    for (int j = 0; j < 4; ++j) stroke_mm[j] = py_round_exact(1000.0 * sz[j], 3);
    set_list4_round(c_dict, K.wheel_load, last_loads, 2);
    {
        PyObject* sm = PyList_New(4);
        for (int j = 0; j < 4; ++j) PyList_SET_ITEM(sm, j, PyFloat_FromDouble(stroke_mm[j]));
        PyDict_SetItem(c_dict, K.stroke_mm, sm); Py_DECREF(sm);
    }
    set_list4_round(c_dict, K.wheel_grip, last_limits, 2);
    set_f(c_dict, K.heave, (stroke_mm[0] + stroke_mm[1] + stroke_mm[2] + stroke_mm[3]) / 4000.0);
    set_f(c_dict, K.pitch, py_atan((stroke_mm[0] + stroke_mm[1] - stroke_mm[2] - stroke_mm[3]) / (2000.0 * WHEELBASE)));
    set_f(c_dict, K.roll, py_atan((stroke_mm[1] + stroke_mm[3] - stroke_mm[0] - stroke_mm[2]) / (2000.0 * TRACK)));

    // Write back car fields
    set_f(c_dict, K.aero_front, c_aero_front);
    set_f(c_dict, K.aero_rear, c_aero_rear);
    set_f(c_dict, K.yaw, c_yaw);
    set_f(c_dict, K.yaw_rate, c_yaw_rate);
    set_f(c_dict, K.steer, c_steer);
    set_f(c_dict, K.fy_front, c_fy_front);
    set_f(c_dict, K.fy_rear, c_fy_rear);
    set_f(c_dict, K.slip, c_slip);
    set_f(c_dict, K.energy_kj, c_energy);
    if (has_wall_slip) set_f(c_dict, K.wall_slip, c_wall_slip);
    if (has_allow) set_f(c_dict, K.allowance_kj, c_allow);
    if (has_rech) set_f(c_dict, K.recharge_left_kj, c_rech);
    if (has_gears) {
        set_i(c_dict, K.gear, c_gear);
        set_i(c_dict, K.shift_ms, int64_t(c_shift_ms));
        set_i(c_dict, K.hold_ms, int64_t(c_hold_ms));
        if (smooth_gear) set_i(c_dict, K.shift_from_rpm, int64_t(c_from_rpm));
    }
    if (M.present) {
        const double airspeed = dict_dbl(c_dict, K.v);
        const double cur_t = dict_dbl(c_dict, K.temperature, 80.0);
        const double th_kw = (S.balanced ? heat_work : work) / dt;
        const double new_t = cur_t + dt * (2.45 * py_pow(th_kw / 650.0, 2.0) - M.cool * (0.4 + airspeed / 95.0) * (cur_t - 25.0));
        set_f(c_dict, K.power_kw, work / dt);
        set_f(c_dict, K.derate, derate);
        set_f(c_dict, K.temperature, new_t);
    }
    set_f(c_dict, K.lateral_v, side);
    set_f(c_dict, K.ay, ay);
    set_f(c_dict, K.line_target, offset);
    set_f(c_dict, K.slip_front, slide_f);
    set_f(c_dict, K.slip_rear, slide_r);
    set_f(c_dict, K.boost, py_round_exact(c_energy / ((M.present ? M.draw : normal_motor) * dt), 5));
    set_f(c_dict, K.regen_kw, recovery / dt);
    set_f(c_dict, K.deployment_kw, electric / dt);
    set_b(c_dict, K.overtake, (electric != 0.0 && c_atk != 0));

    // Reasons & trace
    PyObject* reasons = PyDict_GetItem(trace_dict, K.reasons);
    if (reason_grip) PySet_Add(reasons, K.r_grip);
    if (reason_slip) {
        PySet_Add(reasons, K.r_slip);
    } else if (reason_trac_rec) {
        PyObject* tr_s = K.key_traction_recovery;
        PySet_Add(reasons, tr_s);
    }
    if (pressure != 0.0 && target < dict_dbl(c_dict, K.v)) {
        PyObject* pb_s = K.key_pit_brake;
        PySet_Add(reasons, pb_s);
    }
    set_f(trace_dict, K.throttle, py_round_exact(gas / 4.0, 4));
    set_f(trace_dict, K.brake, py_round_exact(pressure / 4.0, 4));
    if (S.record_telemetry) {
        if (shifted_flag) PyDict_SetItem(trace_dict, K.k_shift, Py_True);
        if (PT.aero_energy) {
            set_f(trace_dict, K.motor_kw, py_round_exact(0.0, 3));
            set_f(trace_dict, K.k_drag_n, py_round_exact(last_drag, 2));
            set_f(trace_dict, K.k_draft, 0.0);
            set_f(trace_dict, K.k_relief, 0.0);
        }
        set_i(trace_dict, K.k_brake_n, int64_t(py_round_exact(braking_work * mass, 0)));
        set_f(trace_dict, K.k_resist, py_round_exact(drag_loss / 4.0, 4));
        set_f(trace_dict, K.k_scrub, py_round_exact(scrub_loss / 4.0, 4));
    }

    // Build Motion + TyreWork + rt_peak
    PyObject* m_args[5] = {
        PyFloat_FromDouble(v), PyFloat_FromDouble(left), PyFloat_FromDouble(dist),
        slide ? Py_True : Py_False, PyLong_FromLong(electric > 0.0 ? 1 : 0)
    };
    PyObject* motion = PyObject_Vectorcall(cls_Motion, m_args, 5, nullptr);
    Py_DECREF(m_args[0]); Py_DECREF(m_args[1]); Py_DECREF(m_args[2]); Py_DECREF(m_args[4]);

    PyObject* ld_t = PyTuple_New(4);
    for (int j = 0; j < 4; ++j) PyTuple_SET_ITEM(ld_t, j, PyFloat_FromDouble(loads_acc[j]));
    PyObject* sl_t = PyTuple_New(2);
    PyTuple_SET_ITEM(sl_t, 0, PyFloat_FromDouble(slide_f));
    PyTuple_SET_ITEM(sl_t, 1, PyFloat_FromDouble(slide_r));
    PyObject* tw_args[5] = {
        ld_t, sl_t, PyFloat_FromDouble(lateral_work), PyFloat_FromDouble(braking_work), PyFloat_FromDouble(drive_work)
    };
    PyObject* twork = PyObject_Vectorcall(cls_TyreWork, tw_args, 5, nullptr);
    for (int k = 0; k < 5; ++k) Py_DECREF(tw_args[k]);

    PyObject* ret = PyTuple_New(3);
    PyTuple_SET_ITEM(ret, 0, motion);
    PyTuple_SET_ITEM(ret, 1, twork);
    PyTuple_SET_ITEM(ret, 2, PyFloat_FromDouble(rt_peak));
    return ret;
}

} // namespace turbo
