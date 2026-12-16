"""Audit control variables and write the regulation/setup ablation tables."""
import argparse
import json
from pathlib import Path
from statistics import mean

from game import IDS
from regulation_lab import SETUPS, WINGS, WING_GRID, RULES, PLANS, lineup
from short_report import CIRCUITS, two

NAMES = dict(stock="默认",drag="低阻",floor="底板",load="高翼",firm="硬悬挂")
EVENTS = (("field","original",7,False,"原规则"),("field","previous",7,False,"上轮"),
          ("compact","compact",7,False,"短通道"),("compact-swap","compact",7,True,"短通道换策"),
          ("mild","mild",7,False,"短通道低磨损"),("rotated-field","compact",11,False,"短通道轮换调校"))
MAIN = ("stock","drag","floor","load")


def mark_penalties(race):
    # 罚时可能已经在站内执行。 Sanctions use zero-based seats, not finishing positions.
    seats = {event["seat"] for event in race["sanctions"]}
    if not seats <= {c["grid"]-1 for c in race["cars"]}:
        raise ValueError("unknown sanction seat")
    for c in race["cars"]:
        c["finish_addition"] = c["penalty"] + c["finish_adjustment_s"] > 0
        c["penalized"] = c["grid"]-1 in seats or c["finish_addition"]


def read(base,name):
    rows = [json.loads(line) for line in (base/("reg-"+name+".jsonl")).read_text().splitlines()]
    for row in rows:
        if "cars" in row:
            mark_penalties(row)
    return rows


def unique(rows):
    d = {r["track"]:r for r in rows}
    if len(rows)!=len(IDS) or set(d)!=set(IDS):
        raise ValueError("incomplete or duplicate circuit list")
    return d


def check(r,q,rule,swap):
    t = q["track"]
    if (r["grid"]!=q["grid"] or r["seed"]!=q["seed"] or r["flip"]!=swap or r["track"]!=t
            or r["rule"]!=rule or r["factor"]!=RULES[rule][0] or
            r["cap"]!=(60 if t=="monaco" else RULES[rule][1])):
        raise ValueError(("race mismatch",t,rule))
    if sorted(c["grid"] for c in r["cars"])!=list(range(1,23)) or sum(c["points"] for c in r["cars"])!=36:
        raise ValueError(("bad classification",t))
    pairs = {(s,v,len(PLANS[p])):p for s,p,v in q["roster"]}
    for c in r["cars"]:
        i = q["grid"][c["grid"]-1]
        s,p,v = q["roster"][i]
        if swap:
            p = pairs[s,v,5-len(PLANS[p])]
        if (c["style"],c["plan"],c["pace"],c["setup"])!=(s,p,v,q["names"][i]):
            raise ValueError(("unmatched entrant",i,t))
        if c["status"]=="OK" and (c["stop_laps"]!=[a for a,_ in PLANS[p][1:]] or
                                  abs(sum(c["laps"])+c["penalty"]+c["finish_adjustment_s"]-c["time"])>.001):
            raise ValueError(("stops or lap times",t,i))


def assemble(base):
    grids = {7:unique(read(base,"q")),11:unique(read(base,"rotated"))}
    for seed,group in grids.items():
        for j,t in enumerate(IDS):
            q = group[t]
            roster,names = lineup(seed,0 if seed==7 else j%4)
            if (q["seed"]!=seed or list(map(tuple,q["roster"]))!=roster or q["names"]!=names or
                    sorted(q["grid"])!=list(range(22)) or len(q["times"])!=22 or not all(q["times"])):
                raise ValueError(("invalid qualifying",t,seed))
    races = {}
    for file,rule,seed,swap,label in EVENTS:
        races[label] = unique([r for r in read(base,file) if r["rule"]==rule])
        for t,r in races[label].items():
            check(r,grids[seed][t],rule,swap)
    solo = {}
    for name,n in (("baseline",80),("screen",96),("cross",96)):
        rows = read(base,name)
        if len(rows)!=n:
            raise ValueError(("missing solo rows",name))
        for r in rows:
            c, = r["cars"]
            key = (r["rule"],r["track"],c["setup"],c["plan"])
            if (key in solo or c["status"]!="OK" or c["completed"]!=12 or
                    c["stop_laps"]!=[a for a,_ in PLANS[c["plan"]][1:]]):
                raise ValueError(key)
            solo[key] = c
    laps = read(base,"solo-q")
    qtimes = {(r["track"],r["setup"]):r["ms"] for r in laps}
    if len(laps)!=40 or len(qtimes)!=40 or not all(qtimes.values()):
        raise ValueError("incomplete solo qualifying")
    return grids,races,solo,qtimes


