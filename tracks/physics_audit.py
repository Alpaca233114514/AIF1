"""Independent force checks over parameter combinations and a deterministic sequence of reversals."""
from copy import deepcopy
from math import isfinite, sqrt
from random import Random

from constructor import FIELDS
from game import Game
from workshop import PRESETS


def audit():
    rng = Random(739)
    count = 0
    max_balance = max_budget = 0.
    for i in range(40):
        design = deepcopy(PRESETS[0])
        for part,fields in FIELDS.items():
            for key,spec in fields.items():
                design[part][key] = rng.choice((spec[2],spec[3],design[part][key]))
        game = Game(1,i,[design])
        mass = game.machines[0].mass
        car = game.cars[0]
        car.update(s=15.,left=0.,v=rng.uniform(5,96))
        for tick in range(240):
            if tick%5==0:
                action = dict(v=rng.choice([96.,0.,car["v"]]),left=rng.uniform(-9,9),boost=rng.randint(0,1))
            game.step({0:action})
            loads,limits = car["wheel_load"],car["wheel_grip"]
            numbers = loads+limits+car["stroke_mm"]+[car[k] for k in ("v","s","yaw","yaw_rate","steer")]
            if not all(map(isfinite,numbers)) or min(loads+limits)<0:
                raise AssertionError((i,tick,"invalid wheel state"))
            balance = abs(sum(loads)-mass*9.81-car["aero_front"]-car["aero_rear"])
            max_balance = max(max_balance,balance)
            # 从遥测反算可用纵向力，检查后驱与四轮制动。 Reconstruct the remaining longitudinal force from telemetry.
            ff,fr = abs(car["fy_front"])*mass,abs(car["fy_rear"])*mass
            lf,lr = sum(limits[:2]),sum(limits[2:])
            drive = game.suspensions[0].drive*mass
            # 四舍五入每轴最多损失 0.01 N。 Each rounded axle budget can lose 0.01 N.
            available = sqrt(max(0.,(lr+.011)**2-fr**2))
            if drive<0:
                available += sqrt(max(0.,(lf+.011)**2-ff**2))
            max_budget = max(max_budget,ff-lf,fr-lr,abs(drive)-available)
            if balance>.03 or max_budget>.03:
                raise AssertionError((i,tick,balance,max_budget))
            count += 1
    return count,max_balance,max_budget


if __name__=="__main__":
    print("ticks, peak vertical residual N, peak force excess N",audit())
