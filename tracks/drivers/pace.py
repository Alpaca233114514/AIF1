import json
import math
import sys


class RacingLine:
    def __init__(self,obs,factor):
        rows=obs["layout"]
        n=len(rows)
        self.ds=ds=obs["length"]/n
        self.caution="GREEN"
        self.caution_speed=96.
        def smooth(values,radius):
            window=sum(values[-radius:])+sum(values[:radius+1])
            result=[]
            for i in range(n):
                result.append(window/(2*radius+1))
                window+=values[(i+radius+1)%n]-values[i-radius]
            return result

        # 局部弯心与整段转向的差值决定切弯和外摆。 A curvature peak cuts inside, its shoulders set up outside.
        short=smooth([r[0] for r in rows],round(19/ds))
        wide=smooth(short,round(155/ds))
        line=[]
        margin = .43 if "yaw" in obs["car"] else .16
        for i,(a,b,r) in enumerate(zip(short,wide,rows)):
            peak=max((short[j%n] for j in range(i-28,i+29)),key=abs)
            turn=a-.70*peak if a*peak>0 and abs(a)>.003 else a-2*b
            line.append((r[1]-margin)*math.tanh(400*turn))
        self.room=[r[1] for r in rows]
        # 沿预定走线逆推刹车点。 Back-propagate the speed envelope along the planned radius.
        def envelope(offsets):
            speeds=[0.]*n
            v2=96**2
            for j in range(2*n-1,-1,-1):
                i=j%n
                k,_,limit=rows[i]
                radius=max(.8,min(1.2,1-offsets[i]*k))
                usage=min(.99,abs(k)*v2/(radius*(19.62+.0036*v2)))
                decel=min(21.,(20.+.0045*v2)*math.sqrt(1-usage**2)*.87)
                v2=min((limit*factor)**2*radius,v2+2*decel*ds*radius)
                speeds[i]=v2
            return speeds
        # 优先锁定弯心，以可用横移时间约束整圈。 Propagate reachable offsets from the strongest apexes.
        low=[.16-w for w in self.room]
        high=[-x for x in low]
        spans=[ds*min(.165,4.8/math.sqrt(v)) for v in envelope(line)]
        for i in sorted(range(n),key=lambda j:-abs(short[j])):
            x=line[i]=max(low[i],min(high[i],line[i]))
            low[i]=high[i]=x
            for direction in (-1,1):
                j=i
                distance=0.
                while distance<18:
                    q=(j+direction)%n
                    distance+=spans[j if direction==1 else q]
                    if low[q]==high[q]:
                        break
                    low[q]=max(low[q],min(high[q],x-distance))
                    high[q]=min(high[q],max(low[q],x+distance))
                    j=q
        self.line=smooth(smooth(line,3),3)
        self.speed2=envelope(self.line)

    def sample(self,c,grip):
        s=c["s"]/self.ds
        n=len(self.line)
        def at(table,p):
            j=math.floor(p)
            a=table[j%n]
            return a+(p-j)*(table[(j+1)%n]-a)
        look=.42*c["v"]/self.ds
        room=min(self.room[j%n] for j in range(math.floor(s),math.ceil(s+look)+2))-.12
        v2=at(self.speed2,s+.12*c["v"]/self.ds)
        return math.sqrt(v2*grip),at(self.line,s+look),room


