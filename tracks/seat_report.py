"""Validate individual counterfactuals; retain rejected wins in the published tables."""
import argparse
from collections import Counter
from pathlib import Path
from statistics import median
from seat_probe import load, focal, PLANS, IDS
from short_report import CIRCUITS

PLANS["m3h"] = (2,(3,3))
PLANS["finish"] = (2,(3,3),(10,1))


def flagged(r,c):
    return (any(e["seat"]==c["grid"]-1 for e in r["sanctions"]) or
            c["penalty"]>0 or c["finish_adjustment_s"]>0)


def valid(r,c):
    return (c["status"]=="OK" and c["completed"]==12 and
            c["stop_laps"]==[n for n,_ in PLANS[c["plan"]][1:]])


def check(q,r,plan):
    pos = focal(q)
    if (q["grid"]!=r["grid"] or q["track"]!=r["track"] or q["seed"]!=r["seed"]
            or r["factor"]!=112 or r["rule"]!="compact" or r["cap"]!=(60 if q["track"]=="monaco" else 100)
            or sorted(c["grid"] for c in r["cars"])!=list(range(1,23))):
        raise ValueError("incompatible field")
    for c in r["cars"]:
        i = q["grid"][c["grid"]-1]
        style,p,pace = q["roster"][i]
        wanted = plan if c["grid"]==pos else p
        if (c["style"],c["plan"],c["pace"],c["setup"])!=(style,wanted,pace,q["names"][i]):
            raise ValueError("mismatched seats")
        if not valid(r,c):
            raise ValueError((r["track"],c["grid"],"incomplete or missed stop"))
    return next(c for c in r["cars"] if c["grid"]==pos)


def index(rows,key):
    d = {key(r):r for r in rows}
    if len(rows)!=len(d):
        raise ValueError("duplicate case")
    return d


def classify(samples):
    a,b,c = (car for race,car in samples)
    better = a["time"]+1<min(b["time"],c["time"]) and a["place"]<=min(b["place"],c["place"])
    slower = a["time"]>max(b["time"],c["time"])+1
    issues = []
    if any(flagged(r,x) for r,x in samples):
        issues.append("罚")
    if any(max(x["wear"])>=1 for r,x in samples):
        issues.append("耗尽")
    if any(x["hits"] for r,x in samples):
        issues.append("接触")
    others = any((flagged(r,x) or max(x["wear"])>=1) for r,y in samples for x in r["cars"] if x["grid"]!=y["grid"])
    return better,slower,issues,others


