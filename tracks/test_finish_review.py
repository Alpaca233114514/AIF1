import unittest

from grand_prix import GrandPrix
from race_control import running


class FinishReviewTests(unittest.TestCase):
    def race(self, grid):
        g = GrandPrix(len(grid), 0, track="shanghai", mode="short")
        g.turn = 500
        for c, (lap, distance, speed, left) in zip(g.cars, grid):
            c.update(s=g.length*lap-distance, completed=lap-1, lap=lap,
                     splits=[10., 30.], passed=len(g.checkpoints), v=speed,
                     left=left, used=["MEDIUM", "SOFT"])
        return g

    def drive(self, g):
        g.step({i: dict(v=c["v"], left=c["left"])
                for i, c in enumerate(g.cars) if running(c)})

    def test_tyre_disqualification_survives_review(self):
        for reason, distance, speed, left in (("limits", 1., 20., 9.),
                                              ("stopped", .005, .1, 0.)):
            with self.subTest(reason=reason):
                g = self.race([(12, distance, speed, left)])
                c = g.cars[0]
                c["used"] = ["MEDIUM"]
                if reason == "limits":
                    c["limits_count"] = 2
                else:
                    g.control.stationary[0] = g.control.slow[0] = 99
                self.drive(g)
                self.assertEqual(c["completed"], 12)
                self.assertEqual((c["flag"], c["reason"]), ("BLACK", "tyre_rule"))
                self.assertTrue(c["ghost"])
                self.assertTrue(g.done)

    def test_first_valid_crossing_triggers_flag(self):
        # 0 号第四次接触获利，2 号才是有效领跑者。 Seat 0's fourth gain leaves seat 2 as leader.
        for speed in (4., 8., 12.):
            with self.subTest(speed=speed):
                g = self.race([(12, 1., 30., 0.), (11, 2., 30., 4.), (12, .6, speed, -4.)])
                duels = g.control.duels
                duels.offences[0] = 3
                duels.pending[0, 2] = dict(start=499, behind=True, deadline=None, clear=0)
                offender, lapped, leader = g.cars
                self.drive(g)
                self.assertEqual(offender["flag"], "BLACK")
                self.assertIsNone(offender["finish"])
                self.assertFalse(offender["classified"])
                if speed == 4.:
                    self.assertIsNone(g.winner)
                    self.assertTrue(running(lapped))
                    self.assertEqual(g.max_ticks, 30000)
                    self.drive(g)
                self.assertEqual(g.winner, 12)
                self.assertEqual(leader["flag"], "CHEQUERED")
                self.assertEqual(lapped["completed"], 11)
                if lapped["lap_start"] < leader["finish"]:
                    self.assertTrue(running(lapped))
                    self.assertEqual((lapped["lap"], lapped["passed"], lapped["splits"]), (12, 0, []))
                    self.assertNotIn(1, g.finish_records)
                else:
                    self.assertEqual(lapped["flag"], "CHEQUERED")
                    self.assertEqual(lapped["finish"], lapped["lap_start"])
