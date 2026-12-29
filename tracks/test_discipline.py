import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from arena_export import export
from discipline import incidents
from ladder import Ladder, CIRCUITS, IDS, now
from rank_local import ledger
from workshop import PRESETS, request


class DisciplineTests(unittest.TestCase):
    def test_decisions_and_chains(self):
        hit = dict(seat=0,turn=10,reason="rear_end",other=1,decision="penalty")
        stats = dict(penalties=[dict(seat=0,turn=10,reason="rear_end"),
                                dict(seat=0,turn=80,reason="yellow_pass"),
                                dict(seat=0,turn=90,reason="weaving",revoked=True)],
                     reviews=[hit,hit,dict(hit,turn=30,other=2),dict(hit,turn=55),
                              dict(hit,turn=120,decision="racing_incident"),
                              dict(hit,turn=130,reason="wall"),dict(hit,turn=140,decision="warning"),
                              dict(hit,turn=150,decision="disqualified",reason="repeat_contact")])
        self.assertEqual([(i["turn"],i["collision"]) for i in incidents(stats,0)],
                         [(10,True),(80,False),(150,True)])
        self.assertFalse(incidents(stats,1))
        stats["penalties"][0]["id"] = 1
        stats["tickets"] = [[dict(id=1,seat=0,status="REVOKED")]]
        self.assertEqual([i["turn"] for i in incidents(stats,0)],[30,80,150])

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"db"
        self.league = Ladder(self.path)
        self.addCleanup(self.league.close)
        self.file = self.path.with_name("bot.py")
        self.file.write_text("print(1)",encoding="utf8")
        for team in ("A","B","C"):
            request(team,"build",PRESETS[0],db=self.path)
            with patch("ladder.preflight",return_value={}):
                self.league.register(team,self.file)

    def race(self, collision=False, clean=False, series="",mode="placement"):
        rows = []
        for team,entry in self.league.roster().items():
            cases = [] if team!="A" or clean else [dict(turn=55,collision=collision,
                                                        reason="rear_end" if collision else "second_block")]
            rows.append(dict(team=team,version=entry["version"],revision=entry["revision"],
                             grid=len(rows)+1,place=len(rows)+1,incidents=cases,qualifying=None,
                             status="OK",finish=None,slides=0))
        event = dict(track=IDS[0],kind=CIRCUITS[IDS[0]],cars=rows,mode=mode,time=now())
        with self.league.db:
            return self.league.db.execute("INSERT INTO races(rules,series,data) VALUES(?,?,?)",
                (self.league.race_rules(series),series,json.dumps(event))).lastrowid

    def test_incidents_do_not_block_schedule_or_review(self):
        league = self.league
        self.race(True,series="cup")
        self.race(True,mode="trial")
        for _ in range(2):
            self.race(True)
        self.assertFalse(league.eligibility()["A"]["suspended"])
        race = self.race(True)
        args = SimpleNamespace(cmd="status",team="A",version_id=None)
        status = ledger(args,league,None,None)
        self.assertEqual(status["state"],"active")
        self.assertEqual(status["discipline"]["incidents"][0]["seconds"],5.5)
        plan = league.next_plan(league.events(),league.roster(),False)
        self.assertEqual(set(plan["teams"]),{"A","B","C"})
        self.assertEqual(status["discipline"]["collisions"],3)
        public = export(league.standings(),dict(events=league.events()))
        self.assertNotIn("print(1)",json.dumps(public))
        shown = next(e for e in public["board"]["standings"] if e["team"]=="A")["discipline"]
        self.assertFalse(shown["suspended"])
        self.assertEqual(shown["count_unit"], "race")
        self.assertIsNone(shown["violation_limit"])
        with self.assertRaises(ValueError):
            league.revoke(race,"B",55,"invalid")
        for _ in range(2):
            self.assertFalse(league.revoke(race,"A",55,"overturned")["suspended"])
        self.assertEqual(ledger(args,league,None,None)["state"],"active")
        from contextlib import closing
        with closing(Ladder(self.path)) as reopened:
            self.assertEqual(reopened.eligibility()["A"]["collisions"],2)
        self.assertIn("A",league.next_plan(league.events(),league.roster(),False)["teams"])

    def test_version_identity_and_preflight(self):
        league = self.league
        for _ in range(4):
            self.race()
        self.assertFalse(league.eligibility()["A"]["suspended"])
        self.race()
        renamed = self.file.with_name("renamed.py")
        renamed.write_text("print(1)\n",encoding="utf8")
        with patch("ladder.preflight",return_value={}):
            league.register("A",renamed)
        self.assertFalse(league.eligibility()["A"]["suspended"])
        renamed.write_text("print(2)",encoding="utf8")
        with patch("ladder.preflight",side_effect=ValueError("rejected")),self.assertRaises(ValueError):
            league.register("A",renamed)
        self.assertFalse(league.eligibility()["A"]["suspended"])
        with patch("ladder.preflight",return_value={}) as check:
            league.register("A",renamed)
            self.assertFalse(league.eligibility()["A"]["suspended"])
            self.assertEqual(league.eligibility()["A"]["violations"],5)
            league.register("A",self.file)
            self.assertEqual(check.call_count,2)
        self.assertFalse(league.eligibility()["A"]["suspended"])

    def test_live_stewards_and_legacy_replay(self):
        from test_defense import race, MirrorDriver, inputs
        from ladder import save_replay
        from discipline import evidence
        for crash in (False, True):
            g = race()
            for i,c in enumerate(g.cars):
                c.update(s=120.-(7 if crash else 20)*i, v=45.+(15 if crash else 1)*i, left=0.)
            bots = [MirrorDriver(g.observe(i)) for i in range(2)]
            bots[1].target = 46.
            for _ in range(6 if crash else 60):
                g.step({i:dict(pedal=.14,steer=0.,pit=0,boost=0) if crash else inputs(g,i,b,g.observe(i))
                        for i,b in enumerate(bots)})
            result = g.result()
            file = save_replay(self.league.folder,dict(names=["A","B"],result=result))
            offender = int(crash)
            expected = [dict(turn=2 if crash else 55,reason="rear_end" if crash else "second_block",
                             collision=crash)]
            self.assertEqual(incidents(result["stats"],offender),expected)
            self.assertFalse(incidents(result["stats"],1-offender))
            car = dict(team="AB"[offender],grid=offender+1)
            self.assertEqual(evidence(car,dict(file=str(file)),self.league.folder),expected)

    def test_parallel_window_and_expiry(self):
        for _ in range(3):
            self.race(True)
        for _ in range(8):
            self.race(clean=True)
        row = self.league.eligibility()["A"]
        self.assertEqual((row["races"],row["collisions"],row["suspended"]),(10,2,False))

    def test_only_confirmed_cheating_suspends(self):
        from discipline import account_discipline
        hits=[dict(turn=i,reason="rear_end",collision=True) for i in (10,60,110)]
        starts=[(dict(id=i,track="spa"),dict(version=i,incidents=hits)) for i in range(12)]
        t=1798329600
        row=account_discipline(starts,t)
        self.assertEqual((row["violations"],row["collisions"],len(row["incidents"])),(10,10,30))
        self.assertFalse(row["suspended"])
        self.assertIsNone(row["violation_limit"])
        for events in ([],starts):
            hold=account_discipline(events,t+1,blocked=True)
            self.assertTrue(hold["suspended"])
            self.assertIsNone(hold["resume_at"])
            self.assertTrue(account_discipline(events,t+365*86400,blocked=True)["suspended"])
            self.assertFalse(account_discipline(events,t+2,blocked=False)["suspended"])

    def test_disqualify_keeps_unaffected_ties_and_rejects_reserves(self):
        from discipline import disqualify
        cars=[dict(team=t,place=p) for t,p in zip("ABCDE",[1,2,2,4,None])]
        cars[-1]["reserve"]=True
        with self.assertRaises(ValueError):
            disqualify(cars,["A","E"])
        disqualify(cars,["A","B"])
        self.assertEqual([c["place"] for c in cars],[None,None,1,2,None])
        self.assertEqual((cars[0]["status"],cars[1]["points"]),("DSQ",0))
