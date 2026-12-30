import unittest

from arena.recording import Recorder
from direct import DirectQ
from drivers.free import Driver
from verify import verify
from qualifying import Qualifying, RELEASE_TICKS


class ReleaseTests(unittest.TestCase):
    def test_short_grid(self):
        self.assertEqual(RELEASE_TICKS, 110)
        game = DirectQ(8, 0, track="spa", stage="Q")
        self.assertEqual(game.header()["qualifying"]["release_ms"], RELEASE_TICKS*100)
        go = game.decode(0, "D 0 0 0 1 1")
        wait = game.decode(0, "D 0 0 0 0 0")
        while game.turn <= 7*RELEASE_TICKS:
            orders = {i:go for i in range(8) if game.driver_active(i)}
            if game.turn == 1:
                orders[1] = wait
            game.step(orders)
            if game.turn == 1:
                self.assertEqual(game.observe(1)["qualifying"]["next_release_ms"], (RELEASE_TICKS-1)*100)
        self.assertEqual([game.cars[i]["release_turn"] for i in [0,2,3,4,5,6,7,1]],
                         [i*RELEASE_TICKS for i in range(8)])

    def test_replay_release_interval(self):
        for n, ticks in ((8, 20), (8, 110), (12, 20), (12, 100), (12, 110)):
            old = ticks == 20
            previous = dict(legacy_spacing=True, legacy_speed=True, blue_collision=None) if ticks == 100 else {}
            game = DirectQ(n, 0, track="monza", stage="Q", legacy_release=old, legacy_tyres=old, **previous)
            game.sample_stride = 0
            rec = Recorder(game, [str(i) for i in range(n)], actions_only=True)
            bots = [Driver(game.observe(i)) for i in range(n)]
            while not game.done:
                moves = {i:game.decode(i, bot.command(game.observe(i)))
                         for i,bot in enumerate(bots) if game.driver_active(i)}
                rec.append(game.step(moves), game.turn, game.done)
            rec.doc["result"] = game.result()
            self.assertEqual([c["release_turn"] for c in game.cars], [i*ticks for i in range(n)])
            q = rec.doc["header"]["qualifying"]
            self.assertEqual(q.get("release_ms", 2000), ticks*100)
            self.assertEqual(verify(rec.doc), game.turn)
            if not old:
                del q["release_ms"]
                with self.assertRaises(ValueError):
                    verify(rec.doc)
            q["release_ms"] = 11000 if ticks == 100 else 10000
            with self.assertRaises(ValueError):
                verify(rec.doc)

    def test_unchanged_formats(self):
        for cls, n, stage, opts in (
            (DirectQ, 8, "Q", {"legacy_release": True}),
            (DirectQ, 8, "Q", {"physics": "grip-19"}),
            (DirectQ, 8, "Q", {"legacy_timing": True}),
            (DirectQ, 8, "Q3", {}),
            (DirectQ, 12, "Q2", {}),
            (DirectQ, 12, "Q", {"physics": "grip-19"}),
            (DirectQ, 7, "Q", {}),
            (DirectQ, 22, "Q", {}),
            (Qualifying, 8, "Q", {}),
        ):
            with self.subTest(cls=cls, n=n, stage=stage, opts=opts):
                game = cls(n, 0, track="spa", stage=stage, **opts)
                self.assertNotIn("release_ms", game.header()["qualifying"])
                self.assertEqual(game.release_ticks, 20)
