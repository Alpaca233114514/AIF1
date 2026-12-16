"""Independent setup, energy and shared qualifying probes. No changes to race rules."""
import argparse
from copy import deepcopy
from pathlib import Path

from direct_lab import create, inputs, run
from traffic_lab import PackPilot
from game import IDS
from workshop import PRESETS
from weekend import collision_drops, apply_drops

WINGS = ((5,8),(10,15),(18,26),(24,34))
MODES = ("normal","full","exit","fast","off")
DELAYS = (0,12,55,110)


def setup(i,w):
    d = deepcopy(PRESETS[i])
    d["front_wing"]["angle"],d["rear_wing"]["angle"] = w
    d["floor"]["load_pct"] = 115
    return d


class Trial(PackPilot):
    def __init__(self,obs,mode="normal",delay=0):
        super().__init__(obs,"normal","base",106)
        self.mode,self.delay = mode,delay
        self.extra_requests = 0

    def drive(self,obs):
        pedal,steer,boost,pit,q = super().drive(obs)
        c = obs["car"]
        if c["lane"]=="GARAGE" and obs["turn"]<self.delay*10:
            q = 0
        if self.mode=="full" and pedal>.7 and not boost:
            self.extra_requests += 1
        if self.mode!="normal":
            v = c["v"]
            boost = int(pedal>.7 and (self.mode=="full" or
                         (self.mode=="exit" and v<55) or (self.mode=="fast" and v>=55)))
        return pedal,steer,boost,pit,q


def session(job):
    t,i,w,mode,q = job
    d = PRESETS[i] if w is None else setup(i,w)
    g = create(t,[d],q)
    g.sample_stride = 0
    b = Trial(g.observe(0),mode)
    start = g.cars[0]["energy_kj"]
    empty = powered = 0
    electric = 0.
    crossing = []
    while not g.done:
        prev = b.extra_requests
        charge = g.cars[0]["energy_kj"]
        orders = {0:inputs(g,0,b,g.observe(0))} if g.driver_active(0) else {}
        g.step(orders)
        c = g.cars[0]
        if orders:
            if b.extra_requests>prev:
                empty += int(charge==0)
                powered += int(c["deployment_kw"]>0)
            electric += c["deployment_kw"]*.1
            if not q and c["completed"]>len(crossing):
                crossing.append(round(c["energy_kj"],2))
    stats = g.result()["stats"]
    result = stats["cars"][0]
    return dict(track=t,model=i,wings=w,mode=mode,q=q,
                ms=stats["qualifying"]["best_ms"][0] if q else
                   round(result["adjusted_time"]*1000) if result["completed"]==12 else None,
                penalties=len(stats["penalties"]),start=start,end=round(c["energy_kj"],2),
                extra_requests=b.extra_requests,empty=empty,powered=powered,
                deployed=round(electric,2),crossing=crossing,flag=result["flag"])


def shared(job):
    t,seat,delay,spread = job
    g = create(t,[PRESETS[0]]*22,True,legacy_timing=True)
    g.sample_stride = 0
    bots = [Trial(g.observe(i),delay=delay if i==seat else i*spread) for i in range(22)]
    release = {}
    while not g.done:
        orders = {i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots) if g.driver_active(i)}
        g.step(orders)
        for i,c in enumerate(g.cars):
            if c["release_turn"] is not None:
                release.setdefault(i,c["release_turn"])
    stats = g.result()["stats"]
    qr = stats["qualifying"]
    grid = apply_drops(qr["order"],collision_drops(stats,list(range(22)),"Q",[]))
    return dict(track=t,seat=seat,delay=delay,spread=spread,release=release.get(seat),
                ms=qr["best_ms"][seat],grid=grid.index(seat)+1,attempts=g.lap_log[seat],
                valid=sum(x is not None for x in qr["best_ms"]))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("suite",choices=("wings","energy","queue","audit"))
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=8)
    args = p.parse_args()
    if args.suite=="queue":
        jobs = [(t,seat,d,spread) for spread in (0,4) for t in IDS for seat in (10,) for d in DELAYS]
        run(shared,jobs,args.output,args.workers)
    else:
        variants = ([(w,"normal") for w in WINGS] if args.suite=="wings" else [(None,m) for m in MODES])
        if args.suite=="audit":
            variants = [(None,"full")]
        jobs = [(t,i,w,m,q) for q in (True,False) for t in IDS for i in range(3) for w,m in variants]
        run(session,jobs,args.output,args.workers)
