"""Archived fixed weather for 12-lap races (surface-1 and surface-2)."""
from random import Random

from direct import DirectRace
from game import GRIP19
from tyres import RACE_SPECS, SPECS, Tyres

LEGACY = "surface-1"
VERSION = "surface-2"


def draw(seed,version=VERSION):
    # 独立于排位抽签和车手顺序。 Independent of qualifying shuffle and roster.
    weather = "lasting" if Random(f"weather:{seed}").random()<.5 else "dry"
    return dict(version=version,weather=weather)


class SurfaceRace(DirectRace):
    pit_codes = DirectRace.pit_codes+("5","6")
    starting_tyres = (1,2,3,5,6)

    def __init__(self,*args,weather,surface_version=VERSION,physics=GRIP19,**kwargs):
        if weather not in ("dry","lasting") or kwargs.get("mode")!="short" or kwargs.get("legacy_six"):
            raise ValueError("invalid short race weather")
        if surface_version not in (LEGACY,VERSION):
            raise ValueError("unknown surface version")
        self.surface_version = surface_version
        self.weather = weather
        super().__init__(*args,physics=physics,**kwargs)
        for stock in self.stock:
            stock.extend([0,2,2])  # 4 保留取消。 Slot 4 is reserved for cancellation.
        self.rubber = [self.make_tyre(2) for _ in self.cars]

    def tyre_eligible(self,c):
        if self.surface_version==VERSION and self.weather=="lasting" and any(k in ("INTER","WET") for k in c["used"]):
            return True
        return super().tyre_eligible(c)

    def make_tyre(self,kind):
        # 峰值、寿命、最佳温度、升温时间。 Peak, life, optimum and warm-up.
        wet = self.weather=="lasting"
        if self.strategy and not wet and kind<=3:
            return super().make_tyre(kind)
        if kind==5:
            return Tyres(kind,name="INTER",spec=(.85 if wet else .91,210.,98.,10.))
        if kind==6:
            return Tyres(kind,name="WET",spec=(.92 if wet else .80,250.,96.,9.))
        peak,*params = (RACE_SPECS if self.balanced else SPECS)[kind-1]
        return Tyres(kind,spec=(peak*.76 if wet else peak,*params))

    def header(self):
        return dict(super().header(),surface=dict(version=self.surface_version,weather=self.weather))

    def conditions(self):
        wet = self.weather=="lasting"
        return dict(raining=wet,water=float(wet))

    def frame(self):
        return dict(super().frame(),surface=self.conditions())

    def _observe(self,i,*,include_preview):
        obs = super()._observe(i,include_preview=include_preview)
        obs["surface"] = self.conditions()
        obs["car"]["available_sets"].update(INTER=self.stock[i][4],WET=self.stock[i][5])
        return obs
