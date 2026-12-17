"""Rebuild the paired grid table, rejecting missing seats or mixed plans."""
from pathlib import Path
import json
import sys
from wet_probe import PLANS, GRID

ORIGINAL = set(PLANS)-{"w6","w9","i3"}
EXTRA = {"w6","w7","w8","w9","i3","wwi"}


def audit(root):
    results = {}
    repeated = set()
    for filename in ("originals","check","yas"):
        for line in (root/(filename+".jsonl")).read_text().splitlines():
            r = json.loads(line)
            seat,plan = r["seat"],r["plan"]
            key = r["track"],seat,r["tread"],plan
            if key in results:
                if key in repeated or key[:3]!=("miami",2,True) or plan not in ("w7","w8","wwi"):
                    raise ValueError(("duplicate",key))
                repeated.add(key)
            cars = sorted(r["cars"],key=lambda c:c["grid"])
            if [c["grid"] for c in cars]!=list(range(1,23)):
                raise ValueError("missing grid")
            for j,c in enumerate(cars):
                if c["plan"]!=(plan if j==seat else GRID[j]) or c["pace"]!=98:
                    raise ValueError(("unexpected opponent",key,j))
            c = cars[seat]
            stops = [round(x) for x in c["stop_laps"]]
            clean = (not c["hits"] and not any(e["seat"]==seat for e in r["sanctions"])
                     and c["completed"]==12 and c["status"]=="OK" and max(c["wear"])<1
                     and stops==[lap for lap,_ in PLANS[plan][1:]])
            row = c["place"],round(c["time"],3) if c["time"] else None,clean,len(r["sanctions"])
            if key in results and results[key]!=row:
                raise ValueError(("rerun differs",key))
            results[key] = row
    if len(repeated)!=3:
        raise ValueError("missing repeats")
    expected = {("miami",2,d,p) for p in PLANS for d in (True,False)}
    expected.update((t,i,True,p) for t,i in (("miami",7),("monza",2)) for p in EXTRA)
    expected.update(("abudhabi",2,True,p) for p in ("w6","w7","w8","wwi"))
    if set(results)!=expected:
        raise ValueError(expected.symmetric_difference(results))
    for (t,i,d,p),row in sorted(results.items()):
        print(t,i+1,"grooves" if d else "stock",p,*row)


if __name__=="__main__":
    audit(Path(sys.argv[1]))
