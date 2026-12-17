"""Check the three Meridian designs and the driver as packaged by the ladder."""
from functools import partial
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from arena import core
from constructor import Machine, load_grid
from game import Game, IDS, ROOT
from grand_prix import GrandPrix
from ladder import command, source
from verify import verify


class MeridianTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = [ROOT / "designs" / f"meridian-{n}.json" for n in ("03", "06", "07")]
        cls.cars = load_grid(paths, len(paths))
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        files = source(ROOT / "drivers" / "meridian.py")
        cls.cmd = command(files, Path(tmp.name) / "driver", Path(tmp.name) / "build")

    def test_designs(self):
        self.assertEqual(len({d["car_name"] for d in self.cars}), 3)
        for design in self.cars:
            with self.subTest(car=design["car_name"]):
                self.assertLessEqual(Machine(design).cost, 100_000_000)

    def test_solo_lap(self):
        result, replay = core.run_match(partial(Game, designs=[self.cars[1]]),
                                        [self.cmd], ["meridian"], IDS.index("spa"))
        self.assertFalse(result["match_wall_exceeded"])
        self.assertFalse(result["bots"][0]["dead"])
        self.assertFalse(result["bots"][0]["faults"])
        car = result["stats"]["cars"][0]
        self.assertIsNotNone(car["finish"])
        self.assertEqual(car["misses"], 0)
        self.assertEqual(verify(replay), result["turns"])

    def test_short_race(self):
        game = GrandPrix(3, 0, self.cars, mode="short", track="miami")
        start = game.observe(0)
        game.turn = 1
        game.cars[0].update(v=58., race_flag="DOUBLE_YELLOW")
        caution = game.observe(0)
        game.cars[0].update(completed=4, lap=5, s=5 * game.length + game.entry - 250,
                            v=42., race_flag="GREEN")
        entry = game.observe(0)
        data = "".join(json.dumps(obs) + "\n" for obs in (start, caution, entry))
        run = subprocess.run(self.cmd, input=data, capture_output=True, text=True, check=True, timeout=10)
        launch, slow, stop = [game.decode(0, line) for line in run.stdout.splitlines()]
        self.assertEqual(launch["pit"], 2)
        self.assertLessEqual(slow["v"], 30)
        self.assertFalse(slow["boost"])
        self.assertEqual(stop["pit"], 3)


if __name__ == "__main__":
    unittest.main()
