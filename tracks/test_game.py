import json
import unittest
from unittest.mock import patch
from pathlib import Path

from game import Game, MARGIN
from race import Live
from verify import verify


class GameTests(unittest.TestCase):
    def test_gate_coverage(self):
        for seed, turns in enumerate([16, 19, 14, 19]):
            g = Game(1, seed,physics="grip-3")
            self.assertEqual(len(g.checkpoints), 3*turns)
            self.assertEqual([cp["s"] for cp in g.checkpoints[1::3]], g.track["turns"])
            for i, cp in enumerate(g.checkpoints):
                c = dict(s=cp["s"]-1, passed=i, left=0.)
                self.assertEqual(g._crossings(c, 1, 0), i+1)
                self.assertEqual(g._crossings(c, .99, 0), i)
                edge = g.gate_limit(cp)
                self.assertGreaterEqual(edge,cp["halfWidth"]-MARGIN-1e-5)
                self.assertLessEqual(edge,cp["halfWidth"]-MARGIN+.94001)
                for sign in [-1, 1]:
                    c["left"] = sign*(edge-.1)
                    self.assertEqual(g._crossings(c, 2, sign*(edge+.1)), i+1)
                    self.assertIsNone(g._crossings(c, 2, sign*(edge+.2)))
            obs = g.observe(0)
            obs["nextCheckpoint"]["s"] = 0
            self.assertGreater(g.observe(0)["nextCheckpoint"]["s"], 0)

    def test_missing_gate_requires_retry(self):
        g = Game(1, 0,physics="grip-3")
        c, cp = g.cars[0], g.checkpoints[0]
        c.update(s=cp["s"]-.45, left=g.gate_limit(cp)-.01, v=10.)
        for _ in range(2):
            g.step({0: g.decode(0, "15 9")})
        self.assertEqual(c["misses"], 1)
        self.assertEqual(c["passed"], 0)
        self.assertLess(c["s"], cp["s"])
        self.assertEqual(g.result()["score"], [0])
        for _ in range(10):
            g.step({0: g.decode(0, "15 0")})
        self.assertEqual(c["passed"], 1)
        self.assertEqual(g.result()["score"], [cp["s"]])
        self.assertEqual(g.observe(0)["nextCheckpoint"]["phase"], "apex")

    def test_no_replay_reverse_or_skip(self):
        g = Game(1, 1)
        c = g.cars[0]
        c["s"] = g.checkpoints[0]["s"]-1
        self.assertIsNone(g._crossings(c, -1, 0))
        self.assertIsNone(g._crossings(c, 13, 0))
        c["passed"] = 1
        self.assertIsNone(g._crossings(c, 2, 0))
        c["s"] += 1
        self.assertEqual(g._crossings(c, 2, 0), 1)
        c.update(s=g.length-.1, v=12., splits=[22., 63.])
        g.step({0: g.decode(0, "20 0")})
        self.assertIsNone(c["finish"])
        self.assertEqual(c["misses"], 1)
        self.assertEqual(g.result()["score"], [g.checkpoints[0]["s"]])
        c.update(s=g.length, finish=90., splits=[22., 63., 90.])
        self.assertEqual(g.result()["score"], [g.checkpoints[0]["s"]])

    def test_multiple_gates_in_one_tick(self):
        g = Game(1, 1)
        gates = g.checkpoints
        i = next(i for i in range(len(gates)-1) if gates[i+1]["s"]-gates[i]["s"] < 9)
        c = dict(passed=i, s=gates[i]["s"]-.5, left=0.)
        self.assertEqual(g._crossings(c, 10, 0), i+2)

    def test_controls(self):
        g = Game(2, 0)
        for text in ["nan 0", "96 inf", "500 0", "0", "4 10", "9 3 2", "4 1 0 0"]:
            with self.assertRaises(ValueError):
                g.decode(0, text)
        self.assertEqual(g.decode(0, "96 -2")["boost"], 0)
        self.assertEqual(len(json.loads(g.encode(1))["preview"]), 31)
        obs = g.observe(0)
        obs["car"]["s"] = 500
        self.assertLess(g.cars[0]["s"], 0)
        for _ in range(150):
            g.step({0: g.decode(0, "96 9 1"), 1: {}})
        self.assertLess(g.cars[0]["boost"], 80)
        self.assertEqual(g.cars[0]["boost"], round(g.cars[0]["energy_kj"]/10,5))
        self.assertGreater(g.cars[0]["slides"], 0)
        self.assertEqual(g.cars[1]["s"], -16)

    def test_order(self):
        a, b = Game(2, 1), Game(2, 1)
        a.cars[0]["left"] = b.cars[0]["left"] = -2.15
        b.cars.reverse()
        for _ in range(120):
            for g in (a, b):
                g.step({i:g.decode(i, "96 -2.15") for i in range(2)})
        self.assertEqual(a.cars, b.cars[::-1])

    def test_timeout(self):
        g = Game(1, 0)
        for _ in range(3000):
            g.step({})
        self.assertTrue(g.done)
        self.assertIsNone(g.cars[0]["finish"])

    def test_replay_keeps_faults_and_checks_names(self):
        game = Game(1, 0)
        frames = [game.frame()]
        while not game.done:
            frames.append(game.step({0:game.decode(0, "96 0")}))
        frames[1]["faults"] = [{"team":0, "reason":"test"}]
        doc = dict(names=["A"], header=game.header(), frames=frames, result=dict(game.result(), names=["A"]))
        verify(doc, expand=True)
        self.assertEqual(doc["frames"][1]["faults"], frames[1]["faults"])
        doc["frames"][1]["telemetry"][0]["brake"] = .5
        with self.assertRaisesRegex(ValueError,"state mismatch"):
            verify(doc)
        doc["names"] = ["B"]
        with self.assertRaisesRegex(ValueError, "driver order"):
            verify(doc)

    def test_wall_riding_does_not_earn_unconfirmed_progress(self):
        for seed in range(4):
            g = Game(2, seed,physics="grip-3")
            orders = {0:g.decode(0, "96 9"), 1:g.decode(1, "96 -9")}
            while not g.done:
                g.step(orders)
            for c in g.cars:
                self.assertGreater(c["misses"], 0)
                self.assertLess(c["s"], g.checkpoints[0]["s"])
                self.assertIsNone(c["finish"])
            self.assertEqual(g.result()["score"], [0, 0])

    @patch("race.save", return_value=Path("replay.json.gz"))
    def test_keyboard_race(self, save):
        for seed in range(4):
            live = Live([], ["P1", "P2"], 2, seed)
            while not live.game.done:
                t = live.game.turn
                commands = [dict(gas=True, brake=False, left=t%140<6, right=t%140>=134,
                                 boost=t<100 and i==0) for i in range(2)]
                out = live.tick(commands)
            self.assertTrue(out["done"])
            self.assertTrue(all(c["finish"] for c in out["frame"]["cars"]))
            self.assertEqual(verify(live.replay), t+1)
            live.replay["frames"][1]["cars"][0]["passed"] += 1
            with self.assertRaises(ValueError):
                verify(live.replay)
            live.replay["frames"][1]["cars"][0]["passed"] -= 1
            live.replay["frames"][2]["cars"][0]["v"] += .01
            with self.assertRaises(ValueError):
                verify(live.replay)
        self.assertEqual(save.call_count, 4)


if __name__ == "__main__":
    unittest.main()
