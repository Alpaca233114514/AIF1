"""Frozen Meridian probe. Compare stock tyre plans or a common setup grid."""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import product

from game import Game, IDS, ROOT
from grand_prix import GrandPrix

sys.path.insert(0,str(ROOT/"drivers"))
from meridian import Meridian

WINGS = ("5:8","7:10","9:12","10:15","11:14","12:16","13:17","14:16",
         "15:18","16:21","18:26","20:29","22:32","24:34")
PLANS = ("MH-5 HM-7 SM-4 MS-8 SH-4 HS-8 SMH-3-7 SMS-3-9 MSM-4-8 MHM-4-8 "
         "MH-4 MH-6 HM-6 HM-8 SH-3 HS-9 SMH-2-6 SMH-3-8 SMH-2-7 SMM-2-7 "
         "MMS-5-10 MHS-5-10 HSM-5-7 MSH-5-7 HMH-4-8").split()


def jobs(suite,physics):
    for track in IDS:
        if suite=="stops":
            for plan in PLANS:
                yield track,physics,"03",None,plan
        else:
            for model,wing in product(("03","06","07"),WINGS):
                plan = "MHM-4-8" if track=="barcelona" else "HM-7"
                yield track,physics,model,wing,plan if suite=="race" else None


def run(job):
    track,physics,model,wing,plan = job
    design = json.loads((ROOT/"designs"/f"meridian-{model}.json").read_text("utf8"))
    if wing:
        design["front_wing"]["angle"],design["rear_wing"]["angle"] = map(int,wing.split(":"))
    options = dict(track=track,physics=physics,designs=[design])
    g = GrandPrix(1,0,mode="short",**options) if plan else Game(1,0,**options)
    g.sample_stride = 0
    pilot = Meridian(g.observe(0))
    if plan:
        sequence,*laps = plan.split("-")
        requests = dict(zip([0,*map(int,laps)],map(" SMH".index,sequence),strict=True))
    exhausted = False
    while not g.done:
        orders = {}
        if g.driver_active(0):
            obs = g.observe(0)
            action = pilot.drive(obs)
            if plan:
                c = obs["car"]
                exhausted |= min(g.rubber[0].life)==0
                lap = obs["lap"] if g.turn else 0
                # 错过窗口后不补发后续错序请求。 Do not advance a missed stop sequence.
                ready = c["lane"]=="TRACK" and not c["pit"]["requested"]
                on_plan = c["stops"]==sum(0<k<lap for k in requests)
                action = (*action[:3],requests.get(lap,0) if ready and on_plan else 0)
            orders[0] = g.decode(0," ".join(map(str,action)))
        g.step(orders)
    stats = g.result()["stats"]
    car = stats["cars"][0]
    actual = None
    if plan:
        actual = "".join(x["compound"][0] for x in g.history[0])
        actual += "".join("-"+str(round(x["s"]/g.length)) for x in g.history[0][1:])
    return dict(track=track,physics=physics,model=model,wing=wing,plan=plan,actual=actual,
                exhausted=exhausted,flag=car["flag"],seconds=car["adjusted_time"],
                penalties=len(stats["penalties"]))


if __name__=="__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("suite",choices=("lap","stops","race"))
    cli.add_argument("--physics",choices=("grip-18","grip-19"),default="grip-19")
    cli.add_argument("--workers",type=int,default=6)
    args = cli.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        for result in pool.map(run,jobs(args.suite,args.physics)):
            print(json.dumps(result),flush=True)
