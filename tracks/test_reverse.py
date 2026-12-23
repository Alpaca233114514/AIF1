"""Grip-20 reverse drive, wall recovery and timing boundaries."""
import json
from unittest import TestCase

from arena.recording import Recorder
from direct import DirectQ, DirectRace
from drivers.free import Driver
from game import GRIP19, VEHICLE_6
from test_defense import race
from test_grip20 import straight
from verify import verify


def run(g, line, ticks=1):
    for _ in range(ticks):
        frame = g.step({0:g.decode(0,line)})
    return frame


class ReverseTests(TestCase):
    def test_shift_brake_and_drive(self):
        g = straight(18.)
        c = g.cars[0]
        run(g,"R 1 0 0 0")
        self.assertGreater(c["gear"],0)
        self.assertLess(c["v"],18.)
        run(g,"D -1 0 0 0",15)
        self.assertEqual(c["gear"],1)
        start = c["s"]
        run(g,"R 1 0 0 0",20)
        self.assertEqual(c["gear"],-1)
        self.assertLess(c["s"],start-3.)
        self.assertLess(max(c["wheel_speed"]),0.)
        self.assertLessEqual(c["v"],4.01)
        self.assertFalse(c["deployment_kw"])
        run(g,"D 1 0 0 0")
        self.assertEqual(c["gear"],-1)
        run(g,"D 1 0 0 0",20)
        self.assertGreater(c["gear"],0)
        self.assertGreater(c["s"],start)
        self.assertEqual(c["misses"],0)

    def test_contract(self):
        g = race()
        self.assertTrue(g.observe(0)["reverse"])
        for line in ("R 1 0 1 0","R 1 0 0 2","R nan 0 0 0","R 1 .7 0 0"):
            with self.assertRaises(ValueError):
                g.decode(0,line)
        for opts in (dict(physics=GRIP19),dict(vehicle_model=VEHICLE_6)):
            old = DirectRace(2,0,mode="short",**opts)
            self.assertNotIn("reverse",old.observe(0))
            with self.assertRaises(ValueError):
                old.decode(0,"R 1 0 0 0")
        q = DirectQ(2,0,stage="Q",track="monza")
        self.assertEqual(q.decode(0,"R .5 0 0 0 1")["q"],1)
        g.pits[0]["phase"] = "COMMITTED"
        g.engine.grid.prepare(g,0,g.cars[0],g.decode(0,"R 1 0 0 0"),0,0,0)
        self.assertNotEqual(g.engine.grid.inputs[0].gear,-1)

    def test_timing(self):
        for split in (False,True):
            g = race()
            c = g.cars[0]
            at = g.gates[0] if split else g.checkpoints[0]["s"]
            c.update(s=at+.4,passed=sum(x["s"]<=at for x in g.checkpoints),
                     splits=[1.] if split else [])
            g.cars[1].update(s=at+200.)
            run(g,"R 1 0 0 0",20)
            self.assertAlmostEqual(c["s"],at)
            self.assertLess(c["v"],.1)
            run(g,"D 1 0 0 0",10)
            self.assertGreater(c["s"],at)
            self.assertEqual(len(c["splits"]),int(split))
            self.assertEqual(c["misses"],0)

    def test_wall_recovery(self):
        for yaw in (.45,.85,1.25,1.57,1.9,-.45,-1.25,-1.57):
            with self.subTest(yaw=yaw):
                g = race()
                c = g.cars[0]
                c.update(s=150.,yaw=yaw,left=(1 if yaw>0 else -1)*(g.walls[g.index(150.)]-1.))
                g.cars[1].update(s=800.)
                driver = Driver(g.observe(0))
                hit = backing = False
                for _ in range(120):
                    if g.done:
                        break
                    f = run(g,driver.command(g.observe(0)))
                    hit |= "wall" in f["telemetry"][0]["reasons"]
                    backing |= c["gear"]==-1
                self.assertTrue(hit and backing)
                self.assertGreater(c["s"],170.)
                self.assertGreater(c["v"],10.)
                self.assertLess(abs(c["left"]),g.half_width(c["s"]))
                self.assertEqual(c["misses"],0)

    def test_drive_into_wall_then_rejoin(self):
        from grip20.weather import WeatherRace
        from itertools import product
        for wet,yaw in product((False,True),(.45,-.45,.85,1.25,1.57,1.9,-1.25,-1.57)):
            with self.subTest(wet=wet,yaw=yaw):
                g = WeatherRace(2,0,track="monza",mode="short",weather="rain",weather_seed=10) if wet else race()
                c = g.cars[0]
                c.update(s=150.,yaw=yaw,left=(1 if yaw>0 else -1)*(g.walls[g.index(150.)]-3.5))
                g.cars[1].update(s=800.)
                driver = Driver(g.observe(0))
                hit = backing = False
                for tick in range(355 if wet else 165):
                    if g.done:
                        break
                    approach = "D .95 0 0 6" if wet and not tick else "D .95 0 0 0"
                    f = run(g,driver.command(g.observe(0)) if hit else approach)
                    if hit and c["s"]>210. and c["v"]>10. and abs(c["left"])<1.:
                        break
                    hit |= "wall" in f["telemetry"][0]["reasons"]
                    backing |= c["gear"]==-1
                self.assertTrue(hit)
                if abs(yaw)>.5:
                    self.assertTrue(backing)
                self.assertGreater(c["s"],200.)
                self.assertGreater(c["v"],10.)
                self.assertLess(abs(c["left"]),g.half_width(c["s"]))
                self.assertEqual(c["misses"],0)

    def test_no_stationary_exemption(self):
        g = race()
        g.cars[0].update(s=150.,left=g.walls[g.index(150.)]-1.,yaw=1.25)
        g.cars[1].update(s=800.)
        run(g,"R -1 0 0 0")
        self.assertGreater(g.control.recovery_until[0],0)
        until = g.control.recovery_until[0]
        for tick in range(105):
            if g.done:
                break
            run(g,"D -1 0 0 0" if tick%2 else "R -1 0 0 0")
        self.assertEqual(g.control.recovery_until[0],until)
        self.assertEqual(g.cars[0]["reason"],"stopped")

    def test_wait_for_traffic(self):
        g = race()
        g.cars[0].update(s=150.,left=8.,yaw=1.)
        g.cars[1].update(s=130.,left=6.,v=35.)
        obs = g.observe(0)
        driver = Driver(obs)
        for _ in range(8):
            self.assertTrue(driver.command(obs).startswith("D "))
        obs["cars"][1]["s"] = 230.
        self.assertTrue(driver.command(obs).startswith("R "))

    def test_replay(self):
        g = DirectRace(1,0,mode="short")
        log = Recorder(g,["A"],actions_only=True)
        g.sample_stride = log.stride
        while not g.done and g.turn<250:
            line = "D 1 0 0 0" if g.turn<15 else "R .8 .1 0 0" if g.turn<45 else "D -1 0 0 0"
            f = run(g,line)
            log.append(f,g.turn,g.done)
        self.assertTrue(g.done)
        log.doc["result"] = g.result()
        doc = json.loads(json.dumps(log.doc,allow_nan=False))
        self.assertEqual(verify(doc),g.turn)
        doc["actions"][20][0]["reverse"] = 2
        with self.assertRaises(ValueError):
            verify(doc)
