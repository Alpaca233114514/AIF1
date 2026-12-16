"""Measure pit loss at common timing gates under unchanged direct-control rules."""
import argparse

from direct import DirectRace
from direct_lab import PLANS, Log, inputs, run
from game import IDS, FIRST_SEASON, DT
from drivers.free import Driver
from constructor import AERO_TRIAL
from workshop import PRESETS

PLANS_TEST = {**PLANS, "mmh":(2,(4,2),(8,3)), "mms":(2,(5,2),(10,1)),
              "smh":(1,(2,2),(6,3)), "sms":(1,(3,2),(9,1)),
              "hms":(3,(6,2),(10,1)), "mhm":(2,(4,3),(8,2))}


def scaled(plan, laps):
    return (plan[0], *((round(lap*laps/12),tyre) for lap,tyre in plan[1:]))


def gates(length, laps, start, end):
    if not -length<start<0<end<length+start:
        raise ValueError("overlapping pit timing zones")
    return [lap*length+offset for lap in range(1,laps) for offset in (start,end)]


def session(job):
    track,mode,plan,pace = job
    g = DirectRace(1,0,[PRESETS[0]],track=track,mode="short" if mode=="short" else "gp",aero_model=AERO_TRIAL)
    if isinstance(mode,int):
        # 实验距离沿用原折算方法。 Keep reference wear distance and the full pit lane.
        g.scale = g.laps/mode
        g.laps = mode
    g.sample_stride = 0
    stops = scaled(PLANS_TEST[plan],g.laps)
    pilot = Driver(g.observe(0),pace=pace,plan=stops)
    log = Log()
    # 进站前开始制动，出站后需要再加速。 Compare identical sections including approach and reacceleration.
    start,end = g.entry-300,g.stewards.end+300
    marks = gates(g.length,g.laps,start,end)
    times = []
    service = 0
    lane = 0
    while not g.done:
        c = g.cars[0]
        s = c["s"]
        active = g.driver_active(0)
        orders = {0:inputs(g,0,pilot,g.observe(0))} if active else {}
        lane += int(c["lane"]!="TRACK" and active)
        service += int(c["lane"]=="SERVICE" and active)
        g.step(orders)
        if not active:
            continue
        log.sample(g,0)
        at = g.cars[0]["s"]
        if len(times)<len(marks) and s<marks[len(times)]<=at:
            times.append(DT*(g.turn-1+(marks[len(times)]-s)/(at-s)))
    car = g.result()["stats"]["cars"][0]
    row = log.summary(car)
    ok = (car["classified"] and car["completed"]==g.winner and car["finish"] is not None and
          [round(k) for k in log.stop_laps]==[k for k,_ in stops[1:]] and len(times)//2==car["completed"]-1)
    return dict(row,planned=g.laps,track=track,mode=mode,plan=plan,pace=pace,ok=ok,start=start,end=end,
                scale=g.scale,lane_s=lane*DT,service_s=service*DT,elapsed=car["finish"],
                windows=[b-a for a,b in zip(times[::2],times[1::2])])


def partition(one,two):
    if not one["ok"] or not two["ok"] or any(one[k]!=two[k] for k in
            ("track","mode","pace","start","end","completed")):
        raise ValueError("incompatible runs")
    # 只比较发生进站的过线区间。 Other windows stay in the on-track residual.
    stops = {round(i)-1 for r in (one,two) for i in r["stop_laps"]}
    zone = sum(two["windows"][i]-one["windows"][i] for i in stops)
    net = two["time"]-one["time"]
    raw = two["elapsed"]-one["elapsed"]
    return dict(zone=zone, recovered=zone-raw, adjustment=net-raw, net=net)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--workers",type=int,default=5)
    p.add_argument("--suite",choices=["base","pace","gp","distance"],default="base")
    a = p.parse_args()
    plans = ("base","two") if a.suite=="gp" else tuple(PLANS_TEST)
    cases = [(k,"gp" if a.suite=="gp" else "short",n,1.06 if a.suite=="pace" else 1.)
             for k in (FIRST_SEASON if a.suite=="gp" else IDS) for n in plans]
    if a.suite=="distance":
        cases = [(k,n,p,1.) for k in FIRST_SEASON for n in (24,36) for p in ("base","two")]
    run(session,cases,a.output,a.workers)
