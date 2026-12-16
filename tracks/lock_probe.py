"""Counterfactual race-only wing changes on archived single-Q grids."""
import json
from pathlib import Path
from direct_lab import run
from dominance_probe import setup
from multi_probe import MODES,Pilot
from short_lab import simulate

WINGS = ((10,15),(18,26),(5,8))


def trial(job):
    source,swap = job
    grid = source["entries"]
    target = next(i for i in grid if i%3 and i//3%3!=2)
    roster = [(MODES[(i//9+i)%3],("base","reverse","mhh")[i//3%3],106) for i in grid]
    designs = [setup(0,WINGS[0 if swap and i==target else i%3]) for i in grid]
    result = simulate(source["track"],100,roster,driver=Pilot,designs=designs)
    return dict(result,entry=target,seat=grid.index(target),swap=swap,entries=grid)


if __name__=="__main__":
    import sys
    root = Path(sys.argv[1])
    rows = [json.loads(line) for line in (root/"grids.jsonl").read_text().splitlines()]
    run(trial,[(r,s) for r in rows for s in (False,True)],root/"lock.jsonl",4)
