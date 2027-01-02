#pragma once
#include "hull.hpp"

namespace grip20::collision {

// World-axis contact velocity and inverse mass, including the rotational
// leverage of a point away from the centre of mass.
struct ContactMass {
    Axes axes;
    Vec r, velocity;
    double inverse;
    ContactMass(const Knot& k,const Machine& m,Vec point):
        axes(k.q,m),r(point-k.p),velocity(k.v+k.w.cross(r)),inverse(1./m.mass) {}
    Vec spin(Vec impulse) const { return axes.inverse(r.cross(impulse)); }
    Vec response(Vec impulse) const { return impulse*inverse+spin(impulse).cross(r); }
};

struct Blow {
    Vec impulse;
    double closing, normal;
};
inline Blow impulse(Vec n,const ContactMass& a,const ContactMass* b=nullptr) {
    Vec relative=a.velocity-(b ? b->velocity : Vec{});
    auto change=[&](Vec direction) {
        return a.response(direction)+(b ? b->response(direction) : Vec{});
    };
    double closing=max(0.,-relative.dot(n));
    if (closing<1.e-6) return {{},0.,0.};
    double restitution=clamp(.022*(closing-.8),0.,b ? .09 : .13);
    Vec response=change(n);
    double mass=1./response.dot(n);
    double normal=(1.+restitution)*closing*mass;
    Vec slip=relative+response*normal;
    slip=slip-n*n.dot(slip);
    double speed=length(slip);
    if (speed<.00001) return {n*normal,closing,normal};
    Vec tangent=slip*(-1./speed);
    // Project friction into the contact plane without undoing restitution.
    double coupling=tangent.dot(response)*mass;
    Vec dir=tangent-n*coupling;
    double mu=b ? .32 : .42;
    double drag=min(mu*normal/max(.01,1.+mu*coupling),speed/max(1.e-9,tangent.dot(change(dir))));
    return {n*normal+dir*drag,closing,normal-drag*coupling};
}

inline void damage(Body& b,const Machine& m,Output& out,int part,double normal,double time,Vec point,bool cushion=false) {
    double dv=normal/m.mass;
    out.damage+=min(.6,.00135*dv*dv);
    if (part<0 || dv<.35) return;
    double threshold=part==Front ? 5.25 : part==Rear ? 7.5 : 12.;
    double& lost=b.damage[part];
    double increment=sq((dv-.35)/threshold);
    // 仅缓和车对车翼损。 Preserve the impulse, tyre losses and full-energy failures.
    if (cushion && (part==Front || part==Rear))
        increment*=.65+.35*clamp((increment-.6)/.8,0.,1.);
    lost=min(1.,lost+increment);
    if (lost>=1. && !out.detached[part]) {
        out.detached[part]=max(.000001,time);
        out.released[part]=point;
        if (part>=2 && (!out.terminal || out.detached[part]<out.terminal))
            out.terminal=out.detached[part];
    }
}

inline void wheel_heights(const Body& b,const Machine& m,Output& out) {
    Axes axes(b,m);
    for (int j=0;j<4;++j)
        out.travel[j]=b.wheel[j].z-(b.p.z+axes.arm(m,j).z);
}

// Barrier samples store the one-metre inset used by the track generator.
// Locate the wall at the part, which can be several metres ahead of the CG.
// The wall is fixed in world space and is common to every car width.
struct Barrier {
    double depth=0., at=0.;
    int index=-1;
    Vec normal{}, point{};

