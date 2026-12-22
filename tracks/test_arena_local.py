import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from arena_local import DRIVERS, PLAYER, STATIC, TEAMS, approved, current_frontend, lineup, player_design, trial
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

    def test_saved_setup_and_replay_fallback(self):
        original = player_design({},self.season)
        tuned = dict(original,suspension=dict(original["suspension"],front_weight=49.5))
        self.season["events"][0]["playback"] = dict(names=[PLAYER],designs=[tuned])
        self.assertEqual(player_design({},self.season),tuned)
        self.assertEqual(player_design(dict(design=original),self.season),original)
        with self.assertRaises(ValueError):
            player_design(dict(design=dict(tuned,extra=1)),self.season)

    def test_static_runtime(self):
        for name in [*MODULES, "chassis.glb", "shanghai.json"]:
            self.assertTrue(STATIC.fullmatch("/aif1-3d/" + name), name)
        for path in ["/tracks/arena_local.py", "/aif1-3d/../season.json", "/aif1-3d/.hidden.json"]:
            self.assertFalse(STATIC.fullmatch(path))

    def test_current_ui_reuses_local_panels_without_reusing_old_scripts(self):
        with tempfile.TemporaryDirectory() as directory, patch("arena_local.ROOT", Path(directory) / "tracks"):
            root = Path(directory)
            site = root / "site"
            bundled = site / "aif1-3d"
            bundled.mkdir(parents=True)
            (site / "aif1-arena.js").write_text("old", "utf8")
            fallback = root / "tmp/meow-wraps"
            fallback.mkdir(parents=True)
            for source in [fallback, bundled]:
                (source / "gpt.webp").write_bytes(source.name.encode())
                ui = root / source.name
                ui.mkdir()
                self.assertEqual(current_frontend(site, ui), 1)
                self.assertEqual((ui / "aif1-3d/gpt.webp").read_bytes(), source.name.encode())
                self.assertNotEqual((ui / "aif1-arena.js").read_text("utf8"), "old")
            self.assertEqual((site / "aif1-arena.js").read_text("utf8"), "old")
            (fallback / "claude.webp").write_bytes(b"fallback")
            (root / "assets").mkdir()
            for key in ("gemini", "gpt", "private"):
                (root / "assets" / (key + ".png")).write_bytes(b"png")
            mixed = root / "mixed"
            mixed.mkdir()
            self.assertEqual(current_frontend(site, mixed), 3)
            assets = mixed / "aif1-3d"
            manifest = (assets / "art.js").read_text("utf8")
            self.assertIn('"gemini": "gemini.png"', manifest)
            self.assertIn('"claude": "claude.webp"', manifest)
            self.assertEqual((assets / "gpt.webp").read_bytes(), b"aif1-3d")
            self.assertFalse((assets / "private.png").exists())
            self.assertTrue(STATIC.fullmatch("/aif1-3d/gemini.png"))
            (root / "AIF1-Garage.html").touch()
            baked = root / "baked"
            baked.mkdir()
            with patch("arena_local.artwork", return_value={"claude-atlas": b"wrap", "gpt-atlas": b"skip"}):
                self.assertEqual(current_frontend(site, baked), 3)
            assets = baked / "aif1-3d"
            self.assertEqual((assets / "claude-atlas.webp").read_bytes(), b"wrap")
            self.assertEqual((assets / "gpt.webp").read_bytes(), b"aif1-3d")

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
