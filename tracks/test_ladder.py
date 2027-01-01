import gzip
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from copy import deepcopy
from pathlib import Path

from game import CIRCUITS, IDS, ROOT, read_circuits
from ladder import Ladder, VOID_COOLDOWN, admission, audit, main
from weekend import VoidWeekend
from ladder_rules import MODES, board, championship, composite_board, points, schedule, qualifying_grid
from workshop import request, PRESETS


def entries(n, catalog=CIRCUITS):
    return {str(i):dict(version=1,tickets={k:"base" for k in catalog}) for i in range(n)}


def event(teams,track,kind):
    cars = points([dict(team=t,version=1,ticket="base",finish=i+1,qualifying=i+1,grid=i+1,
                        status="OK",slides=0,peak_kmh=300) for i,t in enumerate(teams)])
    return dict(track=track,kind=kind,cars=cars)


class RatingTests(unittest.TestCase):
    def test_composite_placement_ranks(self):
        roster = entries(3)
        catalog = {k:k for k in "abcd"}
        def run(events):
            return composite_board(events,roster,catalog,official_teams={"2"})
        for r in run([]):
            self.assertEqual((r["rating"],r["rank"],r["bt_rating"],r["gp_average"]),(0,0,0,0))
            self.assertTrue(r["provisional"])
        events = [event(roster,k,k) for k in "aaabbbcd"]
        for sample in (events[:1], events[:7], events[:7]*2):
            rows = run(sample)
            self.assertEqual([r["rank"] for r in rows],[0,0,0])
            self.assertTrue(all(r["provisional"] for r in rows))
            self.assertGreater(rows[0]["rating"],80)
        original = board(events,roster,catalog,False,official_teams={"2"})
        ranked = run(events)
        self.assertEqual([r["bt_rating"] for r in ranked],[r["rating"] for r in original])
        self.assertEqual([r["rank"] for r in ranked],[1,2,3])
        self.assertEqual([r["gp_average"] for r in ranked],[25,18,15])
        self.assertEqual(ranked[1]["rating"],63.2)
        self.assertEqual((ranked[0]["win_rate"],ranked[2]["podium_rate"]),(1,1))
        roster["0"]["version"] = 2
        r = run(events)[-1]
        self.assertEqual((r["team"],r["rank"],r["races"],r["rating"]),("0",0,0,0))

    def test_composite_classification_and_type_balance(self):
        roster = entries(4)
        ev = [event(roster,k,k) for k in "aaaaab"]
        for race in ev:
            a,b,c,d = race["cars"]
            race["cars"].append(dict(team="past",version=1,place=None))
            a["reserve"] = True
            c["place"] = b["place"]
            d["place"] = None
        for car in ev[-1]["cars"]:
            car["place"] = None
        rows = composite_board(ev,roster,{"a":"a","b":"b"},official_teams=set())
        self.assertEqual([r["gp_average"] for r in rows],[8.25,8.25,0,0])
        self.assertEqual(rows[0]["gp_by_kind"],{"a":{"points":82.5,"races":5},"b":{"points":0,"races":1}})
        self.assertEqual(rows[-1]["gp_by_kind"],{})
        self.assertEqual(rows[0]["rating"],rows[1]["rating"])
        self.assertEqual([r["rank"] for r in rows],[1,1,3,0])
        self.assertEqual((rows[-1]["team"],rows[-1]["races"]),("0",0))
        self.assertEqual(rows[0]["podiums"],5)

    def test_placement_excludes_reserves_and_survives_opponent_updates(self):
        roster = entries(9)
        catalog = {k:k for k in "abcd"}
        events = [event(list(roster)[:8],k,k) for k in catalog]
        for e in events:
            e["cars"][-1]["reserve"] = True
        def rows():
            return composite_board(events,roster,catalog,official_teams={"0"})
        self.assertTrue(all(r["rank"] == 0 for r in rows()))
        events[0]["cars"][-1]["reserve"] = False
        for t in list(roster)[1:8]:
            roster[t]["version"] = 2
        events.append(event(["8","0"],"a","a"))
        table = rows()
        self.assertEqual((table[0]["team"],table[0]["rank"],table[0]["opponents"]),("0",1,8))
        self.assertEqual((table[1]["team"],table[1]["rank"]),("8",0))
        self.assertGreater(table[1]["rating"],table[0]["rating"])
        self.assertTrue(all(r["provisional"] for r in table[1:]))

    def test_official_ladder_pair_weights_and_anchor(self):
        roster = entries(12)
        race = event(roster,"spa","fast")
        with patch("ladder_rules.bt.solve", return_value=dict.fromkeys(roster,0)) as solve:
            board([race],roster,{},official_teams={"10","11"})
        games = solve.call_args.args[0]
        self.assertEqual(len(games),66+12)
        self.assertEqual(games["0","1"],[1.,1.])
        self.assertEqual(games["0",""],(1.,.5))
        rows = board([race],roster,{},official_teams={"10","11"})
        self.assertAlmostEqual(rows[-1]["rating"],-rows[-2]["rating"])
        self.assertGreater(rows[0]["rating"],1000)
        self.assertTrue(all(r["provisional"] and r["races"]==1 for r in rows))

    def test_official_ladder_new_versions_ties_and_no_reference(self):
        roster = entries(4)
        events = [event(roster,k,"fast") for k in "abcd"]
        for race in events:
            for car in race["cars"][1:]:
                car["place"] = None
        roster["3"]["version"] = 2
        rows = {r["team"]:r for r in board(events,roster,{},samples=5,official_teams={"1","3"})}
        self.assertGreater(rows["0"]["rating"],0)
        self.assertEqual(rows["0"]["bootstrap_95"],[rows["0"]["rating"]]*2)
        self.assertEqual(rows["1"]["rating"],rows["2"]["rating"])
        self.assertEqual(rows["1"]["rating"],0)
        self.assertEqual((rows["3"]["races"],rows["3"]["rating"]),(0,0))
        self.assertAlmostEqual(sum(r["rating"] for r in board(events,roster,{},official_teams={"3"})),0,delta=.02)
        self.assertTrue(all(r["rating"]==0 for r in board([],roster,{},official_teams={"1"})))

    def test_even_and_retirement(self):
        roster = entries(3)
        self.assertTrue(all(r["rating"]==1500 for r in board([],roster,CIRCUITS)))
        events = [event(roster,k,v) for k,v in CIRCUITS.items()]
        table = board(events,roster,CIRCUITS)
        self.assertEqual(table[0]["team"],"0")
        self.assertFalse(table[0]["provisional"])
        self.assertEqual(table[1]["rating"],1500)
        roster["0"]["version"]+=1
        rows = {r["team"]:r for r in board(events,roster,CIRCUITS)}
        self.assertEqual(rows["0"]["races"],0)
        self.assertEqual(rows["0"]["rating"],1500)
        self.assertTrue(rows["0"]["provisional"])
        self.assertGreater(rows["1"]["rating"],1500)
        self.assertEqual(rows["2"]["opponents"],1)

    def test_weight_by_category(self):
        roster = entries(2)
        events = [event(roster,"a","fast") for _ in range(6)]+[event(["1","0"],"b","slow")]
        table = board(events,roster,{"a":"fast","b":"slow"})
        self.assertEqual([x["rating"] for x in table],[1500,1500])

    def test_groups_and_modes(self):
        catalog = dict(CIRCUITS,other="speed")
        roster = entries(28,catalog)
        events,seen=[],set()
        for i in range(20):
            p = schedule(events,roster,catalog)
            self.assertEqual(p["mode"],MODES[i%10])
            self.assertEqual(len(set(p["teams"])),22)
            key=(p["track"],tuple(sorted(p["teams"])))
            self.assertNotIn(key,seen)
            seen.add(key)
            events.append(event(p["teams"],p["track"],p["kind"]))
        self.assertEqual({e["track"] for e in events},set(catalog))
        self.assertTrue(all(r["races"]>0 for r in board(events,roster,catalog)))

    def test_grid_sizes(self):
        for n in (2, 8, 14, 22, 23):
            roster = entries(n)
            self.assertEqual(len(schedule([],roster,CIRCUITS)["teams"]),min(n,22))
            self.assertEqual(len(schedule([],roster,CIRCUITS,classic=True)["teams"]),min(n,8))

    def test_dedup_and_new_track(self):
        roster = entries(8)
        events = [event(roster,k,v) for k,v in CIRCUITS.items()]
        self.assertIsNone(schedule(events,roster,CIRCUITS))
        for r in roster.values():
            r["tickets"]["new"]="base"
        self.assertEqual(schedule(events,roster,dict(CIRCUITS,new="speed"))["track"],"new")
        roster["0"]["tickets"][IDS[0]]="different"
        self.assertIsNone(schedule(events,roster,CIRCUITS))
        roster["0"]["version"]+=1
        self.assertIsNotNone(schedule(events,roster,CIRCUITS))

    def test_first_weekend_per_active_version(self):
        roster = entries(23)
        self.assertIsNone(schedule([],entries(1),CIRCUITS,new_only=True))
        first = schedule([],roster,CIRCUITS,new_only=True)
        history = [event(first["teams"],first["track"],first["kind"])]
        second = schedule(history,roster,CIRCUITS,new_only=True)
        self.assertEqual(set(first["teams"])|set(second["teams"]),set(roster))
        history.append(event(second["teams"],second["track"],second["kind"]))
        self.assertIsNone(schedule(history,roster,CIRCUITS,new_only=True))
        self.assertIsNotNone(schedule(history,roster,CIRCUITS))
        roster["1"]["version"] += 1
        self.assertIn("1",schedule(history,roster,CIRCUITS,new_only=True)["teams"])

    def test_close_cutoff(self):
        roster = entries(9)
        with self.assertRaises(ValueError):
            admission([],roster,CIRCUITS)
        races=[]
        for i,(track,kind) in enumerate(CIRCUITS.items()):
            for excluded in range(9):
                names=[t for t in roster if int(t)!=excluded]
                if i%2:
                    names.reverse()
                races.append(event(names,track,kind))
        self.assertEqual(len(admission(races,roster,CIRCUITS)["deciders"]),2)
        result=board(races,roster,CIRCUITS,samples=40)
        self.assertTrue(all(len(r["bootstrap_95"])==2 for r in result))

    def test_grid_rotation_and_splits(self):
        results = {t:dict(finish=90,splits=[30,60]) for t in "DCBA"}
        results["B"] = dict(finish=None,splits=[])
        self.assertEqual(qualifying_grid(results,2),list("CDA"))
        results["A"]["splits"] = [31,59]
        results["D"]["splits"] = [29,60]
        self.assertEqual(qualifying_grid(results,2),list("ADC"))

    def test_cup_points(self):
        cars=points([dict(team=str(i),finish=x) for i,x in enumerate([77,77,88,None])])
        self.assertEqual([r["points"] for r in cars],[7.5,7.5,6,0])
        self.assertEqual([r["rank"] for r in championship([dict(cars=cars)])],[1,1,3,4])

    def test_score_cutoff_never_creates_negative_points(self):
        for mode, cutoff, total in (("sprint",8,36), ("short",8,36), ("gp",10,101)):
            with self.subTest(mode=mode):
                cars = []
                for seat in range(22):
                    t = 90 + (cutoff-1 if seat == cutoff else seat)
                    car = dict(finish=t, status="OK")
                    if mode != "sprint":
                        car.update(classified=True, completed=12, lap_start=t)
                    cars.append(car)
                ranked = points(cars,mode)
                self.assertEqual(sum(c["points"] for c in ranked), total)
                self.assertEqual([c["points"] for c in ranked[cutoff-1:cutoff+1]], [.5,.5])
                self.assertTrue(all(c["points"]==0 for c in ranked[cutoff+1:]))

    def test_unknown_scoring_format_cannot_fall_back_to_short(self):
        with self.assertRaises(ValueError):
            points([], "typo")

    def test_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/"new.json").write_text("{}")
            (p/"circuits.json").write_text('{"new":"technical"}')
            self.assertEqual(read_circuits(p),{"new":"technical"})
            (p/"circuits.json").write_text('{"../new":"technical"}')
            with self.assertRaises(ValueError):
                read_circuits(p)


