"""Standalone direct-control example. Reads only the public JSON stream."""
from math import atan, sqrt, tanh
import json
import sys


def clip(x, bound):
    return max(-bound,min(bound,x))


class Driver:
    def __init__(self, obs, pace=1., width=0., plan=None, adaptive=False):
        rows = obs["layout"]
        self.length = obs["length"]
        self.n = len(rows)
        self.ds = self.length/self.n
        self.k = [r[0] for r in rows]
        self.line = [width*min(3.,r[1]-2)*tanh(r[0]*250) for r in rows]
        self.geom = obs.get("car",{}).get("pit",{}).get("geometry",{})
        self.pace = pace
        if obs.get("surface",{}).get("raining") and plan is None:
            plan = (6,(6,6))
            self.pace *= .91
        self.plan = plan or (2,(round(.41*obs.get("total_laps",12)),3))
        self.adaptive = adaptive
        exit_segment = self.k[int(self.geom.get("handoff",0)/self.ds):int(self.geom.get("solid",0)/self.ds)+4]
        self.exit_cap = 14. if any(abs(x)>.045 for x in exit_segment) else 96.
        self.profile = []
        # 用赛道几何逆推制动点。 Back-propagate our own speed plan from curvature.
        for factor in (.72,.86,1.,1.12):
            table = [0.]*self.n
            v2 = 96.**2
            for j in range(self.n+int(450/self.ds),0,-1):
                i = (j-1)%self.n
                k = abs(self.k[i])
                cap = 16.7*factor/max(.0001,k-.00265*factor)
                brake = min(30.,14.+.0025*v2)*factor*sqrt(max(.25,1.-min(.99,k*v2/(19+.003*v2))**2))
                v2 = table[i] = min(cap,96.**2,v2+2*self.ds*brake)
            self.profile.append(table)

    def strategy(self, obs):
        c = obs["car"]
        if "qualifying" in obs:
            return int(c["lane"]=="GARAGE")
        if not obs["turn"]:
            return self.plan[0]
        if c["stops"]+1<len(self.plan) and c["lane"]=="TRACK":
            lap,kind = self.plan[c["stops"]+1]
            if c["lap"]>=lap:
                return kind
        return 0

    def traffic(self, obs, k, speed, aim):
        c = obs["car"]
        v,x,s = c["v"],c["left"],c["s"]
        for seat,other in enumerate(obs["cars"]):
            if seat==obs["seat"] or other.get("lane","TRACK")!="TRACK" or other.get("flag") in ("BLACK","RETIRED","CHEQUERED"):
                continue
            gap = (other["s"]-s)%self.length
            if 0<gap<55 and abs(x-other["left"])<2.4:
                speed = min(speed,other["v"]+.8*(gap-7-.16*v))
                if gap<28 and abs(k)<.003:
                    aim = 3. if other["left"]<=0 else -3.
        return speed,aim

    def drive(self, obs):
        c = obs["car"]
        pit = self.strategy(obs) if "pit" in c else 0
        q = 1
        if c.get("lane","TRACK")!="TRACK":
            return 0.,0.,0,pit,q
        v,x,s = c["v"],c["left"],c["s"]
        u = (s+.155*v)/self.ds
        i = int(u)%self.n
        k = self.k[i]+(u%1)*(self.k[(i+1)%self.n]-self.k[i])
        grip = 1.-.36*c.get("aero_damage",0.)-.07*c.get("wear",0.)-.65*max(0.,c.get("wear",0.)-.65)
        index = max(0.,min(2.99,(grip-.72)/.14))
        j = int(index)
        speed = self.pace*sqrt((1-index+j)*self.profile[j][i]+(index-j)*self.profile[j+1][i])
        aim = self.line[int((s+v*.45)/self.ds)%self.n]
        speed,aim = self.traffic(obs,k,speed,aim)
        if c.get("race_flag") in ("YELLOW","DOUBLE_YELLOW"):
            speed = min(speed,32.)
        if c.get("vsc_reference") is not None:
            speed = min(speed,c["vsc_reference"]-1)
        lane = c.get("pit")
        if lane:
            d = lane["entry_distance"]
            if lane["phase"]=="EXIT_LANE":
                speed = min(speed,self.exit_cap)
                aim = lane["side"]*min(obs["halfWidth"]-1.12,.805*obs["halfWidth"])
            elif (pit or lane["requested"] or lane["mandatory"]) and 0<d<280 and not lane["denial"]:
                # 平滑并入进站侧，避免入弯瞬间跳变数米。 Blend the pit line without a lateral step.
                u = min(1.,(280-d)/175)
                aim += u*u*(3-2*u)*(lane["side"]*min(obs["halfWidth"]-1.1,lane["min_offset"]+1.3)-aim)
                # 内线转弯半径变小，磨损胎还需为横移留出抓地。 Reserve grip for a tighter pit-side radius and worn tyres.
                radius = max(.6,1-max(0.,k*aim))
                wear = max(0.,c.get("wear",0.)-.65)
                speed *= 1-u*(1-sqrt(radius)*(1-.22*wear))
                speed = min(speed,sqrt((lane["speed_limit"]-.9)**2+26*max(0.,d-9)))
        # 横向误差和横摆率反馈都由车手计算。 Close the lateral loop in the bot.
        velocity = max(7.,v)
        curve = k/max(.8,1-k*x)
        correction = clip(4.4*(aim-x)-4.2*c["lateral_v"],13.)
        rate = curve*v + correction/velocity
        beta = c["lateral_v"]/velocity-c["yaw"]
        lateral = rate*v
        limit = (19.+.003*v*v)*grip
        target_beta = 1.77*rate/velocity - lateral/(15*limit)
        diff = beta-target_beta
        wheel = (atan(3.4*rate/velocity)+.08*(rate-c["yaw_rate"])+
                 clip(.34+max(0.,abs(diff)-.035)*12,1.)*diff)
        pedal = clip((speed-v)*(.42 if speed>v else .28)+.00007*v*v,1.)
        return pedal,clip(wheel,.55),int(pedal>.7 and v<82),pit,q


if __name__=="__main__":
    for raw in sys.stdin:
        obs = json.loads(raw)
        if not obs["turn"]:
            driver = Driver(obs)
        values = driver.drive(obs)
        print("D",*values[:5 if "qualifying" in obs else 4],flush=True)
