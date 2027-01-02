"""Grip-14 pit permissions, protected corridors and race-local penalty ledger."""
from math import cos, sin
from race_control import running
from dynamics import clamp

DRIVE = "DRIVE_THROUGH"
STOP = "STOP_AND_GO"
STOP_SECONDS = 10
NORMAL = "NORMAL"
# 保留离线试验工时。 Replay the original offline tariff exactly.
REPAIR_TICKS = {1:(50,100,40,40,40,40,80), 2:(10,20,30,30,30,30,40)}
PROTECTED = ("CLEARED", "COMMITTED", "EXIT_LANE")
# 出口弯、实线、汇入距离。 Exit transition, solid line and merge lengths (m).
LENGTHS = {
    "bahrain": (80,110,150), "nordschleife": (58,38,88),
    "abudhabi": (80,90,145),
    "shanghai": (80,120,180), "monaco": (70,80,110), "barcelona": (80,120,160),
    "miami": (75,100,140), "monza": (80,150,220), "silverstone": (80,100,160),
    "suzuka": (80,120,180), "spa": (75,100,160), "baku": (75,120,180),
}


def edge(g,s,c):
    b = g.rows[g.index(s)][7]
    h = .5*(abs(cos(c["yaw"]))*c["width"] + abs(sin(c["yaw"]))*c["length"])
    usable = b-h-.2
    return min(.7*b,usable), g.side*min(.8*b,usable), b-h


def blend(t):
    u = clamp(t,0.,1.)
    return u**3*(10-15*u+6*u*u)


def conflict(g,i,traffic,left,seconds=1.):
    c = traffic[i]
    for j,o in enumerate(traffic):
        if i==j or not running(o) or o["lane"]!="TRACK":
            continue
        gap = g.control.gap(o,c)
        dv = o["v"]-c["v"]
        if abs(gap)>abs(dv)*seconds+7:
            continue
        # 同时求解纵横重叠区间。 Intersect swept longitudinal and lateral intervals.
        lo,hi = 0.,seconds
        for x,v,r in ((gap,dv,6.), (o["left"]-left,o["lateral_v"],(o["width"]+c["width"])*.5+.25)):
            if abs(v)<1e-6:
                if abs(x)>=r:
                    hi = -1.
            else:
                a,b = (-r-x)/v,(r-x)/v
                lo,hi = max(lo,min(a,b)),min(hi,max(a,b))
        if lo<=hi:
            return True
    return False


