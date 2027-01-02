#pragma once

#include <algorithm>
#include <cmath>

// Internal axes are (map X, -map Z, map Y). Body axes are forward, left, up.
// All public buffers contain only doubles, in the order declared in native.py.
namespace grip20 {
using std::abs;
using std::clamp;
using std::max;
using std::min;
using std::sqrt;

constexpr int Steps = 4;
constexpr double H = .025, G = 9.81, Radius = .33, Unsprung = 20.;
constexpr double HalfTrack = .81, Wheelbase = 3.4;
constexpr double LongitudinalStiffness = 12.;
inline double sq(double x) { return x*x; }

struct Vec {
    double x, y, z;
    Vec operator+(Vec b) const { return {x+b.x,y+b.y,z+b.z}; }
    Vec operator-(Vec b) const { return {x-b.x,y-b.y,z-b.z}; }
    Vec operator*(double s) const { return {x*s,y*s,z*s}; }
    double dot(Vec b) const { return x*b.x+y*b.y+z*b.z; }
    Vec cross(Vec b) const { return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x}; }
    Vec unit() const { return *this*(1./sqrt(max(1.e-20,dot(*this)))); }
    Vec horizontal() const { return {x,y,0}; }
};
constexpr Vec Up{0,0,1};

struct Quat {
    double w;
    Vec v;
    Vec rotate(Vec p) const {
        Vec a = v.cross(p)*2.;
        return p+a*w+v.cross(a);
    }
    Quat operator*(Quat b) const {
        return {w*b.w-v.dot(b.v), b.v*w+v*b.w+v.cross(b.v)};
    }
    static Quat axis(Vec a, double angle) {
        return {std::cos(.5*angle),a*std::sin(.5*angle)};
    }
    void advance(Vec omega) {
        // Angular velocity in world axes. Normalize once per fixed substep.
        Vec d = omega*(.5*H);
        double r = w-d.dot(v);
        v = v+d*w+d.cross(v);
        double inv = 1./sqrt(r*r+v.dot(v));
        w = r*inv;
        v = v*inv;
    }
};

struct Machine {
    double mass, front, height, width, spring, damping[2];
    double gap, wings, bias, floor, shift, sensitivity, drag, mu, rough;
    double engine, motor, deploy;
    double axle(int j) const { return (j<2 ? 1.-front : -front)*Wheelbase; }
    double weight(int j) const { return .5*(j<2 ? front : 1.-front)*mass*G; }
    double sprung() const { return mass-4*Unsprung; }
    // Keep both mass groups at the declared front weight in static equilibrium.
    double hub_mass(int j) const { return 2.*Unsprung*(j<2 ? front : 1.-front); }
};
struct Wheel {
    // z is the world height of the hub minus the statically loaded rolling radius.
    double z, dz, omega, angle, sx, sy;
    double disc, flat, flat_x, flat_y, flat_x2, flat_y2, grain, blister;
};
constexpr int History=24;
struct Plume {
    double s, left, speed, yaw, strength;
};
struct Knot {
    Vec p, v, w;
    Quat q;
    double s, left;
};
struct Impact {
    double a, b, time, closing, impulse, part_a, part_b;
    Vec normal, point;
};
struct Body {
    Vec p, v, w;
    Quat q;
    Wheel wheel[4];
    double steer, s, left, speed, side, yaw, rate, ready;
    Plume trail[History];
    double head, samples;
    double damage[6];  // front wing, rear wing, FL, FR, RL, RR
    Knot knot() const { return {p,v,w,q,s,left}; }
};
struct Input {
    double active, s, left, speed, side, yaw, rate, steer, heave, pitch, roll;
    double pedal, request, draft, relief, damage, straight, attack, boost, vsc;
    double derate, energy, allowance, recharge, gear, shift, hold, from_rpm;
    double grip[4], entry, depth, inner, pit_side, pit_speed;
    double refined, rolling_cleanup, front_conduction, kind, optimum, skin[4], core[4], life[4];
    double dirty_l, dirty_r, dirty_rear;
    double lap, front_loss, rear_loss;
    double until;
    double reverse_floor;
    double blue_mask;  // Exact 22-bit seat set shared by collision and wake queries.
    bool paired(int seat) const {
        return seat<22 && (static_cast<unsigned>(blue_mask) & (1u<<seat));
    }
};
struct Output {
    double load[4], mean_load[4], limit[4], travel[4], slip[4], work[4], ratio[4], alpha[4], fx[4], fy[4], gap[4], hub[4];
    double path[Steps][3];
    double pitch, roll, heave, vertical, front, rear, lateral, fy_front, fy_rear, brake, drive;
    double mean_fy_front, mean_fy_rear;
    double drag, resistance, scrub, electric, regen, power, motor, heat, shifted, throttle, pressure;
    double off, outside, kerb, impact, slide, bottom, lifted, travel_m, rollover;
    double toe[4], camber[4], dx[4], dy[4], shock[4], transfer[4];
    double brake_j[4], exchange[4], wear[4], water[4], aquaplane[4], disc_transfer[4];
    Knot path3d[Steps+1];
    double terminal, wall_part, wall_impulse, wall_time, damage;
    Vec wall_point;
    double check_pairs;
    double detached[6];
    Vec released[6];
};

