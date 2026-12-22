import json
import unittest
from unittest.mock import patch

from arena.recording import Recorder
from direct import DirectQ, DirectRace, DirectSprint, VERSION
from drivers.free import Driver, grip20_pedal
from drivers.feedback import Feedback
from workshop import PRESETS
from verify import verify


class DirectTests(unittest.TestCase):
    def test_grip20_sample_unloads_locked_and_spinning_wheels(self):
        car = dict(v=40.,ay=12.,slip_ratio=[0.]*4,yaw=0.)
        braking,_ = grip20_pedal(car,-1.,0)
        car["slip_ratio"][0] = -.2
        self.assertGreater(grip20_pedal(car,-1.,0)[0],braking)
        car["slip_ratio"][2] = .25
        pedal,boost = grip20_pedal(car,1.,1)
        self.assertLess(pedal,.4)
        self.assertEqual(boost,0)

    def test_grip20_samples_finish_dynamic_rain(self):
        from grip20.weather import WeatherRace
        from grip20 import native
        try:
            game = WeatherRace(2,0,[PRESETS[0]]*2,track="shanghai",physics="grip-20",
                               mode="short",weather="rain",weather_seed=2)
        except native.CompilerUnavailable as exc:
            self.skipTest(str(exc))
        game.sample_stride = 0
        bots = [Feedback(game.observe(0)),Driver(game.observe(1))]
        while not game.done:
            commands = {}
            for i,bot in enumerate(bots):
                if game.driver_active(i):
                    values = bot.drive(game.observe(i))
                    commands[i] = game.decode(i,"D "+" ".join(map(str,values[:4])))
            game.step(commands)
        for car in game.cars:
            self.assertIn("WET",car["used"])
            self.assertEqual((car["flag"],car["completed"]),("CHEQUERED",12))

    def test_no_advice_on_wire(self):
        for cls,opts in [(DirectSprint,{}),(DirectQ,dict(stage="Q")),(DirectRace,dict(mode="short"))]:
            game = cls(2,0,PRESETS[:2],track="shanghai",**opts)
            with patch("dynamics.brake_capacity",side_effect=AssertionError), patch.object(
                    game,"preview_limits",side_effect=AssertionError):
                frame = json.loads(game.encode(0))
            self.assertEqual(frame["driving"],VERSION)
            self.assertEqual(frame,game.observe(0))
            self.assertTrue(all(len(row)==2 for row in frame["layout"]))
            self.assertFalse({"limits","brake","brake_grip"} & frame.keys())
            car = frame["car"]
            self.assertFalse({"traffic_speed","wheel_grip","line_target"} & car.keys())
            self.assertFalse({"target_left","guide","blocked","merge"} & car.get("pit",{}).keys())
            self.assertNotIn("grip",car.get("tyres",{}))
            Driver(frame).drive(frame)

    def test_steering_is_not_a_path_target(self):
        g = DirectSprint(1,0,track="shanghai")
        c = g.cars[0]
        c.update(v=20.,s=max(g.rows,key=lambda r:abs(r[8]))[0])
        c["passed"] = sum(gate["s"]<=c["s"] for gate in g.checkpoints)
        with patch("steering.atan",side_effect=AssertionError):
            g.step({0:g.decode(0,"D 0 0 0 0")})
            self.assertEqual(c["steer"],0.)
            g.step({0:g.decode(0,"D 0 0.3 0 0")})
            self.assertGreater(c["steer"],0.)
            self.assertLessEqual(c["steer"],.17+1e-8)

    def test_pit_request_blends_across_approach_boundary(self):
        game = DirectRace(1,0,PRESETS[:1],mode="short",track="shanghai")
        obs = game.observe(0)
        bot = Driver(obs)
        obs["turn"] = 1
        car = obs["car"]
        car.update(v=30.,left=0.,wear=.87)
        lane = car["pit"]
        lane.update(requested=3,denial=None)
        def steer(distance):
            lane["entry_distance"] = distance
            return bot.drive(obs)[1]
        self.assertLess(abs(steer(281)-steer(279)),.001)
        self.assertGreater(lane["side"]*(steer(100)-steer(281)),.01)

    def test_decode(self):
        g = DirectQ(2,0,track="shanghai",stage="Q")
        for cmd in ("96 0 0 1 1","D 0 0 1 1","D 1 .56 1 1 1","D nan 0 0 0 1",
                    "D 1.01 0 0 0 1","D 1 0 1 5 1","D 1 0 1 0 3"):
            with self.assertRaises(ValueError):
                g.decode(0,cmd)
        with self.assertRaises(ValueError):
            g.step({0:dict(v=50.,left=2.)})
        self.assertEqual(g.decode(0,"D -1 -.55 0 2 1"),dict(pedal=-1.,steer=-.55,boost=0,pit=2,q=1))

    def test_replay_and_fault(self):
        g = DirectRace(2,0,PRESETS[:2],track="shanghai",mode="short")
        g.sample_stride = 0
        rec = Recorder(g,["A","B"],actions_only=True)
        while not g.done:
            frame = g.step({i:g.decode(i,"D -1 0 0 2") for i in range(2) if g.driver_active(i)})
            rec.append(frame,g.turn,g.done)
        rec.doc["result"] = g.result()
        self.assertEqual(verify(rec.doc),g.turn)
        rec.doc["actions"][0][0]["left"] = 0.
        with self.assertRaises(ValueError):
            verify(rec.doc)