class PitControl:
    def __init__(self,g):
        self.g = g
        bend,solid,merge = LENGTHS[g.track["id"]]
        if g.boxes[-1]>g.exit-bend:
            # 巴库末排为出口留出弯段。 Reserve exit curvature for the last Baku boxes.
            g.boxes = [g.boxes[0]+i*(g.exit-bend-g.boxes[0])/(len(g.boxes)-1) for i in range(len(g.boxes))]
        self.tunnel = g.track.get("pitUnderpass")
        self.exit_side = -g.side if self.tunnel else g.side
        self.edge = self.exit_side*abs(edge(g,g.exit,dict(g.cars[0],yaw=0.))[1])
        self.solid = g.exit+solid
        self.end = self.solid+merge
        self.bend = bend
        self.deadline,self.commit = (100,90) if g.track["id"]=="monaco" else (80,60)
        if g.current_pits:
            self.deadline = self.commit
        self.geometry = dict(version="corridor-1" if g.legacy_guidance else "corridor-2",notice=g.entry-300,approach=g.entry-240,
                             opens=g.entry-120,deadline=g.entry-self.deadline,commit=g.entry-self.commit,
                             split=g.entry,speed_start=g.entry,takeover=g.entry,hold=g.exit-32,
                             speed_end=g.exit,handoff=g.exit,solid=self.solid,merge=self.end,
                             edge=self.edge,bend=bend,side=g.side,entry_left=edge(g,g.entry,g.cars[0])[1])
        if self.tunnel:
            self.geometry["exit_side"] = self.exit_side
        if not g.legacy_guidance:
            self.geometry.update(deadline=g.entry,entry_depth=12.,entry_inner=.52*g.rows[g.index(g.entry)][7],
                                 exit_inner=.52*g.rows[g.index(g.exit)][7])
        if g.current_pits:
            self.geometry.update(version="corridor-4" if g.balanced else "corridor-3",deadline=g.entry-self.commit)
        if not (g.entry+48<=g.boxes[0]<=g.boxes[-1]<=g.exit-bend and
                all(b-a>=6 for a,b in zip(g.boxes,g.boxes[1:])) and
                all(edge(g,s,g.cars[0])[0]>1 for s in range(g.entry-120,self.end+1,2))):
            raise ValueError("unusable pit corridor")
        # 共享等距绘制样本，补间只替换维修区附近的示范线。 Blend only the local guide segment.
        self.ribbon_points = self.ribbon()
        self.log = []
        self.tickets = [[] for c in g.cars]
        self.serial = 0
        self.incident_id = 0
        self.passes = {}
        self.deferred = {}
        self.guided = [0]*len(g.cars)
        self.guide_drift = set()
        self.returns = {}
        self.incidents = {}
        self.offences = [0]*len(g.cars)
        self.line_speed = [None]*len(g.cars)
        self.window_blocked = [None]*len(g.cars)
        for c,p in zip(g.cars,g.pits):
            c["finish_adjustment_s"] = 0
            p.update(phase="RACING",purpose=NORMAL,denial=None,stable=0,penalty_id=None,trip=0)

    def ribbon(self):
        from pit import offset, SETTLE
        g = self.g
        lane = offset(g)
        points = []
        for x in range(g.entry-300,self.end+1):
            if x<g.entry:
                y = edge(g,x,dict(g.cars[0],yaw=0.))[1]
                weight = blend((x-g.entry+300)/180) if g.legacy_guidance else blend((x-g.entry+120)/105)
                tone = 2 if g.legacy_guidance or x>=g.entry-70 else 1
            elif self.tunnel and self.tunnel["crossStart"]<=x<g.exit-self.bend:
                a,b = self.tunnel["crossStart"],self.tunnel["crossEnd"]
                y = lane*(1-2*blend((x-a)/(b-a)))
                weight,tone = 1.,1
            elif x<g.exit-self.bend:
                y = self.geometry["entry_left"]+(lane-self.geometry["entry_left"])*blend(
                    (x-g.entry)/min(72.,g.boxes[0]-g.entry-2.))
                weight,tone = 1.,1
            elif x<g.exit:
                start = self.exit_side*abs(lane)
                y = start+(self.edge-start)*blend((x-g.exit+self.bend)/(self.bend-SETTLE))
                weight,tone = 1.,1
            else:
                y = self.exit_side*min(abs(self.edge),abs(edge(g,x,dict(g.cars[0],yaw=0.))[1]))
                weight,tone = 1-blend((x-self.solid)/(self.end-self.solid)),0
            points.append([round(y,3),round(weight,5),tone])
        return points

    def event(self,i,kind,**fields):
        self.log.append(dict(turn=self.g.control.turn,seat=i,event=kind,**fields))

    def change(self,t,status,**fields):
        t.update(status=status,**fields)
        self.event(t["seat"],status,id=t["id"],**fields)

    def pending(self,i):
        return [dict(t) for t in self.tickets[i] if t["status"] in ("PENDING","COMMITTED","SERVING")]

    def convert(self,t):
        if t["status"]!="PENDING" or t["type"]=="TIME":
            return
        seconds = 20 if t["type"]==DRIVE else 30
        if self.g.balanced:
            seconds = 25 if t["type"]==DRIVE else 38
        self.g.cars[t["seat"]]["finish_adjustment_s"] += seconds
        self.change(t,"CONVERTED",seconds=seconds)

    def final_window(self):
        # Sweep all earlier notices at the same boundary as new ones.
        if not (self.g.balanced or self.g.leader_clock):
            return
        for tickets in self.tickets:
            for t in tickets:
                self.convert(t)

    def issue(self,i,reason,level):
        g = self.g
        if g.control.penalties is None:
            return
        c = g.cars[i]
        self.serial += 1
        seconds = level if isinstance(level,int) else 0
        t = dict(id=self.serial,seat=i,type="TIME" if seconds else level,reason=reason,
                 issued_turn=g.control.turn,issued_lap=c["lap"],notified_turn=g.control.turn,
                 seconds=seconds,crossings_remaining=2,counted_crossings=0,exempt_crossings=0)
        distance = (c["completed"]+1)*g.length+g.entry-c["s"]
        late = distance<=self.commit if g.current_pits else distance<self.deadline
        if not seconds and c["lane"]=="TRACK" and late:
            t["late_window"] = c["completed"]+1
        self.tickets[i].append(t)
        self.change(t,"PENDING")
        c.update(strikes=c["strikes"]+1,reason=reason,penalty_s=c["penalty_s"]+seconds)
        if g.winner is not None or max(o["completed"] for o in g.cars)>=g.finish_laps-3:
            self.convert(t)
        g.control.penalties.append(dict(turn=g.control.turn,seat=i,reason=reason,
                                        seconds=t["seconds"],id=t["id"],type=t["type"]))
        return t

    def entry_speed(self,i,v,source):
        # Retain the original takeover check too. Braking or accelerating between
        # the two gates must not erase a violation or produce a second ticket.
        first = self.line_speed[i]
        self.line_speed[i] = None
        if self.g.balanced and not getattr(self.g,"pit_impact",False):
            # Preserve the legacy attribution for archived races.
            if source=="CONTACT":
                source="DRIVER"
            if first and first[1]=="CONTACT":
                first=first[0],"DRIVER"
        if getattr(self.g,"pit_impact",False) and first:
            # 两道门独立归因。 A driver's own violation at either gate takes priority.
            limit = self.g.cap+.01
            if first[0]>limit and (v<=limit or (first[1]=="DRIVER",first[0])>(source=="DRIVER",v)):
                v,source = first
        elif first and first[1]=="DRIVER" and (source!="DRIVER" or first[0]>v):
            v,source = first
        self.speed(i,v,source)

    def speed(self,i,v,source):
        g,p = self.g,self.g.pits[i]
        if v<=g.cap+.01:
            return
        delta = (v-g.cap)*3.6
        self.event(i,"SPEED",source=source,speed=v,excess=delta)
        if source=="DRIVER":
            level = (5 if delta<=5+1e-10 else 10 if delta<=15+1e-10 else
                     DRIVE if delta<=30+1e-10 and p["purpose"]!=DRIVE else STOP)
            self.issue(i,"pit_speed",level)
        p["speeding"] = True

    def crossing(self,i):
        g,p = self.g,self.g.pits[i]
        c = g.cars[i]
        for t in self.tickets[i]:
            if t["type"]=="TIME" or t["status"]!="PENDING" or t["notified_turn"]>=g.control.turn:
                continue
            why = ("PIT" if c["lane"]!="TRACK" else "VSC" if g.control.vsc else
                   "LATE_NOTICE" if t.get("late_window")==c["completed"] else p.get("exemption"))
            if g.balanced and why=="OCCUPIED":
                if t.get("blocked_once"):
                    why=None
                t["blocked_once"]=True
            if why:
                t["exempt_crossings"] += 1
            else:
                t["counted_crossings"] += 1
                t["crossings_remaining"] = max(0,2-t["counted_crossings"])
                if t["counted_crossings"]>2:
                    c.update(flag="BLACK",reason="unserved_penalty")
                    self.change(t,"UNSERVED")
            self.event(i,"CROSSING",id=t["id"],exempt=why,count=t["counted_crossings"])
        p.update(denial=None,exemption=None,green_window=False,stable=0,blocked=True)
        p.pop("failure",None)
        self.line_speed[i] = self.window_blocked[i] = None

    def watch_window(self,i,previous):
        # Keep sampling after commitment. One clear decision is enough to rule out a full blockage.
        g,c = self.g,previous[i]
        d = (c["completed"]+1)*g.length+g.entry-c["s"]
        if -self.geometry["entry_depth"]<=d<=120 and self.window_blocked[i] is not False:
            self.window_blocked[i] = conflict(g,i,previous,edge(g,c["s"],c)[1])

    def oldest(self,i):
        if not self.g.control.vsc:
            return next((t for t in self.tickets[i] if t["type"]!="TIME" and t["status"]=="PENDING"),None)

    def phase(self,i,state):
        p = self.g.pits[i]
        if p["phase"]!=state:
            p["phase"] = state
            self.event(i,state,reason=p["denial"],purpose=p["purpose"],s=self.g.cars[i]["s"])

    def deny(self,i,why):
        p = self.g.pits[i]
        self.line_speed[i] = None
        if p["phase"]=="COMMITTED":
            if self.g.balanced:
                self.clear_entry(i,False)
            t = self.bound(i)
            if t:
                self.change(t,"PENDING")
                if self.g.legacy_guidance:
                    p["exemption"] = "GUIDANCE_LOST"
                elif self.window_blocked[i] and why in ("WRONG_SIDE","OUTSIDE_ENTRY"):
                    p["exemption"] = "OCCUPIED"
        p.update(denial=why,penalty_id=None)
        self.event(i,"DENIED",reason=why)
        self.phase(i,"RACING")
        if why=="OCCUPIED" and p.get("blocked"):
            p["exemption"] = why

    def prepare(self,i,previous):
        g,p,c = self.g,self.g.pits[i],previous[i]
        d = (c["completed"]+1)*g.length+g.entry-c["s"]
        if p["phase"] in ("EXIT_LANE","MERGING"):
            x = c["s"]-p["line"]
            if x>=self.end and (not g.legacy_guidance or (abs(c["lateral_v"])<1.5 and abs(c["yaw"])<.08 and abs(c["left"])<=g.bounds[g.index(c["s"])])):
                self.phase(i,"RACING")
            elif x>=self.solid:
                self.phase(i,"MERGING")
            return
        if p["phase"]=="COMMITTED" or p["denial"]:
            return
        if g.legacy_guidance:
            minimum,target,maximum = edge(g,c["s"],c)
            ok = minimum-1e-9<=g.side*c["left"]<=maximum+1e-9
            stable = abs(c["yaw"])<=.08 and abs(c["lateral_v"])<=1.5
            p["stable"] = min(4,p["stable"]+1) if ok and stable else 0
        t = self.oldest(i)
        p.update(purpose=t["type"] if t else NORMAL,penalty_id=t["id"] if t else None)
        if self.deadline<=d<=120:
            if not g.control.vsc:
                p["green_window"] = True
            elif not p.get("green_window"):
                p["exemption"] = "VSC_WINDOW"
            if p.get("green_window") and p.get("exemption")=="VSC_WINDOW":
                p["exemption"] = None
        if not t and (not p["request"] or c["lap"]>=g.finish_laps):
            self.phase(i,"RACING")
            return
        if d>120:
            self.phase(i,"REQUESTED" if d>300 else "APPROACH")
            return
        cleared = p["phase"]=="CLEARED"
        late = d<self.deadline if g.legacy_guidance else d<=0
        if g.current_pits:
            late = d<=self.commit
        if late and not cleared:
            self.deny(i,p.get("failure","TOO_LATE"))
            return
        failure = None
        if g.legacy_guidance:
            failure = ("WRONG_SIDE" if not ok else "UNSTABLE" if p["stable"]<4 else
                       "OCCUPIED" if conflict(g,i,previous,target) else None)
        if failure:
            p["failure"] = failure
            p["blocked"] = failure=="OCCUPIED" and p.get("blocked",True)
            if d<=self.deadline:
                self.deny(i,failure)
            else:
                self.phase(i,"APPROACH")
            return
        p["blocked"] = False
        p.pop("failure",None)
        if not cleared:
            p["line"] = (c["completed"]+1)*g.length
            p["guide_start"] = c["left"]
            p["guide_s"] = c["s"]
            self.phase(i,"CLEARED")
        if d<=self.commit:
            self.commit_trip(i)

    def commit_trip(self,i):
        p = self.g.pits[i]
        p["trip"] += 1
        t = self.bound(i)
        if t:
            self.change(t,"COMMITTED",trip_id=p["trip"])
        self.phase(i,"COMMITTED")

    def entry_fraction(self,s,left,ds,end_left,line):
        # 车心轨迹与入口区域求交，预测和提交共用。 Clip the swept centre against the same zone in both passes.
        g = self.g
        x = s-line-g.entry
        depth = self.geometry["entry_depth"]
        if ds<=0 or x>depth or x+ds<0:
            return None
        lo,hi = max(0.,-x/ds),min(1.,(depth-x)/ds)
        y = g.side*left-self.geometry["entry_inner"]
        dy = g.side*(end_left-left)
        if dy>0:
            lo = max(lo,-y/dy)
        elif dy<0:
            hi = min(hi,-y/dy)
        elif y<0:
            return None
        return lo if lo<=hi else None

    def legal(self,i,left):
        if not self.g.legacy_guidance:
            return self.g.side*left>=self.geometry["entry_inner"]
        return abs(left-self.geometry["entry_left"])<=1.35

    def guide(self,i,s):
        g,p = self.g,self.g.pits[i]
        if p["phase"] in ("CLEARED","COMMITTED"):
            if not g.legacy_guidance:
                return p["guide_start"]+(self.geometry["entry_left"]-p["guide_start"])*blend((s-p["guide_s"])/max(1.,p["line"]+g.entry-p["guide_s"]-15))
            return p["guide_start"]+(self.geometry["entry_left"]-p["guide_start"])*blend(
                (s-p["guide_s"])/max(1.,p["line"]+g.entry-p["guide_s"]))
        return self.exit_side*min(abs(self.edge),abs(edge(g,s,dict(g.cars[i],yaw=0.))[1]))

    def observe(self,i,state):
        g,p,c = self.g,self.g.pits[i],self.g.cars[i]
        a = state["pit"]
        if getattr(g,"service_review",False):
            a["repair"] = p.get("repair",0)
        state["pending_penalties"] = self.pending(i)
        t = self.oldest(i) if c["lane"]=="TRACK" and p["phase"]!="COMMITTED" else None
        minimum,target,_ = edge(g,c["s"],c)
        if not g.legacy_guidance:
            minimum = self.geometry["entry_inner"]
        if c["lane"]!="TRACK":
            a["entry_distance"] = p["line"]+g.entry-c["s"]
        d = a["entry_distance"]
        phase = p["phase"]
        a.update(phase=phase,purpose=t["type"] if t else p["purpose"],side=g.side,
                 penalty_id=t["id"] if t else p["penalty_id"],denial=p["denial"],
                 controller="CONTROLLER" if c["lane"]!="TRACK" else
                 "LATERAL_GUIDE" if g.legacy_guidance and phase in ("CLEARED","COMMITTED") else "DRIVER",
                 ghost=bool(c.get("ghost")),min_offset=minimum,target_left=target,
                 distances=dict(deadline=d-self.deadline if g.legacy_guidance or g.current_pits else d,
                                commit=d-self.commit,speed_start=d),
                 mandatory=int(bool(t) or p["phase"]=="COMMITTED" and p["purpose"]!=NORMAL),guide=[])
        bound = t or self.bound(i)
        if bound:
            a["crossings_remaining"] = bound["crossings_remaining"]
        if 0<d<300:
            a["blocked"] = conflict(g,i,g.cars,target)
        if phase in PROTECTED or phase=="MERGING" or 0<=d<=300:
            for ds in (0,10,20,40):
                y = self.guide(i,c["s"]+ds) if phase in PROTECTED or phase=="MERGING" else target
                a["guide"].append([ds,y,y+1.25,y-1.25])
        if phase in ("EXIT_LANE","MERGING"):
            x = c["s"]-p["line"]
            a.update(side=self.exit_side,merge=blend((x-self.solid)/(self.end-self.solid)),target_left=self.guide(i,c["s"]+8),
                     blocked=conflict(g,i,g.cars,0.))
        if c["lane"]!="TRACK":
            a.update(release=p["release"],
                     handoff_distance=p["line"]+g.exit-c["s"])
        if not g.turn:
            a["geometry"] = self.geometry.copy()

    def bound(self,i):
        key = self.g.pits[i]["penalty_id"]
        if key is None:
            return None
        return next((t for t in self.tickets[i] if t["id"]==key),None)

    def clear_entry(self,i,entered):
        # A crossing is only actionable if the protected car actually enters.
        cases = self.deferred.pop(i,[])
        for seat,case in cases:
            if entered:
                self.line_ticket(seat,case)
        if not entered and cases and not self.window_blocked[i]:
            self.issue(i,"abandoned_entry",5)

    def line_ticket(self,i,case):
        level = case["level"]
        ticket = self.issue(i,"unsafe_pit_crossing" if level==DRIVE else "pit_line",level)
        if ticket:
            ticket["incident_id"] = case["id"]

    def enter(self,i):
        p = self.g.pits[i]
        t = self.bound(i)
        if t:
            self.change(t,"SERVING")
        self.phase(i,"INBOUND")
        if self.g.balanced:
            self.clear_entry(i,True)

    def box(self,i):
        p = self.g.pits[i]
        self.phase(i,"BOX")
        if p["purpose"]==STOP:
            p.update(wait=STOP_SECONDS*10,serving=0)
        else:
            ids = [t["id"] for t in self.tickets[i] if t["type"]=="TIME" and t["status"]=="PENDING"]
            p.update(wait=self.g.service,time_ids=ids,serving=0)
            if getattr(self.g,"service_review",False) and p.get("repair") and p["purpose"]==NORMAL:
                damage = [*self.g.engine.grid.bodies[i].damage,self.g.cars[i]["aero_damage"]]
                mask = sum(1<<k for k,v in enumerate(damage) if v>0 and p["repair"] & (1<<k))
                if mask:
                    ticks = sum(t for k,t in enumerate(REPAIR_TICKS[self.g.service_review]) if mask & (1<<k))
                    p["work"] = mask
                    p["wait"] += ticks
                    self.event(i,"REPAIR_PLAN",mask=mask,ticks=ticks)
            self.next_time(i)

    def next_time(self,i):
        p = self.g.pits[i]
        if p["time_ids"]:
            t = next(t for t in self.tickets[i] if t["id"]==p["time_ids"][0])
            self.change(t,"SERVING")
            p["serving"] = t["seconds"]*10

    def service(self,i):
        g,p,c = self.g,self.g.pits[i],self.g.cars[i]
        if p["serving"]:
            p["serving"] -= 1
            if not p["serving"]:
                t = next(t for t in self.tickets[i] if t["id"]==p["time_ids"][0])
                c["penalty_s"] -= t["seconds"]
                self.change(t,"SERVED")
                p["time_ids"] = p["time_ids"][1:]
                self.next_time(i)
            return
        p["wait"] -= 1
        if not p["wait"]:
            if p["purpose"]==NORMAL:
                g.fit(i,p["request"])
                mask = p.pop("work",0)
                if mask:
                    grid = g.engine.grid
                    for k in range(6):
                        if mask & (1<<k):
                            grid.bodies[i].damage[k] = 0.
                            grid.fragments[i].pop(k,None)
                    if mask & 64:
                        c["aero_damage"] = 0.
                    self.event(i,"REPAIRED",mask=mask)
                p.pop("repair",None)
                c["stops"] += 1
                p["request"] = 0
            elif g.current_pits and p["purpose"]==STOP and "finish_at" in p:
                # The race clock has already stopped at the line. Charge only the stationary period.
                p["post_line_stop"] = True
            c["lane"] = "OUT"
            self.phase(i,"OUTBOUND")

    def release(self,i):
        p = self.g.pits[i]
        t = self.bound(i)
        if t:
            if self.g.balanced and p.get("missed"):
                self.change(t,"PENDING")
                t["counted_crossings"] += 1
                t["crossings_remaining"] = max(0,2-t["counted_crossings"])
                self.event(i,"MISSED_BOX",id=t["id"],count=t["counted_crossings"])
                if t["counted_crossings"]>2:
                    self.g.cars[i].update(flag="BLACK",reason="unserved_penalty",classified=False)
                    self.change(t,"UNSERVED")
            elif p.pop("post_line_stop",False):
                self.g.cars[i]["finish_adjustment_s"] += STOP_SECONDS
                self.change(t,"SERVED",finish_adjustment_s=STOP_SECONDS)
            else:
                self.change(t,"PENDING" if p.get("missed") else "SERVED")
        self.phase(i,"EXIT_LANE")
        p.update(penalty_id=None,purpose=NORMAL,release=False)

    def finish(self,i):
        c,p = self.g.cars[i],self.g.pits[i]
        if self.g.balanced:
            self.pass_zone(i,None,[])
            self.deferred.pop(i,None)
            for key,case in list(self.incidents.items()):
                if key[0]==i:
                    if key[1]!="entry" or self.g.cars[case["protected"]]["lane"]!="TRACK":
                        self.line_ticket(i,case)
                    del self.incidents[key]
        for t in self.tickets[i]:
            if t["status"] in ("COMMITTED","SERVING","PENDING"):
                if c["finish"] is None:
                    self.change(t,"UNSERVED")
                elif t["type"]!="TIME":
                    if t["status"]!="PENDING":
                        self.change(t,"PENDING")
                    self.convert(t)
        self.phase(i,"RACING")
        p.pop("repair",None)
        p.pop("work",None)
        p.update(penalty_id=None,request=0)

    def settle_classified(self):
        # A stopped car can qualify for points only after another car takes the flag.
        for i,c in enumerate(self.g.cars):
            if not c["classified"] or c["finish"] is not None or c["flag"]=="BLACK":
                continue
            for t in self.tickets[i]:
                if (t["type"]!="TIME" and t["counted_crossings"]<=2 and
                        t["status"] in ("PENDING","COMMITTED","SERVING","UNSERVED")):
                    if t["status"]!="PENDING":
                        self.change(t,"PENDING")
                    self.convert(t)

    def pass_zone(self,i,zone,passed):
        old = self.passes.get(i)
        if old and old[0]!=zone:
            key,seats = self.passes.pop(i)
            self.event(i,"FLAG_PASS",zone=key,others=sorted(seats))
            self.issue(i,"vsc_pass" if key=="VSC" else "yellow_pass",10 if len(seats)==1 else DRIVE)
        if zone is not None and passed:
            self.passes.setdefault(i,(zone,set()))[1].update(passed)

    def shadow(self,i,traces):
        g = self.g
        r = g.control
        c,old = g.cars[i],r.previous[i]
        if r.vsc or r.zone(old["s"]):
            return
        if "track_limits" in traces[i]["reasons"] and "contact" not in traces[i]["reasons"]:
            for j in r.active:
                if j!=i and 0<r.gap(r.previous[j],old)<13 and r.gap(g.cars[j],c)<=0:
                    self.returns.setdefault((i,j),50)
        for a,j in list(self.returns):
            if i!=a:
                continue
            if r.gap(g.cars[j],c)>0:
                self.event(i,"RETURNED",other=j)
            elif self.returns[i,j]>1 and running(c):
                self.returns[i,j] -= 1
                continue
            else:
                self.offences[i] += 1
                self.event(i,"SHADOW_GAIN",other=j,candidate=10 if self.offences[i]==1 else DRIVE)
            del self.returns[i,j]

    def crossings(self,previous,traces,events):
        # 只判有明确方向的主动越线。 Require a directed crossing and driver input.
        g,r = self.g,self.g.control
        protected = [j for j in r.active if g.pits[j]["phase"] in PROTECTED and
                     (not g.balanced or g.pits[j]["phase"]=="EXIT_LANE" or
                      (g.pits[j]["phase"]=="COMMITTED" and g.cars[j]["v"]<=g.cap+12)) and
                     (g.legacy_guidance or g.pits[j]["phase"]=="EXIT_LANE" or
                      g.side*g.cars[j]["left"]>=self.geometry["entry_inner"])]
        for i in r.active:
            c,old = g.cars[i],previous[i]
            p = g.pits[i]
            if (p["phase"]=="COMMITTED" or (not g.balanced and p["phase"]=="CLEARED")
                    or c["lane"]!="TRACK"):
                continue
            exit_car = p["phase"]=="EXIT_LANE"
            if g.balanced:
                following = exit_car and any(abs(c.get("line_target",0.)-self.guide(i,old["s"]+d))<.05
                                             for d in (3,8))
                if not exit_car:
                    self.guide_drift.discard(i)
                self.guided[i] = self.guided[i]+1 if following else 0
            for j in ([i] if exit_car else protected):
                o = g.cars[j]
                if i!=j and abs(r.gap(o,c))>18:
                    continue
                direction = -1 if exit_car else 1
                side = direction*(self.exit_side if g.pits[j]["phase"]=="EXIT_LANE" else g.side)
                line = abs(self.guide(j,o["s"]))-1.35
                if not g.legacy_guidance and g.pits[j]["phase"]!="EXIT_LANE":
                    line = self.geometry["entry_inner"]
                start,end = (side*x["left"]-direction*line+.5*x["width"] for x in (old,c))
                crossed = start<=.12<end
                if g.balanced and exit_car:
                    # A sustained guide command can drift in a tightening bend.
                    # Keep checking the excursion until the driver returns or turns away.
                    crossed |= i in self.guide_drift and end>.12
                    self.guide_drift.discard(i)
                    if crossed and self.guided[i]>=5:
                        self.guide_drift.add(i)
                        continue
                if not crossed or (not g.balanced and side*(c["line_target"]-old["left"])<=0):
                    continue
                if g.balanced:
                    free = getattr(r,"free_left",{}).get(i,c["left"])
                    if side*free-direction*line+.5*c["width"]<=.12:
                        continue
                elif "wall" in traces[i]["reasons"] or (not exit_car and any(
                        i in e[:2] and j not in e[:2] for e in events if e[1] is not None)):
                    continue
                victims = [k for k in r.active if k!=i and (exit_car or k==j) and
                           abs(r.gap(g.cars[k],c))<12 and abs(previous[k]["left"]-old["left"])>1.8]
                key = (i,"exit" if exit_car else "entry" if g.pits[j]["phase"]!="EXIT_LANE" else "main")
                if key not in self.incidents:
                    self.incident_id += 1
                    self.incidents[key] = dict(turn=r.turn,others=victims,level=5,id=self.incident_id)
                    if g.balanced:
                        self.incidents[key]["protected"]=j
                    self.event(i,"CROSS_LINE",incident_id=self.incident_id,corridor=key[1],wheel=[start,end],
                               others=victims,source="DRIVER",trajectory=[old["s"],old["left"],c["s"],c["left"]])
                break
        for key,case in list(self.incidents.items()):
            i = key[0]
            for j in case["others"]:
                if any({a,b}=={i,j} and reason!="rear_end" for a,b,s,reason,*_ in events):
                    case["level"] = DRIVE
                elif traces[j].get("brake",0)>.8 and case["level"]==5:
                    self.event(i,"SHADOW_AVOIDANCE",other=j,candidate=10)
            if (case["level"]==DRIVE or r.turn-case["turn"]>=5 or not running(g.cars[i])
                    or g.cars[i]["lane"]!="TRACK" or (g.balanced and r.turn>=g.max_ticks)):
                if g.balanced and key[1]=="entry" and g.cars[case["protected"]]["lane"]=="TRACK":
                    j = case["protected"]
                    if g.pits[j]["phase"]=="COMMITTED":
                        self.deferred.setdefault(j,[]).append((i,case))
                else:
                    self.line_ticket(i,case)
                del self.incidents[key]
