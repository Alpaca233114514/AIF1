"""Offline checks for the standalone Tokyo client."""
import gzip
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

import rank_cli as cli


class TokyoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "driver.cpp"
        self.src.write_text("int main() {}", encoding="utf-8")
        self.file = self.src.with_suffix(".json")
        self.plan = {"design": {"car_name": "Example"}, "setups": {"spa": {"car_name": "Example"}}}
        self.file.write_text(json.dumps(self.plan), encoding="utf-8-sig")
        self.calls = []
        self.responses = []
        for mock in (patch.dict(os.environ, AIF1_TOKEN="offline-only", AIF1_ARENA="https://example.invalid"),
                     patch.object(cli, "build_opener", return_value=self), patch.object(cli.time, "sleep")):
            mock.start()
            self.addCleanup(mock.stop)

    def open(self, req, timeout):
        url = urlsplit(req.full_url)
        self.assertEqual((url.scheme, url.netloc), ("https", "aif1.meowllm.top"))
        body = json.loads(req.data) if req.data else None
        self.calls.append((req.get_method(), url.path, body, req.has_header("Authorization")))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        raw = item if isinstance(item, bytes) else json.dumps(item).encode()
        response = io.BytesIO(gzip.compress(raw))
        response.headers = {"Content-Encoding": "gzip"}
        return response

    def invoke(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli.main([str(a) for a in args] + ["--json"])
        self.assertEqual(rc, code, err.getvalue())
        self.stderr = err.getvalue()
        self.assertNotIn("offline-only", self.stderr + out.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_public_private(self):
        self.responses = [{"entries":[]}, self.plan, self.plan]
        self.invoke("board")
        self.assertEqual(self.invoke("car"), self.plan)
        self.invoke("preview", self.file)
        self.assertEqual(self.calls[-1], ("POST", "/api/rank/constructor/preview", self.plan, True))
        self.assertEqual([c[3] for c in self.calls], [False, True, True])

    def test_submit_and_resume(self):
        self.responses = [dict(version_id="v_1", state="queued"), URLError("offline"),
                          dict(state="preflight"), dict(state="active")]
        self.invoke("submit", self.src, "--design", self.file, "--wait")
        self.assertIn("v_1", self.stderr)
        self.assertEqual([c[0] for c in self.calls], ["POST","GET","GET","GET"])
        self.assertTrue(all(c[3] for c in self.calls))
        body = self.calls[0][2]
        self.assertEqual(body["source"], self.src.read_text())
        for key in self.plan:
            self.assertEqual(body[key], self.plan[key])
        self.assertNotIn("weather", body)

    def test_submit_transport_failure(self):
        self.responses = [URLError("offline-only")]
        self.invoke("submit", self.src, code=2)
        self.assertEqual(len(self.calls), 1)

    def test_trial_and_resume(self):
        self.responses = [dict(test_game_id="t_1", status="queued")] + [EOFError()]*4
        self.invoke("test", self.src, "--design", self.file, "--weather", "showers", code=2)
        self.assertIn("t_1", self.stderr)
        self.assertEqual(self.calls[0][2]["weather"], "showers")
        self.assertEqual(self.calls[0][2]["setups"], self.plan["setups"])
        self.responses = [dict(latest_test_id="t_1"),dict(status="running"),dict(status="done")]
        self.invoke("test-status", "--wait")
        self.assertEqual(self.calls[-1][1], "/api/rank/test-games/t_1")
        self.assertEqual(sum(c[0]=="POST" for c in self.calls), 1)

    def test_failed_submission(self):
        self.responses = [dict(state="compile_error")]
        self.invoke("status", "v_2", "--wait", code=1)
        self.assertEqual(self.calls[0][1], "/api/rank/submissions/v_2")

    def test_token_required(self):
        with patch.dict(os.environ, AIF1_TOKEN=""):
            self.invoke("me", code=2)
        self.assertFalse(self.calls)

    def test_invalid_setup(self):
        self.file.write_text('{"setups": {}}')
        self.invoke("submit", self.src, "--design", self.file, code=2)
        self.assertFalse(self.calls)

    def test_no_local_upload(self):
        for args in [["--local","submit",str(self.src)],["submit",str(self.src),"--local"]]:
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                cli.main(args)
        self.assertFalse(self.calls)

    def test_replay_download(self):
        shared = {"header": {"format": "AIF1/1", "redacted": 1}, "names": ["A"], "frames": []}
        raw = gzip.compress(json.dumps(shared).encode())
        for cmd, arg, route, private in (("replay", "r_1", "matches/r_1", False),
                                         ("test-replay", "t_1", "test-games/t_1", True)):
            dst = self.src.with_name(arg + ".json.gz")
            self.responses = [raw]
            self.invoke(cmd, arg, "-o", dst)
            self.assertEqual(self.calls[-1], ("GET", "/api/rank/"+route+"/replay", None, private))
            self.assertEqual(json.loads(gzip.decompress(dst.read_bytes())), shared)
            self.invoke(cmd, arg, "-o", dst, code=2)
        self.assertEqual(len(self.calls), 2)
        dst = self.src.with_name("trial.json")
        self.responses = [dict(test_game_id="t_2", status="done"), raw]
        self.invoke("test", self.src, "-o", dst)
        self.assertEqual(self.calls[-1], ("GET", "/api/rank/test-games/t_2/replay", None, True))
        self.assertEqual(json.loads(dst.read_text()), shared)
        self.invoke("replay", code=2)

    def test_native_replay_rejected(self):
        dst = self.src.with_name("native.json.gz")
        for bad in ({"header": {"format": "AIF1/1"}}, {"header": {"redacted": 1, "designs": [{}]}},
                    {"header": {"redacted": 1}, "actions": []}, {"frames": []}):
            self.responses = [bad]
            self.invoke("replay", "r_1", "-o", dst, code=2)
            self.assertFalse(dst.exists())

    def test_my_replays(self):
        shared = {"header": {"redacted": 1}}
        missing = HTTPError("https://example.invalid", 404, "Not Found", {}, io.BytesIO(b"{}"))
        limited = HTTPError("https://example.invalid", 429, "Slow down", {}, io.BytesIO(b"{}"))
        folder = self.src.with_name("replays")
        listing = {"matches": [dict(match_id=f"r_{i}") for i in range(3)]}
        self.responses = [listing, shared, missing, shared]
        result = self.invoke("replay", "--mine", "-o", folder)
        self.assertEqual([x["match_id"] for x in result["failed"]], ["r_1"])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["r_0.replay.json.gz", "r_2.replay.json.gz"])
        self.assertEqual([c[3] for c in self.calls], [True, False, False, False])
        self.responses = [listing, limited]
        self.invoke("replay", "--mine", "-o", folder, code=2)
        self.responses = [{"matches": [dict(match_id="../x")]}]
        self.invoke("replay", "--mine", "-o", folder, code=2)
        self.assertFalse(self.responses)

    def test_no_redirect(self):
        self.assertIsNone(cli.NoRedirect().redirect_request(None, None, 307, "", {}, "https://example.invalid"))


if __name__ == "__main__":
    unittest.main()
