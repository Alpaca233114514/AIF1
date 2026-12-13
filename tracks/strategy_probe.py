"""Paired solo stints. Same hardware and speed factor, no opponents or wall-clock rules."""
import json
import math
import argparse
from concurrent.futures import ProcessPoolExecutor
from grand_prix import GrandPrix
from game import IDS
from workshop import PRESETS


def stint_case(args):
    track,mode,two,design,pace = args
    g = GrandPrix(1,0,[PRESETS[design]],track=track,mode=mode)
    g.sample_stride = 0
    n=g.laps
    stops = {int(n*.25):2,int(n*.62):3} if two else {int(n*.44):3}
    c = g.cars[0]
    while not g.done:
        brake = min(28,32*g.rubber[0].brake*.88)
        limits = g.preview_limits(0,g.index(c["s"]))
        speed = min(math.sqrt((limit*pace)**2+2*brake*max(0.,k*5*g.ds-14)) for k,limit in enumerate(limits))
        pit = (1 if two else 2) if g.turn==0 else stops.get(c["lap"],0)
        g.step({0:dict(v=speed,left=0.,boost=0,pit=pit)})
    return dict(track=track,mode=mode,design=design,pace=pace,strategy="S-M-H" if two else "M-H",completed=c["completed"],
                stops=c["stops"],finish=c["finish"],slides=c["slides"],flag=c["flag"])


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--design",type=int,choices=range(len(PRESETS)),default=0)
    parser.add_argument("--pace",type=float,default=.976)
    a = parser.parse_args()
    jobs = [(k,m,t,a.design,a.pace) for k in IDS for m in ("short","gp") for t in (False,True)]
    with ProcessPoolExecutor(max_workers=2) as pool:
        for row in pool.map(stint_case,jobs):
            print(json.dumps(row),flush=True)
