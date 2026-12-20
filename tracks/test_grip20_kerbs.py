"""Station, timing and track-limit regressions on the public Grip-20 circuits."""
import math
from unittest import SkipTest, TestCase

from direct import DirectQ, DirectSprint
from game import RIGID, VEHICLE_3, VEHICLE_MODEL
from grip20 import native
from test_grip20 import straight
from workshop import PRESETS


def rolling(left, *, s=5550., speed=24., vehicle=VEHICLE_MODEL, qualifying=False, seats=1):
    factory = DirectQ if qualifying else DirectSprint
    if qualifying:
        seats = 2
    g = factory(seats,0,[PRESETS[0]]*seats,track="silverstone",physics=RIGID,
                vehicle_model=vehicle,**({"stage":"Q3"} if qualifying else {}))
    c = g.cars[0]
    c.update(s=s,left=left,v=speed,passed=sum(p["s"]<=s for p in g.checkpoints))
    if qualifying:
        c.update(lane="TRACK",lap_type="FLY",flying_us=0,ghost=False)
        g.pits[0]["phase"] = "RACING"
    return g


def coast(g):
    line = "D 0 0 0 0"+(" 1" if hasattr(g,"stage") else "")
    g.step({0:g.decode(0,line)})
    return g.engine.grid.outputs[0]


def position_error(a,b):
    p = [a.p[k]+.0125*(a.v[k]+b.v[k]) for k in (0,1)]
    return math.dist(p+[a.p[2]+.025*b.v[2]],b.p)


class KerbTests(TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            native.library()
        except native.CompilerUnavailable as exc:
            raise SkipTest(str(exc)) from exc

    def check_free_path(self,y):
        self.assertLess(y.impact,0.)
        self.assertFalse(y.outside)
        for a,b in zip(y.path3d,y.path3d[1:]):
            self.assertLess(position_error(a,b),1.e-9)
            self.assertTrue(0.<=b.s-a.s<=3.+1.e-10)

    def test_silverstone_recommendation_is_continuous(self):
        for epsilon in (.001,.00001):
            paths = []
            for left in (-6.84+epsilon,-6.84-epsilon):
                g = rolling(left)
                y = coast(g)
                self.check_free_path(y)
                self.assertTrue(y.kerb)
                self.assertEqual(g.cars[0]["limits_count"],0)
                paths.append([k.s for k in y.path3d])
            for a,b in zip(*paths):
                self.assertLess(abs(a-b),.25*epsilon)
        old = coast(rolling(-6.841,vehicle=VEHICLE_3))
        self.assertAlmostEqual(old.path3d[1].s-5550.,.599710902,places=6)
        self.assertGreater(position_error(*old.path3d[:2]),.1)

    def test_tight_inside_without_crossing_the_recommendation(self):
        g = rolling(6.59,s=1003.83,speed=15.)
        y = coast(g)
        self.check_free_path(y)
        self.assertFalse(y.off)
        a,b = y.path3d[:2]
        self.assertGreater(b.s-a.s,1.25*math.dist(a.p,b.p))

    def test_apex_gate_and_interpolated_split_use_the_same_distance(self):
        for left in (-6.839,-6.841):
            g = rolling(left,s=5562.05)
            c = g.cars[0]
            passed = c["passed"]
            apex = g.checkpoints[passed]["s"]
            self.assertEqual(apex,5565)
            g.gates = (g.gates[0],apex,g.length)
            start = c["s"]
            y = coast(g)
            self.check_free_path(y)
            self.assertEqual(c["passed"],passed+1)
            self.assertEqual(c["s"],y.path3d[-1].s)
            self.assertEqual(c["splits"],[round(.1*(apex-start)/(c["s"]-start),6)])
            coast(g)
            self.assertEqual((c["passed"],len(c["splits"]),c["misses"]),(passed+1,1,0))

    def test_partial_overlap_and_complete_departure(self):
        for qualifying in (False,True):
            for left,illegal in ((-7.4,False),(-7.89,False),(-8.05,True),(-8.8,True)):
                with self.subTest(qualifying=qualifying,left=left):
                    g = rolling(left,qualifying=qualifying)
                    y = coast(g)
                    c = g.cars[0]
                    self.assertTrue(y.off)
                    self.assertEqual(bool(y.outside),illegal)
                    self.assertEqual(c["limits_count"],int(illegal))
                    if not illegal:
                        self.check_free_path(y)
                    if qualifying:
                        self.assertEqual(c["invalid"],"track_limits" if illegal else None)
                    else:
                        self.assertEqual(c["penalty_s"],5 if illegal else 0)
                    if left==-8.8:
                        for a,b in zip(y.path3d,y.path3d[1:]):
                            self.assertLessEqual(b.s-a.s,.025*24.)

    def test_widening_white_line_uses_the_current_station(self):
        g = rolling(8.199745,s=5808.014087,speed=5.)
        c = g.cars[0]
        self.assertGreater(abs(c["left"])-c["width"]/2,g.rows[g.index(c["s"])][7])
        self.assertLess(abs(c["left"])-c["width"]/2,g.observe(0)["halfWidth"])
        y = coast(g)
        self.check_free_path(y)
        self.assertEqual(c["limits_count"],0)
        self.assertEqual(g.half_width(-1.),g.half_width(g.length-1.))

    def test_unrelated_contact_runs_the_same_kerb_trajectory(self):
        g = rolling(-6.841,seats=3)
        g.cars[1].update(s=46.,left=0.,v=30.)
        g.cars[2].update(s=38.,left=0.,v=72.)
        y = coast(g)
        self.assertGreater(g.engine.grid.hits,0)
        self.check_free_path(y)
        solo = coast(rolling(-6.841))
        for a,b in zip(y.path3d,solo.path3d):
            self.assertEqual((a.s,a.left,a.p[:]),(b.s,b.left,b.p[:]))

    def test_contact_only_departure_keeps_the_recovery_window(self):
        for side in (0.,1.9):
            g = straight(22.,n=2)
            g.cars[0].update(s=54.,left=8.88,lateral_v=side)
            g.cars[1].update(s=54.,left=6.90,lateral_v=4.)
            frame = g.step({i:g.decode(i,"D 0 0 0 0") for i in (0,1)})
            trace = frame["telemetry"][0]
            self.assertIn("contact",trace["reasons"])
            self.assertIn("track_limits",trace["reasons"])
            self.assertEqual(bool(trace.get("outside_free")),side>0.)
            self.assertEqual(g.cars[0]["limits_count"],int(side>0.))
            self.assertEqual(g.control.limit_ticks[0],g.turn+(0 if side else 10))
