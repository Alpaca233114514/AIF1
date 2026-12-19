"""Offline, fixed-grid 12-lap comparisons using the drivers in the current checkout."""
import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from direct import DirectRace
from direct_lab import inputs
from game import PLAY_TRACKS
from short_lab import Traffic
from traffic_lab import ExitPilot, PackPilot, ReferencePackPilot
from workshop import PRESETS

CASES = {**{f"solo{p}":[p] for p in (106,102,98)},
         "equal":[106]*22, "front":[106]+[102]*21, "near":[102,106]+[102]*20,
         "rear":[102]*21+[106], "clear":[98]*21+[106], "mixed":[98,106,102]*7+[98],
         "alternate":[102,106]+[102]*20}


def race(track,pace,alternate=False,reference=False):
    n = len(pace)
    g = DirectRace(n,0,[PRESETS[0]]*n,track=track,mode="short")
    g.sample_stride = 0
    driver = ReferencePackPilot if reference else PackPilot
    pilots = [(ExitPilot if alternate and i==1 else driver)(g.observe(i),"normal","base",p)
              for i,p in enumerate(pace)]
    traffic = Traffic(n)
    contacts = []
    start = {}
    attempts = []
    close = [0]*n
    longest = [0]*n
    following = [(-1,0)]*n
    snapshots = {}
    while not g.done:
        orders = {i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(pilots) if g.driver_active(i)}
        g.step(orders)
        for i,j in g.control.touching-traffic.active:
            contacts.append([g.turn,i,j])
        traffic.sample(g)
        if n==1:
            continue
        if g.turn==150 or g.turn%600==0:
            snapshots[g.turn] = [i+1 for i in traffic.order]
        # 按同一对手连续锁定计一次进攻。 Count persistent target selections, not control ticks.
        for i,b in enumerate(pilots):
            target = b.rival if i in orders and g.turn>150 else None
            if i in start and start[i][0]!=target:
                j,t = start.pop(i)
                attempts.append([i,j,t,g.turn])
            if target is not None and i not in start and g.cars[target]["s"]>g.cars[i]["s"]:
                start[i] = target,g.turn
        if g.turn<=150 or g.turn%10:
            continue
        ahead = None
        for i in traffic.order:
            c = g.cars[i]
            if g.turn-traffic.last[i]<=30 or c.get("ghost"):
                following[i] = -1,0
                continue
            if ahead is not None and 0<g.cars[ahead]["s"]-c["s"]<=c["v"] and c["v"]>20:
                old,seconds = following[i]
                following[i] = ahead,seconds+1 if old==ahead else 1
                longest[i] = max(longest[i],following[i][1])
                close[i] += 1
            else:
                following[i] = -1,0
            ahead = i
    attempts.extend([i,j,t,g.turn] for i,(j,t) in start.items())
    result = g.result()
    stats = result["stats"]
    order = sorted(range(n),key=lambda i:-result["score"][i])
    fields = "completed classified adjusted_time finish stops flag reason best_lap".split()
    return dict(track=track,pace=pace,alternate=alternate,reference=reference,
                controller="reference" if reference else "pack-gap-1",
                physics=g.physics,turn=g.turn,order=[i+1 for i in order],
                cars=[{k:c.get(k) for k in fields} for c in stats["cars"]],
                passes=traffic.moves,attempts=attempts,close=close,longest=longest,
                contacts=contacts,hits=traffic.hits,penalties=stats["penalties"],snapshots=snapshots)


def run(folder,cases,workers,reference=False):
    folder.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(workers) as pool:
        jobs = {}
        for name,pace in cases.items():
            for track in PLAY_TRACKS:
                dest = folder/f"{name}-{track}.json"
                if dest.exists():
                    data = json.loads(dest.read_text(encoding="utf8"))
                    if (data["track"]!=track or data["pace"]!=pace or data.get("reference",False)!=reference
                            or data.get("alternate",False)!=(name=="alternate")):
                        raise ValueError(f"Different probe settings in {dest}. Choose a fresh directory.")
                else:
                    jobs[pool.submit(race,track,pace,name=="alternate",reference)] = dest
        for job in as_completed(jobs):
            data = job.result()
            with jobs[job].open("x",encoding="utf8") as out:
                json.dump(data,out,separators=(",",":"))
            print(jobs[job].stem,data["order"][0],len(data["passes"]),flush=True)


def summarize(folder):
    for name,pace in CASES.items():
        for track in PLAY_TRACKS:
            d = json.loads((folder/f"{name}-{track}.json").read_text(encoding="utf8"))
            n = len(pace)
            if (d["track"]!=track or d["pace"]!=pace or d["physics"]!="grip-19"
                    or d.get("alternate",False)!=(name=="alternate") or
                    sorted(d["order"])!=list(range(1,n+1)) or len(d["cars"])!=n):
                raise ValueError((name,track))
            passed,beaten = [0]*n,[0]*n
            for m in d["passes"]:
                if not (150<m["turn"]<=m["confirmed"]-20 and m["by"]!=m["over"]):
                    raise ValueError(m)
                passed[m["by"]] += 1
                beaten[m["over"]] += 1
            locks = [0]*n
            for i,j,start,end in d["attempts"]:
                if end-start>=5:
                    locks[i] += 1
            for i,c in enumerate(d["cars"]):
                yield dict(case=name,track=track,grid=i+1,pace=pace[i],
                           rank15s=d["snapshots"].get("150",[1]).index(i+1)+1,
                           rank=d["order"].index(i+1)+1,passes=passed[i],passed_by=beaten[i],
                           targets_05s=locks[i],close_s=d["close"][i],longest_s=d["longest"][i],
                           hits=d["hits"][i],tickets=sum(p["seat"]==i for p in d["penalties"]),**c)


if __name__=="__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder",type=Path)
    cli.add_argument("--cases",nargs="+",choices=CASES,default=list(CASES))
    cli.add_argument("--csv",type=Path)
    cli.add_argument("--workers",type=int,default=8)
    cli.add_argument("--reference",action="store_true",help="use the original PackPilot for comparisons")
    args = cli.parse_args()
    if args.csv:
        rows = list(summarize(args.folder))
        with args.csv.open("x",newline="",encoding="utf8") as out:
            writer = csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        run(args.folder,{k:CASES[k] for k in args.cases},args.workers,args.reference)
