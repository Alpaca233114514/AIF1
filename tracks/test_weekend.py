import json
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from game import GRIP19, IDS, ROOT
from ladder import Ladder, audit, season_entry
from qualifying import Qualifying, rank_laps, stage_plan
from weekend import weekend, apply_drops
from workshop import PRESETS, request


class AeroWeekendTests(unittest.TestCase):
    def test_shared_trial_uses_one_model(self):
        from constructor import AERO_TRIAL, Machine
        from grand_prix import GrandPrix

        with self.assertRaises(ValueError):
            Qualifying(2,0,track="spa",stage="Q1")
        for n,cls,options in ((2,Qualifying,dict(stage="Q")), (22,Qualifying,dict(stage="Q1")),
                              (16,Qualifying,dict(stage="Q2")), (10,Qualifying,dict(stage="Q3")),
                              (2,GrandPrix,dict(mode="short")), (2,GrandPrix,dict(mode="gp"))):
            designs = [PRESETS[0]]*n
            game = cls(n,0,designs,track="spa",aero_model=AERO_TRIAL,**options)
            self.assertEqual(game.machines[0].drag,Machine(PRESETS[0],aero_model=AERO_TRIAL).drag)
            self.assertEqual(json.loads(game.encode(0))["aero_model"],AERO_TRIAL)
            result = game.result()
            self.assertEqual(result["stats"]["aero_model"],AERO_TRIAL)
            self.assertEqual(game.header()["aero_model"],AERO_TRIAL)
            self.assertIsNone(game.carry)
            self.assertNotIn("aero_model",cls(n,0,designs,track="spa",**options).header())

    def test_slow_driving_and_trial_replay(self):
        from constructor import AERO_TRIAL
        from grand_prix import GrandPrix
        from verify import verify
        from arena.recording import Recorder
        game = GrandPrix(2,0,PRESETS[:2],track="shanghai",mode="short",aero_model=AERO_TRIAL)
        game.sample_stride = 0
        rec = Recorder(game,["a","b"],actions_only=True)
        while not game.done:
            frame = game.step({i:game.decode(i,"5 0 0 2") for i in range(2) if game.driver_active(i)})
            rec.append(frame,game.turn,game.done)
        rec.doc["result"] = game.result()
        self.assertTrue(all(c["reason"]=="slow_driving" for c in game.cars))
        self.assertEqual(verify(rec.doc),game.turn)
        rec.doc["header"].pop("aero_model")
        with self.assertRaises(ValueError):
            verify(rec.doc)


class TimingTests(unittest.TestCase):
    def test_deadline_and_deletion(self):
        g = Qualifying(2,0,track="spa",stage="Q")
        for c in g.cars:
            c["lane"] = "TRACK"
        g.close_lap(0,479999000)
        g.close_lap(1,480000000)
        self.assertEqual(g.cars[0]["lap_type"],"FLY")
        self.assertIsNone(g.cars[1]["flying_us"])
        g.close_lap(0,589999500)
        self.assertEqual(g.best,[110001,None])
        self.assertIsNone(g.cars[0]["flying_us"])
        g.close_lap(1,100000000)
        g.close_lap(1,210000499)
        g.invalidate(1,"abort")
        g.close_lap(1,315000000)
        self.assertEqual(g.best,[110001,110000])
        self.assertEqual(g.lap_log[1][-1]["deleted"],"abort")
        self.assertEqual(g.cars[1]["attempts_left"],0)

    def test_interpolation(self):
        g = Qualifying(2,0,track="monza",stage="Q")
        g.turn = 2000
        g.crossings = []
        for i,c in enumerate(g.cars):
            c.update(lane="TRACK",s=g.length-5+.3*i,passed=len(g.checkpoints),splits=[50,60])
            g.close_lap(i,100000000)
            g.advance(i,10.)
        for when,i in g.crossings:
            g.close_lap(i,round(when*1000000))
        self.assertEqual(g.best,[100050,100047])
        self.assertEqual(g.order,[1,0])

    def test_ties(self):
        def lap(end):
            return [dict(ms=87000,end_us=end,deleted=None)]
        order,_ = rank_laps([lap(5),lap(4),lap(4),[],[]],[4,3,2,1,0])
        self.assertEqual(order,[1,2,0,4,3])

    def test_queue_and_intent(self):
        g = Qualifying(2,0,track="spa",stage="Q")
        self.assertEqual(json.loads(g.encode(0)),g.observe(0))
        wait = g.decode(0,"0 0 0 1 0")
        go = g.decode(0,"0 0 0 2 1")
        g.step({0:wait,1:go})
        self.assertEqual(g.cars[0]["lane"],"GARAGE")
        self.assertEqual(g.cars[1]["compound"],"MEDIUM")
        for _ in range(20):
            g.step({0:go,1:go})
        self.assertEqual(g.cars[0]["release_turn"],20)
        self.assertNotIn("cut_ms",g.observe(0)["qualifying"])
        with self.assertRaises(ValueError):
            g.decode(0,"0 0 0 1 3")

    def test_shadow(self):
        g = Qualifying(2,0,track="spa",stage="Q")
        g.control.active = [0,1]
        g.cars[0].update(lap_type="FLY",s=100.,lane="TRACK")
        g.cars[1].update(lap_type="COOL",s=110.,lane="TRACK")
        for front,vsc,contact in (("COOL",False,False),("FLY",False,False),
                                  ("OUT",True,False),("OUT",False,True)):
            g.cars[1]["lap_type"] = front
            g.control.vsc = vsc
            g.close_pairs.clear()
            for _ in range(20):
                g.review_traffic(g.cars,[dict(brake=1,reasons={"contact"} if contact else set()),{}])
        self.assertEqual([s["reason"] for s in g.shadow],
                         ["yield_review","both_flying","flag","contact_review"])
        self.assertFalse(g.control.penalties)


