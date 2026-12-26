import unittest

from grand_prix import GrandPrix
from direct import DirectRace
from ladder_rules import points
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

    def test_late_retirement_cannot_take_a_lapped_finishers_place(self):
        for mode in ("short", "gp"):
            with self.subTest(mode=mode):
                g = GrandPrix(4, 0, track="shanghai", mode=mode)
                g.winner = g.laps
                for c, laps, when in zip(g.cars, (g.laps, g.laps-1, g.laps-1, g.laps-2),
                                         (1200., 1120., 1210., 1130.)):
                    c.update(completed=laps, lap_start=when, used=["MEDIUM", "HARD"])
                for seat in (0, 2):
                    g.cars[seat].update(flag="CHEQUERED", finish=g.cars[seat]["lap_start"])
                g.cars[1].update(flag="RETIRED", reason="wheel_loss")
                g.cars[3].update(flag="RETIRED", reason="stopped")
                g.classify()
                result = g.result()
                self.assertEqual([c["classified"] for c in g.cars], [True, False, True, False])
                self.assertEqual(result["score"][1::2], [0, 0])
                cars = result["stats"]["cars"]
                points(cars, mode)
                self.assertEqual([c["place"] for c in cars], [1, None, 2, None])
                self.assertEqual([c["points"] for c in cars[1::2]], [0, 0])

    def test_retirement_after_winner_on_final_step(self):
        g = self.race([(12, 1., 40., 0.), (12, 150., 0., 0.)])
        g.control.stationary[1] = g.control.slow[1] = 99
        self.drive(g)
        self.assertEqual(g.cars[1]["flag"], "RETIRED")
        self.assertFalse(g.cars[1]["classified"])
        self.assertEqual(g.result()["score"][1], 0)

    def test_grip20_last_crossing_only_counts_under_legacy_rules(self):
        g = DirectRace(2, 0, track="shanghai", mode="short")
        self.assertEqual(g.header()["finish_required"], 1)
        g.winner = 12
        retired, finisher = g.cars
        for c in g.cars:
            c.update(completed=10, used=["MEDIUM", "HARD"])
        retired.update(flag="RETIRED", reason="rollover", lap_start=1100.)
        finisher.update(flag="CHEQUERED", lap_start=1201., finish=1201.)
        g.classify()
        self.assertFalse(retired["classified"])
        self.assertTrue(finisher["classified"])
        g.finish_required = False
        g.classify()
        self.assertTrue(retired["classified"])
        rows = [dict(retired, status="DNF"), dict(finisher, status="OK")]
        points(rows, "short", legacy_classification=True)
        self.assertEqual([c["place"] for c in rows], [1, 2])
        points(rows, "short")
        self.assertEqual([c["place"] for c in rows], [None, 1])

    def test_monaco_leader_clock(self):
        for leader in (0,1):
            for gap in (.000001,1.,5.):
                for physics,legacy in (("grip-17",True),("grip-17",False),("grip-18",False)):
                    with self.subTest(leader=leader,gap=gap,legacy=legacy,physics=physics):
                        g = GrandPrix(2,0,track="monaco",mode="gp",physics=physics,legacy_clock=legacy)
                        g.turn = 73000
                        for i,c in enumerate(g.cars):
                            c.update(completed=71,lap=72,lap_start=7200-gap if i==leader else 7200+gap,
                                     used=["MEDIUM","HARD"],passed=len(g.checkpoints),splits=[7220.,7260.],
                                     s=72*g.length-(1 if i==leader else 6),v=40.,left=2 if i else -2)
                        self.drive(g)
                        self.drive(g)
                        if legacy:
                            self.assertEqual(g.winner,72)
                            continue
                        self.assertEqual(g.finish_laps,73)
                        self.assertIsNone(g.winner)
                        self.assertTrue(all(c["finish"] is None for c in g.cars))
                        g.turn = 74000
                        for i,c in enumerate(g.cars):
                            c.update(s=73*g.length-(2 if i==leader else 1),
                                     passed=len(g.checkpoints),splits=[7320.,7360.])
                        self.drive(g)
                        self.assertEqual(g.winner,73)
                        self.assertLess(g.cars[1-leader]["finish"],g.cars[leader]["finish"])

    def test_clock_includes_pit_leader_at_exact_boundary(self):
        from pit_control import DRIVE
        g = GrandPrix(2,0,track="monaco",mode="gp")
        g.turn = 72000
        g.cars[0].update(completed=71,lap=72,lap_start=7200.,lane="OUT",s=71*g.length)
        g.cars[1].update(completed=70,lap=71,lap_start=7199.,s=71*g.length-50.)
        ticket = g.stewards.issue(1,"pit_speed",DRIVE)
        self.assertEqual(ticket["status"],"PENDING")
        g.prepare([0,1],[c.copy() for c in g.cars],{})
        self.assertEqual(g.finish_laps,72)
        self.assertEqual(ticket["status"],"CONVERTED")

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
