"""Reproducible corridor trials. Run from tracks with python pit_probe.py OUTPUT."""
from pathlib import Path
from math import sqrt
import json
import sys

from grand_prix import GrandPrix, LANES
from pit_control import DRIVE, STOP, NORMAL, edge, blend
from workshop import PRESETS


def trial(track,kind,traffic="",version="grip-14"):
    n = 2 if traffic else 1
    g = GrandPrix(n,0,[PRESETS[0]]*n,track=track,mode="short",physics=version)
    g.turn = 800
    start = g.length+g.entry-180
    end = g.length+g.exit+420
    for i,c in enumerate(g.cars):
        c.update(s=start,passed=sum(cp["s"]<=start for cp in g.checkpoints),splits=[25.,50.],
                 left=edge(g,start,c)[1],v=16.,energy_kj=300.,used=["MEDIUM"])
        if kind in (DRIVE,STOP):
            g.stewards.issue(i,"probe",kind)
        if kind in (NORMAL,"wrong"):
            g.pits[i]["request"] = 3
        if kind=="wrong":
            c["left"] *= -1
    c,p = g.cars[0],g.pits[0]
    if traffic:
        other = g.cars[1]
        if traffic=="pair":
            other.update(s=start+26.,left=c["left"],passed=sum(cp["s"]<=start+26 for cp in g.checkpoints))
        elif traffic=="parallel":
            other.update(left=c["left"])
            c["left"] -= g.side*2.4
            g.pits[1]["request"] = 0
        else:
            other.update(flag="RETIRED",s=g.exit-160.,left=g.stewards.edge,v=0.,passed=0,splits=[])
            g.pits[1]["request"] = 0
    rows = []
    rivals = []
    walls = wait = 0
    gap = None
    old = c["steer"]
    rate = 0.
    for tick in range(1100):
        # 入口等条件固定，出口前 70 m 引入高速车流。 Stage the closing car 70 m before handoff.
        if traffic=="fast" and other["flag"]=="RETIRED" and c["s"]>=g.length+g.exit-70:
            other.update(flag="GREEN",v=48.,s=g.exit-152.,ghost=False,completed=0,
                         passed=sum(cp["s"]<=g.exit-152 for cp in g.checkpoints))
            if other["s"]<0:
                other.update(s=other["s"]+g.length,passed=len(g.checkpoints),splits=[25.,50.])
        actions = {}
        for i,o in enumerate(g.cars):
            d = g.length+g.entry-o["s"]
            left = edge(g,o["s"],o)[1]
            v = min(70.,min(sqrt((.76*g.by_seat[i][g.index(o["s"]+ds)])**2+24*max(0,ds-12))
                            for ds in range(0,231,5)))
            if d>0 and track in ("monaco","spa","suzuka","shanghai"):
                v = min(v,16.)
            if kind!="control" and d>0:
                v = min(v,sqrt((g.cap-.2)**2+22*max(0,d-12)))
            if kind=="wrong":
                left *= -1
            if d<0:
                left *= 1-blend((o["s"]-g.length-g.stewards.solid)/140) if g.stewards else 0.
            if traffic=="parallel":
                left = o["left"]
            if i and traffic=="fast":
                left,v = (g.stewards.edge,48.) if o["s"]%g.length<g.exit+10 or o["s"]%g.length>g.length-100 else (0.,v)
            if i and traffic=="pair":
                left = o["left"] if d>174 else left
            actions[i] = dict(v=v,left=left,boost=0)
        last = c["s"]
        before = c["lane"]
        f = g.step(actions)
        if before=="OUT" and c["lane"]=="TRACK" and traffic:
            gap = abs(g.control.gap(other,c))
        wait += int(p.get("release",False) and c["v"]<.2)
        if traffic and other["flag"]!="RETIRED":
            rivals.append([tick,round(g.control.gap(other,c)+c["s"]-g.length,3),round(other["left"],3)])
        rate = max(rate,abs(c["steer"]-old)*10)
        old = c["steer"]
        walls += int("wall" in f["telemetry"][0]["reasons"])
        rows.append([round(c["s"]-g.length,3),round(c["left"],3),round(c["v"],3),
                     round(c["lateral_v"],3),round(c["ay"],3),p.get("phase",c["lane"])])
        if c["s"]>=end or g.done or (kind=="wrong" or traffic=="parallel") and c["s"]>=g.length+g.entry+10:
            break
    elapsed = (tick+1-(c["s"]-end)/max(.01,c["s"]-last))*.1 if c["s"]>=end else None
    return dict(time=elapsed,wait=wait/10,walls=walls,gap=gap,stops=c["stops"],phase=p.get("phase"),
                denial=p.get("denial"),rate=round(rate,3),strikes=c["strikes"],
                status=[t["status"] for t in g.stewards.tickets[0]] if g.stewards else [],
                rows=rows,rivals=rivals,events=g.stewards.log if g.stewards else [])


def report(folder):
    data = {}
    table = ["|赛道|入口偏移 m|横速 m/s|横加速度 m/s²|转向速率 rad/s|双车交接 m|快车交接 m|DT s|SG s|来车 DT s|来车 SG s|",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k in LANES:
        r = json.loads((folder/(k+".json")).read_text("utf8"))
        data[k] = {name:[v["rows"],v["rivals"]] for name,v in r.items()}
        n = r["normal"]
        approach = [abs(row[1]) for row in n["rows"] if row[-1] in ("CLEARED","COMMITTED")]
        vals = [min(approach),max(abs(row[3]) for row in n["rows"]),max(abs(row[4]) for row in n["rows"]),
                n["rate"],r["pair"]["gap"],r["fast"]["gap"]]
        vals.extend(r[key]["time"]-r["control"]["time"] for key in ("dt","sg","fast","fast_sg"))
        table.append("|"+k+"|"+"|".join(f"{v:.2f}" for v in vals)+"|")
    (folder/"metrics.md").write_text("\n".join(table)+"\n","utf8")
    template = Path(__file__).with_name("pit_probe.html").read_text("utf8")
    (folder/"corridors.html").write_text(template.replace("/*TRIALS*/",json.dumps(data,separators=(",",":"))),"utf8")


if __name__=="__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True,exist_ok=True)
    for k in LANES:
        runs = {key:trial(k,*args) for key,args in dict(control=("control",),normal=(NORMAL,),dt=(DRIVE,),
                sg=(STOP,),wrong=("wrong",),parallel=(NORMAL,"parallel"),pair=(NORMAL,"pair"),
                fast=(DRIVE,"fast"),fast_sg=(STOP,"fast"),old=(NORMAL,"","grip-13")).items()}
        (folder/(k+".json")).write_text(json.dumps(runs),"utf8")
        for key in ("normal","dt","sg","pair","fast","fast_sg"):
            r = runs[key]
            assert r["time"] and not r["walls"] and r["phase"]=="RACING", (k,key)
            if key in ("normal","pair"):
                assert r["stops"]==1 and not r["strikes"], (k,key)
            else:
                assert not r["stops"] and r["status"]==["SERVED"], (k,key)
            if key=="pair":
                assert sum(e["event"]=="EXIT_LANE" for e in r["events"])==2 and r["gap"]>5.4, k
        for key in ("wrong","parallel"):
            assert runs[key]["denial"] and not runs[key]["stops"], (k,key)
        print(k,"OK",flush=True)
    report(folder)
