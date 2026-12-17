"""Validate complete paired fields and print data for MULTI.md."""
import json
import sys
from itertools import product
from pathlib import Path
from statistics import mean
from multi_probe import TRACKS, MODES, IDS
from qualifying import rank_laps
from weekend import apply_drops, collision_drops


def read(root,name,keys,key):
    rows = {}
    for line in (root/f"multi-{name}.jsonl").read_text().splitlines():
        row = json.loads(line)
        k = key(row)
        if k in rows:
            raise ValueError(("duplicate",name,k))
        rows[k] = row
    if set(rows)!=set(keys):
        raise ValueError(("incomplete",name))
    return rows


def check(root):
    changed = seats = 0
    positions = {}
    for new,name in enumerate(("q","countback")):
        rows = read(root,name,product(IDS,(0,4),(0,55)),lambda r:(r["track"],r["spread"],r["delay"]))
        for k,r in rows.items():
            order,best = rank_laps(r["logs"],list(range(22)),countback=new)
            if order!=r["order"] or len(best)!=22:
                raise ValueError(("wrong Q",k))
            grid = apply_drops(order,collision_drops(r,list(range(22)),"Q",[]))
            positions[(new,)+k] = grid.index(10)+1
            if new:
                old = baseline[k]
                if r["logs"]!=old["logs"] or r["penalties"]!=old["penalties"]:
                    raise ValueError(("driving changed",k))
                changed += order!=old["order"]
                seats += sum(a!=b for a,b in zip(order,old["order"]))
        if not new:
            baseline = rows
    print("Q changed sessions, raw slots",changed,seats)
    for s,d in product((0,4),(0,55)):
        print(s,d,[mean(positions[new,t,s,d] for t in IDS) for new in range(2)])
    print("Barcelona",[(k,v) for k,v in positions.items() if k[1]=="barcelona"])
    for name in ("race","chase","pit"):
        fields = (read(root,name,product(TRACKS,((1,"early"),(1,"reverse"),(0,"reverse"))),
                       lambda r:(r["track"],tuple(r["challenge"]))) if name=="pit" else
                  read(root,name,product(TRACKS,range(3)),lambda r:(r["track"],r["rotation"])))
        all_cars = []
        for k,r in sorted(fields.items()):
            cars = sorted(r["cars"],key=lambda c:c["grid"])
            if [c["grid"] for c in cars]!=list(range(1,23)):
                raise ValueError(("bad grid",k))
            for i,c in enumerate(cars):
                plan = ("base","reverse","mhh","base")[i//3%4]
                if name=="pit" and i==k[1][0]:
                    plan = k[1][1]
                mode = MODES[(i+r["rotation"])%3] if i<21 else "normal"
                if c["plan"]!=plan or c["style"]!=mode:
                    raise ValueError(("wrong entrant",k,i))
            all_cars.extend(cars)
            if name=="pit" or (name=="race" and k[1]==0):
                a,b = cars[:2]
                print(k,a["place"],b["place"],round(b["time"]-a["time"],3),
                      a["hits"]+b["hits"],sum(e["seat"]<2 for e in r["sanctions"]))
        print(name,"pole, moves, sanctions, car contacts, unfinished",
              sum(c["grid"]==1 and c["place"]==1 for c in all_cars),
              sum(len(r["moves"]) for r in fields.values()),
              sum(len(r["sanctions"]) for r in fields.values()),
              sum(c["hits"] for c in all_cars),sum(c["completed"]!=12 for c in all_cars))
        print("points",[sum(c["points"] for c in all_cars if c["grid"]<22 and c["style"]==m) for m in MODES])
    repeat = read(root,"repeat",product(TRACKS,(1,2)),lambda r:(r["track"],r["rotation"]))
    base = read(root,"race",product(TRACKS,range(3)),lambda r:(r["track"],r["rotation"]))
    for k,r in sorted(repeat.items()):
        cars = sorted(r["cars"],key=lambda c:c["grid"])
        before = sorted(base[k]["cars"],key=lambda c:c["grid"])
        if len(cars)!=22 or r["challenge"]!=[1,"reverse"]:
            raise ValueError(("wrong challenge",k))
        for i,(c,b) in enumerate(zip(cars,before)):
            if (c["grid"]!=i+1 or c["style"]!=b["style"] or c["pace"]!=b["pace"]
                    or c["plan"]!=("reverse" if i==1 else b["plan"])):
                raise ValueError(("unmatched controls",k,i))
        a,b = cars[:2]
        print("repeat",k,a["place"],b["place"],round(b["time"]-a["time"],3),
              a["hits"]+b["hits"],sum(e["seat"]<2 for e in r["sanctions"]))
    pairs = read(root,"field",product(TRACKS,(False,True)),lambda r:(r["track"],r["reverse"]))
    for t in TRACKS:
        f,m = pairs[t,False],pairs[t,True]
        if (sorted(f["entries"])!=list(range(22)) or f["entries"]!=m["entries"][::-1]
                or f["times"]!=m["times"]):
            raise ValueError(("unmatched Q",t))
        for r in (f,m):
            win, = [c for c in r["cars"] if c["place"]==1]
            seat = win["grid"]-1
            print("field",t,r["reverse"],"Q pole entry",f["entries"][0],
                  "winner entry",r["entries"][seat],"grid",seat+1,win["style"],win["plan"],
                  "hits",win["hits"],"penalties",sum(e["seat"]==seat for e in r["sanctions"]))
    rotated = read(root,"rotate",product(TRACKS,(False,True),(1,2)),
                   lambda r:(r["track"],r["reverse"],r["shift"]))
    from collections import Counter
    for rev in (False,True):
        wins,plans,wing,points = Counter(),Counter(),Counter(),Counter()
        for t in TRACKS:
            f = pairs[t,rev]
            winners = []
            for shift,r in enumerate((f,rotated[t,rev,1],rotated[t,rev,2])):
                if r["entries"]!=f["entries"] or sorted(c["grid"] for c in r["cars"])!=list(range(1,23)):
                    raise ValueError(("grid drift",t,rev,shift))
                for c in r["cars"]:
                    i = f["entries"][c["grid"]-1]
                    if c["style"]!=MODES[(i//9+i+shift)%3] or c["plan"]!=("base","reverse","mhh")[i//3%3]:
                        raise ValueError(("unmatched policy",t,rev,shift,i))
                    points[c["style"]] += c["points"]
                    if c["place"]==1:
                        winners.append(c["grid"])
                        wins[c["style"]] += 1
                        plans[c["plan"]] += 1
                        wing[(10,18,5)[i%3]] += 1
            print("winner grids",rev,t,winners)
        print("mixed",rev,dict(wins),dict(points),dict(plans),dict(wing))


if __name__=="__main__":
    check(Path(sys.argv[1]))
