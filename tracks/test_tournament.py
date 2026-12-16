import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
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

    def test_resume_after_complete_line_without_newline(self):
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