def table(out,title,columns,rows):
    out.extend(["","## "+title,"","|"+"|".join(columns.split())+"|","|"+"---|"*len(columns.split())])
    out.extend("|"+"|".join(map(str,r))+"|" for r in rows)


def pole_trials(out,base,grids,groups):
    attempts = read(base,"pole")
    alternatives = {}
    for r in attempts:
        t,rule,plan = r["track"],r["rule"],r["pole_plan"]
        q = grids[7][t]
        roster = q["roster"][:]
        i = q["grid"][0]
        s,p,v = roster[i]
        roster[i] = (s,plan,v)
        check(r,dict(q,roster=roster),rule,False)
        key = t,rule,plan
        if key in alternatives or len(PLANS[p])!=3:
            raise ValueError(("pole control",key))
        alternatives[key] = r
    rows = []
    for t in ("barcelona","suzuka","spa"):
        for rule,label in (("compact","短通道"),("mild","短通道低磨损")):
            row = [CIRCUITS[t],rule]
            times = []
            for r in [groups[label][t],alternatives[t,rule,"base"],alternatives[t,rule,"reverse"]]:
                c, = [c for c in r["cars"] if c["grid"]==1]
                if c["status"]!="OK":
                    raise ValueError(("pole retired",t,rule))
                times.append(c["time"])
                mark = ("†" if max(c["wear"])>=1 else "")+("罚" if c["penalized"] else "")
                row.append(f'P{c["place"]} / {c["time"]:.2f}{mark}')
            row.append(f"{times[0]-min(times[1:]):+.2f}")
            rows.append(row)
    table(out,"只改变杆位车的停站计划","赛道 规则 原两停 中硬一停 硬中一停 两停减较快一停秒",rows)
    out.append("\n每格为名次与罚后总秒数。保持其他 21 辆车的驾驶逻辑、调校、发车位和停站计划，重新模拟互动。根据首轮结果挑选这三站，用于解释胜因。")


