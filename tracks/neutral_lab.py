"""Opt-in neutralisation scenarios. No changes to the normal weekend or driving controller."""
import argparse
from functools import partial
from pathlib import Path

from direct_lab import run
from game import IDS
from regulation_lab import CompactRace, AERO_TRIAL, car
from short_lab import simulate
from traffic_lab import PackPilot

# The clock belongs to race control only. 车手只读当前旗语，不提供未来事件。
class EventRace(CompactRace):
    def __init__(self,track,designs,q,*,event):
        if q:
            raise ValueError("race only")
        super().__init__(len(designs),0,designs,track=track,mode="short",aero_model=AERO_TRIAL)
        self.incident = event
        self.start = None
        self.end = None
        self.trigger = None

    def step(self,orders):
        if self.incident and self.trigger is None and max(c["s"] for c in self.cars)>=self.incident*self.length:
            self.trigger = self.turn
        active = self.trigger is not None and self.turn-self.trigger<550
        self.control.course_hold = active
        was = self.control.vsc
        result = super().step(orders)
        if not was and self.control.vsc:
            self.start = self.turn
        if was and not self.control.vsc:
            self.end = self.turn
        return result


class PitCall(PackPilot):
    def __init__(self,obs,style,plan,pace):
        self.policy = plan
        self.call = None
        super().__init__(obs,style,{"flex":"base","single":"base","rescue":"base"}.get(plan,plan),pace)

    def strategy(self,obs):
        c = obs["car"]
        if (self.policy=="rescue" and self.call is None and c["stops"]==1
                and obs["control"]["flag"]=="VSC" and c["lap"]==8
                and 380<c["pit"]["entry_distance"]<1100 and c["lane"]=="TRACK"):
            self.call = (obs["turn"],8)
            self.plan = (2,(5,3),(8,2))
        if (self.policy in ("flex","single") and self.call is None and not c["stops"]
                and obs["control"]["flag"]=="VSC" and c["lap"] in (3,4)
                and 380<c["pit"]["entry_distance"]<1100 and c["lane"]=="TRACK"):
            lap = c["lap"]
            self.call = (obs["turn"],lap)
            self.plan = (2,(lap,3))
            if self.policy=="flex":
                self.plan += ((lap+4,3),)
        return super().strategy(obs)


class Record:
    def sample(self,g):
        pass

    def finish(self,g,bots):
        return dict(trigger=g.trigger,start=g.start,end=g.end,calls=[b.call for b in bots])


def drive(track,event,names,roster):
    r = simulate(track,112,roster,cap=100,driver=PitCall,observer=Record(),
                 designs=[car(n) for n in names],factory=partial(EventRace,event=event))
    return dict(r,event=event)


def field(job):
    q,event,policy = job
    names = [q["names"][i] for i in q["grid"]]
    roster = [q["roster"][i] for i in q["grid"]]
    s,_,pace = roster[7]
    roster[7] = (s,policy,pace)
    return drive(q["track"],event,names,roster)


def solo(job):
    t,event,p = job
    return drive(t,event,["floor"],[("normal",p,106)])


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=8)
    p.add_argument("--grid",type=Path)
    p.add_argument("--reverse",action="store_true")
    p.add_argument("--late-stop",action="store_true")
    args = p.parse_args()
    if args.late_stop and (args.reverse or not args.grid):
        p.error("--late-stop requires --grid alone")
    if args.grid:
        import json
        grids = [json.loads(line) for line in args.grid.read_text().splitlines()]
        if sorted(q["track"] for q in grids)!=sorted(IDS):
            p.error("one shared grid per track required")
        trials = [(2.70,"reverse")] if args.reverse else [(2.70,"flex"),(2.70,"base"),(0,"base"),(0,"mhh")]
        if args.late_stop:
            trials = [(7.70,"rescue"),(7.70,"base")]
        run(field,[(q,e,s) for e,s in trials for q in grids],args.output,args.workers)
    elif args.reverse:
        p.error("--reverse requires --grid")
    else:
        run(solo,[(t,event,s) for event in (2.70,0,3.70,2.10) for t in IDS
              for s in ("base","reverse","flex","single","mhh")],args.output,args.workers)
