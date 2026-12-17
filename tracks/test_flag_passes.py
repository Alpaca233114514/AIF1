"""Flag decisions across marshal boundaries and the timing line."""
import unittest

from game import Game
from grand_prix import GrandPrix
from verify import verify


class FlagPassTests(unittest.TestCase):
    def race(self, gp=False, hazard=250., n=3, **rules):
        g = GrandPrix(n,0,mode="short",**rules) if gp else Game(n,0,**rules)
        g.cars[2].update(s=hazard if hazard is not None else g.length-20.,left=0.)
        for _ in range(5):
            g.step({i:g.decode(i,"60 0") for i in range(n) if i!=2})
        self.assertEqual(set(g.control.zones),{2})
        return g

    def pass_at(self,g,back,front,finish=False):
        for i,(s,v,left) in enumerate(((front,40.,-2.),(back,70.,2.))):
            c = g.cars[i]
            c.update(s=s,v=v,left=left)
            if finish:
                c.update(passed=len(g.checkpoints),splits=[.1,.3])
                if g.multi:
                    c.update(completed=g.laps-1,lap=g.laps,used=["H","M"])
        g.step({0:g.decode(0,"40 -2"),1:g.decode(1,"70 2")})
        self.assertGreater(g.cars[1]["s"],g.cars[0]["s"])

    def test_same_tick_finish_changes_winner_only_for_a_pass_before_the_line(self):
        for gp in (False,True):
            for vsc in (False,True):
                for gap,penalty in ((1.,10),(2.,0)):
                    with self.subTest(gp=gp,vsc=vsc,gap=gap):
                        g = self.race(gp,hazard=None)
                        g.control.vsc = vsc
                        line = g.length*getattr(g,"laps",1)
                        self.pass_at(g,line-4.,line-4.+gap,finish=True)
                        r = g.result()
                        a,b = r["stats"]["cars"][:2]
                        self.assertEqual(b["finish"]<a["finish"],bool(penalty))
                        self.assertEqual(b["penalty_s"],penalty)
                        self.assertGreater(r["score"][0],r["score"][1])
                        reason = "vsc_pass" if vsc else "yellow_pass"
                        self.assertEqual([p["reason"] for p in g.control.penalties],[reason] if penalty else [])

    def test_crossing_point_decides_local_yellow(self):
        # 1 m behind, closes ~3 m per tick. The pass is ~2.33 m ahead of the old position.
        for back,penalty in ((97.,0),(98.,10),(297.,10),(298.,0)):
            with self.subTest(back=back):
                g = self.race()
                self.pass_at(g,back,back+1.)
                self.assertEqual([p["seat"] for p in g.control.penalties if p["reason"]=="yellow_pass"],
                                 [1] if penalty else [])

    def test_entry_and_next_pass_share_one_ticket_across_lap_boundary(self):
        g = self.race(True,hazard=150.,n=4)
        for c in g.cars[:2]:
            c.update(passed=len(g.checkpoints),splits=[.1,.3])
        g.cars[3].update(s=g.length+2.5,completed=1,lap=2,left=-5.,v=40.)
        self.pass_at(g,g.length-2.,g.length-1.)
        self.assertEqual(g.stewards.passes[1],(2,{0}))
        self.assertFalse(g.control.penalties)
        g.step({0:g.decode(0,"40 -2"),1:g.decode(1,"70 2"),3:g.decode(3,"40 -5")})
        self.assertEqual(g.stewards.passes[1],(2,{0,3}))
        g.control.zones.clear()
        g.step({})
        self.assertEqual([p["type"] for p in g.control.penalties],["DRIVE_THROUGH"])

    def test_archived_and_current_replays(self):
        for physics,current in (("grip-16",False),("grip-17",False),("grip-17",True)):
            g = Game(2,0,physics=physics)
            if not current:
                g.control.pass_at_crossing = False
            doc = dict(header=g.header(),names=["a","b"],frames=[g.frame()])
            self.assertEqual("flag_passes" in doc["header"],current)
            while not g.done:
                doc["frames"].append(g.step({}))
            doc["result"] = g.result()
            self.assertEqual(verify(doc),g.turn)

    def test_old_grip17_keeps_tick_start_rule(self):
        g = self.race(physics="grip-17")
        g.control.pass_at_crossing = False
        self.pass_at(g,98.,99.)
        self.assertFalse(g.control.penalties)