def aero(out,base,solo,qtimes):
    q = read(base,"wings")
    times = {(r["track"],r["setup"]):r["ms"] for r in q}
    if len(times)!=64 or len(q)!=64:
        raise ValueError("missing wing comparison")
    runs = {}
    for r in read(base,"floor-race"):
        c, = r["cars"]
        if r["rule"]!="compact":
            raise ValueError("wrong floor test")
        runs[r["track"],c["setup"],c["plan"]] = c
    if len(runs)!=80:
        raise ValueError("floor race cases missing")
    for t in IDS:
        for key,setup in WING_GRID.items():
            for name,values in SETUPS.items():
                if setup==values:
                    if times[t,key]!=qtimes[t,name]:
                        raise ValueError(("same car different Q",t,name))
                    for plan in ("base","mhh"):
                        runs[t,key,plan] = solo["compact",t,name,plan]
    rows = []
    summary = []
    for a,b in WINGS:
        keys = [f"w{a}-{b}-{x}" for x in (100,115)]
        evidence = [[],[],[]]
        for t in IDS:
            lo,hi = (times[t,k] for k in keys)
            d = hi-lo if lo and hi else None
            if d is not None:
                evidence[0].append(d)
            result = [CIRCUITS[t],f"{a}°/{b}°",f"{d:+d}" if d is not None else "缺有效圈"]
            for i,p in enumerate(("base","mhh"),1):
                c,e = (runs[t,k,p] for k in keys)
                if any(x["status"]!="OK" or x["completed"]!=12 for x in (c,e)):
                    result.append("未完赛")
                    continue
                if any(x["stop_laps"]!=[a for a,_ in PLANS[p][1:]] for x in (c,e)):
                    result.append("计划未执行")
                    continue
                mark = ("†" if max(c["wear"]+e["wear"])>=1 else "")+("罚" if c["penalized"] or e["penalized"] else "")
                delta = e["time"]-c["time"]
                evidence[i].append(delta)
                result.append(f"{delta:+.2f}"+mark)
            rows.append(result)
        summary.append([f"{a}°/{b}°",*[f"{sum(x<0 for x in column)}/{len(column)}" for column in evidence]])
    table(out,"底板 115% 比 100% 更快的站数","前翼/后翼 单车排位 一停 两停",summary)
    table(out,"同翼角从 100% 调到 115% 的时间差","赛道 前翼/后翼 Q毫秒 一停秒 两停秒",rows)
    out.append("\n均为 115% 减 100%，负数代表 115% 更快。正赛采用 340 米实验通道和 112% 等效磨损，摩纳哥维持原通道。相同数据复用首轮单跑，未重复计数。")


    q2 = read(base,"support-q")
    r2 = read(base,"support")
    qmap = {(c["track"],c["setup"]):c["ms"] for c in q2}
    rmap = {(r["track"],r["cars"][0]["setup"],r["cars"][0]["plan"]):r["cars"][0] for r in r2}
    if len(qmap)!=32 or len(rmap)!=64:
        raise ValueError("support cases missing")
    tests = []
    for a,b in WINGS:
        for t in IDS:
            low,stiff = f"w{a}-{b}-100",f"s{a}-{b}"
            p,q = times[t,low],qmap[t,stiff]
            sample = [CIRCUITS[t],f"{a}°/{b}°",f"{q-p:+d}" if p and q else "缺有效圈"]
            for plan in ("base","mhh"):
                x,y = runs[t,low,plan],rmap[t,stiff,plan]
                if any(c["status"]!="OK" or c["stop_laps"]!=[i for i,_ in PLANS[plan][1:]] for c in (x,y)):
                    sample.append("未执行")
                    continue
                mark = ("†" if max(x["wear"]+y["wear"])>=1 else "")+("罚" if x["penalized"] or y["penalized"] else "")
                sample.append(f'{y["time"]-x["time"]:+.2f}'+mark)
            tests.append(sample)
    table(out,"115% 配 68 N/mm 相对 100% 配 65 N/mm","赛道 前翼/后翼 Q毫秒 一停秒 两停秒",tests)
    out.append("\n两个参数一起变化，仅作为调校包对照。负数表示 115% 配 68 N/mm 耗时更少。所有调校均按现有字段和预算校验。")


