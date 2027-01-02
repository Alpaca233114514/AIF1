"""Contact responsibility and time-limited position restitution."""
from collections import deque
from typing import NamedTuple
from race_control import running

WINDOW = 10
RETURN = 50
BRAKE_WINDOW = 4


def on_track(c):
    return running(c) and c.get("lane","TRACK")=="TRACK" and not c.get("ghost")


class Approach(NamedTuple):
    gap: float
    offset: float
    rear: float
    lead: float
    rear_x: float
    lead_x: float
    brake: float
    lead_brake: float
    throttle: float
    disturbed: bool


def queue_risk(p,length):
    # 前车相对静止障碍的制动余量。 Compare stopping travel to half a car plus one tick of closing.
    return p.lead**2/20 <= length*.5+.1*max(0,p.rear-p.lead)


def unbraked_approach(history,width,length):
    last = history[-1]
    for ticks,q in enumerate(reversed(history),1):
        if (q.disturbed or abs(q.lead-last.lead)>=1.5 or abs(q.offset)>=width-.45
                or q.gap<length-1.e-6 or q.rear-q.lead<8):
            break
        # 忽略最后两步，避免接触前才松油门改变先前证据。 Ignore last-moment pedal changes.
        if ticks>2 and (q.brake>=.1 or q.throttle<.5):
            break
        closing = q.rear-q.lead
        if ticks>=10 and q.gap-length>=.2*closing+closing**2/20:
            return True
    return False


def assess_impact(reason, history, *, width, length, shift, normal, curve, traffic, blocked, clear):
    """Review a nose-to-tail impact using only the approach and the free paths."""
    rows = history[-10:]
    p = rows[-1]
    slow = queue_risk(p,length)
    if reason not in ("contact","rear_end"):
        return reason, "prior"
    prior = reason=="rear_end" and not slow
    if prior and not clear:
        return reason, "prior"
    if blocked or len(rows)<10 or any(q.disturbed for q in rows):
        return (reason if prior else "contact"), "interference"
    rear, lead = shift
    end = p.offset+rear-lead
    if (abs(p.offset)>width-.35 or abs(end)>width-.35 or normal<7 or
            p.rear-p.lead<8 or any(q.gap<length-1.e-6 for q in rows)):
        return (reason if prior else "contact"), "oblique"
    if traffic:
        return (reason if prior else "contact"), "traffic"
    # 无阻直道持续重刹，排除正常制动区和受撞恢复。 Only free, sustained braking.
    if (clear and rows[-6].lead-p.lead>=8 and all(q.lead_brake>=.65 and
            abs(q.offset)<width-.35 for q in rows[-6:])):
        return "brake_check", "sustained_braking"
    if prior:
        return reason, "prior"
    if slow:
        # 以早期净距和相对制动距离判断，不按碰撞瞬间的前车速度切分。
        # Require time and room to slow while the queue speed is stable.
        if abs(lead)<.1 and abs(rear)<.1 and unbraked_approach(history,width,length):
            return "rear_end", "unbraked"
        return "contact", "slow_approach"
    recent = rows[-4:]
    if (abs(curve)<.0025 or rear*lead<=0 or abs(rear)<=abs(lead)
            or abs(end)>=abs(p.offset) or abs(p.offset)>=width-.5
            or p.offset*lead>=0 or any(q.rear-q.lead<8 for q in recent)
            or max(q.brake for q in recent)>=.8 or max(q.lead_brake for q in recent)>=.8):
        return "contact", "uncertain_path"
    for a,b in zip(recent,recent[1:]):
        # 两车同向，前车远离后车，只有后车在收窄横向距离。
        # The lead is moving away. Only the follower closes the lateral gap.
        if (a.gap<=b.gap or abs(a.offset)<=abs(b.offset) or a.offset*b.offset<=0
                or (b.lead_x-a.lead_x)*lead<=0 or (b.rear_x-a.rear_x)*rear<=0):
            return "contact", "crossing"
    return "rear_end", "converging"


