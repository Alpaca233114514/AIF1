"""External setup check: registered factory hardware, standard race format, fixed pilot."""
import argparse
from copy import deepcopy
from pathlib import Path
from constructor import Machine, AERO_TRIAL
from workshop import PRESETS
from game import IDS
from short_lab import simulate
from direct_lab import run
from traffic_lab import PackPilot


def sample(job):
    track,i,pct,mode = job
    d = deepcopy(PRESETS[i])
    d["floor"]["load_pct"] = pct
    Machine(d,aero_model=AERO_TRIAL)
    row = dict(name=d["car_name"],track=track,pct=pct,session=mode)
    race = simulate(track,100,[("normal","base" if mode=="Q" else mode,106)],
                    q=mode=="Q",driver=PackPilot,designs=[d])
    if mode=="Q":
        return dict(row,ms=race[0][0])
    return {**row,**race}


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=5)
    args = p.parse_args()
    run(sample,[(t,i,x,m) for t in IDS for i in range(3) for x in (110,115)
                for m in ("Q","base","mhh")],args.output,args.workers)
