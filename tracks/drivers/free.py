"""Standalone direct-control example. Reads only the public JSON stream."""
from math import atan, sqrt, tanh
import json
import sys


def clip(x, bound):
    return max(-bound,min(bound,x))


def grip20_pedal(c, pedal, boost, emergency=False):
    v = c["v"]
    ratio = c["slip_ratio"]
    # 制动与转向共享抓地。 Reserve tyre force for cornering and release locked wheels.
    if pedal<0:
        limit = min(.52,.285+.000043*v*v)
        limit *= max(.55,1.-abs(c["ay"])*.019)
        if emergency:
            limit = max(limit,min(.65,.36+.00006*v*v))
        if min(ratio)<-.16:
            limit *= .45
        pedal = max(pedal,-limit)
    else:
        # 后轮空转时先收油。 Unload spinning rears before asking for boost.
        spin = max(ratio[2:])
        limit = min(1.,.69+.006*v)-min(.33,abs(c["ay"])*.017)
        if spin>.14 or abs(c["yaw"])>.22:
            limit *= .35
        pedal = min(pedal,limit)
        boost = int(boost and pedal>.78 and spin<.09)
    return pedal, boost


class Driver:
    sample_control = True

    def __init__(self, obs, pace=1., width=0., plan=None, adaptive=False):
        rows = obs["layout"]
        self.length = obs["length"]
        self.n = len(rows)
        self.ds = self.length/self.n
        self.k = [r[0] for r in rows]
        self.line = [width*min(3.,r[1]-2)*tanh(r[0]*250) for r in rows]
        self.geom = obs.get("car",{}).get("pit",{}).get("geometry",{})
        self.pace = pace
        self.stuck = 0
        self.backing = None
        self.rejoining = False
        self.rigid = self.sample_control and obs.get("physics")=="grip-20"
        self.weather = self.rigid and obs.get("surface",{}).get("version")=="surface-3" and plan is None
        if not self.weather and obs.get("surface",{}).get("raining") and plan is None:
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

    def weather_pit(self, obs, planned):
        c, surface = obs["car"], obs["surface"]
        # 用公开预报提前一圈换雨胎。 Anticipate widespread rain before pit entry.
        rain = [sum(surface[k])/len(surface[k]) for k in ("rain","rain_60","rain_120")]
        if not obs["turn"]:
            return 6 if surface["water"]>.1 or rain[1]>24 else planned
        stock = c["available_sets"]
        if c["compound"]=="WET":
            if surface["water"]<.24 and max(rain)<10:
                return 3 if stock["HARD"] else 2
            return 6 if c["wear"]>.45 and stock["WET"] else 0
        if (max(rain)>24 or surface["water"]>.25) and stock["WET"]:
            return 6
        if c["stops"] and c["wear"]>.78 and c["lap"]<obs["total_laps"]:
            return 3 if stock["HARD"] else 2
        return planned

    def command(self, obs):
        c = obs["car"]
        if self.rigid and obs.get("reverse") and c.get("lane","TRACK")=="TRACK":
            left,yaw = c["left"],c["yaw"]
            jammed = abs(left)>obs["halfWidth"]-2.8 and left*yaw>0. and abs(yaw)>.28 and c["v"]<.65
            self.stuck = self.stuck+1 if jammed else 0
            if self.backing is None and abs(left)>obs["halfWidth"]+1. and left*yaw<=0 and c["v"]<2.:
                self.rejoining = True
            if self.stuck>=5 or self.backing is not None or self.rejoining:
                # 倒车前逐车检查后方与两侧。 Recheck crossing traffic throughout recovery.
                clear = True
                for j,other in enumerate(obs["cars"]):
                    if j==obs["seat"] or other.get("ghost") or other.get("lane","TRACK")!="TRACK":
                        continue
                    gap = (c["s"]-other["s"]+self.length/2)%self.length-self.length/2
                    if -6.<gap<8.+other["v"] and abs(other["left"]-left)<5.:
                        clear = False
                        break
                suffix = " 0 0"+(" 1" if "qualifying" in obs else "")
                if not clear:
                    return "D -.4 0"+suffix
                if not self.rejoining:
                    if self.backing is None:
                        self.backing = c["travel"]
                    if abs(yaw)>.25 and c["travel"]-self.backing<6.:
                        return "R 1 "+str(clip(1.1*yaw,.55))+suffix
                    self.backing = None
                    self.stuck = 0
                    self.rejoining = True
                if abs(left)>obs["halfWidth"] and c["v"]<4.:
                    steer = clip(-1.5*(yaw+(.95 if left>0 else -.95)),.55)
                    return "D .78 "+str(steer)+suffix
                self.rejoining = False
        else:
            self.stuck = 0
            self.backing = None
            self.rejoining = False
        values = self.drive(obs)
        return "D "+" ".join(map(str,values[:5 if "qualifying" in obs else 4]))

    def drive(self, obs):
        c = obs["car"]
        pit = self.strategy(obs) if "pit" in c else 0
        if self.weather and c["lane"]=="TRACK":
            pit = self.weather_pit(obs,pit)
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
        if self.rigid:
            # 低抓地时提前制动。 Slow before turn-in, especially on standing water.
            surface = obs.get("surface",{})
            water = max(surface.get(k,0.) for k in ("local","ahead_100","ahead_300"))
            wet = c.get("compound")=="WET"
            speed *= .94*(.76 if wet else 1.-.36*water)
            if wet:
                speed = min(speed,(57.-32.*c["wear"])/sqrt(max(.1,water)))
            elif water>.04:
                speed = min(speed,21./sqrt(water))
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
        boost = int(pedal>.7 and v<82)
        if self.rigid:
            pedal,boost = grip20_pedal(c,pedal,boost)
            if wet and pedal>0:
                pedal *= .68
                boost = 0
        return pedal,clip(wheel,.55),boost,pit,q


if __name__=="__main__":
    for raw in sys.stdin:
        obs = json.loads(raw)
        if not obs["turn"]:
            driver = Driver(obs)
        print(driver.command(obs),flush=True)
