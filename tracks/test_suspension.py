from copy import deepcopy
from math import degrees
import unittest

from constructor import Machine
from game import Game
from load_probe import sample
from race import Live, keyboard, pedals
from verify import verify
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

    def test_trigger_force_and_stationary_release(self):
        for speed in (60,200,300):
            for gas in (0.,.01,.1,.25,.5,.75,.9,1.):
                live = Live([],["P1"],1,0)
                c = live.game.cars[0]
                c.update(s=3700.,v=speed/3.6,left=0.,passed=39)
                keys = dict(left=0.,right=0.,gas=gas,brake=0.,boost=False)
                trace = live.tick([keys])["frame"]["telemetry"][0]
                self.assertAlmostEqual(trace["throttle"],gas,delta=.001)
                self.assertEqual(trace["brake"],0.)
        live = Live([],["P1"],1,0)
        for brake in (True,False):
            keys = dict(left=False,right=False,gas=False,brake=brake,boost=False)
            frame = live.tick([keys])["frame"]
            self.assertEqual(frame["telemetry"][0]["throttle"],0.)
            self.assertEqual(frame["cars"][0]["v"],0.)

    def test_alternating_keys_have_no_integrated_bias(self):
        for period in range(1,7):
            state = (0.,0.,0.)
            total = 0.
            for i in range(20*period+2):
                active = i<20*period
                left = (i//period)%2==0
                keys = dict(left=active and left,right=active and not left,brake=False,gas=True)
                smooth,state = pedals(keys,state)
                total += smooth["left"]-smooth["right"]
            self.assertAlmostEqual(total,0.)

    def test_pedal_record_is_human_only(self):
        live = Live([],["P1"],1,0)
        live.tick([dict(left=.5,right=0.,gas=.5,brake=0.,boost=False)])
        doc = live.replay
        doc["result"] = dict(**live.game.result(),match_wall_exceeded=True,
                             wall_ms=35000,limits={"match_wall_ms":35000})
        self.assertEqual(verify(doc),1)
        with self.assertRaisesRegex(ValueError,"invalid pedal"):
            verify(dict(doc,human_seats=0))
        doc["frames"][1]["actions"][0]["pedal"] = 1.1
        with self.assertRaisesRegex(ValueError,"invalid pedal"):
            verify(doc)
