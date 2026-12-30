"""Behavior shared by the public offline judge and the ranked race."""
import copy
import unittest

from arena.recording import Recorder
from direct import DirectQ
from test_defense import Sequence, race
from verify import verify


class BrakingTests(unittest.TestCase):
    def move(self, gap, speed, *, legacy=False, sign=1, evade=False):
        q = Sequence()
        q.g.braking_review = not legacy
        rear = 2.8*sign
        approach = dict(gap=gap, closing=speed)
        q.hold(5, 0., rear, **approach)
        q.hold(3, 0., rear, slow=True, **approach)
        for n, shift in enumerate((.22, .51, .85, 1.1, 1.3)):
            q.tick(shift*sign, rear, slow=True, brake=.65 if evade and n else 0., **approach)
        q.hold(4, 1.3*sign, rear, **approach)
        return q

    def test_distant_car_and_increasing_gap(self):
        for sign in (1, -1):
            for gap, closing in ((18.,1.), (22.,-8.), (15.,0.), (19.,5.)):
                self.assertEqual(self.move(gap,closing,sign=sign).calls(), [])
                self.assertEqual(self.move(gap,closing,legacy=True,sign=sign).calls(),
                                 [(0,"braking_move",10)])

    def test_close_or_evasive_approach(self):
        for sign in (1, -1):
            for gap, closing, evade in ((10.,5.5,False),(6.,-1.,False),(12.,5.,True)):
                q = self.move(gap,closing,sign=sign,evade=evade)
                self.assertEqual(q.calls(), [(0,"braking_move",10)])
                self.assertIn("clearance_m", q.r.reviews[0])
            self.assertFalse(self.move(12.,5.,sign=sign).calls())
            self.assertFalse(self.move(21.,5.,sign=sign,evade=True).calls())

    def test_versioned_race(self):
        for current in (False,True):
            g = race(1,braking_review=current)
            rec = Recorder(g,["test"],actions_only=True)
            g.sample_stride = rec.stride
            while not g.done:
                f = g.step({0:g.decode(0,"D 0 0 0 0")})
                rec.append(f, g.turn, g.done)
            rec.doc["result"] = g.result()
            self.assertEqual(verify(rec.doc), g.turn)
            self.assertEqual(rec.doc["header"].get("braking_review"), 2 if current else None)
            for version in (0,1,True,2.,3,"2"):
                bad = copy.deepcopy(rec.doc)
                bad["header"]["braking_review"] = version
                with self.assertRaises(ValueError):
                    verify(bad)
            rec.doc["header"]["braking_review"] = 2
            del rec.doc["header"]["race_safety"]
            with self.assertRaises(ValueError):
                verify(rec.doc)

    def test_qualifying_grid(self):
        for legacy, delay in ((True,100), (False,110)):
            g = DirectQ(12, 0, track="monza", stage="Q", legacy_spacing=legacy)
            self.assertEqual(g.release_ticks, delay)
            self.assertEqual(g.header()["qualifying"].get("series"), None if legacy else "tokyo-11")
            self.assertNotIn("braking_review", g.header())
            self.assertIn("blue_pass_mask", g.observe(0))
            self.assertIn("non_contact_mask", g.observe(0))
