"""Sweep legal floor settings with fixed PackPilot and constant hardware."""
import argparse
from pathlib import Path
from regulation_lab import WING_GRID, WINGS, race, solo, qsolo
from direct_lab import run
from game import IDS

LEVELS = (100,105,110,115)


def sample(job):
    track,a,b,pct,plan = job
    name = f"w{a}-{b}-{pct}"
    # Register only the current worker's legal setup. 只向本次单车实验提供调校参数。
    WING_GRID[name] = (a,b,pct,65,.60)
    result = qsolo((track,name)) if plan=="Q" else race(solo(track,"compact",name,plan))
    return dict(result,front=a,rear=b,pct=pct,session=plan)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    run(sample,[(t,a,b,x,p) for x in LEVELS for t in IDS for a,b in WINGS
                for p in ("Q","base","mhh")],args.output,args.workers)