def following_fault(history, width, length, shift, normal):
    """A sustained overlap of predicted lanes may cross the centre without a cut-in."""
    if len(history) < 10 or normal < 7 or any(q.disturbed for q in history[-10:]):
        return False
    rows = history[-5:]
    if any(q.gap < length-1.e-6 or q.rear-q.lead < 8 or q.lead < 8
           or max(q.brake,q.lead_brake) >= .8 for q in rows):
        return False
    if any(b.gap >= a.gap for a,b in zip(rows,rows[1:])):
        return False
    start, last = rows[0], rows[-1]
    end = last.offset + shift[0]-shift[1]
    if abs(end) > width-.45 or abs(last.offset) > width-.45:
        return False
    offsets = [q.offset for q in rows]+[end]
    if max(map(abs,offsets)) > width-.45:
        return False
    # 限制横穿和前车主动收线。 A closing lead must not manufacture a following fault.
    if max(offsets)-min(offsets) > width*.6:
        return False
    toward = (last.lead_x + shift[1] - start.lead_x) * (1 if start.offset>0 else -1)
    if abs(start.offset) > width*.25 and abs(end) < abs(start.offset) and toward > .35:
        return False
    return all(abs(a-b) <= .75 for a,b in zip(offsets,offsets[1:]))


def displaced_follower(rows, width):
    """A late move can finish just before impact, leaving the final tick deceptively straight."""
    if len(rows) < 4:
        return False
    a, b = rows[-4], rows[-1]
    sign = 1 if a.offset>0 else -1
    return (abs(a.offset) >= width+.2 and abs(b.offset) < width-.35
            and sign*(b.lead_x-a.lead_x) >= .8 and abs(b.rear_x-a.rear_x) <= .25
            and all(sign*(q.lead_x-p.lead_x)>=-.04 for p,q in zip(rows[-4:],rows[-3:])))