    void probe(const Circuit& track,const Road& end,double s,double side,
               const Box& box,int part,Vec corner) {
        double station=s+end.along(corner);
        Road r=track.at(station);
        for (int k=0;k<3;++k) {
            double ds=r.along(corner);
            if (abs(ds)<.0001) break;
            station+=ds;
            r=track.at(station);
        }
        double width=(side>0. ? r.wall_l : r.wall_r)+1.;
        double gap=side*r.offset(corner)-width;
        if (gap<=0.) return;
        double h=r.n.dot(box.c-r.p), dz=box.radius(r.n);
        if (h-dz>1.4 || h+dz<0.) return;
        // Correct along the centre's transverse axis, keeping timing fixed.
        double amount=gap/max(.5,r.l.dot(end.l));
        if (amount<=depth) return;
        depth=amount;
        index=part;
        at=station;
        point=corner;
        normal=r.l*side;
    }
};

inline Barrier barrier(const Circuit& track,const Road& end,const Body& b,
                       const Hull& car,double side) {
    Barrier hit;
    Vec outward=end.l*side;
    double wall=(side>0. ? end.wall_l : end.wall_r)+1.;
    for (int j=0;j<car.count;++j) {
        const Box& x=car.box[j];
        if ((x.c-end.p).dot(outward)+x.radius(outward)<wall-1.25) continue;
        // Test both ends. In a bend the furthest corner can be the one
        // closer to the centreline in the CG's tangent frame.
        Vec a=x.axis[0]*x.extent[0], l=x.axis[1]*x.extent[1], z=x.axis[2]*x.extent[2];
        for (double u:{-1.,1.}) for (double v:{-1.,1.}) {
            Vec p=x.c+a*u+l*v;
            if ((p-end.p).dot(outward)+abs(z.dot(outward))<wall-1.25) continue;
            hit.probe(track,end,b.s,side,x,j,p-z);
            hit.probe(track,end,b.s,side,x,j,p+z);
        }
        // On the inside of the bend a long face may touch before its ends.
        hit.probe(track,end,b.s,side,x,j,x.support(outward,b.p));
    }
    if (hit.index>=0) {
        // A narrowing wall also has a longitudinal component to its normal.
        auto edge=[&](double station) {
            Road r=track.at(station);
            double width=(side>0. ? r.wall_l : r.wall_r)+1.;
            return r.p+r.l*(side*width);
        };
        Vec tangent=edge(hit.at+.01)-edge(hit.at-.01);
        Vec normal=Up.cross(tangent).unit()*side;
        if (normal.dot(hit.normal)>.5) hit.normal=normal;
        // Keep the impulse on the face of an upright part, avoiding an
        // arbitrary upper/lower corner merely because it was visited first.
        const auto& box=car.box[hit.index];
        if (abs(box.axis[2].dot(hit.normal))<.02) {
            Vec z=box.axis[2];
            double t=clamp((b.p-box.c).dot(z),-box.extent[2],box.extent[2]);
            hit.point=hit.point+z*(t-(hit.point-box.c).dot(z));
        }
    }
    return hit;
}

// Intersect their upright faces with actual projections including yaw and roll.
inline bool wall(Body& b,const Machine& m,const Road& end,Output& out,int step,const Circuit& track,bool pushed=false) {
    if (min(end.wall_l-b.left,end.wall_r+b.left)>2.25) return false;
    // Both free and contact grids must use this substep's wheel heights.
    // Otherwise a separate collision elsewhere changes the wall impulse.
    if (track.coupled) wheel_heights(b,m,out);
    double side=b.left>0. ? 1. : -1.;
    double boundary=side>0. ? end.wall_l : end.wall_r;
    Knot k=b.knot();
    Vec outward=end.l*side;
    const Hull car(k,m,b,out);
    double depth=-1.e9;
    int chosen=-1;
    Vec point;
    if (track.coupled) {
        Barrier hit=barrier(track,end,b,car,side);
        if (hit.index<0) return false;
        depth=hit.depth;
        chosen=hit.index;
        point=hit.point;
        outward=hit.normal;
    } else {
        for (int j=0;j<car.count;++j) {
            const auto& x=car.box[j];
            double h=end.n.dot(x.c-end.p), dz=x.radius(end.n);
            if (h-dz>1.4 || h+dz<0.) continue;
            double d=(x.c-end.p).dot(outward)+x.radius(outward)-boundary-.5*m.width;
            if (d>depth) { depth=d; chosen=j; }
        }
        if (chosen<0 || depth<=0.) return false;
        point=car.box[chosen].support(outward,b.p);
    }
    const Box& box=car.box[chosen];
    ContactMass body(k,m,point);
    Blow hit=impulse(outward*(-1.),body);
    b.v=b.v+hit.impulse*body.inverse;
    b.w=b.w+body.spin(hit.impulse);
    b.left-=side*depth;
    b.p=b.p-(track.coupled ? end.l*side : outward)*depth;
    double time=pushed ? (step+1.)/Steps : (step+1.-clamp(depth/max(.0001,H*hit.closing),0.,1.))/Steps;
    if (hit.closing>out.impact) {
        out.impact=hit.closing;
        out.wall_part=box.part;
        out.wall_impulse=hit.normal;
        out.wall_point=point;
        out.wall_time=time;
    }
    damage(b,m,out,box.part,hit.normal,time,point);
    return true;
}

inline double planar(Vec v,const Road& road) {
    return sqrt(sq(v.dot(road.f))+sq(v.dot(road.l)));
}
inline void speed_limit(Vec& v,const Road& road,double guard) {
    v=v-road.f*min(0.,v.dot(road.f));
    double speed=planar(v,road);
    if (speed>guard) {
        Vec vertical=road.n*v.dot(road.n);
        v=vertical+(v-vertical)*(guard/speed);
    }
}

// Integrate the impulse over just the remainder of this substep. The next
// suspension solve starts from the corrected position and velocity.
inline void apply(const Circuit& track,const Machine& m,Body& b,Output& out,
                  const ContactMass& body,const Knot& at,Vec push,Vec separate,
                  double time,int part,double normal,int k) {
    damage(b,m,out,part,normal,time,at.p+body.r,track.wing_cushion);
    Vec dv=push*body.inverse, dw=body.spin(push);
    const Knot& previous=out.path3d[k-1];
    {
        Knot& end=out.path3d[k];
        double seconds=(k-time*Steps)*H;
        if (out.terminal) {
            end=at;
            end.v=end.w={};
            seconds=0.;
        }
        end.p=end.p+separate+dv*seconds;
        if (!out.terminal) {
            end.q=rotate(end.q,dw,seconds);
            end.v=end.v+dv;
            end.w=end.w+dw;
        }
        Road r=track.at(end.s);
        end.s=clamp(end.s+r.along(end.p),previous.s,previous.s+120.*H);
        r=track.at(end.s);
        end.left=r.offset(end.p);
        double edge=clamp(end.left,-r.wall_r,r.wall_l);
        if (!track.coupled && edge!=end.left) {
            double side=edge>0. ? 1. : -1.;
            Vec n=r.l*side;
            double closing=max(0.,end.v.dot(n));
            end.v=end.v-n*closing;
            if (out.impact<closing) {
                out.impact=closing;
                out.wall_part=Chassis;
                out.wall_impulse=m.mass*closing;
                out.wall_time=double(k)/Steps;
                out.wall_point=end.p+n*(.5*m.width);
                out.damage+=min(.6,.00135*sq(closing));
            }
            end.left=edge;
        }
        end.p=r.position(end.left,r.n.dot(end.p-r.p));
        speed_limit(end.v,r,track.speed_guard);
        out.path[k-1][0]=end.s;
        out.path[k-1][1]=end.left;
        out.path[k-1][2]=planar(end.v,r);
    }
    const Knot& end=out.path3d[k];
    Vec old=b.p;
    double dz=end.p.z-b.p.z;
    for (auto& wheel:b.wheel) wheel.z+=dz;
    b.p=end.p;
    b.v=end.v;
    b.w=end.w;
    b.q=end.q;
    b.s=end.s;
    b.left=end.left;
    Road road=track.at(b.s);
    b.speed=planar(b.v,road);
    b.side=clamp(road.l.dot(b.v),-b.speed,b.speed);
    out.travel_m+=planar(end.p-previous.p,road)-planar(old-previous.p,road);
    out.travel_m=max(0.,out.travel_m);
}
} // namespace grip20::collision
