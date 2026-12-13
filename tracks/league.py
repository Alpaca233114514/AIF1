"""Run an equal-grid test on every circuit in the current catalog."""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from game import IDS, ROOT
from constructor import load_grid
from arena import tournament


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("drivers", nargs="+", type=Path)
    ap.add_argument("--workers", default=1, type=int)
    entries = ap.add_mutually_exclusive_group()
    entries.add_argument("--car", type=Path, action="append", help="one design per driver")
    entries.add_argument("--team", action="append", help="frozen season entry per driver")
    ap.add_argument("--db", type=Path, help="constructor ledger for --team")
    args = ap.parse_args()
    if args.db and not args.team:
        ap.error("--db requires --team")
    n = len(args.drivers)
    if not 2 <= n <= 22 or not all(p.is_file() for p in args.drivers):
        ap.error("provide 2 to 22 local drivers")
    if args.workers < 1:
        ap.error("workers must be positive")
    players = {f"{i:02d}-{p.stem}": str(p.resolve()) for i, p in enumerate(args.drivers)}
    try:
        designs = load_grid(args.car, n)
        by_track = None
        if args.team:
            from workshop import frozen_grid
            by_track = [dict(zip(players, frozen_grid(args.team, n, track, args.db))) for track in IDS]
    except (ValueError, OSError) as exc:
        ap.error(str(exc))
    out = ROOT / "runs" / datetime.now().strftime("series-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    config = out / "series.json"
    config.write_text(json.dumps(dict(game=str(ROOT/"game.py"), anchor=next(iter(players)),
                        players=players, sizes=[n], maps_per_size=len(IDS), seed=613, circuits=IDS,
                        designs=dict(zip(players, designs)) if designs else None,
                        designs_by_track=by_track,
                        build_dir=str(ROOT/"runs"/"build"), replays=True)), encoding="utf-8")
    # 上游赛程工具打印进度，标准输出仅保留机器可读结果。 Keep stdout machine-readable.
    from contextlib import redirect_stdout
    with redirect_stdout(sys.stderr):
        print(out, flush=True)
        tournament.plan(config, out)
        tournament.run(out, args.workers)
        tournament.rate([out])
    rows = [json.loads(line) for line in (out/"结果.jsonl").read_text("utf-8").splitlines()]
    report = {}
    for name in players:
        stats = {}
        for track in IDS:
            games = [g for g in rows if g["stats"]["track"] == track]
            cars = [g["stats"]["cars"][g["seats"].index(name)] for g in games]
            times = [c.get("adjusted_time",c["finish"]) for c in cars if c["finish"] is not None]
            stats[track] = dict(finishes=len(times), mean_s=sum(times)/len(times) if times else None,
                                fault_races=sum(name in g["faults"] for g in games),
                                max_ms=max(g["max_ms"][name] for g in games),
                                timeouts=sum(g["timeouts"][name] for g in games),
                                misses=sum(c["misses"] for c in cars),
                                slides=sum(c["slides"] for c in cars))
        report[name] = stats
    result = json.loads((out/"成绩.json").read_text("utf-8"))
    stopped = sum(g["match_wall_exceeded"] for g in rows)
    print(json.dumps(dict(directory=str(out), games=len(rows), tracks=report, ratings=result["ratings"],
                          limits=rows[0]["limits"], wall_stops=stopped)))
    if stopped or any(g["faults"] for g in rows):
        sys.exit(2)


if __name__ == "__main__":
    main()
