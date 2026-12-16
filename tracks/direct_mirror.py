"""Mirror the pit plan by grid position. Reuse the identical common Q for each pair."""
import argparse
import json
from pathlib import Path
from direct_match import race, run


def mirror(row):
    initial = sorted(row["cars"], key=lambda c:c["grid"])
    if len(initial)!=22 or [c["grid"] for c in initial]!=list(range(1,23)):
        raise ValueError("expected a full grid")
    plans = [c["plan"] for c in reversed(initial)]
    if plans.count("base")!=row["count"]:
        raise ValueError("composition mismatch")
    results = race(row["track"],plans)
    for c in results:
        src = initial[c["grid"]-1]
        c.update(q_ms=src["q_ms"],entry=src["entry"])
    return dict(track=row["track"],count=row["count"],seed=row["seed"],mirrored=True,cars=results)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("output")
    p.add_argument("--workers",type=int,default=5)
    args=p.parse_args()
    rows = [json.loads(line) for line in Path(args.source).read_text("utf8").splitlines()]
    assert len(rows)==24
    run(mirror,rows,args.output,args.workers)
