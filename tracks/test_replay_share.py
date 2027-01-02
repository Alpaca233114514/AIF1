import gzip
import json
from pathlib import Path
import re
import tempfile
import unittest

from arena_export import pack_playback
import replay_share


class ReplayShareTests(unittest.TestCase):
    def test_matches_browser_list(self):
        source = (Path(__file__).parent / "aif1-arena.js").read_text(encoding="utf-8")
        block = re.search(r"const SHARED = \[(.*?)\]", source, re.S)[1]
        self.assertEqual(re.findall(r"'(\w+)'", block), replay_share.SHARED)

    def test_drops_private_and_unknown_fields(self):
        keys = ["v", "compound", "finish", "steer", "heave", "energy_kj", "life_u8", "pit_request", "future_sensor"]
        playback = dict(names=["甲", "B"], track="shanghai", dt=.1, laps=12, physics="grip-20",
                        rules="constructor-gp-11-short12", score=[2, 1], seed=987654, designs=[{"car_name": "987654"}],
                        timings=[{"p99_ms": 987654}], moments=[{"label": "987654"}], poseKeys=keys,
                        frames=[[0, 0, -8], [.1, 1, -7]], flags=["GREEN", "VSC"],
                        poses=[[[v, "SOFT", None] + [987654]*6]*2 for v in (10, 20)], telemetry=[[[987654]]],
                        surface=dict(version="surface-3", weather="mixed", rain=[False, True]))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "r_1.json.gz"
            for source in (playback, pack_playback(playback)):
                replay_share.write(source, path)
                text = gzip.decompress(path.read_bytes()).decode()
                self.assertNotIn("987654", text)
                replay = json.loads(text)
                self.assertEqual((replay["header"]["redacted"], replay["header"]["mode"]), (1, "short"))
                self.assertEqual(replay["frames"], [
                    dict(turn=0, control=dict(flag="GREEN", vsc=False), surface=dict(raining=False),
                         cars=[dict(s=0, v=10, compound="SOFT"), dict(s=-8, v=10, compound="SOFT")]),
                    dict(turn=1, control=dict(flag="VSC", vsc=True), surface=dict(raining=True),
                         cars=[dict(s=1, v=20, compound="SOFT"), dict(s=-7, v=20, compound="SOFT")])])
            playback["frames"][1][1] = float("nan")
            with self.assertRaises(ValueError):
                replay_share.write(playback, path)
            self.assertEqual([p.name for p in Path(folder).iterdir()], [path.name])


if __name__ == "__main__":
    unittest.main()
