#pragma once
#include "power.hpp"

namespace grip20 {

// Normalized film depth at longitudinal stations and three lateral lanes.
// All cars query the same immutable field for the entire 100 ms tick.
inline double depth(const Rules& r,const Patch& p) {
    double f=p.station*r.cells_per_m;
    if (!(f>=-2.e9 && f<=2.e9)) return 0.;
    int i=int(std::floor(f));
    f-=i;
    double d=min(1.,abs(p.lane));
    auto row=[&](int j) {
        const double* water=r.water[(j%64+64)%64];
        return water[1]+d*(water[p.lane>0. ? 2 : 0]-water[1]);
    };
    return (1.-f)*row(i)+f*row(i+1);
}

inline double wet_grip(const Input& a,const Patch& patch,int j,double speed,double bearing,Output& out) {
    double w=patch.water;
    // A grooved tyre exchanges contact area on dry tarmac for drainage.
    // Both the wet advantage and the critical speed fall with tread depth.
    bool full=a.kind==6.;
    double grooves=a.kind<5. ? 0. : .14+.86*clamp(a.life[j],0.,1.);
    double slick=1.-.43*w-.12*min(1.,w/.35);
    double grooved=full ? 1.+.155*clamp((w-.14)/.55,0.,1.)
                        : 1.+.058*min(1.,w/.25)-.26*max(0.,w-.41);
    double capacity=slick+(grooved-slick)*grooves;
    double critical=22.+grooves*(full ? 47. : 28.)+4.*clamp(bearing/3500.,0.,2.);
    double planing=clamp((w*sq(speed/critical)-.8)*.30,0.,.55);
    out.aquaplane[j]=max(out.aquaplane[j],planing);
    out.water[j]+=w/Steps;
    return capacity*(1.-planing);
}
} // namespace grip20
