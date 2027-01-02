"""Black-box checks plus controlled perturbations of the Grip-20 contact solver."""
from contextlib import closing
import copy
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import SkipTest, TestCase, mock

from arena import recording
from direct import DirectQ, DirectRace, DirectSprint
from game import DT, Game, IDS, GRIP19, PHYSICS, RIGID, VEHICLE_4, VEHICLE_5, VEHICLE_MODEL
from grip20 import native
from ladder import Ladder
from pit_control import DRIVE, STOP
from surface import SurfaceRace
from verify import verify
from workshop import PRESETS


def straight(speed=0., grade=0., left=0., n=1, *, legacy=False, previous=False, preset=0, model=VEHICLE_MODEL, legacy_speed=False):
    game = DirectSprint(n,0,[PRESETS[preset]]*n,track="shanghai",physics=RIGID,penalties=False,
                        legacy_rigid=legacy,legacy_vehicle=previous,vehicle_model=model,legacy_speed=legacy_speed)
    for i,c in enumerate(game.cars):
        c.update(s=54.-8*i,left=left,v=speed)
        c["passed"] = sum(g["s"]<=c["s"] for g in game.checkpoints)
    co,si = math.cos(grade),math.sin(grade)
    for j in range(len(game.rows)):
        d = j*game.ds
        game.rows[j] = [d,d*co,d*si,0.,co,si,0.,8.,0.]
    game.walls = game.right_walls = [20.]*len(game.rows)
    game.bounds = [8.-1.1+.94]*len(game.rows)
    game.bumps = [0.]*len(game.rows)
    return game


def drive(game, pedal=0., steer=0., ticks=1, boost=0):
    for _ in range(ticks):
        frame = game.step({0:dict(pedal=pedal,steer=steer,boost=boost,pit=0)})
    return frame


class VersionTests(TestCase):
    def test_current_engine_is_default(self):
        self.assertEqual(PHYSICS,"grip-20")
        for cls,opts in [(DirectSprint,{}),(DirectQ,dict(track="shanghai",stage="Q")),
                         (DirectRace,dict(mode="short")),(DirectRace,dict(mode="gp"))]:
            with self.subTest(cls=cls.__name__,opts=opts):
                implicit = cls(2,0,PRESETS[:2],**opts)
                explicit = cls(2,0,PRESETS[:2],physics=RIGID,**opts)
                self.assertEqual(implicit.header(),explicit.header())
                self.assertEqual(implicit.header()["physics"],"grip-20")
                self.assertEqual(implicit.header()["vehicle_model"],VEHICLE_MODEL)
                self.assertIn("wheel_speed",implicit.observe(0)["car"])
                command = "D 1 0 1 0"+(" 1" if cls is DirectQ else "")
                for _ in range(5):
                    frames = [g.step({i:g.decode(i,command) for i in range(2) if g.driver_active(i)})
                              for g in (implicit,explicit)]
                    self.assertEqual(*frames)

    def test_race_cli_selects_engine_before_building_sessions(self):
        import race

        for flags,engine in [
                ([],RIGID), (["--mode","short","--shared"],RIGID),
                (["--mode","gp","--weather","rain"],RIGID),
                (["--physics",GRIP19],GRIP19),
                (["--mode","short","--shared","--physics",GRIP19],GRIP19),
                (["--legacy-guided"],GRIP19)]:
            with self.subTest(flags=flags),mock.patch("sys.argv",["race.py",*flags]), \
                    mock.patch.object(race.core,"run_match",side_effect=StopIteration) as run:
                with self.assertRaises(StopIteration):
                    race.main()
                factory,_,names,seed = run.call_args.args
                header = factory(len(names),seed).header()
                self.assertEqual(header["physics"],engine)
                self.assertEqual(header.get("vehicle_model"),VEHICLE_MODEL if engine==RIGID else None)
                self.assertEqual("qualifying" in header,"--shared" in flags)
                self.assertEqual("surface" in header,"--weather" in flags)

    def test_archived_physics_does_not_load_native_code(self):
        with mock.patch.object(native,"library",side_effect=AssertionError):
            self.assertEqual(Game(1,0).physics,GRIP19)
            g = DirectSprint(1,0,physics=GRIP19)
            self.assertNotIn("wheel_speed",g.observe(0)["car"])
            log = recording.Recorder(g,["fixture"])
            while not g.done:
                frame = g.step({0:g.decode(0,"D 0 0 0 0")})
                log.append(frame,g.turn,g.done)
            log.doc["result"] = g.result()
            self.assertEqual(verify(log.doc),g.turn)
            self.assertIsNone(DirectRace(1,0,mode="short",physics=GRIP19).engine.grid)
            with self.assertRaisesRegex(ValueError,"direct"):
                Game(1,0,physics=RIGID)
            with self.assertRaises(ValueError):
                DirectSprint(1,0,classic=True,physics=RIGID)

    def test_ladder_isolation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"board.db"
            with self.assertRaises(ValueError):
                Ladder(path,shared=False,physics=RIGID)
            with closing(Ladder(path,physics=GRIP19)) as old, closing(Ladder(path)) as new:
                self.assertEqual(new.physics,PHYSICS)
                self.assertTrue(new.direct and new.shared)
                self.assertTrue(new.race_rules().endswith("-surface-3-ladder-1-"+VEHICLE_MODEL+"-contact-6"))
                self.assertNotEqual(old.rules,new.rules)
                self.assertNotEqual(old.race_rules(),new.race_rules())
                self.assertNotEqual(old.race_rules("GP"),new.race_rules("GP"))
                with new.db:
                    new.db.execute("INSERT INTO races(rules,series,data) VALUES(?,?,?)",
                                   (new.race_rules(),"",'{"track":"monaco"}'))
                self.assertEqual(old.events(),[])
                self.assertEqual(new.events(),[{"track":"monaco","id":1}])


