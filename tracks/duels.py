"""Grip-17 contact responsibility and time-limited position restitution."""
from collections import deque
from race_control import running

WINDOW = 10
RETURN = 50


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

    def begin(self,previous):
        self.history.append(tuple(c["s"] for c in previous))
        self.predictions = {}

    def predict(self,left,right,width,moves,traces):
        r = self.rc
        a,b = moves[left],moves[right]
        if a.left-b.left>=width or a.slide or b.slide:
            return
        if any(not on_track(r.previous[k]) or r.previous[k]["v"]<5 or
               "wall" in traces[k]["reasons"] for k in (left,right)):
            return
        # 只用接触约束前的横移，排除双方同时收线。 Attribute closing motion before separation, not after.
        dl = r.previous[left]["left"]-a.left
        dr = b.left-r.previous[right]["left"]
        i,j,move,other = (left,right,dl,dr) if dl>=dr else (right,left,dr,dl)
        if move<.12 or other>move*.25 or move+other<.08:
            return
        if abs(r.previous[i]["s"]-r.previous[j]["s"])>6:
            return
        self.predictions[frozenset((i,j))]=(i,j,round(move,4))

    def open(self,i,j,reason):
        r = self.rc
        if reason=="rear_end" and r.accelerating[i]>=3:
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
        behind = any(.2<=row[j]-row[i]<13 for row in self.history)
        self.pending[key]=dict(start=r.turn,behind=behind,deadline=None,clear=0)
        r.record(i,r.previous[i]["s"],"contact","investigation",other=j,
                 lateral_m=move,intent="unproven")
        return True

    def orders(self):
        return [dict(seat=i,other=j,deadline=d["deadline"],ticks_left=d["deadline"]-self.rc.turn)
                for (i,j),d in self.pending.items() if d["deadline"] is not None]

    def sanction(self,i,j,reason,level):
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
                 other=j,level=level,intent="suspected" if level in ("STOP_AND_GO","BLACK") else "unproven")

    def review(self,traces):
        r = self.rc
        g = r.game
        for (i,j),d in list(self.pending.items()):
            a,b = g.cars[i],g.cars[j]
            gap = a["s"]-b["s"]
            age = r.turn-d["start"]
            end = not running(a) or r.turn>=getattr(g,"max_ticks",3000)
            hit = (min(i,j),max(i,j)) in r.touching
            victim = traces[j]
            harm = hit and ("track_limits" in victim["reasons"] or
                            (r.previous[j]["v"]-b["v"]>=5 and victim.get("brake",0)<.1))
            ahead = gap>0 if b["finish"] is None else a["finish"] is not None and a["finish"]<b["finish"]
            gained = d["behind"] and ahead and (on_track(b) or b["finish"] is not None)
            if d["deadline"] is None and (harm or gained):
                count = self.offences.get(i,0)+1
                self.offences[i]=count
                if count>=2 or harm:
                    level = (10,"DRIVE_THROUGH","STOP_AND_GO","BLACK")[min(3,count-1)]
                    self.sanction(i,j,"collision_loss" if harm else "repeat_contact",level)
                    del self.pending[i,j]
                    continue
                d["deadline"]=r.turn+RETURN
                r.record(i,a["s"],"contact_gain","give_back",other=j,deadline=d["deadline"])
            if d["deadline"] is None:
                if age<WINDOW and not end and on_track(b):
                    continue
                verdict="racing_incident"
            elif harm:
                self.sanction(i,j,"collision_loss",10)
                del self.pending[i,j]
                continue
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
            r.record(i,a["s"],"contact",verdict,other=j,intent="unproven")
            del self.pending[i,j]
