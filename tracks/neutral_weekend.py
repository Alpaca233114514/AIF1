"""Run one local shared Q and a 12-lap strategy weekend with an optional race-control drill."""
import argparse
import json
from pathlib import Path
from game import IDS
from regulation_lab import qualify
from neutral_lab import drive

SCENARIOS = {"normal":0,"miss":2.10,"early":2.70,"late":3.70,"rescue":7.70}


def weekend(track,seed,scenario,seats,policy):
    q = qualify((track,seed,0))
    roster = [q["roster"][i] for i in q["grid"]]
    names = [q["names"][i] for i in q["grid"]]
    for grid in seats:
        style,_,pace = roster[grid-1]
        roster[grid-1] = (style,policy,pace)
    result = drive(track,SCENARIOS[scenario],names,roster)
    result.update(qualifying=q,scenario=scenario)
    for c in result["cars"]:
        i = c["grid"]-1
        c.update(entry=q["grid"][i],setup=names[i],decision=result["calls"][i])
    return result


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--track",choices=IDS,default="suzuka")
    p.add_argument("--seed",type=int,default=7)
    p.add_argument("--scenario",choices=SCENARIOS,default="normal")
    p.add_argument("--seats",type=int,nargs="+",choices=range(1,23),default=[8])
    p.add_argument("--policy",choices=("flex","base","reverse","single","mhh","rescue"),default="flex")
    a = p.parse_args()
    if a.output.exists():
        p.error("choose a new result file")
    r = weekend(a.track,a.seed,a.scenario,a.seats,a.policy)
    with a.output.open("x",encoding="utf8",newline="\n") as f:
        json.dump(r,f,ensure_ascii=False,indent=2)
    print("发车  完赛  计划  实际进站圈  罚后用时  接触")
    for c in r["cars"]:
        print(c["grid"],c["place"],c["plan"],c["stop_laps"],c["time"],c["hits"])