class WeekendTests(unittest.TestCase):
    def simulate(self, n, mode, failures=0):
        def run(stage, entrants, fallback):
            nonlocal failures
            best = [None if failures>0 or j==0 else 10000-j for j in range(len(entrants))]
            failures -= 1
            order = sorted(fallback,key=lambda j:best[j] or 99999)
            q = dict(order=order,best_ms=best,shadow=[],attempts=[[] for _ in entrants])
            h = dict(track="spa",physics=GRIP19,mode=mode,qualifying=dict(stage=stage,fallback=fallback))
            result = dict(stats=dict(qualifying=q,penalties=[]),match_wall_exceeded=False,
                          bots=[dict(faults=[]) for _ in entrants])
            return dict(header=h,result=result,names=entrants),stage
        return weekend("spa",mode,list(range(n)),None,12,run)

    def test_sizes_and_elimination(self):
        for n, sizes in ((22,[22,16,10]),(17,[17,16,10]),(16,[16,10]),(11,[11,10]),
                         (10,[10]),(8,[8]),(2,[2])):
            for mode in ("short","gp"):
                g = self.simulate(n,mode)
                self.assertEqual([len(s["entries"]) for s in g["sessions"]],sizes if mode=="gp" else [n])
                self.assertEqual(sorted(g["grid"]),list(range(n)))
                self.assertEqual(g["grid"][-1],g["draw"][0])
        with self.assertRaises(ValueError):
            stage_plan(1,"gp")

    def test_retry_and_drops(self):
        self.assertTrue(self.simulate(8,"gp",1)["sessions"][0]["void"])
        with self.assertRaises(RuntimeError):
            self.simulate(8,"short",1)
        with self.assertRaises(RuntimeError):
            self.simulate(8,"gp",2)
        self.assertEqual(apply_drops([0,1,2,3,4],[dict(entry=0,places=3),dict(entry=2,places=3)]),
                         [1,3,4,0,2])


class SharedLadderTests(unittest.TestCase):
    def test_packages(self):
        entry = dict(revision=1,version=1,design=PRESETS[0],setups={})
        for i,k in enumerate(IDS[:3]):
            d = deepcopy(entry["design"])
            d["front_wing"]["angle"] += i+1
            entry["setups"][k] = d
        with self.assertRaises(ValueError):
            season_entry("A",entry,IDS)
        entry["setups"].pop(IDS[2])
        self.assertEqual(season_entry("A",entry,IDS)["packages"],3)
        with self.assertRaises(ValueError):
            season_entry("A",entry,IDS,{})

    def test_cup_freezes_revisions(self):
        with TemporaryDirectory() as tmp, patch("ladder.preflight"):
            db = Path(tmp)/"test.db"
            with closing(Ladder(db,shared=True)) as league:
                for t in ("A","B"):
                    request(t,"build",PRESETS[0],db=db)
                    league.register(t,ROOT/"drivers/pace.py")
                original = league.roster()["A"]
                with patch.object(league,"weekend",side_effect=RuntimeError("stop after lock")):
                    with self.assertRaisesRegex(RuntimeError,"stop after lock"):
                        league.cup("S",1,False)
                league.register("A",ROOT/"drivers/vector.py")
                with patch.object(league,"weekend",side_effect=RuntimeError("resume")) as run:
                    with self.assertRaisesRegex(RuntimeError,"resume"):
                        league.cup("S",1,False)
                    locked = run.call_args.args[1]["A"]
                    self.assertEqual(locked["revision"],original["revision"])
                    self.assertEqual(locked["files"],original["files"])
                    self.assertNotEqual(locked["revision"],league.roster()["A"]["revision"])

    def test_grip19_one_q_and_one_race(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"test.db"
            with closing(Ladder(db,shared=True,physics=GRIP19)) as league:
                for t,driver in (("A","free.py"),("B","free.py")):
                    request(t,"build",PRESETS[0],db=db)
                    league.register(t,ROOT/"drivers"/driver)
                event = league.run(1)["events"][0]
                self.assertEqual(event["surface"],dict(version="surface-2",weather="lasting"))
                self.assertEqual([c["used"] for c in event["cars"]],[["WET"]]*2)
                self.assertEqual([s["stage"] for s in event["qualifying"]["sessions"]],["Q"])
                self.assertEqual(audit([event])["replays"],2)
                self.assertEqual([c["completed"] for c in event["cars"]],[12,12])
                event["qualifying"]["grid"].reverse()
                with self.assertRaises(ValueError):
                    audit([event])
            with closing(Ladder(db,shared=False)) as old:
                self.assertFalse(old.events())
                self.assertFalse(old.roster())
