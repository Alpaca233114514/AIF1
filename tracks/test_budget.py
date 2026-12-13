import sys
from pathlib import Path
import unittest
from unittest.mock import patch

from arena import budget, core
from game import Game
from race import Live
from verify import verify


def driver(body):
    return [sys.executable, "-u", "-c",
            "import sys,time\nfor i,line in enumerate(sys.stdin):\n" +
            "\n".join("    "+s for s in body.splitlines())]


class BudgetTests(unittest.TestCase):
    def test_relative_driver_paths(self):
        with patch.object(core, "compile_cpp", return_value=Path("tmp/build/driver")):
            self.assertEqual(core.command_for("sample.cpp", "tmp/build"), [str(Path("tmp/build/driver").resolve())])
        self.assertEqual(core.command_for("example.py", "tmp/build")[-1], str(Path("example.py").resolve()))

    def spawn(self, body="print('80 0')"):
        bot = core.Bot(driver(body), "test")
        self.addCleanup(bot.close)
        self.assertIsNone(bot.dead)
        return bot

    def test_limits_and_exact_boundary(self):
        game, bot = Game(1, 0), self.spawn()
        obs = game.observe(0)
        self.assertEqual((obs["first_ms"], obs["step_ms"], obs["match_ms"]), (1000, 10, 10000))
        with patch.object(bot, "read_cpu", side_effect=[1000., 1010., 1020.001, 1021.]):
            frames = [core.play_turn(game, [bot], {}) for _ in range(4)]
        self.assertEqual([bool(f["actions"][0]) for f in frames], [True, True, False, True])
        self.assertEqual(bot.timeouts, 1)
        self.assertEqual(bot.faults[0][0], 2)
        self.assertIn("cpu_timeout", frames[2]["faults"][0]["reason"])
        self.assertLess(frames[2]["cars"][0]["v"], frames[1]["cars"][0]["v"])

    def test_real_cpu_versus_sleep(self):
        bot = self.spawn("""if i == 1:
    time.sleep(.08)
if i == 2:
    stop = time.process_time() + .06
    while time.process_time() < stop:
        pass
print(50+i, 0)""")
        game = Game(1, 0)
        actions = [core.play_turn(game, [bot], {})["actions"][0] for _ in range(4)]
        self.assertEqual([a.get("v") for a in actions], [50, 51, None, 53], bot.report())
        self.assertGreater(bot.report()["max_ms"], 10)
        self.assertIsNone(bot.dead)

    def test_twenty_nonconsecutive_timeouts(self):
        game, bot = Game(1, 0), self.spawn()
        samples = [20.] + [20. + 12*(i//2) + 11*(i%2) for i in range(1, 40)]
        with patch.object(bot, "read_cpu", side_effect=samples):
            for i in range(40):
                self.assertIsNone(bot.dead)
                core.play_turn(game, [bot], {})
        self.assertEqual(bot.dead, "too_many_timeouts")
        self.assertEqual([t for t, _ in bot.faults], list(range(1, 40, 2)))
        self.assertTrue(game.done)
        self.assertEqual(game.cars[0]["flag"],"RETIRED")
        self.assertTrue(game.cars[0]["ghost"])

    def test_first_and_total_cpu(self):
        game, bot = Game(1, 0), self.spawn()
        with patch.object(bot, "read_cpu", side_effect=[1001., 10001.]):
            for _ in range(2):
                self.assertEqual(core.play_turn(game, [bot], {})["actions"], [{}])
        self.assertEqual(bot.timeouts, 1)
        self.assertEqual(bot.dead, "match_cpu_limit")

    @patch.object(budget, "STEP_WALL_MS", 70)
    def test_wall_retirement(self):
        game, bot = Game(1, 0), self.spawn("if i: time.sleep(2)\nprint('40 0')")
        core.play_turn(game, [bot], {})
        frame = core.play_turn(game, [bot], {})
        self.assertEqual(frame["actions"], [{}])
        self.assertEqual(bot.dead, "wall_timeout")
        self.assertEqual(bot.timeouts, 0)

    @patch.object(budget, "MATCH_WALL_MS", 150)
    def test_partial_step_not_scored(self):
        slow = driver("time.sleep(2)\nprint('55 0')")
        result, replay = core.run_match(Game, [driver("print('90 0')"), slow], ["a", "b"], 1)
        self.assertTrue(result["match_wall_exceeded"])
        self.assertEqual(verify(replay), 0)
        self.assertEqual(result["score"], [0, 0])
        self.assertNotIn("stderr", replay["result"]["bots"][0])
        replay["result"]["match_wall_exceeded"] = False
        with self.assertRaises(ValueError):
            verify(replay)

    def test_bytes_and_stderr(self):
        bot = self.spawn(r"""if not i:
    sys.stderr.write("a"*16384+"ignored")
    sys.stdout.buffer.write(b"50 0"+b" "*996+b"\r\n")
else:
    sys.stdout.buffer.write(b"50 0"+b" "*995+b"\xc2\xa0\n")""")
        game = Game(1, 0)
        self.assertTrue(core.play_turn(game, [bot], {})["actions"][0])
        self.assertFalse(core.play_turn(game, [bot], {})["actions"][0])
        self.assertIn("1000", bot.dead)
        self.assertEqual(bot.report()["stderr"], "a"*16384)

    @patch.object(budget, "MAX_STDOUT", 9)
    def test_total_output(self):
        game, bot = Game(1, 0), self.spawn()
        self.assertTrue(core.play_turn(game, [bot], {})["actions"][0])
        self.assertFalse(core.play_turn(game, [bot], {})["actions"][0])
        self.assertIn("标准输出", bot.dead)

    def test_live_seat_and_restart(self):
        live = Live([driver("print('bad' if i < 3 else '90 0')")], ["P1", "AI"], 1, 0)
        self.addCleanup(live.close)
        self.assertFalse(live.bots)
        inputs = [dict(gas=1, brake=0, left=0, right=0, boost=False)]
        for _ in range(3):
            frame = live.tick(inputs)["frame"]
            self.assertEqual(frame["faults"][0]["team"], 1)
            self.assertFalse(frame["actions"][1])
        self.assertTrue(live.tick(inputs)["frame"]["actions"][1])
        live.reset(1)
        self.assertFalse(live.bots)


if __name__ == "__main__":
    unittest.main()
