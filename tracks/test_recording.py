import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from arena import budget, core
import race
from grand_prix import GrandPrix, race_class
from race import Live
from race_formats import FORMATS
from verify import verify


class ScriptedDriver:
    def __init__(self, command, name, match_ms):
        self.name, self.match_ms = name, match_ms
        self.faults, self.dead = [], None
        self.bad_actions = 0

    def send(self, text):
        self.observation = json.loads(text)

    def receive(self, turn, deadline):
        if turn == 12:
            self.dead = "eof"
            self.faults.append((turn, self.dead))
            return None
        return "bad" if turn == 3 else "45 0"

    def report(self):
        return dict(name=self.name, dead=self.dead, faults=self.faults)

    def close(self):
        pass


class RecordingTests(unittest.TestCase):
    def test_actions_only_cli(self):
        for mode in ("short", "gp"):
            for compact in (False, True):
                argv = ["race.py", "--mode", mode, "--physics", "grip-19"]
                if compact:
                    argv.append("--actions-only")
                with (patch.object(sys, "argv", argv), patch.object(race, "save", return_value=Path("replay.gz")),
                      patch.object(core, "command_for", return_value=["stub"]),
                      patch.object(core, "run_match", return_value=({"match_wall_exceeded": False, "bots": []}, {})) as run,
                      contextlib.redirect_stdout(io.StringIO())):
                    race.main()
                self.assertEqual(run.call_args.kwargs, {"record": "actions"} if compact else {})

    def test_actions_only_requires_headless_multi_lap(self):
        for args in (["--mode", "sprint"], ["--mode", "short", "--live"], ["--mode", "gp", "--humans", "1"]):
            with (patch.object(sys, "argv", ["race.py", "--actions-only", *args]),
                  contextlib.redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit)):
                race.main()
            self.assertIn("--actions-only requires", error.getvalue())

    @patch.object(core,"Bot",ScriptedDriver)
    def test_pit_accounting_replay_versions(self):
        for legacy in (True,False):
            def make(n,s):
                g = GrandPrix(n,s,mode="short")
                if legacy:
                    g.live_pit_penalties = False
                return g
            _,doc = core.run_match(make,[["stub"]],["Driver"],0,record="actions")
            self.assertEqual("pit_accounting" in doc["header"],not legacy)
            self.assertEqual(verify(doc),13)

    @patch.object(core, "Bot", ScriptedDriver)
    def test_before_and_after_weaving_review(self):
        for legacy in (True,False):
            _,doc = core.run_match(lambda n,s: GrandPrix(n,s,mode="gp",legacy_weaving=legacy),
                                   [["stub"]],["Driver"],0,record="actions")
            self.assertIn("blue_review",doc["header"])
            self.assertEqual("weaving_review" in doc["header"],not legacy)
            self.assertEqual(verify(doc),13)

    @patch.object(core, "Bot", ScriptedDriver)
    def test_blue_review_replay_versions(self):
        for legacy in (True,False):
            _,doc = core.run_match(lambda n,s: GrandPrix(n,s,mode="short",legacy_blue=legacy),
                                   [["stub"]],["Driver"],0,record="actions")
            self.assertEqual("blue_review" in doc["header"],not legacy)
            self.assertEqual(verify(doc),13)

    def test_formats_have_explicit_limits_and_sampling(self):
        expected = {"sprint": (1, 1, 10000, 35000), "short": (12, 1, 13000, 120000),
                    "gp": (54, 10, 80000, 600000)}
        self.assertEqual(set(FORMATS), set(expected))
        for mode, values in expected.items():
            with self.subTest(mode=mode):
                game = race_class(mode)(1, 0, track="shanghai")
                limits = budget.policy(mode=mode)
                self.assertEqual((game.header()["laps"], game.replay_stride,
                                  limits["match_ms"], limits["match_wall_ms"]), values)
                self.assertIsNone(budget.policy(mode=mode, live=True)["match_wall_ms"])
        with self.assertRaises(ValueError):
            budget.policy(mode="typo")
        with self.assertRaises(ValueError):
            race_class("typo")

    def test_missing_seat_rejected_before_launch(self):
        with patch.object(core, "Bot") as start:
            with self.assertRaises(ValueError):
                core.run_match(race_class("sprint"), [["driver"]], [], 0)
            with self.assertRaises(ValueError):
                Live([], ["Player", "missing"], 1, 0)
            start.assert_not_called()

    @patch("race.save")
    @patch.object(core, "Bot", ScriptedDriver)
    def test_live_and_batch_share_each_mode(self, save):
        for mode in ("sprint", "short", "gp"):
            with self.subTest(mode=mode):
                commands, names = [["stub"]], ["Driver"]
                live = Live(commands, names, 0, 0, mode=mode)
                self.addCleanup(live.close)
                for turn in range(1, 14):
                    step = live.tick([])
                    self.assertEqual(step["frame"]["turn"], turn)
                    saved = live.recorder.live_snapshot()["frames"]
                    self.assertEqual(saved[-1]["turn"], turn)
                    self.assertEqual(len({f["turn"] for f in saved}), len(saved))
                    if turn == 1:
                        bot = live.bots[0]
                        self.assertEqual(bot.observation["match_ms"], bot.match_ms)
                        self.assertEqual(bot.match_ms, budget.policy(mode=mode)["match_ms"])
                self.assertTrue(step["done"])
                actual, batch = core.run_match(race_class(mode), commands, names, 0)
                self.assertEqual(batch["header"], live.replay["header"])
                self.assertEqual(batch["frames"], live.replay["frames"])
                self.assertEqual(batch.get("actions"), live.replay.get("actions"))
                self.assertEqual(actual["stats"], live.replay["result"]["stats"])
                expected = [0,10,13] if mode=="gp" else list(range(14))
                self.assertEqual([f["turn"] for f in batch["frames"]], expected)
                for doc in (live.replay, batch):
                    self.assertEqual(verify(doc, expand=True), 13)
                    self.assertIn("bad_action", doc["frames"][4]["faults"][0]["reason"])
                self.assertEqual(live.replay["frames"], batch["frames"])
                live.reset(0)
                self.assertEqual(len(live.recorder.live_snapshot()["frames"]), 1)
        self.assertEqual(save.call_count, 3)

    @patch.object(core, "Bot", ScriptedDriver)
    def test_recording_choice_does_not_change_results(self):
        for mode in ("short", "gp"):
            with self.subTest(mode=mode):
                args = race_class(mode), [["stub"]], ["Driver"], 0
                normal, full = core.run_match(*args)
                compact, log = core.run_match(*args, record="actions")
                silent, nothing = core.run_match(*args, record=False)
                self.assertIsNone(nothing)
                self.assertEqual(normal["stats"], compact["stats"])
                self.assertEqual(normal["stats"], silent["stats"])
                self.assertEqual([f["turn"] for f in log["frames"]], [0, 13])
                for doc in (full, log):
                    verify(doc, expand=True)
                self.assertEqual(full["frames"], log["frames"])

    @patch.object(core, "Bot", ScriptedDriver)
    def test_gp_clock_replay_versions(self):
        for legacy in (False,True):
            _,doc = core.run_match(lambda n,s: GrandPrix(n,s,mode="gp",physics="grip-17",legacy_clock=legacy),
                                   [["stub"]],["Driver"],0,record="actions")
            self.assertEqual("leader_clock" in doc["header"],not legacy)
            self.assertEqual(verify(doc),13)

    @patch.object(core, "Bot", ScriptedDriver)
    def test_grip18_clock_cannot_be_disabled_by_removing_marker(self):
        _,doc = core.run_match(lambda n,s: GrandPrix(n,s,mode="gp"),
                               [["stub"]],["Driver"],0,record="actions")
        self.assertEqual(verify(doc),13)
        del doc["header"]["leader_clock"]
        with self.assertRaises(ValueError):
            verify(doc)
        original = GrandPrix(1,0,mode="gp",legacy_finish_review=True,legacy_limits=True)
        self.assertTrue(original.leader_clock)
        self.assertNotIn("leader_clock",original.header())

    @patch.object(core, "Bot", ScriptedDriver)
    def test_old_finish_order_replays_without_marker(self):
        for opts in (dict(legacy_finish_review=True), dict(physics="grip-16")):
            _, doc = core.run_match(lambda n,s: GrandPrix(n,s,mode="short",**opts),
                                    [["stub"]], ["Driver"], 0, record="actions")
            self.assertNotIn("finish_review", doc["header"])
            self.assertEqual(verify(doc), 13)