def report(root):
    grid = load(root/"reg-q.jsonl")+load(root/"reg-rotated.jsonl")
    refs = load(root/"reg-compact.jsonl")+load(root/"reg-rotated-field.jsonl")
    key = lambda r:(r["seed"],r["track"])
    old = index(refs,key)
    draws = index(grid,key)
    if set(draws)!=set(old) or set(old)!={(s,t) for s in (7,11) for t in IDS}:
        raise ValueError("incomplete draws")
    cases = index(load(root/"seat-probe.jsonl")+load(root/"seat-window.jsonl"),lambda r:(*key(r),r["plan"]))
    counts = Counter()
    rows,options = [],[]
    for (seed,t),q in sorted(draws.items()):
        pos = focal(q)
        original = q["roster"][q["grid"][pos-1]][1]
        runs = [old[seed,t],cases.pop((seed,t,"base")),cases.pop((seed,t,"reverse"))]
        samples = [(r,check(q,r,p)) for r,p in zip(runs,(original,"base","reverse"))]
        a,b,c = [s[1] for s in samples]
        win,loss,issues,others = classify(samples)
        counts["win"] += win
        counts["loss"] += loss
        counts["clean"] += not issues
        counts["strict"] += not issues and not others
        counts["cleanwin"] += win and not issues
        counts["strictwin"] += win and not issues and not others
        counts["rank"] += a["place"]<min(b["place"],c["place"])
        rows.append(f'|{seed}|{CIRCUITS[t]}|P{pos}|{original}|{a["place"]}/{b["place"]}/{c["place"]}|'
                    f'{a["time"]-b["time"]:+.2f}|{a["time"]-c["time"]:+.2f}|{"、".join(issues) or "无"}|'
                    f'{"有" if others else "无"}|')
        if original=="mhh":
            rr = [cases.pop((seed,t,p)) for p in ("m3h","early")]
            e,f = [check(q,r,p) for r,p in zip(rr,("m3h","early"))]
            # 过线间隔只能提示近车，不能证明受阻。 Timing gaps do not prove obstruction.
            times = sorted(sum(x["laps"][:2]) for x in runs[0]["cars"] if sum(x["laps"][:2])<sum(a["laps"][:2]))
            baseline = {x["grid"]:x["laps"][:6] for x in runs[0]["cars"]}
            if baseline!={x["grid"]:x["laps"][:6] for x in rr[0]["cars"]}:
                raise ValueError(("field diverged before second stop",seed,t))
            counts["dry"] += max(a["wear"])<1
            counts["defer"] += a["time"]<b["time"]
            gap = f'{sum(a["laps"][:2])-times[-1]:.2f}' if times else "领跑"
            alts = [e,f,b]
            counts["early"] += a["time"]<e["time"]
            counts["wait"] += a["time"]<min(x["time"] for x in alts)
            counts["late"] += sum(a["laps"][-3:])<sum(e["laps"][-3:])
            counts["expired"] += max(e["wear"])>=1
            cells = []
            for x,r in zip([a,e,f,b],[runs[0],*rr,runs[1]]):
                mark = ("耗" if max(x["wear"])>=1 else "")+("罚" if flagged(r,x) else "")+("碰" if x["hits"] else "")
                cells.append(f'{x["time"]:.2f}'+mark)
            options.append(f'|{seed}|{CIRCUITS[t]}|{gap}|'+ "|".join(cells)+f'|{sum(a["laps"][-3:])-sum(e["laps"][-3:]):+.2f}|')
    if cases:
        raise ValueError("extra races")
    out = ["# 两停的提前进站机会","",
           f'16 组中，两停同时快于两套一停超过 1 秒且名次不差的有 {counts["win"]} 组。排除目标车受罚、接触或胎尽后剩 {counts["cleanwin"]}/{counts["clean"]}，再排除其他车受罚或胎尽后为 {counts["strictwin"]}/{counts["strict"]}。分母为零表示无可用样本。两停慢于两套一停均超过 1 秒的有 {counts["loss"]} 组。',"",
           "## 同样第 3 圈进站，多一次换胎能否兑现？","",
           f'中胎起步的 {len(options)} 组中，两停比同圈进站的一停更快 {counts["early"]} 次，最后三圈更快 {counts["late"]} 次。同圈一停出现胎尽 {counts["expired"]} 次。允许一停在第 3、4、5 圈中取最快结果后，两停更快 {counts["wait"]} 次。这个事后对照用于检查替代方案，车手不能提前知道结果。',"",
           f'第 3 圈同停的两种方案在全场 22 辆车前六圈逐圈过线时间完全一致。原两停未耗尽轮胎 {counts["dry"]} 次。与事先固定第 5 圈才进站的中硬一停相比，原两停更快 {counts["defer"]} 次。',"",
           "表中为罚后总秒数。耗、罚、碰分别表示至少一条胎寿命归零、收到处罚、发生接触。第 2 圈与前车的过线秒差不能证明受阻。末段是两停减第 3 圈一停的最后三圈用时，未计终点追加。","",
           "|抽签|赛道|前车秒差|两停 3/7|一停 3|一停 4|一停 5|末段秒差|","|---|---|---|---|---|---|---|---|",*options,"",
           "## 全部非杆位对照","",
           "名次依次为原两停、中硬一停、硬中一停。时间差为原两停减相应一停，负数表示两停快。目标车异常合并三场。","",
           "|抽签|赛道|发车|计划|名次|减中硬秒|减硬中秒|目标车异常|他车受罚或胎尽|","|---|---|---|---|---|---|---|---|---|",*rows]
    out.extend(sprint(root))
    out.extend(fleet(root))
    return "\n".join(out)+"\n"


