"""Validate paired race manifests before comparing the same starting slot."""
import json
from pathlib import Path
from itertools import product
import sys
from energy_probe import TARGET,POLICY
from wet_probe import GRID


def audit(root):
    def rows(name):
        return [json.loads(l) for l in (root/(name+".jsonl")).read_text().splitlines()]
    q = {(r["track"],r["mode"]):r["grid"] for r in rows("qual")}
    grids = {r["track"]:r["entries"] for r in rows("grids")}
    expected = {
        "lap":set(product(("monza","miami"),("off","all","fly"),("all","exit","duel"))),
        "wet":set(product(("monza","miami"),(False,True),("ww5","ww6","ww7","wwi"))),
        "lock":set(product(("miami","monza","shanghai","suzuka"),(False,True))),
        "stint":set(product((False,),(False,True),(2,7),("base","reverse","mhh","hmh"))) |
                set(product((True,),(False,),(2,),("ww5","ww6","ww7","wwi")))}
    for name,keys in expected.items():
        outputs = []
        for r in rows(name):
            t = r["track"]
            i = r.get("seat",2)
            cars = sorted(r["cars"],key=lambda c:c["grid"])
            if [c["grid"] for c in cars]!=list(range(1,23)):
                raise ValueError("invalid grid")
            c = cars[i]
            if name=="lap":
                key = t,r["mode"],r["policy"]
                grid = q[t,r["mode"]]
                if (grid!=r["entries"] or grid[i]!=TARGET or max(r["recovered"])>1000.00001
                        or sum(r["draw"])>12800.00001):
                    raise ValueError(("invalid energy run",key))
                for j,a in zip(grid,cars):
                    if a["style"]!=(r["policy"] if j==TARGET else POLICY[j%4]):
                        raise ValueError("changed energy policy")
                plans = ["base" if j%2==0 else "reverse" for j in grid]
            elif name=="lock":
                key = t,r["swap"]
                if r["entries"]!=grids[t] or grids[t][i]!=r["entry"]:
                    raise ValueError("setup comparison changed seat")
                plans = [("base","reverse","mhh")[j//3%3] for j in grids[t]]
            elif name=="wet":
                key = t,r["tread"],r["plan"]
                plans = list(GRID)
                plans[i] = r["plan"]
            else:
                key = r["wet"],r["soft"],i,r["plan"]
                group = ("ww6","ww5","w7","ww7","wwi") if r["wet"] else ("base","reverse","hmh","mhh")
                plans = [group[j%len(group)] for j in range(22)]
                plans[i] = r["plan"]
            keys.remove(key)
            if [a["plan"] for a in cars]!=plans:
                raise ValueError(("unmatched plans",key))
            clean = (c["status"]=="OK" and c["completed"]==12 and not c["hits"] and max(c["wear"])<1
                     and not any(e["seat"]==i for e in r["sanctions"]))
            outputs.append((key,i+1,c["place"],round(c["time"],3) if c["time"] else None,clean,
                            round(max(c["wear"]),4),len(r["sanctions"])))
        if keys:
            raise ValueError(("missing comparisons",keys))
        for key,*values in sorted(outputs):
            print(name,*key,*values)


if __name__=="__main__":
    audit(Path(sys.argv[1]))
