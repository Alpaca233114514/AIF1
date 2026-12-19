import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import Future
from unittest.mock import patch

from arena import tournament


class TournamentTests(unittest.TestCase):
    def test_seed_reproduces_groups_across_processes(self):
        code = ("from arena.schedule import make_schedule; "
                "print(make_schedule(list('ABCDE'), [3], 3, 514))")
        draws = {subprocess.check_output([sys.executable, "-c", code],
                 cwd=Path(__file__).resolve().parent,
                 env=dict(os.environ, PYTHONHASHSEED=str(seed))) for seed in range(3)}
        self.assertEqual(len(draws), 1)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.row = dict(id="g", size=2, map_seed=42, seats=["A", "B"])
        plan = dict(anchor="A", players={"A":"a", "B":"b"}, games=[self.row], game="game.py", replays=False)
        (self.out / "赛程.json").write_text(json.dumps(plan), encoding="utf-8")
        self.row.update(score=[1, 0], faults={}, limits=tournament.core.budget.policy())

    def write_rows(self, *rows):
        (self.out / "结果.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")

    def test_first_run_rejects_duplicate_ids_before_compiling(self):
        path = self.out / "赛程.json"
        plan = json.loads(path.read_text(encoding="utf-8"))
        plan["games"] *= 2
        path.write_text(json.dumps(plan), encoding="utf-8")
        with patch.object(tournament.core, "command_for", side_effect=AssertionError("compiled")):
            with self.assertRaisesRegex(SystemExit, "重复局号"):
                tournament.run(self.out, 1)
        self.assertFalse((self.out / "结果.jsonl").exists())

    def start_scheduler(self):
        tracks = Path(__file__).resolve().parent
        driver = self.out / "quit.py"
        driver.write_text("pass\n", encoding="utf-8")
        path = self.out / "赛程.json"
        plan = json.loads(path.read_text(encoding="utf-8"))
        plan.update(players={"A": str(driver), "B": str(driver)}, game=str(tracks / "game.py"), replays=True)
        path.write_text(json.dumps(plan), encoding="utf-8")
        # 让首个调度器在读完赛程后停住。 Pause the first scheduler after it selected pending games.
        script = """
import os, sys
from pathlib import Path
from arena import tournament
out = Path(sys.argv[1])
compile_driver = tournament.core.command_for
def pause(*args):
    tournament.core.command_for = compile_driver
    (out / 'ready').touch()
    if sys.stdin.readline().strip() == 'crash':
        os._exit(17)
    return compile_driver(*args)
tournament.core.command_for = pause
tournament.run(out, 1)
"""
        proc = subprocess.Popen([sys.executable, "-X", "utf8", "-c", script, str(self.out)],
                                cwd=tracks, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, encoding="utf-8")
        self.addCleanup(proc.communicate, timeout=30)
        deadline = time.monotonic() + 15
        while not (self.out / "ready").exists():
            if proc.poll() is not None or time.monotonic() >= deadline:
                self.fail(proc.communicate(timeout=30)[0])
            time.sleep(.02)
        return proc

    def test_only_one_scheduler_writes_results(self):
        first = self.start_scheduler()
        with tempfile.TemporaryDirectory() as other:
            with tournament.tournament_writer(Path(other)):
                self.assertIsNone(first.poll())
        second = subprocess.run([sys.executable, "-X", "utf8", tournament.__file__, "run",
                                 str(self.out), "--workers", "1"], capture_output=True,
                                encoding="utf-8", timeout=30)
        log = first.communicate("resume\n", timeout=30)[0]
        self.assertEqual(first.returncode, 0, log)
        lines = (self.out / "结果.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["id"] for line in lines], ["g"])
        self.assertNotEqual(second.returncode, 0)
        self.assertIn("正在运行", second.stderr)
        self.assertTrue((self.out / "回放/g.json.gz").is_file())
        with patch.object(tournament.core, "command_for", side_effect=AssertionError("recompiled")):
            tournament.run(self.out, 1)

    def test_failed_worker_cannot_publish_partial_replay(self):
        path = self.out / "赛程.json"
        plan = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(dict(plan, replays=True)), encoding="utf-8")

        def fail_after_write(fn, game, commands, row, folder):
            Path(folder).mkdir(exist_ok=True)
            (Path(folder) / "g.json.gz").write_bytes(b"incomplete")
            failed = Future()
            failed.set_exception(OSError("interrupted"))
            return failed

        with patch.object(tournament, "ProcessPoolExecutor") as pool:
            pool.return_value.__enter__.return_value.submit.side_effect = fail_after_write
            with self.assertRaisesRegex(OSError, "interrupted"):
                tournament.run(self.out, 1)
        self.assertFalse((self.out / "回放/g.json.gz").exists())
        self.assertEqual((self.out / "结果.jsonl").read_bytes(), b"")

    def test_plan_never_overwrites_a_concurrent_winner(self):
        tracks = Path(__file__).resolve().parent
        other = self.out / "planned"
        winner = other / "赛程.json"
        audit = tournament.schedule.audit

        def publish_first(*args):
            other.mkdir()
            winner.write_bytes(b"existing schedule")
            return audit(*args)

        with patch.object(tournament.schedule, "audit", side_effect=publish_first):
            with self.assertRaisesRegex(SystemExit, "赛程已存在"):
                tournament.plan(tracks / "series.json", other)
        self.assertEqual(winner.read_bytes(), b"existing schedule")

    def test_abrupt_scheduler_exit_allows_resume(self):
        first = self.start_scheduler()
        first.communicate("crash\n", timeout=30)
        self.assertEqual(first.returncode, 17)
        tournament.run(self.out, 1)
        self.assertEqual(len((self.out / "结果.jsonl").read_text(encoding="utf-8").splitlines()), 1)

    def test_resume_and_rating_reject_unmatched_results(self):
        for rows in ([self.row]*2, [dict(self.row, id="x")], [dict(self.row, map_seed=43)],
                     [dict(self.row, seats=["B","A"])], [dict(self.row, score=[1])],
                     [dict(self.row, score=[float("nan"), 0])]):
            with self.subTest(rows=rows):
                self.write_rows(*rows)
                with patch.object(tournament.core, "command_for") as compile_driver:
                    with self.assertRaises(SystemExit):
                        tournament.run(self.out, 1)
                    compile_driver.assert_not_called()
                with self.assertRaises(SystemExit):
                    tournament.rate([self.out])
                self.assertFalse((self.out / "成绩.json").exists())

    @patch.object(tournament.time,"monotonic",return_value=17.)
    @patch.object(tournament.time,"time",return_value=17.)
    def test_resume_after_complete_line_without_newline(self,wall,elapsed):
        path = self.out / "赛程.json"
        plan = json.loads(path.read_text(encoding="utf-8"))
        plan["games"].append(dict(plan["games"][0], id="next"))
        path.write_text(json.dumps(plan), encoding="utf-8")
        results = self.out / "结果.jsonl"
        results.write_text(json.dumps(self.row), encoding="utf-8")
        completed = Future()
        completed.set_result(dict(self.row, id="next"))
        with patch.object(tournament, "ProcessPoolExecutor") as pool:
            submit = pool.return_value.__enter__.return_value.submit
            submit.return_value = completed
            tournament.run(self.out, 1)
            submit.assert_called_once()
        self.assertEqual([r["id"] for r in tournament.read_results(results, plan["games"])], ["g", "next"])

    def test_same_game_ids_are_local_to_each_directory(self):
        self.write_rows(self.row)
        with self.assertRaises(SystemExit):
            tournament.rate([self.out, self.out.resolve()])
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp)
            for name in ("赛程.json", "结果.jsonl"):
                (other / name).write_bytes((self.out / name).read_bytes())
            with patch.object(tournament.bt, "rate", wraps=tournament.bt.rate) as rate:
                tournament.rate([self.out, other])
                self.assertEqual(len(rate.call_args.args[0]), 2)
