#pragma once
#include "body.hpp"

namespace grip20::collision {
constexpr int Chassis=-1, Front=0, Rear=1;
constexpr double HalfLength=2.697;
constexpr double Skin=.00015;
inline double length(Vec a) { return sqrt(a.dot(a)); }
inline Vec mix(Vec a,Vec b,double t) { return a+(b-a)*t; }
inline Quat rotate(Quat q,Vec w,double duration) {
    Vec d=w*(.5*duration);
    double r=q.w-d.dot(q.v);
    Vec v=q.v+d*q.w+d.cross(q.v);
    double scale=1./sqrt(r*r+v.dot(v));
    return {r*scale,v*scale};
}
inline Quat mix(Quat a,Quat b,double t) {
    if (a.w*b.w+a.v.dot(b.v)<0.) b={-b.w,b.v*(-1.)};
    double r=a.w+(b.w-a.w)*t;
    Vec v=mix(a.v,b.v,t);
    double scale=1./sqrt(r*r+v.dot(v));
    return {r*scale,v*scale};
}
inline Knot mix(const Knot& a,const Knot& b,double t) {
    return {mix(a.p,b.p,t),mix(a.v,b.v,t),mix(a.w,b.w,t),mix(a.q,b.q,t),
            a.s+(b.s-a.s)*t,a.left+(b.left-a.left)*t};
}

struct Box {
    Vec c, axis[3];
    double extent[3];
    int part;
    double radius(Vec n) const {
        return extent[0]*abs(axis[0].dot(n))+extent[1]*abs(axis[1].dot(n))+extent[2]*abs(axis[2].dot(n));
    }
    Vec support(Vec n,Vec target) const {
        Vec p=c;
        for (int j=0;j<3;++j) {
            double a=axis[j].dot(n), d=extent[j];
            double u=abs(a)>.02 ? std::copysign(d,a) : clamp((target-c).dot(axis[j]),-d,d);
            p=p+axis[j]*u;
        }
        return p;
    }
};

// Compound hull. The wing noses, sidepods, rollover structure and four wheels
// occupy different heights. A lost component is absent on subsequent sweeps.
struct Hull {
    Box box[10];
    int count=0;
    bool supported;
    Hull(const Knot& k,const Machine& m,const Body& b,const Output& out,double time=2.):
        supported(out.load[0]+out.load[1]+out.load[2]+out.load[3]>.2*m.mass*G) {
        Vec f=k.q.rotate({1,0,0}), l=k.q.rotate({0,1,0}), z=f.cross(l);
        double w=.5*m.width;
        auto add=[&](int part,double x,double y,double h,double dx,double dy,double dz,double yaw=0.) {
            if (part>=0 && b.damage[part]>=1. && out.detached[part]<=time) return;
            Vec a=f, u=l;
            if (yaw) {
                double cs=std::cos(yaw), sn=std::sin(yaw);
                a=f*cs+l*sn;
                u=l*cs-f*sn;
            }
            box[count++]={k.p+f*x+l*y+z*(h-m.height),{a,u,z},{dx,dy,dz},part};
        };
        add(Chassis,-.1,0.,.315,1.39,.76,.27);
        add(Chassis,-.26,0.,.72,.64,.31,.255);
        add(Chassis,1.84,0.,.304,.72,.19,.16);
        add(Chassis,-1.93,0.,.30,.65,.29,.19);
        add(Front,HalfLength-.22,0.,.185,.22,w,.11);
        add(Rear,-HalfLength+.19,0.,.596,.19,.54,.396);
        for (int j=0;j<4;++j) {
            double y=(j%2 ? -HalfTrack : HalfTrack)+out.dy[j];
            add(j+2,m.axle(j)+out.dx[j],y,Radius+clamp(out.travel[j],-.07,.07),
                .315,max(.10,w-HalfTrack),.315,out.toe[j]);
        }
    }
};

struct Hit {
    double time=2., depth=0.;
    Vec n{}, point{};
    int first=Chassis, second=Chassis;
};

// Clip the time interval against both separating planes for every axis.
// Translation is exact. Rotating support intervals are interpolated between
// the two ends of the fixed substep, then checked in the contact orientation.
struct Sweep {
    double enter=0., exit=1., depth=1.e9;
    Vec normal{};
    void resting(const Box& a,const Box& b) {
        // A penetration left by a jam is not a new vertical strike. For two
        // supported cars resolve that existing overlap along the shallowest
        // available horizontal direction. Swept or airborne hits retain 3D normals.
        Sweep lateral;
        for (Vec n:{a.axis[0],a.axis[1],b.axis[0],b.axis[1]}) {
            n=n.horizontal().unit();
            double d=(a.c-b.c).dot(n);
            double overlap=a.radius(n)+b.radius(n)-abs(d);
            if (overlap>=0. && overlap<lateral.depth) {
                lateral.depth=overlap;
                lateral.normal=n*(d>=0. ? 1. : -1.);
            }
        }
        if (lateral.depth<1.) { normal=lateral.normal; depth=lateral.depth; }
    }
    bool plane(double a,double b,Vec axis) {
        if (a>0.) {
            if (b>0.) return false;
            double time=a/(a-b);
            if (time>enter) { enter=time; normal=axis; depth=0.; }
        } else {
            if (enter==0. && -a<depth) { depth=-a; normal=axis; }
            if (b>0.) exit=min(exit,-a/(b-a));
        }
        return enter<=exit;
    }
    bool test(const Box& a,const Box& b,const Box& c,const Box& d) {
        Vec p=a.c-b.c, q=c.c-d.c;
        auto axis=[&](Vec n) {
            double r=a.radius(n)+b.radius(n)+Skin, s=c.radius(n)+d.radius(n)+Skin;
            double u=p.dot(n), v=q.dot(n);
            return plane(u-r,v-s,n) && plane(-u-r,-v-s,n*(-1.));
        };
        for (int k=0;k<3;++k) if (!axis(a.axis[k]) || !axis(b.axis[k])) return false;
        for (Vec x:a.axis) for (Vec y:b.axis) {
            Vec n=x.cross(y);
            double d2=n.dot(n);
            if (d2>1.e-12 && !axis(n*(1./sqrt(d2)))) return false;
        }
        return true;
    }
};

inline Box interpolate(const Box& a,const Box& b,double t) {
    Box c=a;
    c.c=mix(a.c,b.c,t);
    for (int j=0;j<3;++j) c.axis[j]=mix(a.axis[j],b.axis[j],t).unit();
    return c;
}

inline Hit sweep(const Hull& a,const Hull& b,const Hull& c,const Hull& d) {
    Hit hit;
    for (int i=0;i<a.count;++i) for (int j=0;j<b.count;++j) {
        Sweep test;
        if (!test.test(a.box[i],b.box[j],c.box[i],d.box[j]) || test.enter>hit.time) continue;
        Box first=interpolate(a.box[i],c.box[i],test.enter);
        Box second=interpolate(b.box[j],d.box[j],test.enter);
        Sweep check;
        if (!check.test(first,second,first,second)) {
            // Small end-axis error from rotation. Seek the next valid time
            // inside the candidate interval, never beyond its exit.
            Sweep next;
            if (!next.test(first,second,c.box[i],d.box[j])) continue;
            test.enter+=(1.-test.enter)*next.enter;
            if (test.enter>test.exit || test.enter>hit.time) continue;
            first=interpolate(a.box[i],c.box[i],test.enter);
            second=interpolate(b.box[j],d.box[j],test.enter);
            test.normal=next.normal;
        }
        if (test.enter==0. && test.depth>Skin && abs(test.normal.z)>.6 && a.supported && b.supported)
            test.resting(first,second);
        if (test.enter==hit.time && test.depth<=hit.depth) continue;
        Vec n=test.normal;
        Vec contact=(first.support(n*(-1.),second.c)+second.support(n,first.c))*.5;
        hit={test.enter,test.depth,n,contact,first.part,second.part};
    }
    return hit;
}
} // namespace grip20::collision
