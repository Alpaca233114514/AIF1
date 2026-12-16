from collections import Counter
import unittest

from constructor import Machine, AERO_TRIAL, FIELDS
from direct_lab import create
from game import IDS
from grand_prix import LANES
from regulation_lab import SUPPORT, SETUPS, WING_GRID, CompactRace, car, lineup, PLANS, compact


class RegulationTests(unittest.TestCase):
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
            self.assertEqual([b-a for a,b in zip(g.boxes,g.boxes[1:])],[9]*21)
            self.assertEqual(g.observe(0)["car"]["pit"]["geometry"]["handoff"],g.exit)
            self.assertEqual(g.observe(0)["total_laps"],12)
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
