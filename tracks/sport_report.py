"""Validate paired race manifests before comparing the same starting slot."""
import json
from pathlib import Path
from itertools import product
from math import isclose, isfinite
import sys
from energy_probe import TARGET,POLICY
from wet_probe import GRID, PLANS as WET_PLANS
from short_lab import PLANS as DRY_PLANS
from multi_probe import MODES
from lock_probe import WINGS, setup
from workshop import PRESETS


def check_inputs(name,key,r,cars):
    # 按发车格复原实验输入。 Rebuild the frozen probe inputs in grid order.
    wet = name=="wet" or (name=="stint" and r["wet"])
    weather = "lasting" if wet else "dry"
    if r.get("weather",weather)!=weather:
        raise ValueError(("weather",key))
    for slot,car in enumerate(cars,1):
        style,design = "normal",PRESETS[0]
        if name=="lock":
            entry = r["entries"][slot-1]
            style = MODES[(entry//9+entry)%3]
            design = setup(0,WINGS[0 if r["swap"] and entry==r["entry"] else entry%3])
        if car.get("pace")!=(98 if wet else 106):
            raise ValueError(("pace",key,slot,car.get("pace")))
        if name!="lap" and car.get("style")!=style:
            raise ValueError(("style",key,slot))
        if "setup" in car or "weather" in r:
            if car.get("setup")!=json.loads(json.dumps(design)):
                raise ValueError(("setup",key,slot))


def grid_index(rows,key,field):
    index = {}
    for row in rows:
        k = key(row)
        grid = row[field]
        if k in index or sorted(grid)!=list(range(22)):
            raise ValueError(("duplicate or invalid source grid",k))
        index[k] = grid
    return index


def followed_plan(car):
    plan = car["plan"]
    if plan in ("ww5","ww6","ww7"):
        expected = [int(plan[-1])]
    else:
        spec = WET_PLANS[plan] if plan in WET_PLANS else DRY_PLANS[plan]
        expected = [lap for lap,_ in spec[1:]]
    actual = car["stop_laps"]
    return len(actual)==len(expected) and all(isclose(a,b,abs_tol=1e-6) for a,b in zip(actual,expected))


def audit(root):
    def rows(name):
        return [json.loads(l) for l in (root/(name+".jsonl")).read_text().splitlines()]
    q = grid_index(rows("qual"),lambda r:(r["track"],r["mode"]),"grid")
    grids = grid_index(rows("grids"),lambda r:r["track"],"entries")
    expected = {
        "lap":set(product(("monza","miami"),("off","all","fly"),("all","exit","duel"))),
        "wet":set(product(("monza","miami"),(False,True),("ww5","ww6","ww7","wwi"))),
        "lock":set(product(("miami","monza","shanghai","suzuka"),(False,True))),
        "stint":set(product((False,),(False,True),(2,7),("base","reverse","mhh","hmh"))) |
                set(product((True,),(False,),(2,),("ww5","ww6","ww7","wwi")))}
    for name,keys in expected.items():
        outputs = []
        conditions = {}
        for r in rows(name):
            t = r["track"]
            i = r.get("seat",2)
            cars = sorted(r["cars"],key=lambda c:c["grid"])
            if type(i)!=int or not 0<=i<22 or [c["grid"] for c in cars]!=list(range(1,23)):
                raise ValueError("invalid grid")
            c = cars[i]
            if name=="lap":
                key = t,r["mode"],r["policy"]
                grid = q[t,r["mode"]]
                if any(len(r[k])!=12 or not all(isfinite(x) and x>=0 for x in r[k]) for k in ("recovered","draw")):
                    raise ValueError(("invalid lap energy series",key))
                if (grid!=r["entries"] or grid[i]!=TARGET or max(r["recovered"])>1000.00001
                        or sum(r["draw"])>12800.00001):
                    raise ValueError(("invalid energy run",key))
                for j,a in zip(grid,cars):
                    if a["style"]!=(r["policy"] if j==TARGET else POLICY[j%4]):
                        raise ValueError("changed energy policy")
                plans = ["base" if j%2==0 else "reverse" for j in grid]
            elif name=="lock":
                key = t,r["swap"]
                target = next(j for j in grids[t] if j%3 and j//3%3!=2)
                if r["entries"]!=grids[t] or grids[t][i]!=r["entry"] or r["entry"]!=target:
                    raise ValueError("setup comparison changed seat")
                plans = [("base","reverse","mhh")[j//3%3] for j in grids[t]]
            elif name=="wet":
                key = t,r["tread"],r["plan"]
                if i!=2:
                    raise ValueError("wet comparison changed seat")
                plans = list(GRID)
                plans[i] = r["plan"]
            else:
                key = r["wet"],r["soft"],i,r["plan"]
                if t!="miami":
                    raise ValueError("stint comparison changed track")
                group = ("ww6","ww5","w7","ww7","wwi") if r["wet"] else ("base","reverse","hmh","mhh")
                plans = [group[j%len(group)] for j in range(22)]
                plans[i] = r["plan"]
            keys.remove(key)
            if [a["plan"] for a in cars]!=plans:
                raise ValueError(("unmatched plans",key))
            check_inputs(name,key,r,cars)
            group = key[:-1]
            fixed = (r.get("factor"),r.get("cap"),"weather" in r,tuple("setup" in a for a in cars))
            if conditions.setdefault(group,fixed)!=fixed:
                raise ValueError(("changed race inputs",key))
            clean = (c["status"]=="OK" and c["completed"]==12 and followed_plan(c) and not c["hits"] and max(c["wear"])<1
                     and not any(e["seat"]==i for e in r["sanctions"]))
            outputs.append((key,i+1,c["place"],round(c["time"],3) if c["time"] else None,clean,
                            round(max(c["wear"]),4),len(r["sanctions"])))
        if keys:
            raise ValueError(("missing comparisons",keys))
        for key,*values in sorted(outputs):
            print(name,*key,*values)


if __name__=="__main__":
    audit(Path(sys.argv[1]))
