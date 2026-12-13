"""Multi-lap races on the same track samples and constructor powertrain as Game."""
from math import floor, sqrt
import dynamics
from arena import budget
from game import Game, DT, MARGIN, PHYSICS
from race_control import RaceControl, running, adjusted_time, VSC_SPEED
from sporting import SportingControl
from tyres import NAMES, Tyres

OLD_VERSION = "constructor-gp-2"
VERSION = "constructor-gp-4"
LADDER_LAPS = 12
LADDER_VERSION = f"{VERSION}-short{LADDER_LAPS}"
# 以计时线为零，入口、出口、维修位起点、方向、限速。 Relative lane coordinates and km/h.
LANES = {"shanghai": (-235, 335, -125, -1, 80), "monaco": (-280, 112, -190, -1, 60),
         "barcelona": (-260, 310, -150, -1, 80), "miami": (-105, 266, -45, -1, 80)}


def race_class(mode):
    from functools import partial
    return Game if mode=="sprint" else partial(GrandPrix,mode=mode)


class GrandPrix(Game):
    multi = True

    def __init__(self,n,seed,designs=None,*,track=None,carry=None,mode="gp",legacy_six=False,
                 classic=False,penalties=True,recovery=True,physics=PHYSICS):
        super().__init__(n,seed,designs,track=track,carry=carry,classic=classic or legacy_six,
                         penalties=penalties,recovery=recovery,physics=physics)
        if mode not in ("short","gp"):
            raise ValueError("unknown race mode")
        self.mode = mode
        self.rules = OLD_VERSION if self.classic else (VERSION if penalties else "constructor-gp-3")
        if not designs:
            self.rules = self.rules.replace("constructor","spec")
        self.control = self.control or (SportingControl(self,penalties) if self.sporting else
                                        RaceControl(self.cars,self.machines,penalties=penalties and not self.classic))
        self.control.circuit = self.length
        key = self.track["id"]
        full = int((260000 if key=="monaco" else 290000)//self.length)+1
        self.laps = full if mode=="gp" else (6 if legacy_six else LADDER_LAPS)
        if mode=="short" and not legacy_six:
            self.rules += f"-short{LADDER_LAPS}"
        self.scale = full/self.laps
        self.max_ticks = 75000 if mode=="gp" else 2500*self.laps
        self.match_ms = budget.policy(mode=mode)["match_ms"]
        self.entry,self.exit,first,self.side,speed = LANES.get(key,(-220,250,-135,-1,80))
        if self.kerbs:
            self.set_kerbs((self.entry,self.exit))
        self.boxes = [first+9*i for i in range(n)]
        if self.checkpoints[-1]["s"]>=self.length+self.entry or self.exit>=self.checkpoints[0]["s"]:
            raise ValueError("pit path overlaps corner checkpoints")
        self.cap = speed/3.6
        self.transit = self.cap
        if mode=="short" and self.classic:
            self.transit = {"monaco":42., "miami":54.}.get(key,56.)
            if not legacy_six:
                # 按赛程长度插值通道耗时。 Interpolate transit time, not velocity.
                ratio = (self.laps-6)/(full-6)
                self.transit = 1/((1-ratio)/self.transit+ratio/self.cap)
        self.service = max(2,round(25/self.scale)) if self.classic else 25
        self.rubber = [Tyres(2) for _ in self.cars]
        self.stock = [[3,2,2] for _ in self.cars]
        self.history = [[] for _ in self.cars]
        self.pits = [dict(request=0, line=0, wait=0, start=0.,release=False) for _ in self.cars]
        self.peak = [0.]*n
        self.sample_stride = 1
        self.winner = None
        self.cached = None
        # 预计算左右弯最低弯速，在线只应用当前抓地力。 Cache each side's minimum before grip.
        self.windows = []
        count = len(self.rows)
        for table in self.by_seat if self.machines else self.by_seat[:1]:
            pairs = []
            for p in range(count):
                mins = [200.,200.]
                for j in range(p,p+6):
                    side = self.rows[j%count][8]>0
                    mins[side] = min(mins[side],table[j%count])
                pairs.append(tuple(mins))
            self.windows.append(pairs+pairs[:155])
        if not self.machines:
            self.windows *= n
        for c in self.cars:
            c.update(completed=0,lap=1,last_lap=None,best_lap=None,lap_start=0.,stops=0,
                     lane="TRACK",compound="MEDIUM",age=0,wear=0.,used=[],classified=False)

    def header(self):
        return dict(super().header(),mode=self.mode,laps=self.laps,wear_scale=self.scale,
                    pit_lane=dict(entry=self.entry,exit=self.exit,side=self.side,boxes=self.boxes,
                                  limit=self.cap,transit=self.transit,service_ticks=self.service))

    def frame(self):
        cars = [dict(self.car_snapshot(c),used=c["used"][:],tyres=t.state(),
                     pit=dict(p),stock=stock[:]) for c,t,p,stock in zip(self.cars,self.rubber,self.pits,self.stock)]
        return dict(turn=self.turn,cars=cars,control=self.control.state())

    def public_frame(self):
        if self.cached is None:
            fields = ("s","left","v","length","width","flag","finish","lap","completed","last_lap",
                      "compound","age","lane","stops","strikes","reason")
            if self.control.penalties is not None:
                fields += ("penalty_s",)
            self.cached = dict(cars=[{k:c[k] for k in fields} for c in self.cars],control=self.control.state())
        return self.cached

    def observe(self,i):
        obs = super().observe(i)
        c,p,t = self.cars[i],self.pits[i],self.rubber[i]
        gate = obs["nextCheckpoint"]
        if gate:
            gate["distance"] += self.length*c["completed"]
        state = dict(self.car_snapshot(c),used=c["used"][:],tyres=t.state(),
                     available_sets=dict(zip(NAMES,self.stock[i])),
                     pit=dict(state=c["lane"],requested=p["request"],wait=p["wait"],
                              entry_distance=(c["completed"]+1)*self.length+self.entry-c["s"],
                              speed_limit=self.cap,transit=self.transit,box=self.boxes[i]))
        state["traffic_speed"] = 96.
        if c["lane"]=="TRACK":
            for other in self.cars:
                d = (other["s"]-c["s"])%self.length
                if (0<d<65 and running(other) and other["lane"]=="TRACK"
                        and abs(other["left"]-c["left"])<(other["width"]+c["width"])*.5):
                    gap = d-(other["length"]+c["length"])*.5
                    # 保留反应距离，减小车队的制动波。 Leave reaction space for a braking pack.
                    target = other["v"]+.6*(gap-1.5-.20*c["v"])
                    state["traffic_speed"] = min(state["traffic_speed"],max(0.,target))
        if c["lane"]!="TRACK":
            state["lane_offset"],state["left"] = c["left"],0.
        obs.update(car=state,mode=self.mode,total_laps=self.laps,lap=c["lap"],wear_scale=self.scale,
                   **(dict(pit_side=self.side) if self.sporting else {}),
                   match_ms=self.match_ms,hot_start=self.carry is not None,brake=(32 if self.classic else obs["brake"])*t.brake)
        if self.axles:
            obs["brake_grip"] = t.brake
        if self.sporting:
            state["pit"]["serving"]=p.get("serving",0)
        return obs

    def speed_limit(self,i,span):
        l,r = self.rubber[i].corner
        table = self.by_seat[i]
        return min(96., min(table[j]*(r if self.rows[j][8]>0 else l) for j in span))

    def preview_limits(self,i,p):
        l,r = self.rubber[i].corner
        return [min(96.,a*l,b*r) for a,b in self.windows[i][p:p+155:5]]

    def decode(self,i,line):
        parts = line.split()
        if len(parts)!=4:
            return super().decode(i,line)
        if parts[-1] not in ("0","1","2","3","4"):
            raise ValueError("tyre action must be 0..4")
        return dict(super().decode(i," ".join(parts[:3])),pit=int(parts[-1]))

    def fit(self,i,kind):
        c = self.cars[i]
        self.stock[i][kind-1] -= 1
        self.rubber[i] = Tyres(kind)
        c.update(compound=NAMES[kind-1],age=0,wear=0.)
        self.history[i].append(dict(compound=c["compound"],s=c["s"],turn=self.turn))

    def prepare(self,active,previous,orders):
        self.crossings = []
        self.cached = None
        road = []
        for i in active:
            c,p = self.cars[i],self.pits[i]
            if c["lane"]!="TRACK":
                continue
            road.append(i)
            choice = orders.get(i,{}).get("pit",0)
            if self.turn==0:
                self.fit(i,choice if choice in (1,2,3) else 2)
            elif choice==4:
                p["request"] = 0
            elif choice and self.stock[i][choice-1]:
                p["request"] = choice
        # 在最大空档处切开环形队列。 Cut the ring at the largest empty gap.
        road.sort(key=lambda i: (-self.cars[i]["s"]%self.length, self.cars[i]["left"]))
        if road:
            start = max(range(len(road)),key=lambda j:(self.cars[road[j-1]]["s"]-self.cars[road[j]]["s"])%self.length)
            road = road[start:]+road[:start]
        return road

    def _crossings(self,c,distance,left):
        return super()._crossings(dict(c,s=c["s"]-c["completed"]*self.length),distance,left)

    def advance(self,i,ds):
        c = self.cars[i]
        s = c["s"]
        c["s"] += ds
        for gate in self.gates:
            where = c["completed"]*self.length+gate
            if s < where <= c["s"]:
                when = round((self.turn+(where-s)/ds)*DT,6)
                c["splits"].append(when)
                if gate==self.length:
                    if c["passed"]!=len(self.checkpoints) or len(c["splits"])!=3:
                        raise RuntimeError("incomplete lap")
                    lap = round(when-c["lap_start"],6)
                    c.update(completed=c["completed"]+1,age=c["age"]+1,lap_start=when,
                             last_lap=lap,best_lap=min(c["best_lap"] or lap,lap))
                    self.crossings.append((when,i))
                    break

    def drive_step(self,i,old,ds,k,boost):
        c,p,t = self.cars[i],self.pits[i],self.rubber[i]
        line = (c["completed"]+1)*self.length
        if (p["request"] and c["completed"]+1<self.laps and (self.sporting or i not in self.control.incidents)
                and c["s"]<line+self.entry<=c["s"]+ds):
            c["lane"] = "IN"
            if self.sporting and c["v"]>self.cap+.01:
                self.control.warn(i,c,"pit_speed")
            p.update(line=line,start=c["left"],release=False)
            if not self.classic:
                p["turn_in"] = c["s"]+ds-line
        if ds>0 and c["compound"] not in c["used"]:
            c["used"] = c["used"]+[c["compound"]]
        if not self.classic:
            ds_tyre = c["travel"]-old["travel"]
            k = c["ay"]/max(25.,c["v"]**2)
            if c["lane"]=="IN":
                c.update(straight=False,attack_ticks=0,overtake=False)
        slide = (c["slip_front"],c["slip_rear"]) if self.combined else c["slides"]>old["slides"]
        t.update(ds if self.classic else ds_tyre,c["v"],(c["v"]-old["v"])/DT,k,slide,boost,
                 self.machines[i].scrub if self.machines else 1.,self.scale,c.get("wheel_load"))
        c["wear"] = 1-min(t.life)
        self.peak[i] = max(self.peak[i],c["v"])
        self.advance(i,ds)

    def pit_step(self,i,yellow):
        c,p = self.cars[i],self.pits[i]
        old = c.copy() if not self.classic else None
        x = c["s"]-p["line"]
        box = self.boxes[i]
        short = self.mode=="short"
        if self.machines:
            m = self.machines[i]
            c.update(temperature=m.heat(c["v"],c["temperature"],0.,DT),power_kw=0.,derate=0.)
        if not self.classic:
            if self.axles:
                dynamics.reset_turn(c)
            if self.suspended:
                self.suspensions[i].reset(c)
            c.update(straight=False,attack_ticks=0,overtake=False,deployment_kw=0.,regen_kw=0.,
                     lateral_v=0.,ay=0.,ax=0.,steer=0.)
            if self.recovery:
                c["slip"] = max(0.,c["slip"]-DT/3)
        if c["lane"]=="SERVICE":
            if self.sporting and p.get("serving",0):
                p["serving"]-=1
                if not p["serving"]:
                    c["penalty_s"]=0
                return
            p["wait"] -= 1
            if not p["wait"]:
                self.fit(i,p["request"])
                c.update(stops=c["stops"]+1,lane="OUT")
                p["request"] = 0
            return
        inbound = c["lane"]=="IN"
        goal = box if inbound else self.exit
        # 短赛压缩通道时间，黄旗下仍遵守全场限速。 Compress short stops, never outrun VSC.
        cap = self.transit
        if yellow:
            cap = min(cap,VSC_SPEED)
        room = max(0.,goal-x)
        # 仅旧回放在维修区排队。 Ghost pit traffic still yields to cars on track at release.
        if not self.kerbs:
            for j,other in enumerate(self.cars):
                if i==j or other["lane"]=="TRACK" or not running(other):
                    continue
                gap = other["s"]-self.pits[j]["line"]-x
                if gap>0:
                    room = min(room,max(0.,gap-6.))
        if self.classic:
            v = cap if short else min(cap,c["v"]+1.2)
            if inbound and not short:
                v = min(v,(64*max(0.,box-x))**.5)
            ds = min(room,v*DT)
        else:
            # 制动包络包含本步的平均速度。 Include this step's mean speed in stopping distance.
            speed = c["v"]
            waiting = False
            if not inbound and room < 52:
                to_exit = min(1.6,(goal-x)/cap)
                waiting = any(j!=i and other["lane"]=="TRACK" and running(other)
                              and -max(10,7+max(0.,other["v"]-cap)**2/50)
                              <self.control.gap(other,c)+(other["v"]-cap)*to_exit
                              <max(12,7+max(0.,cap-other["v"])**2/50)
                              for j,other in enumerate(self.cars))
                if waiting and x <= goal-24:
                    room = min(room,goal-x-24)
            p["release"] = waiting
            stopping = inbound or waiting or room < goal-x
            if stopping:
                cap = min(cap, sqrt(max(0., 1+40*room-2*speed))-1)
            v = max(0.,min(speed+1.15,cap))
            ds = min(room,.5*(speed+v)*DT)
            if stopping and room-ds < .001:
                ds,v = room,0.
        y = x+ds
        offset = self.side*(10 if self.track["id"]=="monaco" else 13)
        if self.classic:
            blend = min(1.,(y-self.entry)/48)
            c["left"] = p["start"]*(1-blend)+offset*blend
            if not inbound:
                c["left"] *= min(1.,.72+.28*(self.exit-y)/45)
            c["v"] = ds/DT
        else:
            merge = self.side*min(3.,self.rows[self.index(self.exit)][7]-MARGIN)
            start = p["start"] if inbound else merge
            turn_in = p.get("turn_in",self.entry)
            t = dynamics.clamp((y-turn_in)/(self.entry+48-turn_in) if inbound else (self.exit-y)/45,0.,1.)
            c["left"] = start+(offset-start)*t*t*(3-2*t)
            c["v"] = v
            c["lateral_v"] = (c["left"]-old["left"])/DT
            curve = self.rows[self.index(c["s"])][8]
            c["ay"] = v*v*curve+(c["lateral_v"]-old["lateral_v"])/DT
            dynamics.settle(c,old,ds,curve,DT)
        self.rubber[i].update(ds,c["v"],0.,0.,False,False,1.,1.)
        self.advance(i,ds)
        if y>=goal-1e-7:
            if inbound:
                c.update(v=0.,lane="SERVICE")
                p["wait"] = self.service
                if self.sporting and c.get("penalty_s"):
                    p["serving"]=round(c["penalty_s"]/DT)
            elif not self.classic:
                p["release"] = waiting
                if not waiting:
                    c.update(lane="TRACK",lateral_v=0.)
                    if c["compound"] not in c["used"]:
                        c["used"] = c["used"]+[c["compound"]]
            else:
                merge_v = min(cap if short else max(1.2,v),self.preview_limits(i,self.index(c["s"]))[0])
                if any(j!=i and other["lane"]=="TRACK" and running(other)
                       and -max(10,7+max(0.,other["v"]-merge_v)**2/50)<self.control.gap(other,c)
                       <max(12,7+max(0.,merge_v-other["v"])**2/50)
                       for j,other in enumerate(self.cars)):
                    c["v"] = 0.
                    c["left"] = offset
                    p["release"] = True
                    return
                p["release"] = False
                c.update(lane="TRACK",left=self.side*min(3.,self.rows[self.index(c["s"])][7]-MARGIN),v=merge_v)
                if c["compound"] not in c["used"]:
                    c["used"] = c["used"]+[c["compound"]]

    def complete_tick(self,previous,yellow):
        queue = [i for i,c in enumerate(previous) if running(c) and c["lane"]!="TRACK"]
        for i in sorted(queue,key=lambda i:self.cars[i]["s"]-self.pits[i]["line"],reverse=True):
            self.pit_step(i,not self.sporting and (yellow or self.control.yellow))
        leader_laps = max((o["completed"] for o in self.cars if running(o)),default=0)
        for when,i in sorted(self.crossings):
            c = self.cars[i]
            if self.control.penalties is not None and c["flag"] == "BLACK":
                continue
            if self.winner is None and (c["completed"]>=self.laps or
                    (self.mode=="gp" and when-c["last_lap"]>=7200 and
                     c["completed"]==leader_laps)):
                if len(c["used"])<2:
                    c.update(v=0.,flag="BLACK",reason="tyre_rule",s=c["completed"]*self.length)
                    self.control.incidents.pop(i,None)
                    continue
                self.winner = c["completed"]
                self.max_ticks = min(self.max_ticks,self.turn+2500)
            if self.winner is not None:
                c.update(v=0.,s=c["completed"]*self.length)
                self.control.incidents.pop(i,None)
                if len(c["used"])<2:
                    c.update(flag="BLACK",reason="tyre_rule")
                else:
                    c.update(finish=when,flag="CHEQUERED")
            else:
                c.update(lap=c["completed"]+1,passed=0,splits=[])
        if self.winner is not None:
            for c in self.cars:
                c["classified"] = (c["flag"]!="BLACK" and len(c["used"])>=2
                                   and c["completed"]>=floor(.9*self.winner))

    def _score(self,c):
        if c["flag"]=="BLACK":
            return 0
        return (c["completed"]+1)*10000-adjusted_time(c) if c["classified"] else 0

    def result(self):
        result = super().result()
        result["stats"].update(stints=self.history,peak=self.peak,winner_laps=self.winner)
        return result
