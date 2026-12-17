"""In-process paired experiments. No IPC timing or ladder writes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from random import Random

from constructor import AERO_TRIAL
from drivers.vector import Vector
from game import IDS
from grand_prix import GrandPrix
from ladder_rules import points
from qualifying import Qualifying
from weekend import apply_drops, collision_drops
from workshop import PRESETS


def simulate(game, priority=None):
    game.sample_stride = 0
    drivers = [Vector(game.observe(i)) for i in range(len(game.cars))]
    while not game.done:
        orders = {}
        for i,driver in enumerate(drivers):
            if not game.driver_active(i):
                continue
            obs = game.observe(i)
            cmd = driver.drive(obs)
            if priority is not None:
                cmd.update(pit=0, q=int(game.turn>=priority[i]))
            orders[i] = game.decode(i,f'{cmd["v"]} {cmd["left"]} {cmd["boost"]} {cmd["pit"]}' +
                        (f' {cmd["q"]}' if priority is not None else ''))
        game.step(orders)
    return game.result()["stats"]


def run_case(case):
    track, seed, model = case
    draw = list(range(3))
    Random(seed).shuffle(draw)
    def field(order):
        return [PRESETS[i] for i in order]
    g = Qualifying(3,0,field(draw),track=track,stage="Q",aero_model=model)
    qstats = simulate(g,[0]*3)
    q = qstats["qualifying"]
    if not any(q["best_ms"]):
        raise RuntimeError(f"{track} no valid laps")
    grid = apply_drops([draw[i] for i in q["order"]],collision_drops(qstats,draw,"Q",[]))
    race = GrandPrix(3,0,field(grid),track=track,mode="short",aero_model=model)
    results = simulate(race)
    records = []
    for seat,entry in enumerate(grid):
        c = results["cars"][seat]
        records.append(dict(team=entry,grid=seat+1,qualifying_ms=q["best_ms"][draw.index(entry)],
                            completed=c["completed"],classified=c["classified"],retired=False,
                            status="DSQ" if c["flag"]=="BLACK" else "OK" if c["finish"] is not None else "DNF",
                            lap_start=c["lap_start"],finish=c["finish"],penalty_s=c["penalty_s"],
                            finish_adjustment_s=c["finish_adjustment_s"],adjusted_time=c["adjusted_time"],
                            stops=c["stops"],used=c["used"]))
    return dict(track=track,seed=seed,aero_model=model,draw=draw,
                designs=[d["car_name"] for d in PRESETS[:3]],cars=points(records,"short"))


def summarize(paths):
    from itertools import permutations
    from pathlib import Path
    from collections import Counter

    pairs = {}
    for path in paths:
        for raw in Path(path).read_text("utf-8-sig").splitlines():
            row = json.loads(raw)
            key = row["track"], tuple(row["draw"])
            pair = pairs.setdefault(key,{})
            model = row["aero_model"]
            if model in pair or row["designs"] != [d["car_name"] for d in PRESETS[:3]]:
                raise ValueError("duplicate or mismatched experiment")
            pair[model] = row
    if set(pairs) != {(k,p) for k in IDS for p in permutations(range(3))}:
        raise ValueError("expected every track and all six release orders")
    for pair in pairs.values():
        if set(pair)!={None,AERO_TRIAL} or pair[None]["seed"]!=pair[AERO_TRIAL]["seed"]:
            raise ValueError("missing paired run or different draw seed")
        for row in pair.values():
            if (sorted(c["team"] for c in row["cars"])!=[0,1,2] or
                    any(c["status"]!="OK" or c["completed"]!=12 or not c["qualifying_ms"]
                        or not c["place"] for c in row["cars"])):
                raise ValueError("inspect incomplete runs separately before comparing times")

    def first(row,field):
        return min(row["cars"],key=lambda c:c[field])["team"]

    result = {"pairs":len(pairs)}
    for field in ("grid","place"):
        result[field+"_leader_changes"] = sum(first(p[None],field)!=first(p[AERO_TRIAL],field)
                                               for p in pairs.values())
    for model in (None,AERO_TRIAL):
        stats = [Counter() for _ in range(3)]
        for pair in pairs.values():
            cars = pair[model]["cars"]
            q = min(c["qualifying_ms"] for c in cars)
            r = min(c["adjusted_time"] for c in cars)
            for c in cars:
                s = stats[c["team"]]
                s["poles"] += c["grid"]==1
                s["wins"] += c["place"]==1
                for ratio in (.001,.003,.01):
                    near_q = c["qualifying_ms"]<=q*(1+ratio)
                    near_r = c["adjusted_time"]<=r*(1+ratio)
                    for name,hit in (("Q",near_q),("race",near_r),("both",near_q and near_r)):
                        s[f"{name}_{ratio:.1%}"] += hit
        result[model or "base"] = {d["car_name"]:s for d,s in zip(PRESETS,stats)}
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--draw",type=int,nargs="+",default=[7])
    parser.add_argument("--workers",type=int,default=2)
    parser.add_argument("--summary",nargs="+",help="paired JSONL files for the eight-track comparison")
    args = parser.parse_args()
    if args.summary:
        print(json.dumps(summarize(args.summary),indent=2))
        raise SystemExit
    jobs = [(track,seed,model) for seed in args.draw for track in IDS for model in (None,AERO_TRIAL)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(run_case,jobs):
            print(json.dumps(row),flush=True)
