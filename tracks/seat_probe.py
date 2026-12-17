"""Single-seat counterfactuals, with the other 21 programs and strategies held fixed."""
import argparse
import json
from pathlib import Path
from direct_lab import run
from regulation_lab import PLANS,gridrace
from game import IDS


def focal(q):
    # 只看发车表，不看正赛结果。 Select before inspecting the race classification.
    return min((i for i,e in enumerate(q["grid"],1) if i>1 and len(PLANS[q["roster"][e][1]])==3),
               key=lambda i:(abs(i-8),i))


def rerun(job):
    q,plan = job
    if plan=="finish":
        PLANS[plan] = (2,(3,3),(10,1))
    if plan=="m3h":
        PLANS[plan] = (2,(3,3))
    position = focal(q)
    entry = q["grid"][position-1]
    roster = q["roster"][:]
    style,original,pace = roster[entry]
    roster[entry] = (style,plan,pace)
    return dict(gridrace((dict(q,roster=roster),"compact",False)),position=position,original=original,plan=plan)


def load(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=8)
    options = p.add_mutually_exclusive_group()
    options.add_argument("--window",action="store_true")
    options.add_argument("--finish",action="store_true")
    args = p.parse_args()
    jobs = []
    for name in ("q","rotated"):
        grids = load(args.source/f"reg-{name}.jsonl")
        if sorted(q["track"] for q in grids)!=sorted(IDS):
            raise ValueError("missing or duplicate qualifying")
        if args.window or args.finish:
            jobs.extend((q,plan) for q in grids if q["roster"][q["grid"][focal(q)-1]][1]=="mhh"
                        for plan in (("finish",) if args.finish else ("m3h","early")))
        else:
            jobs.extend((q,plan) for q in grids for plan in ("base","reverse"))
    run(rerun,jobs,args.output,args.workers)
