"""Exercise the external C++ driver through the public JSON protocol."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from arena import core
from constructor import load_grid, Machine
from game import Game, ROOT
from grand_prix import GrandPrix


def nova_grid():
    return load_grid([ROOT / "designs/nova.json"], 1)


class NovaDesignTests(unittest.TestCase):
    def test_budget(self):
        self.assertLessEqual(Machine(nova_grid()[0]).cost, 100_000_000)


@unittest.skipUnless(core.find_compiler(), "Nova requires a C++17 compiler")
class NovaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Keep compiler arguments relative for MinGW in non-ASCII checkouts.
        build = TemporaryDirectory(dir=".")
        cls.addClassCleanup(build.cleanup)
        source = os.path.relpath(ROOT / "drivers/nova.cpp")
        cls.command = core.command_for(source, Path(build.name).name)

    def orders(self, game, *observations):
        data = "".join(json.dumps(obs, separators=(",", ":")) + "\n" for obs in observations)
        result = subprocess.run(self.command, input=data, capture_output=True,
                                text=True, check=True, timeout=10)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), len(observations))
        return [game.decode(0, line) for line in lines]

    def test_sprint_and_caution(self):
        game = Game(1, 0)
        start = game.observe(0)
        game.turn = 1
        game.cars[0].update(s=3800., v=60., race_flag="DOUBLE_YELLOW")
        yellow = game.observe(0)
        launch, slow = self.orders(game, start, yellow)
        self.assertGreater(launch["v"], 0)
        self.assertLess(slow["v"], 35)
        self.assertFalse(slow["boost"])

    def test_hairpin_preview_and_sideways_recovery(self):
        g=Game(1,0,track="monza")
        start=g.observe(0)
        g.turn=10
        c=g.cars[0]
        c.update(s=90.,v=60.,left=0.)
        turn=g.observe(0)
        turn["limits"][:3]=[96.,96.,18.]
        c.update(v=2.,yaw=1.7)
        recover=g.observe(0)
        _,brake,stop=self.orders(g,start,turn,recover)
        self.assertLess(brake["v"],30.)
        self.assertEqual(stop["v"],0.)
        self.assertFalse(stop["boost"])

    def test_short_pit_entry(self):
        for grid, lap in ((None, 5), (nova_grid(), 4)):
            with self.subTest(lap=lap):
                game = GrandPrix(1, 0, grid, mode="short", track="barcelona")
                start = game.observe(0)
                game.turn = 100
                entry = lap * game.length + game.entry
                game.cars[0].update(completed=lap-1, lap=lap, s=entry-10, v=23.)
                launch, stop = self.orders(game, start, game.observe(0))
                self.assertEqual(launch["pit"], 2)
                self.assertEqual(stop["pit"], 3)
                self.assertLessEqual(stop["v"], game.cap)


if __name__ == "__main__":
    unittest.main()
