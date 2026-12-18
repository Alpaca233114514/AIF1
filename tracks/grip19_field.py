"""Matched direct races. No intervention in lane speed, wear scaling or driving."""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from direct import DirectRace
from direct_lab import inputs
from game import IDS
from surface import SurfaceRace
from wet_probe import Pilot, GRID
from traffic_lab import PackPilot
from short_lab import Traffic
from workshop import PRESETS
from constructor import AERO_TRIAL

def field(job):
    track, version, swap, test = job
    plans = [("base","mhm")[(i+swap)%2] for i in range(22)]
    options = dict(track=track, mode="short", physics=version, aero_model=AERO_TRIAL)
    if test=="wet":
        g = SurfaceRace(22,0,[PRESETS[0]]*22,weather="lasting",**options)
        plans = list(GRID)
    else:
        g = DirectRace(22,0,[PRESETS[0]]*22,**options)
    if test=="old-tyres":
        # 仅在探针中恢复旧配方和磨耗曲线。 Revert compound selection and wear in the probe only.
        g.range_top = None
        g.rubber = [g.make_tyre(2) for _ in g.cars]
    if test=="clean-cooling":
        # 仅恢复原有散热风速。 Use road speed for cooling while retaining aerodynamic wake.
        for m,c in zip(g.machines,g.cars):
            m.heat = lambda air,temp,kw,dt,car=c,heat=m.heat: heat(car["v"],temp,kw,dt)
    g.sample_stride = 0
    pilot,pace = (Pilot,98) if test=="wet" else (PackPilot,106)
    pilots = [pilot(g.observe(i),"normal",plan,pace) for i,plan in enumerate(plans)]
    peak = [0.]*22
    derating = [0]*22
    traffic = Traffic(22)
    while not g.done:
        g.step({i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(pilots) if g.driver_active(i)})
        traffic.sample(g)
        for i,c in enumerate(g.cars):
            peak[i] = max(peak[i],c["temperature"])
            derating[i] += int(c["derate"]>0 and c["finish"] is None)
    stats = g.result()["stats"]
    keys = ("flag","reason","completed","classified","stops","adjusted_time","penalty_s")
    cars = [dict(grid=i+1,plan=plans[i],peak=peak[i],derating=derating[i],**{k:c[k] for k in keys}) for i,c in enumerate(stats["cars"])]
    return dict(test=test,track=track,version=version,swap=swap,cars=cars,passes=traffic.moves,penalties=stats["penalties"])

if __name__=="__main__":
    cli = argparse.ArgumentParser()
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--extended",action="store_true")
    mode.add_argument("--swap",action="store_true")
    mode.add_argument("--old-tyres",action="store_true")
    cli.add_argument("--workers",type=int,default=4)
    args = cli.parse_args()
    if args.swap:
        jobs = [(t,"grip-19",1,"dry") for t in IDS if t!="silverstone"]
    elif args.old_tyres:
        jobs = [("silverstone","grip-19",i,"old-tyres") for i in (0,1)]
    elif args.extended:
        jobs = [(t,"grip-19",0,"dry") for t in IDS if t!="silverstone"]
        jobs += [("silverstone","grip-19",i,"clean-cooling") for i in (0,1)]
        jobs += [(t,"grip-19",0,"wet") for t in ("monza","miami")]
    else:
        jobs = [("silverstone",v,i,"dry") for v in ("grip-18","grip-19") for i in (0,1)]
    with ProcessPoolExecutor(args.workers) as pool:
        for f in as_completed([pool.submit(field,job) for job in jobs]):
            print(json.dumps(f.result()),flush=True)
