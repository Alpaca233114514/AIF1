import unittest
import steering
from copy import deepcopy
from race import Live, keyboard
from workshop import PRESETS
from game import Game, DT, IDS
from grand_prix import GrandPrix
from tyres import Tyres
from drivers.pace import race_line, RacingLine


class DynamicsTests(unittest.TestCase):
    def test_clamp_keeps_numeric_boundaries(self):
        from dynamics import clamp
        for value in (-2., -0., 0, .25, 1., 2., float("nan")):
            for lo,hi in ((0.,1.),(-1.,0.),(0.,0.),(1.,-1.)):
                self.assertEqual(repr(clamp(value,lo,hi)),repr(max(lo,min(hi,value))))

    def test_rejected_tick_does_not_change_steering_or_brake_history(self):
        live = Live([], ["P1", "P2"], 2, 0, mode="short")
        clean = Live([], ["P1", "P2"], 2, 0, mode="short")
        idle = dict(gas=False, brake=False, left=False, right=False, boost=False)
        turn = dict(idle, left=True, brake=True)
        for pit in (-1, 5, True, 1.5):
            with self.assertRaises(ValueError):
                live.tick([turn, dict(idle, pit=pit)])
            self.assertEqual(live.controls, clean.controls)
            self.assertEqual(live.game.turn, 0)
        retry = [dict(idle, left=True), idle]
        self.assertEqual(live.tick(retry), clean.tick(retry))

    def test_slide_heat_and_wear_stay_on_the_sliding_axle(self):
        normal,front,rear = Tyres(2),Tyres(2),Tyres(2)
        for tyres,slip in ((normal,(0.,0.)),(front,(.5,0.)),(rear,(0.,.5))):
            tyres.update(3.,30.,0.,0.,slip,False,1.,1.,[2000.]*4)
        for i in range(4):
            hot,cool = (front,rear) if i<2 else (rear,front)
            self.assertEqual(cool.skin[i],normal.skin[i])
            self.assertEqual(cool.life[i],normal.life[i])
            self.assertGreater(hot.skin[i],normal.skin[i])
            self.assertLess(hot.life[i],normal.life[i])

    def test_low_speed_yaw_impulse_and_timestep(self):
        def circle(h):
            c = {"wheel_load":[1.]*4}
            steering.reset_turn(c)
            side = left = 0.
            for _ in range(round(3/h)):
                rate = c["yaw_rate"]
                next_side,*_ = steering.turn(c,3.,side,-left,1/30,1/30,9.81*.96,9.81*1.04,h,combined=True)
                moment = steering.A*c["fy_front"]-steering.B*c["fy_rear"]
                self.assertAlmostEqual(c["yaw_rate"]-rate,h*moment/steering.INERTIA)
                left += (side+next_side)*h*.5
                side = next_side
            self.assertLess(abs(left),.01)
            self.assertAlmostEqual(c["yaw_rate"],.1,delta=.002)
            return c["yaw_rate"]
        self.assertAlmostEqual(circle(.025),circle(.0125),delta=.001)

    def test_reversal_marks_only_the_saturated_axle(self):
        for speed,ticks,axle in ((30.,10,"front"),(40.,12,"rear")):
            g = GrandPrix(1,0,track="shanghai",mode="short")
            g.turn = 10
            c = g.cars[0]
            c.update(s=3700.,v=speed,left=0.,passed=39)
            for t in range(ticks):
                g.step({0:dict(v=0.,left=9. if t<8 else -9.)})
            self.assertGreater(c["slip"],0)
            self.assertGreater(c["slides"],0)
            self.assertGreater(c["slip_"+axle],.1)
            self.assertEqual(c["slip_rear" if axle=="front" else "slip_front"],0.)

    def test_curvature_alone_does_not_cause_tyre_slip(self):
        g = Game(1,0,track="shanghai")
        c = g.cars[0]
        c.update(s=3700.,left=0.,v=55.,passed=39)
        for row in g.rows:
            row[8] = .02
        g.straights = [False]*len(g.rows)
        f = g.step({0:dict(v=96.,left=0.)})
        self.assertEqual(c["slip"],0.)
        self.assertLess(f["telemetry"][0]["scrub"],2.)

    def test_drive_and_brake_share_steering_grip(self):
        c = dict(yaw_rate=0.,steer=.5,fy_front=0.,fy_rear=0.)
        def forces(x):
            fa,ra,*_ = steering.tyres(c,30.,-.5,10.,10.,.025,x)
            return fa,ra
        coast = forces(0.)
        drive = forces(10.)
        brake = forces(-20.)
        self.assertEqual(drive[0],coast[0])
        self.assertLess(drive[1],coast[1])
        self.assertLess(brake[0],coast[0])
        self.assertLess(brake[1],coast[1])

    def test_analog_range_and_steering_lag(self):
        for speed in (100,200,300):
            offsets = []
            for axis in (0.,.25,.5,.75,1.):
                g = Game(1,0,track="shanghai")
                c = g.cars[0]
                c.update(s=3700.,left=0.,v=speed/3.6,passed=39)
                for _ in range(10):
                    g.step({0:keyboard(c,dict(gas=1,brake=0,left=axis,right=0,boost=False))})
                offsets.append(c["left"])
            self.assertTrue(all(b-a>.35 for a,b in zip(offsets,offsets[1:])))
            self.assertGreater(c["yaw"],0)
            g.step({0:keyboard(c,dict(gas=1,brake=0,left=0,right=1,boost=False))})
            self.assertLess(c["yaw_rate"],0)
            self.assertGreater(c["lateral_v"],0)

    def test_live_stick_release_holds_line_until_next_input(self):
        for speed in (30,100,200,300):
            for direction in (-1,1):
                live = Live([],["P1"],1,0)
                car = live.game.cars[0]
                car.update(s=3700.,left=0.,v=speed/3.6,passed=39)
                def step(axis):
                    keys = dict(gas=0.,brake=0.,left=max(axis,0.),right=max(-axis,0.),boost=False)
                    return live.tick([keys])["frame"]["actions"][0]
                for _ in range(5):
                    step(direction*.5)
                held = car["left"]
                self.assertGreater(direction*held,.2)
                for _ in range(20):
                    step(0.)
                    self.assertLess(abs(car["left"]-held),.35)
                self.assertAlmostEqual(car["left"],held,delta=.02)
                before = car.copy()
                action = step(-direction*.5)
                self.assertLess(direction*(action["left"]-before["left"]),0.)
                self.assertIsNone(live.held_lines[0])
                step(0.)
                live.reset(1)
                self.assertEqual(live.held_lines,[None])

    def test_live_digital_turn_and_trail_brake(self):
        offsets = []
        for speed in (100,200,300):
            live = Live([],["P1"],1,0)
            c = live.game.cars[0]
            c.update(s=3700.,left=0.,v=speed/3.6,passed=39)
            def step(gas,brake):
                keys = dict(gas=gas,brake=brake,left=True,right=False,boost=False)
                return live.tick([keys])["frame"]
            for _ in range(10):
                step(True,False)
            offsets.append(c["left"])
            pressure = [step(False,i==0)["telemetry"][0]["brake"] for i in range(5)]
            self.assertTrue(all(a>b for a,b in zip(pressure,pressure[1:])))
            self.assertEqual(live.controls[0][1],0.)
            self.assertLess(pressure[-1],.01)

        self.assertGreater(offsets[0],offsets[1])
        self.assertGreater(offsets[1],offsets[2])

    def test_restart_off_track_with_spent_tyres(self):
        g = GrandPrix(1,0,[PRESETS[0]],mode="short")
        c = g.cars[0]
        c.update(s=3700.,left=-8.6,v=0.,passed=39)
        g.rubber[0].life = [0.]*4
        g.rubber[0].refresh()
        for _ in range(20):
            g.step({0:dict(v=40.,left=0.)})
        self.assertGreater(c["v"],1.)
        self.assertGreater(c["left"],-8.6)

    def test_axle_loads_and_bumps(self):
        def run(part,key,value):
            d = deepcopy(PRESETS[0])
            d[part][key] = value
            g = Game(1,0,[d],track="shanghai")
            c = g.cars[0]
            c.update(s=520.,left=0.,v=55.)
            for _ in range(5):
                g.step({0:dict(v=96.,left=-3.)})
            return c
        f = run("front_wing","angle",35)
        r = run("rear_wing","angle",40)
        self.assertGreater(f["aero_front"],r["aero_front"])
        self.assertLess(f["aero_rear"],r["aero_rear"])
        self.assertNotAlmostEqual(f["yaw_rate"],r["yaw_rate"])
        a,b = [run("suspension","damping",v) for v in (.3,.9)]
        self.assertNotAlmostEqual(a["aero_rear"],b["aero_rear"])
        self.assertNotAlmostEqual(a["left"],b["left"])

    def test_archived_steering(self):
        g = Game(1,0,track="shanghai",physics="grip-4")
        c = g.cars[0]
        c.update(s=3700.,left=0.,v=300/3.6,passed=39)
        for _ in range(10):
            g.step({0:keyboard(c,dict(gas=True,brake=False,left=True,right=False,boost=False))})
        self.assertNotIn("yaw",c)
        self.assertAlmostEqual(c["left"],2.733325296567249)

    def test_shanghai_racing_line(self):
        g=Game(1,0)
        plan=RacingLine(g.observe(0),.986)
        c=g.cars[0]
        outside=inside=exit_offset=None
        trail=[]
        apex=[]
        for _ in range(1500):
            v,left,b=race_line(g.observe(0),.986,plan)
            frame=g.step({0:dict(v=v,left=left,boost=b)})
            t=frame["telemetry"][0]
            if 4765<c["s"]<4793:
                trail.append((t["brake"],abs(c["steer"])))
            if 4620<c["s"]<4660:
                outside=c["left"]
            if 4796<c["s"]<4802:
                inside=c["left"]
                self.assertTrue(t["kerb"])
                self.assertAlmostEqual(c["v"],v,delta=.1)
                apex.append((c["v"],t))
                if t["brake"]:
                    self.assertIn("driver",t["reasons"])
                else:
                    self.assertGreater(t["throttle"],0.)
                    self.assertNotIn("driver",t["reasons"])
                self.assertFalse({"off","guard","edge","saturation"} & set(t["reasons"]))
            if c["s"]>=4860:
                exit_offset=c["left"]
                self.assertGreater(t["throttle"],.5)
                break
        # 最低速采样步可能已经补油抵消侧滑损失。 Scrub can still slow the car on the throttle pickup tick.
        slowest = min(range(len(apex)),key=lambda i:apex[i][0])
        self.assertGreaterEqual(slowest,1)
        self.assertTrue(all(t["brake"]>0 for _,t in apex[:slowest]))
        speed,trace = apex[slowest]
        if not trace["brake"]:
            self.assertGreater(trace["throttle"],0.)
            self.assertLess(apex[slowest-1][0]-speed,DT*(trace["resist"]+trace["scrub"]))
            self.assertTrue(all(not t["brake"] for _,t in apex[slowest:]))
        self.assertGreater(len(trail),7)
        self.assertGreater(trail[0][0]-trail[-1][0],.3)
        self.assertGreater(trail[-1][1]-trail[0][1],.12)
        self.assertTrue(all(brake>0 and angle>0 for brake,angle in trail))
        self.assertGreater(outside,3)
        self.assertLess(inside,-7)
        self.assertGreater(exit_offset,inside+3)
        self.assertEqual(c["misses"],0)
        self.assertNotIn("layout",g.observe(0))

    def test_straight_pull_out(self):
        g=Game(2,0)
        plan=RacingLine(g.observe(1),.986)
        a,b=g.cars
        a.update(s=3800.,v=65.,left=0.,passed=39)
        b.update(s=3750.,v=74.,left=0.,passed=39)
        for step in range(45):
            v,left,boost=race_line(g.observe(1),.986,plan)
            frame=g.step({0:dict(v=65.,left=0.),1:dict(v=v,left=left,boost=boost)})
            if not step:
                self.assertGreaterEqual(abs(left),2.6)
            if abs(a["s"]-b["s"])<5.394:
                self.assertGreaterEqual(abs(b["left"]),2.)
            self.assertNotIn("traffic",frame["telemetry"][1]["reasons"])
        self.assertGreater(b["s"],a["s"]+5.394)
        self.assertFalse(g.control.yellow)

    def test_wheel_telemetry(self):
        g=Game(1,0)
        c=g.cars[0]
        c.update(s=70.,left=0.,v=40.)
        for target in (96,0,40):
            old=c["v"]
            frame=g.step({0:g.decode(0,f"{target} 0")})
            t=frame["telemetry"][0]
            self.assertEqual(frame["actions"][0]["v"],target)
            self.assertNotIn("telemetry",g.observe(0))
            for key in ("throttle","brake"):
                self.assertTrue(0<=t[key]<=1)
            if target==96:
                self.assertGreater(t["throttle"],.99)
                self.assertEqual(t["brake_n"],0)
            elif target==0:
                self.assertIn("driver",t["reasons"])
                self.assertGreater(t["brake"],.99)
                self.assertEqual(t["throttle"],0)
                self.assertAlmostEqual((old-c["v"])/DT,t["brake_n"]/800+t["resist"]+t["scrub"],delta=.001)

    def test_vsc_keeps_command_and_reports_intervention(self):
        g=Game(2,0,physics="grip-3")
        g.control.minimum=3
        g.cars[0].update(s=70.,v=40.)
        frame=g.step({0:g.decode(0,"96 0")})
        self.assertEqual(frame["actions"][0]["v"],96)
        self.assertIn("vsc",frame["telemetry"][0]["reasons"])
        self.assertNotIn("driver",frame["telemetry"][0]["reasons"])
        self.assertEqual(g.cars[0]["v"],22)

    def test_steering_needs_motion(self):
        g = Game(1,0)
        c = g.cars[0]
        c.update(s=70.,left=0.)
        g.step({0:g.decode(0,"0 4")})
        self.assertEqual((c["left"],c["travel"]),(0.,0.))
        c["v"]=40.
        g.step({0:g.decode(0,"40 4")})
        self.assertTrue(0<c["left"]<.1)
        self.assertGreater(c["steer"],0.)
        self.assertGreater(c["travel"],c["s"]-70)
        for _ in range(4):
            g.step({0:g.decode(0,"40 4")})
        before=c["left"]
        g.step({0:g.decode(0,"40 -4")})
        self.assertGreater(c["left"],before)

    def test_energy_and_pull_out(self):
        g = Game(2,0)
        a,b = g.cars
        a.update(s=136.,left=2.,v=54.)
        b.update(s=100.,left=-2.,v=54.)
        g.step({0:g.decode(0,"96 2 1"),1:g.decode(1,"96 -2 1")})
        self.assertTrue(a["straight"] and b["straight"])
        self.assertFalse(a["overtake"])
        self.assertTrue(b["overtake"])
        self.assertGreater(b["v"],a["v"])
        self.assertAlmostEqual(800-b["energy_kj"],DT*b["deployment_kw"])
        a["s"] = b["s"]-10
        g.step({1:g.decode(1,"96 -2 1")})
        self.assertEqual(b["attack_ticks"],14)
        low=b["energy_kj"]
        g.step({1:g.decode(1,"0 -2 1")})
        self.assertFalse(b["straight"] or b["overtake"])
        self.assertGreater(b["energy_kj"],low)
        self.assertAlmostEqual(b["energy_kj"]-low,DT*b["regen_kw"])

    def test_pit_sweep_and_standing_start(self):
        for track in IDS:
            g=GrandPrix(1,0,track=track,mode="short",physics="grip-13")
            c=g.cars[0]
            g.turn=500
            c.update(s=g.length+g.entry-1,passed=len(g.checkpoints),left=-3.,
                     splits=[15.,30.],v=g.cap)
            g.pits[0]["request"]=3
            stopped=0
            for _ in range(500):
                old=c.copy()
                g.step({0:g.decode(0,f"{g.cap} -3")})
                stopped+=c["lane"]=="SERVICE"
                self.assertLess(abs(c["left"]-old["left"]),.9)
                self.assertLessEqual(c["v"]-old["v"],1.16)
                self.assertLessEqual(old["v"]-c["v"],2.01)
                self.assertLessEqual(c["v"],g.cap+.01)
                if c["lane"]=="TRACK":
                    break
            self.assertEqual((c["lane"],stopped,c["stops"]),("TRACK",25,1))

    def test_braking_beats_full_throttle(self):
        for seed in range(len(IDS)):
            times=[]
            for planned in (True,False):
                g=Game(1,seed)
                plan=RacingLine(g.observe(0),.986) if planned else None
                c=g.cars[0]
                while not g.done:
                    v,left,b=race_line(g.observe(0),.986,plan) if plan else (96,0,1)
                    g.step({0:dict(v=v,left=left,boost=b)})
                    self.assertTrue(0<=c["energy_kj"]<=800)
                self.assertIsNotNone(c["finish"])
                times.append(c["finish"])
            self.assertLess(*times)
