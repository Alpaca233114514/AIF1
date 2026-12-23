"""Run the direct-control baseline from public telemetry and record tire and classification data."""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from copy import deepcopy
from pathlib import Path

from constructor import AERO_TRIAL, FIELDS
from drivers.free import Driver
from direct import DirectQ, DirectRace
from game import FIRST_SEASON, GRIP19, IDS
from workshop import PRESETS

PUSH = (94, 97, 100, 103, 106)
PLANS = {"early": (2, (4,3)), "base": (2,(5,3)), "late": (2,(6,3)),
         "two": (1,(3,2),(7,3)), "reverse": (3,(7,2))}


STYLES = {"centre":0., "inside":.55, "outside":-.55}


def create(track, designs, q, *, legacy_timing=False):
    # Keep the original control and intervention runs on the same engine.
    kw = dict(track=track,designs=designs,aero_model=AERO_TRIAL,physics=GRIP19)
    return (DirectQ(len(designs),0,stage="Q",legacy_timing=legacy_timing,**kw) if q else
            DirectRace(len(designs),0,mode="short",**kw))


class Log:
    def __init__(self):
        self.wear = []
        self.peak = 0.
        self.laps = []
        self.stop_laps = []

    def sample(self, game, i):
        c = game.cars[i]
        if len(self.wear)<=c["stops"]:
            if self.wear:
                self.stop_laps.append(game.pits[i]["line"]/game.length)
            self.wear.append(0.)
        self.peak = max(self.peak,max(game.rubber[i].skin))
        self.wear[-1] = max(self.wear[-1],c["wear"])
        if c["completed"]>len(self.laps):
            self.laps.append(c["last_lap"])

    def summary(self, c):
        return dict(wear=self.wear,peak_c=self.peak,laps=self.laps,stop_laps=self.stop_laps,
                    slides=c["slides"],flag=c["flag"],reason=c["reason"],penalty=c["penalty_s"],
                    damage=c.get("aero_damage"),time=c["adjusted_time"],completed=c["completed"])


def inputs(game,i,pilot,obs):
    if isinstance(pilot,Driver) and obs.get("reverse"):
        return game.decode(i,pilot.command(obs))
    act = pilot.drive(obs)
    return game.decode(i,"D "+" ".join(map(str,act if "qualifying" in obs else act[:4])))


def solo(job):
    track, car, style, intensity, setup, plan = job
    d = deepcopy(PRESETS[car])
    if setup:
        part,key,value = setup
        d[part][key] = value
    g = create(track,[d],plan is None)
    g.sample_stride = 0
    pilot = Driver(g.observe(0),pace=intensity/100,width=STYLES[style],plan=PLANS.get(plan))
    log = Log()
    while not g.done:
        orders = {}
        if g.driver_active(0):
            obs = g.observe(0)
            orders[0] = inputs(g,0,pilot,obs)
        g.step(orders)
        if orders:
            log.sample(g,0)
    result = g.result()["stats"]
    row = log.summary(result["cars"][0])
    if not plan:
        row.update(q=result["qualifying"]["best_ms"][0],attempts=g.lap_log[0])
    return dict(track=track,car=car,style=style,push=intensity,setup=setup,plan=plan,**row)


def jobs(tracks):
    for track in tracks:
        for push in PUSH:
            yield (track,0,"centre",push,None,None)
            yield (track,0,"centre",push,None,"base")
        for plan in PLANS:
            if plan!="base":
                yield (track,0,"centre",100,None,plan)
        for car in range(3):
            for style in STYLES:
                if car==0 and style=="centre":
                    continue
                for plan in (None,"base"):
                    yield (track,car,style,100,None,plan)
        for part,group in FIELDS.items():
            for key,spec in group.items():
                if spec[-1]:
                    for val in spec[2:4]:
                        yield (track,0,"centre",100,(part,key,val),None)


def run(func, cases, output, workers):
    with Path(output).open("x",encoding="utf8") as f, ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(func,job) for job in cases]
        for count,future in enumerate(as_completed(futures),1):
            print(json.dumps(future.result(),separators=(",",":")),file=f,flush=True)
            if count%40==0 or count==len(futures):
                print(count,len(futures),flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output")
    p.add_argument("--workers",type=int,default=5)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--holdout",action="store_true")
    group.add_argument("--extended",action="store_true")
    group.add_argument("--ablation",action="store_true")
    args = p.parse_args()
    cases = jobs(IDS[4:] if args.holdout else FIRST_SEASON)
    if args.extended or args.ablation:
        values = (109.5,) if args.ablation else (109,112,115,120,130)
        cases = [(k,0,"centre",v,None,plan) for k in (IDS if args.ablation else FIRST_SEASON)
                 for v in values for plan in (None,"base")]
    run(solo,cases,args.output,args.workers)
