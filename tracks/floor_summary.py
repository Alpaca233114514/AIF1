"""Summarize a complete paired floor sweep; no simulator state required."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from floor_probe import LEVELS, WINGS, IDS
from short_report import CIRCUITS

LABELS = {"Q":"排位","base":"中硬一停","mhh":"中硬硬两停"}


def series(rows):
    groups = {(mode,t,a,b):{} for mode in LABELS for t in IDS for a,b in WINGS}
    for r in rows:
        mode,t,x = r["session"],r["track"],r["pct"]
        d = groups[mode,t,r["front"],r["rear"]]
        if x not in LEVELS or x in d:
            raise ValueError(("duplicate or unknown setting",t,x))
        if mode=="Q":
            d[x] = r["ms"],False
        else:
            c, = r["cars"]
            stops = [5] if mode=="base" else [3,7]
            if (r["rule"]!="compact" or c["plan"]!=mode or c["stop_laps"]!=stops
                    or c["status"]!="OK" or c["completed"]!=12):
                raise ValueError(("invalid race",t,mode,x))
            # 已在站内执行的罚单同样列入。 Include served penalties as well.
            flagged = bool(r["sanctions"] or c["penalty"] or c["finish_adjustment_s"] or max(c["wear"])>=1)
            d[x] = c["time"],flagged
    if any(len(d)!=len(LEVELS) for d in groups.values()):
        raise ValueError("incomplete sweep")
    return groups


def report(rows):
    groups = series(rows)
    out = ["# 同翼角底板负荷扫描","",
           "固定 Astra、PackPilot 均衡车手、106% 目标节奏、65 N/mm、阻尼 0.60。每站四组前后翼角，每组四档底板。排位沿用原布局，12 圈正赛沿用 compact。正赛比较罚后用时。","",
           "|项目|四档有效组|100% 最快|105% 最快|110% 最快|115% 最快|115% 比 110% 快|115% 减 110% 中位数|",
           "|---|---|---|---|---|---|---|---|"]
    details = []
    for mode,label in LABELS.items():
        for clean in (False,True):
            wins = Counter()
            gaps = []
            for (m,t,a,b),d in groups.items():
                if m!=mode:
                    continue
                unit = "毫秒" if m=="Q" else "秒"
                if not clean:
                    cells = ["无有效圈" if x is None else (str(x) if m=="Q" else f"{x:.3f}")+("†" if flag else "")
                             for x,flag in (d[k] for k in LEVELS)]
                    details.append("|"+"|".join([label,CIRCUITS[t],f"{a}°/{b}°",*cells])+"|")
                if any(x is None or (clean and flag) for x,flag in d.values()):
                    continue
                best = min(x for x,_ in d.values())
                wins.update(k for k in LEVELS if d[k][0]==best)
                gaps.append(d[115][0]-d[110][0])
            values = [label+("（无罚、无胎尽）" if clean else ""),len(gaps),*(wins[x] for x in LEVELS),
                      sum(x<0 for x in gaps),f"{median(gaps):+.3f} {unit}"]
            out.append("|"+"|".join(map(str,values))+"|")
            if mode=="Q":
                break
    out.extend(["","表中仅统计四档均有成绩的组，最快并列分别计入。净样本要求四档都无罚单、终点追加或轮胎寿命归零。† 表示受罚或胎尽。排位以毫秒计，正赛以秒计。","",
                "|项目|赛道|翼角|100%|105%|110%|115%|","|---|---|---|---|---|---|---|",*details])
    return "\n".join(out)+"\n"


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    body = report(json.loads(line) for line in args.input.read_text().splitlines())
    with args.output.open("x",encoding="utf8",newline="\n") as f:
        f.write(body)
