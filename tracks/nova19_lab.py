"""Reproducible, local direct-1 comparisons using the stock subprocess referee.

Each stage starts independently. Swap both drivers and cars, keep the track
and conditions fixed, verify every recording, and retain the budget report.
For an actual shared qualifying weekend use race.py --shared instead.
"""
import argparse
from functools import partial
import gzip
import json
from pathlib import Path
import sys


def reference():
    """Expose the repository's in-process PackPilot on the normal driver wire."""
    from traffic_lab import PackPilot
    pilot = None
    for raw in sys.stdin:
        obs = json.loads(raw)
        q = "qualifying" in obs
        if pilot is None:
            pilot = PackPilot(obs, "qualify" if q else "normal", "base", 106)
            if obs.get("surface", {}).get("raining"):
                pilot.plan = (6, (6, 6))
                pilot.pace *= .91
        values = pilot.drive(obs)
        print("D", *values[:5 if q else 4], flush=True)


def compare(args):
    from arena import core
    from direct import DirectSprint, DirectQ, DirectRace
    from game import ROOT, PLAY_TRACKS
    from surface import SurfaceRace
    from verify import verify

    def design(path):
        return json.loads(path.read_text("utf-8"))

    build = args.output / "build"
    nova = core.command_for(args.driver or ROOT / "drivers" / "nova19.cpp", build)
    stock = ROOT / "designs" / "meridian-07.json"
    own = args.car or ROOT / "designs" / "nova19.json"
    entrants = [("adachi", nova, design(stock if args.same_car else own))]
    if args.against:
        cmd = core.command_for(args.against, build)
        entrants.append(("baseline", cmd, design(args.against_car or stock)))
    elif args.opponent == "pack":
        cmd = [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--pilot"]
        entrants.append(("Pack106", cmd, design(stock)))
    elif args.opponent != "solo":
        cmd = core.command_for(ROOT / "drivers" / (args.opponent + ".py"), build)
        entrants.append((args.opponent, cmd, design(stock)))

    stages = {
        "sprint": DirectSprint,
        "q": partial(DirectQ, stage="Q"),
        "dry": partial(SurfaceRace, mode="short", weather="dry"),
        "lasting": partial(SurfaceRace, mode="short", weather="lasting"),
        "gp": partial(DirectRace, mode="gp"),
    }
    failures = 0
    for track in args.tracks:
        for stage in args.stages:
            for step in ([1, -1] if len(entrants) > 1 else [1]):
                names, commands, designs = zip(*entrants[::step])
                grid = names.index("adachi") + 1
                key = f"{stage}-{track}-p{grid}"
                factory = partial(stages[stage], track=track, designs=list(designs), physics="grip-19")
                result, replay = core.run_match(factory, commands, names, PLAY_TRACKS.index(track),
                                                record=True if args.full or stage == "sprint" else "actions")
                if result["match_wall_exceeded"]:
                    raise RuntimeError(f"{key} exceeded the referee's wall clock")
                turns = verify(replay)
                with gzip.open(args.output / (key + ".json.gz"), "xt", encoding="utf-8", compresslevel=2) as f:
                    json.dump(replay, f, ensure_ascii=False, separators=(",", ":"))
                with (args.output / (key + ".report.json")).open("x", encoding="utf-8") as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)
                seat = grid - 1
                car = result["stats"]["cars"][seat]
                bot = result["bots"][seat]
                rank = 1 + sum(x > result["score"][seat] for x in result["score"])
                elapsed = (result["stats"]["qualifying"]["best_ms"][seat] if stage == "q"
                           else car.get("adjusted_time") or car["finish"])
                errors = sum(bool(b["dead"] or b["faults"] or b["timeouts"] or b.get("bad_actions"))
                             for b in result["bots"])
                failures += int(errors > 0 or elapsed is None)
                print(f"{key} P{rank} {elapsed} {'ms' if stage == 'q' else 's'}, "
                      f"{turns} verified steps, CPU {bot['total_cpu_ms']} ms, "
                      f"p99 {bot['p99_ms']} ms, drivers with faults {errors}", flush=True)
    return bool(failures)


def main():
    if sys.argv[1:] == ["--pilot"]:
        reference()
        return 0
    from game import PLAY_TRACKS
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path, help="new directory for reports and verified replays")
    p.add_argument("--tracks", nargs="+", choices=PLAY_TRACKS, default=["shanghai"])
    p.add_argument("--stages", nargs="+", choices=["sprint", "q", "dry", "lasting", "gp"],
                   default=["q", "dry", "lasting"])
    rival = p.add_mutually_exclusive_group()
    rival.add_argument("--opponent", choices=["pack", "free", "feedback", "solo"], default="pack")
    rival.add_argument("--against", type=Path, help="use a local direct-1 driver as the opponent")
    p.add_argument("--against-car", type=Path, help="opponent design for --against (default Meridian 07)")
    p.add_argument("--full", action="store_true", help="include frames for offline replay viewers")
    p.add_argument("--driver", type=Path, help="override the candidate driver for a matched baseline")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--same-car", action="store_true", help="put both entrants in Meridian 07")
    group.add_argument("--car", type=Path, help="override the candidate design")
    args = p.parse_args()
    if args.against_car and (not args.against or args.same_car):
        p.error("--against-car requires --against and cannot be used with --same-car")
    if not args.against and args.opponent == "pack" and set(args.stages).intersection(("sprint", "gp")):
        p.error("PackPilot's base plan requires short qualifying or a 12-lap race")
    if len(set(args.tracks)) != len(args.tracks) or len(set(args.stages)) != len(args.stages):
        p.error("duplicate tracks or stages")
    args.output.mkdir(parents=True)
    return compare(args)


if __name__ == "__main__":
    sys.exit(main())
