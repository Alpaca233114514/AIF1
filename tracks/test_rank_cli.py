"""Meow CLI contract tests. No Internet, account or production submission required."""
from contextlib import redirect_stderr, redirect_stdout
import gzip
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import rank_cli


class RankClientTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root/"driver.cpp"
        self.program = "int main() {}\r\n"
        self.src.write_bytes(self.program.encode())
        self.calls = []
        self.responses = []
        env = patch.dict(os.environ, dict(MEOW_ARENA="https://rank.example",MEOW_GAME="aif1",
                    MEOW_REPLAY_ORIGIN="https://replays.example",MEOW_TOKEN="test-only-token"))
        env.start()
        self.addCleanup(env.stop)
        op = patch.object(rank_cli, "build_opener", return_value=self)
        op.start()
        self.addCleanup(op.stop)

    def open(self, req, timeout):
        url = urlsplit(req.full_url)
        self.calls.append((url.netloc,url.path,parse_qs(url.query),req.get_header("Authorization"),
                           json.loads(req.data) if req.data else None))
        if url.path=="/api/rank/games":
            value = {"games":[{"game_id":"aif1"},{"game_id":"soccer_2v2"}],"default_game_id":"soccer_2v2"}
        else:
            value = self.responses.pop(0)
        payload = value if isinstance(value,bytes) else json.dumps(value).encode()
        response = io.BytesIO(gzip.compress(payload))
        response.headers = {"Content-Encoding":"gzip"}
        return response

    def cli(self,*args,code=0):
        out,err = io.StringIO(),io.StringIO()
        with redirect_stdout(out),redirect_stderr(err):
            result = rank_cli.main(list(map(str,args))+["--json"])
        self.assertEqual(result,code,err.getvalue() or out.getvalue())
        self.assertNotIn("test-only-token",err.getvalue()+out.getvalue())
        return json.loads(err.getvalue() if code==2 else out.getvalue())

    def test_flags_never_turn_local_into_an_upload(self):
        self.assertEqual(self.cli("--local","games")["games"][0]["seats_per_match"],22)
        for args in (("--local","spec"),("spec","--local")):
            spec = self.cli(*args)
            self.assertEqual((spec["laps"], spec["seats_per_match"]), (12,22))
        self.assertEqual(len(self.cli("--local","opponents")["opponents"]),7)
        self.cli("--local","submit",self.src,"--db",self.root/"absent.db",code=2)
        self.assertEqual(self.calls,[])

    def test_local_f1_never_uploads(self):
        self.cli("--f1","submit",self.src,code=2)
        self.assertEqual(self.cli("--local","spec","--f1")["physics"],"grip-20")
        ids = {r["bot_id"] for r in self.cli("--local","--f1","opponents")["opponents"]}
        self.assertIn("ai:aif1:free",ids)
        self.cli("--local","--f1","test",self.src,"--opp","ai:aif1:vector",code=2)
        self.assertFalse(self.calls)

    def test_f1_practice_tiers(self):
        tiers = self.cli("--local","--f1","opponents","--q","陪练")["opponents"]
        self.assertEqual([(r["bot_id"],r["name"]) for r in tiers],
                         [("ai:aif1:weak","弱陪练"),("ai:aif1:medium","中陪练"),("ai:aif1:strong","强陪练")])
        self.assertFalse(self.cli("--local","opponents","--q","陪练")["opponents"])
        self.cli("--local","--f1","test",self.src,"--opp","ai:aif1:weak","--opp","ai:aif1:weak",code=2)
        self.cli("--local","test",self.src,"--opp","ai:aif1:strong",code=2)
        self.assertFalse(self.calls)

    def test_no_fallback_to_default_sport(self):
        self.cli("--game","absent","submit",self.src,code=2)
        self.cli("test",self.src,"--game","soccer_2v2",code=2)
        self.assertTrue(all(path=="/api/rank/games" and auth is body is None
                            for _,path,_,auth,body in self.calls))

    def test_public_multicar_queries_and_private_filter(self):
        seats = [dict(name=str(i)) for i in range(8)]
        self.responses = [dict(matches=[dict(match_id="m",seats=seats)]),dict(entries=[])]
        self.assertEqual(self.cli("--game","aif1","matches","--page","2")["matches"][0]["seats"],seats)
        self.assertEqual(self.calls[-1][2]["page"],["2"])
        self.assertIsNone(self.calls[-1][3])
        self.cli("board","--around-me")
        self.assertEqual(self.calls[-1][2]["around_me"],["1"])
        self.assertEqual(self.calls[-1][3],"Bearer test-only-token")

    def test_submit_and_poll(self):
        self.responses = [dict(version_id="v1",state="queued"),dict(state="preflight"),dict(state="active")]
        result = self.cli("submit",self.src,"--wait","--note","v1","--bot-name","Nova")
        self.assertEqual(result["state"],"active")
        self.assertEqual(self.calls[1][4],dict(game_id="aif1",source=self.program,lang="cpp17",
                                              force=False,note="v1",bot_name="Nova"))
        self.assertEqual(self.calls[-1][1],"/api/rank/submissions/v1")
        self.assertIn("wait",self.calls[-1][2])
        self.assertTrue(all(c[3]=="Bearer test-only-token" for c in self.calls[1:]))

    def test_test_game_and_download(self):
        self.responses = [dict(test_game_id="t_2",status="queued"),dict(status="done"),b'{"result":{}}']
        file = self.root/"race.json.gz"
        self.cli("test",self.src,"--track","shanghai","--opp","ai:aif1:vector","--seed","42","--swap","-o",file)
        self.assertEqual(self.calls[1][4],dict(game_id="aif1",source=self.program,lang="cpp17",
                        swap_seats=True,seed=42,map_id="shanghai",opponent_bot_id="ai:aif1:vector"))
        self.assertEqual(self.calls[-1][1],"/api/rank/test-games/t_2/replay")
        self.assertEqual(json.loads(gzip.decompress(file.read_bytes())),dict(result={}))

    def test_public_replay_never_sends_token_or_overwrites(self):
        self.responses = [gzip.compress(b'{"race":1}'),b"changed"]
        file = self.root/"race.json"
        self.cli("replay","a/b","-o",file)
        self.assertEqual(self.calls[0][:2],("replays.example","/api/rank/replays/a%2Fb.txt.gz"))
        self.assertIsNone(self.calls[0][3])
        self.cli("replay","second","-o",file,code=2)
        self.assertEqual(file.read_bytes(),b'{"race":1}')

    def test_missing_token_and_failed_compile(self):
        with patch.dict(os.environ,MEOW_TOKEN=""):
            self.cli("me",code=2)
            self.assertEqual(len(self.calls),1)
        self.responses = [dict(latest_version_id="v1"),dict(state="compile_error")]
        self.assertEqual(self.cli("status","--wait",code=1)["state"],"compile_error")
