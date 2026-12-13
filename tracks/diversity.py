"""Compare parameter search and a change of driving line on the current race engine."""
import argparse
import gzip
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from itertools import combinations, product
from statistics import mean

from arena import core
from game import Game, IDS, ROOT, PHYSICS
from race_control import SPRINT
from drivers.pace import RacingLine, race_line
from line_probe import drive
from verify import verify

TRAIN = (0, 1)
TEST = (2, 3)
ATTACK = (.986, 28, 14, False)


def lap(seed, params, trace=False, design=None):
    game = Game(1, seed, [design] if design is not None else None)
    car = game.cars[0]
    samples = []
    plan = RacingLine(game.observe(0),params[0]) if params==ATTACK else None
    while not game.done and car["finish"] is None:
        obs = game.observe(0)
        if plan:
            target,offset,boost = race_line(obs,params[0],plan)
            order = dict(v=target,left=offset,boost=boost)
        else:
            order = drive(obs,*params)
        s, v, left = car["s"], car["v"], car["left"]
        game.step({0: order})
        # 按里程对齐，同一弯道不受时间差影响。 Align by distance, not by tick.
        if trace and s < 10*len(samples) <= car["s"] < game.length:
            while 10*len(samples) <= car["s"]:
                f = (10*len(samples)-s)/(car["s"]-s)
                samples.append((v+f*(car["v"]-v), left+f*(car["left"]-left), car["boost"]))
    if car["finish"] is None or car["misses"]:
        raise ValueError(f"invalid lap on {IDS[seed]}: {params}")
    return dict(seconds=car["finish"], slides=car["slides"]), samples


def evaluate(params):
    times = [lap(seed, params)[0]["seconds"] for seed in TRAIN]
    return dict(params=params, train_s=times, mean_s=mean(times))


def search(pool):
    grid = list(product((.97, .98, .99, .995, 1., 1.005, 1.01, 1.02),
                        (26, 28, 30, 31, 32, 34), (0, 4, 8, 12, 16, 20), (False,)))
    random.Random(20261213).shuffle(grid)
    rows = list(pool.map(evaluate, grid, chunksize=4))
    groups = [sorted(rows[i::3], key=lambda r: r["mean_s"]) for i in range(3)]
    winners = {name: group[0]["params"] for name, group in zip("ABC", groups)}
    best = min(zip(winners, groups), key=lambda item: item[1][0]["mean_s"])[0]
    return groups, best, {**winners, "attack": ATTACK, "inside": (*winners[best][:3], True)}


def compare(a, b):
    pairs = list(zip(a, b))
    return dict(samples=len(pairs),
                speed_mae=mean(abs(x[0]-y[0]) for x,y in pairs),
                line_mae=mean(abs(x[1]-y[1]) for x,y in pairs),
                boost_mae=mean(abs(x[2]-y[2]) for x,y in pairs))


def solo(drivers):
    report = {}
    for seed in TRAIN + TEST:
        times, traces = {}, {}
        for name, params in drivers.items():
            times[name], traces[name] = lap(seed, params, True)
        gaps = {f"{a}/{b}": compare(traces[a], traces[b]) for a,b in combinations(drivers, 2)}
        report[IDS[seed]] = dict(times=times, differences=gaps)
    return report


def duel(job):
    out, seed, names, params = job
    commands = []
    for name, (factor, brake, margin, steer) in zip(names, params):
        cmd = [sys.executable, "-X", "utf8"]
        if name == "attack":
            cmd.append(str(ROOT / "drivers" / "attack.py"))
        else:
            cmd += [str(ROOT / "line_probe.py"), str(factor), str(brake), str(margin),
                    "inside" if steer else "hold"]
        commands.append(cmd)
    result, replay = core.run_match(Game, commands, names, seed)
    path = out / f"{IDS[seed]}-{names[0]}-{names[1]}.json.gz"
    with gzip.open(path, "xt", encoding="utf-8") as stream:
        json.dump(replay, stream, separators=(",", ":"))
    verify(replay)
    if (result["match_wall_exceeded"] or any(b["dead"] or b["faults"] for b in result["bots"])
            or any(c["finish"] is None or c["misses"] for c in result["stats"]["cars"])):
        raise RuntimeError(f"invalid comparison, inspect {path}")
    return [c.get("adjusted_time",c["finish"]) for c in result["stats"]["cars"]]


def paired(pool, out, best, drivers):
    pairs = list(combinations("ABC", 2)) + [(best, n) for n in ("attack", "inside", "clone")]
    drivers = {**drivers, "clone": drivers[best]}
    jobs = [(out, seed, seats, [drivers[n] for n in seats])
            for seed in TRAIN + TEST for pair in pairs for seats in (pair, pair[::-1])]
    results = iter(pool.map(duel, jobs))
    report = {}
    for seed in TRAIN + TEST:
        rows = {}
        for a,b in pairs:
            a0, b1 = next(results)
            b0, a1 = next(results)
            rows[f"{a}/{b}"] = dict(first=[a0, b1], reverse=[b0, a1],
                                    delta_s=mean([a0,a1])-mean([b0,b1]),
                                    reversal=(a0-b1)*(a1-b0) < 0)
        report[IDS[seed]] = rows
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    out = ROOT / "runs" / datetime.now().strftime("diversity-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    print(out, flush=True)
    with ProcessPoolExecutor(args.workers) as pool:
        groups, best, drivers = search(pool)
        print("Selected", best, drivers, flush=True)
        report = dict(rules=SPRINT,physics=PHYSICS, train=[IDS[i] for i in TRAIN], test=[IDS[i] for i in TEST],
                      search=groups, best=best, drivers=drivers, solo=solo(drivers))
        report["paired"] = paired(pool, out, best, drivers)
    with (out / "report.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    for track, row in report["solo"].items():
        print(track, {n: t["seconds"] for n,t in row["times"].items()})
        print({k: round(r["delta_s"], 4) for k,r in report["paired"][track].items()})


if __name__ == "__main__":
    main()
