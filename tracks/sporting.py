"""Local F1 race direction. Flags report hazards, never drive the cars."""
from math import cos, floor, hypot, sin

from duels import DuelReview
from slow_driving import SlowDriving
from race_control import RaceControl, running, EPS, IMPACT_SPEED


VSC_BRAKING_TICKS = 50
VSC_BRAKE_REQUEST = .5


class SportingControl(RaceControl):
    def __init__(self,game,penalties):
        super().__init__(game.cars,game.machines,penalties=penalties)
        self.game=game
        self.blue=None
        self.weaving=None
        self.space=None
        self.pace_review = SlowDriving(len(game.cars)) if game.race_limits and penalties else None
        self.zones={}
        self.contacts=set()
        self.duels=DuelReview(self) if (game.physics=="grip-17" or game.balanced) and penalties else None
        self.stewarding = ("contact-1" if not self.duels else "contact-2" if not game.balanced
                           else "contact-4" if game.refined else "contact-3")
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
        self.pass_at_crossing=(game.physics=="grip-17" or game.balanced) and penalties
        self.yellow_entries={}
        self.limit_ticks={}
        self.recoveries={}
        self.slow_debt=[0]*len(game.cars)
        self.wall_tick = [-100]*len(game.cars)
        self.recovery_until = [0]*len(game.cars)
        self.ties=set()
        self.entry_at={}
        self.vsc_charged={}
        self.first_gate={}
        self.pressure={}
        self.investigated=set()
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
        pairs = getattr(self.game,"blue_pairs",None)
        if pairs and pairs.active:
            state["blue_pairs"] = [list(row) for row in sorted(pairs.active)]
        if pairs and pairs.guarded:
            state["blue_guards"] = [list(row) for row in sorted(pairs.guarded)]
        if self.game.separate_reviews:
            state["reviews"]=[dict(event) for event in self.tick_reviews]
        if self.duels:
            state["give_back"]=self.duels.orders()
        return state

    def warn(self,i,c,reason,seconds=None):
        if self.penalties is None:
            return
        if seconds is None:
            seconds=10 if reason in ("rear_end","yellow_pass","vsc_pass") else 5
        if getattr(self.game,"stewards",None):
            return self.game.stewards.issue(i,reason,seconds)
        c.update(strikes=c["strikes"]+1,reason=reason,penalty_s=c["penalty_s"]+seconds)
        self.penalties.append(dict(turn=self.turn,seat=i,reason=reason,seconds=seconds))

    def begin(self,previous,active):
        self.previous=previous
        self.active=active
        self.touching=set()
        self.entry_at.clear()
        if self.duels:
            self.duels.begin(previous)
        self.candidates=[]
        self.pushes={}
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
        if self.space and reason=="contact" and pair in self.space.last:
            self.touching.add(pair)
            self.investigated.add(pair)
            return
        if (self.game.balanced and self.duels and j is not None and pair in self.contacts
                and pair not in self.touching and pair not in self.investigated):
            if self.duels.open(i,j,reason):
                self.investigated.add(pair)
        if pair not in self.contacts and pair not in self.touching:
            if self.game.separate_reviews:
                if j is None:
                    self.record(i,s,reason,"no_action")
                else:
                    if self.space and reason in ("contact","rear_end"):
                        cut = self.space.hit(self,i,j,lateral=reason=="contact")
                        if cut:
                            offender, other, evidence = cut
                            self.space.last[pair] = self.turn
                            self.touching.add(pair)
                            self.investigated.add(pair)
                            self.duels.collision(offender,other,"unsafe_merge",**evidence)
                            return
                    if self.duels and self.duels.open(i,j,reason):
                        if self.game.balanced:
                            self.investigated.add(pair)
                        self.touching.add(pair)
                        return
                    fault=reason=="rear_end"
                    suspected=False
                    if fault:
                        if self.game.balanced:
                            self.investigated.add(pair)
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
        if self.game.balanced and a.left-b.left<width-EPS and min(
                self.previous[left]["v"],self.previous[right]["v"])>5:
            dl=self.previous[left]["left"]-a.left
            dr=b.left-self.previous[right]["left"]
            if dl>.01 and abs(dr)<.01:
                self.pushes[left,right]=dl
            if dr>.01 and abs(dl)<.01:
                self.pushes[right,left]=dr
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

    def flag_passes(self,i,z):
        """Yield passes in time order, using the same linear progress as the timing line."""
        g=self.game
        old,c=self.previous[i],g.cars[i]
        for j in self.active:
            other=g.cars[j]
            if (j==i or self.previous[j]["v"]<2 or (g.separate_reviews and j in self.zones)
                    or (other.get("lane","TRACK")!="TRACK" and j not in self.entry_at)):
                continue
            before=self.gap(self.previous[j],old)
            after=self.gap(other,c)
            if g.balanced:
                was_behind = 0<before<13 or (before==0 and (i,j) in self.ties)
                self.ties.discard((i,j))
                if was_behind and after==0:
                    self.ties.add((i,j))
                if not was_behind or after>=0 or min(self.previous[j]["v"],other["v"])<5:
                    continue
            elif not 0<before<13 or after>0:
                continue
            if not self.pass_at_crossing:
                if running(other):
                    yield 0,"VSC" if self.vsc else z["seat"],j
                continue
            # 同步冲线只按计时顺序，冲线后的位移不再产生超车。
            if not running(other) and (other["finish"] is None or c["finish"] is None
                                       or c["finish"]>=other["finish"]):
                continue
            fraction=before/(before-after)
            # A pass before pit takeover still occurred on the road.
            if fraction>=min(self.entry_at.get(i,2.),self.entry_at.get(j,2.)):
                continue
            s=old["s"]+fraction*(c["s"]-old["s"])
            if c["finish"] is not None and s>c.get("completed",1)*g.length:
                continue
            if self.vsc:
                yield fraction,"VSC",j
            elif zone:=self.zone(s):
                yield fraction,zone["seat"],j

    def review_passes(self,i,c,z,stewards):
        if not (z or self.vsc or (self.pass_at_crossing and self.zones)):
            return
        for _,zone,j in sorted(self.flag_passes(i,z)):
            if stewards:
                stewards.pass_zone(i,zone,[j])
            else:
                self.warn(i,c,"vsc_pass" if self.vsc else "yellow_pass")

    def reference(self,s):
        return .70*min(80.,self.game.limits[self.game.index(s)])

    def check_delta(self,i,old,c,ending,pedal=0.):
        # 入区后按 200 米分段累计参考用时差。 Integrate actual minus reference time across marshal sectors.
        d=c["s"]-old["s"]
        if self.game.balanced:
            # Keep the debt through pit visits. Never bill the same deficit twice.
            delta = self.delta.get(i,0.)
            if d>=0:
                delta += .1-d/self.reference(old["s"]+.5*d)
            self.delta[i]=delta
            gate = floor(c["s"]/self.sector)!=floor(old["s"]/self.sector)
            settle = gate or ending or c.get("lane","TRACK")!="TRACK" or not running(c)
            if i in self.first_gate:
                # 欠时从见旗首步累计。 Defer one crossing only while braking, never reset the debt.
                start,pending = self.first_gate[i]
                braking = (pedal <= -VSC_BRAKE_REQUEST and d >= 0.
                           and (c["v"] < old["v"] or max(c["v"],old["v"]) < .2))
                if (not braking or self.turn-start >= VSC_BRAKING_TICKS or ending or not running(c)
                        or c["lane"]!="TRACK" or (pending and (gate or delta >= -.1))):
                    del self.first_gate[i]
                    settle = settle or pending
                elif gate:
                    if delta < -.1:
                        self.first_gate[i] = start,True
                        settle = False
                    else:
                        del self.first_gate[i]
            if settle:
                due = 5*(1+floor((-delta-.1)/4)) if delta<-.1 else 0
                paid = self.vsc_charged.get(i,0)
                if due>paid:
                    self.warn(i,c,"vsc_delta",due-paid)
                    self.vsc_charged[i]=due
            return
        if d<0 or c.get("lane","TRACK")!="TRACK":
            self.delta.pop(i,None)
            return
        delta=self.delta.get(i,0.)+.1-d/self.reference(old["s"]+.5*d)
        self.delta[i]=delta
        gate=floor(c["s"]/self.sector)!=floor(old["s"]/self.sector)
        if (gate or ending) and delta<-.10 and i not in self.vsc_penalised:
            self.warn(i,c,"vsc_delta")
            self.vsc_penalised.add(i)

    def limit(self,i,c,solo):
        g=self.game
        c["limits_count"]+=1
        if solo:
            self.warn(i,c,"track_limits")
        elif c["limits_count"]==3:
            c.update(flag="BLACK_WHITE",reason="track_limits")
        elif getattr(g,"experimental_limits",False) and c["limits_count"]>=5:
            count = c["limits_count"]
            if count>=8:
                c.update(flag="BLACK",reason="track_limits",finish=None,classified=False)
            else:
                g.stewards.issue(i,"track_limits",{5:10,6:"DRIVE_THROUGH",7:"STOP_AND_GO"}[count])
        elif c["limits_count"]>3:
            self.warn(i,c,"track_limits")

    def left_after_finish(self,i):
        # 冲线即完赛，之后的出界不再影响比赛。 The race ends at the line, not at the end of the tick.
        g,c = self.game,self.game.cars[i]
        if not g.finish_limits or c["finish"] is None:
            return False
        trip = g.engine.grid.departures.get(i)
        return trip is not None and trip[0]>c.get("completed",1)*g.length

    def recovery_limit(self,i,c,trace):
        reasons = trace["reasons"]
        state = self.recoveries.get(i)
        if "track_limits" not in reasons or self.left_after_finish(i):
            if (state and state["slow"] and c["v"]<=2 and c["finish"] is None
                    and "track_limits" not in reasons):
                inside = abs(c["left"])+.5*c["width"] <= self.game.half_width(c["s"])
                state["inside"] = state["inside"]+1 if inside else 0
                if state["inside"]<5 and self.turn<state["deadline"]:
                    state["clean"] = False
                    return False
            self.limit_ticks.pop(i,None)
            self.recoveries.pop(i,None)
            return False
        if state is None:
            forced = "contact" in reasons and not trace.get("outside_free")
            first = self.turn+(10 if forced else 0)
            self.limit_ticks[i] = first
            state = self.recoveries[i] = dict(due=first,deadline=first+80,slow=False,clean=False)
        state["inside"] = 0
        if state["clean"]:
            old = self.previous[i]
            state["travel"] += abs(c["s"]-old["s"])
            state["clean"] = (c["v"]<=2 and state["travel"]<=2
                              and abs(c["left"])<=abs(old["left"])+.001
                              and "contact" not in reasons and "wall" not in reasons
                              and not any(j!=i and self.gap(self.previous[j],old)>0
                                          and self.gap(self.game.cars[j],c)<=0 for j in self.active))
        if self.turn<state["due"]:
            return False
        # Only complete two-second intervals qualify. A brief slowdown cannot erase a cut.
        skip = (state["clean"] and self.turn<=state["deadline"]
                and state["left"]-abs(c["left"])>=.3)
        state.update(due=self.turn+20,travel=0.,left=abs(c["left"]),slow=c["v"]<=2,clean=c["v"]<=2)
        if skip:
            self.record(i,c["s"],"limit_recovery","reviewed",first=self.limit_ticks[i])
        return not skip

    def check_limits(self,i,c,trace):
        if getattr(self.game,"service_review",False):
            return self.recovery_limit(i,c,trace)
        if "track_limits" not in trace["reasons"] or self.left_after_finish(i):
            self.limit_ticks.pop(i,None)
            return False
        # A solver displacement grants a single, bounded recovery window.
        first = self.limit_ticks.get(i)
        if first is None:
            forced = "contact" in trace["reasons"] and not trace.get("outside_free")
            first = self.turn+(10 if forced else 0)
        self.limit_ticks[i] = first
        return self.turn>=first and (self.turn-first)%20==0

    def left_before_entry(self,i,old,c):
        # 接管前的出界仍属于赛道。 Driving into the pits does not erase a departure on the road.
        trip = self.game.engine.grid.departures.get(i) if self.game.entry_limits else None
        return trip is not None and trip[0]<old["s"]+self.entry_at[i]*(c["s"]-old["s"])

    def settle_yellow(self,i,c):
        entry = self.yellow_entries.pop(i,None)
        if not entry:
            return
        (_,double),start,distance,ticks = entry
        # Allow a braking transient when the flag appears in front of a driver.
        limit = min(40.,max(12.,.7*start)) if double else min(65.,max(15.,.95*start))
        allowance = max(0.,start-limit)**2/36
        if ticks>=5 and distance>limit*ticks*.1+allowance+1.:
            self.warn(i,c,"yellow_speed")

    def yellow_speed(self,i,c,old,z):
        if not z or z["seat"]==i or self.vsc:
            self.settle_yellow(i,c)
            return
        key = z["seat"],z["double"]
        if i in self.yellow_entries and self.yellow_entries[i][0]!=key:
            self.settle_yellow(i,c)
        _,start,distance,ticks = self.yellow_entries.get(i,(key,old["v"],0.,0))
        distance += max(0.,c["s"]-old["s"])
        self.yellow_entries[i] = key,start,distance,ticks+1
        if (self.zone(c["s"]) is not z or not running(c) or c.get("lane","TRACK")!="TRACK"
                or self.turn>=getattr(self.game,"max_ticks",3000)):
            self.settle_yellow(i,c)

    def stop(self,i,c,reason):
        g = self.game
        if (g.balanced and getattr(g,"stewards",None)
                and any(t["type"]!="TIME" for t in g.stewards.pending(i))):
            c.update(flag="BLACK",reason="unserved_penalty",classified=False)
        else:
            c.update(flag="RETIRED",reason=reason)
        if not g.current_physics:
            c["v"] = 0.
        else:
            self.new.pop(i,None)
            self.zones.pop(i,None)
        self.slow[i]=0

    def review(self,traces,orders=None):
        # 等物理引擎提交接触事件后再判责。 Wait for the engine to commit contact events.
        self.squeeze_ticks={(i,j):self.squeeze_ticks.get((i,j),0)+1 for i,j in self.candidates
                            if (min(i,j),max(i,j)) in self.touching}
        for (i,j),ticks in self.squeeze_ticks.items():
            if ticks==10 and not self.game.balanced:
                if getattr(self.game,"stewards",None) and "track_limits" in traces[j]["reasons"]:
                    self.game.stewards.event(i,"SHADOW_SQUEEZE",other=j,candidate="DRIVE_THROUGH")
                self.warn(i,self.game.cars[i],"squeeze")
        g=self.game
        if g.balanced:
            for key,(last,total,billed) in list(self.pressure.items()):
                if self.turn-last>3:
                    del self.pressure[key]
            for key,move in self.pushes.items():
                i,j=key
                if (min(i,j),max(i,j)) not in self.touching:
                    continue
                if self.space and (min(i,j),max(i,j)) in self.space.last:
                    continue
                _,total,billed=self.pressure.get(key,(0,0.,False))
                total+=move
                if not billed and (self.squeeze_ticks.get(key,0)>=10 or total>=1.5):
                    self.warn(i,g.cars[i],"squeeze")
                    billed=True
                self.pressure[key]=self.turn,total,billed
        final = self.turn>=getattr(g,"max_ticks",3000)
        solo = not g.multi and len(g.cars)==1
        for i in self.active:
            c,old=g.cars[i],self.previous[i]
            if g.finish_review and c["flag"] == "BLACK":
                continue
            if "rollover" in traces[i]["reasons"] or "wheel_loss" in traces[i]["reasons"]:
                self.stop(i,c,"wheel_loss" if "wheel_loss" in traces[i]["reasons"] else "rollover")
                continue
            if c.get("lane","TRACK")!="TRACK":
                if i in self.entry_at:
                    self.review_passes(i,c,self.zone(old["s"]),getattr(g,"stewards",None))
                    if self.left_before_entry(i,old,c):
                        if self.check_limits(i,c,traces[i]):
                            self.limit(i,c,solo)
                        self.limit_ticks.pop(i,None)
                if getattr(g,"service_review",False):
                    self.recoveries.pop(i,None)
                    self.limit_ticks.pop(i,None)
                if getattr(g,"stewards",None):
                    g.stewards.pass_zone(i,None,[])
                if g.balanced and self.vsc:
                    self.check_delta(i,old,c,True)
                else:
                    self.delta.pop(i,None)
                if g.balanced:
                    self.yellow_speed(i,c,old,self.zone(old["s"]))
                else:
                    self.yellow_entries.pop(i,None)
                continue
            z=self.zone(old["s"])
            stewards=getattr(g,"stewards",None)
            if stewards:
                zone = "VSC" if self.vsc else z["seat"] if z else None
                stewards.pass_zone(i,zone,[])
            self.review_passes(i,c,z,stewards)
            if stewards:
                if not g.balanced:
                    stewards.shadow(i,traces)
                if not running(c) or (z and not self.zone(c["s"]) and not self.vsc):
                    stewards.pass_zone(i,None,[])
                if z and z["double"] and old["v"]>40 and abs(self.gap(c,g.cars[z["seat"]]))<7:
                    g.stewards.event(i,"SHADOW_DOUBLE_YELLOW",candidate="DRIVE_THROUGH")
            if g.balanced:
                self.yellow_speed(i,c,old,z)
                if self.duels and not (self.vsc or (z and not g.gain_at_crossing)):
                    self.duels.track_gain(i,traces)
            elif z and z["seat"]!=i:
                start,slow=self.yellow_entries.setdefault(i,(old["v"],old["v"]))
                self.yellow_entries[i]=(start,min(slow,c["v"]))
                if not self.zone(c["s"]) and start>10 and min(slow,c["v"])>start*(.7 if z["double"] else .95):
                    self.warn(i,c,"yellow_speed")
            else:
                self.yellow_entries.pop(i,None)
            if self.vsc:
                pedal = (orders or {}).get(i,{}).get("pedal",0.)
                self.check_delta(i,old,c,self.ending==1 or (g.balanced and final),pedal)
            if g.balanced:
                if self.check_limits(i,c,traces[i]):
                    self.limit(i,c,solo)
                if solo and c["finish"] is not None and c["aero_damage"]>=.25:
                    self.warn(i,c,"qualifying_damage",10)
            elif "track_limits" in traces[i]["reasons"]:
                if i not in self.off_track:
                    self.off_track.add(i)
                    if "contact" not in traces[i]["reasons"] and not (getattr(g,"stewards",None) and any(
                            seat==i for seat,_ in g.stewards.incidents)):
                        self.limit(i,c,False)
            else:
                self.off_track.discard(i)
            if g.finish_review and c["flag"] == "BLACK":
                continue
            if c["finish"] is not None:
                c["flag"]="CHEQUERED"
                continue
            queued=c["v"]<(3 if g.balanced else 2) and any(j!=i and (not g.current_physics or running(g.cars[j])) and 0<self.gap(g.cars[j],c)<9 and
                                    abs(g.cars[j]["left"]-c["left"])<2 for j in self.active)
            self.slow[i]=self.slow[i]+1 if c["v"]<2 and not queued else 0
            self.stationary[i]=self.stationary[i]+1 if self.slow[i] and c["v"]<.2 else 0
            if g.separate_reviews:
                self.obstruction(i,c,queued)
            elif self.slow[i]>=5:
                self.hazard(i,c["s"],"stopped",True)
            if g.balanced:
                if solo:
                    continue
                if "wall" in traces[i]["reasons"]:
                    self.wall_tick[i] = self.turn
                if c["v"]<3 and not queued:
                    # 持续移动才可短暂暂停累计，反复换挡不续时。 One bounded moving recovery per slow spell.
                    if (not self.recovery_until[i] and c.get("gear")==-1
                            and self.turn-self.wall_tick[i]<=30):
                        self.recovery_until[i] = self.turn+250
                    recovering = (self.turn < self.recovery_until[i] and c["v"]>=.2
                                  and (c.get("gear")==-1 or abs(c["left"])<abs(old["left"])
                                       or abs(c["left"])+.5*c["width"]>=g.half_width(c["s"]))
                                  and hypot(c["s"]-old["s"],c["left"]-old["left"])>=.02)
                    if not recovering:
                        self.slow_debt[i]+=1
                else:
                    self.slow_debt[i]=max(0,self.slow_debt[i]-1)
                    if not self.slow_debt[i]:
                        self.recovery_until[i] = 0
                    elif c["v"]>=3 and c.get("gear")!=-1 and self.recovery_until[i]:
                        self.recovery_until[i] = -1
                if self.slow_debt[i]>=100:
                    self.stationary[i]=100
            if self.stationary[i]>=100:
                self.stop(i,c,"stopped")
        if self.duels:
            self.duels.review(traces)
        if self.pace_review and orders is not None:
            self.pace_review.review(self,orders,traces)

        self.investigated.intersection_update(self.touching)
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
            if not self.vsc and getattr(g,"vsc_start",False):
                self.first_gate = {i:(self.turn,False) for i,c in enumerate(g.cars)
                                   if running(c) and c["lane"]=="TRACK" and c["v"]>self.reference(c["s"])}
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
                    self.vsc_charged.clear()
                    self.first_gate.clear()
        if g.balanced:
            if not self.yellow:
                self.ties.clear()
            if getattr(g,"stewards",None):
                for i,(zone,_) in list(g.stewards.passes.items()):
                    if final or not running(g.cars[i]) or (not self.vsc if zone=="VSC" else zone not in self.zones):
                        g.stewards.pass_zone(i,None,[])
        for i,c in enumerate(g.cars):
            road=running(c) and c.get("lane","TRACK")=="TRACK"
            z=self.zone(c["s"]) if road else None
            c["race_flag"]=("DOUBLE_YELLOW" if z["double"] else "YELLOW") if z else "GREEN"
            c["blue_for"]=None
            if road and self.circuit and not self.vsc and not z:
                behind=[(self.gap(c,o),j) for j,o in enumerate(g.cars)
                        if running(o) and o["lane"]=="TRACK" and o["s"]>c["s"] and
                        (o["v"]>c["v"] or (self.blue and self.previous[i]["blue_for"]==j
                         and o["v"]>=c["v"]-.2 and self.gap(c,o)<.8*o["v"])) and
                        0<self.gap(c,o)<1.2*o["v"] and
                        (not self.blue or not (c.get("ghost") or o.get("ghost") or self.zone(o["s"])))]
                if behind:
                    c["blue_for"]=min(behind)[1]
            c["vsc_delta"]=round(self.delta.get(i,0.),4) if road and self.vsc else None
            c["vsc_reference"]=round(self.reference(c["s"]),3) if road and self.vsc else None
        pairs = getattr(self.game,"blue_pairs",None)
        if pairs:
            pairs.update(self)
        if self.blue:
            self.blue.review(self,traces)
        if self.weaving:
            self.weaving.review(self,traces)
