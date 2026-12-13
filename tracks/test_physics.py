import unittest
from unittest.mock import patch

import physics
from bench import TestTrack as Bench
from constructor import Machine
from game import Game, FIRST_SEASON
from grand_prix import GrandPrix
from race import Live
from tyres import Tyres
from workshop import PRESETS


class PhysicsTests(unittest.TestCase):
    def test_same_track_step_in_every_mode(self):
        for design in (None, [PRESETS[0]]):
            games = [Game(1,0,design)]+[GrandPrix(1,0,design,mode=m) for m in ("gp","short")]
            for g in games:
                g.cars[0].update(s=3700.,v=40.,left=0.,passed=39)
            for g in games:
                g.step({0:dict(v=15.,left=2.)})
            for g in games[1:]:
                for key in ("s","v","left","steer","yaw_rate","pitch","roll","heave",
                            "wheel_load","wheel_grip","energy_kj"):
                    self.assertEqual(g.cars[0][key],games[0].cars[0][key])

    def test_performance_card_uses_race_powertrain(self):
        machine = Machine(PRESETS[0])
        with patch.object(machine,"drive",side_effect=AssertionError("legacy drive")):
            card = machine.card()
        launch = Bench(machine).run(30,96.,True)
        self.assertEqual(card["values"][1],round(launch["v"]*3.6,2))
        self.assertLess(card["values"][2],card["values"][3])

    def test_monaco_pack_from_grid(self):
        g = Game(2,1)
        for tick in range(40):
            g.step({0:dict(v=17.,left=0. if tick<3 else 9.),
                    1:dict(v=40.,left=-2.1 if tick<3 else 9.)})
            a,b = g.cars
            if abs(a["s"]-b["s"])<(a["length"]+b["length"])*.5-1e-8:
                self.assertGreaterEqual(abs(a["left"]-b["left"]),(a["width"]+b["width"])*.5-1e-8)

    def test_side_by_side_at_wall(self):
        for sign in (-1,1):
            g = Game(2,1)
            for i,c in enumerate(g.cars):
                c.update(s=100.,v=40.,lateral_v=4.*sign,yaw=.1*sign,
                         left=sign*(g.walls[g.index(100)]-.05-i*2.01))
            for tick in range(4):
                f = g.step({i:dict(v=40.,left=9.*sign) for i in range(2)})
                a,b = g.cars
                if not tick:
                    for trace in f["telemetry"]:
                        self.assertIn("contact",trace["reasons"])
                    self.assertGreater(f["telemetry"][0]["impact_mps"],0.)
                self.assertGreaterEqual(sign*(a["left"]-b["left"]),2.-1e-8)

    def test_wall_clears_previous_target(self):
        g = Game(1,1)
        for _ in range(40):
            trace = g.step({0:dict(v=96.,left=9.)})["telemetry"][0]
            if "wall" in trace["reasons"]:
                break
        self.assertIn("wall",trace["reasons"])
        self.assertNotIn("line_target",g.cars[0])
        g.step({0:dict(v=96.,left=4.)})
        self.assertLess(g.cars[0]["steer"],0.)

    def test_gp_has_fresh_tyres_before_first_observation(self):
        carry = [dict(temperature=80.,energy_kj=800.,wear=.12)]
        for race,life in ((GrandPrix,1.),(Game,.88)):
            g = race(1,0,[PRESETS[0]],carry=carry)
            obs = g.observe(0)
            self.assertEqual(g.rubber[0].life,[life]*4)
            self.assertAlmostEqual(obs["car"]["wear"],1-life)

    def test_rear_contact_preserves_velocity_direction(self):
        g = Game(2,0)
        a,b = g.cars
        a.update(s=3700.,v=1.,left=0.,passed=39)
        b.update(s=3670.,v=60.,left=0.,passed=39)
        for tick in range(7):
            f = g.step({0:dict(v=1.,left=0.),1:dict(v=96.,left=1.9)})
            self.assertLessEqual(abs(b["lateral_v"]),b["v"])
            if tick==4:
                self.assertIn("contact",f["telemetry"][1]["reasons"])
                self.assertAlmostEqual(b["v"],1.)
            if tick>=4:
                self.assertGreater(b["lateral_v"],0.)
                self.assertLess(b["lateral_v"],.25)

    def test_wall_does_not_erase_tyre_work(self):
        g = GrandPrix(1,0,track="monaco",mode="short")
        updates = []
        original = Tyres.update
        def capture(tyre,*args,**kwargs):
            updates.append((args[4],args[8],kwargs["forces"]))
            original(tyre,*args,**kwargs)
        hits = 0
        with patch.object(Tyres,"update",capture), patch.object(physics,"integrate",wraps=physics.integrate) as solve:
            for tick in range(150):
                trace = g.step({0:dict(v=96.,left=9.)})["telemetry"][0]
                self.assertEqual(len(updates),tick+1)
                if "wall" in trace["reasons"]:
                    slip,loads,work = updates[-1]
                    self.assertEqual(list(slip),trace["tyre_slip"])
                    self.assertEqual([round(x,2) for x in loads],trace["tyre_load"])
                    self.assertEqual(work.braking,0.)
                    self.assertEqual(trace["brake_n"],0)
                    if max(slip)>0 and list(loads)!=g.cars[0]["wheel_load"]:
                        hits += 1
            self.assertEqual(solve.call_count,150)
        self.assertGreater(hits,0)

    def test_downhill_hold_and_release(self):
        for track in FIRST_SEASON:
            g = Game(1,0,track=track)
            s = min(g.rows,key=lambda r:r[5])[0]
            c = g.cars[0]
            c.update(s=s,v=0.,left=0.,passed=sum(x["s"]<=s for x in g.checkpoints))
            for order in (dict(v=0.),dict(v=0.,pedal=-1.)):
                for _ in range(100):
                    g.step({0:order})
                self.assertEqual((c["s"],c["v"],c["travel"]),(s,0.,0.))
                self.assertEqual(c["regen_kw"],0.)
            g.step({0:dict(v=0.,pedal=0.)})
            self.assertGreater(c["s"],s)

    def test_rolling_stick_is_proportional(self):
        for v in (1.,3.,5.,10.):
            offsets = []
            for stick in (.25,.50,.75,1.):
                live = Live([],["P"],1,0)
                c = live.game.cars[0]
                c.update(s=3700.,v=v,left=0.,passed=39)
                for _ in range(10):
                    live.tick([dict(gas=0.,brake=0.,left=stick,right=0.,boost=False)])
                offsets.append(c["left"])
            self.assertTrue(all(b-a>.015*v for a,b in zip(offsets,offsets[1:])))
