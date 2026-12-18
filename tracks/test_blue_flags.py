import unittest

from grand_prix import GrandPrix
from qualifying import Qualifying


class BlueFlagTests(unittest.TestCase):
    def race(self, *, laps=1, gap=26., speed=44., traffic=False, **options):
        g = GrandPrix(3 if traffic else 2,0,track="monza",mode="short",**options)
        g.cars[0].update(s=100.,v=40.,left=0.)
        g.cars[1].update(s=100.-gap+laps*g.length,v=speed,left=0.,completed=laps,lap=1+laps)
        if traffic:
            g.cars[2].update(s=116.,v=40.,left=0.)
        return g

    def drive(self,g,end,*,offset=0.,front=40.,back=40.,approach=44.):
        while g.turn < end:
            orders = {0:dict(v=front,left=offset),1:dict(v=approach if g.turn<14 else back,left=0.)}
            if len(g.cars)==3:
                orders[2] = dict(v=40.,left=0.)
            g.step(orders)

    def test_closing_then_matching_speed_one_ticket(self):
        g = self.race()
        self.drive(g,45)
        self.assertEqual(g.cars[0]["blue_for"],1)
        self.assertEqual(g.control.penalties,[])
        self.assertEqual([r["decision"] for r in g.control.reviews],["warning"])
        self.drive(g,145)
        self.assertEqual([(p["seat"],p["reason"],p["seconds"]) for p in g.control.penalties],
                         [(0,"blue_flag",5)])
        self.assertEqual(g.cars[0]["penalty_s"],5)
        self.assertEqual([(r["other"],r["ticks"]) for r in g.control.reviews],[(1,30),(1,60)])

    def test_original_incident_and_clean_pass(self):
        for laps,offset in ((0,0),(1,0),(1,3)):
            g = self.race(laps=laps,gap=60.,speed=50.)
            while g.turn<85 and not g.control.penalties:
                g.step({0:dict(v=40.,left=offset if g.cars[0]["blue_for"] is not None else 0.),
                        1:dict(v=50.,left=0.)})
            self.assertEqual([(p["seat"],p["reason"],p["seconds"]) for p in g.control.penalties],
                             [] if offset else [(1,"rear_end",10)])
            self.assertEqual(g.turn,85 if offset else 55)

    def test_timing_line_does_not_change_relative_lap(self):
        for laps in (0,1):
            g = self.race(laps=laps)
            for c in g.cars:
                c.update(s=c["s"]+g.length-166.,passed=len(g.checkpoints),splits=[.1,.2])
            self.drive(g,19)
            self.assertEqual(g.cars[0]["completed"],1)
            self.assertEqual(g.cars[1]["completed"],laps)
            self.assertEqual(g.cars[0]["blue_for"],1 if laps else None)
            self.drive(g,100)
            self.assertEqual([p["reason"] for p in g.control.penalties],["blue_flag"] if laps else [])

    def test_penalty_does_not_excuse_later_rear_end(self):
        g = self.race()
        self.drive(g,75)
        self.drive(g,100,back=55.)
        self.assertEqual([(p["seat"],p["reason"]) for p in g.control.penalties],
                         [(0,"blue_flag"),(1,"rear_end")])

    def test_not_blocking(self):
        for opts in (dict(laps=0),dict(traffic=True),dict(legacy_blue=True),
                     dict(physics="grip-18"),dict(penalties=False)):
            with self.subTest(opts=opts):
                g = self.race(**opts)
                self.drive(g,100)
                self.assertFalse(g.control.penalties)
                self.assertFalse(any(r["reason"]=="blue_flag" for r in g.control.reviews))
        g = self.race(speed=40.)
        self.drive(g,100,approach=40.)
        self.assertFalse(g.control.reviews)
        g = self.race()
        self.drive(g,14)
        self.drive(g,100,front=44.,back=44.)
        self.assertFalse(g.control.reviews)

    def test_yield_after_warning(self):
        g = self.race()
        self.drive(g,45)
        self.drive(g,100,offset=3.,back=46.)
        self.assertFalse(g.control.penalties)
        self.assertIsNone(g.cars[0]["blue_for"])

    def test_unsafe_tick_breaks_evidence(self):
        for case in ("vsc","yellow","bend","damage","pit","ghost","contact","other","wear","narrow"):
            with self.subTest(case=case):
                g = self.race()
                self.drive(g,45)
                rc = g.control
                self.assertTrue(rc.blue.windows)
                traces = [dict(reasons=set()) for _ in g.cars]
                a,b = g.cars
                if case=="vsc": rc.vsc=True
                if case=="yellow": rc.zones[0]={}
                if case=="bend": g.straights[g.index(a["s"]+50)]=False
                if case=="damage": a["aero_damage"]=.1
                if case=="pit": g.pits[1]["phase"]="APPROACH"
                if case=="ghost": b["ghost"]=True
                if case=="contact": traces[0]["reasons"].add("contact")
                if case=="other": rc.previous[0]["blue_for"]=None
                if case=="wear": a["wear"]=.98
                if case=="narrow":
                    g.rows = [row[:] for row in g.rows]
                    g.rows[g.index(a["s"])][7]=4.
                rc.blue.review(rc,traces)
                self.assertFalse(rc.blue.windows)

    def test_replay_scope(self):
        self.assertEqual(self.race().header()["blue_review"],1)
        for g in (self.race(legacy_blue=True),self.race(physics="grip-18"),
                  self.race(penalties=False),Qualifying(2,0,track="monza",stage="Q")):
            self.assertNotIn("blue_review",g.header())
