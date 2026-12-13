import unittest

from drivers.vector import Vector
from game import Game, FIRST_SEASON
from grand_prix import GrandPrix
from workshop import PRESETS


class VectorTests(unittest.TestCase):
    def test_sprint(self):
        for track in FIRST_SEASON:
            with self.subTest(track=track):
                race = Game(1, 0, track=track)
                driver = Vector(race.observe(0))
                while not race.done:
                    a = driver.drive(race.observe(0))
                    race.step({0: race.decode(0, f"{a['v']} {a['left']} {a['boost']}")})
                car = race.cars[0]
                self.assertIsNotNone(car["finish"])
                self.assertEqual(car["misses"], 0)
                self.assertEqual(car["aero_damage"], 0)

    def test_caution_and_restart(self):
        race = Game(2, 0)
        driver = Vector(race.observe(1))
        a, b = race.cars
        a.update(s=3805., v=35., left=2.)
        b.update(s=3800., v=60., left=-2., race_flag="DOUBLE_YELLOW")
        order = driver.drive(race.observe(1))
        self.assertLess(order["v"], 35.)
        self.assertFalse(order["boost"])
        self.assertLessEqual(order["left"], 0.)
        b.update(race_flag="GREEN", vsc_reference=35., vsc_delta=-.25)
        self.assertLess(driver.drive(race.observe(1))["v"], 33.)
        b.update(vsc_reference=None, vsc_delta=None)
        a.update(finish=100.)
        self.assertGreater(driver.drive(race.observe(1))["v"], 60.)

    def test_short_race(self):
        race = GrandPrix(1, 0, [PRESETS[0]], mode="short")
        driver = Vector(race.observe(0))
        race.sample_stride = 0
        while not race.done:
            a = driver.drive(race.observe(0))
            race.step({0: race.decode(0, f"{a['v']} {a['left']} {a['boost']} {a['pit']}")})
        car = race.cars[0]
        self.assertEqual(car["completed"], race.laps)
        self.assertEqual(car["flag"], "CHEQUERED")
        self.assertEqual(car["used"], ["MEDIUM", "HARD"])
        self.assertEqual(car["stops"], 1)
        self.assertEqual(race.control.penalties, [])


if __name__ == "__main__":
    unittest.main()
