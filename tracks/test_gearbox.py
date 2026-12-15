import unittest

import gearbox
from game import Game
from grand_prix import GrandPrix


class TransmissionTests(unittest.TestCase):
    def test_sequence_hysteresis_and_stop(self):
        car = dict(v=0.)
        gearbox.publish(car)
        for gear, threshold in enumerate(gearbox.SPEEDS[:-1], 2):
            cuts = [gearbox.advance(car,threshold,25)[1] for _ in range(8)]
            self.assertEqual(cuts,[.30]*4+[1.]*4)
            for speed in (threshold-.5,threshold+.5)*8:
                gearbox.advance(car,speed,25)
                self.assertEqual(car["gear"],gear)
        for gear in range(7,0,-1):
            for _ in range(8):
                gearbox.advance(car,.90*gearbox.SPEEDS[gear-1],25)
            self.assertEqual(car["gear"],gear)
        car.update(gear=4,shift_ms=50,hold_ms=150)
        gearbox.publish(car)
        self.assertEqual((car["gear"],car["rpm"],car["shift_ms"],car["hold_ms"]),(1,3800,0,0))

    def test_shift_reduces_acceleration_and_motor_draw(self):
        def accelerate(gear):
            g = Game(1,0)
            g.cars[0].update(v=60.,gear=gear)
            frame = g.step({0:dict(v=96.,boost=True)})
            self.assertEqual(g.observe(0)["car"]["gear"],5)
            self.assertEqual(frame["telemetry"][0]["rpm"],g.cars[0]["rpm"])
            return g.cars[0],frame["telemetry"][0]
        shifting,trace = accelerate(4)
        engaged,_ = accelerate(5)
        self.assertTrue(trace["shift"])
        self.assertLess(shifting["v"],engaged["v"])
        self.assertGreater(shifting["energy_kj"],engaged["energy_kj"])

    def test_rolling_start(self):
        game = Game(1,0)
        game.cars[0]["v"] = 70.
        frame = game.step({0:dict(v=70.)})
        self.assertEqual(frame["cars"][0]["gear"],6)
        self.assertNotIn("shift",frame["telemetry"][0])

    def test_gp_versions(self):
        old = GrandPrix(1,0,physics="grip-14")
        self.assertEqual(old.rules,"spec-gp-6")
        self.assertNotIn("gear",old.frame()["cars"][0])
        self.assertTrue(old.current_pits)
        race = GrandPrix(1,0)
        self.assertEqual(race.rules,"spec-gp-7")
        self.assertTrue(race.current_pits)
        self.assertEqual(race.observe(0)["car"]["gear"],1)
