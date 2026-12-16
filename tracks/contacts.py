"""Swept track-space contact constraints, shared by the simulator and archived replays."""
from dataclasses import dataclass
from math import sqrt
from race_control import EPS, IMPACT_SPEED, running


@dataclass
class Motion:
    speed: float
    left: float
    distance: float
    slide: bool
    boost: int


class Contacts:
    def __init__(self, control, events=None, ghost_at=None):
        self.ghost_at = ghost_at
        self.events = events
        self.control = control
        self.previous = control.previous
        self.active = control.active
        self.gap = control.gap

    def separated(self,i,j,when):
        return self.ghost_at is not None and when>=min(self.ghost_at.get(i,2.),self.ghost_at.get(j,2.))

    def report(self,*args):
        if self.events is None:
            self.control.contact(*args)
        else:
            self.events.append(args)

    def resolve(self,i,front,v,left,ds,traces):
        # 只在实体接触时消除法向相对速度。 Resolve contact at body dimensions without a safety gap.
        old=self.previous[i]
        cars=self.control.game.cars
        for j in reversed(front):
            lead=self.previous[j]
            after=cars[j]
            gap=self.gap(lead,old)
            length=(old["length"]+lead["length"])*.5
            width=(old["width"]+lead["width"])*.5
            if gap<length-EPS or gap>length+ds:
                continue
            advance=after["s"]-lead["s"]
            room=max(0.,gap-length+advance)
            if ds<=room+EPS:
                continue
            start=old["left"]-lead["left"]
            end=left-after["left"]
            # 在纵向车身首次重叠时检查横向间隙。 A completed pull-out before overlap is legal.
            fraction=max(0.,gap-length)/max(EPS,ds-advance)
            side=start+(end-start)*fraction
            if side*end>0 and min(abs(side),abs(end))>=width-EPS:
                continue
            # 比较首次车身相交和解除碰撞的时刻。 Compare first overlap with the ghost transition.
            at = max(fraction,(abs(start)-width)/max(EPS,abs(end-start)))
            if self.separated(i,j,at):
                continue
            clear_fault=(abs(start)<width-.2 and abs(after["left"]-lead["left"])<.1 and
                         old["v"]-lead["v"]>=IMPACT_SPEED and lead["v"]>2 and
                         after["finish"] is None and j not in self.control.zones)
            reason = "rear_end" if clear_fault else "contact"
            if self.control.game.balanced and self.control.duels:
                reason = self.control.duels.longitudinal(i,j,start,end,width)
                if "contact" in traces[j]["reasons"] and reason=="rear_end":
                    reason = "contact"
            self.report(i,j,old["s"]+room,reason)
            traces[i]["reasons"].add("contact")
            traces[j]["reasons"].add("contact")
            ds=room
            v=min(v,after["v"] if running(after) or self.ghost_at is not None else v)
        return v,left,ds

    def sides(self,moves,traces,states,bounds=None):
        # 并排车先各自积分，确有交叠才结算碰撞。 Test both predicted paths before constraining lateral motion.
        pairs=[]
        for pos,i in enumerate(self.active):
            a=self.previous[i]
            for j in self.active[:pos]:
                b=self.previous[j]
                size=(a["length"]+b["length"])*.5
                start=self.gap(a,b)
                if abs(start)>=size-EPS:
                    continue
                width=(a["width"]+b["width"])*.5
                closing=abs(a["left"]-b["left"])-abs(moves[i].left-moves[j].left)
                if closing>EPS:
                    at=max(0.,abs(a["left"]-b["left"])-width)/closing
                    if self.separated(i,j,at) or abs(start+at*(moves[i].distance-moves[j].distance))>=size:
                        continue
                pair=(i,j,width) if a["left"]>b["left"] else (j,i,width)
                pairs.append(pair)
                if getattr(self.control,"duels",None):
                    self.control.duels.predict(*pair,moves,traces)
                candidate=self.control.squeeze_pair(*pair,moves)
                if candidate:
                    self.control.candidates.append(candidate)
        modern = getattr(self.control.game,"balanced",False)
        free = {i:moves[i].left for i in self.active} if modern and pairs else {}
        for _ in range(len(pairs)+1):
            changed=False
            for i,j,width in pairs:
                a,b=moves[i],moves[j]
                overlap=width-(a.left-b.left)
                if overlap<=EPS:
                    continue
                changed=True
                ai=max(0.,self.previous[i]["left"]-a.left)
                bj=max(0.,b.left-self.previous[j]["left"])
                part=overlap*ai/max(EPS,ai+bj)
                if bounds is not None:
                    # 一侧受墙限制时，另一侧承担剩余修正。 Transfer blocked separation to the free side.
                    room_a = max(0.,bounds[i][1]-a.left)
                    room_b = max(0.,b.left-bounds[j][0])
                    part = min(room_a,max(part,overlap-room_b))
                    overlap = min(overlap,part+room_b)
                a.left+=part
                b.left-=overlap-part
                for seat in (i,j):
                    states[seat]["lateral_v"]=0.
                    traces[seat]["reasons"].add("contact")
                self.report(i,j,self.previous[i]["s"],"contact")
            if not changed:
                break
        if free:
            self.pack(pairs,bounds,moves,states,free,traces)

    def pack(self,pairs,bounds,moves,states,free,traces):
        # Side constraints form a DAG ordered by the initial lateral positions.
        # Propagate the available width from both walls before accepting a squeeze.
        if bounds and any(moves[i].left-moves[j].left<w-EPS for i,j,w in pairs):
            order = sorted(pairs,key=lambda p:(self.previous[p[0]]["left"],p[0]),reverse=True)
            hi = {i:b[1] for i,b in bounds.items()}
            for i,j,w in order:
                hi[j]=min(hi[j],hi[i]-w)
            for i,j,w in sorted(pairs,key=lambda p:(self.previous[p[1]]["left"],p[1])):
                if hi[j]<bounds[j][0]-EPS:
                    # A narrowing may have less space than the group at tick start.
                    # Hold the trailing car at the last valid section, never reverse it.
                    rear = j if self.gap(self.previous[i],self.previous[j])>=0 else i
                    moves[rear].speed = moves[rear].distance = 0.
                    moves[rear].left = self.previous[rear]["left"]
                    traces[rear]["reasons"].add("queue")
                    continue
                moves[j].left = min(moves[j].left,hi[j])
                moves[i].left = max(moves[i].left,moves[j].left+w)
        for i in self.active:
            m=moves[i]
            shift = abs(m.left-free[i])
            if shift<=EPS:
                continue
            state = states[i]
            state["lateral_v"]=0.
            state["yaw_rate"]*=max(0.,1.-shift)
            # Separation cannot create additional longitudinal travel.
            m.distance = sqrt(max(0.,m.distance*m.distance-shift*shift))
