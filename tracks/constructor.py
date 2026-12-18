"""AIF1 S1 experimental engineering rules. SI unless labelled otherwise."""
from math import radians, sin, sqrt
from pathlib import Path
import json
from steering import FRONT, Geometry, WHEELBASE
from suspension import CG
from dynamics import battery_draw

BUILD_BUDGET = 100_000_000
AERO_TRIAL = "wing-inlet-1"

# 名称、单位、下限、上限、步长、基准、免费调校。 Label, unit, range, step, default, setup.
FIELDS = {
    "front_wing": {
        "width": ("翼展", "m", 1.5, 2, .01, 1.8, False),
        "chord": ("翼弦长度", "m", .20, .36, .01, .28, False),
        "angle": ("攻角", "°", 0, 35, 1, 18, True)},
    "rear_wing": {
        "width": ("翼展", "m", .8, 1.2, .01, 1, False),
        "chord": ("翼弦长度", "m", .26, .48, .01, .36, False),
        "angle": ("攻角", "°", 0, 40, 1, 24, True)},
    "floor": {
        "load_pct": ("底板负荷", "%", 85, 115, 1, 100, True),
        "cp_offset_mm": ("底板气动中心偏移", "mm", -200, 200, 5, 0, True),
        "channel_depth": ("通道深度", "m", .04, .12, .001, .08, False),
        "diffuser_angle": ("扩散器角度", "°", 4, 16, 1, 10, False)},
    "suspension": {
        "stiffness": ("弹簧刚度", "N/mm", 35, 95, 1, 65, True),
        "ride_height": ("离地间隙", "m", .03, .075, .001, .04, True),
        "front_weight": ("前轴静态配重", "%", 44, 52, .5, 48, True),
        "cg_offset_mm": ("重心高度微调", "mm", -40, 40, 1, 0, True),
        "damping": ("阻尼比", "", .3, .9, .01, .6, True)},
    "power_unit": {
        "power_kw": ("峰值功率", "kW", 600, 800, 5, 750, False),
        "boost_kw": ("增压电机", "kW", 60, 160, 5, 100, False),
        "deploy": ("增压释放", "%", 30, 100, 1, 80, True)},
    "cooling": {
        "intake_area": ("进气面积", "m²", .06, .18, .001, .12, False),
        "core_depth": ("散热芯厚度", "m", .03, .09, .001, .055, False)}
}
REQUIRED = {"front_wing": ("width", "angle"), "rear_wing": ("width", "angle"),
            "floor": ("channel_depth",), "suspension": ("stiffness", "ride_height"),
            "power_unit": ("power_kw",), "cooling": ("intake_area",)}


def normalize(raw):
    if not isinstance(raw, dict) or set(raw) != {*FIELDS, "car_name"}:
        raise ValueError("只允许 car_name 和六个部件，请检查缺失或额外字段")
    name = raw["car_name"]
    if not isinstance(name, str) or not name.strip() or len(name) > 32 or not name.isprintable():
        raise ValueError("车名需要 1 至 32 个可打印字符")
    design = {"car_name": name.strip()}
    for part, fields in FIELDS.items():
        section = raw[part]
        if not isinstance(section, dict) or section.keys()-fields.keys() or set(REQUIRED[part])-section.keys():
            raise ValueError(f"{part} 字段不匹配")
        design[part] = {}
        for key, (_, unit, low, high, step, base, _) in fields.items():
            v = section.get(key, base)
            if (type(v) not in (float, int) or not low <= v <= high
                    or abs(v/step-round(v/step)) > 1e-7):
                raise ValueError(f"{part}.{key} 允许 {low}–{high} {unit}，步长 {step}")
            design[part][key] = round(round(v/step)*step, 6)
    return design


def load_grid(paths, n):
    if not paths:
        return None
    if len(paths) != n:
        raise ValueError("每个座位需要一份 --car JSON")
    return [normalize(json.loads(Path(p).read_text("utf-8-sig"))) for p in paths]


def wing(w):
    area = w["width"] * w["chord"]
    pitch = sin(radians(w["angle"]))
    return area, .8*area*(.32+4.6*pitch), area*(.08+5*pitch**2)


