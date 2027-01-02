#include "tyres.hpp"
#include "running_gear.hpp"
#include "wake.hpp"
#include "pairs.hpp"

namespace grip20 {

inline double planar_speed(Vec v, const Road& road) {
    return sqrt(sq(v.dot(road.f))+sq(v.dot(road.l)));
}

// Use a conservative body envelope only for inverted ground strikes. A wheel
// unloading, or rotating through 90 degrees in free flight, is not a retirement.
inline bool overturned(Body& b, const Machine& m, const Road& road, Output& out) {
    double up = b.q.rotate(Up).dot(road.n);
    if (up>0.) return false;
    Axes axes(b,m);
    double longitudinal = axes.x.dot(road.n);
    double reach = -m.axle(longitudinal>0. ? 2 : 0)*longitudinal
        +.5*m.width*abs(axes.y.dot(road.n))-2.*Radius*up;
    double height = road.n.dot(b.p-road.p);
    if (height>reach) return false;
    b.p = b.p+road.n*(reach-height);
    b.v = b.w = {};
    b.speed = b.side = 0.;
    out.fy_front = out.fy_rear = out.front = out.rear = 0.;
    out.mean_fy_front = out.mean_fy_rear = 0.;
    for (int j=0;j<4;++j) {
        Wheel& w = b.wheel[j];
        w.z = b.p.z+axes.arm(m,j).z;
        w.dz = w.omega = w.sx = w.sy = 0.;
        out.fx[j] = out.fy[j] = out.load[j] = out.limit[j] = out.ratio[j] = out.alpha[j] = 0.;
    }
    return true;
}

// 'bound' describes the line suggested to drivers. Only a complete departure
// across the white line can take away inside-line progress. Use the same
// transition distance as the wheel surface model, starting at the legal edge.
inline void limit_cut(Body& b, const Machine& m, const Circuit& track, Road& end,
                      double distance, Vec displacement, Output& out) {
    double beyond = abs(b.left)-.5*m.width-end.width;
    if (beyond<=0.) return;
    out.outside = 1.;
    double length = min(H*track.speed_guard,sqrt(displacement.dot(displacement)));
    if (distance<=length) return;
    double u = min(1.,beyond/.65);
    double height = end.n.dot(b.p-end.p);
    b.s -= (distance-length)*u*u*(3.-2.*u);
    Road limited = track.at(b.s);
    // Translate only the disallowed arc. Reprojecting the whole position here
    // would also discard the solver's residual on an infinitesimal crossing.
    b.p = b.p+(limited.position(b.left,height)-end.position(b.left,height));
    end = limited;
    b.left = end.offset(b.p);
}

inline bool advance(Body& b, const Machine& m, const Circuit& track, const Road& r,
                    Motion next, bool holding, Output& out, bool refined, int step, bool geometric, const Input& a) {
    const bool reverse = a.gear==-1.;
    double forward = next.velocity.dot(r.f);
    double minimum = reverse ? -4. : 0.;
    if (forward<minimum) next.velocity = next.velocity-r.f*(forward-minimum);
    double v = planar_speed(next.velocity,r);
    if (v>track.speed_guard) {
        Vec vertical = r.n*next.velocity.dot(r.n);
        next.velocity = vertical+(next.velocity-vertical)*(track.speed_guard/v);
    }
    if (holding && v<.18 && abs(next.omega.dot(r.n))<.1) {
        next.velocity = r.n*next.velocity.dot(r.n);
        next.omega = next.omega-r.n*next.omega.dot(r.n);
        for (auto& w:b.wheel) {
            if (abs(w.omega)<1.) w.omega = 0.;
            w.sx = w.sy = 0.;
        }
    }
    // Position uses the trapezoidal tangential speed and the same end-point
    // vertical velocity as the implicit suspension solve.
    Vec displacement = (b.v+next.velocity)*(.5*H);
    displacement.z = next.velocity.z*H;
    b.p = b.p+displacement;
    out.travel_m += planar_speed(displacement,r);
    b.v = next.velocity;
    b.w = next.omega;
    b.q.advance(b.w);

    double ds = r.along(b.p);
    Road projected = track.at(b.s+ds);
    ds += projected.along(b.p);
    // A tight inside arc can project to more than 1.25 times the distance
    // driven. Keep the same absolute station guard as contacts and gates.
    double maximum = H*120.;
    if (!geometric) {
        double length = min(H*track.speed_guard,sqrt(displacement.dot(displacement)));
        maximum = length/(abs(b.left)>r.bound ? 1. : .8);
    }
    // 不倒越已计时的门线。 Never reverse across a credited timing gate.
    double lower = reverse ? max(-H*5.,min(0.,a.reverse_floor-b.s)) : 0.;
    double distance = clamp(ds,lower,maximum);
    if (reverse && ds<lower && lower==a.reverse_floor-b.s)
        b.v = b.v-r.f*min(0.,b.v.dot(r.f));
    b.s += distance;
    Road end = track.at(b.s);
    b.left = end.offset(b.p);
    if (geometric) limit_cut(b,m,track,end,distance,displacement,out);
    if (abs(b.left)>end.bound) out.off = 1.;
    if (abs(b.left)-.5*m.width>end.width) out.outside = 1.;
    double edge = clamp(b.left,-end.wall_r,end.wall_l);
    bool wall = false;
    if (refined) {
        wall = collision::wall(b,m,end,out,step,track);
    } else if (edge!=b.left) {
        out.impact = max(out.impact,abs(end.l.dot(b.v)));
        b.left = edge;
    }
    if (ds!=distance || (geometric ? wall : out.impact>=0.)) {
        // Constrain progress only at the sporting boundary. The shared pair
        // solver settles the impact once, after all free paths have run.
        b.p = end.position(b.left,end.n.dot(b.p-end.p));
    }
    b.speed = planar_speed(b.v,end);
    if (b.speed>track.speed_guard) {
        Vec vertical = end.n*b.v.dot(end.n);
        b.v = vertical+(b.v-vertical)*(track.speed_guard/b.speed);
        b.speed = track.speed_guard;
    }
    b.side = clamp(b.v.dot(end.l),-b.speed,b.speed);
    if (b.speed<1.e-6) b.speed = b.side = 0.;
    return overturned(b,m,end,out);
}

inline bool begin(const Circuit& track,const Machine& m,Input& a,Body& b,Output& out) {
    out = {};
    out.impact = -1.;
    if (!(a.gear>=1. && a.gear<=8.) && a.gear!=-1.) return false;
    if (!std::isfinite(a.s+a.left+a.speed+a.side+a.yaw+a.rate+a.steer+a.heave+a.pitch+a.roll+a.pedal+a.request))
        return false;
    reconcile(b,track,m,a);
    if (a.refined) out.path3d[0]=b.knot();
    return true;
}

inline bool substep(const Rules& rules, const Circuit& track, const Machine& m,
                    Input& a, Body& b, Output& out, int step) {
    if (out.rollover || out.terminal) {
        out.path3d[step+1]=b.knot();
        std::copy_n(out.path[step-1],3,out.path[step]);
        return true;
    }
    const Road road = track.at(b.s);
    double speed = planar_speed(b.v,road);
    double change=clamp((a.request-b.steer)*H/(.034+H),-1.7*H,1.7*H);
    b.steer += change;
    Axes e(b,m);
    Patch p[4];
    for (int j=0;j<4;++j) {
        p[j] = a.refined ? running_gear(track,b,road,m,e,j,change/H,out) : ground(track,b,road,m,e,j);
        if (rules.cells_per_m) {
            p[j].dynamic=true;
            p[j].water=depth(rules,p[j]);
        }
        if (p[j].kerb>0.) out.kerb = 1.;
    }
    if (a.refined) {
        a.front_loss=b.damage[0];
        a.rear_loss=b.damage[1];
    }
    double pedal = a.pedal;
    if (a.pit_side && b.s>=a.entry && b.s<=a.entry+a.depth && a.pit_side*b.left>=a.inner)
        pedal = clamp((a.pit_speed-speed)/((Steps-step)*H*22.),-1.,1.);
    Air air = rules.coupled ? aero<true>(m,a,b,e,p) : aero<false>(m,a,b,e,p);
    out.front = air.front;
    out.rear = air.rear;
    out.drag = air.drag;
    double load[4];
    Motion next;
    if (rules.coupled) {
        // A tyre impulse changes the velocity seen by each damper, including
        // roll under cornering and pitch under braking. Predict it at this
        // instant, then solve the suspension once with that velocity change.
        // Neither preview writes the body, the real controls or the meters.
        Input preview = a;
        Output tmp{};
        double predicted[4], unused[4];
        Motion first = suspension<true,true>(m,b,road,e,p,air,rules.stable_spin,predicted,tmp);
        Motion trial = first;
        Power drive = powertrain(m,rules,preview,tmp,b,predicted,speed,air.front+air.rear,pedal);
        tyres<true,true>(m,preview,b,e,p,predicted,drive,trial,tmp,road.bump,unused);
        Motion delta{trial.velocity-first.velocity,trial.omega-first.omega};
        next = suspension<true>(m,b,road,e,p,air,rules.stable_spin,load,out,delta);
    } else {
        next = suspension<false>(m,b,road,e,p,air,rules.stable_spin,load,out);
    }
    double normal = 0.;
    for (int j=0;j<4;++j) {
        out.mean_load[j] += load[j]/Steps;
        normal += load[j];
    }
    Power power = powertrain(m,rules,a,out,b,load,speed,air.front+air.rear,pedal);
    double drive = out.drive, brake = out.brake;
    double braking[4]{};
    double regen = rules.coupled
        ? tyres<true>(m,a,b,e,p,load,power,next,out,road.bump,braking)
        : tyres<false>(m,a,b,e,p,load,power,next,out,road.bump,braking);
    if (power.torque!=0.)
        out.throttle += pedal*clamp((out.drive-drive)*Steps*m.mass*Radius/abs(power.torque),0.,1.)/Steps;
    if (power.brake>0.) {
        double tyre = min(1.04,.33*(a.grip[0]+a.grip[1])+.17*(a.grip[2]+a.grip[3]));
        double capacity = max(.1,min(46.,(m.mu-m.rough*road.bump)*(G+(air.front+air.rear)/m.mass))*tyre);
        out.pressure += min(1./Steps,(out.brake-brake)/capacity);
    }
    double stored=out.regen;
    meter(m,rules,a,out,power,pedal,regen);
    if (a.refined) discs(b,a,p,speed,braking,out.regen-stored,out,rules.coupled);
    if (advance(b,m,track,road,next,pedal<0. && normal>.5*m.mass*G,out,a.refined,step,rules.geometric_progress,a))
        out.rollover = double(step+1)/Steps;
    if (a.refined) out.path3d[step+1]=b.knot();
    out.path[step][0] = b.s;
    out.path[step][1] = b.left;
    out.path[step][2] = b.speed;
    if (!std::isfinite(b.s+b.left+b.speed+b.p.z+b.q.w+b.w.dot(b.w))) return false;
    if (a.refined) for (const auto& w:b.wheel)
        if (!std::isfinite(w.z+w.dz+w.omega+w.angle+w.sx+w.sy+w.disc+w.flat+w.grain+w.blister))
            return false;
    return true;
}

// The predictor and the contact pass must sweep the same wheel poses. Steering
// and suspension travel can change substantially over the four substeps.
inline int grid_step(const Rules& rules,const Circuit& track,const Machine* m,
                     Input* a,Body* b,Output* y,int n,int k) {
    for (int i=0;i<n;++i) if (a[i].active) {
        if (!substep(rules,track,m[i],a[i],b[i],y[i],k)) return i+1;
        collision::wheel_heights(b[i],m[i],y[i]);
    }
    return 0;
}

inline void finish(const Circuit& track,const Machine& m,Body& b,Output& out) {
    if (out.terminal || out.rollover) {
        b.v=b.w={};
        b.speed=b.side=0.;
        out.front=out.rear=out.fy_front=out.fy_rear=0.;
        out.mean_fy_front=out.mean_fy_rear=0.;
        for (int j=0;j<4;++j) {
            auto& w=b.wheel[j];
            w.dz=w.omega=w.sx=w.sy=0.;
            out.fx[j]=out.fy[j]=out.load[j]=out.limit[j]=out.ratio[j]=out.alpha[j]=0.;
        }
    }
    const Road end = track.at(b.s);
    Axes axes(b,m);
    b.yaw = std::atan2(axes.x.dot(end.l),axes.x.dot(end.f));
    b.rate = b.w.dot(end.n);
    out.pitch = -std::asin(clamp(axes.x.dot(end.n),-1.,1.));
    out.roll = std::atan2(axes.y.dot(end.n),axes.z.dot(end.n));
    out.heave = m.height-end.n.dot(b.p-end.p);
    out.vertical = b.v.dot(end.n);
    for (int j=0;j<4;++j) {
        Vec mount = b.p+axes.arm(m,j);
        out.travel[j] = b.wheel[j].z-mount.z;
        out.hub[j] = end.n.dot(Vec{mount.x,mount.y,b.wheel[j].z}-end.p);
    }
}

} // namespace grip20

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C" __attribute__((visibility("default")))
#endif

