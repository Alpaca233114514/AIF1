import json
import math
import dynamics
import re
from pathlib import Path
from arena import budget
from constructor import Machine
from race_control import RaceControl, running, adjusted_time, VSC_SPEED, SPRINT, CONSTRUCTOR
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
DT = 0.1
RULES = "sprint-3"
MARGIN = 1.1
PHYSICS = "grip-7"
SUSPENSION_VERSIONS = ("grip-6",PHYSICS)
AXLE_VERSIONS = ("grip-5",*SUSPENSION_VERSIONS)
SPORTING_VERSIONS = ("grip-4",*AXLE_VERSIONS)


def carry_over(car):
    return {k:car[k] for k in ("temperature","energy_kj","wear")}


class Game:
    """AIF1 single-lap sprint. All distance and speed values use SI units."""

    legacy_circuits = FIRST_SEASON
    multi = False

    def __init__(self, n, seed, designs=None, *, legacy=False, carry=None, track=None, ghost=False,
                 classic=False, penalties=True, recovery=True, physics=PHYSICS):
        key = IDS[seed % len(IDS)] if track is None else track
        if key not in IDS:
            raise ValueError("unknown circuit")
        self.track = json.loads((ROOT / (key + ".json")).read_text("utf-8-sig"))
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
        self.suspended = self.axles and physics in SUSPENSION_VERSIONS
        self.combined = self.suspended and physics == PHYSICS
        self.rules = RULES
        self.carry = carry
        self.by_seat = [self.limits]*n
        if designs is not None:
            if not isinstance(designs, list) or len(designs) != n:
                raise ValueError("one design per seat required")
            self.rules = "constructor-1" if legacy else DESIGN_RULES
            self.machines = [Machine(d, legacy) for d in designs]
            # 用约 12 米内的坡度变化近似起伏。 Grade variation is a roughness proxy.
            bumps = [min(1., abs(r[5]-self.rows[j-6][5])*85) for j,r in enumerate(self.rows)]
            self.bumps = bumps
            self.by_seat = [[m.limit(r[8], b, axles=self.axles) for r,b in zip(self.rows, bumps)] for m in self.machines]
            for c,m in zip(self.cars, self.machines):
                c.update(temperature=80., energy_kj=800., power_kw=0., derate=0., wear=0.,
                         boost=round(800/(m.motor*m.deploy*DT), 5))
        if carry is not None:
            if legacy or not self.machines or len(carry) != n:
                raise ValueError("invalid weekend grid")
            for c,m,state in zip(self.cars,self.machines,carry):
                if (set(state) != {"temperature","energy_kj","wear"} or
                        not 25 <= state["temperature"] <= 250 or not 0 <= state["wear"] <= .12
                        or not 0 <= state["energy_kj"] <= 800):
                    raise ValueError("invalid qualifying state")
                c.update(state, boost=round(state["energy_kj"]/(m.motor*m.deploy*DT),5))
        a, b, _ = self.track["sectors"]
        self.gates = (a, a + b, self.length)
        self.classic = classic or legacy or ghost
        self.recovery = recovery and not self.classic
        self.physics = physics if self.recovery else None
        self.sporting = self.physics in SPORTING_VERSIONS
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
        if n > 1 and not (legacy or ghost):
            self.rules = "constructor-3" if self.machines else "sprint-4"
            self.control = (SportingControl(self,penalties) if self.sporting else
                            RaceControl(self.cars, self.machines, penalties=penalties and not self.classic))

        if not self.classic:
            self.rules = "constructor-4" if self.machines else "sprint-5"
            if self.control and penalties:
                self.rules = CONSTRUCTOR if self.machines else SPRINT
            dynamics.setup(self)

    def header(self):
        return dict(format="AIF1/1", rules=self.rules, track=self.track["id"], length=self.length, dt=DT,
                    **(dict(physics=self.physics) if self.recovery else {}),
                    **(dict(telemetry=1) if self.record_telemetry else {}),
                    **(dict(designs=[m.design for m in self.machines]) if self.machines else {}),
                    **(dict(carry=self.carry) if self.carry is not None else {}),
                    laps=1, sectors=self.track["sectors"], axes=self.track["axes"],
                    checkpoints=[dict(g) for g in self.checkpoints], margin=MARGIN)

    def frame(self):
        return dict(turn=self.turn, cars=[self.car_snapshot(c) for c in self.cars],
                    **(dict(control=self.control.state()) if self.control else {}))

    def car_snapshot(self,c):
        data = dict(c,splits=c["splits"][:])
        if self.suspended:
            for key in ("wheel_load","wheel_grip","stroke_mm"):
                data[key] = c[key][:]
        return data

    def index(self, s):
        return math.floor(s / self.ds) % len(self.rows)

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

    def observe(self, i):
        c = self.cars[i]
        # 各车按前方限速规划制动。 Preview the lowest speed in each 10 m interval.
        p = self.index(c["s"])
        limits = self.preview_limits(i,p)
        ahead = [self.rows[(p+j) % len(self.rows)] for j in range(0, 155, 5)]
        frame = self.public_frame() if self.multi else self.frame()
        cars = frame["cars"]
        gate = self.checkpoints[c["passed"]] if c["passed"] < len(self.checkpoints) else None
        return dict(turn=self.turn, seat=i, track=self.track["id"], length=self.length,
                    **(dict(hot_start=self.carry is not None) if self.rules in (DESIGN_RULES, "constructor-3", "constructor-4", CONSTRUCTOR) else {}),
                    **(dict(control=frame["control"]) if self.control else {}),
                    **({} if self.classic else dict(brake=dynamics.brake_capacity(self,i))),
                    **(dict(brake_grip=1.) if self.axles else {}),
                    dt=DT, car=cars[i], limits=limits, stride=5*self.ds, cars=cars,
                    halfWidth=self.rows[p][7], curvature=self.rows[p][8],
                    checkpointCount=len(self.checkpoints),
                    nextCheckpoint=dict(gate, distance=gate["s"]-c["s"], maxOffset=self.gate_limit(gate)) if gate else None,
                    **(dict(layout=[[r[8],round(bound,4),round(limit,4)] for r,bound,limit in
                                    zip(self.rows,self.bounds,self.by_seat[i])])
                       if not self.turn and self.kerbs else {}),
                    preview=[[r[8], r[7], r[5]] for r in ahead], gates=list(self.gates), rules=self.rules,
                    step_ms=budget.STEP_MS, first_ms=budget.FIRST_MS, match_ms=budget.MATCH_MS)

    def speed_limit(self, i, span):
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

    def _crossings(self, c, distance, requested_left):
        start, count = c["s"], c["passed"]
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
        if self.sporting and rc:
            rc.begin(previous,active)
            moves={}
            for i in active:
                cmd=orders.get(i,{})
                moves[i]=list(dynamics.drive(self,i,previous,active,cmd.get("v",0.),
                    cmd.get("left",previous[i]["left"]),cmd.get("boost"),False,DT,traces[i],cmd.get("pedal")))
            rc.sides(moves,traces)
        for pos, i in enumerate(active):
            c = self.cars[i]
            cmd = orders.get(i, {})
            v = c["v"]
            target = cmd.get("v", 0.)
            trace = traces[i]
            reasons = trace["reasons"]
            if not self.sporting and self.multi and self.pits[i]["request"] and c["completed"]+1<self.laps:
                distance_to_lane = (c["completed"]+1)*self.length+self.entry-c["s"]
                if distance_to_lane>0:
                    target = min(target,math.sqrt(self.transit**2+54*self.rubber[i].brake*max(0.,distance_to_lane-10)))
                    if target < cmd.get("v",0.):
                        reasons.add("pit")
            if yellow:
                if target > VSC_SPEED or v > VSC_SPEED:
                    reasons.add("vsc")
                target = min(target, VSC_SPEED)
            if self.classic:
                if self.multi:
                    draft = not yellow and any(5.5 < (previous[j]["s"]-c["s"])%self.length < 35
                        and abs(previous[j]["left"]-c["left"]) < 1.6 for j in active)
                else:
                    draft = not yellow and any(5.5 < other["s"]-c["s"] < 35 and abs(other["left"]-c["left"]) < 1.6
                                               and running(other) for other in previous)
                boost = int(bool(not yellow and cmd.get("boost") and c["boost"] and target > v))
                grade = self.rows[self.index(c["s"])][5]
                if self.machines:
                    accel = self.machines[i].step(c, target, boost, draft, grade, DT)
                else:
                    c["boost"] -= boost
                    accel = 12-.00095*v*v+4*boost+1.5*draft-9.81*grade
                if self.multi:
                    accel = min(accel, max(0.,accel)*self.rubber[i].drive)
                    v = max(v-32*self.rubber[i].brake*DT, min(target, v+accel*DT))
                else:
                    v = max(v-32*DT, min(target, v+accel*DT))
                if yellow:
                    v = min(v, VSC_SPEED)
                left = c["left"]
                left += max(-4*DT, min(cmd.get("left", left)-left, 4*DT))
            else:
                offset = cmd.get("left",c["left"])
                if not self.sporting and self.multi and self.pits[i]["request"] and c["completed"]+1<self.laps and distance_to_lane>0:
                    if distance_to_lane < 125:
                        offset = self.side*min(3.,self.rows[self.index(c["s"])][7]-1.6)
                        reasons.add("pit")
                    cap = math.sqrt(self.cap**2+36*max(0.,distance_to_lane-8))
                    if cap < target:
                        reasons.add("pit")
                        target = cap
                if self.sporting and rc:
                    v,left,distance,slide,boost=moves[i]
                else:
                    v,left,distance,slide,boost = dynamics.drive(
                        self,i,previous,active,target,offset,cmd.get("boost"),yellow,DT,trace,cmd.get("pedal"))
                if trace["brake"] and cmd.get("v",v) < c["v"]:
                    reasons.add("driver")
            if rc and not self.sporting:
                proposed = left
                allowed = rc.lateral(i, previous, active, left)
                rc.squeeze[i] = rc.squeeze[i]+1 if abs(allowed-left) > 1e-8 else 0
                left = allowed
                if left != proposed:
                    reasons.add("lateral")
            s = c["s"]
            # 覆盖本步扫过的每个采样点，避免高速跳过窄弯。 Test all crossed samples.
            k = self.rows[self.index(s)][8]
            if self.classic:
                # 内线更短，横移有代价。 Shorter inside line, with a lateral movement cost.
                factor = (1-.09*abs(left-c["left"])) / max(.8, min(1.2, 1-left*k))
                span = [j % len(self.rows) for j in range(math.floor(s/self.ds), math.ceil((s+v*DT*factor)/self.ds)+1)]
                bound = min(self.rows[j][7] for j in span)-MARGIN
                limit = self.speed_limit(i,span)
                if abs(left) > bound or v > limit + .01:
                    v = min(v*.73, limit*.86)
                    c["slides"] += 1
                distance = v*DT*factor
            else:
                span = range(math.floor(s/self.ds),math.ceil((s+distance)/self.ds)+1)
                edges = (self.walls if left>0 else self.right_walls) if self.sporting else self.bounds
                bound = min(edges[j%len(self.rows)] for j in span)
                if slide or abs(left)>bound:
                    c["slides"] += 1
            end_left = max(-bound, min(left, bound))
            if end_left != left:
                reasons.add("edge")
            if self.sporting:
                if end_left != left:
                    reasons.add("wall")
                    if rc:
                        rc.contact(i,None,c["s"],"wall")
                    # 护栏吸收法向动量并产生切向摩擦。 Inelastic normal impact with tangential wall friction.
                    normal=abs(c["lateral_v"])
                    if self.combined:
                        # 撞墙抹去横移速度，但轮胎仍需恢复。 A wall impulse cancels side speed, not tyre recovery.
                        c["slip"]=max(c["slip"],min(1.,normal/4.))
                    trace["impact_mps"]=round(normal,3)
                    c["aero_damage"]=min(1.,c["aero_damage"]+(max(0.,normal-3.)/35.)**2)
                    v = max(0.,math.sqrt(max(0.,v*v-normal**2))-.4*normal)
                    c["lateral_v"]=0.
                    if self.axles:
                        dynamics.reset_turn(c)
                    if self.suspended:
                        self.suspensions[i].reset(c)
                if rc:
                    v,end_left,distance = rc.resolve(i,active[:pos],v,end_left,distance,traces)
                if abs(end_left)-.94>self.rows[self.index(s+distance)][7]:
                    reasons.add("track_limits")
            elif rc:
                if end_left != left and rc.lateral(i, previous, active, end_left) != end_left:
                    # 收窄处不得将车挤进相邻车辆。 Wait for space at a narrowing.
                    end_left, distance, v = c["left"], 0., 0.
                room, impact = rc.travel(i, previous, active[:pos], self.cars, end_left, distance,
                                         yellow or rc.yellow, DT)
                blocked = room < distance or room <= 2*DT
                if room < distance:
                    reasons.add("impact" if impact else "traffic")
                    if not self.classic:
                        left = end_left = c["left"]+(end_left-c["left"])*room/distance
                        c["lateral_v"] *= room/distance
                    distance = room
                    v = room/(DT*factor) if self.classic else min(v,room/DT)
            if self.machines and not self.multi:
                c["wear"] = min(.12, c["wear"]+distance*self.machines[i].scrub*(1+abs(k)*v*v/18)*.000003)
            count = self._crossings(c, distance, left)
            # 持续顶墙时不能靠毫米级路宽变化挤过门。 Reject wall riding across a widening gate.
            if (not self.sporting and not self.classic and count and count>c["passed"] and abs(left)>bound
                    and abs(c["left"])>=bound-.01 and abs(offset)>bound):
                count = None
            # 路肩拓宽时也禁止靠持续越界指令过门。 No wall riding through a widening kerb.
            if (self.physics=="grip-3" and count and count>c["passed"] and
                    abs(offset)>self.gate_limit(self.checkpoints[c["passed"]]) and
                    abs(c["left"])>=self.rows[self.index(s)][7]-MARGIN and offset*c["left"]>0):
                count = None
            if count is None:
                reasons.add("gate")
                c["misses"] += 1
                c["v"] = 0.
                if not self.classic:
                    dynamics.settle(c,previous[i],0.,k,DT)
                if rc and not self.sporting:
                    rc.update(i, c, previous, False, False, True)
                continue
            c["passed"] = count
            c["left"] = end_left
            c["v"] = v
            if not self.classic:
                if end_left != left or (rc and not self.sporting and allowed != proposed):
                    c["lateral_v"] = 0.
                dynamics.settle(c,previous[i],distance,k,DT)
            if self.multi:
                self.drive_step(i, previous[i], distance, k, boost)
                if not self.sporting:
                    rc.update(i, c, previous, blocked, impact, False)
                continue
            c["s"] = min(self.length, s+distance)
            for g in self.gates:
                if s < g <= c["s"]:
                    when = round(self.turn*DT+(g-s)/(v*factor if self.classic else distance/DT), 6)
                    c["splits"].append(when)
                    if g == self.length and count == len(self.checkpoints) and len(c["splits"]) == 3:
                        c["finish"] = when
                        c["v"] = 0.
            if rc and not self.sporting:
                rc.update(i, c, previous, blocked, impact, False)
        if self.multi:
            self.complete_tick(previous, yellow)
        if rc and self.sporting:
            rc.review(traces)
        if rc and not self.sporting and rc.yellow and not yellow:
            for i,c in enumerate(self.cars):
                if c["v"] > VSC_SPEED:
                    traces[i]["reasons"].add("vsc")
                c["v"] = min(c["v"], VSC_SPEED)
        if not self.classic:
            for i,c in enumerate(self.cars):
                if not c["v"]:
                    c["lateral_v"] = 0.
                    if self.suspended:
                        dynamics.reset_turn(c)
                        self.suspensions[i].reset(c)
                if rc and not self.sporting and rc.yellow:
                    c.update(straight=False,attack_ticks=0,overtake=False)
        self.turn += 1
        self.done = self.turn >= getattr(self,"max_ticks",3000) or not any(map(running, self.cars))
        # 跳过中间回放快照，超时结算仍取完整状态。 Only thin tick output, never the result.
        skip = self.multi and not self.done and (not self.sample_stride or self.turn%self.sample_stride)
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
                and c["s"] == self.length and len(c["splits"]) == 3):
            return self.length+301-adjusted_time(c)
        return self.checkpoints[c["passed"]-1]["s"] if c["passed"] else 0

    def result(self):
        score = [self._score(c) for c in self.cars]
        stats = dict(track=self.track["id"], cars=self.frame()["cars"])
        if self.control and self.control.penalties is not None:
            stats["penalties"] = [dict(event) for event in self.control.penalties]
            for car in stats["cars"]:
                car["adjusted_time"] = adjusted_time(car)
        return dict(score=score, turns=self.turn, stats=stats)
