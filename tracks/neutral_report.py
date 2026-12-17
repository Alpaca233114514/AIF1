"""Compare neutralisation decisions against matching green and one-stop controls."""
import argparse
from pathlib import Path
from seat_report import load, index, flagged, IDS, CIRCUITS


def target(r):
    i = 1 if len(r["cars"])==1 else 8
    c, = [c for c in r["cars"] if c["grid"]==i]
    return c


def inspect(r):
    if r["factor"]!=112 or r["cap"]!=(60 if r["track"]=="monaco" else 100):
        raise ValueError("race settings changed")
    if r["event"]:
        if r["start"]!=r["trigger"]+1 or r["end"]-r["start"]!=650:
            raise ValueError(("overlapping or unexpected VSC",r["track"],r["start"],r["end"]))
    elif r["start"] is not None:
        raise ValueError("natural VSC in control")
    c = target(r)
    if c["completed"]!=12 or c["status"]!="OK":
        raise ValueError("incomplete target")
    call = r["calls"][c["grid"]-1]
    if call:
        turn,lap = call
        if not r["start"]<=turn<r["end"]-100:
            raise ValueError("decision outside VSC")
        expected = [lap,lap+4] if c["plan"]=="flex" else [5,8] if c["plan"]=="rescue" else [lap]
    else:
        expected = {"reverse":[7],"mhh":[3,7]}.get(c["plan"],[5])
    if c["stop_laps"]!=expected:
        raise ValueError(("stop mismatch",c["stop_laps"],expected))
    return c


def issues(r):
    c = target(r)
    return ("罚" if flagged(r,c) else "")+("耗" if max(c["wear"])>=1 else "")+("碰" if c["hits"] else "") or "—"


def key(r):
    return r["track"],r["event"],target(r)["plan"]


def report(root):
    single = index(load(root/"neutral-solo.jsonl"),key)
    field = index(load(root/"neutral-field.jsonl")+load(root/"neutral-reverse.jsonl"),key)
    if len(single)!=160 or len(field)!=40:
        raise ValueError("incomplete trials")
    grid = index(load(root/"reg-q.jsonl"),lambda q:q["track"])
    for r in [*single.values(),*field.values()]:
        inspect(r)
    for r in field.values():
        q = grid[r["track"]]
        if len(r["cars"])!=22:
            raise ValueError("short field")
        for c in r["cars"]:
            i = c["grid"]-1
            s,p,v = q["roster"][q["grid"][i]]
            if (c["style"],c["pace"])!=(s,v) or (i!=7 and c["plan"]!=p):
                raise ValueError("unmatched driver")
    lines = ["# 虚拟安全车与临场改停","",
             "压力测试按领跑车累计里程触发，未用于推算自然比赛的触发概率。相同车手仍使用原有踏板、转向和进出站逻辑。负数表示两停或条件策略更快。","",
             "## 固定 P8，另外 21 辆车保持计划","",
             "全绿旗列为固定第 3、7 圈两停减第 5 圈一停。VSC 列为看到旗语后选停减相应一停。名次和异常依次为条件策略、中硬一停、硬中一停。罚含站内执行，碰含护墙，耗表示至少一条胎寿命归零。","",
             "|赛道|无事件秒差|VSC 减中硬秒|VSC 减硬中秒|实际进站圈|名次|异常|全场罚单|",
             "|---|---|---|---|---|---|---|---|"]
    for t in IDS:
        a,b,d = [field[t,2.7,p] for p in ("flex","base","reverse")]
        x,y,z = map(target,(a,b,d))
        if a["trigger"]!=b["trigger"] or any(c["laps"][:2]!=e["laps"][:2] for c,e in
                zip(sorted(a["cars"],key=lambda v:v["grid"]),sorted(b["cars"],key=lambda v:v["grid"]))):
            raise ValueError(("pre-decision divergence",t))
        green = target(field[t,0,"mhh"])["time"]-target(field[t,0,"base"])["time"]
        lines.append(f'|{CIRCUITS[t]}|{green:+.2f}|{x["time"]-y["time"]:+.2f}|{x["time"]-z["time"]:+.2f}|'
                     f'{"/".join(str(int(l)) for l in x["stop_laps"])}|{x["place"]}/{y["place"]}/{z["place"]}|'
                     f'{"/".join(issues(r) for r in (a,b,d))}|{"/".join(str(len(r["sanctions"])) for r in (a,b,d))}|')
    late = index(load(root/"neutral-late.jsonl"),key)
    if len(late)!=16:
        raise ValueError("incomplete lap 8 comparison")
    lines.extend(["","## 第 8 圈是否再进站","",
                  "P8 两组都在第 5 圈换硬胎。领跑车达到 7.70 圈后进入模拟 VSC。条件组若仍有进站机会则换中胎。核对全场前七圈逐圈用时及事件起点，未触发行动要与留场完全一致。负数表示条件组更快。","",
                  "|赛道|条件组进站圈|名次（条件/留场）|条件组减留场秒|最后三圈差秒|异常（条件/留场）|全场罚单|",
                  "|---|---|---|---|---|---|---|"])
    for t in IDS:
        a,b = (late[t,7.7,p] for p in ("rescue","base"))
        x,y = inspect(a),inspect(b)
        def prefix(r):
            return {c["grid"]:(c["laps"][:7],c["pace"],c["style"],c["plan"] if c["grid"]!=8 else "base")
                    for c in r["cars"]}
        if len(prefix(a))!=22 or a["trigger"]!=b["trigger"] or prefix(a)!=prefix(b):
            raise ValueError(("lap 8 prefix mismatch",t))
        if not a["calls"][7] and any(c["laps"]!=d["laps"] for c,d in zip(a["cars"],b["cars"])):
            raise ValueError(("unexplained divergence",t))
        lines.append(f'|{CIRCUITS[t]}|{"/".join(str(int(k)) for k in x["stop_laps"])}|{x["place"]}/{y["place"]}|'
                     f'{x["time"]-y["time"]:+.2f}|{sum(x["laps"][-3:])-sum(y["laps"][-3:]):+.2f}|{issues(a)}/{issues(b)}|{len(a["sanctions"])}/{len(b["sanctions"])}|')
    lines.extend(["","## 单车窗口扫描","",
                  "单车统一使用底板调校和 106% 节奏。按每组同一情境中三种一停方案的最快成绩比较，包括同窗口提前进站的一停。条件策略没有触发时保留中硬一停。单车与 P8 的进站位置、车手和调校可能不同，不能把组间差值都归给车流。","",
                  "|赛道|领跑里程（圈）|条件策略实际停站圈|比最快一停秒差|比固定两停秒差|异常（条件/中硬/硬中/同窗/固定两停）|",
                  "|---|---|---|---|---|---|"])
    for t in IDS:
        for event in (0,2.1,2.7,3.7):
            runs = [single[t,event,p] for p in ("flex","base","reverse","single","mhh")]
            x,y,z,w,h = map(target,runs)
            if not event and x["laps"]!=y["laps"]:
                raise ValueError("green mismatch")
            lines.append(f'|{CIRCUITS[t]}|{event or "无"}|{"/".join(str(int(v)) for v in x["stop_laps"])}|'
                         f'{x["time"]-min(y["time"],z["time"],w["time"]):+.2f}|{x["time"]-h["time"]:+.2f}|'
                         f'{"/".join(map(issues,runs))}|')
    return "\n".join(lines)+"\n"


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    result = report(args.root)
    with args.output.open("x",encoding="utf8",newline="\n") as f:
        f.write(result)
