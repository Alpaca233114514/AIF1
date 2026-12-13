"""Local F1 race direction. Flags report hazards, never drive the cars."""
from math import floor

from race_control import EPS, IMPACT_SPEED, RaceControl, running


class SportingControl(RaceControl):
    def __init__(self,game,penalties):
        super().__init__(game.cars,game.machines,penalties=penalties)
        self.game=game
        self.zones={}
        self.contacts=set()
        self.legacy_contact_flags=False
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
        return dict(flag=flag,vsc=self.vsc,ending_ticks=self.ending,
                    incidents=[dict(z) for z in self.zones.values()],speed_limit=None)

    def warn(self,i,c,reason):
        if self.penalties is None:
            return
        seconds=10 if reason in ("rear_end","yellow_pass","vsc_pass") else 5
        c.update(strikes=c["strikes"]+1,reason=reason,penalty_s=c["penalty_s"]+seconds)
        self.penalties.append(dict(turn=self.turn,seat=i,reason=reason,seconds=seconds))

    def begin(self,previous,active):
        self.previous=previous
        self.active=active
        self.touching=set()
        self.new={}

    def hazard(self,i,s,reason,double=False):
        start=s-150
        if self.circuit:
            start%=self.circuit
        self.new[i]=dict(seat=i,s=s,start=start,length=200,double=double,reason=reason,
                         turn=self.turn,ticks=30 if not double else 10)

    def contact(self,i,j,s,reason,normal=0.):
        pair=(i,None) if j is None else (min(i,j),max(i,j))
        if pair not in self.contacts and pair not in self.touching:
            # 车间接触只判责，停车危险由 review 独立检查。 Judge fault separately from stopped-car hazards.
            if self.legacy_contact_flags or (j is None and normal>=IMPACT_SPEED):
                self.hazard(i,s,reason)
            if reason=="rear_end":
                self.warn(i,self.game.cars[i],reason)
        self.touching.add(pair)

    def resolve(self,i,front,v,left,ds,traces):
        # 只在实体接触时消除法向相对速度。 Resolve contact at body dimensions without a safety gap.
        old=self.previous[i]
        cars=self.game.cars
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
            clear_fault=(abs(start)<width-.2 and abs(after["left"]-lead["left"])<.1 and
                         old["v"]-lead["v"]>=IMPACT_SPEED and lead["v"]>2 and
                         after["finish"] is None and j not in self.zones)
            self.contact(i,j,old["s"]+room,"rear_end" if clear_fault else "contact")
            traces[i]["reasons"].add("contact")
            traces[j]["reasons"].add("contact")
            ds=room
            v=min(v,after["v"] if running(after) else v)
        return v,left,ds

    def squeeze_pair(self,left,right,width,moves):
        # 只看解算前的轨迹，避免给被挤动车辆判责。 Ignore motion induced by the contact solver.
        a,b=moves[left],moves[right]
        if (self.legacy_contact_flags or a[1]-b[1]>=width-EPS or a[3] or b[3]
                or min(self.previous[left]["v"],self.previous[right]["v"])<=2):
            return None
        dl=self.previous[left]["left"]-a[1]
        dr=b[1]-self.previous[right]["left"]
        if dl>=.04 and abs(dr)<.01:
            return left,right
        if dr>=.04 and abs(dl)<.01:
            return right,left
        return None

    def sides(self,moves,traces):
        # 并排车先各自积分，确有交叠才结算碰撞。 Test both predicted paths before constraining lateral motion.
        pairs=[]
        candidates=[]
        for pos,i in enumerate(self.active):
            a=self.previous[i]
            for j in self.active[:pos]:
                b=self.previous[j]
                size=(a["length"]+b["length"])*.5
                start=self.gap(a,b)
                if abs(start)>=size-EPS:
                    continue
                width=(a["width"]+b["width"])*.5
                closing=abs(a["left"]-b["left"])-abs(moves[i][1]-moves[j][1])
                if closing>EPS:
                    at=max(0.,abs(a["left"]-b["left"])-width)/closing
                    if abs(start+at*(moves[i][2]-moves[j][2]))>=size:
                        continue
                left,right=(i,j) if a["left"]>b["left"] else (j,i)
                pairs.append((left,right,width))
                candidate=self.squeeze_pair(left,right,width,moves)
                if candidate:
                    candidates.append(candidate)
        for _ in range(len(pairs)+1):
            changed=False
            for i,j,width in pairs:
                a,b=moves[i],moves[j]
                overlap=width-(a[1]-b[1])
                if overlap<=EPS:
                    continue
                changed=True
                ai=max(0.,self.previous[i]["left"]-a[1])
                bj=max(0.,b[1]-self.previous[j]["left"])
                part=overlap*ai/max(EPS,ai+bj)
                a[1]+=part
                b[1]-=overlap-part
                for seat in (i,j):
                    self.game.cars[seat]["lateral_v"]=0.
                    traces[seat]["reasons"].add("contact")
                self.contact(i,j,self.previous[i]["s"],"contact")
            if not changed:
                break
        self.squeeze_ticks={(i,j):self.squeeze_ticks.get((i,j),0)+1 for i,j in candidates
                            if (min(i,j),max(i,j)) in self.touching}
        for (i,j),ticks in self.squeeze_ticks.items():
            if ticks==10:
                self.warn(i,self.game.cars[i],"squeeze")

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

    def review(self,traces):
        g=self.game
        for i in self.active:
            c,old=g.cars[i],self.previous[i]
            if c.get("lane","TRACK")!="TRACK":
                self.delta.pop(i,None)
                self.yellow_entries.pop(i,None)
                continue
            z=self.zone(old["s"])
            if z or self.vsc:
                for j in self.active:
                    other=g.cars[j]
                    if (j==i or self.previous[j]["v"]<2 or
                            other.get("lane","TRACK")!="TRACK" or not running(other)):
                        continue
                    if 0<self.gap(self.previous[j],old)<13 and self.gap(other,c)<=0:
                        self.warn(i,c,"vsc_pass" if self.vsc else "yellow_pass")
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
                    if "contact" not in traces[i]["reasons"]:
                        c["limits_count"]+=1
                        if c["limits_count"]==3:
                            c.update(flag="BLACK_WHITE",reason="track_limits")
                        elif c["limits_count"]>3:
                            self.warn(i,c,"track_limits")
            else:
                self.off_track.discard(i)
            if c["finish"] is not None:
                c["flag"]="CHEQUERED"
                continue
            queued=c["v"]<2 and any(j!=i and 0<self.gap(g.cars[j],c)<9 and
                                    abs(g.cars[j]["left"]-c["left"])<2 for j in self.active)
            self.slow[i]=self.slow[i]+1 if c["v"]<2 and not queued else 0
            self.stationary[i]=self.stationary[i]+1 if self.slow[i] and c["v"]<.2 else 0
            if self.slow[i]>=5:
                self.hazard(i,c["s"],"stopped",True)
            if self.stationary[i]>=100:
                c.update(flag="RETIRED",reason="stopped",v=0.)
                self.slow[i]=0
        self.contacts=self.touching
        for key,z in list(self.zones.items()):
            z["ticks"]-=1
            if not z["ticks"]:
                del self.zones[key]
        self.zones.update(self.new)
        if any(self.slow[z["seat"]]>=20 and z["double"] for z in self.zones.values()):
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