class CircuitLedgerTests(unittest.TestCase):
    def test_void_weekend_defers_only_that_draw_across_restart(self):
        roster = entries(2)
        for i,e in enumerate(roster.values()):
            e["revision"] = i+1
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"watch.db"
            league = Ladder(path)
            try:
                first = league.next_plan([],roster,True)
                with patch.object(league,"roster",return_value=roster), patch.object(
                        league,"weekend",side_effect=VoidWeekend("no times")), patch("ladder.time.time",return_value=100):
                    with self.assertRaises(VoidWeekend):
                        league.run(1,new_only=True)
            finally:
                league.close()
            league = Ladder(path)
            try:
                self.assertEqual(league.events(),[])
                with patch("ladder.time.time",return_value=101):
                    self.assertNotEqual(league.next_plan([],roster,True)["track"],first["track"])
                    changed = deepcopy(roster)
                    changed["0"]["revision"] += 5
                    self.assertEqual(league.next_plan([],changed,True),first)
                    with patch("ladder.CIRCUITS",{first["track"]:first["kind"]}):
                        self.assertIsNone(league.next_plan([],roster,True))
                with patch("ladder.time.time",return_value=100+VOID_COOLDOWN):
                    self.assertEqual(league.next_plan([],roster,True),first)
            finally:
                league.close()

    def test_watch_survives_void_but_reports_unexpected_errors(self):
        with tempfile.TemporaryDirectory() as tmp, patch("sys.argv",["ladder.py","watch","--new-only",
                "--db",str(Path(tmp)/"watch.db")]), patch("ladder.time.sleep") as sleep, patch("builtins.print") as log:
            with patch.object(Ladder,"run",side_effect=[VoidWeekend("no times"),RuntimeError("broken")]):
                with self.assertRaisesRegex(RuntimeError,"broken"):
                    main()
            sleep.assert_called_once()
            self.assertEqual(json.loads(log.call_args.args[0])["void"],"no times")

    def test_first_open_race(self):
        for changed in (False,True):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"first.db"

                class DelayedConnection(sqlite3.Connection):
                    def execute(self,sql,*args):
                        # 在首次插入前让另一连接完成初始化。 Let the other opener commit first.
                        if sql.startswith("INSERT INTO circuits") and not self.in_transaction:
                            winner = Ladder(path)
                            try:
                                if changed:
                                    with winner.db:
                                        winner.db.execute("UPDATE circuits SET geometry='{}' WHERE track=?",(IDS[0],))
                            finally:
                                winner.close()
                        return super().execute(sql,*args)

                first = sqlite3.connect(path,factory=DelayedConnection)
                second = sqlite3.connect(path)
                try:
                    with patch("ladder.sqlite3.connect",side_effect=[first,second]):
                        if changed:
                            with self.assertRaisesRegex(ValueError,"改变赛道"):
                                Ladder(path)
                        else:
                            Ladder(path).close()
                finally:
                    first.close()
                    second.close()

    def test_existing_catalog_needs_no_write_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"existing.db"
            writer = Ladder(path)
            try:
                writer.db.execute("BEGIN IMMEDIATE")
                with patch("ladder.sqlite3.connect",return_value=sqlite3.connect(path,timeout=0)):
                    Ladder(path).close()
            finally:
                writer.close()


class LocalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name)/"stats.db"
        self.ladder = Ladder(self.db,classic=True)
        self.addCleanup(self.ladder.close)
        for t in ("A","B"):
            request(t,"build",PRESETS[0],db=self.db)
            self.ladder.register(t,ROOT/"drivers"/"attack.py")

    def test_setup_version_and_rollback(self):
        car=deepcopy(PRESETS[0])
        car["rear_wing"]["angle"]=20
        request("A","tune",car,db=self.db)
        r=self.ladder.register("A",track=IDS[1])
        self.assertEqual((r["version"],r["change"]),(1,"setup"))
        self.assertEqual(self.ladder.register("A",track=IDS[1])["change"],"unchanged")
        entry=self.ladder.roster()["A"]
        self.assertNotEqual(entry["tickets"][IDS[0]],entry["tickets"][IDS[1]])
        bad=self.db.parent/"bad.py"
        bad.write_text("print('bad',flush=True)")
        with self.assertRaises(ValueError):
            self.ladder.register("A",bad)
        self.assertEqual(self.ladder.roster()["A"],entry)
        car["front_wing"]["width"]=1.79
        request("A","build",car,db=self.db)
        self.assertEqual(self.ladder.register("A")["version"],2)
        self.assertFalse(self.ladder.roster()["A"]["setups"])
        self.assertEqual(self.ladder.register("A",ROOT/"drivers"/"reserve.py")["version"],3)

    def test_workshop_changed_during_preflight(self):
        before = self.ladder.roster()["A"]
        car = deepcopy(before["design"])
        car["rear_wing"]["angle"] = 20
        driver = ROOT/"drivers"/"reserve.py"
        with patch("ladder.preflight", side_effect=lambda *_: request("A","tune",car,db=self.db)):
            with self.assertRaisesRegex(ValueError,"车队记录"):
                self.ladder.register("A",driver)
        self.assertEqual(self.ladder.roster()["A"],before)
        self.ladder.register("A",driver)
        self.assertEqual(self.ladder.roster()["A"]["design"],car)

    def test_concurrent_change_during_unchanged_registration(self):
        other = Ladder(self.db,classic=True)
        self.addCleanup(other.close)

        def read_then_replace():
            snapshot = other.roster()
            other.register("A",ROOT/"drivers"/"reserve.py")
            return snapshot

        with patch.object(self.ladder,"roster",side_effect=read_then_replace):
            with self.assertRaisesRegex(ValueError,"报名版本"):
                self.ladder.register("A")
        self.assertEqual(self.ladder.roster()["A"]["version"],2)

    def test_weekend(self):
        race=self.ladder.run(1)["events"][0]
        self.assertEqual(audit([race])["replays"],3)
        self.assertTrue(all(not c["cached"] for c in race["cars"]))
        cup=self.ladder.cup("S",1,False)
        self.assertTrue(all(c["cached"] for c in cup["events"][0]["cars"]))
        self.assertEqual(len(self.ladder.events()),1)
        self.ladder.register("A",ROOT/"drivers"/"reserve.py")
        self.assertEqual(self.ladder.cup("S",0,False)["standings"],cup["standings"])
        altered=deepcopy(race)
        altered["cars"][0]["points"]=0
        with self.assertRaises(ValueError):
            audit([altered])
        with self.assertRaisesRegex(ValueError,"赛道类别"):
            audit([dict(race,kind="wrong")])
        altered=deepcopy(race)
        winner, runner = altered["cars"]
        runner.update(classified=True,lap_start=0,place=1,points=8)
        winner.update(place=2,points=7)
        altered["cars"].reverse()
        with self.assertRaisesRegex(ValueError,"单圈成绩"):
            audit([altered])
        for field, value in (("peak_kmh",9999), ("q_faults",99), ("grid", 99), ("status", "DNS"), ("faults", 99), ("splits", []),
                             ("penalty_s", 99), ("adjusted_time", 0)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                altered=deepcopy(race)
                altered["cars"][0][field]=value
                audit([altered])

    def test_penalty_changes_qualifying_order(self):
        from ladder_rules import qualifying_grid
        results = {"A":dict(finish=90.,adjusted_time=95.,splits=[30.,60.]),
                   "B":dict(finish=91.,adjusted_time=91.,splits=[31.,61.])}
        self.assertEqual(qualifying_grid(results,0),["B","A"])

    def test_audit_checks_tied_qualifying_order(self):
        race = self.ladder.run(1)["events"][0]
        first,second = sorted(race["cars"],key=lambda c:c["grid"])
        self.assertEqual(first["qualifying"],second["qualifying"])
        with gzip.open(race["file"],"rt",encoding="utf-8") as f:
            replay = json.load(f)
        # 正赛和榜单同时换名，只有排位轮换能发现。 Swap both records to isolate the tie-break.
        replay["names"].reverse()
        replay["result"]["names"].reverse()
        for bot,name in zip(replay["result"]["bots"],replay["names"]):
            bot["name"] = name
        for key in ("team","q_file","q_faults"):
            first[key],second[key] = second[key],first[key]
        race["file"] = self.db.parent/"swapped.gz"
        with gzip.open(race["file"],"wt",encoding="utf-8",compresslevel=1) as f:
            json.dump(replay,f)
        with self.assertRaisesRegex(ValueError,"排位发车顺序"):
            audit([race])

    def test_grid_blocker_gets_no_points(self):
        driver = self.db.parent/"stall.py"
        driver.write_text("""import json, sys
for line in sys.stdin:
    obs = json.loads(line)
    stop = len(obs["cars"]) > 1 and obs["seat"] == 0
    print("0 0" if stop else "96 0",flush=True)
""", encoding="utf-8")
        for team in ("A","B"):
            self.ladder.register(team,driver)
        race = self.ladder.run(1)["events"][0]
        winner, blocker = race["cars"]
        self.assertEqual(winner["status"], "OK")
        self.assertEqual((blocker["status"],blocker["points"],blocker["flag"]), ("DNF",0,"RETIRED"))
        self.assertEqual(audit([race])["replays"],3)
        blocker["status"] = "DSQ"
        with self.assertRaises(ValueError):
            audit([race])

    def test_sealed(self):
        with self.assertRaises(ValueError):
            self.ladder.cup("frozen",1,True)
        for t in ("A","B"):
            for _ in range(2):
                request(t,"advance",db=self.db)
        result=self.ladder.cup("frozen",1,True)
        self.assertEqual(result["played"],1)
        self.assertEqual(sum(n for _,n in result["poles"]),1)
        self.assertTrue(result["sealed"])

    def test_playoff_separate_from_points(self):
        config=dict(seeds=list("ABCDEFGHI"),deciders=list(IDS[:2]))
        def fake(plan,roster,series,prior):
            teams = list(reversed(plan["teams"]))
            return dict(mode=plan["mode"],**event(teams,plan["track"],"type"))
        with patch("ladder.admission",return_value=config),patch.object(self.ladder,"weekend",side_effect=fake):
            result=self.ladder.cup("test",3,False)
        self.assertEqual(result["finalists"],list("ABCDIHGF"))
        self.assertEqual(result["poles"][0],("F",1))
        self.assertEqual(result["played"],1)
        self.assertEqual(sum(r["points"] for r in result["standings"]),36)
        self.assertEqual(sum(r["points"] for r in result["playoff"]),2*(8+7+6+5+4))
