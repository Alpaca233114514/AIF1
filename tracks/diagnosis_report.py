"""Audit matched races and assemble the offline telemetry viewer."""
import argparse
import json
from pathlib import Path
from statistics import mean

from game import IDS, FIRST_SEASON
from ladder_rules import points
from pit_diagnosis import partition


def summary(folder):
    def load(name,size):
        rows = [json.loads(line) for line in (folder/(name+".jsonl")).read_text("utf8").splitlines()]
        if len(rows)!=size:
            raise ValueError(name)
        return rows

    def races(name,size):
        rows = load(("scored-" if name in ("gp","gp-pass") else "confirmed-")+name,size)
        for r in rows:
            if (not all(c["status"]=="OK" for c in r["cars"]) or
                    points([c.copy() for c in r["cars"]],r["mode"])!=r["cars"]):
                raise ValueError("invalid result: "+name)
        return rows

    old,new = races("base",32),races("pass",32)
    before,after = races("gp",8),races("gp-pass",8)
    pilots = races("memory",16)
    stops = races("pit",16)
    def win2(r):
        return r["plans"][r["cars"][0]["grid"]-1]=="two"
    def match(rows,track,roster):
        row, = [r for r in rows if r["track"]==track and r["roster"]==roster]
        return row
    def lookup(track):
        a = match(old,track,["100","106"])
        b = match(new,track,["100","pass106"])
        for r in (a,b):
            if any(c["stop_laps"]!=[5.] for c in r["cars"]):
                raise ValueError("pit schedule changed")
        def margin(r):
            return round((r["cars"][1]["time"]-r["cars"][0]["time"])*
                         (1 if r["cars"][0]["grid"]==2 else -1),3)
        return dict(track=track,old=margin(a),new=margin(b),contacts=b["contacts"],
                    passes=sum(e["kind"]=="track" and e["seat"]==1 for e in b["events"]))

    pole = {}
    for rows,fixed,label in ((old,"109.5","original"),(pilots,"pass109.5","passing")):
        prior = [r for r in load("feedback-matched",24) if len(r["cars"])==2]
        for reverse in (False,True):
            wins = 0
            for r in prior:
                order = [c["pilot"]=="fixed" for c in sorted(r["cars"],key=lambda c:c["grid"],reverse=reverse)]
                x, = [x for x in rows if x["track"]==r["track"] and fixed in x["roster"]
                      and [s==fixed for s in x["roster"]]==order]
                if not reverse and rows is old and [c["time"] for c in x["cars"]]!=[c["time"] for c in r["cars"]]:
                    raise ValueError("not the same baseline")
                wins += x["cars"][0]["grid"]==(2 if reverse else 1)
            pole[label+("_reversed" if reverse else "_as_qualified")] = wins
    cost = {}
    for name,size in (("pit-cost",88),("pit-cost-pace",88),("pit-gp-complete",8),("pit-distance",16)):
        rows = load(name,size)
        if any(not c["ok"] for c in rows):
            raise ValueError("invalid pit schedule")
        for track,mode in sorted(set((c["track"],str(c["mode"])) for c in rows)):
            g = {c["plan"]:c for c in rows if c["track"]==track and str(c["mode"])==mode}
            one,two = g["base"],g["two"]
            gap = [min(c["time"] for c in g.values() if len(c["stop_laps"])==n) for n in (1,2)]
            cost.setdefault(track,{})["fast" if name=="pit-cost-pace" else mode] = dict(
                partition(one,two),best_gap=gap[1]-gap[0],laps=one["completed"])
    return dict(pole=pole,margin=[lookup(k) for k in IDS],cost=cost,
                gp={k:[sum(win2(x) for x in grid if x["track"]==k) for grid in (before,after)]
                    for k in FIRST_SEASON},two_short=sum(map(win2,stops)),
                average_net=mean(t["short"]["net"] for t in cost.values()))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    data = summary(args.folder)
    print(data["pole"],data["gp"],data["average_net"],data["two_short"])
    for tag in ("original","passing"):
        data[tag] = json.loads((args.folder/"pass-example"/(tag+".json")).read_text("utf8"))
    tpl = Path(__file__).with_suffix(".html").read_text("utf8")
    with args.output.open("x",encoding="utf8") as out:
        out.write(tpl.replace("RACE_DATA",json.dumps(data).replace("<",r"\u003c")))
