import unittest
from unittest.mock import patch

from arena_local import DRIVERS, PLAYER, STATIC, TEAMS, approved, lineup, trial
from arena_assets import MODULES


class LocalJudgeTests(unittest.TestCase):
    def setUp(self):
        self.payload = dict(track="suzuka", seed=42, opponent="astra-nova",
                            language="python", source="print('never executed')")
        self.season = dict(events=[dict(id=7, cars=[dict(team=t) for t in list(TEAMS)[:8]])])

    def test_grid_and_rematch(self):
        grid = lineup(self.payload, self.season)
        self.assertEqual(grid, lineup(self.payload, self.season))
        self.assertEqual(grid[:2], [PLAYER, "astra-nova"])
        self.assertEqual(len(set(grid)), 8)
        self.assertEqual(set(lineup(dict(self.payload, rematch="7"), self.season)), set(list(TEAMS)[:8]))
        for item in (dict(track="unknown"), dict(seed=-1), dict(opponent="unknown")):
            with self.assertRaises(ValueError):
                lineup(dict(self.payload, **item), self.season)

    def test_static_runtime(self):
        for name in [*MODULES, "chassis.glb", "shanghai.json"]:
            self.assertTrue(STATIC.fullmatch("/aif1-3d/" + name), name)
        for path in ["/tracks/arena_local.py", "/aif1-3d/../season.json", "/aif1-3d/.hidden.json"]:
            self.assertFalse(STATIC.fullmatch(path))

    @patch("arena_local.Ladder")
    def test_untrusted_source_never_starts_without_review(self, ladder):
        trusted = approved([DRIVERS / "reserve.py"])
        with self.assertRaisesRegex(ValueError, "内置"):
            trial(self.payload, self.season, trusted)
        with patch("builtins.input", return_value="cancel"), patch("builtins.print"):
            with self.assertRaisesRegex(ValueError, "取消"):
                trial(self.payload, self.season, trusted, review=True)
        ladder.assert_not_called()


if __name__ == "__main__":
    unittest.main()