struct Axes {
    Vec x, y, z;
    Vec inertia;
    explicit Axes(const Body& b, const Machine& m):Axes(b.q,m) {}
    explicit Axes(Quat q, const Machine& m):
        x(q.rotate({1,0,0})), y(q.rotate({0,1,0})), z(x.cross(y)),
        inertia{m.mass*.45,m.mass*1.55,m.mass*sq(1.48)} {}
    Vec momentum(Vec w) const {
        return x*(x.dot(w)*inertia.x)+y*(y.dot(w)*inertia.y)+z*(z.dot(w)*inertia.z);
    }
    Vec inverse(Vec moment) const {
        return x*(x.dot(moment)/inertia.x)+y*(y.dot(moment)/inertia.y)+z*(z.dot(moment)/inertia.z);
    }
    Vec arm(const Machine& m, int j) const {
        return x*m.axle(j)+y*(j%2 ? -HalfTrack : HalfTrack)-z*m.height;
    }
};
// The four hubs share the body's horizontal motion but have independent vertical inertia.
inline Vec accelerate(const Machine& m, Vec f) {
    return {f.x/m.mass,f.y/m.mass,f.z/m.sprung()};
}

struct Sample {
    Vec p, f;
    double curvature, width, bound, wall_l, wall_r, bump;
};
struct Road : Sample {
    Vec l, n;
    double offset(Vec p0) const { return l.dot(p0-p); }
    double along(Vec p0) const {
        return f.dot(p0-p)/clamp(1.-offset(p0)*curvature,.55,2.5);
    }
    double elevation(Vec at) const { return p.z-n.dot((at-p).horizontal())/n.z; }
    double rise(Vec v) const { return -n.dot(v.horizontal())/n.z; }
    Vec position(double left, double height) const { return p+l*left+n*height; }
    Vec velocity(double speed, double side) const {
        return f*sqrt(max(0.,speed*speed-side*side))+l*side;
    }
    Quat pose(double yaw, double pitch, double roll) const {
        double heading = std::atan2(f.y,f.x);
        double incline = std::atan2(-f.z,n.z);
        return Quat::axis(Up,heading)*Quat::axis({0,1,0},incline)*Quat::axis(Up,yaw)
               *Quat::axis({0,1,0},pitch)*Quat::axis({1,0,0},roll);
    }
};

struct Circuit {
    const Sample* rows;
    int count;
    double ds;
    bool coupled=false;
    // 异常保护沿用里程步长上界。 Keep the numerical guard at the station-rate bound.
    double speed_guard=96.;
    bool wing_cushion=false;
    Road at(double s) const {
        // Keep the lap index local, including where two roads cross in plan view.
        double u = s/ds;
        // Keep the index conversion defined even on a failed trajectory.
        if (!(u>=-2.e9 && u<=2.e9)) u = 0.;
        int i = static_cast<int>(std::floor(u));
        u -= i;
        i %= count;
        if (i < 0) i += count;
        const auto& a = rows[i];
        const auto& b = rows[i+1==count ? 0 : i+1];
        auto mix = [u](double x, double y){ return x+(y-x)*u; };
        Vec change = b.f-a.f;
        Vec f = (a.f+change*u).unit();
        Vec p = a.p+(b.p-a.p)*u-change*(.5*ds*u*(1.-u));
        Vec l = Up.cross(f).unit();
        return {{p,f,mix(a.curvature,b.curvature),mix(a.width,b.width),mix(a.bound,b.bound),
                 mix(a.wall_l,b.wall_l),mix(a.wall_r,b.wall_r),mix(a.bump,b.bump)},l,f.cross(l)};
    }
};

