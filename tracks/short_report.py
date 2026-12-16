"""Audit shared starting grids, stop execution and on-track passes, then export Markdown."""
from collections import Counter
import argparse
import json
from pathlib import Path
from statistics import mean

from game import IDS
from short_lab import PLANS, swap_plans, stagger

CIRCUITS = dict(shanghai="上海",monaco="摩纳哥",barcelona="巴塞罗那",miami="迈阿密",
                monza="蒙扎",silverstone="银石",suzuka="铃鹿",spa="斯帕")
STYLES = dict(normal="均衡",qualify="排位冲刺",attack="新胎进攻",manage="旧胎管理",defend="主动防守")


def read(base,name):
    return [json.loads(line) for line in (base/f"short-{name}.jsonl").read_text().splitlines()]


def two(c):
    return len(PLANS[c["plan"]])==3


def validate(q,r):
    if len(r["cars"])!=22 or sorted(c["grid"] for c in r["cars"])!=list(range(1,23)):
        raise ValueError("missing grid slots")
    for c in r["cars"]:
        e = q["grid"][c["grid"]-1]
        if (c["entry"]!=e or c["q_ms"]!=q["times"][e] or
                (c["style"],c["plan"],c["pace"])!=tuple(q["roster"][e])):
            raise ValueError("grid or pilot changed")
        if c["status"]=="OK" and [round(x) for x in c["stop_laps"]]!=[x for x,_ in PLANS[c["plan"]][1:]]:
            raise ValueError((r["track"],e,"stops differ",c["stop_laps"]))


def unique(rows):
    mapping = {r["track"]:r for r in rows}
    if sorted(mapping)!=sorted(IDS) or len(rows)!=len(IDS):
        raise ValueError("expected one race per circuit")
    return mapping


