"""Produce local spectator snapshots, without writing to a league or running external bots."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import gzip
import json
from pathlib import Path

from constructor import Machine, BUILD_BUDGET, normalize
from direct_lab import inputs
from game import PLAY_TRACKS, ROOT
from surface import SurfaceRace
from traffic_lab import PackPilot
from wet_probe import Pilot, GRID

MODELS = ("meridian-03","meridian-06","meridian-07","astra","swift","apex","nova")
NAMES = "Orion Kestrel Vortex Atlas Comet Pulse Helix Zenith Stratus Vega Eclipse Lynx Falcon Mistral Solstice".split()
DRY = ("base","reverse","mhm","two","base","reverse","mhm","base","late","two","base")*2


def grid():
    designs = [normalize(json.loads((ROOT/"designs"/(name+".json")).read_text("utf8"))) for name in MODELS]
    for i,name in enumerate(NAMES):
        car = deepcopy(designs[i%len(MODELS)])
        car["car_name"] = name
        car["power_unit"]["power_kw"] -= 5*(1+i//7)
        front,rear = car["front_wing"],car["rear_wing"]
        front["width"] = round(front["width"]-.01*(i%4+1),2)
        rear["chord"] = round(rear["chord"]-.01*(i%3+1),2)
        suspension = car["suspension"]
        suspension["ride_height"] = round(suspension["ride_height"]+.001*(i%3-1),3)
        designs.append(car)
    for car in designs:
        if Machine(car).cost>BUILD_BUDGET:
            raise ValueError(car["car_name"])
    return designs


def snapshot(frame):
    # 仅裁剪观赛副本，保留原始时间和朝向。 Thin only spectator copies, preserving time and yaw.
    cars = []
    for c in frame["cars"]:
        out = c.copy()
        for key in ("splits","wheel_grip","fy_front","fy_rear","stock","used","hold_ms"):
            out.pop(key,None)
        out["tyres"] = {key:c["tyres"][key] for key in ("life","temperature")}
        cars.append(out)
    row = dict(frame,cars=cars)
    if "telemetry" in frame:
        keep = ("throttle","brake","reasons","brake_n","pit_target","controller")
        row["telemetry"] = [{k:v for k,v in trace.items() if k in keep} for trace in frame["telemetry"]]
    return json.dumps(row,separators=(",",":"))


def simulate(job):
    folder,track = job
    wet = track=="silverstone"
    designs = grid()
    race = SurfaceRace(22,0,designs,track=track,mode="short",weather="lasting" if wet else "dry")
    race.sample_stride = 2 if track=="abudhabi" else 4
    plans,pilot = (GRID,Pilot) if wet else (DRY,PackPilot)
    bots = [pilot(race.observe(i),"normal",plan,98 if wet else 103+i%4) for i,plan in enumerate(plans)]
    target = folder/(track+".json.gz")
    meta = dict(header=race.header(),names=[d["car_name"] for d in designs],
                stride=race.sample_stride,spectator_only=True)
    with gzip.open(target,"xt",encoding="utf8",compresslevel=1) as stream:
        stream.write(json.dumps(meta)[:-1]+',"frames":['+snapshot(race.frame()))
        while not race.done:
            frame = race.step({i:inputs(race,i,b,race.observe(i)) for i,b in enumerate(bots)
                               if race.driver_active(i)})
            if "cars" in frame:
                stream.write(","+snapshot(frame))
        stream.write('],"result":'+json.dumps(race.result())+'}')
    return track,race.turn,sum(c["completed"]==race.laps for c in race.cars)


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    cli.add_argument("--track",choices=PLAY_TRACKS)
    args = cli.parse_args()
    folder = args.output/"回放"
    folder.mkdir(parents=True,exist_ok=False)
    tracks = [args.track] if args.track else PLAY_TRACKS
    with ProcessPoolExecutor(args.workers) as pool:
        for result in pool.map(simulate,[(folder,t) for t in tracks]):
            print(*result,flush=True)