class VehicleTests(TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            native.library()
        except native.CompilerUnavailable as exc:
            raise SkipTest(str(exc)) from exc

    def test_spec_drag(self):
        g = DirectSprint(1,0,physics=RIGID)
        g.cars[0].update(v=50.,left=0.)
        drive(g)
        y = g.engine.grid.outputs[0]
        self.assertAlmostEqual(y.drag,.84*y.path[2][2]**2,delta=1.)

    def test_last_axle_force_from_wheel_vectors(self):
        g = straight(55.)
        for angle in (.032,.032,-.032,-.032,0.):
            frame = drive(g,.7,angle)
            y = g.engine.grid.outputs[0]
            # Reconstruct the last force in chassis axes on a flat road.
            # The force solve uses the orientation BEFORE integration.
            qw,qx,qy,qz = y.path3d[3].q
            forward = (1-2*(qy*qy+qz*qz),2*(qx*qy+qw*qz))
            left = (2*(qx*qy-qw*qz),1-2*(qx*qx+qz*qz))
            up = (2*(qx*qz+qw*qy),2*(qy*qz-qw*qx))
            axle = [0.,0.]
            for j,(toe,camber) in enumerate(zip(y.toe,y.camber)):
                side = 1 if j%2==0 else -1
                a,b = ((l*math.cos(toe)-f*math.sin(toe))*math.cos(camber)-u*side*math.sin(camber)
                       for f,l,u in zip(forward,left,up))
                fx,fy = y.fx[j],y.fy[j]
                lateral = (left[0]*(b*fx+a*fy)+left[1]*(b*fy-a*fx))/math.hypot(a,b)
                axle[j//2] += lateral/g.machines[0].mass
            for c in (frame["cars"][0],json.loads(g.encode(0))["car"]):
                self.assertAlmostEqual(c["fy_front"],axle[0],places=8)
                self.assertAlmostEqual(c["fy_rear"],axle[1],places=8)

    def test_feedback_revision_preserves_motion_and_tick_averages(self):
        old,new = straight(55.,model=VEHICLE_4),straight(55.,model=VEHICLE_5)
        for angle in (.032,.032,-.032,-.032):
            before,after = (drive(g,.7,angle) for g in (old,new))
            self.assertEqual(bytes(old.engine.grid.bodies),bytes(new.engine.grid.bodies))
            a = before["cars"][0]
            self.assertEqual(a["ay"],a["fy_front"]+a["fy_rear"])
            self.assertEqual(before["telemetry"],after["telemetry"])
            self.assertEqual({**a,"fy_front":0,"fy_rear":0},
                             {**after["cars"][0],"fy_front":0,"fy_rear":0})
        self.assertGreater(old.cars[0]["fy_rear"],0.)
        self.assertLess(new.cars[0]["fy_rear"],0.)

    def test_rest_and_step_clock(self):
        g = straight()
        self.assertEqual(g.header()["dt"],DT)
        self.assertEqual(DT,.1)
        with mock.patch("physics.integrate",side_effect=AssertionError):
            drive(g,ticks=20)
        c,y = g.cars[0],g.engine.grid.outputs[0]
        self.assertEqual(len(y.path),4)
        self.assertEqual(g.turn,20)
        self.assertAlmostEqual(c["s"],54.)
        self.assertAlmostEqual(sum(y.load),g.machines[0].mass*9.81,places=6)
        for key in ("yaw","pitch","roll","vertical_v","heave","travel"):
            self.assertAlmostEqual(c[key],0.,places=7)
        self.assertEqual(c["stroke_mm"],[0.]*4)

    def test_same_speed_different_grades(self):
        speeds = []
        for grade in (-.12,0.,.12):
            g = straight(36.,grade)
            drive(g,ticks=10)
            speeds.append(g.cars[0]["v"])
            self.assertAlmostEqual(g.engine.grid.bodies[0].v[2],speeds[-1]*math.sin(grade),delta=.04)
        self.assertGreater(speeds[0],speeds[1]+.8)
        self.assertLess(speeds[2],speeds[1]-.8)
        g = straight(grade=-.12)
        drive(g,-.5,ticks=20)
        self.assertAlmostEqual(g.cars[0]["s"],54.,places=4)

    def test_mirror_and_combined_slip(self):
        cars = []
        for sign in (1,-1):
            g = straight(50.)
            drive(g,.4,sign*.02,6)
            y = g.engine.grid.outputs[0]
            for fx,fy,limit in zip(y.fx,y.fy,y.limit):
                self.assertLessEqual(math.hypot(fx,fy),limit+1e-7)
            cars.append(g.cars[0])
        a,b = cars
        self.assertGreater(a["wheel_load"][1],a["wheel_load"][0])
        self.assertGreater(a["yaw_rate"],.1)
        self.assertGreater(a["roll"],.005)
        for field in ("s","v","pitch","heave"):
            self.assertAlmostEqual(a[field],b[field])
        for field in ("left","yaw","yaw_rate","roll","lateral_v"):
            self.assertAlmostEqual(a[field],-b[field])
        for field in ("wheel_speed","wheel_load","slip_ratio","stroke_mm"):
            self.assertEqual(a[field],[b[field][j^1] for j in range(4)])

    def test_brake_lock_and_power_spin(self):
        g = straight(75.)
        drive(g,-1.,ticks=3)
        c = g.cars[0]
        # A loaded front tyre can still turn during the initial dive.
        # Check forward load transfer first, then demand sustained lock.
        self.assertGreater(c["pitch"],.002)
        self.assertGreater(c["wheel_load"][0],c["wheel_load"][2])
        self.assertLess(c["slip_ratio"][0],-.08)
        for _ in range(5):
            if c["wheel_speed"][:2]==[0.,0.]:
                break
            drive(g,-1.)
        self.assertGreater(c["v"],30.)
        self.assertEqual(c["wheel_speed"][:2],[0.,0.])
        self.assertEqual(c["slip_ratio"][:2],[-1.,-1.])
        self.assertGreater(c["wheel_load"][0],c["wheel_load"][2])
        g = straight()
        drive(g,1.,ticks=7)
        c,y = g.cars[0],g.engine.grid.outputs[0]
        self.assertGreater(c["slip_ratio"][2],.5)
        self.assertLess(abs(c["slip_ratio"][0]),.02)
        self.assertGreater(y.work[2],y.work[0])
        self.assertGreater(g.rubber[0].skin[2],g.rubber[0].skin[0])
        self.assertGreater(c["wheel_load"][2],c["wheel_load"][0])

    def test_axle_grip_governs_yaw_and_single_wheel_spin(self):
        rates = []
        for grip in ((.43,.43,1.,1.),(1.,)*4,(1.,1.,.43,.43),(1.,1.,.30,1.)):
            g = straight(40.)
            for _ in range(6):
                g.rubber[0].grip[:] = grip
                drive(g,.1,.052)
            rates.append(g.cars[0]["yaw_rate"])
        self.assertLess(rates[0],.7*rates[1])
        self.assertGreater(rates[2],1.5*rates[1])
        self.assertGreater(g.cars[0]["wheel_speed"][2],g.cars[0]["wheel_speed"][3])
        self.assertNotEqual(g.rubber[0].life[2],g.rubber[0].life[3])

    def test_springs_change_floor_loading_and_loads_compress_springs(self):
        results = []
        for factor in (.40,.48,1.,2.):
            g = straight(76.)
            g.engine.grid.machines[0].spring *= factor
            drive(g,ticks=12)
            c,y = g.cars[0],g.engine.grid.outputs[0]
            results.append((c["heave"],sum(y.gap),y.front+y.rear,c["v"]))
        very_soft,soft,normal,stiff = results
        self.assertGreater(very_soft[0],soft[0])
        self.assertGreater(soft[0],normal[0])
        self.assertGreater(normal[0],stiff[0])
        self.assertLess(soft[1],stiff[1])
        self.assertLess(soft[2],normal[2])
        self.assertLess(normal[2],stiff[2])
        self.assertLess(very_soft[2],soft[2])
        self.assertGreater(stiff[2],very_soft[2]*1.15)
        self.assertAlmostEqual(stiff[3],soft[3],delta=.03)
        g = straight(76.)
        g.engine.grid.machines[0].floor = 0.
        drive(g,ticks=12)
        self.assertLess(g.cars[0]["heave"],normal[0])

    def test_airborne_landing_and_floor_reaction(self):
        g = straight(40.)
        g.cars[0]["energy_kj"] = 400.
        drive(g)
        b = g.engine.grid.bodies[0]
        b.p[2] += .4
        for w in b.wheel:
            w.z += .4
        f = drive(g,-.2)
        y,c = g.engine.grid.outputs[0],g.cars[0]
        self.assertEqual(y.lifted,16)
        self.assertLess(c["vertical_v"],-.9)
        self.assertGreater(min(f["cars"][0]["wheel_z"]),.25)
        self.assertEqual(c["wheel_load"],[0.]*4)
        self.assertEqual(list(y.fx)+list(y.fy)+list(y.work),[0.]*12)
        self.assertEqual(c["regen_kw"],0.)
        drive(g,ticks=2)
        self.assertGreater(y.bottom,0.)
        self.assertGreater(sum(y.load),2*g.machines[0].mass*9.81)
        drive(g,ticks=15)
        self.assertAlmostEqual(sum(x*x for x in b.q),1.,places=12)
        self.assertLess(abs(c["vertical_v"]),.02)
        self.assertLess(abs(c["heave"]),.02)
        self.assertEqual(f["cars"][0]["wheel_load"],[0.]*4)

    def test_rollover_requires_an_inverted_ground_strike(self):
        g = straight(31.)
        drive(g)
        b = g.engine.grid.bodies[0]
        angle = 1.68
        b.q[:] = (math.cos(angle/2),math.sin(angle/2),0.,0.)
        b.p[2] = 1.28
        for j,w in enumerate(b.wheel):
            w.z = b.p[2]+(.81 if j%2==0 else -.81)*math.sin(angle)-g.engine.grid.machines[0].height*math.cos(angle)
        drive(g)
        self.assertTrue(g.driver_active(0))
        self.assertEqual(g.cars[0]["wheel_load"],[0.]*4)
        for _ in range(5):
            if g.done:
                break
            drive(g)
        self.assertTrue(g.done)
        self.assertEqual(g.cars[0]["reason"],"rollover")
        self.assertEqual([g.cars[0][k] for k in ("fy_front","fy_rear","ay")],[0.]*3)
        self.assertGreater(b.p[2],.9)
        self.assertEqual(list(b.v)+list(b.w),[0.]*6)

    def test_rollover_timing_retirement_and_outstanding_penalties(self):
        for ticket,flag,reason in [(False,"RETIRED","rollover"),(True,"BLACK","unserved_penalty")]:
            g = DirectRace(2,0,[PRESETS[0]]*2,track="shanghai",physics=RIGID,mode="short")
            c = g.cars[0]
            if ticket:
                g.stewards.issue(0,"rear_end","DRIVE_THROUGH")
            c.update(s=g.length-.5,passed=len(g.checkpoints),roll=1.68,heave=-.62,v=29.)
            f = g.step({})
            self.assertIn("rollover",f["telemetry"][0]["reasons"])
            self.assertEqual((c["flag"],c["reason"],c["v"],c["completed"]),(flag,reason,0.,0))
            self.assertGreater(c["s"],g.length)
            self.assertFalse(g.crossings)
            self.assertNotIn(0,g.withdrawn)
            self.assertTrue(c["ghost"])
            self.assertFalse(g.driver_active(0))
            self.assertEqual(g.control.state()["incidents"],[])
            self.assertEqual(c["wheel_speed"],[0.]*4)
            self.assertGreater(c["roll"],math.pi/2)
            after = g.step({})
            for field in ("s","roll","pitch","heave","wheel_z","wheel_angle"):
                self.assertEqual(f["cars"][0][field],after["cars"][0][field])

    def test_kerb_and_wall_do_not_reset_the_chassis(self):
        g = straight(44.,left=7.6)
        f = drive(g,.1)
        self.assertTrue(f["telemetry"][0]["kerb"])
        hubs = f["cars"][0]["wheel_z"]
        self.assertGreater(hubs[0],hubs[1]+.003)
        g = straight(41.,left=7.1)
        # With the nominal two-metre car the wall at 8.2 m limits the CG to 7.2 m.
        g.engine.grid.machines[0].width = g.cars[0]["width"] = 2.
        g.cars[0]["lateral_v"] = 5.
        g.walls = [7.2]*len(g.rows)
        f = drive(g)
        self.assertIn("wall",f["telemetry"][0]["reasons"])
        self.assertGreater(g.cars[0]["aero_damage"],0.)
        self.assertLess(g.cars[0]["v"],41.)
        self.assertGreater(max(g.cars[0]["stroke_mm"]),0.)
        drive(g)
        self.assertLessEqual(g.cars[0]["left"],7.2)
        self.assertAlmostEqual(g.engine.grid.bodies[0].s,g.cars[0]["s"])

    def test_original_contact_model_holds_the_trailing_car(self):
        g = straight(24.,n=2,legacy=True)
        g.cars[1].update(v=54.,s=47.)
        for _ in range(3):
            f = drive(g)
            self.assertIn("contact",f["telemetry"][1]["reasons"])
            front,rear = g.cars
            self.assertGreater(front["s"]-rear["s"],5.)
            self.assertLessEqual(rear["v"],front["v"])

    def test_rigid_separation_releases_the_trailing_car(self):
        g = straight(24.,n=2)
        g.cars[1].update(v=54.,s=47.)
        frame = drive(g)
        front,rear = frame["cars"]
        self.assertIn("contact",frame["telemetry"][1]["reasons"])
        self.assertEqual(front["part_damage"][:2],[0.,1.])
        self.assertEqual(rear["part_damage"][:2],[1.,0.])
        self.assertGreater(front["v"],24.)
        self.assertAlmostEqual(front["v"]+rear["v"],78.,delta=.9)
        self.assertEqual(rear["fragments"][0]["part"],"front_wing")
        for _ in range(2):
            frame = drive(g)
            self.assertNotIn("contact",frame["telemetry"][1]["reasons"])
            front,rear = frame["cars"]
            self.assertGreater(front["s"]-rear["s"],5.394)
            self.assertLess(rear["v"],front["v"])
        self.assertEqual(sum("other" in r for r in g.control.reviews),1)

    def test_straight_uses_power_and_drag_instead_of_96(self):
        peaks = []
        for legacy in (True,False):
            g = straight(94.,preset=1,legacy_speed=legacy)
            samples = []
            for _ in range(250):
                drive(g,1.,boost=1)
                samples.append(g.cars[0]["v"])
            peaks.append(max(samples))
        self.assertEqual(peaks[0],96.)
        self.assertGreater(peaks[1],96.1)
        self.assertLess(peaks[1],100.)
        g = straight(128.,preset=1)
        drive(g)
        self.assertLessEqual(max(p[2] for p in g.engine.grid.outputs[0].path),120.)

    def test_fast_contact_keeps_post_impact_speed(self):
        g = straight(100.,n=2,preset=1)
        g.cars[1].update(s=48.2,v=108.)
        drive(g)
        self.assertEqual(g.engine.grid.hits,1)
        front,rear = g.cars
        self.assertGreater(front["v"],100.)
        self.assertGreater(rear["v"],96.)
        self.assertLess(front["v"]+rear["v"],208.)

    def test_fast_spin_with_tilt(self):
        for rate in (-22.,22.):
            g = straight(3.)
            g.cars[0].update(yaw_rate=rate,roll=.04,pitch=.06)
            for _ in range(60):
                drive(g,.1,.3)
                self.assertLess(abs(g.cars[0]["yaw_rate"]),abs(rate))
            self.assertLess(abs(g.cars[0]["yaw_rate"]),1.)

    def test_speed_rule_replay_compatibility(self):
        for legacy,old_spin in ((True,True),(False,True),(False,False)):
            g = DirectRace(1,0,mode="short",legacy_speed=legacy,legacy_spin=old_spin)
            self.assertEqual(bool(g.engine.grid.rules.stable_spin),not old_spin)
            log = recording.Recorder(g,["fixture"],actions_only=True)
            g.sample_stride = log.stride
            while not g.done and g.turn<200:
                frame = g.step({0:g.decode(0,"D 0 0 0 2")})
                log.append(frame,g.turn,g.done)
            self.assertTrue(g.done)
            log.doc["result"] = g.result()
            self.assertEqual(log.doc["header"].get("speed_rule"),None if legacy else 2)
            self.assertEqual(verify(log.doc),g.turn)
            self.assertEqual(log.doc["header"].get("spin_rule"),None if old_spin else 1)
            for invalid in (0,True,1.,2,None) + ((1,) if legacy else ()):
                bad_doc = copy.deepcopy(log.doc)
                bad_doc["header"]["spin_rule"] = invalid
                with self.assertRaisesRegex(ValueError,"spin rule"):
                    verify(bad_doc)
            for bad in [1,True,2.,None]:
                log.doc["header"]["speed_rule"] = bad
                with self.assertRaisesRegex(ValueError,"speed rule"):
                    verify(log.doc)
        self.assertEqual(DirectQ(1,0,track="monza",stage="Q").header()["speed_rule"],2)
        self.assertNotIn("speed_rule",straight(model=VEHICLE_5).header())

    def test_deployment_and_regeneration_limits(self):
        g = DirectRace(1,0,[PRESETS[0]],mode="short",physics=RIGID,allowance=[1.])
        c = g.cars[0]
        c.update(v=45.,energy_kj=200.)
        drive(g,.9,boost=1)
        self.assertGreater(c["deployment_kw"],0.)
        self.assertGreaterEqual(c["allowance_kj"],0.)
        self.assertAlmostEqual(c["energy_kj"]-199.,c["allowance_kj"])
        self.assertAlmostEqual(c["deployment_kw"]*DT,200.-c["energy_kj"])
        g = DirectRace(1,0,[PRESETS[0]],mode="short",physics=RIGID,recharge=True)
        c = g.cars[0]
        c.update(v=45.,energy_kj=300.,recharge_left_kj=.5)
        drive(g,-.2)
        self.assertAlmostEqual(c["energy_kj"],300.5)
        self.assertEqual(c["recharge_left_kj"],0.)
        drive(g,-.2)
        self.assertEqual(c["regen_kw"],0.)

    def test_deferred_pit_rulings_survive_vehicle_publication(self):
        for lead in (0,1):
            for level,lap in ((5,0),(DRIVE,9)):
                with self.subTest(lead=lead,level=level):
                    g = DirectRace(2,0,physics=RIGID,track="shanghai",mode="short")
                    g.turn = 500
                    line = (lap+1)*g.length
                    for i,c in enumerate(g.cars):
                        c.update(s=line+g.entry-(1 if i==lead else 14),v=18.,left=g.side*4.8,
                                 splits=[14.,37.],completed=lap,lap=lap+1)
                        c["passed"] = sum(cp["s"]<=c["s"] for cp in g.checkpoints)
                        g.pits[i].update(request=3,phase="COMMITTED",line=line)
                    follower = 1-lead
                    g.stewards.deferred[lead] = [(follower,dict(level=level,id=1))]
                    g.step({i:g.decode(i,"D 0 0 0 3") for i in (0,1)})
                    self.assertEqual(g.cars[lead]["lane"],"IN")
                    c,t = g.cars[follower],g.stewards.tickets[follower][0]
                    self.assertEqual(c["strikes"],1)
                    if level==DRIVE:
                        self.assertEqual((t["status"],c["finish_adjustment_s"],c["reason"]),
                                         ("CONVERTED",25,"unsafe_pit_crossing"))
                        continue
                    self.assertEqual((t["status"],c["penalty_s"],c["reason"]),("PENDING",5,"pit_line"))
                    for _ in range(500):
                        if c["lane"]=="OUT":
                            break
                        g.step({follower:g.decode(follower,"D 0 0 0 3")})
                    self.assertEqual((c["lane"],t["status"],c["penalty_s"]),("OUT","SERVED",0))

    def test_pit_accounting_marker_and_legacy_replays(self):
        for live in (False,True):
            g = DirectRace(1,0,mode="short",physics=RIGID)
            self.assertTrue(g.live_pit_penalties)
            if not live:
                g.live_pit_penalties = False
            log = recording.Recorder(g,["fixture"],actions_only=True)
            g.sample_stride = log.stride
            while not g.done and g.turn<200:
                frame = g.step({0:g.decode(0,"D 0 0 0 2")})
                log.append(frame,g.turn,g.done)
            self.assertTrue(g.done)
            log.doc["result"] = g.result()
            self.assertEqual(log.doc["header"].get("pit_accounting"),1 if live else None)
            self.assertEqual(verify(log.doc),g.turn)
        self.assertNotIn("pit_accounting",DirectRace(1,0,physics=RIGID,penalties=False).header())

    def test_pit_speed_is_charged_at_the_line_before_takeover(self):
        for track in IDS:
            for delta,expected in [(-1.,[]),(1.,[5]),(3.,[10]),(6.,[DRIVE]),(10.,[STOP])]:
                with self.subTest(track=track,extra_mps=delta):
                    g = DirectRace(1,0,[PRESETS[0]],physics=RIGID,track=track,mode="short")
                    g.turn = 500
                    c = g.cars[0]
                    g.pits[0].update(request=3,phase="COMMITTED",line=g.length)
                    c.update(s=g.length+g.entry-.6,left=g.stewards.geometry["entry_left"]*.88,
                             v=g.cap+delta,gear=2)
                    c["passed"] = sum(cp["s"]<=c["s"] for cp in g.checkpoints)
                    g.step({0:dict(pedal=0.,steer=0.,boost=0,pit=3)})
                    self.assertEqual(c["lane"],"IN")
                    levels = [t["seconds"] if t["type"]=="TIME" else t["type"] for t in g.stewards.tickets[0]]
                    self.assertEqual(levels,expected)

    def test_qualifying_and_race_share_only_appropriate_reviews(self):
        q = DirectQ(2,0,track="shanghai",stage="Q",physics=RIGID)
        r = DirectRace(2,0,mode="gp",physics=RIGID)
        for key,value in (("blue_review",1),("weaving_review",3),("pair_review",1),("braking_review",2)):
            self.assertNotIn(key,q.header())
            self.assertEqual(r.header()[key],value)
        for g in (q,r):
            self.assertEqual(g.header()["blue_collision"],"blue-pair-air-1")
            self.assertTrue(g.header()["finish_review"])
            self.assertEqual(g.header()["physics"],RIGID)
            self.assertIsNotNone(g.control.duels)
        self.assertEqual(q.decode(0,"D .1 -.1 0 0 1")["q"],1)
        with self.assertRaises(ValueError):
            r.decode(0,"D nan 0 0 0")

    def test_observation_and_playback_buffers_are_separate(self):
        for game in (DirectSprint(1,0,physics=RIGID),DirectRace(2,0,mode="short",physics=RIGID)):
            drive(game,.7,ticks=3)
            obs = json.loads(game.encode(0))
            c = obs["car"]
            self.assertIn("vertical_v",c)
            for key in ("wheel_load","stroke_mm","wheel_speed","slip_ratio","slip_angle"):
                self.assertEqual(len(c[key]),4)
            for key in ("wheel_angle","wheel_z","wheel_grip"):
                self.assertNotIn(key,c)
            if game.multi:
                self.assertNotIn("wheel_speed",obs["cars"][1])
            before = game.frame()
            snapshot = copy.deepcopy(before)
            drive(game,.6,ticks=3)
            self.assertEqual(snapshot,before)
            self.assertNotEqual(snapshot["cars"][0]["wheel_angle"],game.frame()["cars"][0]["wheel_angle"])

    def test_wet_replay_and_tamper_detection(self):
        g = SurfaceRace(1,0,[PRESETS[0]],physics=RIGID,mode="short",weather="lasting")
        log = recording.Recorder(g,["fixture"],actions_only=True)
        g.sample_stride = log.stride
        while not g.done and g.turn<200:
            frame = g.step({0:g.decode(0,"D 0 0 0 6")})
            log.append(frame,g.turn,g.done)
        self.assertTrue(g.done)
        self.assertEqual(g.cars[0]["compound"],"WET")
        log.doc["result"] = g.result()
        replay = json.loads(json.dumps(log.doc,allow_nan=False))
        self.assertEqual(verify(replay,expand=True),g.turn)
        self.assertEqual(len(replay["frames"]),g.turn+1)
        self.assertEqual(replay["frames"][1]["surface"]["water"],1.)
        self.assertEqual(verify(replay),g.turn)
        replay["frames"][1]["cars"][0]["wheel_angle"][1] += 1.
        with self.assertRaisesRegex(ValueError,"state mismatch"):
            verify(replay)
