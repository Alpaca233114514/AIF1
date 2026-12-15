"""Measure convergence of free setups with fixed hardware on the current race engine."""
import argparse
import gzip
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from datetime import datetime
from functools import partial
from statistics import mean

from arena import core
from constructor import FIELDS, normalize
from diversity import ATTACK, lap
from game import Game, IDS, ROOT, PHYSICS
from verify import verify

MODELS = ("astra", "swift", "apex")
INSIDE = (*ATTACK[:3], True)
AXES = {
    ("front_wing", "angle"): (0, 9, 18, 27, 35),
    ("rear_wing", "angle"): (0, 10, 20, 30, 40),
    ("floor", "load_pct"): (85, 92, 100, 108, 115),
    ("floor", "cp_offset_mm"): (-200, -100, 0, 100, 200),
    ("suspension", "front_weight"): (44, 46, 48, 50, 52),
    ("suspension", "cg_offset_mm"): (-40, -20, 0, 20, 40),
    ("suspension", "stiffness"): (35, 50, 65, 80, 95),
    ("suspension", "ride_height"): (.030, .037, .045, .060, .075),
    ("suspension", "damping"): (.30, .45, .60, .75, .90),
    ("power_unit", "deploy"): (30, 50, 70, 85, 100),
}


def setup(design):
    return tuple(design[p][k] for p,k in AXES)


def apply_setup(design, values):
    car = deepcopy(design)
    for (part, key), value in zip(AXES, values, strict=True):
        car[part][key] = value
    return normalize(car)


def tune(job):
    design, seed, start, initial, *limits = job
    budget = limits[0] if limits else None
    rng = random.Random(1701 + start)
    cache = {}

    def time(values):
        if values not in cache:
            cache[values] = lap(seed, ATTACK, design=apply_setup(design, values))[0]["seconds"]
        return cache[values]

    point = initial
    if budget:
        time(point)
        while len(cache) < budget:
            # 配对改动前后翼，允许跨过气动平衡的局部最优。 Search both wings jointly.
            candidate = list(point)
            indices = rng.choice([(0,1), (2,3,4), (5,), (0,1,2,3,4,5)])
            for i in indices:
                candidate[i] = rng.choice(list(AXES.values())[i])
            point = min(point, tuple(candidate), key=time)
        return dict(start=MODELS[start], setup=point, seconds=time(point), trials=len(cache))
    axes = list(enumerate(AXES.items()))
    for fine in (False, True):
        rng.shuffle(axes)
        for i, ((part, key), grid) in axes:
            if fine:
                low, high, step = FIELDS[part][key][2:5]
                grid = [round(point[i]+n*step, 6) for n in (-3, -1, 1, 3)]
                grid = [x for x in grid if low <= x <= high]
            options = [point] + [point[:i]+(x,)+point[i+1:] for x in grid]
            point = min(options, key=time)
    return dict(start=MODELS[start], setup=point, seconds=time(point), trials=len(cache))


def cross_test(job):
    seed, design, values = job
    car = apply_setup(design, values)
    return {driver: lap(seed, params, design=car)[0] for driver, params in
            (("attack", ATTACK), ("inside", INSIDE))}


def confirm(job):
    out, name, seed, car, expected = job
    command = [sys.executable, "-X", "utf8", str(ROOT / "drivers" / "attack.py")]
    result, replay = core.run_match(partial(Game, designs=[car]), [command], ["attack"], seed)
    path = out / f"{name}-{IDS[seed]}.json.gz"
    with gzip.open(path, "xt", encoding="utf-8") as stream:
        json.dump(replay, stream, separators=(",", ":"))
    verify(replay)
    bot = result["bots"][0]
    c = result["stats"]["cars"][0]
    if (result["match_wall_exceeded"] or bot["dead"] or bot["faults"] or c["misses"]
            or c["finish"] != expected or replay["header"]["physics"] != PHYSICS):
        raise RuntimeError(f"check replay {path}")
    return bot["max_ms"]


def summarize(pool, out, model, design, searches):
    # 每站选出的调校也要跨站复测。 Cross-test every finalist on all four tracks.
    setups = list(dict.fromkeys([setup(design)]+[r["setup"] for rows in searches for r in rows]))
    jobs = [(s, design, values) for values in setups for s in range(len(IDS))]
    times = iter(pool.map(cross_test, jobs))
    matrix = [dict(setup=v, laps={t: next(times) for t in IDS}) for v in setups]
    fixed = min(matrix, key=lambda r: mean(l["attack"]["seconds"] for l in r["laps"].values()))
    checks = []
    tracks = {}
    for seed, rows in enumerate(searches):
        track = IDS[seed]
        best = min(rows, key=lambda r: r["seconds"])
        fastest = best["seconds"]
        stock = matrix[0]["laps"][track]["attack"]["seconds"]
        standing = [r["laps"][track] for r in matrix]
        winner = matrix[setups.index(best["setup"])]["laps"][track]
        tracks[track] = dict(searches=rows, stock_s=stock, best_s=fastest,
                            spread_s=max(r["seconds"] for r in rows)-fastest,
                            fixed_s=fixed["laps"][track]["attack"]["seconds"],
                            inside_s=winner["inside"]["seconds"],
                            inside_best_s=min(r["inside"]["seconds"] for r in standing))
        for label, values, target in (("stock", setup(design), stock), ("tuned", best["setup"], fastest)):
            checks.append((out, f"{model}-{label}", seed, apply_setup(design, values), target))
    return dict(design=design, tracks=tracks, fixed_setup=fixed["setup"], matrix=matrix,
                max_ms=max(pool.map(confirm, checks)))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--budget",type=int,choices=range(1,101),default=None)
    args = ap.parse_args()
    if set(AXES) != {(p,k) for p,fields in FIELDS.items() for k,spec in fields.items() if spec[-1]}:
        ap.error("free setup fields changed")
    designs = {m: normalize(json.loads((ROOT / "designs" / f"{m}.json").read_text("utf-8")))
               for m in MODELS}
    out = ROOT / "runs" / datetime.now().strftime("setup-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    print(out, flush=True)
    report = dict(rules="constructor-4", physics=PHYSICS, budget=args.budget, axes=[".".join(k) for k in AXES], models={})
    with ProcessPoolExecutor(args.workers) as pool:
        for model, design in designs.items():
            jobs = [(design, s, i, setup(d),args.budget) for s in range(len(IDS)) for i,d in enumerate(designs.values())]
            results = iter(pool.map(tune, jobs))
            searches = [[next(results) for _ in MODELS] for _ in IDS]
            info = summarize(pool, out, model, design, searches)
            report["models"][model] = info
            for track, row in info["tracks"].items():
                print(model, track, {k: round(v, 4) for k,v in row.items() if k.endswith("_s")}, flush=True)
    with (out / "report.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)


if __name__ == "__main__":
    main()
