import json
import unittest
import gzip
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from direct import ALLOWANCE, DirectRace, DirectQ
from game import ROOT
from workshop import PRESETS, request
from ladder import Ladder, audit, audit_grid


class EnergyTests(unittest.TestCase):
    def test_integrated_draw(self):
        g = DirectRace(1,0,PRESETS[:1],mode="short",track="miami",allowance=[12.34])
        spent = 0.
        for j in range(22):
            g.step({0:g.decode(0,"D 1 0 1 2")})
            c = g.cars[0]
            spent += .1*c["deployment_kw"]
            self.assertAlmostEqual(spent+c["allowance_kj"],12.34)
        self.assertAlmostEqual(spent,12.34)
        self.assertGreater(c["energy_kj"],0.)
        self.assertAlmostEqual(c["deployment_kw"],0.)
        g.fit(0,3)
        self.assertAlmostEqual(c["allowance_kj"],0.)

    def test_no_debit_for_request_without_power(self):
        g = DirectRace(1,0,PRESETS[:1],mode="short",track="miami",allowance=[100.])
        g.step({0:g.decode(0,"D -1 0 1 2")})
        self.assertEqual(g.cars[0]["allowance_kj"],100.)
        self.assertEqual(g.observe(0)["car"]["allowance_kj"],100.)

    def test_qualifying_identity(self):
        from weekend import weekend
        from direct import VERSION
        from game import PHYSICS
        def run(stage,entries,fallback):
            log = [[],[]]
            stats = dict(cars=[dict(allowance_kj=x) for x in (50,120)],penalties=[],
                qualifying=dict(order=[1,0],best_ms=[200,100],shadow=[],attempts=log))
            h = dict(physics=PHYSICS,mode="short",driving=VERSION,track="miami",
                     qualifying=dict(stage=stage,fallback=fallback),
                     energy_rule=dict(version="weekend-energy-1",start_kj=[ALLOWANCE]*2))
            return dict(header=h,names=entries,result=dict(stats=stats,match_wall_exceeded=False,
                        bots=[dict(faults=[]) for _ in entries])), "Q"
        report = weekend("miami","short",[0,1],None,1,run,direct=True,energy=True)
        self.assertEqual([report["entries"][i]["allowance_kj"] for i in report["grid"]],[120,50])

    def test_invalid(self):
        for values in ([-1],[float("nan")],[ALLOWANCE+1],[],[True]):
            with self.assertRaises(ValueError):
                DirectRace(1,0,mode="short",track="miami",allowance=values)
        with self.assertRaises(ValueError):
            DirectQ(2,0,stage="Q",track="miami",allowance=[0,0])
        with self.assertRaises(ValueError):
            DirectRace(2,0,mode="gp",track="miami",allowance=[0,0])
        self.assertNotIn("energy_rule",DirectRace(2,0,mode="short",track="miami").header())

    def test_ladder(self):
        with TemporaryDirectory() as d,closing(Ladder(Path(d)/"energy.db",shared=True,physics="grip-19")) as league:
            for name in ("A","B"):
                request(name,"build",PRESETS[0],db=league.path)
                league.register(name,ROOT/"drivers/free.py")
            old = league.race_rules()
            league.energy = True
            self.assertNotEqual(old,league.race_rules())
            event = league.run(1)["events"][0]
            self.assertEqual(audit([event])["replays"],2)
            def read(p):
                with gzip.open(p,"rt",encoding="utf8") as f:
                    return json.load(f)
            r = read(event["file"])
            q = event["qualifying"]
            left = [q["entries"][i]["allowance_kj"] for i in q["grid"]]
            self.assertEqual(left,r["header"]["energy_rule"]["start_kj"])
            self.assertTrue(all(x<ALLOWANCE for x in left))
            self.assertTrue(all(c["completed"]==12 for c in r["result"]["stats"]["cars"]))
            r["header"]["energy_rule"]["start_kj"][0] += 1
            with self.assertRaises(ValueError):
                audit_grid(event,r,read)
            league.energy = False
            self.assertFalse(league.events())
