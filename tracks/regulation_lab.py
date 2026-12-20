"""Race regulations and legal setup experiments. Keep the driver fixed across conditions."""
import argparse
from copy import deepcopy
from pathlib import Path
import json

from constructor import AERO_TRIAL, FIELDS, Machine
from direct import DirectRace
from grand_prix import LANES
from direct_lab import create, run
from game import IDS, FIRST_SEASON, GRIP19
from short_lab import simulate, PLANS
from traffic_lab import PackPilot
from workshop import PRESETS

# Only zero-cost setup fields. 仅调整免费调校项，同一车型、动力和硬件。
SETUPS = {
    "stock": (18,24,100,65,.60),
    "drag": (10,15,115,65,.60),
    "load": (24,34,115,65,.60),
    "floor": (18,26,115,65,.60),
    "firm": (18,26,115,71,.64),
}
WINGS = ((5,8),(10,15),(18,26),(24,34))
WING_GRID = {f"w{front}-{rear}-{pct}":(front,rear,pct,65,.60)
             for front,rear in WINGS for pct in (100,115)}
SUPPORT = {f"s{a}-{b}":(a,b,115,68,.60) for a,b in WINGS}
KEYS = (("front_wing","angle"),("rear_wing","angle"),("floor","load_pct"),
        ("suspension","stiffness"),("suspension","damping"))
RULES = {"original":(100,80),"previous":(112,100),
         "compact":(112,100),"mild":(110,100),"local":(110,80)}


def lane(row):
    entry,exit_pos,first,side,speed = row
    if speed!=80 or exit_pos-entry<=340:
        return row
    # 70 m for entry, 21 gaps of 9 m, 81 m for exit. 留足 22 个维修位及两端过渡。
    start = max(entry,min(-170,exit_pos-340))
    return start,start+340,start+70,side,speed


class CompactRace(DirectRace):
    lanes = {t:lane(row) for t,row in LANES.items()}

    def __init__(self,*args,physics=GRIP19,**kwargs):
        super().__init__(*args,physics=physics,**kwargs)


def compact(track,designs,q):
    if q:
        raise ValueError("use shared standard qualifying")
    return CompactRace(len(designs),0,designs,track=track,mode="short",aero_model=AERO_TRIAL)


def car(name):
    d = deepcopy(PRESETS[0])
    tuning = {**SETUPS,**WING_GRID,**SUPPORT}[name]
    for (section,key),x in zip(KEYS,tuning,strict=True):
        if not FIELDS[section][key][-1]:
            raise ValueError("hardware change")
        d[section][key] = x
    return Machine(d,aero_model=AERO_TRIAL).design


def race(job):
    t,rule,designs,roster = job
    factor,cap = RULES[rule]
    factory = compact if rule in ("compact","mild","local") else create
    row = simulate(t,factor,roster,cap=cap,driver=PackPilot,designs=[car(k) for k in designs],factory=factory)
    for c in row["cars"]:
        c["setup"] = designs[c["grid"]-1]
    return dict(row,rule=rule)


def lineup(seed,offset=0):
    from short_lab import entrants
    roster = entrants(seed)
    types = ("stock","drag","load","floor")
    # 每对车手共享同一调校和基础节奏。 Match setups and base pace before qualifying.
    pairs = sorted({(s,v) for s,_,v in roster})
    return roster,[types[(pairs.index((s,v))+offset)%4] for s,_,v in roster]


def qualify(job):
    t,seed,offset = job
    roster,names = lineup(seed,offset)
    times,grid = simulate(t,100,roster,q=True,driver=PackPilot,designs=[car(s) for s in names])
    return dict(track=t,seed=seed,grid=grid,times=times,roster=roster,names=names)


def qsolo(job):
    t,s = job
    times,_ = simulate(t,100,[("normal","base",106)],q=True,driver=PackPilot,designs=[car(s)])
    return dict(track=t,setup=s,ms=times[0])


def gridrace(job):
    q,rule,flip = job
    grid = q["grid"]
    rows = q["roster"]
    paired = {(s,v,len(PLANS[p])):p for s,p,v in rows}
    if flip:
        rows = [(s,paired[s,v,5-len(PLANS[p])],v) for s,p,v in rows]
    return dict(race((q["track"],rule,[q["names"][i] for i in grid],[rows[i] for i in grid])),
                grid=grid,flip=flip,seed=q["seed"])


def pole_trial(job):
    q,rule,plan = job
    pole = q["grid"][0]
    rows = q["roster"][:]
    style,old,pace = rows[pole]
    if len(PLANS[old])!=3:
        raise ValueError("expected a two-stop pole")
    rows[pole] = (style,plan,pace)
    return dict(gridrace((dict(q,roster=rows),rule,False)),pole_plan=plan)


def solo(track,rule,setup,plan):
    return track,rule,[setup],[("normal",plan,106)]


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("suite")
    parser.add_argument("output",type=Path)
    parser.add_argument("--workers",type=int,default=8)
    parser.add_argument("--grid",type=Path)
    parser.add_argument("--rules",nargs="+",choices=RULES,default=["original","previous"])
    parser.add_argument("--swap",action="store_true")
    args = parser.parse_args()
    func = race
    if args.suite=="q":
        func = qualify
        cases = [(t,7,0) for t in IDS]
    elif args.suite=="rotated":
        func = qualify
        cases = [(t,11,i%4) for i,t in enumerate(IDS)]
    elif args.suite=="qsolo":
        func = qsolo
        cases = [(t,s) for t in IDS for s in SETUPS]
    elif args.suite=="wings":
        func = qsolo
        cases = [(t,s) for t in IDS for s in WING_GRID]
    elif args.suite=="support-q":
        func = qsolo
        cases = [(t,s) for t in IDS for s in SUPPORT]
    elif args.suite=="support":
        cases = [solo(t,"compact",s,p) for t in IDS for s in SUPPORT for p in ("base","mhh")]
    elif args.suite=="floor-race":
        # 同样的 115% 组合已在首轮跑过。 Reuse identical 115% cases from the compact series.
        cases = [solo(t,"compact",s,p) for t in IDS for s,a in WING_GRID.items()
                 if a not in SETUPS.values() for p in ("base","mhh")]
    elif args.suite=="cross":
        cases = [solo(t,r,s,p) for r in ("original","previous","compact") for t in IDS[4:]
                 for s in ("stock","drag","load","floor") for p in ("base","mhh")]
    elif args.suite=="pole":
        if args.grid is None:
            parser.error("pole requires --grid")
        func = pole_trial
        grids = [json.loads(line) for line in args.grid.read_text().splitlines()]
        cases = [(q,r,p) for q in grids if q["track"] in ("barcelona","suzuka","spa")
                 for r in ("compact","mild") for p in ("base","reverse")]
    elif args.suite=="field":
        func = gridrace
        if args.grid is None:
            parser.error("field requires --grid")
        grids = [json.loads(line) for line in args.grid.read_text().splitlines()]
        if sorted(q["track"] for q in grids)!=sorted(IDS):
            raise ValueError("one shared qualifying per track")
        cases = [(q,r,args.swap) for r in args.rules for q in grids]
    elif args.suite=="screen":
        cases = [solo(t,r,s,p) for r in ("compact","mild","local") for t in FIRST_SEASON
                 for s in ("stock","drag","floor","load") for p in ("base","mhh")]
    elif args.suite=="baseline":
        cases = [solo(t,r,s,p) for r in ("original","previous") for t in FIRST_SEASON
                 for s in SETUPS for p in ("base","mhh")]
    else:
        parser.error("unknown suite")
    run(func,cases,args.output,args.workers)
