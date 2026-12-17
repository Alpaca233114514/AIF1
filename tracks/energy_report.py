"""Reconcile energy transfer, classify controls and report only same-grid comparisons."""
from pathlib import Path
import json
import sys
from itertools import product
from energy_probe import TRACKS, QUAL, POLICY, TARGET, N, ALLOWANCE


def load(root):
    def read(name):
        return [json.loads(row) for row in (root/(name+".jsonl")).read_text().splitlines()]
    q = {}
    for r in read("qual"):
        key = r["track"],r["mode"]
        if (key in q or sorted(r["grid"])!=list(range(N)) or len(r["left"])!=N
                or not all(0<=x<=ALLOWANCE for x in r["left"]) or None in r["times"]):
            raise ValueError(("incomplete Q",key))
        q[key] = r
    if set(q)!=set(product(TRACKS,QUAL)):
        raise ValueError("missing Q")
    expected = set(product(TRACKS,QUAL,["weekend"],POLICY))
    expected.update(product(TRACKS,["all"],["mirror","legacy"],POLICY))
    expected.update(product(TRACKS,["all"],["reset"],["all"]))
    expected.update(product(TRACKS,["fly"],["borrow-all","borrow-off"],["duel","all"]))
    results = {}
    for r in read("race")+read("carry"):
        t,m,k,p = key = r["track"],r["mode"],r["kind"],r["policy"]
        if key not in expected:
            raise ValueError(("duplicate or unexpected",key))
        expected.remove(key)
        qr = q[t,m]
        grid = qr["grid"][::-1] if k=="mirror" else qr["grid"]
        i = grid.index(TARGET)
        start = [qr["left"][j] for j in grid]
        if k.startswith("borrow-"):
            start[i] = q[t,k.split("-")[1]]["left"][TARGET]
        if k=="reset":
            start[i] = ALLOWANCE
        cars = sorted(r["cars"],key=lambda c:c["grid"])
        if (r["seat"]!=i or r["entries"]!=grid or start!=r["start"]
                or [c["grid"] for c in cars]!=list(range(1,N+1))):
            raise ValueError(("wrong carry or grid",key))
        for j,c in zip(grid,cars):
            if (c["style"]!=(p if j==TARGET else POLICY[j%4]) or c["pace"]!=106
                    or c["plan"]!=("reverse" if j%2 else "base")):
                raise ValueError(("unmatched pilot",key,j))
        target = cars[i]
        if k!="legacy" and not 0<=r["left"]<=start[i]:
            raise ValueError(("invalid energy balance",key))
        if k=="legacy" and (r["left"] is not None or r["last_deploy"]):
            raise ValueError("legacy meter enabled")
        clean = (target["completed"]==12 and target["status"]=="OK" and not target["hits"]
                 and not any(s["seat"]==i for s in r["sanctions"]) and max(target["wear"])<1
                 and target["stop_laps"]==[5.])
        results[key] = (i+1,target["place"],round(target["time"],3) if target["time"] else None,
                        clean,r["last_deploy"],round(start[i]-r["left"]) if k!="legacy" else None,
                        len(r["sanctions"]))
    if expected:
        raise ValueError(("missing races",len(expected)))
    for t in TRACKS:
        if results[t,"all","legacy","pace"]!=results[t,"all","legacy","all"]:
            raise ValueError("negative control diverged")
    return q,results


def stops(root,q):
    rows = [json.loads(l) for l in (root/"stops.jsonl").read_text().splitlines()]
    expected = {(t,p,s) for t in TRACKS for p in ("all","duel" if t=="miami" else "exit")
                for s in ("reverse","mhh")}
    for r in rows:
        t,i,p = r["track"],r["seat"],r["policy"]
        cars = sorted(r["cars"],key=lambda c:c["grid"])
        target = cars[i]
        plan = target["plan"]
        qr = q[t,"off"]
        if (r["entries"]!=qr["grid"] or r["entries"][i]!=TARGET or len(cars)!=N
                or r["start"]!=[qr["left"][j] for j in r["entries"]]):
            raise ValueError("unmatched stop trial")
        for car,j in zip(cars,r["entries"]):
            if j!=TARGET and (car["style"]!=POLICY[j%4] or car["plan"]!=("reverse" if j%2 else "base")):
                raise ValueError("changed stop opponent")
        expected.remove((t,p,plan))
        print(t,i+1,p,plan,target["place"],round(target["time"],3),target["hits"],
              sum(e["seat"]==i for e in r["sanctions"]),target["stop_laps"])
    if expected:
        raise ValueError(expected)


if __name__=="__main__":
    q,r = load(Path(sys.argv[1]))
    for key,row in sorted(q.items()):
        print(*key,row["grid"].index(TARGET)+1,row["times"][TARGET],round(row["left"][TARGET]))
    for key,row in sorted(r.items()):
        print(*key,*row)
    stops(Path(sys.argv[1]),q)
