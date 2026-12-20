#pragma once
#include "body.hpp"

namespace grip20::linkage {

// Right-handed coordinates at the static axle: forward, outboard, height.
// Each arm has two inboard joints on a common X-axis. Mirroring the solved
// left corner also mirrors the commanded rack displacement.
struct Geometry {
    Vec lower_axis, upper_axis, lower, upper, tie, rack;
    Vec pivot, rocker, shock, damper;
    double camber;

    explicit Geometry(bool front):
        lower_axis{0,.209,front ? .196 : .200},
        upper_axis{0,.287,front ? .429 : .445},
        lower{.012,.747,.183}, upper{front ? -.019 : .004,.705,.474},
        tie{-.120,front ? .694 : .744,.233}, rack{-.103,.231,front ? .231 : .241},
        pivot{0,.230,.522}, rocker{0,.354,.604}, shock{0,.216,.625},
        damper{0,.034,.640}, camber(front ? .027 : .019) {}
    Vec rod(Vec point) const { return lower_axis+(point-lower_axis)*.84; }
    Vec spindle() const { return {0.,std::cos(camber),std::sin(camber)}; }
};

inline double yz2(Vec p) { return sq(p.y)+sq(p.z); }
inline double length(Vec p) { return sqrt(p.dot(p)); }
inline Vec rotate_x(Vec p,double angle) {
    double c=std::cos(angle), s=std::sin(angle);
    return {p.x,c*p.y-s*p.z,s*p.y+c*p.z};
}

// Select the assembly branch with the upright above the lower ball joint.
// The arm and upright both have fixed longitudinal offsets.
inline Vec intersection(Vec origin, Vec centre, Vec ref, Vec ref_centre) {
    Vec d=centre-origin;
    double u=yz2(d), r=yz2(ref-origin);
    double t=(r+u-yz2(ref-ref_centre))/(2.*u);
    double h=sqrt(max(0.,r/u-t*t));
    return {ref.x,origin.y+t*d.y-h*d.z,origin.z+t*d.z+h*d.y};
}

struct Assembly {
    Vec bottom, top, joint, hub, axis;
    double shock;
};
struct Pose {
    double x,y,toe,camber,compression,ratio,dx,dy;
    double rack_x,rack_y,rack_shock;
    Pose mix(const Pose& b, double a) const {
        auto blend=[a](double l, double r){ return l+a*(r-l); };
        return {blend(x,b.x),blend(y,b.y),blend(toe,b.toe),blend(camber,b.camber),
                blend(compression,b.compression),blend(ratio,b.ratio),blend(dx,b.dx),blend(dy,b.dy),
                blend(rack_x,b.rack_x),blend(rack_y,b.rack_y),blend(rack_shock,b.rack_shock)};
    }
};

constexpr Vec Neutral{0,HalfTrack,Radius};
inline Assembly assemble(const Geometry& g, double rise, double steer) {
    Vec l=g.lower;
    l.z+=rise;
    l.y=g.lower_axis.y+sqrt(yz2(g.lower-g.lower_axis)-sq(l.z-g.lower_axis.z));
    Vec u=intersection(g.upper_axis,l,g.upper,g.lower);
    Vec pin=g.upper-g.lower, moved=u-l;
    double lean=std::atan2(pin.y*moved.z-pin.z*moved.y,pin.y*moved.y+pin.z*moved.z);
    Quat q=Quat::axis({1,0,0},lean)*Quat::axis(pin.unit(),steer);
    Vec arm=intersection(g.pivot,g.rod(l),g.rocker,g.rod(g.lower));
    Vec a=g.rocker-g.pivot, b=arm-g.pivot;
    double bell=std::atan2(a.y*b.z-a.z*b.y,a.y*b.y+a.z*b.z);
    double compression=length(g.shock-g.damper)-length(g.pivot+rotate_x(g.shock-g.pivot,bell)-g.damper);
    return {l,u,l+q.rotate(g.tie-g.lower),l+q.rotate(Neutral-g.lower),q.rotate(g.spindle()),compression};
}

// Calibrate the centred rack at nominal ride height. The left and right
// endpoints must translate by exactly the same distance in chassis axes.
// The steering arms and tie rods determine both actual kingpin angles.
inline Vec rack_at(const Geometry& g, double steer) {
    if (!steer) return g.rack;
    auto endpoint=[&](double tangent) {
        double target=std::atan2(tangent,1.-tangent*HalfTrack/Wheelbase);
        Vec p=assemble(g,0.,target).joint;
        return p.y-sqrt(sq(length(g.tie-g.rack))-sq(p.x-g.rack.x)-sq(p.z-g.rack.z));
    };
    double t=std::tan(steer);
    return g.rack+Vec{0.,.5*(endpoint(t)-endpoint(-t)),0.};
}

inline Assembly solve(const Geometry& g,double travel,double steer) {
    Vec rack=rack_at(g,steer);
    double rod=length(g.tie-g.rack), dz=travel, angle=steer;
    for (int it=0;it<5;++it) {
        Assembly a=assemble(g,dz,angle);
        double z=a.hub.z-Radius-travel, tie=length(a.joint-rack)-rod;
        if (std::abs(z)+std::abs(tie)<1.e-12) return a;
        constexpr double eps=1.e-6;
        Assembly l=assemble(g,dz+eps,angle), r=assemble(g,dz,angle+eps);
        double zz=(l.hub.z-a.hub.z)/eps, zt=(r.hub.z-a.hub.z)/eps;
        double tz=(length(l.joint-rack)-rod-tie)/eps, tt=(length(r.joint-rack)-rod-tie)/eps;
        double det=zz*tt-zt*tz;
        dz-=(tt*z-zt*tie)/det;
        angle-=(zz*tie-tz*z)/det;
    }
    return assemble(g,dz,angle);
}

// Geometry is common across constructors. Solve once per library, including
// the pushrod/rocker motion ratio. No Newton iterations in the race loop.
constexpr int Rows=40, Columns=96;
constexpr double Stroke=.065, Lock=.55;

template<int N> struct Table {
    Pose row[Rows+1][N+1];
    explicit Table(bool front) {
        Geometry g(front);
        constexpr double h=1.e-5;
        double scale=(solve(g,h,0.).shock-solve(g,-h,0.).shock)/(2.*h);
        for (int i=0;i<=Rows;++i) {
            double s=(2.*i/Rows-1.)*Stroke;
            for (int j=0;j<=N;++j) {
                double angle=front ? (2.*j/N-1.)*Lock : 0.;
                Assembly a=solve(g,s,angle);
                Assembly plus=solve(g,s+h,angle), minus=solve(g,s-h,angle);
                row[i][j]={a.hub.x,a.hub.y-HalfTrack,std::atan2(-a.axis.x,a.axis.y),
                           -std::asin(a.axis.z),a.shock/scale,(plus.shock-minus.shock)/(2.*h*scale),
                           (plus.hub.x-minus.hub.x)/(2.*h),(plus.hub.y-minus.hub.y)/(2.*h),0.,0.,0.};
                if (front) {
                    auto left=solve(g,s,angle+h), right=solve(g,s,angle-h);
                    auto& p=row[i][j];
                    p.rack_x=(left.hub.x-right.hub.x)/(2.*h);
                    p.rack_y=(left.hub.y-right.hub.y)/(2.*h);
                    p.rack_shock=(left.shock-right.shock)/(2.*h*scale);
                }
            }
        }
    }
    Pose operator()(double stroke,double steer) const {
        double a=clamp(.5*Rows*(stroke/Stroke+1.),0.,double(Rows));
        double b=clamp(.5*N*(steer/Lock+1.),0.,double(N));
        // A failed state is rejected by the stepper. Never convert NaN to an index.
        if (!(a>=0. && b>=0.)) return {};
        int i=min(Rows-1,int(a)), j=min(N-1,int(b));
        Pose low=row[i][j].mix(row[i+1][j],a-i);
        if constexpr (N==1) return low;
        return low.mix(row[i][j+1].mix(row[i+1][j+1],a-i),b-j);
    }
};

inline Pose pose(int wheel,double travel,double steer) {
    static const Table<Columns> front(true);
    static const Table<1> rear(false);
    return wheel<2 ? front(travel,steer) : rear(travel,0.);
}
} // namespace grip20::linkage