class DuelReview:
    def __init__(self,control):
        self.rc = control
        self.history = deque(maxlen=5)
        self.pending = {}
        self.offences = {}
        self.last = {}
        self.repeats = {}
        self.inputs = deque(maxlen=5)
        self.braking = {}
        self.recovery = {}
        self.approach = deque(maxlen=60)

    def begin(self,previous):
        self.history.append(tuple(c["s"] for c in previous))
        self.predictions = {}

    def predict(self,left,right,width,moves,traces):
        r = self.rc
        a,b = moves[left],moves[right]
        modern = r.game.balanced
        if a.left-b.left>=width or (not modern and (a.slide or b.slide)):
            return
        if any(not on_track(r.previous[k]) or r.previous[k]["v"]<5 or
               (not modern and "wall" in traces[k]["reasons"]) for k in (left,right)):
            return
        # 只用接触约束前的横移，排除双方同时收线。 Attribute closing motion before separation, not after.
        dl = r.previous[left]["left"]-a.left
        dr = b.left-r.previous[right]["left"]
        i,j,move,other = (left,right,dl,dr) if dl>=dr else (right,left,dr,dl)
        if move<.12 or other>move*.25 or move+other<.08:
            return
        if abs(self.gap(r.previous[i],r.previous[j]))>6:
            return
        self.predictions[frozenset((i,j))]=(i,j,round(move,4))

    def gap(self,a,b):
        return self.rc.gap(a,b) if self.rc.game.balanced else a["s"]-b["s"]

    def track_gain(self,i,traces):
        r = self.rc
        c = r.game.cars[i]
        if "track_limits" not in traces[i]["reasons"] or ("contact" in traces[i]["reasons"]
                and not traces[i].get("outside_free")) or r.left_after_finish(i):
            return
        for j in r.active:
            other = r.game.cars[j]
            if (j==i or r.previous[j]["v"]<5 or (i,j) in self.pending or
                    not 0<r.gap(r.previous[j],r.previous[i])<13 or r.gap(c,other)<=0):
                continue
            if not on_track(other) and (other["finish"] is None or c["finish"] is None
                                        or c["finish"]>=other["finish"]):
                continue
            if r.game.gain_at_crossing:
                # 与旗区超车同看交会点，一次超车只由一条规则处理。 The flag review owns passes made inside a zone.
                old = r.previous[i]
                before,after = r.gap(r.previous[j],old),r.gap(c,other)
                if r.zone(old["s"]+before/(before+after)*(c["s"]-old["s"])):
                    continue
            self.pending[i,j]=dict(start=r.turn,behind=True,deadline=None,clear=0,limits=True)

    def free_straight(self,i):
        r = self.rc
        g,c = r.game,r.previous[i]
        if (r.vsc or r.zone(c["s"]) or not g.straights[g.index(c["s"])] or
                (g.multi and g.pits[i]["phase"] not in ("RACING","REQUESTED"))):
            return False
        # A straight before a braking zone is not evidence of deliberate blocking.
        horizon = 20+c["v"]**2/28
        if any(g.by_seat[i][g.index(c["s"]+d)]<c["v"]+5 for d in range(0,int(horizon),6)):
            return False
        return not any(j!=i and 0<r.gap(r.previous[j],c)<horizon
                       and abs(r.previous[j]["left"]-c["left"])<3. for j in r.active)

    def rear_impact(self,i,j,free,speed):
        # Pin the reference to the first hit. Continuing pressure cannot renew it.
        r = self.rc
        if (min(i,j),max(i,j)) not in r.contacts and speed>max(free,r.previous[j]["v"]):
            self.recovery[i,j] = r.turn,free

    def commands(self,traces,moves=None):
        r = self.rc
        if getattr(r.game,"impact_review",False):
            self.approach.append((r.previous,traces,r.contacts,r.vsc))
        if self.recovery:
            self.recovery = {(i,j):(turn,free) for (i,j),(turn,free) in self.recovery.items()
                             if r.turn-turn<=BRAKE_WINDOW and (min(i,j),max(i,j)) in r.contacts
                             and moves and j in moves and r.previous[j]["v"]>free and moves[j].speed>=free}
        self.inputs.append(tuple(t.get("throttle",0) if t.get("brake",0)<.1 else 0 for t in traces))
        for j in r.active:
            if traces[j].get("brake",0)<=.8:
                continue
            returning = any(a==j and case["deadline"] is not None for (a,_),case in self.pending.items())
            if not returning and self.free_straight(j):
                # Remember which pursuer caused this correction, including on a later review.
                self.braking[j] = r.turn,{i for i,lead in self.recovery if lead==j}

    def longitudinal(self,i,j,start,end,width):
        r = self.rc
        a,b = r.previous[i],r.previous[j]
        lead_move = r.free_left[j]-b["left"]
        if (abs(start)>=width-.2 and abs(end)<width and abs(lead_move)>=.12
                and start*lead_move>0 and abs(r.free_left[i]-a["left"])<abs(lead_move)*.25):
            return "late_chop"
        brake,recovered = self.braking.get(j,(-100,()))
        if r.turn-brake<=BRAKE_WINDOW and i not in recovered and not r.vsc and not r.zone(b["s"]):
            return "brake_check"
        if ("contact" in r.free_reasons[j] or "wall" in r.free_reasons[j]
                or r.previous[i]["v"]<5 or j in r.zones):
            return "contact"
        square = abs(start)<width and abs(lead_move)<.1 and b["v"]>=5
        return "rear_end" if square and a["v"]-b["v"]>=8 else "contact"

    def impact(self,i,j,reason,event,width,grid):
        r = self.rc
        g = r.game
        a,b = r.previous[i],r.previous[j]
        pair = {i,j}
        chain = any(pair.intersection((x.a,x.b)) and pair!={x.a,x.b}
                    for x in grid.impacts[:grid.hits])
        damage = [max(v-u for v,u in zip(grid.bodies[k].damage,grid.start_bodies[k].damage))
                  for k in (i,j)]
        detached = any(any(grid.outputs[k].detached) for k in (i,j))
        parts = (event.part_a,event.part_b) if event.a==i else (event.part_b,event.part_a)
        length = .5*(a["length"]+b["length"])
        first = (min(i,j),max(i,j)) not in r.contacts
        basis = "multiple" if chain else "secondary"
        modern = g.impact_review == 2
        bare_nose = modern and parts==(-1,1) and grid.start_bodies[i].damage[0]>=1.
        if first and (parts==(0,1) or bare_nose) and r.gap(b,a)>=length-1.e-6 and self.approach:
            samples = []
            for prev,ts,contacts,vsc in self.approach:
                c,l = prev[i],prev[j]
                disturbed = (vsc or not on_track(c) or not on_track(l)
                             or any(pair.intersection(key) for key in contacts))
                samples.append(Approach(r.gap(l,c),c["left"]-l["left"],c["v"],l["v"],
                                        c["left"],l["left"],ts[i].get("brake",0),
                                        ts[j].get("brake",0),ts[i].get("throttle",0),disturbed))
            traffic = any(k not in pair and abs(r.gap(r.previous[k],b))<12 and
                          abs(r.previous[k]["left"]-b["left"])<3.6 for k in r.active)
            excluded = {"wall","off","track_limits","rollover","wheel_loss","contact"}
            blocked = chain or any(k in r.zones or r.zone(r.previous[k]["s"]) or
                                   excluded & r.free_reasons[k] for k in pair)
            clear = (len(samples)>=6 and all(q.lead_brake>=.65 for q in samples[-6:])
                     and (i,j) not in self.recovery and not self.pending and self.free_straight(j)
                     and all(self.clear_approach(j,prev) for prev,_,_,_ in list(self.approach)[-6:]))
            shift = (r.free_left[i]-a["left"],r.free_left[j]-b["left"])
            if not bare_nose:
                reason,basis = assess_impact(reason,samples,width=width,length=length,
                    shift=shift,normal=event.closing,curve=g.rows[g.index(b["s"])][8],
                    traffic=traffic,blocked=blocked,clear=clear)
            if modern:
                free = (not blocked and not traffic and not r.vsc and not self.pending.get((i,j))
                        and all(r.previous[k]["race_flag"]=="GREEN" and abs(r.previous[k]["yaw"])<.35
                                and g.pits[k]["phase"] in ("RACING","REQUESTED") for k in pair))
                if reason=="rear_end" and displaced_follower(samples,width):
                    reason,basis = "contact","lead_crossing"
                elif (reason=="contact" and free and not queue_risk(samples[-1],length)
                      and following_fault(samples,width,length,shift,event.closing)):
                    reason,basis = "rear_end","following"
        if modern and first and reason=="rear_end" and chain:
            # 仅考虑更早的撞击。 A later impact cannot excuse the first offender.
            if any(x.time<event.time and x.closing>=7 and pair.intersection((x.a,x.b))
                   and pair!={x.a,x.b} for x in grid.impacts[:grid.hits]):
                reason,basis = "contact","earlier_impact"
        if (max(damage)>=.25 or detached or basis in ("unbraked","sustained_braking","converging","following","earlier_impact","lead_crossing")
                or (first and parts==(0,1))):
            r.record(i,a["s"],"impact_review","reviewed",other=j,basis=basis,
                     damage_delta=[round(v,5) for v in damage],detached=detached,
                     speed_delta=round(a["v"]-b["v"],2),normal_mps=round(event.closing,3))
        return reason

    def clear_approach(self,j,prev):
        r = self.rc
        g,c = r.game,prev[j]
        horizon = 20+c["v"]**2/28
        return (g.straights[g.index(c["s"])] and
                all(g.by_seat[j][g.index(c["s"]+d)]>=c["v"]+5 for d in range(0,int(horizon),6))
                and not any(k!=j and on_track(v) and 0<r.gap(v,c)<horizon
                            and abs(v["left"]-c["left"])<3. for k,v in enumerate(prev)))

    def powered_rear_hit(self,i,j,start,end,width):
        # 首次前翼撞尾翼。 Do not infer fault from post-impact movement.
        r = self.rc
        a,b = r.previous[i],r.previous[j]
        if (r.vsc or r.zone(b["s"]) or j in r.zones or not on_track(a) or not on_track(b)
                or b["v"]<5 or a["v"]-b["v"]<12 or abs(start)>width-.5 or abs(end)>width-.5
                or any({"contact","wall","off","slip","track_limits"} & r.free_reasons[k] for k in (i,j))
                or any(i in pair or j in pair for pair in r.contacts)):
            return False
        # 排除前车突然单向切入。 Both cars must already be following the bend.
        follow = r.free_left[i]-a["left"]
        lead = r.free_left[j]-b["left"]
        return (lead*follow>0 and abs(follow)>=.35*abs(lead)
                and len(self.inputs)>=3 and min(row[i] for row in list(self.inputs)[-3:])>=.6)

    def open(self,i,j,reason):
        r = self.rc
        if reason in ("late_chop","brake_check"):
            self.sanction(j,i,reason,10)
            return True
        pressing = r.accelerating[i]>=3
        if r.game.balanced and len(self.inputs)>=3:
            pressing = sum(row[i] for row in self.inputs)/len(self.inputs)>=.6
        if reason=="rear_end" and pressing:
            last = r.last_rear_end.get((i,j))
            if last is not None and r.turn-last<=300:
                r.last_rear_end[i,j]=r.turn
                self.repeats[i]=self.repeats.get(i,0)+1
                self.sanction(i,j,"repeat_contact","STOP_AND_GO" if self.repeats[i]==1 else "BLACK")
                return True
        if reason!="contact":
            return False
        evidence = self.predictions.get(frozenset((i,j)))
        if not evidence:
            return False
        i,j,move = evidence
        key = i,j
        if key in self.pending or r.turn-self.last.get(key,-100)<10:
            return True
        self.last[key]=r.turn
        # 车心刚换位时车身仍可能重叠。 Include a pass completed just before the contact tick.
        behind = any(.2<=self.gap({"s":row[j]},{"s":row[i]})<13 for row in self.history)
        self.pending[key]=dict(start=r.turn,behind=behind,deadline=None,clear=0)
        r.record(i,r.previous[i]["s"],"contact","investigation",other=j,
                 lateral_m=move,intent="unproven")
        return True

    def orders(self):
        return [dict(seat=i,other=j,deadline=d["deadline"],ticks_left=d["deadline"]-self.rc.turn)
                for (i,j),d in self.pending.items() if d["deadline"] is not None]

    def collision(self,i,j,reason,**evidence):
        count = self.offences.get(i,0)+1
        self.offences[i] = count
        self.sanction(i,j,reason,(10,"DRIVE_THROUGH","STOP_AND_GO","BLACK")[min(3,count-1)],**evidence)

    def sanction(self,i,j,reason,level,**evidence):
        r = self.rc
        g,c = r.game,r.game.cars[i]
        if level=="BLACK":
            c.update(flag="BLACK",reason=reason,finish=None)
            if g.multi:
                c["classified"]=False
        elif getattr(g,"stewards",None):
            g.stewards.issue(i,reason,level)
        else:
            seconds={"DRIVE_THROUGH":20,"STOP_AND_GO":30}.get(level,level)
            c.update(strikes=c["strikes"]+1,reason=reason,penalty_s=c["penalty_s"]+seconds)
            r.penalties.append(dict(turn=r.turn,seat=i,reason=reason,seconds=seconds))
        r.record(i,c["s"],reason,"disqualified" if level=="BLACK" else "penalty",
                 other=j,level=level,intent="suspected" if level in ("STOP_AND_GO","BLACK") else "unproven",
                 **evidence)

    def review(self,traces):
        r = self.rc
        g = r.game
        for (i,j),d in list(self.pending.items()):
            a,b = g.cars[i],g.cars[j]
            gap = self.gap(a,b)
            age = r.turn-d["start"]
            end = not running(a) or r.turn>=getattr(g,"max_ticks",3000)
            hit = (min(i,j),max(i,j)) in r.touching
            victim = traces[j]
            outside = "track_limits" in victim["reasons"]
            if g.balanced:
                side = 1 if b["left"]>0 else -1
                if side*b.get("line_target",0.)>g.rows[g.index(b["s"])][7] and side*b["left"]>g.rows[g.index(b["s"])][7]:
                    outside = False
                elif "wall" in victim["reasons"]:
                    outside = True
            harm = hit and (outside or
                            (r.previous[j]["v"]-b["v"]>=5 and victim.get("brake",0)<.1))
            ahead = gap>0 if b["finish"] is None else a["finish"] is not None and a["finish"]<b["finish"]
            gained = d["behind"] and ahead and (on_track(b) or b["finish"] is not None)
            if d["deadline"] is None and (harm or gained):
                count = self.offences.get(i,0)+1
                if count>=2 or harm:
                    self.collision(i,j,"collision_loss" if harm else "repeat_contact")
                    del self.pending[i,j]
                    continue
                self.offences[i]=count
                d["deadline"]=r.turn+RETURN
                r.record(i,a["s"],"limits_gain" if d.get("limits") else "contact_gain","give_back",other=j,deadline=d["deadline"])
            if d["deadline"] is None:
                if age<WINDOW and not end and on_track(b):
                    continue
                verdict="racing_incident"
            elif harm:
                self.sanction(i,j,"collision_loss",10)
                del self.pending[i,j]
                continue
            elif (g.balanced and on_track(b) and b["v"]<5 and not hit and
                  r.turn-d["start"]>=5 and not r.vsc and not r.zone(b["s"])):
                verdict="cancelled"
            elif not on_track(b) and b["finish"] is None:
                verdict="cancelled"
            else:
                d["clear"]=d["clear"]+1 if gap<=-1 and not hit and on_track(a) else 0
                if d["clear"]>=3 or (b["finish"] is not None and (a["finish"] is None or b["finish"]<a["finish"])):
                    verdict="returned"
                elif end or r.turn>=d["deadline"] or not on_track(a):
                    self.sanction(i,j,"no_return",10)
                    del self.pending[i,j]
                    continue
                else:
                    continue
            if g.balanced and d["deadline"] is not None and verdict in ("returned","cancelled"):
                self.offences[i]=max(0,self.offences[i]-1)
            r.record(i,a["s"],"contact",verdict,other=j,intent="unproven")
            del self.pending[i,j]
