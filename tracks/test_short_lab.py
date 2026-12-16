import unittest
from types import SimpleNamespace

from short_lab import entrants, swap_plans, stagger, Traffic, PLANS, WeekendPilot
from short_report import unique, validate


class Grids(unittest.TestCase):
    def test_switch_without_grid_or_driver_change(self):
        q = dict(roster=entrants(7),grid=list(reversed(range(22))),times=list(range(22)))
        flipped = swap_plans(q)
        self.assertEqual(swap_plans(flipped),q)
        for other in (flipped,stagger(q)):
            self.assertEqual(other["grid"],q["grid"])
            self.assertEqual([r[::2] for r in other["roster"]],[r[::2] for r in q["roster"]])
        self.assertTrue(all(len(PLANS[a[1]])+len(PLANS[b[1]])==5
                            for a,b in zip(flipped["roster"],q["roster"])))
        for other,n in [(q,16),(stagger(q),8)]:
            self.assertEqual(sum(PLANS[p][-1][0]==7 for _,p,_ in other["roster"]),n)

    def test_partial_results_rejected(self):
        with self.assertRaises(ValueError):
            unique([dict(track="spa")]*8)
        with self.assertRaises(ValueError):
            validate({},dict(cars=[]))

    def test_defence_requires_space(self):
        pilot = WeekendPilot.__new__(WeekendPilot)
        pilot.style,pilot.rival,pilot.cover,pilot.defences = "defend",None,0,0
        pilot.ds,pilot.n,pilot.length = 1.,1000,1000.
        pilot.k = [0.]*1000
        pilot.k[150:165] = [.02]*15
        pilot.tight = [1e4]*1000
        c = dict(s=100,v=40,left=0.,race_flag="GREEN",pit=dict(phase="RACING"),lane="TRACK",finish=None)
        obs = dict(car=c,cars=[c,dict(c,s=93)],seat=0,turn=200)
        self.assertEqual(pilot.traffic(obs,0.,45.,0.)[1],0.)
        obs["cars"][1]["s"] = 75
        self.assertGreater(pilot.traffic(obs,0.,45.,0.)[1],0.)
        self.assertEqual(pilot.defences,1)


class Overtakes(unittest.TestCase):
    def test_sustained_clean_pass(self):
        for block in ("pit","wall","contact","flag","launch","repass","clear"):
            m = Traffic(2)
            g = SimpleNamespace(turn=100 if block=="launch" else 200,
                cars=[dict(s=s,length=5.4,lane="TRACK",finish=None,race_flag="GREEN",flag=None)
                      for s in (20.,19.)],
                pits=[dict(phase="RACING"),dict(phase="RACING")],
                control=SimpleNamespace(touching=set(),vsc=False))
            if block=="pit":
                g.pits[0]["phase"]="MERGING"
            if block in ("wall","contact"):
                g.control.touching.add((0,None if block=="wall" else 1))
            m.sample(g)
            m.sample(g)
            self.assertEqual(m.hits[0],int(block in ("wall","contact")))
            g.control.touching.clear()
            g.pits[0]["phase"]="RACING"
            g.turn+=10
            g.cars[1]["s"]=22
            m.sample(g)
            g.turn+=20
            g.control.vsc = block=="flag"
            m.sample(g)
            self.assertFalse(m.moves)
            g.turn+=1
            g.cars[1]["s"]=16 if block=="repass" else 28
            m.sample(g)
            self.assertEqual(bool(m.moves),block=="clear")


if __name__=="__main__":
    unittest.main()
