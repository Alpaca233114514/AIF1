"""Shanghai GP load test using in-process PackPilot drivers on public telemetry."""
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
from time import monotonic

from arena.recording import Recorder
from direct import DirectRace
from direct_lab import inputs
from traffic_lab import PackPilot
from workshop import PRESETS


def run(folder, baseline=False):
    folder.mkdir(parents=True, exist_ok=False)
    g = DirectRace(22, 0, [PRESETS[0]]*22, track="shanghai", mode="gp")
    pilots = []
    for i in range(22):
        pilot = PackPilot(g.observe(i), "normal", "base", 78+(7*i)%6)
        pilot.grip20_control = not baseline
        shift = (i//3)%5-2
        pilot.plan = ((2,(15+shift,3),(35+shift,3)), (3,(20+shift,2),(35+shift,3)),
                      (3,(20+shift,3),(39+shift,2)))[i%3]
        pilots.append(pilot)
    rec = Recorder(g, [f"Pack-{i+1:02d}" for i in range(22)], actions_only=True)
    g.sample_stride = rec.stride
    samples = {}
    start = monotonic()
    with (folder/"events.jsonl").open("w") as log:
        while not g.done:
            orders = {i:inputs(g,i,p,g.observe(i)) for i,p in enumerate(pilots) if g.driver_active(i)}
            frame = g.step(orders)
            rec.append(frame,g.turn,g.done)
            for i,c in enumerate(g.cars):
                if i not in orders:
                    continue
                t = g.rubber[i]
                key = (i,c["stops"],t.kind)
                row = samples.setdefault(key,Counter())
                if c["lane"]=="TRACK":
                    row["ticks"] += 1
                    for j,w in enumerate(g.engine.grid.bodies[i].wheel):
                        row[f"skin{j}"] += t.skin[j]
                        row[f"core{j}"] += t.core[j]
                        row[f"max{j}"] = max(row[f"max{j}"],t.skin[j])
                        row[f"grain{j}"] = max(row[f"grain{j}"],w.grain)
                        row[f"blister{j}"] = max(row[f"blister{j}"],w.blister)
                        row[f"full{j}"] += w.grain>=1
                    row["wear"] = max(row["wear"],c["wear"])
                if c["flag"] in ("BLACK","RETIRED","CHEQUERED") or g.turn%500==0:
                    print(json.dumps([g.turn,i,c["completed"],round(c["s"]),c["lane"],c["flag"],c["reason"],c["stops"],round(c["wear"],3),round(c["v"],1),round(c["aero_damage"],2)]),file=log)
            if g.turn%1000==0 or g.done:
                print(g.turn,round(monotonic()-start,1),max(c["completed"] for c in g.cars),
                      Counter(c["reason"] or c["flag"] for c in g.cars),sum(c["stops"] for c in g.cars),flush=True)
                log.flush()
    result = rec.doc["result"] = g.result()
    (folder/"result.json").write_text(json.dumps(result))
    (folder/"thermal.json").write_text(json.dumps([[*k,v] for k,v in samples.items()]))
    with gzip.open(folder/"race.json.gz","wt",compresslevel=2) as f:
        json.dump(rec.doc,f,separators=(",",":"))


def summarize(folder):
    result = json.loads((folder/"result.json").read_text())
    stats = result["stats"]
    samples = json.loads((folder/"thermal.json").read_text())
    order = sorted(range(len(stats["cars"])), key=result["score"].__getitem__, reverse=True)
    with (folder/"standings.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["名次","车号","圈数","状态","用胎","进站","罚秒","罚后时间秒","气动损伤"])
        for rank,i in enumerate(order,1):
            c = stats["cars"][i]
            plan = "-".join(s["compound"][0] for s in stats["stints"][i])
            writer.writerow([rank if c["classified"] else "",i+1,c["completed"],c["flag"],plan,
                             c["stops"],c["penalty_s"],c["adjusted_time"],c["aero_damage"]])
    with (folder/"wheels.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["车号","胎段","配方","轮位","赛道秒数","平均胎面°C","平均胎体°C","最高胎面°C",
                         "起粒峰值%","满起粒秒数","起泡峰值%","整车磨损峰值%"])
        for i,stop,kind,row in sorted(samples):
            ticks = row.get("ticks",0)
            if not ticks:
                continue
            for j,wheel in enumerate(("FL","FR","RL","RR")):
                writer.writerow([i+1,stop+1,("S","M","H")[kind-1],wheel,ticks/10,
                                 round(row[f"skin{j}"]/ticks,2),round(row[f"core{j}"]/ticks,2),
                                 round(row[f"max{j}"],2),round(row[f"grain{j}"]*100,2),
                                 row[f"full{j}"]/10,round(row[f"blister{j}"]*100,2),round(row["wear"]*100,2)])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--baseline",action="store_true",help="use the original PackPilot controls")
    parser.add_argument("--summarize",action="store_true",help="read an existing run")
    args = parser.parse_args()
    if not args.summarize:
        run(args.folder,args.baseline)
    summarize(args.folder)
