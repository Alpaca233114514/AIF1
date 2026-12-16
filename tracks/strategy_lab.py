"""In-process experiments on the PR30/31 weekend. No changes to the referee."""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from copy import deepcopy
from pathlib import Path

from constructor import AERO_TRIAL, FIELDS
from drivers.pace import RacingLine, race_line
from drivers.vector import Vector
from game import FIRST_SEASON, IDS
from grand_prix import GrandPrix
from qualifying import Qualifying
from workshop import PRESETS

PUSH = (94, 97, 100, 103, 106)
PLANS = {"early": (2, (4,3)), "base": (2,(5,3)), "late": (2,(6,3)),
         "two": (1,(3,2),(7,3)), "reverse": (3,(7,2))}


class Profile(Vector):
    def __init__(self, obs, intensity):
        self.intensity = intensity
        super().__init__(obs)

    def envelope(self, rows, line, grip):
        # 仅改变车手预估过弯上限，不改抓地力。 Adjust the driver's corner target only.
        self.pace = .987*self.intensity/100
        return super().envelope(rows,line,grip)


class Pilot:
    def __init__(self, obs, style, intensity):
        self.style = style
        self.factor = .986 if style=="attack" else .949
        self.driver = Profile(obs,intensity) if style=="vector" else RacingLine(obs,self.factor)

    def drive(self, obs):
        if self.style=="vector":
            return self.driver.drive(obs)
        v,left,boost = race_line(obs,self.factor,self.driver)
        return dict(v=v,left=left,boost=boost)


def tyre_request(c, turn, plan):
    if turn==0:
        return plan[0]
    if c["lane"]=="TRACK" and c["stops"]+1<len(plan):
        lap,tyre = plan[c["stops"]+1]
        if c["lap"]>=lap:
            return tyre
    return 0


def create(track, designs, q):
    kw = dict(track=track,designs=designs,aero_model=AERO_TRIAL)
    return (Qualifying(len(designs),0,stage="Q",**kw) if q else
            GrandPrix(len(designs),0,mode="short",**kw))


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


def solo(job):
    track, car, style, intensity, setup, plan = job
    d = deepcopy(PRESETS[car])
    if setup:
        part,key,value = setup
        d[part][key] = value
    g = create(track,[d],plan is None)
    g.sample_stride = 0
    pilot = Pilot(g.observe(0),style,intensity)
    log = Log()
    while not g.done:
        orders = {}
        if g.driver_active(0):
            obs = g.observe(0)
            cmd = pilot.drive(obs)
            cmd["pit"] = 0 if not plan else tyre_request(obs["car"],g.turn,PLANS[plan])
            orders[0] = cmd
            log.sample(g,0)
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
            yield (track,0,"vector",push,None,None)
            yield (track,0,"vector",push,None,"base")
        for plan in PLANS:
            if plan!="base":
                yield (track,0,"vector",100,None,plan)
        for car in range(3):
            for style in ("vector","attack","pace"):
                if car==0 and style=="vector":
                    continue
                for plan in (None,"base"):
                    yield (track,car,style,100,None,plan)
        for part,group in FIELDS.items():
            for key,spec in group.items():
                if spec[-1]:
                    for val in spec[2:4]:
                        yield (track,0,"vector",100,(part,key,val),None)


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
    p.add_argument("--holdout",action="store_true")
    args = p.parse_args()
    run(solo,jobs(IDS[4:] if args.holdout else FIRST_SEASON),args.output,args.workers)
