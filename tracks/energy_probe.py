"""Seat-controlled direct 22-car energy weekends."""
import argparse
from pathlib import Path
import json
from direct import DirectQ, DirectRace, ALLOWANCE
from direct_lab import run,inputs
from short_lab import simulate
from traffic_lab import PackPilot
from workshop import PRESETS
from weekend import apply_drops,collision_drops

TARGET = 6
TRACKS = ("miami","monza")
QUAL = ("all","fly","off")
POLICY = ("all","exit","pace","duel")
N = 22


class Pilot(PackPilot):
    def __init__(self,obs,style,plan,pace):
        super().__init__(obs,"normal",plan,pace)
        self.policy = style
        self.initial = obs["car"].get("allowance_kj",ALLOWANCE)

    def drive(self,obs):
        gas,wheel,boost,pit,q = super().drive(obs)
        c = obs["car"]
        mode = self.policy
        go = mode=="all"
        if "qualifying" in obs:
            go |= mode=="fly" and c["lap_type"]=="FLY" and c["attempts_left"]==1
        elif mode=="exit":
            go = c["v"]<55
        elif mode=="pace":
            go = c.get("allowance_kj",ALLOWANCE)>self.initial*(12-c["lap"])/12
        elif mode=="duel":
            go = c["lap"]>=10 or any(0<abs(o["s"]-c["s"])<40 and o["lane"]=="TRACK" for o in obs["cars"])
        return gas,wheel,int(gas>.7 and go),pit,q


def qualify(job):
    t,m = job
    g = DirectQ(N,0,[PRESETS[0]]*N,track=t,stage="Q",allowance=[ALLOWANCE]*N)
    g.sample_stride = 0
    bots = [Pilot(g.observe(i),m if i==TARGET else QUAL[i%3],"base",106) for i in range(N)]
    while not g.done:
        g.step({i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots) if g.driver_active(i)})
    stats = g.result()["stats"]
    q = stats["qualifying"]
    grid = apply_drops(q["order"],collision_drops(stats,list(range(N)),"Q",[]))
    return dict(track=t,mode=m,grid=grid,times=q["best_ms"],penalties=stats["penalties"],
                left=[c["allowance_kj"] for c in g.cars])


class Meter:
    def __init__(self,seat):
        self.seat = seat
        self.latest = 0
        self.left = None

    def sample(self,g):
        c = g.cars[self.seat]
        left = c.get("allowance_kj")
        if left is not None:
            if self.left is not None and left<self.left:
                self.latest = c["lap"]
            self.left = left

    def finish(self,g,bots):
        return dict(left=self.left,last_deploy=self.latest)


def race(job):
    q,policy,kind,*replacement = job
    grid = q["grid"][:]
    if kind=="mirror":
        grid.reverse()
    seat = grid.index(TARGET)
    start = [q["left"][i] for i in grid]
    if kind=="reset":
        start[seat] = ALLOWANCE
    def factory(t,designs,unused):
        return DirectRace(N,0,designs,track=t,mode="short",allowance=start if kind!="legacy" else None)
    roster = [(policy if i==TARGET else POLICY[i%4],"base" if i%2==0 else "reverse",106) for i in grid]
    if replacement:
        roster[seat] = (policy,replacement[0],106)
    r = simulate(q["track"],100,roster,driver=Pilot,observer=Meter(seat),factory=factory)
    return dict(r,mode=q["mode"],policy=policy,kind=kind,seat=seat,start=start,entries=grid)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--workers",type=int,default=8)
    p.add_argument("--stops",action="store_true")
    p.add_argument("--carry-check",action="store_true")
    a = p.parse_args()
    if a.carry_check:
        rows = [json.loads(l) for l in (a.root/"qual.jsonl").read_text().splitlines()]
        jobs = []
        for q in rows:
            if q["mode"]=="fly":
                for m in ("all","off"):
                    other = next(x for x in rows if x["track"]==q["track"] and x["mode"]==m)
                    left = q["left"][:]
                    left[TARGET] = other["left"][TARGET]
                    for policy in ("duel","all"):
                        jobs.append((dict(q,left=left),policy,"borrow-"+m))
        run(race,jobs,a.root/"carry.jsonl",a.workers)
        raise SystemExit
    if a.stops:
        rows = [json.loads(l) for l in (a.root/"qual.jsonl").read_text().splitlines()]
        jobs = [(q,p,"weekend",plan) for q in rows if q["mode"]=="off"
                for p in ("all","duel" if q["track"]=="miami" else "exit") for plan in ("mhh","reverse")]
        run(race,jobs,a.root/"stops.jsonl",a.workers)
        raise SystemExit
    a.root.mkdir()
    f = a.root/"qual.jsonl"
    run(qualify,[(t,m) for t in TRACKS for m in QUAL],f,a.workers)
    rows = sorted((json.loads(l) for l in f.read_text().splitlines()),key=lambda r:(r["track"],r["mode"]))
    jobs = [(q,p,"weekend") for q in rows for p in POLICY]
    for q in rows:
        if q["mode"]=="all":
            jobs.extend((q,p,k) for k in ("mirror","legacy") for p in POLICY)
            jobs.append((q,"all","reset"))
    run(race,jobs,a.root/"race.jsonl",a.workers)