class Machine:
    def __init__(self, raw, legacy=False, *, adjustable=True, balanced=True, strategy=True, aero_model=None):
        self.legacy = legacy
        d = self.design = normalize(raw)
        front, fl, fd = wing(d["front_wing"])
        rear, rl, rd = wing(d["rear_wing"])
        floor, s, p, c = (d[k] for k in ("floor", "suspension", "power_unit", "cooling"))
        self.adjustable = adjustable and not legacy
        self.geometry = Geometry(s["front_weight"]/100)
        self.cg_height = CG+s["ride_height"]-.04+s["cg_offset_mm"]/1000
        self.floor_shift = floor["cp_offset_mm"]/(1000*WHEELBASE)
        loading = floor["load_pct"]/100
        if not self.adjustable:
            # 旧版回放严格比对设计头。 Preserve the original replay header shape.
            for part,key in (("suspension","front_weight"),("suspension","cg_offset_mm"),
                             ("floor","cp_offset_mm"),("floor","load_pct")):
                if d[part].pop(key) != FIELDS[part][key][5]:
                    raise ValueError("旧版物理不支持重心和气动中心调校")
        depth, ramp = floor["channel_depth"]/.08, floor["diffuser_angle"]/10
        duct, core = c["intake_area"]/.12, c["core_depth"]/.055
        self.power = p["power_kw"]
        self.motor = p["boost_kw"]
        # Rated power uses a 100 kW reference motor. A smaller motor cannot buy engine output.
        self.engine_kw = self.power-(100 if balanced and self.adjustable else self.motor)
        self.deploy = p["deploy"]/100
        normal = self.motor*self.deploy
        self.draw = battery_draw(normal) if self.adjustable else normal
        if balanced and self.adjustable:
            self.draw = self.motor/100*battery_draw(self.deploy*100)
        self.mass = max(800., 762 + 12*(front+rear) + 6*depth + .065*(self.power-600)
                        + .05*self.motor + 14*duct*core)
        self.width = max(1.881, d["front_wing"]["width"])
        self.length = 5.394
        self.drag = .76+fd+rd+.135*duct+.04*core+.055*depth*ramp*loading**2
        if aero_model is not None:
            if aero_model != AERO_TRIAL or not self.adjustable:
                raise ValueError("unsupported constructor aero model")
            # 进气口与底板共用截面，按设计步长向下取整。 Round down to a legal inlet step.
            depth_mm = round(floor["channel_depth"]*1000)
            max_inlet = (560-3*depth_mm)//2
            if round(c["intake_area"]*1000) > max_inlet:
                raise ValueError(f'{d["car_name"]} 底板深 {depth_mm} mm 时 cooling.intake_area 上限为 {max_inlet/1000:.3f} m²')
            self.drag += .54*(front+rear-1.05)

        if balanced and self.adjustable:
            self.drag += (.35*depth*ramp*(loading**2-1)
                          + .12*max(0.,core-1)**2)
        self.cool = .019*duct**.85*core**.55
        # 前后轴负载不均会限制可用抓地。 Axle imbalance limits usable aero grip.
        self.aero_bias = fl-.51*(fl+rl)
        self.balance = abs(self.aero_bias)
        self.wings = fl+rl-1.3*self.balance
        self.floor = 1.8*depth*(.45+.55*ramp)*loading
        self.sensitivity = depth*ramp
        self.gap = s["ride_height"]*1000
        self.bump_loss = 0.
        if balanced and self.adjustable:
            # A lower centre of gravity leaves less bump travel before the floor stalls.
            self.bump_loss = 6.*(min(0,s["cg_offset_mm"])/40)**2
        self.spring = (s["stiffness"]-65)/30
        self.damper = (s["damping"]-.6)/.3
        self.scrub = 1+.28*abs(self.spring)+.22*abs(self.damper)+.6*self.balance+.15*(self.mass-800)/20
        self.strategy = strategy and balanced and self.adjustable
        if self.strategy:
            # 剩余翼尖涡损失按升力与翼展估算。 Residual tip losses scale with squared lift per span.
            self.drag += .08*((fl/d["front_wing"]["width"])**2+(rl/d["rear_wing"]["width"])**2)
        self.costs = dict(front_wing=3+8*front, rear_wing=3+10*rear,
                          floor=4+5*depth**2+2*ramp**2+12*max(0,depth*ramp-1.2)**2, suspension=5,
                          power_unit=12+12*((self.power-600)/200)**2+5*(self.motor/160)**2
                                     +10*(max(0,self.power-750)/50)**2,
                          cooling=2+3*duct*core)
        if balanced and self.adjustable:
            self.costs["floor"] += 26*max(0.,depth-1)**2
            self.costs["power_unit"] += 5*(max(0.,self.power-750)/50)**2
        self.costs = {k: round(v*1_000_000) for k,v in self.costs.items()}
        self.cost = 15_000_000 + sum(self.costs.values())
        if aero_model is not None and self.cost > BUILD_BUDGET:
            raise ValueError(f'{d["car_name"]} 造价 {self.cost} 超出预算 {BUILD_BUDGET}')

    def aero(self, bump, v=200/3.6):
        movement = bump*(6+self.bump_loss-2*self.spring-1.5*self.damper)
        if self.legacy:
            loss = (abs(self.gap-37)+movement)*self.sensitivity/45
        else:
            # 负载压缩悬挂，太低会触底。 Aero compression can choke the floor.
            compression = .6*v*v*(self.wings+self.floor)/(780+360*self.spring)
            clearance = self.gap-compression-movement
            optimum = 24+5*self.sensitivity
            loss = (clearance-optimum)*self.sensitivity/(13 if clearance < optimum else 24)
        return self.wings+self.floor/(1+loss**2)

    def front_load(self, down, q):
        # 气动作用点固定在车身坐标内，移动配重不会移动翼面。
        # Offset only the floor moment, independently of the mass distribution.
        floor_load = down-q*self.wings
        return max(0., min(down, FRONT*down+q*self.aero_bias-self.floor_shift*floor_load))

    def grip(self, bump):
        return 2.08*(1-.035*self.spring**2-.025*self.damper**2
                     -.09*bump*(1+.65*self.spring+.3*self.damper)-.035*self.balance)

    def limit(self, curvature, bump=0, *, axles=False):
        grip = self.grip(bump)
        # mv²/R ≤ μ(mg + 下压力)。 Solve for maximum steady speed.
        k = abs(curvature)-grip*.6*self.aero(bump)/self.mass
        if not self.legacy:
            # 在实际弯速下求解离地间隙与抓地力。 Solve for grip at corner speed.
            lo, hi = 0., 96.
            if abs(curvature)*hi*hi <= grip*9.81:
                return hi
            for _ in range(15):
                v = (lo+hi)/2
                area = self.aero(bump,v)
                if axles:
                    if self.floor_shift or self.geometry.front != FRONT:
                        front = self.front_load(area,1.)
                        share = self.geometry.front
                        area = min(front/share,(area-front)/(1-share))
                    else:
                        area = max(0.,min(area+self.aero_bias/FRONT, area-self.aero_bias/(1-FRONT)))
                if v*v*abs(curvature) <= grip*(9.81+.6*v*v*area/self.mass):
                    lo = v
                else:
                    hi = v
            return lo
        return min(96., sqrt(grip*9.81/max(.0001, k)))

    def forces(self, v, bump=0):
        q = .6*v*v
        return q*self.drag, q*self.aero(bump, v)

    def drive(self, v, temp, energy, boost, draft=False):
        electric = min(self.motor*self.deploy, energy*10) if boost else 0
        derate = min(.45, max(0., (temp-108)*.018))
        kw = (self.engine_kw+electric)*(1-derate)
        drag, load = self.forces(v)
        force = min(kw*1000/max(35,v), (.89+kw/1800+electric/1000)*(self.mass*9.81+.42*load))
        return (force-drag*(.86 if draft else 1)-120)/self.mass, kw, electric, derate

    def heat(self, v, temp, kw, dt):
        return temp+dt*(2.45*(kw/650)**2-self.cool*(.4+v/95)*(temp-25))

    def step(self, c, target, boost, draft, grade, dt):
        v = c["v"]
        a, kw, electric, derate = self.drive(v, c["temperature"], c["energy_kj"], boost, draft)
        a -= 9.81*grade
        # 维持目标速度也要克服阻力。 Steady cruising still draws power.
        resistance = (self.forces(v)[0]*(.86 if draft else 1)+120)/self.mass+9.81*grade
        throttle = min(1., max(0., ((target-v)/dt+resistance)/max(.01,a+resistance)))
        c["energy_kj"] = max(0., c["energy_kj"]-electric*throttle*dt)
        c["boost"] = round(c["energy_kj"]/(self.motor*self.deploy*dt), 5)
        c["power_kw"] = kw*throttle
        c["temperature"] = self.heat(v, c["temperature"], c["power_kw"], dt)
        c["derate"] = derate
        return a

    def card(self):
        from bench import performance
        values = performance(self)
        drag, load = self.forces(200/3.6)
        scales = [(190,350),(100,160),(90,120),(150,350),(2.25,.85),(165,65)]
        scores = [max(0,min(100,round((x-lo)/(hi-lo)*100))) for x,(lo,hi) in zip(values,scales)]
        return dict(mass=round(self.mass,1), width=self.width, length=self.length, power=self.power,
                    cg_mm=round(1000*self.geometry.a), cg_height_mm=round(1000*self.cg_height),
                    cp_mm=round(1000*WHEELBASE*(1-self.front_load(load,.6*(200/3.6)**2)/load)),
                    drag=round(drag), downforce=round(load), cost=self.cost, costs=self.costs,
                    values=[round(x,2) for x in values], scores=scores)
