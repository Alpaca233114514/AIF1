import unittest

from arena.recording import Recorder
from direct import DirectQ, DirectRace
from game import RIGID
from grip20.weather import WeatherRace
from verify import verify
from weekend import Q_TYRE_RULE, locked_q_tyres, weekend
from workshop import PRESETS


def sample_snap(kind=1, life=0.86, dist=16500.0):
    return dict(kind=kind, life=[life, life - 0.02, life + 0.01, life],
                overrun=[0., 0., 0., 0.], damage=[0., 0., 0., 0.], distance=dist)


class QTyreLockTests(unittest.TestCase):
    def test_qualifying_captures_best_valid_tyre_only(self):
        g = DirectQ(2, 0, [PRESETS[0]] * 2, track="monza", stage="Q", physics=RIGID)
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
        w.step({i: w.decode(i, "D 1 0 0 5") for i in range(4)})
        self.assertEqual([c["compound"] for c in w.cars], ["INTER", "INTER", "INTER", "INTER"])
        self.assertEqual(w.q_tyre_locked, [False, False, False, False])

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
