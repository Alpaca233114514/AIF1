import base64
import gzip
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from replays import main


class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.out = root / "copy.json.gz"
        self.db = root / "season.db"
        self.folder = root / "season.db.races"
        self.folder.mkdir()
        self.event = dict(track="spa", file="old/race.json.gz",
                          cars=[dict(team="B", grid=None, q_file="old/q.json.gz"), dict(team="A", grid=1)])
        self.doc = dict(header=dict(format="AIF1/1", track="spa"), names=["A"], frames=[{}], stride=0)
        self.raw = gzip.compress(json.dumps(self.doc).encode())
        (self.folder / "race.json.gz").write_bytes(self.raw)
        db = sqlite3.connect(self.db)
        try:
            db.execute("CREATE TABLE races(id INTEGER PRIMARY KEY, series TEXT, rules TEXT, data TEXT)")
            db.executemany("INSERT INTO races VALUES(?, ?, ?, ?)",
                           [(i, s, "r", json.dumps(self.event)) for i, s in [(3, ""), (7, "S1")]])
            db.commit()
        finally:
            db.close()
        self.args = ["replay", "7", "--db", str(self.db), "-o", str(self.out)]

    def test_read_only_and_paging(self):
        args = ["matches", "--db", str(self.db), "--page-size", "1", "--team", "B"]
        self.assertEqual(main(args)["matches"][0]["series"], "S1")
        self.assertEqual(main(args + ["--page", "2"])["matches"][0]["match_id"], 3)
        missing = self.folder / "unknown.db"
        with self.assertRaises(ValueError):
            main(["matches", "--db", str(missing)])
        self.assertFalse(missing.exists())

    def test_raw_relocated_and_no_overwrite(self):
        main(self.args + ["--raw"])
        self.assertEqual(self.out.read_bytes(), self.raw)
        with self.assertRaises(ValueError):
            main(self.args)
        self.assertEqual(self.out.read_bytes(), self.raw)

    def test_expand_and_failure(self):
        with patch("verify.verify", side_effect=ValueError("mismatch")):
            with self.assertRaisesRegex(ValueError, "--raw"):
                main(self.args)
        self.assertFalse(self.out.exists())
        def expand(doc, expand):
            self.assertTrue(expand)
            doc.update(stride=1, frames=[{}, {}])
        with patch("verify.verify", side_effect=expand):
            self.assertEqual(main(self.args)["frames"], 2)
        self.assertEqual(json.loads(gzip.decompress(self.out.read_bytes()))["stride"], 1)

    def test_qualifying(self):
        doc = dict(self.doc, names=["B"], stride=1)
        (self.folder / "q.json.gz").write_bytes(gzip.compress(json.dumps(doc).encode()))
        main(self.args + ["--qualifying", "B"])
        self.assertEqual(json.loads(gzip.decompress(self.out.read_bytes())), doc)

    def test_missing_and_invalid(self):
        for args in (self.args + ["--qualifying", "B"], ["replay", "8", *self.args[2:]],
                     ["replay", "m_../x"], ["replay", "m_123", "--db", str(self.db)],
                     ["matches", "--page-size", "0"]):
            with self.assertRaises(ValueError):
                main(args)
        self.assertFalse(self.out.exists())

    @patch("replays.fetch")
    def test_site(self, fetch):
        event = dict(self.event, id=7, playback=dict(archive="race-2.gz", track="spa"))
        season = dict(events=[event], layouts=dict(spa={}))
        blob = gzip.compress(b'{"frames":[[0],[1]]}')
        fetch.side_effect = [json.dumps(season).encode(), blob]
        url = "https://example.org/fm/"
        out = self.folder / "match.json"
        args = ["replay", "7", "--site", url, "-o", str(out)]
        self.assertEqual(main(args)["frames"], 2)
        fetch.assert_called_with(url + "race-2.gz")
        playback = json.loads(out.read_bytes())["events"][0]["playback"]
        self.assertNotIn("archive", playback)
        self.assertEqual(base64.b64decode(playback["packed"]), blob)
        event["playback"]["archive"] = "../outside.gz"
        fetch.side_effect = [json.dumps(season).encode()]
        with self.assertRaises(ValueError):
            main([*args[:-1], str(self.out)])
        self.assertFalse(self.out.exists())

    @patch("replays.fetch")
    def test_meow(self, fetch):
        fetch.return_value = gzip.compress(b"SOCCER2V2-REPLAY 2\n")
        out = self.folder / "match.txt"
        main(["replay", "m_123", "-o", str(out)])
        fetch.assert_called_once_with("https://rank-origin.meowllm.top/api/rank/replays/m_123.txt.gz")
        self.assertEqual(out.read_bytes(), b"SOCCER2V2-REPLAY 2\n")
