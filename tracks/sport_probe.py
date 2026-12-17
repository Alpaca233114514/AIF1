"""Frozen grids for lap recharge, wet tyre freedom and setup lock counterfactuals."""
import argparse
import json
from pathlib import Path
from direct import DirectRace
from direct_lab import run
from energy_probe import Pilot, POLICY, TARGET
from short_lab import simulate
from surface import SurfaceRace
from surface_lab import TreadRace
from wet_probe import GRID, Pilot as RainPilot, PLANS
from constructor import AERO_TRIAL


class Meter:
    def __init__(self,i):
        self.i = i
        self.laps = [0.]*12
        self.regen = [0.]*12
        self.lap = 0

    def sample(self,g):
        c = g.cars[self.i]
        if self.lap<12:
            self.laps[self.lap] += .1*c["deployment_kw"]
            self.regen[self.lap] += .1*c["regen_kw"]
            self.lap = c["completed"]

    def finish(self,g,bots):
        return dict(draw=self.laps,recovered=self.regen)


def lap(job):
    q,p = job
    grid = q["grid"]
    seat = grid.index(TARGET)
    def factory(t,designs,unused):
        return DirectRace(22,0,designs,track=t,mode="short",recharge=True)
    roster = [(p if i==TARGET else POLICY[i%4],"base" if i%2==0 else "reverse",106) for i in grid]
    r = simulate(q["track"],100,roster,driver=Pilot,observer=Meter(seat),factory=factory)
    return dict(r,mode=q["mode"],seat=seat,policy=p,entries=grid)


class WetPilot(RainPilot):
    def __init__(self,obs,style,plan,pace):
        super().__init__(obs,style,"w7",pace)
        self.plan = {"ww5":(6,(5,6)),"ww6":(6,(6,6)),"ww7":(6,(7,6))}.get(plan,PLANS.get(plan))


def wet(job):
    t,plan,tread = job
    def factory(track,designs,q):
        return (TreadRace if tread else SurfaceRace)(22,0,designs,track=t,mode="short",
                                                     weather="lasting",aero_model=AERO_TRIAL)
    grid = list(GRID)
    grid[2] = plan
    r = simulate(t,100,[("normal",p,98) for p in grid],driver=WetPilot,factory=factory)
    return dict(r,plan=plan,tread=tread)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    args = p.parse_args()
    rows = [json.loads(line) for line in (args.root/"qual.jsonl").read_text().splitlines()]
    run(wet,[(t,p,v) for v in (True,False) for t in ("miami","monza")
             for p in ("ww5","ww6","ww7","wwi")],args.root/"wet.jsonl",8)
    run(lap,[(q,p) for q in rows for p in ("all","duel","exit")],args.root/"lap.jsonl",8)
