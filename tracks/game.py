import json
import math
import dynamics
import gearbox
import legacy_physics
from physics import PhysicsEngine
from tyres import SOFTEST
import re
from pathlib import Path
from arena import budget, recording
from race_formats import FORMATS
from constructor import Machine
from race_control import RaceControl, running, adjusted_time, SPRINT, CONSTRUCTOR
from sporting import SportingControl

ROOT = Path(__file__).resolve().parent
FIRST_SEASON = ("shanghai", "monaco", "barcelona", "miami")
DESIGN_RULES = "constructor-2"


def read_circuits(root):
    catalog = json.loads((root/"circuits.json").read_text("utf-8-sig"))
    if not isinstance(catalog, dict) or not catalog:
        raise ValueError("empty circuit catalog")
    for key, kind in catalog.items():
        if (not re.fullmatch("[a-z][a-z0-9_-]*", key) or key == "all"
                or not isinstance(kind,str) or not kind.strip() or not (root/(key+".json")).is_file()):
            raise ValueError(f"invalid circuit {key}")
    return catalog


CIRCUITS = read_circuits(ROOT)
IDS = tuple(CIRCUITS)
BAKU = ROOT.parent/"circuit-hd"/"baku"/"baku.json"
PLAY_TRACKS = IDS+("baku",) if BAKU.is_file() and "baku" not in IDS else IDS
DT = 0.1
RULES = "sprint-3"
MARGIN = 1.1
GRIP19 = "grip-19"
RIGID = "grip-20"
PHYSICS = RIGID
PREVIOUS_VEHICLE = "vehicle-2"
VEHICLE_3 = "vehicle-3"
VEHICLE_4 = "vehicle-4"
VEHICLE_5 = "vehicle-5"
VEHICLE_6 = "vehicle-6"
VEHICLE_MODEL = "vehicle-7"
COUPLED_MODELS = (VEHICLE_3,VEHICLE_4,VEHICLE_5,VEHICLE_6,VEHICLE_MODEL)
DIRECT_VERSIONS = ("grip-17","grip-18",GRIP19,RIGID)
SYNC_VERSIONS = ("grip-16",*DIRECT_VERSIONS)
GEAR_VERSIONS = ("grip-15",*SYNC_VERSIONS)
PIT_VERSIONS = ("grip-14",*GEAR_VERSIONS)
AERO_VERSIONS = ("grip-13",*PIT_VERSIONS)
GUIDED_VERSIONS = ("grip-11","grip-12",*AERO_VERSIONS)
PROGRESSIVE_VERSIONS = ("grip-10",*GUIDED_VERSIONS)
SUSPENSION_VERSIONS = ("grip-6","grip-7","grip-8","grip-9",*PROGRESSIVE_VERSIONS)
AXLE_VERSIONS = ("grip-5",*SUSPENSION_VERSIONS)
SPORTING_VERSIONS = ("grip-4",*AXLE_VERSIONS)


def physics_for(direct, physics=None):
    """Current AI races use Grip-20. The legacy target-speed protocol ends at Grip-19."""
    if physics is not None:
        return physics
    return PHYSICS if direct else GRIP19


def carry_over(car):
    return {k:car[k] for k in ("temperature","energy_kj","wear")}


