"""Paired strategy experiments. Both seat orders, no classifier-dependent bonuses."""
import argparse
from itertools import combinations
from random import Random

from direct_lab import create, inputs, Driver, Log, PLANS, run
from game import FIRST_SEASON, IDS
from ladder_rules import points
from weekend import apply_drops, collision_drops
from workshop import PRESETS


def race(track, roster, q=False, pilot=Driver):
    g = create(track,[PRESETS[0]]*len(roster),q)
    g.sample_stride = 0
    bots = [pilot(g.observe(i),plan=PLANS[p]) for i,p in enumerate(roster)]
    logs = [Log() for _ in roster]
    while not g.done:
        orders = {i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots) if g.driver_active(i)}
        g.step(orders)
        for i in orders:
            logs[i].sample(g,i)
    stats = g.result()["stats"]
    if q:
        return stats["qualifying"]["best_ms"], apply_drops(stats["qualifying"]["order"],
                collision_drops(stats,list(range(len(roster))),"Q",[]))
    rows = []
    for i,(p,c,log) in enumerate(zip(roster,stats["cars"],logs)):
        status = "DSQ" if c["flag"]=="BLACK" else "OK" if c["finish"] is not None else "DNF"
        rows.append(dict(log.summary(c),plan=p,grid=i+1,classified=c["classified"],status=status,
            lap_start=c["lap_start"],finish=c["finish"],penalty_s=c["penalty_s"],
            finish_adjustment_s=c["finish_adjustment_s"]))
    return points(rows,"short")


def duel(job):
    track,roster = job
    return dict(track=track,roster=roster,cars=race(track,roster))


def field(job):
    track,seed,count = job
    roster = ["base"]*count+["early"]*(22-count)
    Random(seed).shuffle(roster)
    q, grid = race(track,roster,True)
    if not any(q):
        raise ValueError("no valid qualifying time")
    cars = race(track,[roster[i] for i in grid])
    for car in cars:
        car["entry"] = grid[car["grid"]-1]
        car["q_ms"] = q[car["entry"]]
    return dict(track=track,seed=seed,count=count,roster=roster,cars=cars)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("suite",choices=["duel","field"])
    p.add_argument("output")
    p.add_argument("--workers",type=int,default=5)
    p.add_argument("--holdout",action="store_true")
    args = p.parse_args()
    tracks = IDS[4:] if args.holdout else FIRST_SEASON
    if args.suite=="duel":
        cases = [(k,order) for k in tracks for a,b in combinations(PLANS,2) for order in ((a,b),(b,a))]
        run(duel,cases,args.output,args.workers)
    else:
        cases = [(k,s,n) for s in (7,11) for n in (4,11,18) for k in tracks]
        run(field,cases,args.output,args.workers)