using namespace grip20;

EXPORT int grip20_layout(int sample, int machine, int rules, int input, int body, int output, int impact) {
    return sample==sizeof(Sample) && machine==sizeof(Machine) && rules==sizeof(Rules)
        && input==sizeof(Input) && body==sizeof(Body) && output==sizeof(Output) && impact==sizeof(Impact);
}

EXPORT int grip20_step(const Sample* road, int count, double ds, const Rules* rules,
                       const Machine* machine, Input* controls, Body* bodies, Output* results, int n) {
    Circuit track{road,count,ds,rules->coupled!=0.,rules->open_speed ? 120. : 96.,rules->wing_cushion!=0.};
    if (n && controls[0].refined) wakes(controls,bodies,n);
    if (n>1 && rules->coupled) {
        for (int i=0;i<n;++i) if (controls[i].active)
            if (!begin(track,machine[i],controls[i],bodies[i],results[i])) return i+1;
        bool hit=false;
        for (int k=0;k<Steps;++k) {
            if (int error=grid_step(*rules,track,machine,controls,bodies,results,n,k)) return error;
            if (!hit) hit=collision::possible(machine,controls,bodies,results,n,k+1);
        }
        for (int i=0;i<n;++i) if (controls[i].active)
            finish(track,machine[i],bodies[i],results[i]);
        results[0].check_pairs=hit;
        return 0;
    }
    for (int i=0;i<n;++i) {
        if (!controls[i].active) continue;
        if (!begin(track,machine[i],controls[i],bodies[i],results[i])) return i+1;
        for (int k=0;k<Steps;++k)
            if (!substep(*rules,track,machine[i],controls[i],bodies[i],results[i],k)) return i+1;
        finish(track,machine[i],bodies[i],results[i]);
    }
    if (n>1 && controls[0].refined)
        results[0].check_pairs=collision::possible(machine,controls,bodies,results,n);
    return 0;
}

// Only a grid with a predicted hit needs the coupled path. The caller restores
// the start snapshot. Every accumulator, wheel and wake advances exactly once.
EXPORT int grip20_pairs(const Sample* road, int count, double ds, const Rules* rules, const Machine* m,
                        Input* a, Body* b, Output* y, int n, Impact* events) {
    Circuit track{road,count,ds,rules->coupled!=0.,rules->open_speed ? 120. : 96.,rules->wing_cushion!=0.};
    wakes(a,b,n);
    for (int i=0;i<n;++i) if (a[i].active && !begin(track,m[i],a[i],b[i],y[i])) return -i-1;
    int hits=0;
    for (int k=0;k<Steps;++k) {
        if (int error=grid_step(*rules,track,m,a,b,y,n,k)) return -error;
        hits+=collision::pairs(track,m,a,b,y,n,events+hits,k+1);
        for (int i=0;i<n;++i) if (a[i].active)
            if (!std::isfinite(b[i].s+b[i].speed+b[i].p.z+b[i].q.w)) return -i-1;
    }
    for (int i=0;i<n;++i) if (a[i].active) finish(track,m[i],b[i],y[i]);
    return hits;
}
