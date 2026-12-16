"""Local wet-race variant over the fixed ladder weather implementation."""
from surface import SurfaceRace


class TreadRace(SurfaceRace):
    def make_tyre(self,kind):
        tyre = super().make_tyre(kind)
        if self.weather=="lasting" and kind in (5,6):
            tyre.slick_peak = super().make_tyre(2).peak
            tyre.refresh()
        return tyre

    def header(self):
        return dict(super().header(),tread="grooves-1")
