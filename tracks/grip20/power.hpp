#pragma once
#include "body.hpp"

namespace grip20 {

struct Rules {
    double shift_speed[8], shift_rpm, idle, shift_ms, capacity;
    double cells_per_m, water[64][3], coupled, geometric_progress, open_speed, wing_cushion, stable_spin;
};

struct Power {
    double kw, motor, efficiency, torque, brake;
};

inline double smooth(double t) { return t*t*(3.-2.*t); }

// Under traction the differential reaches its torque limiter before the car
// reaches the nominal shift speed. Trust that signal only if both driven tyres
// carry load and each rim tracks road speed within the linear slip range.
inline bool coupled_axle(const Body& b, const double (&load)[4], double speed) {
    for (int j=2;j<4;++j)
        if (load[j]<=0. || LongitudinalStiffness*abs(Radius*b.wheel[j].omega-speed)>speed)
            return false;
    return true;
}

// 4 保留旧超车档。 Keep the original Overtake curve for ers-1 and ers-2.
inline double deployment(const Input& a) {
    if (a.boost == 1.) return a.attack ? 1.65 : clamp((96.-a.speed)/24.,0.,1.);
    double kmh = a.speed*3.6;
    if (a.boost == 4.) return 1.55*clamp((350.-kmh)/13.,0.,1.);
    if (a.boost == 6.) return 1.25*clamp((350.-kmh)/13.,0.,1.);
    if (a.boost == 5.) return 1.15*clamp((345.-kmh)/35.,0.,1.);
    double cap = clamp((340.-kmh)/50.,0.,1.);
    return a.boost == 2. ? .6*cap : cap;
}

inline Power powertrain(const Machine& m, const Rules& r, Input& a, Output& out,
                        const Body& b, const double (&load)[4], double speed, double down, double pedal) {
    if (a.gear==-1.) {
        // 倒挡通过后轮传递负扭矩，低速限扭。 Limit reverse torque at the driven axle.
        a.shift = a.hold = a.from_rpm = 0.;
        double rim = -.5*Radius*(b.wheel[2].omega+b.wheel[3].omega);
        double force = m.mass*6.2*(1.-a.derate)*clamp((4.-max(speed,rim))/.7,0.,1.);
        return {force*max(1.,speed)/1000.,0.,1.,-force*max(0.,pedal)*Radius,
                46.*m.mass*Radius*max(0.,-pedal)};
    }
    int gear = static_cast<int>(a.gear)-1;
    double rim = .5*Radius*abs(b.wheel[2].omega+b.wheel[3].omega);
    auto rpm = [&](int g) { return max(r.idle,r.shift_rpm*speed/r.shift_speed[g]); };
    if (speed<2.) {
        gear = 0;
        a.shift = a.hold = 0.;
    } else if (!a.hold) {
        int old = gear;
        double threshold = r.shift_speed[gear];
        if (gear<7 && pedal>=0. && (speed>=threshold ||
            (r.coupled && pedal>0. && rim>=threshold && coupled_axle(b,load,speed)))) ++gear;
        else if (gear>0 && speed<(pedal<0. ? .74 : .80)*r.shift_speed[gear-1]) --gear;
        if (old!=gear) {
            a.from_rpm = std::nearbyint(rpm(old));
            a.shift = r.shift_ms;
            a.hold = 200.;
        }
    }
    a.gear = gear+1;
    double remain = max(0.,a.shift-500.*H);
    double t = remain/r.shift_ms, coupling = 1.;
    double fraction = (rpm(gear)+(a.from_rpm-rpm(gear))*smooth(t))/r.shift_rpm;
    if (remain>0.) {
        coupling -= .8*smooth(min((1.-t)/.35,t/.65));
        out.shifted = 1.;
    }
    a.shift = max(0.,a.shift-H*1000.);
    a.hold = max(0.,a.hold-H*1000.);
    double engine = m.engine*coupling*min({1.,.72+.32*fraction,max(0.,1.-5.*max(0.,fraction-1.))});
    double motor = 0., efficiency = 1.;
    if (a.boost && pedal>0.) {
        double reserve = min(1.,a.energy/200.);
        efficiency -= .15*sq(1.-reserve);
        double request = m.motor*m.deploy*deployment(a);
        double scale = m.motor/100.;
        double budget = min(a.energy,a.allowance)*efficiency/(scale*H);
        double limit = budget<=100. ? budget : 2.*budget/(.75+sqrt(.5625+.01*budget));
        motor = coupling*min(request*(.35+.65*reserve),scale*limit);
    }
    // A spinning rear pair cannot keep receiving first-gear torque at top speed.
    double limiter = clamp((1.12-rim/r.shift_speed[gear])/.12,0.,1.);
    engine *= limiter;
    motor *= limiter;
    double kw = (engine+motor)*(1.-a.derate);
    double force = min(kw*1000./max({35.,rim,speed}),
                       (.89+kw/1800.+motor/1000.)*(m.mass*G+.42*down));
    double drive = force*max(0.,pedal)*Radius;
    double brake = 46.*m.mass*Radius*max(0.,-pedal);
    return {kw,motor,efficiency,drive,brake};
}

inline void meter(const Machine& m, const Rules& r, Input& a, Output& out,
                  Power power, double pedal, double regen_kw) {
    double throttle = max(0.,pedal);
    double electric = power.motor*throttle;
    double draw = H*electric*(1.+.0025*max(0.,100.*electric/m.motor-100.))/power.efficiency;
    draw = min(draw,min(a.allowance,a.energy));
    double stored = a.vsc ? 0. : min({r.capacity-a.energy,a.recharge,
                                       H*min(1.25*m.motor,max(0.,regen_kw))});
    a.allowance -= draw;
    a.recharge -= stored;
    a.energy += stored-draw;
    out.electric += draw;
    out.regen += stored;
    out.motor += electric/Steps;
    out.power += power.kw*throttle/Steps;
    out.heat += (power.kw-power.motor*(1.-a.derate))*throttle/Steps;
}

} // namespace grip20
