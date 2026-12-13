from copy import deepcopy
from math import degrees
import unittest

from constructor import Machine
from game import Game
from load_probe import sample
from race import keyboard
from steering import FRONT, WHEELBASE
from suspension import Suspension
from workshop import PRESETS


class SuspensionTests(unittest.TestCase):
    def test_equilibrium_and_mirror(self):
        def settle(ay):
            c = dict(aero_front=2100.,aero_rear=2200.,fy_front=ay*FRONT,fy_rear=ay*(1-FRONT))
            suspension = Suspension(c)
            suspension.drive = -18.
            for _ in range(100):
                suspension.step(c,.025,2.,[1.]*4,[0.]*4)
            suspension.publish(c)
            self.assertAlmostEqual(sum(c["wheel_load"]),800*9.81+4300,delta=.03)
            self.assertAlmostEqual(sum(c["wheel_load"][:2]),800*(9.81*FRONT+18*.29/WHEELBASE)+2100,delta=.02)
            return c["wheel_load"]
        left,right = settle(15.),settle(-15.)
        self.assertGreater(left[1],left[0])
        self.assertGreater(left[3],left[2])
        self.assertEqual(left,[right[1],right[0],right[3],right[2]])

    def test_one_wheel_step_and_decay(self):
        def response(damping):
            d = deepcopy(PRESETS[0])
            d["suspension"]["damping"] = damping
            c = dict(aero_front=0.,aero_rear=0.,fy_front=0.,fy_rear=0.)
            suspension = Suspension(c,Machine(d))
            suspension.step(c,.025,2.,[1.]*4,[.006,0.,0.,0.])
            suspension.publish(c)
            stroke = c["stroke_mm"]
            self.assertGreater(stroke[0],0.)
            self.assertEqual(stroke[1:],[0.]*3)
            self.assertGreater(c["wheel_load"][0],c["wheel_load"][1])
            for _ in range(50):
                suspension.step(c,.025,2.,[1.]*4,[0.]*4)
            suspension.publish(c)
            self.assertEqual(c["stroke_mm"],[0.]*4)
            return stroke[0]
        self.assertNotEqual(response(.3),response(.9))

    def test_trail_brake_and_exit(self):
        b0,b1 = [list(sample("brake",active))[1] for active in (False,True)]
        self.assertGreater(b1["front_pct"],b0["front_pct"]+10)
        self.assertGreater(b1["front_limit_kN"],b0["front_limit_kN"])
        self.assertLess(b1["rear_limit_kN"],b0["rear_limit_kN"])
        self.assertLess(abs(b1["yaw_deg_s"]),abs(b0["yaw_deg_s"]))
        e0,e1 = [list(sample("accelerate",active))[3] for active in (False,True)]
        self.assertLess(e1["front_pct"],e0["front_pct"]-5)
        self.assertGreater(e1["rear_limit_kN"],e0["rear_limit_kN"])
        self.assertGreater(e1["speed_kmh"],e0["speed_kmh"])
        self.assertGreater(abs(e1["steer_deg"]),abs(e0["steer_deg"]))

    def test_progressive_input_without_immediate_reversal(self):
        for speed in (100,200,300):
            angles = []
            for axis in (.05,.1,.25,.5,.75,1.):
                g = Game(1,0,track="shanghai")
                c = g.cars[0]
                c.update(s=3700.,v=speed/3.6,left=0.,passed=39)
                turns = []
                for _ in range(4):
                    g.step({0:keyboard(c,dict(gas=1,brake=0,left=axis,right=0,boost=False))})
                    turns.append(degrees(c["steer"]))
                self.assertGreater(min(turns[:2]),0.)
                self.assertGreater(min(turns),-.25*turns[0])
                angles.append(turns[0])
            self.assertTrue(all(a<b for a,b in zip(angles,angles[1:])))

    def test_snapshot_isolation_and_legacy(self):
        g = Game(1,0)
        start = g.frame()["cars"][0]
        g.observe(0)["car"]["wheel_load"][0] = -1
        self.assertEqual(start["wheel_load"],g.cars[0]["wheel_load"])
        g.step({0:dict(v=96.,left=0.)})
        self.assertNotEqual(start["wheel_load"],g.cars[0]["wheel_load"])
        old = Game(1,0,physics="grip-5")
        self.assertTrue(old.axles)
        self.assertNotIn("wheel_load",old.cars[0])
