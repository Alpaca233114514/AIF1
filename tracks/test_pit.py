"""Regression checks for handoffs, timing, ghost state and energy."""
import unittest
from math import atan

from arena import core
from drivers.vector import sample
from game import Game, PLAY_TRACKS
from grand_prix import GrandPrix
from guide import guide
from pit import offset
from race import keyboard
from verify import verify
from workshop import PRESETS


class PitTests(unittest.TestCase):
    def approach(self,track,physics=None,speed=None):
        opts = dict(physics=physics or "grip-13")
        g = GrandPrix(1,0,[PRESETS[0]],track=track,mode="short",**opts)
        g.turn = 500
        c = g.cars[0]
        c.update(s=g.length+g.entry-1,passed=len(g.checkpoints),left=-3.,
                 splits=[15.,30.],v=speed or g.cap,energy_kj=300.,used=["MEDIUM"])
        g.pits[0]["request"] = 3
        g.step({0:dict(v=c["v"],left=-3.)})
        return g

    def test_steering_work_and_energy(self):
        for track in PLAY_TRACKS:
            g = self.approach(track)
            c = g.cars[0]
            turning = {"IN":0,"OUT":0}
            service = regen = drive = 0
            for _ in range(500):
                old = c.copy()
                trace = g.step({0:dict(v=96.,left=9.,boost=1)})["telemetry"][0]
                self.assertIn("pit",trace["reasons"])
                self.assertNotIn("off",trace["reasons"])
                self.assertEqual(c["deployment_kw"],0.)
                self.assertAlmostEqual(c["energy_kj"],old["energy_kj"]+c["regen_kw"]*.1)
                self.assertLessEqual(abs(c["lateral_v"]),c["v"])
                if abs(c["lateral_v"])>.5:
                    self.assertGreater(abs(c["yaw"]),.001)
                    self.assertGreater(sum(c["wheel_grip"]),1000.)
                    if abs(c["steer"])>.003 and abs(c["yaw_rate"])>.01:
                        turning[old["lane"]] += 1
                if old["lane"]=="SERVICE":
                    service += 1
                    self.assertEqual(c["v"],0.)
                    self.assertAlmostEqual(c["left"],offset(g),delta=.25)
                    self.assertAlmostEqual(c["s"]-g.length,g.boxes[0],delta=.15)
                regen += c["regen_kw"]>1 and trace["brake_n"]>0
                drive += c["power_kw"]>1 and trace["throttle"]>0
                if c["lane"]=="TRACK":
                    break
            self.assertEqual((service,c["stops"],c["lane"]),(25,1,"TRACK"))
            self.assertGreater(min(turning.values()),8)
            self.assertGreater(min(regen,drive),3)

    def test_handoff_follows_visible_guide_without_countersteering(self):
        for track in PLAY_TRACKS:
            with self.subTest(track=track):
                g = self.approach(track)
                line = [point[0] for point in guide(track)]
                c = g.cars[0]
                for _ in range(500):
                    self.assertTrue(c["ghost"])
                    g.step({})
                    if c["lane"]=="TRACK":
                        break
                self.assertEqual(c["lane"],"TRACK")
                self.assertFalse(c.get("ghost"))
                passed = 3 if track=="abudhabi" else 0
                self.assertEqual(c["passed"],passed)
                self.assertLess(c["s"]-g.length,g.checkpoints[passed]["s"])
                s = c["s"]
                slope = (sample(line,(s+5)/g.ds)-sample(line,(s-5)/g.ds))/10
                self.assertAlmostEqual(c["left"],sample(line,s/g.ds),delta=.12)
                self.assertAlmostEqual(c["yaw"],atan(slope),delta=.02)
                self.assertAlmostEqual(c["lateral_v"],slope*c["v"],delta=.32)
                self.assertLess(abs(c["steer"]),.025)
                keys = dict(gas=1.,brake=0.,left=0.,right=0.,boost=False)
                for _ in range(4):
                    g.step({0:keyboard(c,keys)})
                    self.assertAlmostEqual(c["left"],sample(line,c["s"]/g.ds),delta=.4)

    def test_crossing_exit_on_line_while_turning_stays_ghost(self):
        for field,value in (("yaw",.05),("steer",.18),("yaw_rate",.9),("lateral_v",2.)):
            with self.subTest(field=field):
                g = GrandPrix(1,0,track="shanghai",physics="grip-13")
                g.turn = 500
                c = g.cars[0]
                c.update(lane="OUT",ghost=True,s=g.length+g.exit-.3,completed=1,v=g.cap,left=0.)
                c[field] = value
                g.pits[0]["line"] = g.length
                frame = g.step({})
                self.assertGreater(c["s"],g.length+g.exit)
                self.assertEqual(c["lane"],"OUT")
                self.assertTrue(frame["cars"][0]["ghost"])
                for _ in range(20):
                    g.step({})
                    if c["lane"]=="TRACK":
                        break
                self.assertEqual(c["lane"],"TRACK")
                self.assertFalse(c.get("ghost"))

    def test_release_rechecks_actual_closing_speed(self):
        g = GrandPrix(2,0,track="shanghai",physics="grip-13")
        a,b = g.cars
        a.update(lane="OUT",ghost=True,s=g.length+g.exit-.2,completed=1,v=5.,left=0.)
        g.pits[0]["line"] = g.length
        b.update(s=g.exit-20.,v=42.,left=0.)
        g.pit_step(0,False)
        self.assertEqual((a["lane"],a["ghost"]),("OUT",True))
        b["s"] += 75.
        g.pit_step(0,False)
        self.assertEqual(a["lane"],"TRACK")
        self.assertFalse(a.get("ghost"))

    def test_grip10_keeps_pit_side_handoff(self):
        g = self.approach("shanghai","grip-10")
        for _ in range(500):
            g.step({})
            if g.cars[0]["lane"]=="TRACK":
                break
        self.assertEqual(g.cars[0]["lane"],"TRACK")
        self.assertAlmostEqual(g.cars[0]["left"],-2.568,delta=.01)

    def test_old_replay_keeps_its_pit_algorithm(self):
        g = self.approach("shanghai","grip-8")
        for _ in range(8):
            g.step({})
        c = g.cars[0]
        self.assertGreater(abs(c["lateral_v"]),1.)
        self.assertEqual((c["steer"],c["yaw"]),(0.,0.))

    def test_overspeed_has_finite_braking_and_can_miss_box(self):
        g = self.approach("miami",speed=75.)
        c = g.cars[0]
        before = c["v"]
        trace = g.step({})["telemetry"][0]
        self.assertGreater(trace["brake_n"],0)
        self.assertGreater(c["v"],before-6.)
        self.assertEqual(c["penalty_s"],5)
        for _ in range(100):
            g.step({})
            if c["lane"]=="OUT":
                break
        self.assertTrue(g.pits[0]["missed"])
        self.assertEqual(c["stops"],0)

    def test_chequered_ghost_has_physical_runout_and_frozen_result(self):
        for track in PLAY_TRACKS:
            g = Game(1,0,[PRESETS[0]],track=track)
            g.turn = 900
            c = g.cars[0]
            c.update(s=g.length-1.,left=0.,v=72.,passed=len(g.checkpoints),splits=[20.,50.])
            f = g.step({0:dict(v=72.,left=0.)})
            self.assertTrue(f["cars"][0]["ghost"])
            self.assertGreater(c["v"],70.)
            record = g.result()
            for _ in range(125):
                if g.done:
                    break
                old = c.copy()
                g.step({0:dict(v=96.,left=-9.,boost=1)})
                self.assertLessEqual(abs(c["v"]-old["v"]),6.)
                self.assertLessEqual(abs(c["left"]-old["left"]),.85)
                self.assertEqual(c["finish"],old["finish"])
            self.assertTrue(g.done)
            self.assertEqual(c["v"],0.)
            self.assertGreater(c["left"],g.bounds[g.index(c["s"])]-1.4)
            self.assertEqual(record["stats"],g.result()["stats"])
            self.assertEqual(record["score"],g.result()["score"])

    def test_ghost_not_a_drafting_or_contact_target(self):
        g = Game(2,0)
        a,b = g.cars
        a.update(s=3700.,v=45.,left=0.,passed=39)
        b.update(s=3694.,v=65.,left=0.,passed=39)
        g.retire(0)
        f = g.step({1:dict(v=80.,left=0.)})
        self.assertTrue(a["ghost"])
        self.assertEqual(b["attack_ticks"],0)
        self.assertNotIn("contact",f["telemetry"][1]["reasons"])
        self.assertGreater(b["s"],a["s"])

    def test_driver_retirement_replays_in_compact_mode(self):
        import sys
        from functools import partial
        result,doc = core.run_match(partial(GrandPrix,mode="short"),
                                    [[sys.executable,"-c","pass"]],["quit"],0,record="actions")
        self.assertTrue(result["stats"]["cars"][0]["ghost"])
        self.assertEqual(verify(doc),1)

    def test_speeding_once_per_episode_including_exit(self):
        g = self.approach("shanghai",speed=40.)
        c = g.cars[0]
        for _ in range(12):
            g.step({})
        self.assertEqual(c["penalty_s"],5)
        self.assertLessEqual(c["v"],g.cap+.01)
        c.update(v=30.)
        g.step({})
        self.assertEqual(c["penalty_s"],10)
        for _ in range(210):
            if c["lane"]=="OUT":
                break
            g.step({})
        self.assertEqual(c["penalty_s"],0)
        self.assertEqual(c["stops"],1)
        c.update(s=g.length+g.exit-1.,v=30.,left=-3.)
        g.step({})
        self.assertEqual((c["penalty_s"],c["lane"],c["ghost"]),(5,"OUT",True))
        for _ in range(40):
            g.step({})
            if c["lane"]=="TRACK":
                break
            self.assertTrue(c["ghost"])
        self.assertEqual((c["penalty_s"],c["lane"]),(5,"TRACK"))
        self.assertLess(abs(c["left"]),.12)
        self.assertLess(abs(c["yaw"]),.015)
        self.assertFalse(c.get("ghost"))
        self.assertEqual([p["reason"] for p in g.control.penalties],["pit_speed"]*3)

    def test_spent_tyre_release_and_parking_stay_inside_walls(self):
        for finishing in (True,False):
            if finishing:
                g = Game(1,1,[PRESETS[0]])
                g.turn = 900
                g.cars[0].update(s=g.length-.1,v=95.,left=-4.,passed=len(g.checkpoints),splits=[20.,50.])
            else:
                g = self.approach("monaco",speed=95.)
            c = g.cars[0]
            g.rubber[0].life = [0.]*4
            g.rubber[0].refresh()
            for _ in range(300):
                g.step({0:dict(v=95.,left=-4.)})
                if c.get("lane","TRACK")=="TRACK":
                    j = g.index(c["s"])
                    self.assertLessEqual(c["left"],g.walls[j])
                    self.assertGreaterEqual(c["left"],-g.right_walls[j])
                    if not finishing or g.done:
                        break
            self.assertTrue(g.done if finishing else c["lane"]=="TRACK")

    def test_finish_fraction_precedes_contact(self):
        for multi in (False,True):
            for gap in (.2,1.):
                g = GrandPrix(2,0,mode="short") if multi else Game(2,0)
                g.turn = 900
                laps = g.laps if multi else 1
                for i,c in enumerate(g.cars):
                    if multi:
                        c.update(completed=laps-1,used=["MEDIUM","HARD"])
                    c.update(s=laps*g.length-.1-i*(c["length"]+gap),left=0.,v=[10.,80.][i],
                             passed=len(g.checkpoints),splits=[20.,50.])
                f = g.step({0:dict(v=10.,left=0.),1:dict(v=80.,left=0.)})
                if gap==1.:
                    self.assertIsNotNone(g.cars[1]["finish"])
                    self.assertNotIn("contact",f["telemetry"][1]["reasons"])
                    self.assertEqual(f["control"]["flag"],"GREEN")
                else:
                    self.assertIn("contact",f["telemetry"][1]["reasons"])

    def test_retired_ers_stops_deploying(self):
        g = Game(2,0,[PRESETS[0]]*2)
        c = g.cars[0]
        g.step({0:dict(v=80.,boost=1)})
        energy = c["energy_kj"]
        self.assertGreater(c["deployment_kw"],0)
        g.retire(0)
        g.step({})
        self.assertEqual(c["energy_kj"],energy)
        self.assertEqual((c["power_kw"],c["deployment_kw"],c["regen_kw"]),(0.,0.,0.))

    def test_blocked_finish_cancels_predicted_ghost(self):
        g = GrandPrix(3,0,mode="short")
        g.turn = 10000
        a,b,c = g.cars
        a.update(s=4.9,v=0.,left=0.)
        for i,x in enumerate((b,c)):
            x.update(s=g.length*g.laps-1.5-i*8.6,left=0.,v=[50.,90.][i],
                     passed=len(g.checkpoints),splits=[20.,50.],completed=g.laps-1,used=["MEDIUM","HARD"])
        frame = g.step({1:dict(v=50.,left=0.),2:dict(v=90.,left=0.)})
        self.assertIsNone(b["finish"])
        self.assertGreaterEqual(b["s"]-c["s"],5.394-1e-7)
        self.assertIn("contact",frame["telemetry"][2]["reasons"])

    def test_finishing_ghosts_roll_past_parked_cars(self):
        g = Game(3,0)
        g.turn = 900
        for i,c in enumerate(g.cars):
            c.update(s=g.length-1.-i*10.,v=68.,left=0.,passed=len(g.checkpoints),splits=[30.,60.])
        for _ in range(150):
            if g.done:
                break
            g.step({i:dict(v=68.,left=0.) for i in range(3)})
        self.assertTrue(g.done)
        self.assertTrue(all(c["ghost"] and c["finish"] and not c["v"] for c in g.cars))
        slots = sorted(c["s"] for c in g.cars)
        self.assertGreater(min(b-a for a,b in zip(slots,slots[1:])),6.)

    def test_parked_finisher_is_not_an_obstruction_for_late_racer(self):
        g=GrandPrix(2,0,mode="short")
        g.turn=10000
        winner,late=g.cars
        winner.update(s=g.length*g.laps-1.,v=68.,left=0.,completed=g.laps-1,
                      passed=len(g.checkpoints),splits=[20.,50.],used=["MEDIUM","HARD"])
        late.update(s=40.,v=12.,left=0.)
        for _ in range(160):
            frame=g.step({1:dict(v=12.,left=0.)})
            self.assertTrue(frame["cars"][0]["ghost"])
            self.assertEqual(frame["control"]["flag"],"GREEN")
            self.assertEqual(frame["control"]["incidents"],[])
        self.assertEqual(winner["v"],0.)
        self.assertGreater(abs(winner["left"]),2.)
        self.assertIsNone(late["finish"])
        late.update(s=winner["s"]%g.length-6.,left=winner["left"],v=40.)
        for _ in range(3):
            frame=g.step({1:dict(v=40.,left=winner["left"])})
            self.assertNotIn("contact",frame["telemetry"][1]["reasons"])
        self.assertGreater(g.control.gap(late,winner),0.)
        self.assertEqual([(r["seat"],r["reason"],r["decision"],r["turn"]) for r in g.control.reviews],
                         [(1,"slow_driving","warning",10100)])
        self.assertEqual(g.control.penalties,[])
