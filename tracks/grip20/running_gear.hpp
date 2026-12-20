#pragma once
#include "links.hpp"

namespace grip20 {

// Smooth local radial depression. Integrate the two harmonics over the
// actual sweep, so a fast wheel cannot create a stationary alias.
inline double radial_loss(const Wheel& w) {
    if (w.flat==0.) return 0.;
    double d=.5*H*w.omega;
    double x=std::cos(w.angle+d),y=std::sin(w.angle+d);
    double s=abs(d)<1.e-5 ? 1. : std::sin(d)/d;
    double first=x*w.flat_x+y*w.flat_y;
    double second=(x*x-y*y)*w.flat_x2+2.*x*y*w.flat_y2;
    return .0018*max(0.,.375*w.flat+.5*first*s+.125*second*s*std::cos(d));
}

inline Patch running_gear(const Circuit& track,const Body& b,const Road& r,
                          const Machine& m,const Axes& e,int j,double steer_rate,Output& out) {
    const Wheel& w=b.wheel[j];
    double side=j%2 ? -1. : 1.;
    Vec base=e.arm(m,j);
    double stroke=w.z-(b.p.z+base.z);
    auto link=linkage::pose(j,stroke,side*b.steer);
    Vec shift=e.x*link.x+e.y*(side*link.y);
    double rate=w.dz-(b.v+b.w.cross(base)).z;
    double command_rate=side*steer_rate;
    Vec scrub=e.x*(link.dx*rate+link.rack_x*command_rate)
             +e.y*(side*(link.dy*rate+link.rack_y*command_rate));
    Patch p=ground(track,b,r,m,e,j,shift,scrub);
    p.travel=stroke;
    p.compression=link.compression+(stroke-clamp(stroke,-linkage::Stroke,linkage::Stroke))*link.ratio;
    p.ratio=link.ratio;
    p.shock_speed=link.rack_shock*command_rate;
    double toe=side*link.toe;
    p.axis=(e.y*std::cos(toe)-e.x*std::sin(toe))*std::cos(link.camber)
           -e.z*(side*std::sin(link.camber));
    p.flat=radial_loss(w);
    out.toe[j]=toe;
    out.camber[j]=link.camber;  // relative to chassis; the tyre uses the road normal
    out.dx[j]=link.x;
    out.dy[j]=side*link.y;
    out.shock[j]=p.compression;
    out.transfer[j]=p.ratio;
    return p;
}
} // namespace grip20
