"""Compare per-circuit winners with the best fixed option, preserving failures and ties."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
from statistics import mean, median
from dominance_probe import IDS, MODES, WINGS, DELAYS
from short_report import CIRCUITS
from workshop import PRESETS

NAMES = dict(normal="<82",full="不限车速",exit="<55",fast="≥55",off="不用")
CARS = [d["car_name"] for d in PRESETS]


def matrix(rows,dimensions,options,key):
    result = {k:{} for k in product(*dimensions)}
    for r in rows:
        k,v = key(r)
        if k not in result or v not in options or v in result[k]:
            raise ValueError(("unexpected or duplicate",k,v))
        result[k][v] = r
    if any(set(d)!=set(options) for d in result.values()):
        raise ValueError("incomplete comparison")
    return result


def scores(group,options):
    # 缺成绩保留为失败，同一最快时间并列。 Keep invalid sessions and credit equal best times.
    stats = []
    for p in options:
        gaps = []
        for d in group:
            ms = d[p]["ms"]
            if ms is None:
                continue
            best = min(r["ms"] for r in d.values() if r["ms"] is not None)
            gaps.append(100*(ms-best)/best)
        stats.append((p,len(gaps),gaps.count(0),sum(x<=.1 for x in gaps),
                      mean(gaps) if gaps else None,max(gaps) if gaps else None,
                      sum(d[p]["penalties"]>0 for d in group) if "penalties" in group[0][p] else None))
    return stats


def table(out,title,headers,rows):
    out.extend(["","## "+title,"","|"+"|".join(headers.split())+"|","|"+"---|"*len(headers.split())])
    out.extend("|"+"|".join(map(str,r))+"|" for r in rows)


def summary(root):
    def read(s):
        return [json.loads(x) for x in (root/("dominance-"+s+".jsonl")).read_text().splitlines()]
    energy = matrix(read("energy"),[(True,False),IDS,range(3)],MODES,
                    lambda r:((r["q"],r["track"],r["model"]),r["mode"]))
    wings = matrix(read("wings"),[(True,False),IDS,range(3)],WINGS,
                   lambda r:((r["q"],r["track"],r["model"]),tuple(r["wings"])))
    queue = matrix(read("queue"),[(0,4),IDS],DELAYS,lambda r:((r["spread"],r["track"]),r["delay"]))
    for grid in (energy,wings):
        for (q,t,i),d in grid.items():
            for r in d.values():
                if r["start"]!=800 or (not q and r["ms"] is not None and len(r["crossing"])!=12):
                    raise ValueError("energy balance or laps missing")
    for d in queue.values():
        for r in d.values():
            actual = min((x["ms"] for x in r["attempts"] if not x["deleted"]),default=None)
            if (r["seat"]!=10 or not 1<=r["grid"]<=22 or r["ms"]!=actual
                    or r["release"] is None or r["release"]<10*r["delay"]):
                raise ValueError("inconsistent qualifying session")
    out = ["# 排位时机、能量和翼角的固定策略对照","",
           "原版 12 圈与标准维修区，Grip-17、wing-inlet-1。每个单车组 3 款车 × 8 站，正赛固定中 5 硬。目标节奏 106%，驾驶逻辑固定。时间为有效排位或罚后总用时。差距为相对同站同车型最快的百分比，均值只含有成绩的组。并列最快均计，0.1% 仅作为观察尺度。未单独剔除护墙接触。"]
    for title,grid,opts in (("原厂调校的能量释放",energy,MODES),("底板 115% 的翼角",wings,WINGS)):
        rows = []
        for q in (True,False):
            group = [d for (flag,t,i),d in grid.items() if flag==q]
            for k,n,win,near,av,worst,pen in scores(group,opts):
                name = NAMES[k] if grid is energy else f"{k[0]}°/{k[1]}°"
                pct = lambda v:"—" if v is None else f"{v:.3f}%"
                rows.append(["Q" if q else "正赛",name,n,win,near,pct(av),pct(worst),pen])
        table(out,title,"项目 方案 有效/24 最快 含最快0.1%内 平均差 最差 受罚场",rows)
    rows = []
    for q in (True,False):
        for i,name in enumerate(CARS):
            group = [wings[q,t,i] for t in IDS]
            for t,d in zip(IDS,group):
                best = min(r["ms"] for r in d.values() if r["ms"] is not None) if any(r["ms"] for r in d.values()) else None
                wins = [str(k[0]) for k,r in sorted(d.items()) if best is not None and r["ms"]==best]
                x = d[10,15]["ms"]
                rows.append(["Q" if q else "正赛",name,CIRCUITS[t],"/".join(wins),
                             x-best if x is not None else "无成绩",
                             "、".join(str(k[0]) for k in sorted(d) if d[k]["ms"] is None) or "—"])
    table(out,"跨车型复核，翼角组合以其前翼度数标识","项目 车型 赛道 最快 10°组合落后毫秒 无成绩",rows)
    rows = []
    for i,name in enumerate(CARS):
        for t in IDS:
            a,b = (energy[False,t,i][k] for k in ("normal","full"))
            gap = b["ms"]-a["ms"] if a["ms"] and b["ms"] else "—"
            rows.append([name,CIRCUITS[t],gap,round(b["crossing"][-1]-a["crossing"][-1],1) if gap!="—" else "—",
                         f'{a["penalties"]}/{b["penalties"]}'])
    table(out,"取消 82 m/s 上限的正赛变化","车型 赛道 时间差毫秒 冲线电量差kJ 罚单原/新",rows)
    out.append("\n油门指令均须超过 0.7。时间和冲线电量为不限速减 82 以下，负时间差表示不限速更快。统一起始电量，终点电量未强制相等。用冲线步采样，未使用收旗后的电量。")
    rows = []
    for q in (True,False):
        for i,name in enumerate(CARS):
            pairs = [(energy[q,t,i]["normal"],energy[q,t,i]["full"]) for t in IDS]
            valid = [(a,b) for a,b in pairs if a["ms"] and b["ms"]]
            ties = [(a,b) for a,b in valid if a["ms"]==b["ms"]]
            rows.append(["Q" if q else "正赛",name,len(valid),
                         sum(b["ms"]<a["ms"] for a,b in valid),len(ties),
                         sum(a["deployed"]==b["deployed"] and a["crossing"]==b["crossing"] for a,b in ties),
                         sum(b["ms"]>a["ms"] for a,b in valid)])
    table(out,"不限速与原策略配对，Q 只比累计放电，正赛另比逐圈电量","项目 车型 有效 更快 同时 同时且电量一致 更慢",rows)
    audit = matrix(read("requests"),[(True,False),IDS,range(3)],["full"],
                   lambda r:((r["q"],r["track"],r["model"]),r["mode"]))
    rows = []
    for key,variants in audit.items():
        q,t,i = key
        a,b = energy[key]["normal"],variants["full"]
        if any(b[field]!=energy[key]["full"][field] for field in
               ("ms","penalties","start","deployed","crossing","flag")):
            raise ValueError(("inconsistent rerun",key))
        if a["ms"] is not None and a["ms"]==b["ms"]:
            rows.append(["Q" if q else "正赛",CARS[i],CIRCUITS[t],
                         b["extra_requests"],b["empty"],b["powered"]])
    table(out,"同成绩复测，逐步检查放电请求","项目 车型 赛道 新增请求步 其中步初空电 其中有输出",rows)
    out.append("\n在不限速轨迹上对同一观测比较两种指令。每步 0.1 秒，记录该步初始电量与该步实际输出。复跑 48 组不限速样本并对照首次成绩、罚单数和能量记录。")
    rows = []
    for spread in (0,4):
        for t in IDS:
            d = queue[spread,t]
            rows.append([spread,CIRCUITS[t],*[f'{d[k]["grid"]} / {d[k]["ms"] or "无"} / {d[k]["release"]/10:g}' for k in DELAYS]])
    table(out,"单场共享 Q，固定抽签第 11 席","对手间隔秒 赛道 "+" ".join(f"{k}秒申请" for k in DELAYS),rows)
    out.append("\n每格为发车位 / 最佳有效毫秒 / 实际放行秒。全场 22 辆相同的 Astra，其他车同一时刻申请，或按原席号每席延迟 4 秒。只改目标车申请时机。相同圈速可能因先后顺序排名不同，名次变化也受其他车表现影响。")
    rows = []
    for spread in (0,4):
        group = [queue[spread,t] for t in IDS]
        for k,n,win,near,av,worst,pen in scores(group,DELAYS):
            rows.append([spread,k,n,win,near,sum(d[k]["grid"]==min(r["grid"] for r in d.values()) for d in group),
                         f'{mean(d[k]["grid"] for d in group):.2f}'])
    table(out,"同一席位四种申请时机的比较，最佳均含并列","对手间隔秒 申请秒 有效/8 最佳圈速 0.1%内 最佳发车位 平均发车位",rows)
    return "\n".join(out)+"\n"


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    body = summary(args.source)
    with args.output.open("x",encoding="utf8",newline="\n") as f:
        f.write(body)
