import unittest

from unittest.mock import patch

from direct_lab import create
from game import IDS
from short_lab import entrants, PLANS
from traffic_lab import CorridorPilot, EarlyPilot, allocation, ExitPilot, PackPilot, ReferencePackPilot, WindowPilot
from workshop import PRESETS


class TrafficTests(unittest.TestCase):
    def straight(self,gap=30.,closing=0.,left=0.):
        g = create("monza",[PRESETS[0]]*2,False)
        obs = g.observe(1)
        obs.update(turn=250)
        obs["car"].update(s=100.,left=left,v=60.,lateral_v=0.)
        obs["cars"][0].update(s=100.+gap,left=0.,v=60.-closing)
        return obs,PackPilot(obs,"normal","base",106)

    def test_grip20_slip_control(self):
        obs,bot = self.straight()
        obs["physics"] = "grip-20"
        car = obs["car"]
        car.update(slip_ratio=[0.]*4,ay=0.,yaw=0.)
        with patch.object(ExitPilot,"drive",return_value=(-1.,0.,0,2,1)):
            dry = bot.drive(obs)
            car["slip_ratio"][0] = -.5
            released = bot.drive(obs)
            self.assertLess(dry[0],released[0])
            self.assertLess(released[0],0.)
            self.assertEqual(released[1:],dry[1:])
        with patch.object(ExitPilot,"drive",return_value=(1.,0.,1,2,1)):
            car["slip_ratio"][2] = .4
            pedal,_,boost,pit,_ = bot.drive(obs)
            self.assertLess(pedal,.4)
            self.assertEqual((boost,pit),(0,2))
            bot.grip20_control = False
            self.assertEqual(bot.drive(obs),(1.,0.,1,2,1))

    def test_grip20_detects_closing_before_follow_window(self):
        obs,bot = self.straight(60.,30.)
        obs["physics"] = "grip-20"
        self.assertLess(bot.traffic(obs,.01,90.,0.)[0],60.)
        self.assertTrue(bot.emergency)
        obs["cars"][0]["left"] = 4.
        bot.emergency = False
        self.assertEqual(bot.traffic(obs,.01,90.,0.)[0],90.)
        self.assertFalse(bot.emergency)

    def test_tow_and_early_pullout(self):
        obs,bot = self.straight()
        _,aim = bot.traffic(obs,0.,90.,0.)
        self.assertEqual(bot.rival,0)
        self.assertEqual(aim,0.)
        obs["cars"][0]["v"] = 52.
        _,aim = bot.traffic(obs,0.,90.,0.)
        self.assertGreater(abs(aim),2.9)
        obs["car"].update(left=aim*.5,lateral_v=1.)
        obs["cars"][0]["v"] = 60.
        self.assertEqual(bot.traffic(obs,0.,90.,0.)[1],aim)

    def test_delayed_move_rechecks_straight(self):
        obs,bot = self.straight()
        self.assertEqual(bot.traffic(obs,0.,90.,0.)[1],0.)
        self.assertEqual(bot.waiting_for,0)
        obs["cars"][0]["s"] = 121.
        p = int(obs["car"]["s"]/bot.ds)
        bot.k[p+9] = .012
        self.assertEqual(bot.traffic(obs,0.,90.,0.)[1],0.)
        bot.k[p+9] = 0.
        self.assertGreater(abs(bot.traffic(obs,0.,90.,0.)[1]),2.9)
        self.assertIsNone(bot.waiting_for)

    def test_speed_cap_and_emergency(self):
        obs,bot = self.straight(18.)
        speed,aim = bot.traffic(obs,0.,90.,0.)
        self.assertGreater(speed,60.)
        self.assertLessEqual(speed,ExitPilot(obs,"normal","base",106).traffic(obs,0.,90.,0.)[0])
        self.assertGreater(abs(aim),2.9)
        obs["cars"][0].update(s=111.,v=47.)
        self.assertLess(bot.traffic(obs,0.,90.,0.)[0],47.)

    def test_inside_corner_reduces_speed_only_on_inside(self):
        for side in (-1,1):
            for sign in (-1,1):
                obs,bot = self.straight(3.,0.,3.5*side)
                bot.rival,bot.side = 0,side
                speed,aim = bot.traffic(obs,.02*sign,35.,0.)
                self.assertAlmostEqual(speed,35.*(.93**.5 if sign==side else 1.))
                self.assertGreaterEqual(aim*side,2.65)

    def test_reference_and_traffic_across_start_line(self):
        obs,bot = self.straight()
        obs["car"]["s"] = bot.length-10
        obs["cars"][0]["s"] = 20.
        old = ReferencePackPilot(obs,"normal","base",106)
        self.assertEqual(bot.traffic(obs,0.,90.,0.)[1],0.)
        self.assertGreater(abs(old.traffic(obs,0.,90.,0.)[1]),2.9)
        self.assertEqual(bot.rival,0)

    def test_abort_holds_both_sides_while_braking(self):
        for sign in (-1,1):
            obs,bot = self.straight(19.,16.,3.1*sign)
            bot.tight = [0.]*bot.n
            speed,aim = bot.traffic(obs,.008,80.,0.)
            self.assertIsNone(bot.rival)
            self.assertLess(speed,44.)
            self.assertGreaterEqual(aim*sign,2.75)
            obs["cars"][0].update(s=135.,v=60.)
            self.assertEqual(bot.traffic(obs,.008,80.,0.)[1],0.)

    def test_protected_following(self):
        for case in ("rain","yellow","vsc","start","merging","damage","wear","qualifying"):
            with self.subTest(case=case):
                obs,bot = self.straight(18.)
                c = obs["car"]
                if case=="rain": obs["surface"] = dict(raining=True)
                if case=="yellow": c["race_flag"]="YELLOW"
                if case=="vsc": c["vsc_reference"]=35.
                if case=="start": obs["turn"]=100
                if case=="merging": c["pit"]["phase"]="MERGING"
                if case=="damage": c["aero_damage"]=.05
                if case=="wear": c["wear"]=.95
                if case=="qualifying": obs["qualifying"]={}
                self.assertAlmostEqual(bot.traffic(obs,0.,90.,0.)[0],60.+.8*(18.-20.5))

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
