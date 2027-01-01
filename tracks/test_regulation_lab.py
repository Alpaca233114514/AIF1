from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constructor import Machine, AERO_TRIAL, FIELDS
from direct_lab import create
from game import IDS
from grand_prix import LANES
from regulation_lab import SUPPORT, SETUPS, WING_GRID, CompactRace, car, lineup, PLANS, compact
from regulation_report import mark_penalties, read


class RegulationTests(unittest.TestCase):
    def test_report_counts_the_same_grid_again_in_another_race(self):
        first = dict(cars=[dict(grid=1,penalty=0,finish_adjustment_s=0)],
                     sanctions=[dict(seat=0),dict(seat=0)])
        second = dict(cars=first["cars"],sanctions=[dict(seat=0)])
        clean = dict(cars=first["cars"],sanctions=[])
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base/"reg-field.jsonl").write_text("\n".join(map(json.dumps,(first,second,clean))))
            rows = read(base,"field")
        self.assertEqual([r["cars"][0]["penalized"] for r in rows],[True,True,False])
        self.assertFalse(any(r["cars"][0]["finish_addition"] for r in rows))

    def test_served_penalties_and_grid_order(self):
        cars = [dict(grid=i,penalty=5 if i==3 else 0,finish_adjustment_s=20 if i==4 else 0)
                for i in (2,4,1,3)]
        mark_penalties(dict(cars=cars,sanctions=[dict(seat=i) for i in (0,0,2)]))
        self.assertEqual({c["grid"] for c in cars if c["penalized"]},{1,3,4})
        self.assertEqual({c["grid"] for c in cars if c["finish_addition"]},{3,4})
        self.assertEqual([c["penalty"] for c in cars],[0,0,0,5])

    def test_unmatched_sanction(self):
        with self.assertRaises(ValueError):
            mark_penalties(dict(cars=[dict(grid=1,penalty=0,finish_adjustment_s=0)],
                                sanctions=[dict(seat=1)]))

    def test_free_and_same_cost(self):
        base = car("stock")
        cost = Machine(base,aero_model=AERO_TRIAL).cost
        for name in (*SETUPS,*WING_GRID,*SUPPORT):
            setup = car(name)
            self.assertEqual(Machine(setup,aero_model=AERO_TRIAL).cost,cost)
            for part,fields in FIELDS.items():
                for key,definition in fields.items():
                    if not definition[-1]:
                        self.assertEqual(setup[part][key],base[part][key])

    def test_layouts(self):
        designs = [car("stock")]*22
        for t in IDS:
            g = compact(t,designs,False)
            standard = create(t,designs,False)
            entry,exit_pos,first,side,speed = LANES[t]
            self.assertEqual((standard.entry,standard.exit,standard.boxes[0]),(entry,exit_pos,first))
            self.assertGreaterEqual(g.entry,entry)
            self.assertLessEqual(g.exit,exit_pos)
            self.assertEqual(g.side,side)
            self.assertEqual(g.service,25)
            self.assertEqual(g.exit-g.entry,340 if speed==80 else exit_pos-entry)
            self.assertGreaterEqual(g.boxes[0]-g.entry,48)
            self.assertGreaterEqual(g.exit-g.boxes[-1],g.stewards.bend)
            gaps = [b-a for a,b in zip(g.boxes,g.boxes[1:])]
            if t=="nordschleife":
                # T13 的 22 车布局给出口留 58 米。 Keep the exit bend clear at full capacity.
                self.assertEqual((len(g.boxes),g.boxes[0],g.boxes[-1]),(22,-53,74))
                for gap in gaps:
                    self.assertGreaterEqual(gap,6)
                    self.assertAlmostEqual(gap,127/21)
                self.assertEqual(compact(t,designs[:12],False).boxes,list(range(-53,47,9)))
            else:
                self.assertEqual(gaps,[9]*21)
            self.assertEqual(g.observe(0)["car"]["pit"]["geometry"]["handoff"],g.exit)
            self.assertEqual(g.observe(0)["total_laps"],4 if t=="nordschleife" else 12)
            if speed!=80:
                self.assertEqual(CompactRace.lanes[t],LANES[t])

    def test_matched_and_rotated(self):
        for offset in range(4):
            roster,names = lineup(11,offset)
            pairs = Counter((s,v,n,len(PLANS[p])) for (s,p,v),n in zip(roster,names))
            for s,v,n,h in pairs:
                self.assertEqual(pairs[s,v,n,h],1)
                self.assertEqual(pairs[s,v,n,5-h],1)
        for i in range(22):
            self.assertEqual(len({lineup(11,j)[1][i] for j in range(4)}),4)


if __name__=="__main__":
    unittest.main()
