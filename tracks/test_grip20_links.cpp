// Direct joint constraints and interpolation over all suspension travel.
#include "grip20/running_gear.hpp"
#include "grip20/thermal.hpp"
#include <cassert>
#include <limits>

void test_graining() {
    using namespace grip20;
    Input a{};
    a.kind=3.;
    a.optimum=101.;
    a.skin[0]=65.;
    auto run=[&](int metres,double work,double initial=0.) {
        Wheel w{};
        Output out{};
        w.grain=initial;
        for (int i=0;i<metres;++i) tread(w,a,Patch{},0,40.,3200.,0.,work,out);
        return w.grain;
    };
    assert(run(600,700.)==1.);
    a.rolling_cleanup=1.;
    assert(run(600,700.)<.15 && run(5000,700.)==1.);
    double cold=run(3000,0.,1.);
    assert(cold>.5 && cold<.6);
    double steady=run(20000,70.);
    assert(steady>.1 && steady<.15);
    a.skin[0]=101.;
    assert(run(3000,0.,1.)<cold && run(3000,700.)==0.);
    a.skin[0]=65.;
    a.kind=6.;
    assert(run(600,700.)==1.);
}

void test_disc_transfer() {
    using namespace grip20;
    Body old{}, current{};
    Input a{};
    Patch patches[4]{};
    double work[4]{};
    Output ref{}, out{};
    a.kind=3.;
    for (int j=0;j<4;++j) {
        old.wheel[j].disc=current.wheel[j].disc=j==1 ? 40. : 500.;
        a.core[j]=80.;
    }
    discs(old,a,patches,50.,work,0.,ref,true);
    a.front_conduction=1.;
    discs(current,a,patches,50.,work,0.,out,true);
    assert(out.disc_transfer[0]>ref.disc_transfer[0]);
    assert(out.disc_transfer[1]<ref.disc_transfer[1]);
    for (int j=0;j<4;++j) {
        double extra=out.disc_transfer[j]-ref.disc_transfer[j];
        assert(abs(extra-DiscCapacity*(old.wheel[j].disc-current.wheel[j].disc))<1.e-8);
        if (j>=2) assert(extra==0.);
    }
}

int main() {
    test_disc_transfer();
    test_graining();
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
