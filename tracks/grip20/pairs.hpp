#pragma once
#include "manifold.hpp"

namespace grip20::collision {

inline Knot at(const Output& y,double time) {
    int k=min(Steps-1,int(time*Steps));
    return mix(y.path3d[k],y.path3d[k+1],time*Steps-k);
}

inline bool nearby(const Input& a,const Input& b,int other) {
    if (a.paired(other)) return false;
    double ds=abs(a.s-b.s);
    if (a.lap) ds=abs(ds-std::nearbyint(ds/a.lap)*a.lap);
    // Even an extreme speed difference cannot close this gap inside one tick.
    return ds<20.;
}

inline bool ahead(const Input& a,const Input& b) {
    if (a.s!=b.s) return a.s>b.s;
    if (a.left!=b.left) return a.left>b.left;
    return a.speed>b.speed;
}

inline bool precedes(const Impact& x,const Impact& y,const Input* a) {
    // A simultaneous chain is ordered by its physical locations, independent
    // of the order in which the drivers were registered.
    return x.b==y.b ? ahead(a[int(x.a)],a[int(y.a)]) : ahead(a[int(x.b)],a[int(y.b)]);
}

inline bool candidate(const Machine* m,const Input* a,const Body* b,const Output* y,
                      int i,int j,double start,double end,Impact& event,int step) {
    const auto& f=y[i];
    const auto& g=y[j];
    end=min({end,a[i].until,a[j].until});
    if (f.rollover) end=min(end,f.rollover);
    if (g.rollover) end=min(end,g.rollover);
    if (f.terminal) end=min(end,f.terminal);
    if (g.terminal) end=min(end,g.terminal);
    if (start>=end) return false;
    for (int k=int(start*Steps);k<step;++k) {
        double lo=max(start,double(k)/Steps);
        if (lo>=end) return false;
        const Knot& r=f.path3d[k+1];
        const Knot& s=g.path3d[k+1];
        Knot p=lo*Steps==k ? f.path3d[k] : at(f,lo);
        Knot q=lo*Steps==k ? g.path3d[k] : at(g,lo);
        Vec delta=p.p-q.p, move=(r.p-s.p)-delta;
        Vec closest=delta+move*clamp(-delta.dot(move)/max(1.e-12,move.dot(move)),0.,1.);
        // The enclosing sphere also rejects vertically separated roads.
        if (closest.dot(closest)>sq(5.95)) continue;
        // Keep the same list of parts at both ends of a sweep. A future
        // barrier strike in the predictor cannot erase a prior wing contact.
        Hull first(p,m[i],b[i],f,lo), second(q,m[j],b[j],g,lo);
        Hull last(r,m[i],b[i],f,lo), other(s,m[j],b[j],g,lo);
        Hit hit=sweep(first,second,last,other);
        if (hit.time>1.) continue;
        double time=lo+hit.time*((k+1.)/Steps-lo);
        if (time>=end) return false;
        double lost_a=hit.first<0 ? 0. : f.detached[hit.first];
        double lost_b=hit.second<0 ? 0. : g.detached[hit.second];
        if ((lost_a && lost_a<=time) || (lost_b && lost_b<=time)) {
            // Repeat the remainder with the just-detached component absent.
            start=lost_a && lost_b ? min(lost_a,lost_b) : max(lost_a,lost_b);
            if (start<(k+1.)/Steps) --k;
            continue;
        }
        event={double(i),double(j),time,0.,hit.depth,double(hit.first),double(hit.second),hit.n,hit.point};
        return true;
    }
    return false;
}

// A zero step preserves the full-tick prediction of vehicle-2 recordings.
inline bool possible(const Machine* m,const Input* a,const Body* b,const Output* y,int n,int step=0) {
    const double start=step ? double(step-1)/Steps : 0.;
    for (int i=0;i<n;++i) if (a[i].active) {
        for (int j=0;j<i;++j) if (a[j].active && nearby(a[i],a[j],j)) {
            Impact e;
            bool swap=step && ahead(a[i],a[j]);
            if (candidate(m,a,b,y,swap ? j : i,swap ? i : j,start,2.,e,step ? step : Steps)) return true;
        }
    }
    return false;
}

inline int pairs(const Circuit& track,const Machine* m,const Input* a,Body* b,Output* y,
                 int n,Impact* events,int step) {
    // Entries after count are reusable scratch space. A pair produces at most
    // one event per substep, including in a stationary pack.
    int total=0;
    for (int i=0;i<n;++i) {
        if (!a[i].active) continue;
        for (int j=0;j<i;++j) {
            if (!a[j].active || !nearby(a[i],a[j],j)) continue;
            bool first=ahead(a[i],a[j]);
            events[total++]={double(first ? j : i),double(first ? i : j),-1.,0.,0.,0.,0.,{},{}};
        }
    }
    int count=0;
    double start=double(step-1)/Steps;
    while (count<total) {
        Impact event{};
        int next=-1;
        double earliest=2.;
        for (int k=count;k<total;++k) {
            Impact& hit=events[k];
            if (hit.time<0. && !candidate(m,a,b,y,int(hit.a),int(hit.b),start,2.,hit,step)) hit.time=2.;
            if (hit.time<earliest || (next>=0 && hit.time==earliest && precedes(hit,event,a))) {
                event=hit;
                earliest=hit.time;
                next=k;
            }
        }
        if (next<0) break;
        start=event.time;
        int i=int(event.a), j=int(event.b);
        Knot p=at(y[i],start), q=at(y[j],start);
        ContactMass first(p,m[i],event.point), second(q,m[j],event.point);
        Blow hit=impulse(event.normal,first,&second);
        Vec separation=event.normal*min(.6,max(0.,event.impulse-Skin*.5));
        double fraction=first.inverse/(first.inverse+second.inverse);
        event.impulse=hit.normal;
        event.closing=hit.closing;
        apply(track,m[i],b[i],y[i],first,p,hit.impulse,separation*fraction,start,int(event.part_a),hit.normal,step);
        apply(track,m[j],b[j],y[j],second,q,hit.impulse*(-1.),separation*(fraction-1.),start,int(event.part_b),hit.normal,step);
        events[next]=events[count];
        events[count++]=event;
        // All other free paths remain valid. Avoid repeating a compound
        // sweep for unrelated pairs in a crowded braking zone.
        for (int k=count;k<total;++k) {
            auto& e=events[k];
            if (e.a==i || e.b==i || e.a==j || e.b==j) e.time=-1.;
        }
    }
    settle(track,m,b,y,events,count,step);
    // A car can be pushed into a barrier after its free motion. Project only
    // participants in this substep and use the same hull as for a free strike.
    if (track.coupled && count) for (int i=0;i<n;++i) {
        if (y[i].terminal || y[i].rollover || !a[i].active) continue;
        auto involved=[i](const Impact& e){ return e.a==i || e.b==i; };
        if (std::none_of(events,events+count,involved)) continue;
        Body& car=b[i];
        Output& out=y[i];
        Road road=track.at(car.s);
        Vec old=car.p;
        if (!wall(car,m[i],road,out,step-1,track,true)) continue;
        speed_limit(car.v,road,track.speed_guard);
        car.speed=planar(car.v,road);
        car.side=clamp(road.l.dot(car.v),-car.speed,car.speed);
        Vec previous=out.path3d[step-1].p;
        out.travel_m=max(0.,out.travel_m+planar(car.p-previous,road)-planar(old-previous,road));
        out.path3d[step]=car.knot();
        out.path[step-1][1]=car.left;
        out.path[step-1][2]=car.speed;
    }
    return count;
}
} // namespace grip20::collision
