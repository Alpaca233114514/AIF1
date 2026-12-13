"""Compare race formats on the local AIF1 judge. Does not write the season ledger."""
from datetime import datetime
from functools import partial
from itertools import combinations
import json
import random
import sys
import time

from arena import bt, core
from game import Game, IDS, ROOT, carry_over
from workshop import PRESETS


ENTRIES = [(driver, car) for driver in ("attack", "reserve", "pace") for car in PRESETS][:8]
NAMES = [driver + "/" + car["car_name"] for driver, car in ENTRIES]


def run(seed, grid, carry=None):
    cars = [ENTRIES[i][1] for i in grid]
    commands = [[sys.executable, "-X", "utf8", str(ROOT / "drivers" / (ENTRIES[i][0]+".py"))] for i in grid]
    race = partial(Game, designs=cars, carry=carry)
    start, cpu = time.perf_counter(), time.process_time()
    result, _ = core.run_match(race, commands, [NAMES[i] for i in grid], seed, record=False)
    elapsed, parent = time.perf_counter()-start, time.process_time()-cpu
    stats = result["stats"]["cars"]
    if (result["match_wall_exceeded"] or any(b["dead"] or b["faults"] for b in result["bots"])
            or any(c["finish"] is None for c in stats)):
        raise RuntimeError(f"invalid run: {seed}, {grid}, {result['bots']}")
    return dict(grid=grid, elapsed_s=elapsed, judge_cpu_s=parent,
                driver_cpu_s=sum(b["total_cpu_ms"] for b in result["bots"])/1000,
                turns=result["turns"], times={i:c.get("adjusted_time",c["finish"]) for i,c in zip(grid,stats)},
                carry={i:carry_over(c) for i,c in zip(grid,stats)})


def tally(races):
    return dict(heats=len(races), car_laps=sum(len(r["grid"]) for r in races),
                **{k:round(sum(r[k] for r in races),4) for k in ("elapsed_s","judge_cpu_s","driver_cpu_s")})


def compare(reference, sample):
    # 每对只比较共同出赛的局。 Compare paired times on common grids only.
    def delta(rows, i, j):
        common = [r["times"] for r in rows if i in r["grid"] and j in r["grid"]]
        return sum(t[i]-t[j] for t in common)/len(common) if common else None
    total = agree = close = close_agree = 0
    for i,j in combinations(range(len(ENTRIES)),2):
        a,b = delta(reference,i,j), delta(sample,i,j)
        if b is None:
            continue
        total += 1
        same = (a*b>0 or a==b==0)
        agree += same
        if abs(a)<1:
            close += 1
            close_agree += same
    return dict(total=total, agree=agree, close=close, close_agree=close_agree)


def standings(report):
    names = report["names"]
    table = {}
    for key in ("full","reverse","four","pods"):
        rows = []
        for t in report["tracks"].values():
            for heat in t[key]:
                grid = heat["grid"]
                rows.append(dict(size=len(grid), seats=[names[i] for i in grid],
                                 score=[-heat["times"][str(i)] for i in grid]))
        rating = bt.fit(rows,names,names[0])
        order = sorted(names,key=rating.get,reverse=True)
        table[key] = dict(order=order, rating={k:round(rating[k],2) for k in order})
    return table


def aggregate(report, key):
    # 先合并每站的成绩，再拆成对比。 Collapse grids before scoring each station.
    rows = []
    names = report["names"]
    for track in report["tracks"].values():
        heats = track[key]
        rows.append(dict(size=len(names), seats=names, score=[
            -sum(h["times"][str(i)] for h in heats)/len(heats) for i in range(len(names))]))
    rating = bt.fit(rows,names,names[0])
    return {k:round(rating[k],3) for k in sorted(names,key=rating.get,reverse=True)}


def check_grid(path):
    from pathlib import Path
    report = json.loads(Path(path).read_text("utf-8"))
    if report["names"] != NAMES:
        raise ValueError("driver roster changed")
    checks = {}
    for seed,name in enumerate(IDS):
        t = report["tracks"][name]
        state = {int(i):c for r in t["solo"] for i,c in r["carry"].items()}
        order = list(range(8))
        random.Random(2783+seed).shuffle(order)
        second = [run(seed,g) for g in (order, order[::-1])]
        grid = t["final"][0]["grid"]
        opposite = run(seed,grid[::-1],[state[i] for i in grid[::-1]])
        reference = [dict(times={int(i):v for i,v in h["times"].items()},grid=h["grid"]) for h in t["full"]]
        checks[name] = compare(reference,second)
        t["second"] = second
        t["warm"] = [t["final"][0],opposite]
    report = json.loads(json.dumps(report))
    report["standings"] = standings(report)
    report["second_checks"] = checks
    report["aggregate_bt"] = {key:aggregate(report,key) for key in ("full","reverse","second","warm","final")}
    report["costs"]["warm_with_solo"] = tally([r for t in report["tracks"].values() for r in t["warm"]+t["solo"]])
    target = Path(path).with_name(datetime.now().strftime("check-%Y%m%d-%H%M%S-%f.json"))
    with target.open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2)
    print(target,checks,report["aggregate_bt"],report["costs"]["warm_with_solo"])


def main():
    out = ROOT/"runs"/datetime.now().strftime("format-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    print(out,flush=True)
    all_runs = {key:[] for key in ("full","reverse","four","pods","solo","final")}
    agreement = {k:[] for k in ("reverse","four","pods")}
    track_data = {}
    for seed,track in enumerate(IDS):
        order = list(range(len(ENTRIES)))
        random.Random(613+seed).shuffle(order)
        full = [run(seed, order[j:]+order[:j]) for j in range(8)]
        reverse = [full[0], run(seed, order[::-1])]
        four = reverse + [full[2],run(seed, full[2]["grid"][::-1])]
        pods = [run(seed, g) for group in (order[:4],order[4:]) for g in (group,group[::-1])]
        solo = [run(seed,[i]) for i in order]
        grid = sorted(order,key=lambda i:next(r["times"][i] for r in solo if i in r["grid"]))
        state = {i:r["carry"][i] for r in solo for i in r["grid"]}
        final = [run(seed,grid,[state[i] for i in grid])]
        sets = dict(full=full,reverse=reverse,four=four,pods=pods,solo=solo,final=final)
        for key,rows in sets.items():
            all_runs[key].extend(rows)
            if key in agreement:
                agreement[key].append(compare(full,rows))
        track_data[track] = sets
        print(track,grid,sorted(grid,key=final[0]["times"].get),flush=True)
    counts = {k:{s:sum(r[s] for r in rows) for s in rows[0]} for k,rows in agreement.items()}
    costs = {key:tally(rows) for key,rows in all_runs.items()}
    costs["weekend"] = tally(all_runs["solo"]+all_runs["final"])
    report = dict(names=NAMES, costs=costs, agreement=counts, tracks=track_data)
    report["standings"] = standings(json.loads(json.dumps(report)))
    with (out/"report.json").open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2)
    print(json.dumps(dict(costs=costs,agreement=counts),indent=2))


if __name__ == "__main__":
    if len(sys.argv)==2:
        check_grid(sys.argv[1])
    else:
        main()
