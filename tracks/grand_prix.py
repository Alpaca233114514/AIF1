"""Multi-lap races on the same track samples and constructor powertrain as Game."""
from math import floor
from sys import float_info
import json
import legacy_physics
import pit
from pit_control import PitControl, DRIVE, NORMAL, PROTECTED
from arena import budget
from race_formats import FORMATS, race_format, short_laps
from game import Game, DT, MARGIN, GRIP19, PIT_VERSIONS, DIRECT_VERSIONS, RIGID, VEHICLE_MODEL
from race_control import RaceControl, running, adjusted_time
from sporting import SportingControl
from tyres import NAMES, Tyres

OLD_VERSION = "constructor-gp-2"
VERSION = "constructor-gp-11"
REVIEW_VERSION = 3
CONTACT_RULES = {2:"contact-5", REVIEW_VERSION:"contact-6"}
CONDUCT = CONTACT_RULES[REVIEW_VERSION]
Q_TYRE_RULE = "q-tyre-1"
LADDER_LAPS = FORMATS["short"].laps
LADDER_VERSION = f"{VERSION}-short{LADDER_LAPS}"
# 以计时线为零，入口、出口、维修位起点、方向、限速。 Relative lane coordinates and km/h.
LANES = {"bahrain": (-252, 340, -133, -1, 80), "nordschleife": (-137, 132, -53, -1, 60),
         "abudhabi": (-160, 530, -82, -1, 80), "baku": (-245,246,24,1,80), "shanghai": (-235, 335, -125, -1, 80), "monaco": (-280, 112, -190, -1, 60),
         "barcelona": (-260, 310, -150, -1, 80), "miami": (-105, 266, -45, -1, 80),
         "monza": (-250, 350, -125, -1, 80), "silverstone": (-108, 295, -39, -1, 80),
         "suzuka": (-172, 315, -85, -1, 80), "spa": (-154, 255, -70, -1, 80)}


def race_class(mode):
    from functools import partial
    return partial(GrandPrix,mode=mode) if race_format(mode).multi else Game


