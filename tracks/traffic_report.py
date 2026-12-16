"""Rebuild an offline field comparison from complete paired runs."""
from collections import Counter
import json
from pathlib import Path
from statistics import mean
import argparse

from short_report import CIRCUITS, STYLES, two
from short_lab import PLANS
from traffic_lab import allocation


def load(base,key):
    return [json.loads(row) for row in (base/(key+".jsonl")).read_text(encoding="utf8").splitlines()]


def index(r):
    return r["seed"],r["version"],sum(map(two,r["cars"])),r["track"]


def audit(base):
    grids = {(q["seed"],q["track"]):q for q in load(base,"short-q")+
             [r["qualifying"] for r in load(base,"short-repeat")]}
    old = {r["track"]:r for r in load(base,"short-field") if r["factor"]==112}
    rows = {}
    for name in ("base","exit","pack","window","early","validation","corridor"):
        for r in load(base,"traffic-"+name):
            key = index(r)
            seed,version,n,t = key
            q = grids[seed,t]
            if key in rows or q["grid"]!=r["grid"] or sorted(q["grid"])!=list(range(22)):
                raise ValueError(("duplicate or mismatched grid",key))
            ordered = sorted(r["cars"],key=lambda c:c["grid"])
            if (len(ordered)!=22 or r["factor"]!=112 or r["cap"]!=(60 if t=="monaco" else 100)
                    or sum(c["points"] for c in ordered)!=36):
                raise ValueError(("settings or classification",key))
            roster = allocation(q,n)
            for i,c in enumerate(ordered):
                if (c["grid"]!=i+1 or roster[q["grid"][i]]!=(c["style"],c["plan"],c["pace"])
                        or c["status"]!="OK" or c["completed"]!=12 or len(c["laps"])!=12):
                    raise ValueError(("incomplete or changed entrant",key,i))
                stops = c["stop_laps"]
                plan = PLANS[c["plan"]]
                if len(stops)!=len(plan)-1 or stops[0]!=plan[1][0]:
                    raise ValueError(("wrong stint",key,i,stops))
                if two(c):
                    allowed = {"window":(6,7,8),"early":(6,7),"corridor":(6,7,8)}.get(version,(7,))
                    if stops[1] not in allowed:
                        raise ValueError(("second stop",key,i,stops))
                    if version in ("window","early","corridor"):
                        actions = r["decisions"][i]
                        if not actions or next((d["lap"] for d in actions if d["pit"]),8)!=stops[1]:
                            raise ValueError(("decision mismatch",key,i))
            if len(r["merges"])!=22+n or any(abs(sum(c["laps"])+c["penalty"]-c["time"])>.001 for c in ordered):
                raise ValueError(("pit or lap timing mismatch",key))
            if sum(c["hits"] for c in ordered)!=sum(len(e["seats"]) for e in r["contacts"]):
                raise ValueError(("missing contact",key))
            if version=="base":
                if any(old[t][k]!=r[k] for k in ("moves","sanctions")):
                    raise ValueError(("reference events changed",t))
                for a,b in zip(old[t]["cars"],r["cars"]):
                    if a!=dict(b,entry=a["entry"],q_ms=a["q_ms"]):
                        raise ValueError(("reference times changed",t))
            rows[key] = r
    expected = {(s,v,n,t) for s in (7,11) for v in ("pack","early","window")
                for n in ((2,4,8,11,16) if s==7 and v=="window" else (11,)) for t in CIRCUITS}
    expected.update((7,"base",11,t) for t in CIRCUITS)
    expected.add((7,"exit",11,"silverstone"))
    expected.update((7,"corridor",n,"silverstone") for n in (2,4,8,11,16))
    if set(rows)!=expected:
        raise ValueError(("case mismatch",expected^set(rows)))
    return rows


def group(rows,seed,version,n=11):
    return [rows[seed,version,n,t] for t in CIRCUITS]


def overview(records):
    allcars = [c for r in records for c in r["cars"]]
    cars = [c for c in allcars if two(c)]
    return dict(points=sum(c["points"] for c in cars),wins=sum(c["place"]==1 for c in cars),
                podium=sum(c["place"]<=3 for c in cars),per=round(mean(c["points"] for c in cars),3),
                grid=round(mean(c["grid"] for c in cars),2),place=round(mean(c["place"] for c in cars),2),
                moves=sum(len(r["moves"]) for r in records),contacts=sum(len(r["contacts"]) for r in records),
                wall=sum(len(e["seats"])==1 for r in records for e in r["contacts"]),
                line=sum(e["reason"]=="pit_line" for r in records for e in r["sanctions"]),
                hits=sum(c["hits"] for c in allcars),stops=[sum(c["stop_laps"][-1]==k for c in cars)
                                                          for k in (6,7,8)])


def summary(rows):
    groups = []
    for seed in (7,11):
        for version in (("base","pack","window","early") if seed==7 else ("pack","window","early")):
            groups.append(dict(seed=seed,version=version,**overview(group(rows,seed,version))))
    density = []
    for n in (2,4,8,11,16):
        records = group(rows,7,"window",n)
        # 比较始终两停的同一批发车位。 Keep the same two focal entries per circuit.
        same = []
        for r in records:
            seats = {c["grid"] for c in rows[7,"window",2,r["track"]]["cars"] if two(c)}
            same.extend(c for c in r["cars"] if c["grid"] in seats)
        density.append(dict(n=n,same=sum(c["points"] for c in same),
                            sameplace=round(mean(c["place"] for c in same),2),**overview(records)))
    switches = []
    for before,after in ((2,4),(4,8),(8,11),(11,16)):
        pairs = []
        for t in CIRCUITS:
            a,b = [sorted(rows[7,"window",n,t]["cars"],key=lambda c:c["grid"]) for n in (before,after)]
            pairs.extend((c,d) for c,d in zip(a,b) if not two(c) and two(d))
        switches.append(dict(before=before,after=after,cars=len(pairs),
                            improved=sum(c["place"]>d["place"] for c,d in pairs),
                            same=sum(c["place"]==d["place"] for c,d in pairs),
                            lost=sum(c["place"]<d["place"] for c,d in pairs),
                            delta=round(mean(d["place"]-c["place"] for c,d in pairs),2)))
    return dict(groups=groups,density=density,switches=switches)


def compact(r):
    passes = Counter(e["by"] for e in r["moves"])
    positions = {}
    elapsed = [0.]*22
    ordered = sorted(r["cars"],key=lambda c:c["grid"])
    for k in range(12):
        elapsed = [v+c["laps"][k] for v,c in zip(elapsed,ordered)]
        for seat,value in enumerate(elapsed):
            positions.setdefault(seat,[]).append(1+sum(t<value for t in elapsed))
    out = []
    for i,c in enumerate(ordered):
        out.append(dict(style=STYLES[c["style"]],plan=c["plan"],place=c["place"],stops=c["stop_laps"],
                        penalty=c["penalty"],hits=c["hits"],passes=passes[i],time=round(c["time"],3),
                        laps=[round(t,3) for t in c["laps"]],pos=positions[i],
                        choices=r["decisions"][i],traffic=[len(e["nearby"]) for e in r["merges"] if e["seat"]==i]))
    return out


def build(base,output):
    rows = audit(base)
    data = dict(summary(rows),tracks=CIRCUITS,
                races={"-".join(map(str,k)):compact(rows[k]) for k in sorted(rows)})
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    payload = json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    with output.open("x",encoding="utf8",newline="\n") as f:
        f.write(template.replace("/*DATA*/",payload))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("results",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    build(args.results,args.output)
