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

    def test_sync_under_power_and_braking(self):
        for gear,speed,direction in [(1,30.,-1),(2,21.,1)]:
            car = Game(1,0).cars[0]
            car.update(v=speed,gear=gear)
            gearbox.publish(car)
            rpm,drive = [car["rpm"]],[]
            for _ in range(7):
                drive.append(gearbox.advance(car,speed,25,braking=direction>0)[1])
                gearbox.publish(car)
                rpm.append(car["rpm"])
            self.assertEqual(car["gear"],gear-direction)
            self.assertTrue(all((b-a)*direction>0 for a,b in zip(rpm,rpm[1:])))
            self.assertEqual(car["shift_ms"],0)
            self.assertLess(min(drive),.25)
            self.assertGreater(min(drive[0],drive[-1]),.85)
        car = Game(1,0).cars[0]
        gearbox.advance(car,30.,25,braking=True)
        self.assertEqual(car["gear"],1)

    def test_braking_keeps_gear_until_lower_rev_band(self):
        car = Game(1,0).cars[0]
        car.update(gear=4,v=38.)
        gearbox.advance(car,38.,25,braking=True)
        self.assertEqual(car["gear"],4)
        gearbox.advance(car,36.,25,braking=True)
        self.assertEqual(car["gear"],3)
        self.assertEqual(car["shift_ms"],150)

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
        self.assertEqual(GrandPrix(1,0,physics="grip-15").rules,"spec-gp-7")
        self.assertEqual(GrandPrix(1,0,physics="grip-16").rules,"spec-gp-8")
        self.assertEqual(GrandPrix(1,0,physics="grip-17").rules,"spec-gp-9")
        self.assertEqual(GrandPrix(1,0,physics="grip-18").rules,"spec-gp-10")
        self.assertEqual(race.rules,"spec-gp-11")
        self.assertTrue(race.current_pits)
        self.assertEqual(race.observe(0)["car"]["gear"],1)