def report(base):
    grids,groups,solo,qtimes = assemble(base)
    out = ["# 固定车手后的赛制与调校对照","",
           "所有正赛使用同一版 PackPilot。主对照每场 11 辆一停、11 辆两停，杆位换策后为 12 辆一停、10 辆两停，单场共享 Q。换策只交换同风格同节奏同调校两人的轮胎计划。轮换调校使用另一组排位，每个车手八站各用四种调校两次。"]
    overview = []
    for label,group in groups.items():
        cars = [c for r in group.values() for c in r["cars"]]
        pts = sum(c["points"] for c in cars if two(c))
        overview.append([label,sum(c["completed"]==12 and c["status"]=="OK" for c in cars),
                         sum(c["place"]==1 and two(c) for c in cars),
                         sum((c["place"] or 99)<=3 and two(c) for c in cars),int(pts),
                         sum(max(c["wear"])>=1 for c in cars),sum(c["hits"] for c in cars),
                         sum(c["penalized"] for c in cars),sum(c["finish_addition"] for c in cars),
                         sum(len(r["moves"]) for r in group.values())])
    table(out,"八站混战","方案 完赛/176 两停胜/8 两停领奖台 两停分/288 胎尽车次 接触累计 受罚车次 终点加时车次 超越",overview)
    out.append("\n受罚车次按每场发车格去重，包含已执行的处罚。终点加时车次仅计终点仍有罚时或追加时间的车辆。两列不相加。")
    out.append("\n胎尽指任意一条胎剩余寿命归零。每起车车接触计两辆，护墙计一辆。超越要求连续领先两秒并完全驶过一个车长，排除开场、旗区、进站和接触。")
    out.append("\n每格为胜者调校、停站次数、发车位及全场两停积分。")
    wins = []
    for t in IDS:
        row = [CIRCUITS[t]]
        for group in groups.values():
            cs = group[t]["cars"]
            c = cs[0]
            pts = sum(b["points"] for b in cs if two(b))
            row.append(f'{NAMES[c["setup"]]}{len(c["stop_laps"])}停 P{c["grid"]} · {pts:g}')
        wins.append(row)
    table(out,"分站结果","赛道 "+" ".join(groups),wins)
    setup_rows = []
    for file,rule,seed,swap,label in EVENTS:
        for s in MAIN:
            cars = [c for r in groups[label].values() for c in r["cars"] if c["setup"]==s]
            setup_rows.append([label,NAMES[s],len(cars),f'{mean(c["grid"] for c in cars):.2f}',
                               sum(c["place"]==1 for c in cars),f'{mean(c["points"] for c in cars):.2f}',
                               int(sum(c["points"] for c in cars if two(c)))])
    table(out,"按调校拆分","方案 调校 车次 平均起步 胜场 每车分 两停分",setup_rows)
    qrows = []
    for t in IDS:
        best = min(qtimes[t,s] for s in SETUPS)
        qrows.append([CIRCUITS[t],f"{best/1000:.3f}",*[qtimes[t,s]-best for s in SETUPS],
                      *[NAMES[v[t]["names"][v[t]["grid"][0]]] for v in grids.values()]])
    table(out,"相同车手的单车排位与两组共享排位","赛道 最快秒 "+" ".join(NAMES[s] for s in SETUPS)+" 首轮杆位 轮换杆位",qrows)
    out.append("\n各调校列为比本站最快单圈多用的毫秒数，零为最快。硬悬挂只用于压力测试。")
    delta = []
    for t in IDS:
        for r in RULES:
            if (r,t,"stock","base") not in solo:
                continue
            row = [CIRCUITS[t],r]
            for s in SETUPS:
                if (r,t,s,"base") not in solo:
                    row.append("—")
                    continue
                a,b = (solo[r,t,s,p] for p in ("base","mhh"))
                mark = ("†" if max(a["wear"]+b["wear"])>=1 else "")+("罚" if a["penalized"] or b["penalized"] else "")
                row.append(f'{b["time"]-a["time"]:+.2f}'+mark)
            delta.append(row)
    table(out,"同车单跑两停减一停，秒","赛道 规则 "+" ".join(NAMES[s] for s in SETUPS),delta)
    out.append("\n负数表示两停更快，† 表示涉及胎尽，罚表示涉及处罚，空缺为未测。单车用 106% 目标节奏，对比中胎起步第 5 圈换硬与中胎起步第 3、7 圈换硬。正赛还有其他策略。")
    pole_trials(out,base,grids,groups)
    aero(out,base,solo,qtimes)
    return "\n".join(out)+"\n"


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base",type=Path)
    parser.add_argument("output",type=Path)
    a = parser.parse_args()
    body = report(a.base)
    with a.output.open("x",encoding="utf8",newline="\n") as f:
        f.write(body)
