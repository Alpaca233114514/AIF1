"""Matched grids, one-stop head-to-head races and sustained position exchanges."""
import argparse
from collections import Counter
from direct_lab import PLANS, Log, run, inputs
from drivers.free import Driver
from drivers.feedback import Feedback
from game import IDS, FIRST_SEASON
from direct import DirectRace
from constructor import AERO_TRIAL
from pit_diagnosis import scaled
from strategy_lab import tyre_request
from drivers.passer import Passer
from ladder_rules import points
from workshop import PRESETS


class PassingFeedback(Passer,Feedback):
    pass


def controller(name,obs):
    if name=="pass-memory":
        return PassingFeedback(obs)
    if name=="memory":
        return Feedback(obs)
    if name.startswith("pass"):
        return Passer(obs,pace=float(name[4:])/100)
    return Driver(obs,pace=float(name)/100)


class Exchanges:
    def __init__(self):
        self.events = []
        self.pending = None
        self.leader = 0
        self.last = {}
        self.contact_ticks = 0
        self.near = [Counter(),Counter()]

    def sample(self, g, orders):
        a,b = g.cars
        t = g.turn
        if len(orders)<2 or a["finish"] is not None or b["finish"] is not None:
            return
        delta = a["s"]-b["s"]
        ahead = 0 if delta>=0 else 1
        lane = any(c["lane"]!="TRACK" or p["phase"] not in ("RACING","REQUESTED")
                   for p,c in zip(g.pits,g.cars))
        contact = bool(g.control.touching)
        self.contact_ticks += contact
        if contact:
            self.last["contact"] = t
        # 不同停站总数不能永久排除赛道超越。 Different stop totals do not imply pit activity.
        if lane:
            self.last["pit_cycle"] = t
        if g.control.vsc or any(c["race_flag"]!="GREEN" for c in (a,b)):
            self.last["flag"] = t
        if not lane and abs(delta)<55:
            i = 1-ahead
            n = self.near[i]
            n["near"] += 1
            if abs(a["left"]-b["left"])<2.4:
                n["inline"] += 1
                if orders[i]["pedal"]<0:
                    n["brake"] += 1
            else:
                n["offset"] += 1
                if abs(delta)<5.4:
                    n["overlap"] += 1
        if ahead==self.leader:
            self.pending = None
            return
        if self.pending is None:
            self.pending = dict(turn=t,seat=ahead,lap=g.cars[ahead]["lap"],s=round(a["s"]%g.length,2),
                                stops=[a["stops"],b["stops"]])
        # Require clearance and two seconds ahead. 车身清空并保持领先两秒。
        since = self.pending["turn"]
        if t-since>=20 and abs(delta)>max(a["length"],b["length"]):
            cause = next((k for k in ("pit_cycle","contact","flag") if self.last.get(k,-100)>=since-30),
                         "launch" if since<=150 else "track")
            self.events.append(dict(self.pending,kind=cause,confirmed=t))
            self.pending = None
            self.leader = ahead


def race(job):
    track, roster, plans, *options = job
    mode = options[0] if options else "short"
    g = DirectRace(2,0,[PRESETS[0]]*2,track=track,mode=mode,aero_model=AERO_TRIAL)
    schedule = [scaled(PLANS[p],g.laps) for p in plans] if plans else None
    g.sample_stride = 0
    bots = [controller(n,g.observe(i)) for i,n in enumerate(roster)]
    logs = [Log(),Log()]
    meter = Exchanges()
    while not g.done:
        orders = {}
        for i,bot in enumerate(bots):
            if g.driver_active(i):
                obs = g.observe(i)
                cmd = inputs(g,i,bot,obs)
                if plans:
                    # Detach pit choice only. 只替换换胎计划，驾驶不变。
                    cmd["pit"] = tyre_request(obs["car"],g.turn,schedule[i])
                orders[i] = cmd
        g.step(orders)
        meter.sample(g,orders)
        for i in orders:
            logs[i].sample(g,i)
    stats = g.result()["stats"]
    cars = []
    for i,c in enumerate(stats["cars"]):
        status = "DSQ" if c["flag"]=="BLACK" else "OK" if c["finish"] is not None else "DNF"
        cars.append(dict(logs[i].summary(c),pilot=roster[i],grid=i+1,classified=c["classified"],status=status,
            lap_start=c["lap_start"],finish=c["finish"],penalty_s=c["penalty_s"],
            finish_adjustment_s=c["finish_adjustment_s"],near=dict(meter.near[i])))
    return dict(track=track,mode=mode,roster=roster,plans=plans,events=meter.events,contacts=meter.contact_ticks,
                sanctions=stats["penalties"],cars=points(cars,mode))


def cases(suite):
    for track in IDS:
        if suite=="base":
            for roster in (("memory","109.5"),("109.5","memory"),("100","106"),("106","100")):
                yield track,roster,None
        elif suite=="pass":
            for roster in (("100","pass106"),("pass106","100"),("pass100","pass106"),("pass106","pass100")):
                yield track,roster,None
        elif suite=="memory":
            for roster in (("pass-memory","pass109.5"),("pass109.5","pass-memory")):
                yield track,roster,None
        elif suite in ("gp","gp-pass") and track in FIRST_SEASON:
            for plans in (("two","base"),("base","two")):
                yield track,(("100",)*2 if suite=="gp" else ("pass100",)*2),plans,"gp"
        elif suite=="pit":
            for plans in (("two","base"),("base","two")):
                yield track,("pass106","pass106"),plans


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("suite",choices=("base","pass","pit","gp","gp-pass","memory"))
    parser.add_argument("output")
    parser.add_argument("--workers",type=int,default=4)
    a = parser.parse_args()
    run(race,cases(a.suite),a.output,a.workers)
