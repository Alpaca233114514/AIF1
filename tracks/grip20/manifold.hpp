#pragma once
#include "impact.hpp"

namespace grip20::collision {

// A follower can push a car back into another contact that was already
// resolved. Keep the original normal for the remainder of this tick. In a
// compression wave, reselecting the shortest axis through a thin wing can
// otherwise turn a fore-aft overlap into fictitious vertical displacement.
inline const Box* touching(const Hull& hull,int part,Vec dir,Vec ref) {
    const Box* best=nullptr;
    double score=-1.e9;
    for (int i=0;i<hull.count;++i) {
        const Box& x=hull.box[i];
        if (x.part!=part) continue;
        Vec rel=x.c-ref;
        double reach=rel.dot(dir)+x.radius(dir);
        double value=reach-.25*max(0.,rel.dot(rel)-sq(rel.dot(dir)));
        if (value>score) { best=&x; score=value; }
    }
    return best;
}

inline void shift(const Circuit& track,Body& b,Output& out,Vec distance,Vec push,const ContactMass& mass,int step) {
    Road r=track.at(b.s);
    double previous=b.s;
    b.p=b.p+distance;
    b.s=clamp(b.s+r.along(b.p),out.path3d[step-1].s,out.path3d[step-1].s+H*120.);
    r=track.at(b.s);
    b.left=track.coupled ? r.offset(b.p) : clamp(r.offset(b.p),-r.wall_r,r.wall_l);
    b.p=r.position(b.left,r.n.dot(b.p-r.p));
    b.v=b.v+push*mass.inverse;
    b.w=b.w+mass.spin(push);
    speed_limit(b.v,r,track.speed_guard);
    b.speed=planar(b.v,r);
    b.side=clamp(b.v.dot(r.l),-b.speed,b.speed);
    for (auto& w:b.wheel) w.z+=b.p.z-out.path3d[step].p.z;
    out.path3d[step]=b.knot();
    out.travel_m=max(0.,out.travel_m+b.s-previous);
    out.path[step-1][0]=b.s;
    out.path[step-1][1]=b.left;
    out.path[step-1][2]=b.speed;
}

inline void settle(const Circuit& track,const Machine* m,Body* b,Output* y,Impact* events,int count,int step) {
    // Project only remaining overlaps. Do not add restitution or create a
    // second sporting event. Position repair never becomes kinetic energy.
    for (int pass=0;pass<16 && count;++pass) {
        double worst=0.;
        for (int k=0;k<count;++k) {
            Impact& e=events[pass%2 ? k : count-1-k];
            int i=int(e.a), j=int(e.b);
            if (y[i].terminal || y[j].terminal || y[i].rollover || y[j].rollover) continue;
            Knot p=b[i].knot(), q=b[j].knot();
            Vec n=e.normal;
            Hull u(p,m[i],b[i],y[i]),v(q,m[j],b[j],y[j]);
            const Box* a=touching(u,int(e.part_a),n*(-1.),q.p);
            const Box* d=touching(v,int(e.part_b),n,p.p);
            if (!a || !d) continue;
            double penetration=a->radius(n)+d->radius(n)-(a->c-d->c).dot(n);
            if (penetration<.0002) continue;
            Vec x=(a->support(n*(-1.),d->c)+d->support(n,a->c))*.5;
            ContactMass first(p,m[i],x),second(q,m[j],x);
            double closing=max(0.,(second.velocity-first.velocity).dot(n));
            double impulse=closing/n.dot(first.response(n)+second.response(n));
            double fraction=first.inverse/(first.inverse+second.inverse);
            Vec separate=n*min(.45,penetration+Skin);
            worst=max(worst,penetration);
            shift(track,b[i],y[i],separate*fraction,n*impulse,first,step);
            shift(track,b[j],y[j],separate*(fraction-1.),n*(-impulse),second,step);
            e.impulse+=impulse;
        }
        if (worst<.0005) break;
    }
}
} // namespace grip20::collision
