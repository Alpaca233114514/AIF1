"""Local nomination of a softer dry range. Keep the original S as the softest option."""
from surface import SurfaceRace
from tyres import COMPOUNDS, RACE_SPECS, SPECS, Tyres


class NominationRace(SurfaceRace):
    def __init__(self,*args,weather,**kwargs):
        if weather!="dry":
            raise ValueError("dry range only")
        super().__init__(*args,weather=weather,**kwargs)

    def make_tyre(self,kind):
        if self.weather=="dry" and kind in (2,3):
            # 相邻胎的中点，所有车使用同一份配方。 Same half-step range for the whole grid.
            specs = RACE_SPECS if self.balanced else SPECS
            spec = tuple((a+b)/2 for a,b in zip(specs[kind-1],specs[kind-2]))
            if self.strategy:
                tyre = super().make_tyre(kind)
                lower,upper = COMPOUNDS[tyre.compound-1:tyre.compound+1]
                tyre.peak,tyre.km,tyre.opt,tyre.tau = ((a+b)/2 for a,b in zip(lower,upper))
                tyre.refresh()
                return tyre
            return Tyres(kind,spec=spec)
        return super().make_tyre(kind)

    def header(self):
        return dict(super().header(),nomination="half-step-1")
