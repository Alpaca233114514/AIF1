"""The collision mask also removes both cars' influence on each other's airflow."""
import unittest
from blue_pairs import VERSION
from game import IDS
from grip20.weather import WeatherRace
from workshop import PRESETS
from test_blue_pairs import drive, position


def measurements(version, lapped=True, third=False, gap=15.):
    n = 3 if third else 2
    g = WeatherRace(n, IDS.index("silverstone"), [PRESETS[0]]*n,
                    track="silverstone", mode="gp", physics="grip-20",
                    weather="dry", weather_seed=0, review_version=None if version else 1,blue_collision=version)
    line = g.length if lapped else 0.
    position(g, 0, 1285.+gap, 40.)
    position(g, 1, 1285.+line, 50.)
    if third:
        position(g, 2, 1320.+line, 42.)
    drive(g, n)
    a = g.engine.grid.inputs[1]
    return a.draft, a.dirty_l, a.dirty_r, a.dirty_rear


class PairAirTests(unittest.TestCase):
    def test_preserve_same_lap_air(self):
        stock = measurements(None)
        self.assertTrue(all(x>0. for x in stock))
        self.assertEqual(measurements(VERSION, False), stock)

    def test_remove_only_selected_wake(self):
        self.assertEqual(measurements(VERSION), (0.,0.,0.,0.))
        unaffected = measurements(None, False, gap=35.)
        self.assertTrue(all(x>0. for x in unaffected))
        self.assertEqual(measurements(VERSION, third=True), unaffected)

    def test_no_relief_for_leading_car(self):
        for version in (None, VERSION):
            g = WeatherRace(2,0,[PRESETS[0]]*2,track="silverstone",mode="short",
                            weather="dry",weather_seed=0,review_version=None if version else 1,blue_collision=version)
            position(g,0,1300.,40.)
            position(g,1,1290.+g.length,50.)
            drive(g)
            self.assertEqual(g.engine.grid.inputs[0].relief > 0., version is None)


if __name__ == "__main__":
    unittest.main()
