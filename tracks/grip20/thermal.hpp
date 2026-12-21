#pragma once
#include "body.hpp"

namespace grip20 {

constexpr double DiscCapacity=3200.;  // J/K, effective disc and pad pair
inline double brake_factor(double disc) {
    return 1.-.20*clamp((220.-disc)/200.,0.,1.)-.47*clamp((disc-820.)/350.,0.,1.);
}

// Store the total missing tread and its first two angular moments. Two
// lock-ups half a revolution apart cancel imbalance, never material loss.
inline void deposit(Wheel& w,double amount) {
    amount=min(1.-w.flat,amount);
    if (amount<=0.) return;
    double x=std::cos(w.angle),y=std::sin(w.angle);
    w.flat+=amount;
    w.flat_x+=amount*x;
    w.flat_y+=amount*y;
    w.flat_x2+=amount*(x*x-y*y);
    w.flat_y2+=amount*2.*x*y;
}

// Each mechanism requires both the appropriate tyre condition and contact.
// Surface tearing can clean up. Belt separation and local material lost to
// a stopped wheel persist until a tyre change.
inline void tread(Wheel& w,const Input& a,const Patch& p,int j,double speed,
                  double load,double slip,double work,Output& out) {
    if (load<=0.) return;
    double bearing=clamp(load/3200.,0.,2.);
    double cold=clamp((a.optimum-6.-a.skin[j])/24.,0.,1.);
    double hot=clamp((a.core[j]-a.optimum-13.)/22.,0.,1.);
    double shear=min(1.,work/700.);
    double distance=H*speed;
    double stopped=clamp(1.-abs(Radius*w.omega)/max(1.,speed*.24),0.,1.);
    if (speed>6. && slip<-.7*speed && stopped>0. && a.pedal<0.) {
        deposit(w,stopped*min(.06,work/150000.));
    }
    double tearing=cold*shear*min(1.,bearing);
    if (a.rolling_cleanup && a.kind<=3.) {
        // 冷胎滚动仍可磨掉已有胶粒。 Cold rolling still removes existing grains.
        double cleanup=(1.-.65*cold)*(1.-shear)*min(1.,bearing)*w.grain;
        w.grain=clamp(w.grain+distance*(.00022*tearing-.00055*cleanup),0.,1.);
    } else {
        double cleanup=(1.-cold)*(1.-shear)*min(1.,bearing);
        w.grain=clamp(w.grain+distance*(.0018*tearing-.00055*cleanup),0.,1.);
    }
    w.blister=min(1.,w.blister+distance*.00036*hot*bearing*(.25+.75*shear));
    double grooves=p.dynamic && a.kind>=5. ? (a.kind==6. ? .9 : .36)*(1.-p.water) : 0.;
    out.exchange[j]+=H*grooves*bearing*min(1.,speed/34.)*1.6;
    out.wear[j]+=(.45*w.flat+.3*w.grain+.8*w.blister+grooves)/Steps;
}

inline void discs(Body& b,const Input& a,const Patch (&p)[4],double speed,
                  const double (&work)[4],double stored,Output& out,bool coupled) {
    double recovered=1000.*stored/max(.001,work[2]+work[3]);
    for (int j=0;j<4;++j) {
        auto& w=b.wheel[j];
        double heat=work[j]*(j<2 ? 1. : max(0.,1.-recovered));
        out.brake_j[j]+=heat;
        double wake=j%2 ? a.dirty_r : a.dirty_l;
        double water=p[j].water;
        double cooling=.004+.00035*speed*(1.-.48*wake)+.004*sq(w.disc/800.)+.02*water;
        // 前轮盘毂等效热导，单位 W/K。 Effective front disc-to-hub conductance in W/K.
        double conductance=a.front_conduction && j<2 && a.kind<=3. ? 6.2 : 1.6;
        double flow=H*conductance*(w.disc-(coupled ? a.core[j] : a.skin[j]));
        w.disc+=(heat-flow)/DiscCapacity-H*cooling*(w.disc-24.);
        // Water/groove terms are surface temperature changes in K. Keep
        // brake-to-wheel heat in joules until the carcass balance is applied.
        double wet = H*water*(a.skin[j]-24.)*(.016+.0005*speed);
        if (coupled) {
            out.disc_transfer[j]+=flow;
            out.exchange[j]-=wet;
        } else out.exchange[j]+=flow/8500.-wet;
    }
}

} // namespace grip20
