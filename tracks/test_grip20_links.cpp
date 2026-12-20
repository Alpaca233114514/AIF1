// Direct joint constraints and interpolation over all suspension travel.
#include "grip20/running_gear.hpp"
#include "grip20/thermal.hpp"
#include <cassert>
#include <limits>

int main() {
    using namespace grip20;
    using namespace grip20::linkage;
    const double nan=std::numeric_limits<double>::quiet_NaN();
    assert(pose(0,nan,0.).ratio==0.);
    assert(pose(0,0.,nan).ratio==0.);
    Wheel w{};
    const double pi=std::acos(-1.);
    deposit(w,.3);
    w.angle=pi;
    deposit(w,.3);
    assert(w.flat==.6 && abs(w.flat_x)<1.e-12 && w.flat_x2>.59);
    double second=radial_loss(w);
    w.angle=0.;
    assert(abs(second-radial_loss(w))<1.e-12);
    w.angle=.5*pi;
    assert(radial_loss(w)<.6*second);
    w.omega=2.*pi/H;
    assert(abs(radial_loss(w)-.0018*.375*w.flat)<1.e-12);
    for (int j:{0,2}) {
        Geometry g(j==0);
        for (int mm=-65;mm<=65;++mm) for (int k=-55;k<=55;++k) {
            double stroke=.001*mm, steer=j ? 0. : .01*k;
            Assembly a=solve(g,stroke,steer);
            Pose p=pose(j,stroke,steer);
            auto same=[](Vec x,Vec y) { assert(abs(length(x)-length(y))<1.e-10); };
            for (Vec pivot:{Vec{.11,0,0},Vec{-.11,0,0}}) {
                same(a.bottom-g.lower_axis-pivot,g.lower-g.lower_axis-pivot);
                same(a.top-g.upper_axis-pivot,g.upper-g.upper_axis-pivot);
            }
            same(a.top-a.bottom,g.upper-g.lower);
            same(a.joint-rack_at(g,steer),g.tie-g.rack);
            assert(abs(rack_at(g,steer).y+rack_at(g,-steer).y-2.*g.rack.y)<1.e-12);
            if (!j && k>15 && !mm) assert(p.toe>-pose(j,stroke,-steer).toe);
            Vec rocker=intersection(g.pivot,g.rod(a.bottom),g.rocker,g.rod(g.lower));
            same(rocker-g.pivot,g.rocker-g.pivot);
            same(rocker-g.rod(a.bottom),g.rocker-g.rod(g.lower));
            assert(abs(a.hub.z-Radius-stroke)<1.e-10);
            assert(abs(p.x-a.hub.x)<.000015);
            assert(abs(p.y+HalfTrack-a.hub.y)<.000015);
            assert(abs(p.toe-std::atan2(-a.axis.x,a.axis.y))<.00004);
            assert(abs(p.camber+std::asin(a.axis.z))<.00004);
            assert(p.ratio>.85 && p.ratio<1.1);
        }
    }
}
