#pragma once
#include "body.hpp"

namespace grip20 {

struct Air {
    double front, rear, drag, roll;
};

template<bool Coupled>
inline Air aero(const Machine& m, const Input& a, const Body& b,
                const Axes& e, const Patch (&patch)[4]) {
    double v2 = b.v.dot(b.v);
    double q = .6*v2;
    double yaw = sq(b.v.dot(e.y))/max(1.,v2);
    double loss = .65*a.damage;
    double scale = q*(1.-loss)*(a.refined ? 1. : 1.-.12*a.draft)*(a.straight ? .70 : 1.);
    // Effective lift areas for the high-downforce package. Drag, power
    // and the open-wing ratios still come from the constructor rules.
    double floor_scale = Coupled ? 2.*scale : scale;
    if constexpr (Coupled) scale *= 1.70;
    double wing = scale*m.wings;
    double front = scale*(.48*m.wings+m.bias);
    double floor = floor_scale*m.floor*(1.-.35*yaw);
    double bottom = 0., roll = 0.;
    if (a.refined) {
        // The constructor already discounts an imbalanced pair. Bound the
        // split before damage and wake losses, or removing the weaker wing
        // could turn a negative contribution into extra downforce.
        if constexpr (Coupled) front = clamp(front,0.,wing);
        double rear=(wing-front)*(1.-.74*a.rear_loss)*(1.-.16*a.dirty_rear);
        front*=1.-.83*a.front_loss;
        roll=.68*.15*front*(a.dirty_l-a.dirty_r);
        front*=1.-.15*(a.dirty_l+a.dirty_r);
        wing=front+rear;
    }
    // Tensor-product two-point Gauss quadrature of the pressure field.
    // Interpolate the four measured heights bilinearly, including twist.
    // Preserve the centre of pressure for a constant gap.
    constexpr double span = Coupled ? .577350269189625765 : 1.;
    double average = .25*(patch[0].gap+patch[1].gap+patch[2].gap+patch[3].gap);
    double twist = .25*(patch[0].gap-patch[1].gap-patch[2].gap+patch[3].gap);
    for (int j=0;j<4;++j) {
        double gap = patch[j].gap;
        double sign = j<2 ? 1. : -1.;
        double area = j<2 ? .48-m.shift : .52+m.shift;
        if constexpr (Coupled) {
            double delta = (j==0 || j==3 ? 1. : -1.)*twist;
            gap = average+span*(gap-average+(span-1.)*delta);
            area = .5-(.02+m.shift)*sign/span;
        }
        double error = gap*1000.-(24.+5.*m.sensitivity);
        double throat = error*m.sensitivity/(Coupled ? 1.45 : 1.);
        double shape = 1./(1.+sq(throat/(error<0. ? 13. : 24.)));
        double force = .5*floor*area*shape;
        if (a.refined) force*=1.-.085*(j%2 ? a.dirty_r : a.dirty_l)-.035*a.dirty_rear;
        bottom += force;
        if constexpr (Coupled) front += .5*(1.+sign*span)*force;
        else if (j<2) front += force;
        roll += (j%2 ? .68 : -.68)*span*force;
    }
    double down = wing+bottom;
    front = clamp(front,0.,down);
    if (!a.refined && down>0.) front *= 1.-.12*a.draft*(1.-front/down);
    double drag = q*m.drag*(1.+loss)*(1.-.14*a.draft)*(1.-.025*a.relief)
                  *(a.straight ? .78 : 1.)*(1.+.7*yaw);
    // 直道放电时降低阻力。 Couple drag reduction to powered straight-line deployment.
    if (a.straight && a.pedal>.7 && a.energy>0. && a.allowance>0.) {
        if (a.boost == 4. && a.speed*3.6 < 350.) drag *= .70;
        if (a.boost == 6. && a.speed*3.6 < 350.) drag *= .85;
        if (a.boost == 5. && a.speed*3.6 < 345.) drag *= .91;
    }
    return {front,down-front,drag,roll};
}

struct Motion {
    Vec velocity, omega;
    Vec at(Vec arm) const { return velocity+omega.cross(arm); }
};

struct Corner {
    Vec lever, inverse;
    double preload, damper, road, plank;
    bool grounded, bottomed;
    double mobility, free_hub, spring, stop, support, rhs;
    double stroke, free_z, cross;
};

// In each axle's 2x2 wheel-rate block, a bar resists differential travel,
// and the central spring engages beyond 3 mm mean compression. D is the
// damper plus H times the tangent stiffness. Store D^-1 and D^-1 F - v.
inline void axle(const Machine& m, Corner& l, Corner& r) {
    double bar = 1.20*m.spring;
    double difference = bar*(l.stroke-r.stroke);
    double heave = .5*(l.stroke+r.stroke)-.003;
    double centre = heave>0. ? 2.50*m.spring : 0.;
    double u = l.damper+H*bar+.5*H*centre;
    double v = r.damper+H*bar+.5*H*centre;
    double w = H*bar-.5*H*centre;
    double inv = 1./(u*v-w*w);
    double fl = l.preload+difference+centre*heave;
    double fr = r.preload-difference+centre*heave;
    l.preload = (v*fl+w*fr)*inv-l.free_z;
    r.preload = (u*fr+w*fl)*inv-r.free_z;
    l.damper = v*inv;
    r.damper = u*inv;
    l.cross = w*inv;
}

// Eliminate both hub velocities, then add the floor stops in parallel.
// Each active-set solve still has just four body reaction unknowns.
inline void support_pair(const Corner& l, const Corner& r, int j, double (&matrix)[4][5]) {
    double u = l.damper+l.mobility, v = r.damper+r.mobility, w = l.cross;
    double inv = 1./(u*v-w*w);
    double kl = v*inv, kr = u*inv, cross = -w*inv;
    double x = l.preload+l.free_hub, y = r.preload+r.free_hub;
    double fl = kl*x+cross*y+l.stop*l.plank;
    double fr = kr*y+cross*x+r.stop*r.plank;
    u = kl+l.stop;
    v = kr+r.stop;
    inv = 1./(u*v-cross*cross);
    matrix[j][j] += v*inv;
    matrix[j+1][j+1] += u*inv;
    matrix[j][j+1] -= cross*inv;
    matrix[j+1][j] -= cross*inv;
    matrix[j][4] = (v*fl-cross*fr)*inv;
    matrix[j+1][4] = (u*fr-cross*fl)*inv;
}

// The support matrix is symmetric positive definite. All pivots are positive
// because every diagonal includes finite damper or tyre compliance.
inline void solve(double (&a)[4][5], double (&x)[4]) {
    for (int r=0;r<3;++r) {
        for (int j=r+1;j<4;++j) {
            double factor = a[j][r]/a[r][r];
            for (int i=r+1;i<5;++i) a[j][i] -= factor*a[r][i];
        }
    }
    for (int j=3;j>=0;--j) {
        double v = a[j][4];
        for (int i=j+1;i<4;++i) v -= a[j][i]*x[i];
        x[j] = v/a[j][j];
    }
}

// Backward Euler in world height. Eliminate the four hub velocities.
// Solve the remaining four reactions jointly, including unilateral floor stops.
// An active-set change re-solves this same instant, never advances the clock.
template<bool Coupled, bool Preview=false>
inline Motion suspension(const Machine& m, Body& b, const Road& road, const Axes& e,
                         const Patch (&p)[4], Air air, bool stable_spin, double (&load)[4], Output& out,
                         Motion tyre_delta={}) {
    constexpr double tyreK = Coupled ? 341000. : 310000.;
    constexpr double tyreD = 1100.+H*tyreK, floorD = H*1100000.;
    double speed = sqrt(b.v.dot(b.v));
    Vec wind = b.v*(-air.drag/max(.01,speed));
    Vec force = wind-e.z*(air.front+air.rear)-Up*(G*m.sprung());
    Vec air_moment = e.x*air.roll+e.y*(m.axle(0)*air.front+m.axle(2)*air.rear);
    Vec L = e.momentum(b.w);
    Motion free{b.v+accelerate(m,force)*H,{}};
    if (stable_spin && H*H*b.w.dot(b.w)>.2*.2) {
        // Above 0.2 rad/substep, freeze L and use midpoint velocity so
        // gyroscopic torque does no work. For A = spin, A^3 = -c A.
        auto spin = [&](Vec w) { return e.inverse(L.cross(w))*(.5*H); };
        Vec d = spin(b.w);
        double c = .25*H*H*L.dot(e.momentum(L))/(e.inertia.x*e.inertia.y*e.inertia.z);
        free.omega = b.w+(d+spin(d))*(2./(1.+c))+e.inverse(air_moment)*H;
    } else {
        free.omega = b.w+e.inverse(air_moment-b.w.cross(L))*H;
    }
    Corner c[4]{};
    double k[4][4], reaction[4];
    for (int j=0;j<4;++j) {
        const auto& wheel = b.wheel[j];
        auto& a = c[j];
        a.lever = p[j].arm.cross(Up);
        a.inverse = e.inverse(a.lever);
        bool linked = p[j].axis.dot(p[j].axis)>.5;
        double stroke = linked ? p[j].travel : wheel.z-(b.p.z+p[j].arm.z);
        double stop = stroke<-.035 ? 140000. : stroke>.041 ? 400000. : 0.;
        double spring = m.weight(j)-m.hub_mass(j)*G+m.spring*stroke+
                        stop*(stroke-clamp(stroke,-.035,.041));
        a.damper = m.damping[j/2]+H*(m.spring+stop);
        if (linked) {
            // Virtual work through the pushrod and rocker. The configured
            // rates are wheel rates at static height, not rates at the shock.
            spring += m.spring*(p[j].compression*p[j].ratio-stroke);
            spring += m.damping[j/2]*p[j].ratio*p[j].shock_speed;
            a.damper = (m.damping[j/2]+H*m.spring)*sq(p[j].ratio)+H*stop;
        }
        double free_z = free.velocity.z+free.omega.dot(a.lever);
        if constexpr (Coupled) {
            free_z = free_z+tyre_delta.velocity.z+tyre_delta.omega.dot(a.lever);
            a.preload = spring;
            a.stroke = stroke;
            a.free_z = free_z;
        } else a.preload = spring/a.damper-free_z;
        a.road = m.weight(j)+tyreK*(p[j].height-p[j].flat-wheel.z)+tyreD*p[j].rise;
        a.plank = p[j].rise-p[j].gap/H-free_z;
        a.grounded = a.road>tyreD*wheel.dz;
        a.bottomed = a.plank>0.;
        for (int i=0;i<=j;++i)
            k[i][j] = k[j][i] = H*(1./m.sprung()+a.lever.dot(c[i].inverse));
    }
    if constexpr (Coupled) {
        axle(m,c[0],c[1]);
        axle(m,c[2],c[3]);
    }
    for (int pass=0;pass<3;++pass) {
        double matrix[4][5];
        for (int j=0;j<4;++j) {
            auto& a = c[j];
            double den = m.hub_mass(j)+(a.grounded ? H*tyreD : 0.);
            a.mobility = H/den;
            a.free_hub = (m.hub_mass(j)*(b.wheel[j].dz-H*G)+H*(a.grounded ? a.road : 0.))/den;
            a.stop = a.bottomed ? floorD : 0.;
            for (int i=0;i<4;++i) matrix[j][i] = k[j][i];
            if constexpr (!Coupled) {
                a.spring = 1./(1./a.damper+a.mobility);
                a.support = a.spring+a.stop;
                a.rhs = a.spring*(a.preload+a.free_hub)+a.stop*a.plank;
                matrix[j][j] += 1./a.support;
                matrix[j][4] = a.rhs/a.support;
            }
        }
        if constexpr (Coupled) {
            support_pair(c[0],c[1],0,matrix);
            support_pair(c[2],c[3],2,matrix);
        }
        solve(matrix,reaction);
        bool changed = false;
        for (int j=0;j<4;++j) {
            auto& a = c[j];
            double dz = 0., spring;
            if constexpr (Coupled) {
                for (int i=0;i<4;++i) dz += k[j][i]*reaction[i];
                spring = reaction[j]-a.stop*(a.plank-dz);
            } else {
                dz = (a.rhs-reaction[j])/a.support;
                spring = a.spring*(a.preload+a.free_hub-dz);
            }
            a.support = dz;
            a.spring = spring;
            double hub = a.free_hub-a.mobility*spring;
            bool ground = a.road>tyreD*hub, bottom = a.plank>dz;
            changed |= ground!=a.grounded || bottom!=a.bottomed;
            if (pass<2) {
                a.grounded = ground;
                a.bottomed = bottom;
            }
        }
        if (!changed) break;
    }

    Vec correction{}, torque{};
    for (int j=0;j<4;++j) {
        auto& a = c[j];
        Wheel& wheel = b.wheel[j];
        double dz = a.support, spring = a.spring;
        double stop = max(0.,a.stop*(a.plank-dz));
        double hub = a.free_hub-a.mobility*spring;
        double normal = a.grounded ? max(0.,a.road-tyreD*hub) : 0.;
        load[j] = normal/p[j].n.z;
        if constexpr (!Preview) {
            wheel.dz = hub;
            wheel.z += H*hub;
            out.load[j] = load[j];
            out.gap[j] = p[j].gap;
            out.lifted += (normal==0.);
            out.bottom += stop/Steps;
        }
        // Horizontal reactions follow each wheel's own inclined road normal.
        Vec f = Up*(spring+stop)+p[j].n.horizontal()*((normal+stop)/p[j].n.z);
        if (stop>0.) {
            Vec v = free.at(p[j].arm);
            Vec tangent = v-p[j].n*v.dot(p[j].n);
            f = f-tangent*(.32*stop/sqrt(tangent.dot(tangent)+1.));
        }
        correction = correction+f;
        torque = torque+p[j].arm.cross(f);
    }
    if constexpr (!Preview) out.resistance += (air.drag/m.mass+G*road.f.z)/Steps;
    return {free.velocity+accelerate(m,correction)*H,free.omega+e.inverse(torque)*H};
}

} // namespace grip20