def sprint(root):
    refs = index(load(root/"seat-window.jsonl")+load(root/"seat-probe.jsonl"),
                 lambda r:(r["seed"],r["track"],r["plan"]))
    finish = index(load(root/"seat-finish.jsonl"),lambda r:(r["seed"],r["track"]))
    qs = load(root/"reg-q.jsonl")+load(root/"reg-rotated.jsonl")
    rows = []
    for q in qs:
        i = focal(q)
        if q["roster"][q["grid"][i-1]][1]!="mhh":
            continue
        s,t = q["seed"],q["track"]
        r = finish.pop((s,t))
        car = check(q,r,"finish")
        prefix = refs[s,t,"m3h"]
        if ({c["grid"]:c["laps"][:9] for c in prefix["cars"]}!=
                {c["grid"]:c["laps"][:9] for c in r["cars"]}):
            raise ValueError("race changed before lap 10")
        other = check(q,refs[s,t,"base"],"base")
        def pos(lap):
            return 1+sum(sum(x["laps"][:lap])<sum(car["laps"][:lap]) for x in r["cars"])
        change = car["time"]-other["time"]
        last = car["laps"][-1]-other["laps"][-1]
        tags = []
        for sample,c in ((r,car),(refs[s,t,"base"],other)):
            tags.append(("罚" if flagged(sample,c) else "")+("耗" if max(c["wear"])>=1 else "")+
                        ("碰" if c["hits"] else "") or "—")
        rows.append(f'|{s}|{CIRCUITS[t]}|{pos(9)} → {pos(11)} → {pos(12)}|{car["place"]}/{other["place"]}|'
                    f'{last:+.2f}|{change:+.2f}|{"/".join(tags)}|')
    if finish:
        raise ValueError("unmatched sprint")
    return ["","## 早停后保留软胎冲刺","",
            "额外探索，中 3 硬 10 软与中 5 硬对照。前者与中 3 硬一停的 22 辆车前九圈逐圈过线时间完全一致。第 11 圈含出站，单列第 12 圈。过线顺序包含其他车进站等影响，不能直接当作赛道超越。时间差为两停减一停，负值表示两停更快。","",
            "|抽签|赛道|两停第 9、11、12 圈过线位|罚后名次（两/一）|末圈差秒|全场差秒|异常（两/一）|",
            "|---|---|---|---|---|---|---|",*rows]


def fleet(root):
    rows = index(load(root/"fleet-probe.jsonl"),lambda r:(r["name"],r["session"],r["track"],r["pct"]))
    names = sorted({k[0] for k in rows})
    if len(names)!=3 or len(rows)!=144:
        raise ValueError("incomplete factory sweep")
    out = ["","## 原厂车型底板复核","",
           "单车、原赛制、原厂翼角，统一 106% 均衡车手。比较 115% 与 110%，负数表示 115% 更快。排位用毫秒，正赛用秒。净样本要求两边均无罚单、接触或胎尽。","",
           "|车型|项目|115% 更快|净样本更快|差值中位数|","|---|---|---|---|---|"]
    for name in names:
        for mode in ("Q","base","mhh"):
            gaps,clean = [],[]
            for t in IDS:
                pair = [rows[name,mode,t,x] for x in (110,115)]
                if mode=="Q":
                    a,b = [r["ms"] for r in pair]
                    if not a or not b:
                        continue
                    ok = True
                else:
                    if any(r["factor"]!=100 or r["cap"]!=(60 if t=="monaco" else 80) for r in pair):
                        raise ValueError("wrong format")
                    cars = [r["cars"][0] for r in pair]
                    if not all(valid(r,c) and c["plan"]==mode for r,c in zip(pair,cars)):
                        raise ValueError("incomplete race")
                    ok = all(not flagged(r,c) and not c["hits"] and max(c["wear"])<1 for r,c in zip(pair,cars))
                    a,b = (c["time"] for c in cars)
                gaps.append(b-a)
                if ok:
                    clean.append(b-a)
            out.append(f'|{name}|{mode}|{sum(x<0 for x in gaps)}/{len(gaps)}|'
                       f'{sum(x<0 for x in clean)}/{len(clean)}|{median(gaps):+.3f}|')
    return out


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    body = report(args.root)
    with args.output.open("x",encoding="utf8",newline="\n") as f:
        f.write(body)