class Game:
    """AIF1 single-lap sprint. All distance and speed values use SI units."""

    legacy_circuits = FIRST_SEASON
    multi = False
    replay_stride = FORMATS["sprint"].replay_stride
    finish_review = False

    def __init__(self, n, seed, designs=None, *, legacy=False, carry=None, track=None, ghost=False,
                 classic=False, penalties=True, recovery=True, physics=GRIP19, legacy_limits=False, aero_model=None):
        key = IDS[seed % len(IDS)] if track is None else track
        if key not in PLAY_TRACKS:
            raise ValueError("unknown circuit")
        file = BAKU if key=="baku" else ROOT/(key+".json")
        self.track = json.loads(file.read_text("utf-8-sig"))
        if self.track["id"] != key:
            raise ValueError(f"track id mismatch: {key}")
        if not 1 <= n <= len(self.track["grid"]):
            raise ValueError("1 to 22 cars")
        self.turn = 0
        self.done = False
        self.length = self.track["length"]
        self.rows = self.track["samples"]
        self.ds = self.length / len(self.rows)
        self.checkpoints = self.track["checkpoints"]
        layout = [(i+1, phase) for i in range(len(self.track["turns"])) for phase in ("entry", "apex", "exit")]
        if not layout or [(g["turn"], g["phase"]) for g in self.checkpoints] != layout:
            raise ValueError("incomplete corner gates")
        last = 0
        for g in self.checkpoints:
            if not last < g["s"] < self.length or not g["halfWidth"] > MARGIN:
                raise ValueError("invalid corner gate")
            last = g["s"]
        self.cars = [dict(s=g["s"], left=g["left"], v=0., finish=None, splits=[], slides=0, boost=80,
                          passed=0, misses=0)
                     for g in self.track["grid"][:n]]
        self.limits = [min(96., math.sqrt(29 / max(abs(r[8]), .001))) for r in self.rows]
        self.machines = []
        self.axles = physics in AXLE_VERSIONS and recovery and not (classic or legacy or ghost)
        self.rigid = physics==RIGID
        self.vehicle_model = getattr(self,"vehicle_model",VEHICLE_MODEL) if self.rigid else None
        if self.vehicle_model not in (None,PREVIOUS_VEHICLE,*COUPLED_MODELS):
            raise ValueError("unsupported Grip-20 vehicle model")
        self.refined = self.vehicle_model is not None
        self.coupled = self.vehicle_model in COUPLED_MODELS
        self.geometric_progress = self.vehicle_model in (VEHICLE_4,VEHICLE_5,VEHICLE_6,VEHICLE_MODEL)
        self.endpoint_forces = self.vehicle_model in (VEHICLE_5,VEHICLE_6,VEHICLE_MODEL)
        self.rolling_cleanup = self.vehicle_model in (VEHICLE_6,VEHICLE_MODEL)
        self.front_conduction = self.vehicle_model==VEHICLE_MODEL
        # 越界超越按交会点归责，旧回放按步初位置。 Unmarked replays use the position at the tick start.
        self.gain_at_crossing = self.vehicle_model==VEHICLE_MODEL
        if self.rigid and (not self.axles or not getattr(self,"direct",False)):
            raise ValueError("Grip-20 requires direct driving and current rules")
        self.strategy = self.axles and physics in (GRIP19,RIGID)
        self.range_top = SOFTEST[key] if self.strategy else None
        self.balanced = self.strategy or (self.axles and physics=="grip-18")
        self.suspended = self.axles and physics in SUSPENSION_VERSIONS
        self.combined = self.suspended and physics in ("grip-7","grip-8","grip-9",*PROGRESSIVE_VERSIONS)
        self.rules = RULES
        self.carry = carry
        self.by_seat = [self.limits]*n
        self.aero_model = aero_model
        if aero_model is not None and (designs is None or physics not in DIRECT_VERSIONS or not self.axles):
            raise ValueError("aero trial requires a grip-17 or later constructor race")
        if designs is not None:
            if not isinstance(designs, list) or len(designs) != n:
                raise ValueError("one design per seat required")
            self.rules = "constructor-1" if legacy else DESIGN_RULES
            self.machines = [Machine(d, legacy, balanced=self.balanced, strategy=self.strategy, aero_model=aero_model, adjustable=self.axles and physics in AERO_VERSIONS) for d in designs]
            # 用约 12 米内的坡度变化近似起伏。 Grade variation is a roughness proxy.
            bumps = [min(1., abs(r[5]-self.rows[j-6][5])*85) for j,r in enumerate(self.rows)]
            self.bumps = bumps
            self.by_seat = [[m.limit(r[8], b, axles=self.axles) for r,b in zip(self.rows, bumps)] for m in self.machines]
            for c,m in zip(self.cars, self.machines):
                c.update(temperature=80., energy_kj=800., power_kw=0., derate=0., wear=0.,
                         boost=round(800/(m.draw*DT), 5))
        if carry is not None:
            if legacy or not self.machines or len(carry) != n:
                raise ValueError("invalid weekend grid")
            for c,m,state in zip(self.cars,self.machines,carry):
                if (set(state) != {"temperature","energy_kj","wear"} or
                        not 25 <= state["temperature"] <= 250 or not 0 <= state["wear"] <= .12
                        or not 0 <= state["energy_kj"] <= 800):
                    raise ValueError("invalid qualifying state")
                c.update(state, boost=round(state["energy_kj"]/(m.draw*DT),5))
        a, b, _ = self.track["sectors"]
        self.gates = (a, a + b, self.length)
        self.classic = classic or legacy or ghost
        self.recovery = recovery and not self.classic
        self.physics = physics if self.recovery else None
        self.race_limits = self.physics in DIRECT_VERSIONS and not legacy_limits
        # 冲线后的出界不再计罚，旧回放仍按整步。 Unmarked replays judge the whole tick at once.
        self.finish_limits = self.vehicle_model==VEHICLE_MODEL
        self.max_ticks = 7500 if key=="nordschleife" else 3000
        self.sporting = self.physics in SPORTING_VERSIONS
        self.aero_energy = self.physics in AERO_VERSIONS
        self.separate_reviews = self.physics in ("grip-12",*AERO_VERSIONS)
        self.kerbs = self.sporting or self.physics=="grip-3"
        self.bounds = [r[7]-MARGIN for r in self.rows]
        if self.kerbs:
            self.set_kerbs()
        if self.sporting:
            runoff={"monaco":1.35,"baku":1.35,"miami":3.2,"shanghai":5.5}.get(key,7.5)
            self.walls=[r[7]+runoff-1. for r in self.rows]
            self.right_walls=self.walls
            if key=="shanghai":
                self.right_walls=self.walls.copy()
                for j,r in enumerate(self.rows):
                    self.right_walls[j]-=4*dynamics.clamp((75-abs(r[0]-4801))/45,0.,1.)
        self.record_telemetry = self.recovery
        self.control = None
        if (n > 1 or self.balanced) and not (legacy or ghost):
            self.rules = "constructor-3" if self.machines else "sprint-4"
            self.control = (SportingControl(self,penalties) if self.sporting else
                            RaceControl(self.cars, self.machines, penalties=penalties and not self.classic))

        if not self.classic:
            self.rules = "constructor-4" if self.machines else "sprint-5"
            if self.control and penalties:
                self.rules = (CONSTRUCTOR if self.machines else SPRINT) if self.balanced else (
                    "constructor-5" if self.machines else "sprint-6")
                if self.balanced and not self.strategy:
                    self.rules = "constructor-6" if self.machines else "sprint-7"
            dynamics.setup(self)
        self.current_physics = self.physics in ("grip-9",*PROGRESSIVE_VERSIONS)
        self.progressive_grip = self.physics in PROGRESSIVE_VERSIONS
        self.guided_exit = self.physics in GUIDED_VERSIONS
        if self.physics in GEAR_VERSIONS:
            for car in self.cars:
                if self.physics in SYNC_VERSIONS:
                    car["shift_from_rpm"] = 0
                gearbox.publish(car)
        self.finish_records = {}
        self.engine = PhysicsEngine(self) if self.physics in ("grip-8","grip-9",*PROGRESSIVE_VERSIONS) else None

    def header(self):
        return dict(format="AIF1/1", rules=self.rules, track=self.track["id"], length=self.length, dt=DT,
                    **(dict(race_limits=1) if self.race_limits else {}),
                    **(dict(finish_limits=1) if self.finish_limits else {}),
                    **(dict(dry_softest=self.range_top) if self.strategy else {}),
                    **(dict(physics=self.physics) if self.recovery else {}),
                    **(dict(vehicle_model=self.vehicle_model) if self.refined else {}),
                    **(dict(aero_model=self.aero_model) if self.aero_model else {}),
                    **(dict(stewarding=self.control.stewarding) if self.sporting and self.control
                       and not self.control.legacy_contact_flags else {}),
                    **(dict(telemetry=1) if self.record_telemetry else {}),
                    **(dict(flag_passes=3 if self.balanced else 2) if self.sporting and self.control and self.control.pass_at_crossing else {}),
                    **(dict(gain_zones=1) if self.gain_at_crossing else {}),
                    **(dict(designs=[m.design for m in self.machines]) if self.machines else {}),
                    **(dict(carry=self.carry) if self.carry is not None else {}),
                    laps=1, sectors=self.track["sectors"], axes=self.track["axes"],
                    checkpoints=[dict(g) for g in self.checkpoints], margin=MARGIN)

    def frame(self, *, render=True):
        return dict(turn=self.turn, cars=[self.car_snapshot(c,i if render else None) for i,c in enumerate(self.cars)],
                    **(dict(control=self.control.state()) if self.control else {}))

    def car_snapshot(self,c,seat=None):
        data = dict(c,splits=c["splits"][:])
        if self.suspended:
            for key in ("wheel_load","wheel_grip","stroke_mm"):
                data[key] = c[key][:]
        if self.rigid:
            if seat is not None:
                data.update(self.engine.grid.frame(seat,self.turn))
            for key in ("wheel_speed","slip_ratio","slip_angle"):
                data[key] = c[key][:]
        return data

    def index(self, s):
        return math.floor(s / self.ds) % len(self.rows)

    def half_width(self,s):
        # Match Circuit::at at the actual station, including the lap seam.
        u = s/self.ds
        i = math.floor(u)
        width = self.rows[i%len(self.rows)][7]
        if not self.geometric_progress:
            return width
        return width+(self.rows[(i+1)%len(self.rows)][7]-width)*(u-i)

    def set_kerbs(self, pit=None):
        # 与两个模型的红白路肩分段一致，首尾渐收。 Match painted strips and taper the usable width.
        n=len(self.rows)
        width=.52 if self.track["id"] in ("monaco","baku") else .94
        painted=[]
        for i,r in enumerate(self.rows):
            s=r[0] if r[0]<self.length/2 else r[0]-self.length
            painted.append((not pit or not pit[0]-4<=s<=pit[1]+4) and
                           (abs(r[8])>.0025 or abs(self.rows[i-8][8])>.005 or abs(self.rows[(i+8)%n][8])>.005))
        for i,r in enumerate(self.rows):
            steps=next((j for j in range(8) if not painted[i-1-j] or not painted[(i+j)%n]),8)
            self.bounds[i]=r[7]-MARGIN+width*steps/8

    def gate_limit(self,gate):
        if not self.kerbs:
            return gate["halfWidth"]-MARGIN
        u=gate["s"]/self.ds
        p=int(u)
        return self.bounds[p]+(u-p)*(self.bounds[(p+1)%len(self.rows)]-self.bounds[p])

    def track_preview(self, p):
        rows = self.rows
        return [[r[8], r[7], r[5]] for r in (rows[(p+j) % len(rows)] for j in range(0,155,5))]

    def observe(self, i):
        return self._observe(i, include_preview=True)

    def _observe(self, i, *, include_preview):
        c = self.cars[i]
        # 各车按前方限速规划制动。 Preview the lowest speed in each 10 m interval.
        p = self.index(c["s"])
        direct = getattr(self,"direct",False)
        limits = None if direct else self.preview_limits(i,p)
        frame = self.public_frame() if self.multi else self.frame(render=False) if self.rigid else self.frame()
        cars = frame["cars"]
        gate = self.checkpoints[c["passed"]] if c["passed"] < len(self.checkpoints) else None
        brake_grip = self.rubber[i].brake if self.engine and not self.multi else 1.
        return dict(**(dict(dry_softest=self.range_top) if self.strategy else {}),
                    **(dict(physics=self.physics) if self.engine else {}),turn=self.turn, seat=i, track=self.track["id"], length=self.length,
                    **(dict(vehicle_model=self.vehicle_model) if self.refined else {}),
                    **(dict(aero_model=self.aero_model) if self.aero_model else {}),
                    **(dict(hot_start=self.carry is not None) if self.rules in (DESIGN_RULES, "constructor-3", "constructor-4", "constructor-5", CONSTRUCTOR) else {}),
                    **(dict(control=frame["control"]) if self.control else {}),
                    **({} if self.classic or direct else dict(brake=dynamics.brake_capacity(self,i)*brake_grip)),
                    **(dict(brake_grip=brake_grip) if self.axles and not direct else {}),
                    dt=DT, car=cars[i], **({} if direct else dict(limits=limits)), stride=5*self.ds, cars=cars,
                    halfWidth=self.half_width(c["s"]) if self.geometric_progress else self.rows[p][7], curvature=self.rows[p][8],
                    checkpointCount=len(self.checkpoints),
                    nextCheckpoint=dict(gate, distance=gate["s"]-c["s"], maxOffset=self.gate_limit(gate)) if gate else None,
                    **(dict(layout=[[r[8],r[7]] for r in self.rows] if direct else [[r[8],round(bound,4),round(limit,4)] for r,bound,limit in
                                    zip(self.rows,self.bounds,self.by_seat[i])])
                       if not self.turn and self.kerbs else {}),
                    preview=self.track_preview(p) if include_preview else None, gates=list(self.gates), rules=self.rules,
                    step_ms=budget.STEP_MS, first_ms=budget.FIRST_MS, match_ms=budget.MATCH_MS)

    def speed_limit(self, i, span):
        if self.engine:
            corner = self.rubber[i].corner
            return min(96., min(self.by_seat[i][j]*corner[self.rows[j][8]>0] for j in span))
        return min(self.by_seat[i][j] for j in span)*(1-self.cars[i].get("wear",0))

    def preview_limits(self,i,p):
        return [self.speed_limit(i, ((p+j) % len(self.rows) for j in range(k,k+6)))
                for k in range(0,155,5)]

    def encode(self, i):
        return json.dumps(self.observe(i), separators=(",", ":")) + "\n"

    def decode(self, i, line):
        parts = line.split()
        if len(parts) not in (2, 3):
            raise ValueError("expected speed offset [boost]")
        v, left = map(float, parts[:2])
        boost = parts[2] if len(parts) == 3 else "0"
        if not (0 <= v <= 96 and -9 <= left <= 9 and boost in ("0", "1")):
            raise ValueError("target speed [0,96], lateral offset [-9,9], boost 0/1")
        return {"v": v, "left": left, "boost": int(boost)}

    def reverse_floor(self,c):
        floor = self.checkpoints[c["passed"]-1]["s"] if c["passed"] else 0.
        return max(floor,self.gates[len(c["splits"])-1]) if c["splits"] else floor

    def _crossings(self, c, distance, requested_left):
        start, count = c["s"], c["passed"]
        if self.rigid and c.get("gear")==-1 and -.500001 <= distance < 0:
            return count if start+distance>=self.reverse_floor(c)-1e-8 else None
        if not 0 <= distance <= 96*DT/.8+1e-9:
            return None
        if count and start < self.checkpoints[count-1]["s"]:
            return None
        # 先检查整步，再一次提交。用夹回赛道前的轨迹判断穿门位置。
        # Validate the entire sweep before committing, using the unclamped lateral path.
        while count < len(self.checkpoints):
            gate = self.checkpoints[count]
            if start >= gate["s"]:
                return None
            if start+distance < gate["s"]:
                break
            fraction = (gate["s"]-start)/distance
            crossing = c["left"]+(requested_left-c["left"])*fraction
            if not self.sporting and abs(crossing) > self.gate_limit(gate)+1e-9:
                return None
            count += 1
        return count

    def advance(self,i,ds):
        c = self.cars[i]
        start = c["s"]
        c["s"] = start+ds if self.current_physics else min(self.length,start+ds)
        for gate in self.gates:
            if start < gate <= c["s"]:
                when = round((self.turn+(gate-start)/ds)*DT,6)
                c["splits"].append(when)
                if gate==self.length and c["passed"]==len(self.checkpoints) and len(c["splits"])==3:
                    c["finish"] = when

    def ghost_times(self,active,moves,previous):
        return {i:(self.length-previous[i]["s"])/m.distance for i in active
                if (m:=moves[i]).distance>0 and previous[i]["s"]+m.distance>=self.length}

    def driver_active(self,i):
        return not self.current_physics or running(self.cars[i])

    def retire(self,i,reason="driver_retired"):
        if self.current_physics and running(self.cars[i]):
            self.cars[i].update(flag="RETIRED",reason=reason,ghost=True)
            if getattr(self,"stewards",None):
                self.stewards.finish(i)
            if self.control:
                self.control.zones.pop(i,None)
                self.control.slow[i] = 0

    def step(self, orders):
        if self.done:
            raise ValueError("race finished")
        # 尾流只读上一步快照，避免结算顺序影响结果。 Read drafting from the previous tick.
        previous = [c.copy() for c in self.cars] if self.multi else self.frame()["cars"]
        rc = self.control
        yellow = not self.sporting and rc and rc.yellow
        traces = [dict(reasons=set()) for _ in self.cars]
        if rc:
            rc.turn = self.turn + 1
            if rc.minimum:
                rc.minimum -= 1
        # 先确定前车实际落点，再约束后车。 Resolve the pack from front to back.
        active = sorted((i for i,c in enumerate(previous) if running(c)),
                        key=lambda i: (-previous[i]["s"], previous[i]["left"]))
        if self.multi:
            active = self.prepare(active, previous, orders)
        if self.engine:
            self.engine.step(orders, previous, active, traces, DT)
        else:
            legacy_physics.step(self, orders, previous, active, traces, yellow, DT, MARGIN)
        if self.physics in GEAR_VERSIONS:
            for car,trace in zip(self.cars,traces):
                gearbox.publish(car)
                trace.update(gear=car["gear"],rpm=car["rpm"],shift_ms=car["shift_ms"])
        self.turn += 1
        expired = self.turn >= self.max_ticks
        if expired and self.race_limits:
            for i in range(len(self.cars)):
                self.retire(i, "race_time_limit")
        self.done = expired or not any(map(running, self.cars))
        if self.current_physics:
            for i,c in enumerate(self.cars):
                if c["finish"] is not None and i not in self.finish_records:
                    # 计分、周末赛继承只读冲线帧。 Freeze results and carry before the cooldown.
                    self.finish_records[i] = dict(self.frame()["cars"][i],
                        s=c.get("completed",1)*self.length)
            # 到达上限后不因收车延长比赛。 Cooldown must not extend the hard race deadline.
            if not (expired and self.race_limits) and not any(map(running,self.cars)) and self.engine.parking:
                self.done = False
        if self.done and self.multi and self.current_pits:
            self.stewards.settle_classified()
        # 跳过中间回放快照，超时结算仍取完整状态。 Only thin tick output, never the result.
        skip = self.multi and not recording.sample_turn(self.turn, self.done, self.sample_stride)
        frame = dict(turn=self.turn) if skip else self.frame()
        if self.record_telemetry and not skip:
            for old,c,trace in zip(previous,self.cars,traces):
                reasons = trace["reasons"]
                if old.get("lane","TRACK") != "TRACK":
                    reasons.add("pit")
                if not running(c):
                    reasons.add("finish" if c["finish"] is not None else
                                "retired" if c.get("flag")=="RETIRED" else "black")
                trace["reasons"] = sorted(reasons)
            frame["telemetry"] = traces
        frame["actions"] = [dict(orders.get(i, {})) for i in range(len(self.cars))]
        return frame

    def _score(self, c):
        if c.get("flag") == "BLACK":
            return 0
        if (c["finish"] is not None and c["passed"] == len(self.checkpoints)
                and c["s"] >= self.length and len(c["splits"]) == 3):
            return self.length+301-adjusted_time(c)
        return self.checkpoints[c["passed"]-1]["s"] if c["passed"] else 0

    def result(self):
        score = [self._score(c) for c in self.cars]
        stats = dict(track=self.track["id"], cars=self.frame()["cars"])
        if self.aero_model:
            stats["aero_model"] = self.aero_model
        for i,record in self.finish_records.items():
            stats["cars"][i] = dict(record)
        if self.control and self.separate_reviews:
            stats["reviews"] = [dict(event) for event in self.control.reviews]
        if self.control and self.control.penalties is not None:
            stats["penalties"] = [dict(event) for event in self.control.penalties]
            for car in stats["cars"]:
                car["adjusted_time"] = adjusted_time(car)
        return dict(score=score, turns=self.turn, stats=stats)