def report(base):
    q = unique(read(base,"q"))
    field = read(base,"field")
    groups = {"原规则":unique([r for r in field if r["factor"]==100]),
              "候选":unique([r for r in field if r["factor"]==112]),
              "交换":unique(read(base,"swap")),"错峰":unique(read(base,"stagger"))}
    groups["复抽"] = unique(read(base,"repeat"))
    for label,races in groups.items():
        for t,r in races.items():
            source = r["qualifying"] if label=="复抽" else q[t]
            expected_seed = 11 if label=="复抽" else 7
            if (source["seed"]!=expected_seed or r["seed"]!=expected_seed or source["track"]!=t or
                    sorted(source["grid"])!=list(range(22)) or not any(source["times"])):
                raise ValueError("wrong qualifying session")
            validate({"交换":swap_plans,"错峰":stagger}.get(label,lambda a:a)(source),r)
            if (r["factor"],r["cap"])!=(100 if label=="原规则" else 112,
                                       60 if t=="monaco" else 80 if label=="原规则" else 100):
                raise ValueError("incorrect trial settings")
    out = ["# 八站 12 圈复测数据","",
           "每站共享一场 Q，四组正赛复用同一发车表。交换组在同风格同节奏的两车间互换策略。错峰组保留候选组首停，把中硬硬和硬中硬的第二停推迟到第 9 和第 8 圈。前四组互相关联。复抽组重新抽取排位出站顺序，每站另外独立跑一次 Q 和正赛。","",
           "## 两车换位对照","",
           "每站中硬硬分别与中硬、硬中一停交锋，各跑两种发车顺序。两车都用 106% 目标节奏。限速列仅针对常规维修区，摩纳哥保持 60 km/h。","",
           "|等效里程倍率|限速 km/h|两停胜场 / 32|两停后发获胜 / 16|一停用尽轮胎|两停赢过的赛道及次数|",
           "|---|---|---|---|---|---|"]
    duel = read(base,"duel")
    contrast = read(base,"contrast")
    for k,cap in ((100,80),(115,80),(118,80),(100,100),(112,80),(112,100)):
        runs = [r for r in (contrast if k==112 or cap==100 else duel)
                if r["factor"]==k and r.get("cap",80) in (cap,60)]
        # Monaco deliberately retains 60 in both arms. 两组窄通道参数相同，按对阵去重。
        seen = {}
        for r in runs:
            key = (r["track"],tuple(c["plan"] for c in sorted(r["cars"],key=lambda c:c["grid"])))
            if key in seen and seen[key]!=r:
                raise ValueError("inconsistent repeats")
            seen[key] = r
        if len(seen)!=32:
            raise ValueError("incomplete duel series")
        winners = [r for r in seen.values() if two(r["cars"][0])]
        worn = sum(max(c["wear"])>=1 for r in seen.values() for c in r["cars"] if not two(c))
        counts = Counter(r["track"] for r in winners)
        names = "、".join(CIRCUITS[t]+str(counts[t]) for t in IDS if counts[t]) or "无"
        out.append(f'|{k}%|{cap}|{len(winners)}|{sum(r["cars"][0]["grid"]==2 for r in winners)}|{worn}|{names}|')
    out.extend(["","## 无车流的策略差距","",
        "106% 节奏，候选规则。下表按罚后用时比较。正数表示两停更慢，单位为秒。","",
        "|赛道|最佳一停|最佳两停|最快两停减最快一停|原软中硬减最快一停|",
        "|---|---|---|---|---|"])
    solo = read(base,"solo")
    for t in IDS:
        cars = [r["cars"][0] for r in solo if r["track"]==t]
        if len(cars)!=8 or not all(c["status"]=="OK" for c in cars):
            raise ValueError("incomplete solo series")
        a,b = [min((c for c in cars if two(c)==v),key=lambda c:c["time"]) for v in (False,True)]
        old = next(c for c in cars if c["plan"]=="two")
        out.append(f'|{CIRCUITS[t]}|{a["plan"]}|{b["plan"]}|{b["time"]-a["time"]:+.2f}|{old["time"]-a["time"]:+.2f}|')
    out.extend(["","## 22 车混战","",
        "|组别|完赛 / 176|杆位胜|两停胜|两停领奖台|两停分 / 288|用尽轮胎车次|赛道超越|接触车次累计|实线罚单|",
        "|---|---|---|---|---|---|---|---|---|---|"])
    for name,rows in groups.items():
        cars = [c for r in rows.values() for c in r["cars"]]
        winners = [c for c in cars if c["place"]==1]
        pts = sum(c["points"] for c in cars if two(c))
        podium = sum(two(c) and (c["place"] or 99)<=3 for c in cars)
        moves = sum(len(r["moves"]) for r in rows.values())
        line = sum(s["reason"]=="pit_line" for r in rows.values() for s in r["sanctions"])
        out.append(f'|{name}|{sum(c["status"]=="OK" for c in cars)}|{sum(c["grid"]==1 for c in winners)}|'
                   f'{sum(map(two,winners))}|{podium}|{pts:g}|{sum(max(c["wear"])>=1 for c in cars)}|{moves}|{sum(c["hits"] for c in cars)}|{line}|')
    out.extend(["","每格依次为冠军驾驶风格、策略、发车位与全场两停总分。","",
                "|赛道|原规则|候选|交换|错峰|复抽|","|---|---|---|---|---|---|"])
    for t in IDS:
        line = [CIRCUITS[t]]
        for rows in groups.values():
            cars = rows[t]["cars"]
            c = cars[0]
            score = sum(j["points"] for j in cars if two(j))
            line.append(f'{STYLES[c["style"]]} {c["plan"]} P{c["grid"]} · {score:g}分')
        out.append("|"+"|".join(line)+"|")
    for name,rows in groups.items():
        out.extend(["",f"### {name}组","",
            "|风格|车次|平均发车位|平均完赛位|胜场|每车积分|一停分|两停分|超越|每车接触次数|",
            "|---|---|---|---|---|---|---|---|---|---|"])
        for style,label in STYLES.items():
            cars = [c for r in rows.values() for c in r["cars"] if c["style"]==style]
            moves = sum(1 for r in rows.values() for e in r["moves"]
                        if any(c["grid"]==e["by"]+1 and c["style"]==style for c in r["cars"]))
            a,b = [sum(c["points"] for c in cars if two(c)==v) for v in (False,True)]
            out.append(f'|{label}|{len(cars)}|{mean(c["grid"] for c in cars):.2f}|'
                       f'{mean(c["place"] for c in cars if c["place"]):.2f}|{sum(c["place"]==1 for c in cars)}|'
                       f'{(a+b)/len(cars):.2f}|{a:g}|{b:g}|{moves}|{mean(c["hits"] for c in cars):.2f}|')
    out.extend(["","超越按累计距离计算，排除起步前 15 秒、套圈、进出站、旗区、接触和已完赛车。"
                "换位前 3 秒至确认时检查两车，连续领先至少 2 秒并完全超过一个车长才计入。接触按每车涉及的连续事件计，含护墙，不代表责任。",""])
    return "\n".join(out)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    body = report(args.base)
    with args.output.open("x",encoding="utf8",newline="\n") as f:
        f.write(body)