struct Patch {
    Vec arm, n;
    double height, rise, gap, surface, kerb;
    Vec scrub{}, axis{};
    double travel=0., compression=0., ratio=1., flat=0., water=0., shock_speed=0.;
    double station=0., lane=0.;
    bool dynamic=false;
};
// Integral of the tapered kerb profile over one wheel's lateral sweep.
// This keeps a short crossing visible even when both endpoints miss the kerb.
inline double kerb_height(double edge, double width, double delta) {
    if (width<=.001 || max(edge,edge+delta)<=0. || min(edge,edge+delta)>=width) return 0.;
    double u = edge/width, du = delta/width;
    if (abs(du)<1.e-5) {
        double t = clamp(u+.5*du,0.,1.);
        return .024*t*(1.-t);
    }
    auto area = [](double x) {
        double t = clamp(x,0.,1.);
        return t*t*(.5-t/3.);
    };
    return .024*(area(u+du)-area(u))/du;
}

inline Patch ground(const Circuit& track, const Body& b, const Road& centre,
                    const Machine& m, const Axes& axes, int j, Vec shift={}, Vec scrub={}) {
    Vec arm = axes.arm(m,j)+shift;
    Vec at = b.p+arm;
    double station=b.s+centre.along(at);
    Road r = track.at(station);
    Vec v = b.v+b.w.cross(arm)+scrub;
    double left = r.offset(at);
    double edge = abs(left)-r.width;
    double width = max(0.,r.bound-r.width+1.1);
    double kerb = kerb_height(edge,width,abs(left+H*r.l.dot(v))-abs(left));
    double z = r.elevation(at)+kerb;
    double surface = 1.-.46*clamp((edge-width)/.65,0.,1.);
    double gap = (at.z-shift.z-z)*r.n.z+m.gap*axes.z.dot(r.n);
    Patch patch{arm,r.n,z,r.rise(v),gap,surface,kerb,scrub};
    patch.station=station;
    patch.lane=left/max(1.,.6*r.width);
    return patch;
}

inline void initialise(Body& b, const Circuit& track, const Machine& m, const Input& a) {
    Road road = track.at(a.s);
    for (auto& w:b.wheel) w.sx = w.sy = 0.;  // keep accumulated rotation across a pit stop
    b.s = a.s;
    b.left = a.left;
    b.steer = a.steer;
    b.p = road.position(a.left,m.height-a.heave);
    b.v = road.velocity(a.speed,a.side);
    b.w = road.n*a.rate;
    b.q = road.pose(a.yaw,a.pitch,a.roll);
    Axes axes(b,m);
    for (int j=0;j<4;++j) {
        Patch p = ground(track,b,road,m,axes,j);
        b.wheel[j].z = p.height;
        b.wheel[j].dz = p.rise;
        b.wheel[j].omega = axes.x.dot(b.v+b.w.cross(p.arm))/Radius;
    }
    b.ready = 1.;
}

// Steward constraints can truncate or separate a free trajectory. Rebase the
// persistent state at the next tick without deleting heave or wheel slip.
inline void reconcile(Body& b, const Circuit& track, const Machine& m, const Input& a) {
    if (!b.ready || abs(a.s-b.s)>15.) {
        initialise(b,track,m,a);
        return;
    }
    if (a.s==b.s && a.left==b.left && a.speed==b.speed && a.side==b.side &&
        a.rate==b.rate && a.yaw==b.yaw && a.steer==b.steer) return;
    Road before = track.at(b.s), after = track.at(a.s);
    Vec delta = after.position(a.left,m.height)-before.position(b.left,m.height);
    b.p = b.p+delta;
    for (auto& wheel:b.wheel) wheel.z += delta.z;
    b.v = after.velocity(a.speed,a.side)+after.n*b.v.dot(before.n);
    b.w = b.w+after.n*(a.rate-b.w.dot(after.n));
    b.q = Quat::axis(after.n,a.yaw-b.yaw)*b.q;
    b.s = a.s;
    b.left = a.left;
    b.steer = a.steer;
}

} // namespace grip20
