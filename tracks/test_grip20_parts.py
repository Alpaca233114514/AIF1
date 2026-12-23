"""Physical invariants, lifecycle boundaries and sporting contacts of the Grip-20 vehicle."""
import copy
import json
from math import cos, pi, sin
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import SkipTest, TestCase

from direct import DirectRace
from game import RIGID, VEHICLE_MODEL
from grip20 import native
from test_grip20 import straight, drive


def grid_step(g,pedal=0.):
    return g.step({i:dict(pedal=pedal,steer=0.,boost=0,pit=0)
                   for i in range(len(g.cars)) if g.driver_active(i)})


def lift(g,i,metres):
    body = g.engine.grid.bodies[i]
    body.p[2] += metres
    for wheel in body.wheel:
        wheel.z += metres


class VehicleParts(TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            native.library()
        except native.CompilerUnavailable as exc:
            raise SkipTest(str(exc)) from exc

    def test_version_and_private_sensors(self):
        a,b = straight(42.,n=2),straight(42.,n=2,legacy=True)
        grid_step(a)
        grid_step(b)
        self.assertEqual(a.header()["vehicle_model"],VEHICLE_MODEL)
        self.assertNotIn("vehicle_model",b.header())
        self.assertNotIn("part_damage",b.frame()["cars"][0])
        state = json.loads(a.encode(0))
        for key in ("brake_temp","flat_spot","graining","blistering","wheel_steer","camber","dirty_air","part_damage"):
            self.assertIn(key,state["car"])
            self.assertNotIn(key,state["cars"][1])
            self.assertNotIn(key,b.observe(0)["car"])

    def test_linkage_joint_lengths_and_interpolation(self):
        from arena.core import find_compiler
        compiler = find_compiler()
        if not compiler:
            self.skipTest("requires a C++17 compiler")
        with TemporaryDirectory() as folder:
            output = Path(folder)/"links.exe"
            source = Path(__file__).resolve().with_name("test_grip20_links.cpp")
            subprocess.run([compiler,"-std=c++17","-O2",str(source),"-o",str(output)],check=True,timeout=90)
            subprocess.run([str(output)],check=True,timeout=20)

    def test_linkage_bump_steer_rocker_and_mirror(self):
        a,b = straight(36.),straight(36.)
        drive(a,.15,.08,ticks=3)
        drive(b,.15,-.08,ticks=3)
        p,q = a.engine.grid.outputs[0],b.engine.grid.outputs[0]
        self.assertGreater(p.toe[0],p.toe[1])
        self.assertGreater(abs(p.toe[2]),1.e-6)
        self.assertGreater(max(map(abs,p.dy)),.0001)
        self.assertGreater(max(map(abs,p.dx)),.0001)
        self.assertGreater(max(p.transfer)-min(p.transfer),.001)
        for j in range(4):
            for key in ("camber","dx","shock","transfer"):
                self.assertAlmostEqual(getattr(p,key)[j],getattr(q,key)[j^1],places=8)
            for key in ("toe","dy"):
                self.assertAlmostEqual(getattr(p,key)[j],-getattr(q,key)[j^1],places=8)

    def test_mechanical_disc_work_and_fade(self):
        speeds = []
        for temp in (20.,260.,1200.):
            g = straight(80.)
            for wheel in g.engine.grid.bodies[0].wheel:
                wheel.disc = temp
            drive(g,-.57,ticks=6)
            speeds.append(g.cars[0]["v"])
            self.assertGreater(min(g.engine.grid.outputs[0].brake_j),0.)
        self.assertLess(speeds[1],speeds[0])
        self.assertGreater(speeds[2],speeds[1]+4.)
        g = straight()
        for wheel in g.engine.grid.bodies[0].wheel:
            wheel.disc = 900.
        frame = drive(g,-1.,ticks=8)
        self.assertLess(max(frame["cars"][0]["brake_temp"]),900.)
        self.assertFalse(any(g.engine.grid.outputs[0].brake_j))

    def test_regen_is_removed_from_rear_discs_only(self):
        a,b = straight(60.),straight(60.)
        a.cars[0]["energy_kj"] = 0.
        drive(a,-.28)
        drive(b,-.28)
        ea,eb = a.engine.grid.outputs[0],b.engine.grid.outputs[0]
        self.assertGreater(ea.regen,0.)
        self.assertEqual(eb.regen,0.)
        self.assertEqual(ea.brake_j[:2],eb.brake_j[:2])
        self.assertAlmostEqual(sum(eb.brake_j)-sum(ea.brake_j),ea.regen*1000.,places=6)

    def test_flat_spot_has_phase_and_locked_disc_stops_heating(self):
        g = straight(80.)
        for _ in range(10):
            drive(g,-1.)
            if g.cars[0]["wheel_speed"][0]==0.:
                break
        self.assertEqual(g.cars[0]["wheel_speed"][0],0.)
        # The last moving fraction of the lock-up still did work. Only
        # a complete tick with a stationary disc has zero brake heat.
        self.assertGreater(g.engine.grid.outputs[0].brake_j[0],0.)
        f = drive(g,-1.)
        self.assertGreater(g.cars[0]["v"],30.)
        self.assertGreater(f["cars"][0]["flat_spot"][0],.1)
        self.assertEqual(g.engine.grid.outputs[0].brake_j[0],0.)
        self.assertGreater(g.engine.grid.outputs[0].work[0],0.)
        force = []
        for angle in (0.,pi):
            a = straight()
            w = a.engine.grid.bodies[0].wheel[0]
            w.flat,w.flat_x,w.flat_x2 = 1.,(1. if angle==0. else -1.),1.
            drive(a)
            force.append(a.engine.grid.outputs[0].mean_load[0])
        self.assertGreater(force[1],force[0]+1.)

    def test_shanghai_hard_stint(self):
        from grain_probe import stint
        row = stint(("shanghai", "free", 3, 19, VEHICLE_MODEL, 78))
        self.assertEqual(row["laps"],19)
        self.assertEqual(row["compound"],2)
        self.assertEqual(row["first"],[None]*4)
        for j in (0,1):
            self.assertTrue(78 < row["skin"][j] < 100)
            self.assertTrue(.01 < row["peak"][j] < .5)
            self.assertGreater(row["drop"][j],.01)

    def test_tread_damage_and_remount(self):
        g = straight(60.)
        t = g.rubber[0]
        t.skin[0] = t.core[0] = 35.
        t.skin[1] = t.core[1] = 148.
        t.skin[2:] = t.core[2:] = [t.opt,t.opt]
        t.refresh()
        f = drive(g,-.5,ticks=4)["cars"][0]
        self.assertGreater(f["graining"][0],0.)
        self.assertEqual(f["graining"][1:], [0.]*3)
        self.assertGreater(f["blistering"][1],0.)
        self.assertEqual(f["blistering"][0],0.)
        t.skin[0] = t.core[0] = t.opt
        f2 = drive(g,0.,ticks=14)["cars"][0]
        self.assertLess(f2["graining"][0],f["graining"][0])
        self.assertGreaterEqual(f2["blistering"][1],f["blistering"][1])
        race = DirectRace(1,0,mode="short",physics=RIGID)
        b = race.engine.grid.bodies[0]
        b.damage[0] = .3
        w = b.wheel[0]
        w.disc,w.flat,w.flat_x,w.flat_x2,w.grain,w.blister = 777.,.7,.7,.7,.3,.8
        race.fit(0,3)
        self.assertEqual((w.flat,w.flat_x,w.flat_y,w.flat_x2,w.flat_y2,w.grain,w.blister),(0.,)*7)
        self.assertEqual((w.disc,b.damage[0]),(777.,.3))
        race.engine.grid.handoff(0,race.cars[0])
        self.assertLess(w.disc,777.)

    def test_wake_gradient_history_and_clean_air(self):
        g = straight(60.,n=2)
        g.cars[1].update(s=34.,left=1.3)
        grid_step(g)
        grid = g.engine.grid
        a = grid.inputs[1]
        self.assertGreater(a.dirty_r,a.dirty_l)
        self.assertGreater(a.draft,0.)
        self.assertLess(grid.outputs[1].front,grid.outputs[0].front)
        self.assertLess(grid.outputs[1].drag,grid.outputs[0].drag)
        for _ in range(5):
            grid_step(g)
        g.cars[1]["left"] = 0.
        g.cars[0]["left"] = 5.
        grid_step(g)
        self.assertGreater(a.draft,.4)  # car has moved, advected column is still on line
        for _ in range(5):
            grid_step(g)
        self.assertLess(a.draft,.05)
        g.retire(0)
        grid_step(g)
        self.assertEqual(a.draft,0.)
        self.assertEqual(grid.bodies[0].samples,0.)

    def test_no_engine_work_twice_in_a_contact_grid(self):
        g,h = straight(30.,n=3),straight(30.,n=3)
        for race in (g,h):
            race.cars[0].update(s=154.,v=48.,energy_kj=200.)
        g.cars[2].update(v=72.)
        for race in (g,h):
            frame = grid_step(race,-.19)
            self.assertEqual(race.engine.grid.bodies[0].samples,1)
            if race is g:
                self.assertIn("contact",frame["telemetry"][2]["reasons"])
        self.assertEqual(g.frame()["cars"][0],h.frame()["cars"][0])

    def test_wake_crosses_the_start_line_and_reacts_to_wing_damage(self):
        def tow(laps,loss,*,lapping=False,legacy=False):
            game = DirectRace(2,0,mode="short",track="monza",physics=RIGID,review_version=1 if legacy else None)
            # An ordinary timing-line crossing keeps the cumulative gap at 18 m.
            front = 7. if lapping else game.length*laps+7.
            game.cars[0].update(s=front,v=58.,left=0.)
            game.cars[1].update(s=game.length*laps-11.,v=58.,left=0.)
            grid = game.engine.grid
            grid.bodies[0].damage[1] = loss
            grid_step(game)
            return grid.inputs[1].draft
        self.assertAlmostEqual(tow(0,0.),tow(1,0.))
        self.assertGreater(tow(1,0.),.5)
        self.assertAlmostEqual(tow(1,1.),tow(1,0.)*.65)
        # A whole lap of relative progress changes only the protected pair.
        for loss in (0.,1.):
            self.assertAlmostEqual(tow(1,loss,lapping=True,legacy=True),tow(1,loss))
            self.assertEqual(tow(1,loss,lapping=True),0.)

    def test_steering_wheel_contact_does_not_require_a_remote_crash(self):
        contacts = []
        for count in (2,4):
            g = straight(37.,n=count)
            g.cars[0].update(s=200.,v=63.,left=-.96,lateral_v=-1.)
            g.cars[1].update(s=201.44,v=57.,left=.96,yaw=-.04,yaw_rate=-.4,steer=.15)
            if count==4:
                g.cars[2].update(s=57.,v=24.,left=0.)
                g.cars[3].update(s=50.,v=54.,left=0.)
            for c in g.cars:
                c["passed"] = sum(q["s"]<=c["s"] for q in g.checkpoints)
            frame = g.step({i:dict(pedal=0.,steer=steer,boost=0,pit=0)
                            for i,steer in enumerate((0.,-.1))})
            grid = g.engine.grid
            self.assertEqual(grid.hits,count//2)
            hit = grid.impacts[0]
            self.assertEqual((hit.a,hit.b,hit.part_a,hit.part_b),(0,1,0,3))
            self.assertTrue(.25<hit.time<.5)
            self.assertGreater(hit.closing,5.)
            contacts.append((hit.time,hit.impulse,frame["cars"][:2]))
        self.assertEqual(*contacts)

    def test_wall_is_fixed_in_world_space_for_different_car_widths(self):
        for width, expected in ((1.881,False),(2.,True)):
            g = straight(22.,left=7.215)
            g.walls = [7.2]*len(g.rows)
            g.engine.grid.machines[0].width = g.cars[0]["width"] = width
            frame = drive(g)
            self.assertEqual("wall" in frame["telemetry"][0]["reasons"],expected)
            self.assertEqual(g.cars[0]["left"],g.engine.grid.bodies[0].left)
            self.assertLessEqual(g.cars[0]["left"]+.5*width,8.2+.001)

    def test_wing_follows_local_barrier_on_both_bends(self):
        # The outer wall is at radius 26 m. The outer wing tip at s+2.697
        # reaches it before the CG reaches its nominal five-metre offset.
        for side in (-1.,1.):
            for offset,expected in ((-4.85,False),(-4.96,True),(5.01,False)):
                g = straight(1.,left=side*offset)
                g.ds = 2*pi*20./len(g.rows)
                for j in range(len(g.rows)):
                    s = j*g.ds
                    a = s/20.
                    g.rows[j] = [s,20*sin(a),0.,-side*20*(1.-cos(a)),
                                 cos(a),0.,-side*sin(a),5.65,side/20.]
                g.walls = g.right_walls = [5.]*len(g.rows)
                g.bounds = [4.95]*len(g.rows)
                frame = drive(g)
                trace = frame["telemetry"][0]
                self.assertEqual("wall" in trace["reasons"],expected)
                if expected:
                    self.assertEqual(trace["impacts"][0]["part"],"front_wing")
                    self.assertGreater(trace["impact_mps"],0.)
                else:
                    self.assertAlmostEqual(g.cars[0]["left"],side*offset,delta=.002)

    def test_side_impact_can_push_a_wing_into_the_barrier(self):
        for side in (-1.,1.):
            g = straight(35.,n=2)
            g.walls = g.right_walls = [7.2]*len(g.rows)
            g.cars[0].update(s=54.,left=side*7.17)
            g.cars[1].update(s=54.,left=side*5.17,lateral_v=side*6.)
            for c in g.cars:
                c["passed"] = sum(q["s"]<=c["s"] for q in g.checkpoints)
            events = grid_step(g)["telemetry"][0]["impacts"]
            self.assertEqual(events[0]["other"],1)
            wall, = [e for e in events if "other" not in e]
            self.assertEqual(wall["part"],"front_wing")
            self.assertGreater(wall["impulse_ns"],0.)
            self.assertEqual(events,sorted(events,key=lambda e:e["at"]))

    def test_remote_collision_does_not_change_wall_contact(self):
        cars = []
        for count in (1,3):
            g = straight(45.,n=count)
            g.walls = g.right_walls = [7.2]*len(g.rows)
            g.cars[0].update(s=407.,v=74.35,left=6.7,lateral_v=11.84,
                             yaw=.086,yaw_rate=-.66,roll=.015,pitch=-.004)
            if count==3:
                g.cars[1].update(s=57.,v=24.,left=0.)
                g.cars[2].update(s=50.,v=54.,left=0.)
            for c in g.cars:
                c["passed"] = sum(q["s"]<=c["s"] for q in g.checkpoints)
            frame = drive(g,steer=-.296)
            grid = g.engine.grid
            self.assertEqual(bool(grid.hits),count==3)
            self.assertGreater(grid.outputs[0].wall_impulse,0.)
            self.assertGreaterEqual(grid.outputs[0].wall_part,2)
            cars.append(frame["cars"][0])
        self.assertEqual(cars[0],cars[1])

    def test_partial_damage_never_reports_a_detached_part(self):
        grid = straight().engine.grid
        grid.bodies[0].damage[0] = .999999
        self.assertLess(grid.sensors(0)["part_damage"][0],1.)
        grid.bodies[0].damage[0] = 1.
        self.assertEqual(grid.sensors(0)["part_damage"][0],1.)

    def test_overpass_and_off_axis_impact(self):
        # Same horizontal path, with and without vertical clearance.
        for clearance in (0.,2.):
            g = straight(23.,n=2)
            grid_step(g)
            g.cars[1].update(v=78.,left=.85)
            if clearance:
                lift(g,1,clearance)
            frame = grid_step(g)
            impact = frame["telemetry"][1].get("impacts")
            if clearance:
                self.assertFalse(impact)
            else:
                self.assertTrue(0<impact[0]["at"]<1.)
                self.assertGreater(abs(g.cars[1]["yaw_rate"]),.15)

    def test_wheel_detachment_is_terminal_and_fragments_do_not_alias(self):
        g = straight(20.,n=2)
        g.cars[1].update(v=75.,s=47.,left=1.75)
        frame = grid_step(g)
        c = frame["cars"][0]
        self.assertEqual((c["reason"],c["flag"],c["ghost"],c["v"]),("wheel_loss","RETIRED",True,0.))
        self.assertEqual(c["part_damage"][4],1.)
        self.assertEqual(c["wheel_speed"],[0.]*4)
        self.assertEqual(c["wheel_load"],[0.]*4)
        self.assertEqual(c["fragments"][0]["part"],"RL")
        saved = copy.deepcopy(c)
        frame["cars"][0]["fragments"][0]["p"][0] = -1000.
        self.assertEqual(g.frame()["cars"][0],saved)
        self.assertEqual(grid_step(g)["cars"][0]["s"],c["s"])

    def test_ghost_cutoff_precedes_hit(self):
        g = straight(24.,n=2)
        g.cars[1].update(v=54.,s=47.)
        g.ghost_times = lambda active,moves,previous:{0:.30}
        frame = grid_step(g)
        self.assertNotIn("contact",frame["telemetry"][1]["reasons"])
        self.assertFalse(any(frame["cars"][0]["part_damage"]))

    def test_contact_before_the_line_is_retained(self):
        g = straight(24.,n=2)
        g.cars[1].update(v=54.,s=47.)
        g.ghost_times = lambda active,moves,previous:{0:.9}
        frame = grid_step(g)
        self.assertIn("contact",frame["telemetry"][1]["reasons"])
        self.assertGreater(frame["telemetry"][1]["impacts"][0]["impulse_ns"],0.)
        self.assertLess(frame["telemetry"][1]["impacts"][0]["at"],.9)
        self.assertEqual(g.engine.grid.bodies[1].samples,1.)

    def test_pack_compression_does_not_lift_wings_through_cars(self):
        def simulate(order):
            g = straight(24.,n=8)
            for j,c in zip(order,g.cars):
                c.update(s=180.-j*5.42,v=24.+1.6*j)
            for _ in range(8):
                frame = grid_step(g)
                self.assertLess(max(abs(c["heave"]) for c in frame["cars"]),.07)
                self.assertFalse(any(c["reason"]=="rollover" for c in frame["cars"]))
            self.assertGreaterEqual(len(g.control.reviews),1)
            return [tuple(round(g.cars[order.index(i)][k],8) for k in ("s","v","roll","pitch","yaw","heave"))
                    for i in range(8)]
        self.assertEqual(simulate(list(range(8))),simulate([5,3,7,2,4,0,6,1]))

    def test_blocked_leader_cancels_a_predicted_ghost_transition(self):
        # Two pairs reach each other at .05 and .54 of the tick. A leader
        # delayed by the first impact no longer ends the other car's race.
        g = straight(24.,n=4)
        for c,s,v in zip(g.cars,(200.,194.5,54.,47.),(24.,45.,24.,54.)):
            c.update(s=s,v=v)
        g.ghost_times = lambda active,moves,previous:{2:.3} if moves[1].speed>42. else {}
        grid_step(g)
        grid = g.engine.grid
        self.assertEqual(grid.hits,2)
        self.assertLess(grid.impacts[0].time,.3)
        self.assertGreater(grid.impacts[1].time,.3)
        self.assertEqual([b.samples for b in grid.bodies],[1.]*4)
