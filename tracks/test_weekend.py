import unittest

from game import PHYSICS
from qualifying import Qualifying, rank_laps, stage_plan
from weekend import weekend, apply_drops


class TimingTests(unittest.TestCase):
    def test_deadline_and_deletion(self):
        g = Qualifying(2,0,track="spa",stage="Q")
        for c in g.cars:
            c["lane"] = "TRACK"
        g.close_lap(0,479999000)
        g.close_lap(1,480000000)
        self.assertEqual(g.cars[0]["lap_type"],"FLY")
        self.assertIsNone(g.cars[1]["flying_us"])
        g.close_lap(0,589999500)
        self.assertEqual(g.best,[110001,None])
        self.assertIsNone(g.cars[0]["flying_us"])
        g.close_lap(1,100000000)
        g.close_lap(1,210000499)
        g.invalidate(1,"abort")
        g.close_lap(1,315000000)
        self.assertEqual(g.best,[110001,110000])
        self.assertEqual(g.lap_log[1][-1]["deleted"],"abort")
        self.assertEqual(g.cars[1]["attempts_left"],0)

    def test_interpolation(self):
        g = Qualifying(2,0,track="monza",stage="Q")
        g.turn = 2000
        g.crossings = []
        for i,c in enumerate(g.cars):
            c.update(lane="TRACK",s=g.length-5+.3*i,passed=len(g.checkpoints),splits=[50,60])
            g.close_lap(i,100000000)
            g.advance(i,10.)
        for when,i in g.crossings:
            g.close_lap(i,round(when*1000000))
        self.assertEqual(g.best,[100050,100047])
        self.assertEqual(g.order,[1,0])

    def test_ties(self):
        def lap(end):
            return [dict(ms=87000,end_us=end,deleted=None)]
        order,_ = rank_laps([lap(5),lap(4),lap(4),[],[]],[4,3,2,1,0])
        self.assertEqual(order,[1,2,0,4,3])

    def test_queue_and_intent(self):
        g = Qualifying(2,0,track="spa",stage="Q")
        wait = g.decode(0,"0 0 0 1 0")
        go = g.decode(0,"0 0 0 2 1")
        g.step({0:wait,1:go})
        self.assertEqual(g.cars[0]["lane"],"GARAGE")
        self.assertEqual(g.cars[1]["compound"],"MEDIUM")
        for _ in range(20):
            g.step({0:go,1:go})
        self.assertEqual(g.cars[0]["release_turn"],20)
        self.assertNotIn("cut_ms",g.observe(0)["qualifying"])
        with self.assertRaises(ValueError):
            g.decode(0,"0 0 0 1 3")

    def test_shadow(self):
        g = Qualifying(2,0,track="spa",stage="Q")
        g.control.active = [0,1]
        g.cars[0].update(lap_type="FLY",s=100.,lane="TRACK")
        g.cars[1].update(lap_type="COOL",s=110.,lane="TRACK")
        for front,vsc,contact in (("COOL",False,False),("FLY",False,False),
                                  ("OUT",True,False),("OUT",False,True)):
            g.cars[1]["lap_type"] = front
            g.control.vsc = vsc
            g.close_pairs.clear()
            for _ in range(20):
                g.review_traffic(g.cars,[dict(brake=1,reasons={"contact"} if contact else set()),{}])
        self.assertEqual([s["reason"] for s in g.shadow],
                         ["yield_review","both_flying","flag","contact_review"])
        self.assertFalse(g.control.penalties)


class WeekendTests(unittest.TestCase):
    def simulate(self, n, mode, failures=0):
        def run(stage, entrants, fallback):
            nonlocal failures
            best = [None if failures>0 or j==0 else 10000-j for j in range(len(entrants))]
            failures -= 1
            order = sorted(fallback,key=lambda j:best[j] or 99999)
            q = dict(order=order,best_ms=best,shadow=[],attempts=[[] for _ in entrants])
            h = dict(track="spa",physics=PHYSICS,mode=mode,qualifying=dict(stage=stage,fallback=fallback))
            result = dict(stats=dict(qualifying=q,penalties=[]),match_wall_exceeded=False,
                          bots=[dict(faults=[]) for _ in entrants])
            return dict(header=h,result=result,names=entrants),stage
        return weekend("spa",mode,list(range(n)),None,12,run)

    def test_sizes_and_elimination(self):
        for n, sizes in ((22,[22,16,10]),(17,[17,16,10]),(16,[16,10]),(11,[11,10]),
                         (10,[10]),(8,[8]),(2,[2])):
            for mode in ("short","gp"):
                g = self.simulate(n,mode)
                self.assertEqual([len(s["entries"]) for s in g["sessions"]],sizes if mode=="gp" else [n])
                self.assertEqual(sorted(g["grid"]),list(range(n)))
                self.assertEqual(g["grid"][-1],g["draw"][0])
        with self.assertRaises(ValueError):
            stage_plan(1,"gp")

    def test_retry_and_drops(self):
        self.assertTrue(self.simulate(8,"short",1)["sessions"][0]["void"])
        with self.assertRaises(RuntimeError):
            self.simulate(8,"short",2)
        self.assertEqual(apply_drops([0,1,2,3,4],[dict(entry=0,places=3),dict(entry=2,places=3)]),
                         [1,3,4,0,2])
