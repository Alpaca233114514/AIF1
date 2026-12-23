#pragma once
#include "body.hpp"

namespace grip20 {

inline void shed(Body& b,const Input& a) {
    if (!a.active) {
        b.samples=0.;
        return;
    }
    if (!b.ready || abs(b.s-a.s)>15.) b.samples=0.;
    int next=(int(b.head)+1)%History;
    b.trail[next]={a.s,a.left,a.speed,a.yaw,(1.-.5*a.damage)*(1.-.35*b.damage[1])*(a.straight ? .78 : 1.)};
    b.head=next;
    b.samples=min(double(History),b.samples+1.);
}

// A wake is shed where the car actually drove. Advect it downstream at
// 15 percent of the car speed. Lookup uses arc distance, including the seam.
inline Plume plume(const Body& b,double gap) {
    int index=int(b.head);
    Plume at=b.trail[index];
    double target=at.s-.85*gap;
    for (int k=1;k<b.samples;++k) {
        index=index ? index-1 : History-1;
        const Plume& older=b.trail[index];
        if (older.s<=target && at.s>older.s) {
            double t=clamp((target-older.s)/(at.s-older.s),0.,1.);
            return {target,older.left+t*(at.left-older.left),older.speed+t*(at.speed-older.speed),
                    older.yaw+t*(at.yaw-older.yaw),older.strength+t*(at.strength-older.strength)};
        }
        at=older;
    }
    // Existing moving grids may start with no history. Fade a stale column
    // after the finite history has filled, including for a stopped leader.
    if (b.samples==History) at.strength*=clamp(1.-(at.s-target)/15.,0.,1.);
    return at;
}

struct Exposure {
    double first=0., second=0.;
    void sample(double v) {
        second=max(second,min(first,v));
        first=max(first,v);
    }
    // Strongest two columns mix with diminishing returns independent of seat order.
    double combine() const { return first+.45*(1.-first)*second; }
};

inline void wakes(Input* cars,Body* bodies,int n) {
    for (int i=0;i<n;++i) shed(bodies[i],cars[i]);
    for (int i=0;i<n;++i) {
        Input& a=cars[i];
        if (!a.active) continue;
        Exposure left,right,rear,tow;
        a.relief=0.;
        for (int j=0;j<n;++j) {
            if (j==i || !cars[j].active) continue;
            if (a.paired(j)) continue;
            const Input& other=cars[j];
            double gap=other.s-a.s;
            if (a.lap && abs(gap)>.5*a.lap) gap-=std::nearbyint(gap/a.lap)*a.lap;
            if (gap<=-18. || gap>=86.) continue;
            double speed=sq(clamp(min(a.speed,other.speed)/40.,0.,1.));
            if (gap<=0.) {
                double push=speed*min(1.,-gap/5.4)*clamp((18.+gap)/12.,0.,1.);
                a.relief=max(a.relief,push*max(0.,1.-abs(a.left-other.left)/2.8));
                continue;
            }
            if (!speed) continue;
            Plume air=plume(bodies[j],gap);
            double slip=std::sin(air.yaw);
            double width=1.45+.021*gap+.45*abs(slip);
            double d=a.left-air.left+slip*min(2.,.09*gap);
            double level=speed*air.strength*min(1.,gap/5.4)*clamp(air.speed/40.,0.,1.)
                         *clamp((86.-gap)/28.,0.,1.);
            double intensity=level/(1.+sq(gap/27.));
            auto deficit=[&](double u) { return intensity*max(0.,1.-sq(u/(2.4*width)))/(1.+sq(u/width)); };
            double yaw=std::sin(a.yaw);
            left.sample(deficit(d+1.7*yaw+.72));
            right.sample(deficit(d+1.7*yaw-.72));
            rear.sample(.72*deficit(d-1.7*yaw));
            tow.sample(level*max(0.,1.-sq(d/(2.*width)))/((1.+sq(gap/36.))*(1.+sq(d/width))));
        }
        a.draft=tow.combine();
        a.dirty_l=left.combine();
        a.dirty_r=right.combine();
        a.dirty_rear=rear.combine();
    }
}

} // namespace grip20
