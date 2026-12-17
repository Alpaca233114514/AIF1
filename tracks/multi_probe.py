"""Paired 22-car runs with fixed setups, seats and public-control drivers."""
import argparse
import json
from unittest.mock import patch
import physics
from pathlib import Path
from direct_lab import run, create, inputs
from dominance_probe import Trial, setup, IDS
from traffic_lab import PackPilot
from short_lab import simulate
from workshop import PRESETS

original = physics.control
MODES = ("normal","full","reserve")
TRACKS = ("monza","shanghai","miami","suzuka")


class Pilot(PackPilot):
    def __init__(self,obs,style,plan,pace):
        super().__init__(obs,"normal",plan,pace)
        self.policy = style

    def drive(self,obs):
        pedal,steer,boost,pit,q = super().drive(obs)
        c = obs["car"]
        mode = self.policy
        if mode=="full":
            boost = int(pedal>.7)
        if mode=="reserve":
            boost = int(pedal>.7 and (c["energy_kj"]>300 or c["lap"]>=12 or
                        any(0<o["s"]-c["s"]<55 and o.get("lane")=="TRACK" for o in obs["cars"])))
        return pedal,steer,boost,pit,q


def race(job):
    track,rotation,*challenge = job
    roster = [(MODES[(i+rotation)%3] if i<21 else "normal",
               ("base","reverse","mhh","base")[i//3%4],106) for i in range(22)]
    if challenge:
        seat,plan = challenge
        roster[seat] = (roster[seat][0],plan,106)
    designs = [setup(0,((10,15),(18,26),(5,8))[i//3%3]) for i in range(22)]
    result = simulate(track,100,roster,driver=Pilot,designs=designs)
    return dict(result,rotation=rotation,challenge=challenge)


def pursuit(game,i,previous,active,target,request,yellow,c):
    response = original(game,i,previous,active,target,request,yellow,c)
    c["straight"] = bool(c["straight"] and c["attack_ticks"])
    return response


def chase(job):
    with patch.object(physics,"control",pursuit):
        return race(job)


def weekend_field(job):
    track,reverse = job
    cars = [setup(0,((10,15),(18,26),(5,8))[i%3]) for i in range(22)]
    # 独立轮换放电和停站，配对保留同一次排位。 Permute energy separately from stops.
    roster = [(MODES[(i//9+i)%3],("base","reverse","mhh")[i//3%3],106) for i in range(22)]
    times,grid = simulate(track,100,roster,q=True,driver=Pilot,designs=cars)
    if reverse:
        grid = grid[::-1]
    result = simulate(track,100,[roster[i] for i in grid],driver=Pilot,designs=[cars[i] for i in grid])
    return dict(result,entries=grid,times=times,reverse=reverse)


def rotate_field(job):
    f,shift = job
    grid = f["entries"]
    roster = [(MODES[(i//9+i+shift)%3],("base","reverse","mhh")[i//3%3],106) for i in grid]
    designs = [setup(0,((10,15),(18,26),(5,8))[i%3]) for i in grid]
    result = simulate(f["track"],100,roster,driver=Pilot,designs=designs)
    return dict(result,entries=grid,shift=shift,reverse=f["reverse"])


def queue(job):
    track,spread,delay,legacy = job
    g = create(track,[PRESETS[0]]*22,True,legacy_timing=legacy)
    g.sample_stride = 0
    bots = [Trial(g.observe(i),delay=delay if i==10 else i*spread) for i in range(22)]
    while not g.done:
        g.step({i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots) if g.driver_active(i)})
    stats = g.result()["stats"]
    return dict(track=track,spread=spread,delay=delay,logs=g.lap_log,
                order=stats["qualifying"]["order"],penalties=stats["penalties"])


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("suite",choices=("race","chase","queue","countback","pit","field","repeat","rotate"))
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=10)
    args = p.parse_args()
    if args.suite=="rotate":
        fields = [json.loads(s) for s in args.output.with_name("multi-field.jsonl").read_text().splitlines()]
        run(rotate_field,[(f,r) for f in fields for r in (1,2)],args.output,args.workers)
    elif args.suite=="repeat":
        run(race,[(t,r,1,"reverse") for t in TRACKS for r in (1,2)],args.output,args.workers)
    elif args.suite=="field":
        run(weekend_field,[(t,r) for t in TRACKS for r in (False,True)],args.output,args.workers)
    elif args.suite=="pit":
        run(race,[(t,0,i,p) for t in TRACKS for i,p in ((1,"early"),(1,"reverse"),(0,"reverse"))],args.output,args.workers)
    elif args.suite in ("race","chase"):
        run(chase if args.suite=="chase" else race,[(t,r) for t in TRACKS for r in range(3)],args.output,args.workers)
    else:
        run(queue,[(t,s,d,args.suite=="queue") for t in IDS for s in (0,4) for d in (0,55)],args.output,args.workers)
