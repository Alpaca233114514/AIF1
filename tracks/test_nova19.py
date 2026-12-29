"""Exercise the shipped Nova N19 binary through direct-1."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from arena import core
from constructor import AERO_TRIAL, BUILD_BUDGET, Machine, load_grid
from direct import DirectQ, DirectRace, DirectSprint
from game import ROOT
from surface import SurfaceRace


def grid(n=1):
    return load_grid([ROOT / "designs/nova19.json"] * n, n)


class N19DesignTests(unittest.TestCase):
    def test_budget(self):
        for aero in (None, AERO_TRIAL):
            with self.subTest(aero=aero):
                car = Machine(grid()[0], aero_model=aero)
                self.assertLessEqual(car.cost, BUILD_BUDGET)
                # The driver recognises its chassis from the initial wheel loads.
                self.assertAlmostEqual(car.mass, 820.334, delta=.04)
                self.assertAlmostEqual(car.width, 1.99)
                self.assertEqual((car.engine_kw, car.motor), (675, 140))


@unittest.skipUnless(core.find_compiler(), "Nova N19 requires a C++17 compiler")
class N19Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = TemporaryDirectory(dir=".")
        cls.addClassCleanup(build.cleanup)
        source = os.path.relpath(ROOT / "drivers/nova19.cpp")
        cls.command = core.command_for(source, Path(build.name).name)

    def orders(self, game, *observations):
        data = "".join(json.dumps(obs, separators=(",", ":")) + "\n" for obs in observations)
        proc = subprocess.run(self.command, input=data, capture_output=True, text=True,
                              check=True, timeout=10)
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), len(observations))
        return [game.decode(obs["seat"], line) for obs, line in zip(observations, lines)]

    def test_sprint_caution(self):
        g = DirectSprint(1, 0, grid(), track="silverstone")
        start = g.observe(0)
        g.turn = 1
        g.cars[0].update(s=50., v=66., race_flag="DOUBLE_YELLOW")
        launch, caution = self.orders(g, start, g.observe(0))
        self.assertGreater(launch["pedal"], 0.)
        self.assertLess(caution["pedal"], 0.)
        self.assertFalse(caution["boost"])
        self.assertFalse(caution["pit"])

    def test_qualifying_intent(self):
        g = DirectQ(2, 0, grid(2), stage="Q", track="monza")
        first, = self.orders(g, g.observe(0))
        self.assertEqual(first["q"], 1)
        wait = g.observe(1)
        g.turn = 10
        urgent = g.observe(1)
        urgent["qualifying"]["remaining_ms"] = 180000
        hold, go = self.orders(g, wait, urgent)
        self.assertEqual((hold["q"], go["q"]), (0, 1))

    def test_wet_service_and_virtual_safety_car(self):
        g = SurfaceRace(1, 0, grid(), weather="lasting", mode="short", track="spa")
        start = g.observe(0)
        g.turn = 7000
        g.cars[0].update(s=6*g.length+g.entry-100, v=58., lap=6, completed=5,
                         vsc_reference=31., vsc_delta=0., race_flag="VSC")
        launch, stop = self.orders(g, start, g.observe(0))
        self.assertEqual((launch["pit"], stop["pit"]), (6, 6))
        self.assertLess(stop["pedal"], 0.)
        self.assertFalse(stop["boost"])

    def test_dry_tyre_change_and_exit(self):
        g = SurfaceRace(1, 0, grid(), weather="dry", mode="short", track="silverstone")
        start = g.observe(0)
        g.turn = 4400
        g.cars[0].update(s=5*g.length+g.entry-3., v=39., lap=5, completed=4)
        approach = g.observe(0)
        service = g.observe(0)
        service["car"]["lane"] = "PIT"
        service["car"]["pit"]["phase"] = "BOX"
        g.turn += 1
        g.cars[0].update(s=5*g.length+g.exit, lap=6, completed=5, stops=1)
        exit_lane = g.observe(0)
        exit_lane["car"]["pit"]["phase"] = "EXIT_LANE"
        launch, stop, wait, leave = self.orders(g, start, approach, service, exit_lane)
        self.assertEqual((launch["pit"], stop["pit"]), (2, 3))
        self.assertLess(stop["pedal"], 0.)
        self.assertEqual((wait["pedal"], wait["boost"], wait["pit"]), (0., 0, 0))
        self.assertEqual(leave["pit"], 0)

    def test_late_lap_no_extra_stop(self):
        g = SurfaceRace(2, 0, grid(2), weather="dry", mode="short", track="baku")
        start = g.observe(1)
        g.turn = 12000
        g.cars[1].update(s=12*g.length+g.entry-40., v=40., lap=12, completed=11, stops=2)
        launch, finish = self.orders(g, start, g.observe(1))
        self.assertIn(launch["pit"], (1, 2, 3))
        self.assertEqual(finish["pit"], 0)

    def test_gp_undercut_requires_sustained_traffic(self):
        g = DirectRace(2, 0, grid(2), mode="gp", track="monaco")
        opening = g.observe(1)
        # Both entries run the same tyre plan. Follow within one second
        # before the entry window, then compare with an isolated encounter.
        approach = []
        for tick in range(340):
            g.control.previous = [c.copy() for c in g.cars]
            g.turn = 10500 + tick
            s = 15*g.length + g.entry - 450. - (339-tick)*3.
            g.cars[1].update(s=s, v=30., lap=15, completed=14)
            obs = g.observe(1)
            # These are synthetic ticks without game.step(). Supply a fresh
            # public snapshot just as the referee would after integration.
            obs["cars"] = [dict(car, s=s+15*(1-i), v=30., lap=15, completed=14)
                           for i, car in enumerate(obs["cars"])]
            approach.append(obs)
        solo = self.orders(g, opening, approach[-1])
        queued = self.orders(g, opening, *approach)
        self.assertFalse(solo[-1]["pit"])
        self.assertTrue(all(not o["pit"] for o in queued[1:300]))
        self.assertEqual(queued[-1]["pit"], 3)

    def test_grand_prix_and_give_back(self):
        g = DirectRace(2, 0, grid(2), mode="gp", track="shanghai")
        start = g.observe(0)
        g.control.previous = [c.copy() for c in g.cars]
        g.turn = 10
        g.cars[0].update(s=90., left=-2.5, v=60.)
        g.cars[1].update(s=75., left=1., v=48.)
        ordered = g.observe(0)
        ordered["cars"] = [dict(car, s=state["s"], v=state["v"], left=state["left"])
                           for car, state in zip(ordered["cars"], g.cars)]
        ordered["control"]["give_back"] = [dict(seat=0, other=1, ticks_left=30, deadline=40)]
        launch, yield_order = self.orders(g, start, ordered)
        self.assertIn(launch["pit"], (1, 2, 3))
        self.assertLess(yield_order["pedal"], 0.)
        self.assertFalse(yield_order["boost"])


if __name__ == "__main__":
    unittest.main()
