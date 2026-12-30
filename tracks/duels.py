"""Contact responsibility and time-limited position restitution."""
from collections import deque
from race_control import running

WINDOW = 10
RETURN = 50
BRAKE_WINDOW = 4


def on_track(c):
    return running(c) and c.get("lane","TRACK")=="TRACK" and not c.get("ghost")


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
