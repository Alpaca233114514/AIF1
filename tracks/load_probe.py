"""Paired Shanghai T14 manoeuvres with identical commands. CSV to stdout."""
import csv
from math import degrees
import sys

from game import DT, Game
from workshop import PRESETS


def sample(phase, transfer):
    g = Game(1,0,[PRESETS[0]],track="shanghai")
    if phase == "brake":
        s,speed,target,left = 4762.,34.,0.,-3.
    elif phase == "accelerate":
        s,speed,target,left = 4817.,17.,96.,2.
    else:
        raise ValueError(phase)
    # 对照组只取消纵向力矩，保留侧倾、气动和悬挂。 Isolate pitch without disabling roll or aero.
    if not transfer:
        g.suspensions[0].pitch_height = 0.
    car = g.cars[0]
    car.update(s=s,v=speed,left=0.,passed=sum(x["s"]<=s for x in g.checkpoints),splits=[15.,30.])
    for tick in range(1,7):
        trace = g.step({0:dict(v=target,left=left,boost=0)})["telemetry"][0]
        loads = car["wheel_load"]
        grip = car["wheel_grip"]
        yield dict(phase=phase,transfer=int(transfer),time_s=round(tick*DT,2),
                   front_pct=100*sum(loads[:2])/sum(loads),front_limit_kN=sum(grip[:2])/1000,
                   rear_limit_kN=sum(grip[2:])/1000,steer_deg=degrees(car["steer"]),
                   yaw_deg_s=degrees(car["yaw_rate"]),ay_m_s2=car["ay"],speed_kmh=car["v"]*3.6,
                   left_m=car["left"],brake=trace["brake"],throttle=trace["throttle"],
                   **dict(zip(("fl_N","fr_N","rl_N","rr_N"),loads)),
                   **dict(zip(("fl_mm","fr_mm","rl_mm","rr_mm"),car["stroke_mm"])))


if __name__=="__main__":
    rows = [row for phase in ("brake","accelerate") for active in (False,True)
            for row in sample(phase,active)]
    writer = csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k:round(v,5) if isinstance(v,float) else v for k,v in row.items()})
