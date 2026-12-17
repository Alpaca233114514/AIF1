import unittest

from direct_lab import create
from game import IDS
from short_lab import entrants, PLANS
from traffic_lab import CorridorPilot, EarlyPilot, allocation, ExitPilot, PackPilot, WindowPilot
from workshop import PRESETS


class TrafficTests(unittest.TestCase):
    def test_nested_fields_keep_driver_and_qualifying(self):
        for track in IDS:
            for seed in (7,11):
                roster = entrants(seed)
                q = dict(track=track,seed=seed,roster=roster)
                self.assertEqual(allocation(q,11),roster)
                previous = set()
                for count in (2,4,8,11,16):
                    lineup = allocation(q,count)
                    self.assertEqual([r[::2] for r in lineup],[r[::2] for r in roster])
                    seats = {i for i,r in enumerate(lineup) if len(PLANS[r[1]])==3}
                    self.assertEqual(count,len(seats))
                    self.assertTrue(previous<=seats)
                    previous = seats

    def test_exit_curvature(self):
        for track,lo,hi in (("silverstone",29,33),("spa",13,15),("barcelona",95,97)):
            obs = create(track,[PRESETS[0]],False).observe(0)
            b = ExitPilot(obs,"normal","base",106)
            self.assertTrue(lo<b.exit_cap<hi)

    def test_parallel_car_stays_clear(self):
        obs = create("barcelona",[PRESETS[0]]*2,False).observe(0)
        b = PackPilot(obs,"normal","base",106)
        c,other = obs["car"],obs["cars"][1]
        c.update(s=100,left=2.,v=30.)
        other.update(s=99.,left=0.,v=30.)
        obs.update(turn=500)
        self.assertGreaterEqual(b.traffic(obs,0.,40.,0.)[1],2.6)
        other.update(s=110.,left=2.,v=26.)
        self.assertLess(b.traffic(obs,0.,40.,0.)[0],26.)
        other.update(flag="CHEQUERED")
        self.assertEqual(b.traffic(obs,0.,40.,0.),(40.,0.))

    def test_racing_car_respects_public_exit_lane(self):
        obs = create("silverstone",[PRESETS[0]]*2,False).observe(0)
        b = CorridorPilot(obs,"normal","base",106)
        obs["turn"] = 450
        obs["car"].update(s=310.,left=-2.,v=42.)
        other = obs["cars"][1]
        other.update(s=330.,left=-6.,v=28.,corridor="EXIT")
        self.assertGreater(b.traffic(obs,.008,42.,-4.)[1],-3.)
        other.pop("corridor")
        self.assertEqual(b.traffic(obs,.008,42.,-4.)[1],-4.)

    def test_early_does_not_extend(self):
        crowded = dict(traffic=[.2],blocked=False)
        self.assertTrue(EarlyPilot.choose(7,7,crowded,True,.7))
        self.assertFalse(WindowPilot.choose(7,7,crowded,True,.7))

    def test_window_fallback_and_wear(self):
        choose = WindowPilot.choose
        trapped = dict(traffic=[],blocked=True)
        crowded = dict(traffic=[.2],blocked=False)
        self.assertTrue(choose(6,7,trapped,True,.6))
        self.assertFalse(choose(6,7,trapped,False,.6))
        self.assertFalse(choose(6,7,None,True,.6))
        self.assertTrue(choose(7,7,None,True,.6))
        self.assertFalse(choose(7,7,crowded,True,.7))
        self.assertTrue(choose(7,7,crowded,True,.94))

    def test_public_gap_forecast(self):
        obs = create("suzuka",[PRESETS[0]]*3,False).observe(0)
        b = WindowPilot(obs,"normal","mhh",106)
        b.zones = {2:20.,3:37.}
        b.history.extend([(950.,820),(1000.,830),(1050.,840)])
        obs.update(turn=1000)
        obs["car"].update(s=1700.,v=45.)
        obs["cars"][1].update(s=1000.,v=50.)
        obs["cars"][2].update(s=1720.,v=40.)
        ctx = b.estimate(obs)
        self.assertTrue(ctx["blocked"])
        self.assertEqual(ctx["traffic"],[0.])
        obs["cars"][1].update(lane="IN")
        self.assertFalse(b.estimate(obs)["traffic"])


if __name__=="__main__":
    unittest.main()
