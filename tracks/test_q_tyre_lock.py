import json
import unittest
from copy import deepcopy

from arena.recording import Recorder
from direct import DirectQ, DirectRace
from game import RIGID
from grip20.weather import WeatherRace
from ladder import audit_grid
from verify import verify
from weekend import Q_TYRE_RULE, locked_q_tyres, weekend
from workshop import PRESETS


def sample_snap(kind=1, life=0.86, dist=16500.0):
    return dict(kind=kind, life=[life, life - 0.02, life + 0.01, life],
                overrun=[0., 0., 0., 0.], damage=[0., 0., 0., 0.], distance=dist)


class QTyreLockTests(unittest.TestCase):
    def test_snapshot_bounds(self):
        for key,value in (("kind", True), ("kind", 1.0), ("distance", float("nan")),
                          ("distance", float("inf")), ("distance", 10**400), ("distance", -1), ("life", [2.]*4),
                          ("life", [-.1]*4), ("life", [True]*4), ("damage", [.11]*4),
                          ("damage", [-.1]*4), ("overrun", [float("inf")]*4),
                          ("overrun", [-.1]*4), ("life", ["1"]*4)):
            with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                DirectRace._validate_q_tyres([dict(sample_snap(), **{key:value})], 1)

    def test_free_start_weekend(self):
        for n, mode in ((8, "short"), (12, "short"), (12, "gp")):
            names = [str(i) for i in range(n)]
            designs = [PRESETS[0]] * n
            docs = {}

            def run(stage, entrants, fallback):
                size = len(entrants)
                g = DirectQ(size, 0, designs[:size], track="monza", stage=stage, fallback=fallback)
                self.assertEqual(g.header()["qualifying"]["starting_tyres"], "free")
                self.assertNotIn("tyre_snapshot", g.header()["qualifying"])
                result = dict(g.result(), match_wall_exceeded=False,
                              bots=[dict(faults=[]) for _ in entrants])
                q = result["stats"]["qualifying"]
                self.assertNotIn("best_tyres", q)
                q["best_ms"] = [81000+i for i in range(size)]
                docs[stage] = dict(header=g.header(), names=[names[i] for i in entrants], result=result)
                return docs[stage], stage

            report = weekend("monza", mode, names, designs, 0, run, direct=True, physics=RIGID)
            self.assertIsNone(locked_q_tyres(report))
            grid = [names[i] for i in report["grid"]]
            event = dict(qualifying=report, track="monza", distance=mode, cars=[
                dict(team=r["driver"], qualifying=r["best_ms"]/1000, q_faults=0, q_file=r["file"],
                     cached=False, grid=grid.index(r["driver"])+1) for r in report["entries"]])
            game = DirectRace(n, 0, designs, track="monza", mode=mode)
            race = dict(names=grid, header=game.header())
            self.assertNotIn("q_tyre_rule", race["header"])
            audit_grid(event, race, docs.get)
            game.step({i:game.decode(i, f"D 0 0 0 {3-i%3}") for i in range(n)})
            self.assertEqual([t.kind for t in game.rubber], [3-i%3 for i in range(n)])
            self.assertFalse(any(game.q_tyre_locked))
            race["header"]["q_tyre_rule"] = dict(version=Q_TYRE_RULE, tyres=[sample_snap()]*n)
            with self.assertRaises(ValueError):
                audit_grid(event, race, docs.get)
            del race["header"]["q_tyre_rule"]
            del next(iter(docs.values()))["header"]["qualifying"]["starting_tyres"]
            with self.assertRaises(ValueError):
                audit_grid(event, race, docs.get)

    def test_qualifying_replay_generations(self):
        g = DirectQ(2, 0, track="monza", stage="Q", physics=RIGID, legacy_tyres=True)
        g.sample_stride = 0
        rec = Recorder(g, ["A", "B"], actions_only=True)
        while not g.done:
            rec.append(g.step({}), g.turn, g.done)
        rec.doc["result"] = g.result()
        self.assertEqual(verify(rec.doc), g.turn)
        current = deepcopy(rec.doc)
        del current["result"]["stats"]["qualifying"]["best_tyres"]
        with self.assertRaises(ValueError):
            verify(current)
        # Unmarked recordings exist both before and after snapshots were introduced.
        del rec.doc["header"]["qualifying"]["tyre_snapshot"]
        self.assertEqual(verify(rec.doc), g.turn)
        del rec.doc["result"]["stats"]["qualifying"]["best_tyres"]
        self.assertEqual(verify(rec.doc), g.turn)
        rec.doc["result"]["stats"]["qualifying"]["best_ms"][0] = 1
        with self.assertRaises(ValueError):
            verify(rec.doc)

    def test_penalty_and_weekend_audit(self):
        names = list("ABCD")
        designs = [PRESETS[0]]*4
        def run(stage, entrants, fallback):
            g = DirectQ(4, 0, designs, track="monza", stage=stage, fallback=fallback, physics=RIGID, legacy_tyres=True)
            result = g.result()
            result.update(match_wall_exceeded=False,bots=[dict(faults=[]) for _ in names])
            result["stats"]["qualifying"].update(best_ms=[81000+i for i in range(4)],
                best_tyres=[sample_snap(life=.9-i*.01) for i in range(4)])
            result["stats"]["penalties"] = [dict(seat=1,reason="rear_end",turn=30)]
            return dict(header=g.header(),result=result,names=[names[i] for i in entrants]), "Q"
        report = weekend("monza","short",names,designs,0,run,direct=True,physics=RIGID)
        tyres = locked_q_tyres(report)
        self.assertEqual([t is not None for t in tyres],[True,False,False,True])
        grid = [names[i] for i in report["grid"]]
        event = dict(qualifying=report,track="monza",distance="short",cars=[
            dict(team=r["driver"],qualifying=r["best_ms"]/1000,q_faults=0,q_file="Q",
                 cached=False,grid=grid.index(r["driver"])+1) for r in report["entries"]])
        q,_ = run("Q", report["draw"], list(range(4)))
        race = dict(names=grid,header=DirectRace(4,0,designs,track="monza",mode="short",
                                                physics=RIGID,q_tyres=tyres).header())
        audit_grid(event,race,lambda _:q)
        old_tyres = locked_q_tyres(report,legacy_grid=True)
        race["header"]["q_tyre_rule"]["tyres"] = old_tyres
        with self.assertRaises(ValueError):
            audit_grid(event,race,lambda _:q)
        old_q = deepcopy(q)
        del old_q["header"]["qualifying"]["tyre_snapshot"]
        audit_grid(event,race,lambda _:old_q)
        del race["header"]["q_tyre_rule"]
        with self.assertRaises(ValueError):
            audit_grid(event,race,lambda _:q)
        with self.assertRaises(ValueError):
            audit_grid(event,race,lambda _:old_q)

    def test_qualifying_captures_best_valid_tyre_only(self):
        g = DirectQ(2, 0, [PRESETS[0]] * 2, track="monza", stage="Q", physics=RIGID, legacy_tyres=True)
        for i, c in enumerate(g.cars):
            c["lane"] = "TRACK"
        g.fit(0, 1)
        g.rubber[0].life = [0.88, 0.85, 0.90, 0.89]
        g.rubber[0].distance = 12000.0
        g.close_lap(0, 100000000)
        g.close_lap(0, 180000000)  # 80s valid lap on SOFT
        self.assertEqual(g.best_tyres[0]["kind"], 1)
        self.assertEqual(g.best_tyres[0]["life"], [0.88, 0.85, 0.90, 0.89])
        # 更慢或作废圈不覆盖最快圈轮胎。 Slower or deleted lap does not overwrite best_tyre.
        g.fit(0, 2)
        g.cars[0]["flying_us"] = 200000000
        g.close_lap(0, 285000000)  # 85s slower
        self.assertEqual(g.best_tyres[0]["kind"], 1)
        g.cars[0]["flying_us"] = 300000000
        g.invalidate(0, "track_limits")
        g.close_lap(0, 370000000)  # 70s deleted
        self.assertEqual(g.best_tyres[0]["kind"], 1)
        self.assertEqual(g.result()["stats"]["qualifying"]["best_tyres"][0]["kind"], 1)

    def test_locked_q_tyres_top_half_and_q2_preservation(self):
        # 8 车短赛锁前 4，22 车 GP 锁前 10 且保留 Q2 用胎不被 Q3 覆盖。
        def run_gp(stage, entrants, fallback):
            best = [80000 + 100 * j for j in range(len(entrants))]
            tyre_kind = 1 if stage == "Q3" else 2
            tyres = [sample_snap(kind=tyre_kind, life=0.88 - 0.005 * j) for j in range(len(entrants))]
            q = dict(order=list(range(len(entrants))), best_ms=best, shadow=[],
                     attempts=[[] for _ in entrants], best_tyres=tyres)
            h = dict(track="monza", physics=RIGID, mode="gp", driving="direct-1",
                     qualifying=dict(stage=stage, fallback=fallback))
            res = dict(stats=dict(qualifying=q, penalties=[]), match_wall_exceeded=False,
                       bots=[dict(faults=[]) for _ in entrants])
            return dict(header=h, result=res, names=[f"d{i}" for i in entrants]), stage

        rep22 = weekend("monza", "gp", [f"d{i}" for i in range(22)], None, 0, run_gp, direct=True, physics=RIGID)
        locked22 = locked_q_tyres(rep22)
        self.assertEqual(len(locked22), 22)
        self.assertTrue(all(t is not None and t["kind"] == 2 for t in locked22[:10]))
        self.assertTrue(all(t is None for t in locked22[10:]))

        # 2 车不锁，8 车锁前 4。
        rep2 = dict(grid=[0, 1], entries=[dict(best_tyre=sample_snap()), dict(best_tyre=sample_snap())])
        self.assertIsNone(locked_q_tyres(rep2))
        rep8 = dict(grid=list(range(8)), entries=[dict(best_tyre=sample_snap(kind=1)) for _ in range(8)])
        locked8 = locked_q_tyres(rep8)
        self.assertEqual(sum(t is not None for t in locked8), 4)
        self.assertTrue(all(t is None for t in locked8[4:]))

    def test_dry_lock_applies_wear_and_wet_exempts(self):
        snaps = [sample_snap(kind=1, life=0.84), sample_snap(kind=1, life=0.86), None, None]
        g = DirectRace(4, 0, [PRESETS[0]] * 4, track="monza", mode="short", physics=RIGID, q_tyres=snaps)
        start = g.frame()
        for car in (g.observe(0)["car"], json.loads(g.encode(0))["car"]):
            self.assertTrue(car["starting_tyre_locked"])
            self.assertEqual(car["compound"],"SOFT")
            self.assertAlmostEqual(car["wear"],.18)
            self.assertEqual(car["tyres"]["distance"],16500.)
        self.assertFalse(g.observe(2)["car"]["starting_tyre_locked"])
        self.assertEqual(json.loads(g.encode(2))["cars"][0]["compound"], "SOFT")
        self.assertEqual(g.frame(),start)
        # 所有车手请求装中胎(2)，前 2 辆被锁旧软胎(1)，后 2 辆自由装中胎(2)。
        g.step({i: g.decode(i, "D 1 0 0 2") for i in range(4)})
        self.assertEqual([c["compound"] for c in g.cars], ["SOFT", "SOFT", "MEDIUM", "MEDIUM"])
        self.assertGreater(g.cars[0]["wear"], 0.15)
        self.assertLess(g.cars[2]["wear"], 0.05)
        self.assertEqual([g.observe(i)["car"]["starting_tyre_locked"] for i in range(4)],
                         [True, True, False, False])

        # 雨战或选择雨胎自动豁免 Q 胎锁定。 Wet start exempts Q-tyre lock.
        w = WeatherRace(4, 0, [PRESETS[0]] * 4, track="monza", mode="short",
                        physics=RIGID, weather="rain", weather_seed=0, q_tyres=snaps)
        self.assertFalse(any(w.film.rain))
        self.assertTrue(w.observe(0)["car"]["starting_tyre_locked"])
        w.step({i: w.decode(i, "D 1 0 0 5") for i in range(4)})
        self.assertEqual([c["compound"] for c in w.cars], ["INTER", "INTER", "INTER", "INTER"])
        self.assertEqual(w.q_tyre_locked, [False, False, False, False])

        wet = WeatherRace(4, 0, [PRESETS[0]] * 4, track="monza", mode="short",
                          physics=RIGID, weather="rain", weather_seed=6, q_tyres=snaps)
        self.assertTrue(any(wet.film.rain))
        self.assertFalse(json.loads(wet.encode(0))["car"]["starting_tyre_locked"])
        wet.step({i:wet.decode(i,"D 1 0 0 2") for i in range(4)})
        self.assertEqual(wet.cars[0]["compound"],"MEDIUM")

    def test_replay_verification_and_tamper_rejection(self):
        snaps = [sample_snap(kind=1, life=0.85), sample_snap(kind=1, life=0.87), None, None]
        g = DirectRace(4, 0, [PRESETS[0]] * 4, track="monza", mode="short", physics=RIGID, q_tyres=snaps)
        g.sample_stride = 0
        rec = Recorder(g, ["A", "B", "C", "D"], actions_only=True)
        while not g.done:
            moves = {i: g.decode(i, "D -1 0 0 2") for i in range(4) if g.driver_active(i)}
            rec.append(g.step(moves), g.turn, g.done)
        rec.doc["result"] = g.result()
        self.assertEqual(rec.doc["header"]["q_tyre_rule"]["version"], Q_TYRE_RULE)
        self.assertEqual(verify(rec.doc), g.turn)
        rec.doc["header"]["q_tyre_rule"]["tyres"][0]["life"][0] = 1.0
        with self.assertRaises(ValueError):
            verify(rec.doc)
