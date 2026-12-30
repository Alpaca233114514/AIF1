import json
import unittest

from arena.recording import Recorder
from direct import DirectQ, DirectRace, DirectSprint
from drivers.ers_passer import ERSPasser
from game import PLAY_TRACKS
from grip20.weather import WeatherRace
from verify import verify
from workshop import PRESETS


def race(n=2, **kw):
    return DirectRace(n,0,[PRESETS[0]]*n,track="monza",mode="short",**kw)


def cross(g, turn, crossings):
    g.turn = turn
    previous = [c.copy() for c in g.cars]
    for i,line,fraction in crossings:
        previous[i]["s"] = line-5*fraction
        g.cars[i]["s"] = line+5*(1-fraction)
        if line % g.length == 0:
            g.cars[i]["completed"] += 1
    g.control.previous = previous
    g.ers.update(g,previous)


class ERSTests(unittest.TestCase):
    def test_protocol(self):
        g = race()
        self.assertEqual(g.decode(0,"D 1 0 1 2"),dict(pedal=1.,steer=0.,boost=1,pit=2))
        for mode in range(4):
            self.assertEqual(g.decode(0,f"E 1 0 {mode} 2")["ers"],mode)
        for bad in ("E 1 0 4 2","E 1 0 -1 2","E 1 0 1.0 2","R 1 0 2 0","D 1 0 2 2"):
            with self.assertRaises(ValueError):
                g.decode(0,bad)
        for old in (race(legacy_ers=True),race(physics="grip-19"),DirectSprint(2,0),DirectQ(2,0,stage="Q",track="monza")):
            self.assertNotIn("ers",old.header())
            with self.assertRaises(ValueError):
                old.decode(0,"E 1 0 3 2"+(" 1" if hasattr(old,"stage") else ""))

    def test_lines_and_observation(self):
        for track in PLAY_TRACKS:
            g = DirectRace(2,0,track=track,mode="gp")
            self.assertTrue(0 < g.ers.line < g.length)
            self.assertEqual(g.ers.version, "ers-3")
            self.assertEqual(len(g.ers.lines), 2)
            obs = json.loads(g.encode(0))
            self.assertEqual(obs["ers"],g.header()["ers"])
            self.assertEqual(obs["car"]["energy_capacity_kj"],800)
            self.assertFalse(obs["car"]["overtake_available"])
            self.assertEqual(obs["car"]["detection_distance"],
                             g.ers.detection_distance(g.cars[0]["s"], g.length))
            g.decode(0, ERSPasser(obs).command(obs))

    def test_detection_and_expiry(self):
        for dt,expected in ((9,True),(10,False),(11,False)):
            g = race(ers_version="ers-1")
            cross(g,100,[(0,g.ers.line,.5)])
            cross(g,100+dt,[(1,g.ers.line,.5)])
            self.assertFalse(g.ers.available(g,1))
            cross(g,200,[(1,g.length,.5)])
            self.assertEqual(g.ers.available(g,1),expected)
            cross(g,1000,[(1,g.length+g.ers.line,.5)])
            cross(g,1100,[(1,2*g.length,.5)])
            self.assertFalse(g.ers.available(g,1))

    def test_chase_window(self):
        for dt,expected in ((9,False),(10,True),(19,True),(20,False)):
            g = race(ers_version="ers-1")
            cross(g,100,[(0,g.ers.line,.5)])
            cross(g,100+dt,[(1,g.ers.line,.5)])
            self.assertFalse(g.ers.chase(g,1))
            cross(g,200,[(1,g.length,.5)])
            self.assertEqual(g.observe(1)["car"]["chase_available"],expected)
            self.assertFalse(g.ers.available(g,1) and expected)
            g.control.vsc = 3
            cross(g,201,[])
            self.assertFalse(any(g.ers.chasing+g.ers.next_chase))

    def test_timing_order_and_interpolation(self):
        g = race(3, ers_version="ers-1")
        line = g.ers.line
        cross(g,100,[(0,line,.9),(1,line,.2)])
        cross(g,110,[(2,line,.8)])
        self.assertEqual(g.ers.pending,[True,False,True])
        cross(g,111,[(1,line,.9)])
        self.assertFalse(g.ers.pending[1])

    def test_ers2_multizone_pit_safe_and_fia_bonus(self):
        g = race(3, allowance=[12800., 12800., 12800.])
        z0, z1 = g.ers.lines
        # 首 25 秒静音期不激活。 First 25 seconds stay inactive.
        cross(g, 100, [(0, z0, .5)])
        cross(g, 105, [(1, z0, .5)])
        self.assertFalse(g.ers.available(g, 1))
        self.assertEqual(g.cars[1]["allowance_kj"], 12800.)
        # 25 秒后过第二区段：P1 在 1.5s 内得 Chase (+200 kJ)，不直接充电池。
        g.cars[1]["energy_kj"] = 400.
        cross(g, 300, [(0, z1, .5)])
        cross(g, 315, [(1, z1, .5)])
        self.assertTrue(g.ers.chase(g, 1))
        self.assertFalse(g.ers.available(g, 1))
        self.assertEqual(g.cars[1]["allowance_kj"], 13000.)
        self.assertEqual(g.cars[1]["energy_kj"], 400.)
        # 同圈下一区段前车 P1 进站不应清空 P0 记录；P2 对仍在赛道上的 P0 判定 <1s 得 Overtake (+500 kJ)。
        g.cars[0]["completed"] = g.cars[1]["completed"] = g.cars[2]["completed"] = 1
        cross(g, 500, [(0, g.length + z0, .5)])
        cross(g, 504, [(1, g.length + z0, .5)])
        g.cars[1]["lane"] = "PIT"
        cross(g, 508, [(2, g.length + z0, .5)])
        self.assertTrue(g.ers.available(g, 2))
        self.assertEqual(g.cars[2]["allowance_kj"], 13300.)
        # 同圈再过下一区段不重复发奖。 Same-lap re-crossing does not double-award.
        cross(g, 600, [(0, g.length + z1, .5)])
        cross(g, 605, [(2, g.length + z1, .5)])
        self.assertEqual(g.cars[2]["allowance_kj"], 13300.)
        # 升级测试：新圈先拿 Chase (+200)，同圈第二区段追进 <1s 升级 Overtake 只补差额 +300。
        g.cars[0]["completed"] = g.cars[2]["completed"] = 2
        cross(g, 800, [(0, 2 * g.length + z0, .5)])
        cross(g, 815, [(2, 2 * g.length + z0, .5)])
        self.assertEqual(g.cars[2]["allowance_kj"], 13500.)
        cross(g, 900, [(0, 2 * g.length + z1, .5)])
        cross(g, 905, [(2, 2 * g.length + z1, .5)])
        self.assertEqual(g.cars[2]["allowance_kj"], 13800.)

    def test_disable_and_rearm(self):
        g = WeatherRace(2,0,track="monza",mode="short",weather="dry",weather_seed=0)
        g.ers.eligible[0] = True
        g.control.vsc = 5
        self.assertFalse(g.ers.available(g,0))
        cross(g,100,[(0,g.ers.line,.1),(1,g.ers.line,.2)])
        g.control.vsc = 0
        self.assertFalse(any(g.ers.eligible+g.ers.pending))
        g.ers.eligible[0] = True
        for key,value in (("lane","OUT"),("gear",-1),("race_flag","YELLOW"),("ghost",True)):
            c = g.cars[0]
            old = c.get(key)
            c[key] = value
            self.assertFalse(g.ers.available(g,0))
            c[key] = old
        self.assertTrue(g.ers.available(g,0))
        g.film.average = .1
        self.assertFalse(g.ers.available(g,0))
        g.film.average = 0
        g.film.rain = [1.]
        self.assertFalse(g.ers.available(g,0))

    def test_motor_and_single_budget(self):
        def run(mode, eligible=True, speed=88., allowance=800., energy=800., chase=False):
            g = race(1,allowance=[allowance])
            c = g.cars[0]
            c.update(v=speed,energy_kj=energy)
            g.ers.eligible[0] = eligible
            g.ers.chasing[0] = chase
            g.step({0:g.decode(0,f"{mode} 2")})
            self.assertAlmostEqual(c["deployment_kw"]*.1,energy-c["energy_kj"])
            self.assertAlmostEqual(c["deployment_kw"]*.1,allowance-c["allowance_kj"])
            return c["deployment_kw"],c["overtake"]
        off,normal,boost,attack = [run(f"E 1 0 {k}") for k in range(4)]
        self.assertTrue(off[0] == 0 < normal[0] < boost[0] < attack[0])
        chase = run("E 1 0 2",False,chase=True)
        self.assertTrue(boost[0] < chase[0] < attack[0])
        self.assertFalse(chase[1])
        self.assertEqual(chase,run("D 1 0 1",False,chase=True))
        self.assertEqual(chase,run("E 1 0 3",False,chase=True))
        self.assertTrue(attack[1])
        self.assertFalse(boost[1])
        self.assertEqual(run("E 1 0 3",False),boost)
        self.assertEqual(run("D 1 0 1"),attack)
        self.assertEqual(run("D 1 0 1",False),boost)
        self.assertEqual(run("E 1 0 3",allowance=0),off)
        self.assertEqual(run("E 1 0 3",energy=0),off)
        self.assertEqual(run("E 1 0 3",speed=99),off)
        self.assertEqual(run("E 1 0 2",speed=96),off)
        self.assertLess(run("E 1 0 2",speed=50)[0],run("E 1 0 3",speed=50)[0])

    def test_overtake_tuning_and_legacy_physics(self):
        def sample(version, mode, *, speed=280., chase=False, eligible=True):
            g = race(1, ers_version=version)
            g.cars[0].update(v=speed/3.6, energy_kj=800.)
            g.ers.eligible[0] = eligible and not chase
            g.ers.chasing[0] = chase
            g.step({0:g.decode(0, f"E 1 0 {mode} 2")})
            self.assertTrue(g.cars[0]["straight"])
            grid = g.engine.grid
            m, y = grid.machines[0], grid.outputs[0]
            return y.motor/(m.motor*m.deploy), y.drag

        current = race().ers.header()
        previous = race(ers_version="ers-2").ers.header()
        self.assertEqual(current, dict(previous, version="ers-3"))
        for mode in (0, 1, 2):
            self.assertEqual(sample(None, mode), sample("ers-2", mode))
        self.assertEqual(sample(None, 3, eligible=False), sample(None, 2))
        chase = sample(None, 2, chase=True)
        self.assertEqual(chase, sample("ers-2", 2, chase=True))
        self.assertAlmostEqual(chase[0], 1.15)
        boost_drag = sample(None, 2)[1]
        # 物理子步内速度已分化。 Allow for speed changes between aero samples.
        self.assertAlmostEqual(chase[1]/boost_drag, .91, delta=.003)
        for version, power, drag in ((None, 1.25, .85), ("ers-2", 1.55, .70), ("ers-1", 1.55, .70)):
            with self.subTest(version=version):
                motor, resistance = sample(version, 3)
                self.assertAlmostEqual(motor, power)
                self.assertAlmostEqual(resistance/boost_drag, drag, delta=.005)
                self.assertAlmostEqual(sample(version, 3, speed=337)[0], power)
                self.assertAlmostEqual(sample(version, 3, speed=343)[0], power*7/13)

    def test_replay(self):
        for kw in (dict(legacy_ers=True), dict(ers_version="ers-1"), dict(ers_version="ers-2"), {}):
            old = kw.get("legacy_ers", False)
            g = race(**kw)
            g.sample_stride = 0
            rec = Recorder(g,["A","B"],actions_only=True)
            while not g.done:
                moves = {i:g.decode(i,"D -1 0 0 2" if old or i else "E -1 0 3 2")
                         for i in range(2) if g.driver_active(i)}
                rec.append(g.step(moves),g.turn,g.done)
            rec.doc["result"] = g.result()
            self.assertEqual(verify(rec.doc),g.turn)
            if not old:
                rec.doc["header"]["ers"]["gap_ms"] = 1234
                with self.assertRaises(ValueError):
                    verify(rec.doc)
