"""Paired eight-car dry short races. Run unchanged on both revisions."""
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
import sys

from direct import DirectRace, ALLOWANCE
from drivers.ers_passer import ERSPasser
from workshop import PRESETS


def race(track):
    g = DirectRace(8, 0, [PRESETS[0]]*8, track=track, mode="short", physics="grip-20",
                   allowance=[ALLOWANCE]*8)
    g.sample_stride = 0
    bots = [ERSPasser(g.observe(i), pace=1+.004*i, plan=(2,(6,3))) for i in range(8)]
    pairs = list(combinations(range(8), 2))
    order, streak, last = {}, {}, {}
    events = []
    gaps = []
    used = 0
    while not g.done:
        g.step({i:g.decode(i,b.command(g.observe(i))) for i,b in enumerate(bots) if g.driver_active(i)})
        cars = g.cars
        ok = [c["lane"]=="TRACK" and not c["flag"] and c["race_flag"]=="GREEN"
              and not c.get("ghost") and c["gear"]!=-1 for c in cars]
        used += sum(bool(c["overtake"]) for c in cars)
        if g.turn <= 150 or g.control.vsc:
            order.clear()
            last.clear()
            streak.clear()
            continue
        leaders = sorted(range(8), key=lambda i:-cars[i]["s"])[:2]
        if all(ok[i] and not cars[i]["stops"] for i in leaders):
            gaps.append(cars[leaders[0]]["s"]-cars[leaders[1]]["s"])
        for pair in pairs:
            i,j = pair
            a,b = cars[i],cars[j]
            d = a["s"]-b["s"]
            if not (ok[i] and ok[j]) or a["stops"]!=b["stops"] or abs(d)>g.length/2:
                order.pop(pair,None)
                streak.pop(pair,None)
                last.pop(pair,None)
                continue
            # 整车领先两秒才确认。 Require two seconds of full clearance.
            front = i if d>0 else j
            prev,n = streak.get(pair,(None,0))
            n = (n+1 if front==prev else 1) if abs(d)>max(a["length"],b["length"]) else 0
            streak[pair] = front,n
            if n==20 and order.setdefault(pair,front)!=front:
                events.append((g.turn,pair,front,last.get(pair),front in leaders and leaders[0]==front))
                order[pair] = front
                last[pair] = g.turn
    stats = g.result()["stats"]
    hits = [e["turn"] for e in stats["reviews"] if e["reason"]=="contact"]
    clean = {t for t,*_ in events if not any(t-50<=h<=t+10 for h in hits)}
    return dict(track=track,passes=len(events),back=sum(p is not None for _,_,_,p,_ in events),
                clean=sum(t in clean for t,*_ in events),
                clean_back=sum(t in clean and p in clean for t,_,_,p,_ in events),
                lead=sum(e[-1] for e in events),contacts=len(hits),
                classified=sum(bool(c["classified"]) for c in stats["cars"]),
                gap=round(sum(gaps)/max(1,len(gaps)),1),used=used)


if __name__=="__main__":
    with ProcessPoolExecutor(6) as pool:
        for row in pool.map(race,sys.argv[1:] or "monza spa shanghai silverstone miami barcelona baku suzuka abudhabi monaco".split()):
            print(json.dumps(row),flush=True)