class GrandPrix(Game):
    multi = True
    lanes = LANES

    def __init__(self,n,seed,designs=None,*,track=None,carry=None,mode="gp",legacy_six=False,
                 classic=False,penalties=True,recovery=True,physics=GRIP19,experimental_limits=False,
                 legacy_guidance=False,legacy_pits=False,legacy_finish_review=False,legacy_limits=False,
                 aero_model=None,legacy_clock=True,legacy_blue=False,legacy_weaving=False,
                 review_version=None,q_tyres=None):
        ruleset = race_format(mode)
        if not ruleset.multi:
            raise ValueError("GrandPrix requires a multi-lap mode")
        super().__init__(n,seed,designs,track=track,carry=carry,classic=classic or legacy_six,
                         penalties=penalties,recovery=recovery,physics=physics,legacy_limits=legacy_limits,
                         aero_model=aero_model)
        self.mode = mode
        self.replay_stride = ruleset.replay_stride
        self.finish_review = self.physics in DIRECT_VERSIONS and not legacy_finish_review
        self.finish_required = self.strategy
        # 原版 Grip-18 已按领跑车计时。 Original Grip-18 used this clock before the replay marker.
        self.leader_clock = mode=="gp" and (self.balanced or (self.finish_review and not legacy_clock))
        self.current_pits = self.physics in PIT_VERSIONS and not (legacy_guidance or legacy_pits)
        self.rules = OLD_VERSION if self.classic else (VERSION if penalties else "constructor-gp-3")
        if self.physics not in PIT_VERSIONS and self.rules==VERSION:
            self.rules = "constructor-gp-4"
        elif not self.current_pits and self.rules==VERSION:
            self.rules = "constructor-gp-5"
        elif self.physics=="grip-14" and self.rules==VERSION:
            self.rules = "constructor-gp-6"
        elif self.physics=="grip-15" and self.rules==VERSION:
            self.rules = "constructor-gp-7"
        elif self.physics=="grip-16" and self.rules==VERSION:
            self.rules = "constructor-gp-8"
        elif self.physics=="grip-17" and self.rules==VERSION:
            self.rules = "constructor-gp-9"
        elif self.physics=="grip-18" and self.rules==VERSION:
            self.rules = "constructor-gp-10"
        if not designs:
            self.rules = self.rules.replace("constructor","spec")
        self.control = self.control or (SportingControl(self,penalties) if self.sporting else
                                        RaceControl(self.cars,self.machines,penalties=penalties and not self.classic))
        self.control.circuit = self.length
        current = (self.rigid and self.vehicle_model == VEHICLE_MODEL and self.strategy
                   and penalties and not legacy_blue and not legacy_weaving)
        if review_version is None:
            review_version = REVIEW_VERSION if current else 1
        if type(review_version) is not int or (review_version != 1 and
                (not current or review_version not in CONTACT_RULES)):
            raise ValueError("unsupported defense review version")
        if self.strategy and penalties and not legacy_blue:
            from blue_flags import BlueFlags
            self.control.blue = BlueFlags()
            if review_version in CONTACT_RULES:
                from defense import DefenseReview
                self.control.weaving = DefenseReview(self.cars,review_version)
                self.control.space = self.control.weaving.space
                self.control.stewarding = CONTACT_RULES[review_version]
            elif not legacy_weaving:
                from weaving import Weaving
                self.control.weaving = Weaving()
        key = self.track["id"]
        full = int((260000 if key=="monaco" else 290000)//self.length)+1
        self.laps = full if ruleset.laps is None else (6 if legacy_six else short_laps(key))
        if mode=="short" and not legacy_six:
            self.rules += f"-short{self.laps}"

        self.lap_ticks = 7500 if key=="nordschleife" else 2500
        self.max_ticks = 75000 if mode=="gp" else self.lap_ticks*self.laps
        self.optional_stop = key=="nordschleife" and mode=="short"
        # 北环零停可用硬胎跑完。 Avoid simulating a full GP of wear on the four-lap course.
        self.scale = 1.6 if self.optional_stop else full/self.laps
        self.match_ms = budget.policy(mode=mode)["match_ms"]
        self.entry,self.exit,first,self.side,speed = self.lanes.get(key,(-220,250,-135,-1,80))
        if self.kerbs:
            self.set_kerbs((self.entry,self.exit))
        self.boxes = [first+9*i for i in range(n)]
        if self.checkpoints[-1]["s"]>=self.length+self.entry or self.exit>=self.checkpoints[3 if self.track.get("pitUnderpass") else 0]["s"]:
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
        if not self.engine:
            self.rubber = [Tyres(2) for _ in self.cars]
        self.stock = [[3,2,2] for _ in self.cars]
        self.history = [[] for _ in self.cars]
        self.pits = [dict(request=0, line=0, wait=0, start=0.,release=False) for _ in self.cars]
        self.legacy_guidance = legacy_guidance
        self.stewards = PitControl(self) if self.physics in PIT_VERSIONS else None
        # 接管前的出界仍计次，旧回放跳过入站这一步。 Unmarked replays skip the entry tick.
        self.entry_limits = self.vehicle_model == VEHICLE_MODEL
        self.live_pit_penalties = self.physics in (GRIP19,RIGID) and penalties and not self.classic
        if experimental_limits and (not self.stewards or mode!="short" or not penalties):
            raise ValueError("experimental limits require grip-14 or later short with penalties")
        self.experimental_limits = experimental_limits
        self.peak = [0.]*n
        self.sample_stride = 1
        self.winner = None
        self.time_laps = None
        self.withdrawn = set()
        self.cached = None
        self.encoded_preview = {}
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
        self.q_tyres = self._validate_q_tyres(q_tyres, n)
        self.q_tyre_locked = [False]*n
        for c in self.cars:
            c.update(completed=0,lap=1,last_lap=None,best_lap=None,lap_start=0.,stops=0,
                     lane="TRACK",compound="MEDIUM",age=0,wear=0.,used=[],classified=False)

    @staticmethod
    def _validate_q_tyres(q_tyres, n):
        if q_tyres is None:
            return None
        if not isinstance(q_tyres, (list, tuple)) or len(q_tyres) != n:
            raise ValueError("q_tyres length mismatch")

        def valid(x, limit=float_info.max):
            return type(x) in (int, float) and 0 <= x <= limit

        def wheels(values, limit=float_info.max):
            return isinstance(values, list) and len(values) == 4 and all(valid(v, limit) for v in values)

        clean = []
        for snap in q_tyres:
            if snap is None:
                clean.append(None)
                continue
            if (not isinstance(snap, dict) or type(snap.get("kind")) is not int or snap["kind"] not in (1, 2, 3)
                    or not wheels(snap.get("life"), 1.)
                    or not wheels(snap.get("overrun"))
                    or not wheels(snap.get("damage"), .10)
                    or not valid(snap.get("distance"))):
                raise ValueError("invalid q_tyre snapshot")
            clean.append(dict(kind=int(snap["kind"]),
                              life=[float(x) for x in snap["life"]],
                              overrun=[float(x) for x in snap["overrun"]],
                              damage=[float(x) for x in snap["damage"]],
                              distance=float(snap["distance"])))
        return clean if any(clean) else None

    def header(self):
        return dict(super().header(),**(dict(experimental_limits=True) if self.experimental_limits else {}),
                    **(dict(blue_review=1) if getattr(self.control,"blue",None) else {}),
                    **(dict(weaving_review=getattr(self.control.weaving,"version",1))
                       if getattr(self.control,"weaving",None) else {}),
                    **(dict(entry_limits=1) if self.entry_limits else {}),
                    **(dict(pit_accounting=1) if self.live_pit_penalties else {}),
                    **(dict(leader_clock=1) if self.leader_clock and self.finish_review else {}),
                    **(dict(finish_review=1) if self.finish_review else {}),
                    **(dict(finish_required=1) if self.finish_required else {}),
                    **(dict(q_tyre_rule=dict(version=Q_TYRE_RULE,tyres=self.q_tyres)) if self.q_tyres else {}),mode=self.mode,laps=self.laps,wear_scale=self.scale,
                    **(dict(optional_stop=True) if self.optional_stop else {}),
                    pit_lane=dict(entry=self.entry,exit=self.exit,side=self.side,boxes=self.boxes,
                                  limit=self.cap,transit=self.transit,service_ticks=self.service,
                                  **(dict(geometry=dict(self.stewards.geometry,ribbon=self.stewards.ribbon_points)) if self.stewards else {})))

    def frame(self):
        cars = [dict(self.car_snapshot(c,i),used=c["used"][:],tyres=t.state(),pit=dict(p),stock=stock[:])
                for i,(c,t,p,stock) in enumerate(zip(self.cars,self.rubber,self.pits,self.stock))]
        if self.stewards:
            for i,c in enumerate(cars):
                c["pending_penalties"] = self.stewards.pending(i)
        return dict(turn=self.turn,cars=cars,control=self.control.state())

    def public_frame(self):
        if self.cached is None:
            fields = ("s","left","v","length","width","flag","finish","lap","completed","last_lap",
                      "compound","age","lane","stops","strikes","reason")
            if self.control.penalties is not None:
                fields += ("penalty_s",)
            self.cached = dict(cars=[{k:c[k] for k in fields} for c in self.cars],control=self.control.state())
            if not self.turn and self.q_tyres:
                for i, car in enumerate(self.cached["cars"]):
                    snap = self.starting_snapshot(i)
                    if snap is not None:
                        car["compound"] = NAMES[snap["kind"]-1]
            self.encoded_cars = None
            if self.stewards:
                for i,(car,p) in enumerate(zip(self.cached["cars"],self.pits)):
                    if p["phase"] in PROTECTED and not (self.balanced and p["phase"]=="CLEARED"):
                        car.update(phase=p["phase"],corridor="EXIT" if p["phase"]=="EXIT_LANE" else "ENTRY",
                                   corridor_left=self.stewards.guide(i,car["s"]),
                                   corridor_range=([p["line"]+self.exit,p["line"]+self.stewards.solid]
                                                   if p["phase"]=="EXIT_LANE" else
                                                   [p["guide_s"],p["line"]+self.entry]))
                    car["penalties"] = [t["type"] for t in self.stewards.pending(i)]
        return self.cached

    def _observe(self, i, *, include_preview):
        obs = super()._observe(i, include_preview=include_preview)
        if getattr(self.control, "space", None):
            obs["right_of_way"] = self.control.space.observe(self.control,i)
        c,p,t = self.cars[i],self.pits[i],self.rubber[i]
        locked = self.q_tyre_locked[i]
        if not self.turn and self.q_tyres:
            # 首步只预览，选雨胎仍可豁免。 Preview without consuming a tyre set.
            snap = self.starting_snapshot(i)
            locked = snap is not None
            if locked:
                t = self.make_tyre(snap["kind"])
                self.apply_snapshot(t, snap)
        gate = obs["nextCheckpoint"]
        if gate:
            gate["distance"] += self.length*c["completed"]
        state = dict(self.car_snapshot(c),used=c["used"][:],tyres=t.state(),
                     available_sets=dict(zip(NAMES,self.stock[i])),
                     pit=dict(state=c["lane"],requested=p["request"],wait=p["wait"],
                              entry_distance=(c["completed"]+1)*self.length+self.entry-c["s"],
                              speed_limit=self.cap,transit=self.transit,box=self.boxes[i]))
        direct = getattr(self,"direct",False)
        if self.q_tyres:
            state["starting_tyre_locked"] = locked
            if not self.turn and locked:
                state.update(compound=t.name, wear=round(1. - min(t.life), 4))
        if not direct:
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
                   **(dict(optional_stop=True) if self.optional_stop else {}),
                   **(dict(pit_side=self.side) if self.sporting else {}),
                   match_ms=self.match_ms,hot_start=self.carry is not None)
        if not direct:
            obs["brake"] = (32 if self.classic else obs["brake"])*t.brake
        if self.axles and not direct:
            obs["brake_grip"] = t.brake
        if self.sporting:
            state["pit"]["serving"]=p.get("serving",0)
        if self.stewards:
            self.stewards.observe(i,state)
        return obs

    def encode(self,i):
        # 每步共享车阵只编码一次，保持字段顺序。 Encode the shared grid once per tick in wire order.
        obs = self._observe(i, include_preview=False)
        if self.encoded_cars is None:
            self.encoded_cars = json.dumps(obs["cars"],separators=(",",":"))
        # 只缓存固定赛道采样，轮胎和限速仍逐车逐步计算。 Cache track geometry only, never grip or limits.
        p = self.index(self.cars[i]["s"])
        if p not in self.encoded_preview:
            self.encoded_preview[p] = '"preview":'+json.dumps(self.track_preview(p),separators=(",",":"))
        obs["cars"] = None
        wire = json.dumps(obs,separators=(",",":"))
        wire = wire.replace('"preview":null',self.encoded_preview[p],1)
        return wire.replace('"cars":null','"cars":'+self.encoded_cars,1)+"\n"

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

    starting_tyres = (1,2,3)

    def make_tyre(self,kind):
        return Tyres(kind,balanced=self.balanced,range_top=self.range_top)

    def starting_snapshot(self, i, choice=0):
        if not self.q_tyres or choice in (5, 6):
            return None
        film = getattr(self, "film", None)
        if (film and (any(film.rain) or film.average >= .1)) or getattr(self, "weather", None) == "lasting":
            return None
        return self.q_tyres[i]

    @staticmethod
    def apply_snapshot(tyre, snap):
        tyre.life = snap["life"][:]
        tyre.overrun = snap["overrun"][:]
        tyre.damage = snap["damage"][:]
        tyre.distance = snap["distance"]
        tyre.refresh()

    def fit(self,i,kind):
        c = self.cars[i]
        self.stock[i][kind-1] -= 1
        self.rubber[i] = self.make_tyre(kind)
        if self.refined:
            self.engine.grid.fit(i)
        c.update(compound=self.rubber[i].name,age=0,wear=0.)
        self.history[i].append(dict(compound=c["compound"],s=c["s"],turn=self.turn))

    @property
    def finish_laps(self):
        return self.laps if self.time_laps is None else min(self.laps,self.time_laps)

    def prepare(self,active,previous,orders):
        if self.leader_clock and self.time_laps is None and self.turn*DT>=7200 and active:
            # 含进站车辆，按领跑者锁定全场终点。 Freeze the field target before filtering pit cars.
            leader = max(previous[i]["completed"] for i in active)
            start = min(previous[i]["lap_start"] for i in active if previous[i]["completed"]==leader)
            self.time_laps = leader+(1 if start>=7200 else 2)
            if self.stewards:
                self.stewards.final_window()
        self.crossings = []
        self.cached = None
        road = []
        for i in active:
            c,p = self.cars[i],self.pits[i]
            if c["lane"]!="TRACK":
                continue
            road.append(i)
            choice = orders.get(i,{}).get("pit",0)
            if self.current_pits:
                self.stewards.watch_window(i,previous)
            if self.stewards and p["phase"]=="COMMITTED":
                continue
            if self.turn==0:
                snap = self.starting_snapshot(i, choice)
                if snap is not None:
                    self.fit(i, snap["kind"])
                    t = self.rubber[i]
                    self.apply_snapshot(t, snap)
                    c["wear"] = round(1. - min(t.life), 4)
                    self.q_tyre_locked[i] = True
                else:
                    self.fit(i,choice if choice in self.starting_tyres else 2)
                    self.q_tyre_locked[i] = False
            elif choice==4:
                p["request"] = 0
                p.pop("repair",None)
            elif choice and self.stock[i][choice-1]:
                p["request"] = choice
                if getattr(self,"service_review",False):
                    p["repair"] = orders[i].get("repair",0)
            if self.stewards:
                self.stewards.prepare(i,previous)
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
        if self.current_pits and self.pits[i]["phase"]=="CLEARED":
            # Lock before the next observation or order, including a landing exactly on the line.
            if c["s"]>=self.pits[i]["line"]+self.entry-self.stewards.commit:
                self.stewards.commit_trip(i)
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

    def authorised(self,i,c):
        if self.stewards:
            return self.pits[i]["phase"]=="COMMITTED"
        return self.pits[i]["request"] and c["completed"]+1<self.finish_laps

    def tyre_eligible(self,c):
        return self.optional_stop or len(c["used"])>=2

    def ghost_times(self,active,moves,previous):
        times,lines = {},{}
        first = 0. if self.winner is not None else 2.
        leader = max((c["completed"] for c in previous if running(c)),default=0)
        for i in active:
            c,ds = previous[i],moves[i].distance
            line = (c["completed"]+1)*self.length
            if not ds:
                continue
            if self.stewards and not self.legacy_guidance and self.authorised(i,c):
                f = self.stewards.entry_fraction(c["s"],c["left"],ds,moves[i].left,line)
                if f is not None:
                    times[i] = f
            elif self.authorised(i,c) and c["s"]<line+self.entry<=c["s"]+ds:
                f = (line+self.entry-c["s"])/ds
                if not self.stewards or self.stewards.legal(i,c["left"]+f*(moves[i].left-c["left"])):
                    times[i] = f
            if c["s"]<line<=c["s"]+ds:
                lines[i] = (line-c["s"])/ds
                if c["completed"]+1>=self.finish_laps or (not self.leader_clock and self.mode=="gp" and c["lap_start"]>=7200
                                                     and c["completed"]==leader):
                    times[i] = lines[i]
                    if self.tyre_eligible(c):
                        first = min(first,lines[i])
        times.update((i,t) for i,t in lines.items() if t>=first)
        return times

    def check_pit_speed(self,i,peak):
        c,p = self.cars[i],self.pits[i]
        if self.stewards:
            if not p.get("speeding"):
                self.stewards.speed(i,peak,"CONTROLLER")
            p["speeding"] = c["v"]>self.cap+.01
            return
        if peak>self.cap+.01 and not p.get("speeding"):
            self.control.warn(i,c,"pit_speed")
        p["speeding"] = c["v"]>self.cap+.01

    def check_entry(self,i,ds,initial=None,old_left=None):
        c,p = self.cars[i],self.pits[i]
        line = (c["completed"]+1)*self.length
        crossed = c["s"]<line+self.entry<=c["s"]+ds
        fraction = (line+self.entry-c["s"])/ds if crossed else None
        permitted = self.authorised(i,c)
        if self.current_pits and permitted and crossed:
            # Measure at the speed line, but issue only if this trip actually enters.
            v0 = c["v"] if initial is None else initial
            speed = p.get("speed_start",v0+(c["v"]-v0)*fraction)
            self.stewards.line_speed[i] = (speed,p.pop("line_source",p.get("source","DRIVER")))
        if self.stewards and not self.legacy_guidance and permitted:
            start = c["left"] if old_left is None else old_left
            fraction = self.stewards.entry_fraction(c["s"],start,ds,c["left"],line)
            if fraction is None and c["s"]+ds>=line+self.entry+self.stewards.geometry["entry_depth"]:
                self.stewards.deny(i,"WRONG_SIDE" if self.side*c["left"]<0 else "OUTSIDE_ENTRY")
        elif self.stewards and permitted and crossed:
            left = c["left"] if old_left is None else old_left+(c["left"]-old_left)*(line+self.entry-c["s"])/ds
            if not self.stewards.legal(i,left):
                self.stewards.deny(i,"OUTSIDE_ENTRY")
                permitted = False
        if (permitted and (self.sporting or i not in self.control.incidents)
                and fraction is not None):
            if self.balanced:
                self.control.entry_at[i]=fraction
            c["lane"] = "IN"
            if self.guided_exit:
                c["ghost"] = True
            if self.current_physics:
                at_line = c["v"] if initial is None else initial+(c["v"]-initial)*fraction
                if self.stewards:
                    self.stewards.enter(i)
                    self.stewards.entry_speed(i,p.pop("at_line",at_line),p.pop("source","DRIVER"))
                else:
                    self.check_pit_speed(i,max(at_line,c["v"]))
            elif self.sporting and c["v"]>self.cap+.01:
                self.control.warn(i,c,"pit_speed")
            p.update(line=line,start=c["left"],release=False)
            p.pop("missed",None)
            if not self.classic:
                p["turn_in"] = c["s"]+ds-line
        if ds>0 and c["compound"] not in c["used"]:
            c["used"] = c["used"]+[c["compound"]]

    def pit_step(self,i,yellow,trace=None):
        if not self.engine:
            return legacy_physics.pit_step(self,i,yellow,DT,MARGIN)
        if not self.current_physics:
            return legacy_physics.pit_step8(self,i,DT,MARGIN)
        c,p = self.cars[i],self.pits[i]
        peak = self.engine.pit_step(i,trace if trace is not None else dict(reasons=set()),DT)
        self.check_pit_speed(i,peak)
        if c["lane"]=="SERVICE":
            if self.stewards:
                return self.stewards.service(i)
            if p.get("serving",0):
                p["serving"] -= 1
                if not p["serving"]:
                    c["penalty_s"] = 0
                return
            p["wait"] -= 1
            if not p["wait"]:
                self.fit(i,p["request"])
                c.update(stops=c["stops"]+1,lane="OUT")
                p["request"] = 0
            return
        x = c["s"]-p["line"]
        if c["lane"]=="IN":
            error = x-self.boxes[i]
            if self.stewards and p["purpose"]==DRIVE:
                if x>=self.entry+76:
                    c["lane"] = "OUT"
                    self.stewards.phase(i,"OUTBOUND")
                return
            if not c["v"] and abs(error)<=.15 and abs(c["left"]-pit.offset(self))<1.1:
                c["lane"] = "SERVICE"
                if self.stewards:
                    return self.stewards.box(i)
                p["wait"] = self.service
                if c.get("penalty_s"):
                    p["serving"] = round(c["penalty_s"]/DT)
            elif error>.15 or (not c["v"] and error>=-.15):
                # 错过车位须再进站，不能瞬移回去。 A missed box requires another stop.
                c["lane"] = "OUT"
                p["missed"] = True
                if self.stewards:
                    self.stewards.phase(i,"OUTBOUND")
        elif self.stewards and x<self.exit:
            self.stewards.phase(i,"HOLD" if p["release"] else "OUTBOUND")
        elif x>=self.exit and not p["release"]:
            j = self.index(c["s"])
            if (not -self.right_walls[j]<=c["left"]<=self.walls[j]
                    or (self.guided_exit and (not pit.aligned(self,c,p) or pit.occupied(self,i,0.)))):
                p["release"] = True
                return
            if self.stewards:
                self.stewards.release(i)
            p["speeding"] = False
            c["lane"] = "TRACK"
            if self.guided_exit:
                c.pop("ghost",None)
            if c["compound"] not in c["used"]:
                c["used"] = c["used"]+[c["compound"]]

    def can_trigger_finish(self,c,when,leader_laps):
        return c["completed"] >= self.finish_laps or (
            not self.leader_clock and self.mode == "gp" and when-c["last_lap"] >= 7200 and c["completed"] == leader_laps)

    def retire(self,i,reason="driver_retired"):
        # 旧回放区分进程退出和机械停车。 Legacy races could classify mechanical stops.
        if self.balanced and running(self.cars[i]):
            self.withdrawn.add(i)
            self.cars[i]["classified"] = False
        super().retire(i,reason)

    def complete_tick(self,previous,yellow,traces=None):
        queue = [i for i,c in enumerate(previous) if running(c) and c["lane"]!="TRACK"]
        for i in sorted(queue,key=lambda i:self.cars[i]["s"]-self.pits[i]["line"],reverse=True):
            self.pit_step(i,not self.sporting and (yellow or self.control.yellow),traces[i] if traces else None)
        leader_laps = max((o["completed"] for o in self.cars if running(o)),default=0)
        provisional = []
        first_flag = self.finish_review and self.winner is None
        deadline = self.max_ticks

        if self.balanced and self.stewards and self.crossings and leader_laps>=self.finish_laps-3:
            self.stewards.final_window()
        for when,i in sorted(self.crossings):
            c = self.cars[i]
            if self.stewards:
                self.stewards.crossing(i)
            if (self.finish_review or self.control.penalties is not None) and c["flag"] == "BLACK":
                continue
            contender = self.can_trigger_finish(c,when,leader_laps)
            if self.winner is None and contender:
                if not self.tyre_eligible(c):
                    c.update(flag="BLACK",reason="tyre_rule")
                    if not self.current_physics:
                        c.update(v=0.,s=c["completed"]*self.length)
                    self.control.incidents.pop(i,None)
                    continue
                self.winner = c["completed"]
                self.max_ticks = min(self.max_ticks,self.turn+self.lap_ticks)
            if self.winner is not None:
                if first_flag:
                    provisional.append((i,contender,c["flag"],c["reason"]))
                if not self.current_physics:
                    c.update(v=0.,s=c["completed"]*self.length)
                self.control.incidents.pop(i,None)
                if not self.tyre_eligible(c):
                    c.update(flag="BLACK",reason="tyre_rule")
                else:
                    if not self.balanced and self.stewards and c["lane"]!="TRACK" and self.pits[i]["purpose"]!=NORMAL:
                        self.pits[i]["finish_at"] = when
                        c.update(lap=c["completed"]+1,passed=0,splits=[])
                    else:
                        c.update(finish=when,flag="CHEQUERED")
            else:
                c.update(lap=c["completed"]+1,passed=0,splits=[])
        if self.stewards:
            for c,p in zip(self.cars,self.pits):
                if c["lane"]=="TRACK" and "finish_at" in p and running(c):
                    c.update(finish=p.pop("finish_at"),flag="CHEQUERED")
        if self.winner is not None:
            self.classify()
        if provisional:
            return deadline, provisional

    def classify(self):
        for i,c in enumerate(self.cars):
            c["classified"] = (self.winner is not None and i not in self.withdrawn and c["flag"]!="BLACK"
                               and (not self.finish_required or (c["finish"] is not None and c["flag"]!="RETIRED"))
                               and self.tyre_eligible(c)
                               and c["completed"]>=floor(.9*self.winner))

    def confirm_finish(self,deadline,crossings):
        # 还位判责需要暂定冲线时间。 Only a valid leader can end the race after contact review.
        if self.cars[crossings[0][0]]["flag"] != "BLACK":
            return
        self.winner = None
        for i,contender,flag,reason in crossings:
            c = self.cars[i]
            if contender:
                if c["flag"] != "BLACK":
                    self.winner = c["completed"]
                    break
                continue
            if c["flag"] == "BLACK" and c["reason"] != "tyre_rule":
                continue
            # 套圈车早于有效领跑者过线，继续下一圈。 Resume lapped cars ahead of the valid flag.
            if c["reason"] == "tyre_rule":
                c["reason"] = reason
            c.update(flag=flag,finish=None,lap=c["completed"]+1,passed=0,splits=[])
            self.pits[i].pop("finish_at",None)
        if self.winner is None:
            self.max_ticks = deadline
        self.classify()

    def _score(self,c):
        if c["flag"]=="BLACK":
            return 0
        return (c["completed"]+1)*10000-adjusted_time(c) if c["classified"] else 0

    def result(self):
        result = super().result()
        result["stats"].update(stints=self.history,peak=self.peak,winner_laps=self.winner)
        if self.stewards:
            result["stats"].update(tickets=self.stewards.tickets,pit_events=self.stewards.log)
        return result
