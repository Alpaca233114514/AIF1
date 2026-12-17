"""Matched direct races. No intervention in lane speed, wear scaling or driving."""
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from direct import DirectRace
from direct_lab import inputs
from traffic_lab import PackPilot
from short_lab import Traffic
from workshop import PRESETS
from constructor import AERO_TRIAL

def field(job):
    track, version, swap = job
    plans = [("base","mhm")[(i+swap)%2] for i in range(22)]
    g = DirectRace(22,0,[PRESETS[0]]*22,track=track,mode="short",
                   physics=version,aero_model=AERO_TRIAL)
    g.sample_stride = 0
    pilots = [PackPilot(g.observe(i),"normal",plan,106) for i,plan in enumerate(plans)]
    traffic = Traffic(22)
    while not g.done:
        g.step({i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(pilots) if g.driver_active(i)})
        traffic.sample(g)
    stats = g.result()["stats"]
    keys = ("flag","reason","completed","classified","stops","adjusted_time","penalty_s")
    cars = [dict(grid=i+1,plan=plans[i],**{k:c[k] for k in keys}) for i,c in enumerate(stats["cars"])]
    return dict(track=track,version=version,swap=swap,cars=cars,passes=traffic.moves,penalties=stats["penalties"])

if __name__=="__main__":
    with ProcessPoolExecutor(4) as pool:
        for f in as_completed([pool.submit(field,("silverstone",v,s))
                               for v in ("grip-18","grip-19") for s in (0,1)]):
            print(json.dumps(f.result()),flush=True)
