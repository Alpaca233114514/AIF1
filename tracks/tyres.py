"""Deterministic tyres. Order is FL, FR, RL, RR. Distances in metres."""
from math import sqrt

NAMES = ("SOFT", "MEDIUM", "HARD")
# 峰值摩擦、等效寿命、最佳胎温、升温时间。 Peak friction, life (km), optimum, warm-up (s).
SPECS = ((1.021, 113., 94., 7.), (1., 190., 98., 10.), (.995, 275., 102., 14.))


RACE_SPECS = ((1.04, 119., 94., 7.), SPECS[1], (.976, 275., 102., 14.))


# C1 至 C5 是模拟配方，按赛道负荷提名连续三档。 Nominate three adjacent dry compounds.
COMPOUNDS = ((.972, 325., 104., 15.), (.991, 260., 101., 12.),
             (1.009, 202., 98., 10.), (1.028, 151., 95., 8.), (1.042, 114., 92., 6.))
SOFTEST = {"silverstone":3, "barcelona":3, "suzuka":3, "spa":4,
           "shanghai":4, "miami":4, "monza":5, "monaco":5, "baku":5, "abudhabi":5, "bahrain":3, "nordschleife":3}


class Tyres:
    def __init__(self, compound, *, name=None, spec=None, balanced=False, range_top=None):
        self.compound = range_top-compound+1 if range_top else None
        if self.compound:
            spec = COMPOUNDS[self.compound-1]
        self.kind = compound
        self.name = name or NAMES[compound-1]
        self.peak, self.km, self.opt, self.tau = spec or (RACE_SPECS if balanced else SPECS)[compound-1]
        self.slick_peak = None
        self.distance = 0.
        self.life = [1.]*4
        self.overrun = [0.]*4
        self.skin = [75.]*4
        self.core = [72.]*4
        self.damage = [0.]*4
        self.grip = [0.]*4
        self.refresh()

    def refresh(self):
        for i, life in enumerate(self.life):
            delta = .62*self.skin[i]+.38*self.core[i]-self.opt
            heat = min(.19, .00013*delta**2)
            loss = .045*(1-life)+.45*max(0., .36-life)**1.65+.82*max(0., .15-life)
            # 残余沟深决定排水能力。 Worn grooves approach slick contact on the same wet road.
            peak = self.peak if self.slick_peak is None else self.slick_peak+(self.peak-self.slick_peak)*life
            if self.compound:
                # 磨耗末段逐步失速，耗尽时保留回站抓地。 Continuous decline into a worn carcass.
                loss = .065*(1-life)+.19*max(0.,1-life/.38)**2+min(.14,self.overrun[i]*.7)
                self.grip[i] = peak*max(.60, 1-heat-loss-self.damage[i])
                continue
            self.grip[i] = peak*max(.48, 1-heat-loss-self.damage[i]) if life>0 else .30
        self.brake = min(1.04, .33*sum(self.grip[:2])+.17*sum(self.grip[2:]))
        self.drive = min(1.04, sum(self.grip[2:])*.5)
        # 弯中外侧承重更多。 Outside tyres carry more load in corners.
        left = self.grip[0]+self.grip[2]
        right = self.grip[1]+self.grip[3]
        self.corner = (sqrt(.34*left+.16*right), sqrt(.16*left+.34*right))

    def update(self, ds, speed, accel, curve, slide, boost, scrub, scale, loads=None, *, forces=None, progressive=False):
        if forces is None:
            lateral = min(2., abs(curve)*speed*speed/25)
            brake = min(1.2, max(0., -accel/32))
            power = min(1.3, max(0., accel/11)+.15*boost)
            work = .52+.80*lateral+.42*brake+.25*power
        else:
            # 轮上力分开累计，撞击、坡度和风阻不产生刹车热。 Exclude impulses and road resistance.
            lateral = min(2., forces.lateral/25)
            brake = min(1.2, forces.braking/32)
            power = min(1.3, forces.drive/16)
        self.distance += ds
        total_load = sum(loads) if loads is not None else None
        patch_work = getattr(forces,"patch_work",None)
        thermal = getattr(forces,"thermal",None)
        disc_transfer = getattr(forces,"disc_transfer",None)
        base_heat = 35+min(1.,speed/22)*31
        slip_heat = min(.42,.08*ds) if progressive else 1.1
        for i in range(4):
            sliding = slide[i//2] if isinstance(slide,tuple) else slide
            if loads is not None:
                load = 4*loads[i]/total_load if total_load else 0.
            else:
                outside = (i%2 == 1) == (curve > 0)
                load = 1+(.32 if outside else -.32)*min(lateral,1.)
                load *= 1+(.24 if i<2 else -.24)*(brake-power*.62)
            if forces is None:
                stress = load*(work+.24*(brake if i<2 else power))
            else:
                # 后驱功只分给后轮，电机功率已包含在驱动力内。 Rear-drive work already includes deployment.
                stress = load*(.52+.80*lateral+(.66 if i<2 else .42)*brake+(.49*power if i>=2 else 0.))
            if disc_transfer is not None:
                # Two thermal masses, energies in J per 0.1 s. The rear
                # tread and carcass have larger effective areas. Conduction
                # transfers the same energy out of one and into the other.
                area = 1. if i<2 else 1.30
                skin_capacity, core_capacity = area*2050., area*6200.
                conduct = (self.skin[i]-self.core[i])*skin_capacity*.1*3./self.tau
                road = (self.skin[i]-35.)*(11.+.29*speed)*min(1.5,loads[i]/2000.)
                air = (self.skin[i]-24.)*(15.+.8*speed)
                lost = (air+road)*area*.1*.975
                rolling = 120.*ds*load*.25
                self.skin[i] += (.52*patch_work[i]-lost-conduct)/skin_capacity + thermal[0][i]
                self.core[i] += (rolling+disc_transfer[i]+conduct)/core_capacity
            else:
                # 滑磨生热取决于滑行距离，重载时接地面积增加，单位面积温升趋缓。
                # Slip heating scales with travel. A loaded contact patch spreads heat over more area.
                heat = stress-.38*max(0.,stress-1.15) if progressive else stress
                target = base_heat+35*(heat-.48)+.16*speed
                # Grip-20 integrates actual contact-patch dissipation in joules.
                # Keep heat and abrasion on the wheel that generated the slip.
                friction = slip_heat*sliding*load if patch_work is None else min(3.,patch_work[i]/9000.)
                self.skin[i] += (target-self.skin[i])*.1/self.tau + friction
                if thermal is not None:
                    self.skin[i] += thermal[0][i]
                self.core[i] += (self.skin[i]-self.core[i])*.1/(2*self.tau)
            hot = max(0., self.skin[i]-self.opt-14)
            self.damage[i] = min(.10,self.damage[i]+hot*.000002*scale)
            # 按实际滑行距离累积额外磨损。 Extra wear scales with distance spent sliding.
            slide_distance = ds*sliding if isinstance(slide,tuple) else 32*sliding
            abrasion = slide_distance*load if patch_work is None else patch_work[i]/5000.
            wear = (ds*stress*(1+hot*.025)+abrasion)*scrub*scale
            if thermal is not None:
                wear *= 1+thermal[1][i]
            remaining = self.life[i]-wear/(1000*self.km)
            if self.compound and remaining<0:
                self.overrun[i] -= remaining
            self.life[i] = max(0., remaining)
        self.refresh()

    def state(self):
        return dict(compound=self.name, distance=round(self.distance,2),
                    life=[round(v,5) for v in self.life], temperature=[round(v,1) for v in self.skin],
                    core=[round(v,1) for v in self.core], damage=[round(v,5) for v in self.damage],
                    grip=[round(v,5) for v in self.grip])