def race_line(obs, factor, plan=None):
    c = obs["car"]
    speed = c["v"]
    grip = min(1.,obs.get("brake_grip",obs["brake"]/min(46.,20.+.0045*speed**2)))
    if plan:
        if "total_laps" not in obs and "physics" not in obs:
            grip *= (1-c.get("wear",0.))**2
        safe,line,room=plan.sample(c,grip)
    else:
        path = obs["preview"]
        room = min(r[1] for r in path[:10])-1.65
        near = 1+min(3,int(speed/23))
        apex = sum(path[j][0]*w for j,w in zip(range(near-1,near+2),(.25,.5,.25)))
        approach = sum(row[0] for row in path[near+3:near+9])/6
        line = room*(.70*math.tanh(105*apex)-.60*math.tanh(125*approach))
        safe = min(math.sqrt((limit*factor)**2+47*grip*max(0.,j*obs["stride"]-8))
                   for j,limit in enumerate(obs["limits"]))
    if c.get("lane","TRACK")!="TRACK":
        return 0.,0.,0
    if "race_flag" in c:
        if c.get("vsc_reference") is not None:
            safe=min(safe,max(0.,c["vsc_reference"]+min(0.,c["vsc_delta"]*10)-1))
        if plan and plan.caution!=c["race_flag"]:
            plan.caution=c["race_flag"]
            plan.caution_speed=max(8.,speed*(.65 if plan.caution=="DOUBLE_YELLOW" else .90))
        if c["race_flag"]!="GREEN":
            safe=min(safe,30 if c["race_flag"]=="DOUBLE_YELLOW" else 45)
            if plan:
                safe=min(safe,plan.caution_speed)
        if "pit" in c and "phase" not in c["pit"] and c["pit"]["requested"] and obs["lap"]<obs["total_laps"]:
            d=c["pit"]["entry_distance"]
            if d>0:
                safe=min(safe,math.sqrt((c["pit"]["speed_limit"]-.1)**2+32*grip*max(0.,d-10)))
                if d<125:
                    line=obs["pit_side"]*min(3.,room)
    lower,upper = -room,room
    attack = False
    for i,other in enumerate(obs["cars"]):
        if (i==obs["seat"] or other["finish"] is not None or other.get("flag") in ("BLACK","RETIRED")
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
    if c.get("blue_for") is not None and abs(obs["curvature"])<.003:
        line=max(lower,min(upper,c["left"]))
        safe=min(safe,max(12.,obs["cars"][c["blue_for"]]["v"]-5))
    lane = c.get("pit",{})
    if lane.get("phase") and c["lane"]=="TRACK":
        d = lane["entry_distance"]
        if "merge" in lane:
            weight = 0. if lane["blocked"] else lane["merge"]
            line = lane["target_left"]*(1-weight)+line*weight
        elif (lane["requested"] or lane["mandatory"]) and not lane["denial"] and 0<d<300:
            if not lane.get("blocked"):
                u = max(0.,min(1.,(120-d)/105))
                line += (lane["target_left"]-line)*u**3*(10-15*u+6*u*u)
            safe = min(safe,math.sqrt((lane["speed_limit"]-.35)**2+28*obs["brake_grip"]*max(0.,d-6)))
    deploy = (attack or c["attack_ticks"] or factor>.95 and c["energy_kj"]>230)
    boost = int(deploy and safe>speed+3 and (speed<76 or c["attack_ticks"]>0))
    return min(96.,safe),line if lane.get("phase") else max(-room,min(room,line)),boost


def drive(factor):
    line_offset = None
    plan = None
    for line in sys.stdin:
        obs = json.loads(line)
        car = obs["car"]
        modern = "attack_ticks" in car
        if modern:
            pace=.949 if factor==.9 else factor
            if "layout" in obs:
                plan=RacingLine(obs,pace)
            safe,left,boost = race_line(obs,pace,plan)
        else:
            brake = min(28,obs.get("brake",32)*.88)
            safe = min(math.sqrt((v*factor)**2+2*brake*max(0., k*obs["stride"]-14))
                       for k, v in enumerate(obs["limits"]))
            if line_offset is None:
                line_offset = car["left"]
            left = line_offset if "total_laps" in obs else car["left"]
            boost = int(factor > .95 and car["v"] < 65 and safe > car["v"]+12)
        pit = []
        if "qualifying" in obs:
            # 快车连续冲刺，稳健车等首批离开、有余量再冷却。 Bank early or wait for clear air.
            q = obs["qualifying"]
            intent = 1
            if factor <= .95:
                if car["lane"]=="GARAGE" and obs["turn"]<120:
                    intent = 0
                elif car["lap_type"]=="FLY" and q["remaining_ms"]>150000:
                    intent = 0
            pit = [int(car["lane"]=="GARAGE"), intent]
        elif "total_laps" in obs:
            if not modern:
                safe = min(safe,car["traffic_speed"])
            laps, lap = obs["total_laps"], obs["lap"]
            # 快车两停，慢车一停。 Faster preset uses two stops.
            stops = [(1,1),(1+int(laps*.25),2),(1+int(laps*.62),3)] if factor>.95 else [(1,2),(1+int(laps*.44),3)]
            choice = stops[0][1] if not obs["turn"] else 0
            if car["lane"]=="TRACK" and car["stops"]+1<len(stops):
                at,kind = stops[car["stops"]+1]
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
        for order in obs.get("control",{}).get("give_back",()):
            if order["seat"]==obs["seat"]:
                safe = min(safe,max(5.,obs["cars"][order["other"]]["v"]-6.))
                boost = 0
        print(min(96, safe), left, boost, *pit, flush=True)


if __name__ == "__main__":
    drive(.9)
