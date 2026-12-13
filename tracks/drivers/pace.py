import json
import math
import sys


def race_line(obs, factor):
    c = obs["car"]
    speed = c["v"]
    path = obs["preview"]
    room = min(r[1] for r in path[:10])-1.65
    # 先在弯外准备，再切向弯心。 Balance approaching and immediate curvature.
    near = 1+min(3,int(speed/23))
    apex = sum(path[j][0]*w for j,w in zip(range(near-1,near+2),(.25,.5,.25)))
    approach = sum(row[0] for row in path[near+3:near+9])/6
    line = room*(.70*math.tanh(105*apex)-.60*math.tanh(125*approach))
    grip = min(1.,obs["brake"]/min(46.,20.+.0045*speed**2))
    safe = min(math.sqrt((limit*factor)**2+47*grip*max(0.,j*obs["stride"]-8))
               for j,limit in enumerate(obs["limits"]))
    if c.get("lane","TRACK")!="TRACK":
        return 0.,0.,0
    lower,upper = -room,room
    attack = False
    for i,other in enumerate(obs["cars"]):
        if (i==obs["seat"] or other["finish"] is not None or other.get("flag")=="BLACK"
                or other.get("lane","TRACK")!="TRACK"):
            continue
        gap = other["s"]-c["s"]
        if "total_laps" in obs:
            gap = (gap+obs["length"]/2)%obs["length"]-obs["length"]/2
        if not -13 < gap < 80:
            continue
        dx = c["left"]-other["left"]
        if gap>0:
            attack = True
        if gap>0 and abs(dx)<2.1:
            safe = min(safe,max(0.,other["v"]+.75*(gap-7-.16*speed)))
        # 并排留车宽，后车在直线提前抽头。 Leave space and pick a side before overlap.
        if gap<13 or (gap<max(24.,speed*.72) and abs(obs["curvature"])<.003):
            left = dx>0 if abs(dx)>.35 or gap<10 else other["left"]<0
            if left:
                lower = max(lower,other["left"]+2.6)
            else:
                upper = min(upper,other["left"]-2.6)
    if lower<=upper:
        line = min(upper,max(lower,line))
    else:
        line = c["left"]
    if c["s"] < 22:
        line = c["left"]
    deploy = (attack or c["attack_ticks"] or factor>.95 and c["energy_kj"]>230)
    boost = int(deploy and safe>speed+3 and (speed<76 or c["attack_ticks"]>0))
    return min(96.,safe),max(-room,min(room,line)),boost


def drive(factor):
    line_offset = None
    for line in sys.stdin:
        obs = json.loads(line)
        car = obs["car"]
        modern = "attack_ticks" in car
        if modern:
            safe,left,boost = race_line(obs,.949 if factor==.9 else factor)
        else:
            brake = min(28,obs.get("brake",32)*.88)
            safe = min(math.sqrt((v*factor)**2+2*brake*max(0., k*obs["stride"]-14))
                       for k, v in enumerate(obs["limits"]))
            if line_offset is None:
                line_offset = car["left"]
            left = line_offset if "total_laps" in obs else car["left"]
            boost = int(factor > .95 and car["v"] < 65 and safe > car["v"]+12)
        pit = []
        if "total_laps" in obs:
            if not modern:
                safe = min(safe,car["traffic_speed"])
            laps, lap = obs["total_laps"], obs["lap"]
            # 快车两停，慢车一停。 Faster preset uses two stops.
            plan = [(1,1),(1+int(laps*.25),2),(1+int(laps*.62),3)] if factor>.95 else [(1,2),(1+int(laps*.44),3)]
            choice = plan[0][1] if not obs["turn"] else 0
            if car["lane"]=="TRACK" and car["stops"]+1<len(plan):
                at,kind = plan[car["stops"]+1]
                if lap>=at-1 and obs["turn"] and car["pit"]["entry_distance"]>0:
                    choice = kind
            pit = [choice]
        elif not modern and "control" in obs:
            # 单圈模式没有跟车建议，按净车距提前减速。 Sprint has no traffic_speed hint.
            for other in obs["cars"]:
                distance = other["s"] - car["s"]
                if not 0 < distance < 65 or other["finish"] is not None or other["flag"] == "BLACK":
                    continue
                if abs(other["left"]-car["left"]) < (other["width"]+car["width"])/2:
                    gap = distance - (other["length"]+car["length"])/2
                    safe = min(safe, max(0., other["v"] + .6*(gap - 1.5 - .2*car["v"])))
        print(min(96, safe), left, boost, *pit, flush=True)


if __name__ == "__main__":
    drive(.9)
