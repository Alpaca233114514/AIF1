"""Run and verify the HD-only Baku exhibition using the existing local drivers."""
import gzip
import json
from functools import partial
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
tracks = here.parents[1] / "tracks"
sys.path.insert(0, str(tracks))

import game
import verify
from arena import core
from grand_prix import GrandPrix, LANES
from gp_probe import showcase_grid
from workshop import PRESETS


def main():
    modern = len(sys.argv)>1
    target = Path(sys.argv[1]) if modern else here / "baku.json.gz"
    # 仅在演示子进程内扩展赛道。 The exhibition never updates the race catalog.
    game.ROOT = here
    game.IDS = verify.IDS = ("baku",)
    LANES["baku"] = (-245, 246, 24, 1, 80)
    if target.exists():
        with gzip.open(target, "rt", encoding="utf-8") as f:
            print(verify.verify(json.load(f)), "ticks reproduced")
        return
    if modern:
        names, drivers, grid = showcase_grid()
    else:
        drivers = ["attack.py", "pace.py", "starter.cpp", "reserve.py"]
        names = ["Attack", "Pace", "Starter", "Reserve"]
        grid = [PRESETS[i % len(PRESETS)] for i in range(len(names))]
    commands = [core.command_for(tracks / "drivers" / d, tracks.parent / "tmp" / "baku-build") for d in drivers]
    race = partial(GrandPrix, mode="short", legacy_six=not modern, designs=grid)
    result, replay = core.run_match(race, commands, names, 0)
    print(verify.verify(replay), "ticks reproduced")
    print([(name, car["completed"], car["finish"]) for name, car in zip(names, result["stats"]["cars"])])
    if result["match_wall_exceeded"] or any(b["dead"] or b["faults"] for b in result["bots"]):
        raise RuntimeError("incomplete HD demo")
    with gzip.open(target, "xt", encoding="utf-8", compresslevel=6) as f:
        json.dump(replay, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
