"""Local F1 race direction. Flags report hazards, never drive the cars."""
from math import cos, floor, sin

from duels import DuelReview
from slow_driving import SlowDriving
from race_control import RaceControl, running, EPS, IMPACT_SPEED


class SportingControl(RaceControl):
    def __init__(self,game,penalties):
        super().__init__(game.cars,game.machines,penalties=penalties)
        self.game=game
        self.pace_review = SlowDriving(len(game.cars)) if game.race_limits and penalties else None
        self.zones={}
        self.contacts=set()
        self.duels=DuelReview(self) if game.physics=="grip-17" and penalties else None
        self.reviews=[]
        self.tick_reviews=[]
        self.last_rear_end={}
        self.accelerating=[0]*len(game.cars)
        self.obstructing=[0]*len(game.cars)
        self.blocked_ticks=0
        self.legacy_contact_flags=game.physics=="grip-11"
        self.squeeze_ticks={}
        self.vsc=False
        self.ending=0
        self.delta={}
        self.vsc_penalised=set()
        self.yellow_entries={}
        self.off_track=set()
        self.stationary=[0]*len(game.cars)
        self.sector=game.length/round(game.length/200)
        for c in game.cars:
            c.update(race_flag="GREEN",vsc_delta=None,vsc_reference=None,blue_for=None,limits_count=0)

    @property
    def yellow(self):
        return bool(self.zones or self.vsc)

    def state(self):
        flag="VSC_ENDING" if self.ending else "VSC" if self.vsc else (
            "DOUBLE_YELLOW" if any(z["double"] for z in self.zones.values()) else
            "YELLOW" if self.zones else "GREEN")
        state=dict(flag=flag,vsc=self.vsc,ending_ticks=self.ending,
                   incidents=[dict(z) for z in self.zones.values()],speed_limit=None)
        if self.game.separate_reviews:
            state["reviews"]=[dict(event) for event in self.tick_reviews]
        if self.duels:
            state["give_back"]=self.duels.orders()
        return state

    def warn(self,i,c,reason):
        if self.penalties is None:
            return
        seconds=10 if reason in ("rear_end","yellow_pass","vsc_pass") else 5
        if getattr(self.game,"stewards",None):
            return self.game.stewards.issue(i,reason,seconds)
        c.update(strikes=c["strikes"]+1,reason=reason,penalty_s=c["penalty_s"]+seconds)
        self.penalties.append(dict(turn=self.turn,seat=i,reason=reason,seconds=seconds))

    def begin(self,previous,active):
        self.previous=previous
        self.active=active
        self.touching=set()
        if self.duels:
            self.duels.begin(previous)
        self.candidates=[]
        self.new={}
        self.tick_reviews=[]

    def record(self,i,s,reason,decision,**details):
        event=dict(turn=self.turn,seat=i,s=round(s,2),reason=reason,decision=decision,**details)
        self.tick_reviews.append(event)
        self.reviews.append(event)

    def hazard(self,i,s,reason,double=False):
        start=s-150
        if self.circuit:
            start%=self.circuit
        self.new[i]=dict(seat=i,s=s,start=start,length=200,double=double,reason=reason,
                         turn=self.turn,ticks=30 if not double else 10)

    def contact(self,i,j,s,reason,normal=0.):
        pair=(i,None) if j is None else (min(i,j),max(i,j))
        if pair not in self.contacts and pair not in self.touching:
            if self.game.separate_reviews:
                if j is None:
                    self.record(i,s,reason,"no_action")
                else:
                    if self.duels and self.duels.open(i,j,reason):
                        self.touching.add(pair)
                        return
                    fault=reason=="rear_end"
                    suspected=False
                    if fault:
                        last=self.last_rear_end.get((i,j))
                        suspected=last is not None and self.turn-last<=300 and self.accelerating[i]>=3
                        self.last_rear_end[i,j]=self.turn
                    if suspected and getattr(self.game,"stewards",None):
                        self.game.stewards.event(i,"SHADOW_REPEAT",other=j,candidate="DRIVE_THROUGH")
                    self.record(i,s,reason,"penalty" if fault and self.penalties is not None else "racing_incident",
                                other=j,intent="suspected" if suspected else "unproven",
                                speed_delta=round(self.previous[i]["v"]-self.previous[j]["v"],2))
            elif self.legacy_contact_flags or (j is None and normal>=IMPACT_SPEED):
                self.hazard(i,s,reason)
            if reason=="rear_end":
                self.warn(i,self.game.cars[i],reason)
        self.touching.add(pair)

    def obstruction(self,i,c,queued):
        g=self.game
        sideways=abs(sin(c["yaw"]))>=.707
        if queued or not running(c) or (c["v"]>=2 and not (sideways and c["v"]<12)):
            self.obstructing[i]=0
            return
        # 仅计算侵入白线内的车身投影。 Count only the footprint inside the track edges.
        half=g.rows[g.index(c["s"])][7]
        radius=(abs(cos(c["yaw"]))*c["width"]+abs(sin(c["yaw"]))*c["length"])/2
        lo,hi=c["left"]-radius,c["left"]+radius
        if lo>=half or hi<=-half:
            self.obstructing[i]=0
            return
        self.obstructing[i]+=1
        if self.obstructing[i]<5:
            return
        reason="sideways" if sideways else "stopped"
        double=lo<half/2 and hi>-half/2
        if i not in self.zones:
            self.record(i,c["s"],reason,"obstruction")
        self.hazard(i,c["s"],reason,double)
        self.new[i].update(turn=self.zones.get(i,self.new[i])["turn"],ticks=1,lo=lo,hi=hi)

    def blocked(self):
        # 同一横截面至少两辆障碍车，且无单车通道。 Require multiple obstacles across one cross-section.
        if len(self.zones)<2:
            return False
        for z in self.zones.values():
            half=self.game.rows[self.game.index(z["s"])][7]
            spans=sorted((o["lo"],o["hi"]) for o in self.zones.values() if abs(self.gap(o,z))<5)
            if len(spans)<2:
                continue
            edge=-half
            for lo,hi in spans:
                if lo-edge>=2.5:
                    break
                edge=max(edge,hi)
            else:
                if half-edge<2.5:
                    return True
        return False

    def squeeze_pair(self,left,right,width,moves):
        # 只看解算前的轨迹，避免给被挤动车辆判责。 Ignore motion induced by the contact solver.
        a,b=moves[left],moves[right]
        if (self.legacy_contact_flags or a.left-b.left>=width-EPS or a.slide or b.slide
                or min(self.previous[left]["v"],self.previous[right]["v"])<=2):
            return None
        dl=self.previous[left]["left"]-a.left
        dr=b.left-self.previous[right]["left"]
        if dl>=.04 and abs(dr)<.01:
            return left,right
        if dr>=.04 and abs(dl)<.01:
            return right,left
        return None

    def zone(self,s):
        matches=[]
        for z in self.zones.values():
            d=s-z["start"]
            if self.circuit:
                d%=self.circuit
            if 0<=d<z["length"]:
                matches.append(z)
        return max(matches,key=lambda z:z["double"],default=None)

    def reference(self,s):
        return .70*min(80.,self.game.limits[self.game.index(s)])

    def check_delta(self,i,old,c,ending):
        # 入区后按 200 米分段累计参考用时差。 Integrate actual minus reference time across marshal sectors.
        d=c["s"]-old["s"]
        if d<0 or c.get("lane","TRACK")!="TRACK":
            self.delta.pop(i,None)
            return
        delta=self.delta.get(i,0.)+.1-d/self.reference(old["s"]+.5*d)
        self.delta[i]=delta
        gate=floor(c["s"]/self.sector)!=floor(old["s"]/self.sector)
        if (gate or ending) and delta<-.10 and i not in self.vsc_penalised:
            self.warn(i,c,"vsc_delta")
            self.vsc_penalised.add(i)

    def review(self,traces,orders=None):
        # 等物理引擎提交接触事件后再判责。 Wait for the engine to commit contact events.
        self.squeeze_ticks={(i,j):self.squeeze_ticks.get((i,j),0)+1 for i,j in self.candidates
                            if (min(i,j),max(i,j)) in self.touching}
        for (i,j),ticks in self.squeeze_ticks.items():
            if ticks==10:
                if getattr(self.game,"stewards",None) and "track_limits" in traces[j]["reasons"]:
                    self.game.stewards.event(i,"SHADOW_SQUEEZE",other=j,candidate="DRIVE_THROUGH")
                self.warn(i,self.game.cars[i],"squeeze")
        g=self.game
        for i in self.active:
            c,old=g.cars[i],self.previous[i]
            if g.finish_review and c["flag"] == "BLACK":
                continue
            if c.get("lane","TRACK")!="TRACK":
                if getattr(g,"stewards",None):
                    g.stewards.pass_zone(i,None,[])
                self.delta.pop(i,None)
                self.yellow_entries.pop(i,None)
                continue
            z=self.zone(old["s"])
            passed = []
            if z or self.vsc:
                for j in self.active:
                    other=g.cars[j]
                    if (j==i or self.previous[j]["v"]<2 or (g.separate_reviews and j in self.zones) or
                            other.get("lane","TRACK")!="TRACK" or not running(other)):
                        continue
                    if 0<self.gap(self.previous[j],old)<13 and self.gap(other,c)<=0:
                        if getattr(g,"stewards",None):
                            passed.append(j)
                        else:
                            self.warn(i,c,"vsc_pass" if self.vsc else "yellow_pass")
            if getattr(g,"stewards",None):
                zone = "VSC" if self.vsc else z["seat"] if z else None
                g.stewards.pass_zone(i,zone,passed)
                g.stewards.shadow(i,traces)
                if not running(c) or (z and not self.zone(c["s"]) and not self.vsc):
                    g.stewards.pass_zone(i,None,[])
                if z and z["double"] and old["v"]>40 and abs(self.gap(c,g.cars[z["seat"]]))<7:
                    g.stewards.event(i,"SHADOW_DOUBLE_YELLOW",candidate="DRIVE_THROUGH")
            if z and z["seat"]!=i:
                start,slow=self.yellow_entries.setdefault(i,(old["v"],old["v"]))
                self.yellow_entries[i]=(start,min(slow,c["v"]))
                if not self.zone(c["s"]) and start>10 and min(slow,c["v"])>start*(.7 if z["double"] else .95):
                    self.warn(i,c,"yellow_speed")
            else:
                self.yellow_entries.pop(i,None)
            if self.vsc:
                self.check_delta(i,old,c,self.ending==1)
            if "track_limits" in traces[i]["reasons"]:
                if i not in self.off_track:
                    self.off_track.add(i)
                    if "contact" not in traces[i]["reasons"] and not (getattr(g,"stewards",None) and any(
                            seat==i for seat,_ in g.stewards.incidents)):
                        c["limits_count"]+=1
                        if c["limits_count"]==3:
                            c.update(flag="BLACK_WHITE",reason="track_limits")
                        elif getattr(g,"experimental_limits",False) and c["limits_count"]>=5:
                            count = c["limits_count"]
                            if count>=8:
                                c.update(flag="BLACK",reason="track_limits",finish=None,classified=False)
                            else:
                                g.stewards.issue(i,"track_limits",{5:10,6:"DRIVE_THROUGH",7:"STOP_AND_GO"}[count])
                        elif c["limits_count"]>3:
                            self.warn(i,c,"track_limits")
            else:
                self.off_track.discard(i)
            if g.finish_review and c["flag"] == "BLACK":
                continue
            if c["finish"] is not None:
                c["flag"]="CHEQUERED"
                continue
            queued=c["v"]<2 and any(j!=i and (not g.current_physics or running(g.cars[j])) and 0<self.gap(g.cars[j],c)<9 and
                                    abs(g.cars[j]["left"]-c["left"])<2 for j in self.active)
            self.slow[i]=self.slow[i]+1 if c["v"]<2 and not queued else 0
            self.stationary[i]=self.stationary[i]+1 if self.slow[i] and c["v"]<.2 else 0
            if g.separate_reviews:
                self.obstruction(i,c,queued)
            elif self.slow[i]>=5:
                self.hazard(i,c["s"],"stopped",True)
            if self.stationary[i]>=100:
                c.update(flag="RETIRED",reason="stopped")
                if not g.current_physics:
                    c["v"] = 0.
                else:
                    self.new.pop(i,None)
                    self.zones.pop(i,None)
                self.slow[i]=0
        if self.duels:
            self.duels.review(traces)
        if self.pace_review and orders is not None:
            self.pace_review.review(self,orders,traces)
        self.contacts=self.touching
        if g.separate_reviews:
            self.zones=self.new
            self.blocked_ticks=self.blocked_ticks+1 if self.blocked() else 0
            deploy=self.blocked_ticks>=20 or getattr(self,"course_hold",False)
        else:
            for key,z in list(self.zones.items()):
                z["ticks"]-=1
                if not z["ticks"]:
                    del self.zones[key]
            self.zones.update(self.new)
            deploy=any(self.slow[z["seat"]]>=20 and z["double"] for z in self.zones.values())
        if deploy:
            self.vsc=True
            self.ending=0
        elif self.vsc:
            if not self.ending:
                self.ending=100
            else:
                self.ending-=1
                if not self.ending:
                    self.vsc=False
                    self.delta.clear()
                    self.vsc_penalised.clear()
        for i,c in enumerate(g.cars):
            road=running(c) and c.get("lane","TRACK")=="TRACK"
            z=self.zone(c["s"]) if road else None
            c["race_flag"]=("DOUBLE_YELLOW" if z["double"] else "YELLOW") if z else "GREEN"
            c["blue_for"]=None
            if road and self.circuit and not self.vsc and not z:
                behind=[(self.gap(c,o),j) for j,o in enumerate(g.cars)
                        if running(o) and o["lane"]=="TRACK" and o["s"]>c["s"] and
                        o["v"]>c["v"] and 0<self.gap(c,o)<1.2*o["v"]]
                if behind:
                    c["blue_for"]=min(behind)[1]
            c["vsc_delta"]=round(self.delta.get(i,0.),4) if road and self.vsc else None
            c["vsc_reference"]=round(self.reference(c["s"]),3) if road and self.vsc else None
