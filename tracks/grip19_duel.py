"""Position-swapped direct ERS duels. Both cars use the same mechanical setup and stop plan."""
from concurrent.futures import ProcessPoolExecutor
import json

from constructor import AERO_TRIAL
from direct import DirectRace
from direct_lab import inputs
from dominance_probe import Trial
from game import IDS
from short_lab import Traffic
from workshop import PRESETS


class Reserve(Trial):
    def drive(self,obs):
        pedal,steer,request,pit,q = super().drive(obs)
        car = obs["car"]
        # 保存约两秒的超车电量，末圈释放。 Hold a passing reserve until the final lap.
        spend = car["attack_ticks"]>0 or obs["lap"]==obs["total_laps"] or car["energy_kj"]>300
        return pedal,steer,int(request and spend),pit,q


def duel(job):
    track,version,swap = job
    g = DirectRace(2,0,[PRESETS[0]]*2,track=track,mode="short",physics=version,aero_model=AERO_TRIAL)
    g.sample_stride = 0
    bots = [(Reserve if i==swap else Trial)(g.observe(i),"full") for i in range(2)]
    traffic = Traffic(2)
    attack = [0.,0.]
    while not g.done:
        orders = {i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots) if g.driver_active(i)}
        g.step(orders)
        traffic.sample(g)
        for i in orders:
            if g.cars[i]["overtake"]:
                attack[i] += g.cars[i]["deployment_kw"]*.1
    result = g.result()["stats"]
    keys = ("completed","adjusted_time","flag","stops")
    cars = [dict(strategy="reserve" if i==swap else "full",attack_kj=attack[i],end_kj=g.cars[i]["energy_kj"],
                 **{k:c[k] for k in keys}) for i,c in enumerate(result["cars"])]
    return dict(track=track,version=version,cars=cars,passes=traffic.moves,penalties=result["penalties"])


if __name__=="__main__":
    jobs = [(t,v,i) for t in IDS for v in ("grip-18","grip-19") for i in range(2)]
    with ProcessPoolExecutor(4) as pool:
        for row in pool.map(duel,jobs):
            print(json.dumps(row),flush=True)
