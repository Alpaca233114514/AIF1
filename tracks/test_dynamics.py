import unittest
from game import Game, DT, IDS
from grand_prix import GrandPrix
from drivers.pace import race_line


class DynamicsTests(unittest.TestCase):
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
        g=Game(2,0)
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
            g=GrandPrix(1,0,track=track,mode="short")
            c=g.cars[0]
            g.turn=500
            c.update(s=g.length+g.entry-1,passed=len(g.checkpoints),left=-3.,
                     splits=[15.,30.],v=g.cap)
            g.pits[0]["request"]=3
            stopped=0
            for _ in range(500):
                old=c.copy()
                g.step({0:g.decode(0,"96 -3")})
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
            for plan in (True,False):
                g=Game(1,seed)
                c=g.cars[0]
                while not g.done:
                    v,left,b=race_line(g.observe(0),.986) if plan else (96,0,1)
                    g.step({0:dict(v=v,left=left,boost=b)})
                    self.assertTrue(0<=c["energy_kj"]<=800)
                self.assertIsNotNone(c["finish"])
                times.append(c["finish"])
            self.assertLess(*times)
