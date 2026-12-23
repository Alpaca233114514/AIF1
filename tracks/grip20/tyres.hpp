#pragma once
#include "power.hpp"
#include "suspension.hpp"
#include "thermal.hpp"
#include "water.hpp"

namespace grip20 {
constexpr double SpinInertia = 1.28;

struct Contact {
    Vec x, y;
    double cap, gain, memory, spin, stop, dx, dy, fx, fy, thrust;
    double omega() const {
        double v = spin-H*Radius*fx/SpinInertia;
        return std::copysign(max(0.,abs(v)-stop),v);
    }
    void solve(const Wheel& w, Vec v, double lateral_stiffness) {
        // Linearized end-point brush forces. First try a locked wheel. If it
        // takes more than the available brake torque, solve for free spin.
        double u = x.dot(v)-dx*fx;
        double lateral = y.dot(v)-dy*fy-thrust;
        double kx = cap*LongitudinalStiffness, ky = cap*lateral_stiffness;
        double x0 = kx*(memory*w.sx-gain*u);
        double den = 1.+kx*gain*dx;
        fx = x0/den;
        double free_spin = spin-H*Radius*fx/SpinInertia;
        if (abs(free_spin)>stop) {
            double rim = Radius*(spin-std::copysign(stop,free_spin));
            fx = (x0+kx*gain*rim)/(den+kx*gain*H*sq(Radius)/SpinInertia);
        }
        fy = ky*(memory*w.sy-gain*lateral)/(1.+ky*gain*dy);
        // Combined slip, with a continuous fall-off beyond peak friction.
        double t2 = sq(fx)+sq(fy);
        if (t2>sq(cap)) {
            double scale = cap/sqrt(t2);
            scale *= .82+.18*scale;
            fx *= scale;
            fy *= scale;
        }
    }
};

template<bool Coupled, bool Preview=false>
inline double tyres(const Machine& m, const Input& a, Body& b, const Axes& e,
                    const Patch (&p)[4], const double (&load)[4], Power power,
                    Motion& state, Output& out, double bump, double (&braking)[4]) {
    constexpr double lateral_stiffness = Coupled ? 17.25 : 15.;
    double lock = clamp(16.*(b.wheel[2].omega-b.wheel[3].omega),-430.,430.);
    double tangent = a.refined ? 0. : std::tan(b.steer);
    double total = load[0]+load[1]+load[2]+load[3];
    double mean = max(.25*m.mass*G,.25*total);
    Contact tyre[4]{};
    Vec rolling{};
    for (int j=0;j<4;++j) {
        Contact& t = tyre[j];
        const Wheel& w = b.wheel[j];
        bool front = j<2;
        double arm = j%2 ? -HalfTrack : HalfTrack;
        Vec f = front ? e.x*(1.-tangent*arm/Wheelbase)+e.y*tangent : e.x;
        t.x = a.refined ? p[j].axis.cross(p[j].n).unit() : (f-p[j].n*f.dot(p[j].n)).unit();
        t.y = p[j].n.cross(t.x);
        // Refer load sensitivity to static weight. Referencing the current
        // aerodynamic load would give a constant mu at equal wheel loads.
        double sensitivity = Coupled ? 1./(1.+.133*(load[j]/(.25*m.mass*G)-1.))
                                     : clamp(1.-.105*(load[j]/mean-1.),.66,1.105);
        double mu = (m.mu-m.rough*bump)*a.grip[j]*p[j].surface;
        Vec v = state.at(p[j].arm)+p[j].scrub;
        if (a.refined) {
            double tilt=p[j].axis.dot(p[j].n);
            t.thrust=-.085*tilt*abs(v.dot(t.x));
            mu*=1.-min(.16,3.*sq(abs(tilt)-.018));
            mu*=1.-.058*w.flat-.095*w.grain-.16*w.blister;
            mu*=1.-.23*b.damage[2+j];
            if (p[j].dynamic) mu*=wet_grip(a,p[j],j,abs(v.dot(t.x)),load[j],out);
        }
        t.cap = load[j]*mu*sensitivity;
        out.limit[j] = t.cap;
        double speed = sqrt(sq(v.dot(t.x))+4.);
        t.gain = H/(.85+H*speed);
        t.memory = 1.-speed*t.gain;
        double torque = front ? 0. : .5*power.torque+(j==2 ? -lock : lock);
        t.spin = w.omega+H*torque/SpinInertia;
        t.stop = H*power.brake*(front ? .29 : .21)/SpinInertia;
        if (a.refined) t.stop*=brake_factor(w.disc);
        Vec rx = p[j].arm.cross(t.x), ry = p[j].arm.cross(t.y);
        t.dx = H*(4./m.mass+2.*rx.dot(e.inverse(rx)));
        t.dy = H*(4./m.mass+2.*ry.dot(e.inverse(ry)));
        Vec slide = v-p[j].n*v.dot(p[j].n);
        double resist = (120.+m.mass*10.*(1.-p[j].surface))*load[j]/max(1.,total);
        if (a.refined) resist+=load[j]*(.004*w.flat+.0012*w.blister);
        if (p[j].water) resist+=p[j].water*load[j]*(.003+.0000018*sq(speed));
        rolling = rolling-slide*(resist/sqrt(slide.dot(slide)+.25));
        out.resistance += resist/(m.mass*Steps);
    }
    state.velocity = state.velocity+accelerate(m,rolling)*H;
    Motion free = state;
    // Fixed simultaneous force iterations, so the first wheel visited has no
    // advantage. Clock, actuator, spring and brush histories advance only once.
    for (int pass=0;pass<3;++pass) {
        Vec force{}, moment{};
        for (int j=0;j<4;++j) {
            Contact& t = tyre[j];
            t.solve(b.wheel[j],state.at(p[j].arm)+p[j].scrub,lateral_stiffness);
            Vec force_j = t.x*t.fx+t.y*t.fy;
            force = force+force_j;
            moment = moment+p[j].arm.cross(force_j);
        }
        state = {free.velocity+accelerate(m,force)*H,free.omega+e.inverse(moment)*H};
    }
    if constexpr (Preview) return 0.;
    // Axle sensors describe this substep, like slip angles and wheel loads.
    // Preserve the signed tick averages for ay and the legacy observations.
    out.fy_front = out.fy_rear = 0.;
    double regen = 0.;
    for (int j=0;j<4;++j) {
        Contact& t = tyre[j];
        Wheel& w = b.wheel[j];
        Vec v = state.at(p[j].arm)+p[j].scrub;
        double ux = t.x.dot(v), uy = t.y.dot(v);
        double omega = t.omega();
        if (a.refined && t.stop>0.) {
            double free_spin=t.spin-H*Radius*t.fx/SpinInertia;
            double impulse=SpinInertia*min(t.stop,abs(free_spin));
            braking[j]=impulse*.5*(abs(w.omega)+abs(omega));
        }
        w.angle += .5*H*(omega+w.omega);
        w.omega = omega;
        double slip = Radius*omega-ux;
        w.sx = load[j]>0. ? clamp(t.memory*w.sx+t.gain*slip,-1.,1.) : 0.;
        w.sy = load[j]>0. ? clamp(t.memory*w.sy-t.gain*(uy-t.thrust),-1.,1.) : 0.;
        out.ratio[j] = slip/max(2.,abs(ux));
        out.alpha[j] = std::atan2(-uy,max(2.,abs(ux)));
        out.fx[j] = t.fx;
        out.fy[j] = t.fy;
        double excess = sqrt(sq(LongitudinalStiffness*w.sx)+sq(lateral_stiffness*w.sy));
        double sliding = clamp(excess-1.,0.,1.);
        out.slip[j] += sliding/Steps;
        out.slide = max(out.slide,sliding);
        double heat = max(0.,slip*t.fx-uy*t.fy);
        out.work[j] += H*heat;
        if (a.refined) tread(w,a,p[j],j,abs(ux),load[j],slip,H*heat,out);
        out.scrub += heat/(m.mass*Steps*max(2.,abs(ux)));
        double lateral = e.y.dot(t.x*t.fx+t.y*t.fy)/(m.mass*Steps);
        out.lateral += abs(lateral);
        (j<2 ? out.mean_fy_front : out.mean_fy_rear) += lateral;
        (j<2 ? out.fy_front : out.fy_rear) += lateral*Steps;
        if (power.brake>0.) {
            out.brake += max(0.,a.gear==-1. ? t.fx : -t.fx)/(m.mass*Steps);
            // Only negative work at rolling driven wheels can be recovered.
            if (j>=2 && omega>0.) regen += .00085*max(0.,-t.fx)*min(max(0.,ux),omega*Radius);
        } else if (j>=2 && power.torque<0.) {
            out.drive += max(0.,-t.fx)/(m.mass*Steps);
        } else if (j>=2 && power.torque>0.) {
            out.drive += max(0.,t.fx)/(m.mass*Steps);
        }
    }
    return a.refined ? min(regen,.00085*(braking[2]+braking[3])/H) : regen;
}

} // namespace grip20
