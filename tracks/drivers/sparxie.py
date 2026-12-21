# Sparxie. AIF1 driver derived from Free, Passer, PackPilot and Vector.
# Upstream 0ccb181, Apache-2.0. Changes: strategy, pace profiles, throttle, traffic and braking.
from math import sqrt,atan,tanh,floor
import json,sys
PLANS={'base':(2,(5,3))}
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

class Passer(Driver):
    def __init__(self, obs, **opts):
        super().__init__(obs, **opts)
        self.rival = None
        self.side = 0
        self.tight = [0.]*self.n
        distance = self.length
        for j in range(2*self.n-1,-1,-1):
            i = j%self.n
            distance = 0. if abs(self.k[i])>.032 else distance+self.ds
            self.tight[i] = distance

    @staticmethod
    def follow(rivals,x,v,speed,aim):
        for gap,o in rivals.values():
            if 0<gap<55 and abs(x-o["left"])<2.4:
                speed = min(speed,o["v"]+.8*(gap-7-.16*v))
        return speed,aim

    def traffic(self, obs, k, speed, aim):
        c = obs["car"]
        x,v,s = c["left"],c["v"],c["s"]
        rivals = {}
        for i,o in enumerate(obs["cars"]):
            if (i==obs["seat"] or o.get("lane","TRACK")!="TRACK"
                    or o.get("flag") in ("BLACK","RETIRED","CHEQUERED")):
                continue
            gap = (o["s"]-s+self.length/2)%self.length-self.length/2
            if -20<gap<65:
                rivals[i] = gap,o

        lane = c.get("pit",{})
        racing = (obs["turn"]>=150 and c.get("race_flag","GREEN")=="GREEN"
                  and c.get("vsc_reference") is None and lane.get("phase","RACING") in ("RACING","REQUESTED"))
        if self.rival not in rivals or not racing:
            self.rival = None
            if not racing:
                return self.follow(rivals,x,v,speed,aim)

        tight = self.tight[int(s/self.ds)%self.n] < max(90.,v*2.5)
        if self.rival is None and not tight:
            front = [(gap,i) for i,(gap,o) in rivals.items() if 7<gap<42 and v>=o["v"]-2]
            if front and v>24 and abs(k)<.003:
                gap,i = min(front)
                p = int(s/self.ds)
                straight = all(abs(self.k[j%self.n])<.004 for j in range(p,p+int(2.3*v/self.ds),3))
                if straight:
                    other = rivals[i][1]
                    self.side = (1 if x>other["left"] else -1) if abs(x-other["left"])>.6 else (
                                 1 if other["left"]<0 else -1)
                    self.rival = i

        if self.rival is None:
            return self.follow(rivals,x,v,speed,aim)
        gap,o = rivals[self.rival]
        if gap < -12 or gap>50 or (gap>12 and abs(k)>.006) or (tight and gap>7):
            self.rival = None
            return self.follow(rivals,x,v,speed,aim)

        # Keep the passing side past overlap. 完全驶过车身前不松开侧向间距。
        room = obs["halfWidth"]-1.65
        aim = clip(o["left"]+self.side*3.3,room)
        if gap>0 and abs(x-o["left"])<2.55:
            speed = min(speed,o["v"]+.65*(gap-9-.08*v))
        for i,(d,other) in rivals.items():
            if i==self.rival:
                continue
            if -8<d<15 and abs(aim-other["left"])<2.4:
                aim = x
            if d>0 and abs(x-other["left"])<2.4:
                speed = min(speed,other["v"]+.8*(d-7-.16*v))
        return speed,aim

class WeekendPilot(Passer):
    def __init__(self,obs,style,plan,pace):
        super().__init__(obs,pace=pace/100,plan=PLANS[plan])
        self.style = style
        self.target = self.pace
        self.cover = 0
        self.defences = 0

    def drive(self,obs):
        c = obs["car"]
        if "qualifying" in obs:
            self.pace = 1.095 if self.style=="qualify" else self.target
        elif self.style=="manage":
            self.pace = self.target-.025*max(0.,min(1.,(c["wear"]-.4)/.3))
        elif self.style=="attack":
            self.pace = self.target+.03*max(0.,1.-c["wear"]/.65)
        return super().drive(obs)

    def traffic(self,obs,k,speed,aim):
        speed,aim = super().traffic(obs,k,speed,aim)
        if self.style!="defend" or "qualifying" in obs:
            return speed,aim
        c = obs["car"]
        if (self.rival is not None or obs["turn"]<150 or c["race_flag"]!="GREEN" or
                c.get("vsc_reference") is not None or c["pit"]["phase"]!="RACING"):
            self.cover = 0
            return speed,aim
        if obs["turn"]>=self.cover and abs(k)<.002 and c["v"]>30:
            behind = [(c["s"]-o["s"])%self.length for o in obs["cars"]
                      if o["lane"]=="TRACK" and o["finish"] is None]
            if any(12<d<35 for d in behind) and not any(0<d<=12 for d in behind):
                # 单次提前占内线，不追着后车变道。 Commit once before the braking zone.
                j = int(c["s"]/self.ds)
                bend = next((self.k[i%self.n] for i in range(j,j+int(3*c["v"]/self.ds),3)
                             if abs(self.k[i%self.n])>.006),0.)
                if bend:
                    self.cover = obs["turn"]+20
                    self.side_aim = 1.6 if bend>0 else -1.6
                    self.defences += 1
        if obs["turn"]<self.cover and abs(k)<.004:
            aim = self.side_aim
        return speed,aim

class ExitPilot(WeekendPilot):
    def __init__(self,obs,*spec):
        super().__init__(obs,*spec)
        if not self.geom: return
        lo,hi = (int(self.geom[key]/self.ds) for key in ("handoff","solid"))
        bend = max(map(abs,self.k[lo:hi+4]),default=0.)
        # 内侧出口需要更小的转弯半径。 Reserve lateral grip along the inside of the exit.
        if bend:
            radius = max(1.,1./bend-.8*obs["layout"][lo][1])
            self.exit_cap = min(self.exit_cap,(15*radius)**.5)


class PackPilot(ExitPilot):
    grip20_control = True

    def drive(self,obs):
        self.emergency = False
        pedal,steer,boost,pit,q = super().drive(obs)
        c = obs["car"]
        if not self.grip20_control or obs.get("physics")!="grip-20" or c.get("lane","TRACK")!="TRACK":
            return pedal,steer,boost,pit,q
        v = c["v"]
        ratio = c["slip_ratio"]
        # 制动与转向共享抓地。 Reserve tyre force for cornering and release locked wheels.
        if pedal<0:
            limit = min(.52,.285+.000043*v*v)
            limit *= max(.55,1.-abs(c["ay"])*.019)
            if self.emergency:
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
        return pedal,steer,boost,pit,q

    adaptive_traffic = True
    waiting_for = None

    def traffic(self,obs,k,speed,aim):
        speed,aim = super().traffic(obs,k,speed,aim)
        c = obs["car"]
        if "pit" not in c or c["pit"]["phase"] not in ("RACING","REQUESTED","MERGING"):
            return speed,aim
        s,x,v = c["s"],c["left"],c["v"]
        lo,hi = 1.6-obs["halfWidth"],obs["halfWidth"]-1.6
        green = (self.adaptive_traffic and obs["turn"]>=150 and c["pit"]["phase"]=="RACING" and c["race_flag"]=="GREEN"
                 and c.get("vsc_reference") is None and not obs.get("surface",{}).get("raining")
                 and "qualifying" not in obs and not c.get("aero_damage") and c.get("wear",0)<.9)
        if not green or self.rival!=self.waiting_for:
            self.waiting_for = None
        if green and self.rival is not None:
            car = obs["cars"][self.rival]
            gap = (car["s"]-s+.5*self.length)%self.length-.5*self.length
            # 抽头前保留尾流，接近越快越早变线。 Stay in tow until the closing rate calls for a pull-out.
            if (gap>17+.08*v+1.55*max(0.,v-car["v"]) and abs(x-car["left"])<.8
                    and abs(k)<.002 and abs(c["lateral_v"])<.8):
                aim = x
                self.waiting_for = self.rival
            elif self.waiting_for is not None:
                # 延后进攻时重查剩余直道。 A delayed pull-out may now be too close to braking.
                p = int(s/self.ds)
                if (self.tight[p%self.n]<max(90.,3*v) or
                        any(abs(self.k[r%self.n])>.004 for r in range(p,p+int(v*1.6/self.ds),3))):
                    aim = 0. if abs(x)<1.6 else x
                else:
                    self.waiting_for = None
            # 内线半径缩小，保持同等横向加速度。 Scale corner speed by the square root of the radius ratio.
            if k*x>.04 and abs(x)>2.5:
                speed *= sqrt(max(.65,1-k*x))
        for j,o in enumerate(obs["cars"]):
            if j==obs["seat"] or o["lane"]!="TRACK" or o["flag"] in ("BLACK","RETIRED","CHEQUERED"):
                continue
            d = (o["s"]-s+.5*self.length)%self.length-.5*self.length
            if self.grip20_control and obs.get("physics")=="grip-20" and 0<d<90 and abs(x-o["left"])<2.8:
                # 用相对制动距离预判追尾。 Compare stopping distances before the corner.
                closing = max(0.,v-o["v"])
                margin = d-6.-.22*v
                if closing*(v+o["v"])>max(0.,margin)*32.:
                    self.emergency = True
                if d<12.+.4*v+1.8*closing:
                    speed = min(speed,o["v"]+.62*margin)
            if not -9<d<46:
                continue
            dx = x-o["left"]
            # 并排时给对方保留一条车道。 Hold separation even if a pass is aborted.
            if abs(d)<8.5 and abs(dx)>1.3:
                if dx>0:
                    lo = max(lo,o["left"]+2.65)
                else:
                    hi = min(hi,o["left"]-2.65)
            if d<=0:
                continue
            closing = max(0.,v-o["v"])
            headway = 8.5+.20*v+.28*closing
            if abs(dx)<2.55:
                # 保留上层规划的速度上限。 Keep Passer's speed cap while reducing the extra buffer.
                if green and d>8+.75*closing:
                    if j==self.rival and abs(k)<.003:
                        headway = 9+.08*v+.25*closing
                    elif self.rival is None and closing<6:
                        headway = 7+.16*v
            elif (green and abs(dx)<5.5 and dx*(aim-o["left"])<2.55*abs(dx)
                  and d<max(.70*headway,10+1.35*closing)):
                # 放弃超车先减速再回线。 Brake before crossing back behind a slower car.
                if dx>0:
                    lo = max(lo,o["left"]+2.75)
                else:
                    hi = min(hi,o["left"]-2.75)
            else:
                continue
            speed = min(speed,o["v"]+.8*(d-headway))
        return speed,max(lo,min(hi,aim)) if lo<=hi else x

def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def sample(table, p):
    i = floor(p)
    a = table[i % len(table)]
    return a + (p - i) * (table[(i + 1) % len(table)] - a)


class Vector:
    pace = 1.031
    braking = 1.
    hairpin = .029
    roll = .068
    width = .88
    lateral = 4.0
    lead = .41
    boost_max = 82

    def __init__(self, obs):
        rows = obs["layout"]
        n = len(rows)
        self.ds = ds = obs["length"] / n
        self.room = [min(9., w - .24) for _, w, _ in rows]
        self.flag = "GREEN"
        self.caution = 96.
        self.previous = {}
        self.passing = {}
        if "wheel_load" in obs["car"]:
            # 拖刹时后轮卸载，预留入弯余量。 Leave rear grip in reserve during trail braking.
            self.pace = self.gpace
            self.braking = self.gbrake
        if "total_laps" not in obs:
            self.pace += 0
            self.braking += 0
        constructor = "temperature" in obs["car"]
        self.base = 9.81 * (2.08 if constructor else 2.)
        # 从限速反推下压力，优先使用路面平整的弯道。 Estimate aero from the least bumpy corners.
        loads = sorted(abs(k) - self.base / v**2 for k, _, v in rows if 38 < v < 72)
        self.aero = loads[int(.93 * len(loads))] if loads and constructor else .0036

        def smooth(values, radius):
            total = sum(values[-radius:]) + sum(values[:radius + 1])
            result = []
            for i in range(n):
                result.append(total / (2 * radius + 1))
                total += values[(i + radius + 1) % n] - values[i - radius]
            return result

        curvature = smooth([k for k, _, _ in rows], max(1, round(14 / ds)))
        line = [w * self.width * tanh(310 * k) for w, k in zip(self.room, curvature)]
        # 双向限制横移速度，跨计时线保持连续。 Limit lateral travel in both directions around the seam.
        speed = self.envelope(rows, line, 1.)
        steps = [ds * min(.17, self.lateral / sqrt(v)) for v in speed]
        low, high = line.copy(), line.copy()
        for direction in (1, -1):
            for j in range(2 * n):
                i = (j * direction) % n
                prev = (i - direction) % n
                step = steps[prev if direction == 1 else i]
                low[i] = min(low[i], low[prev] + step)
                high[i] = max(high[i], high[prev] - step)
        self.line = smooth(smooth([.5 * (a + b) for a, b in zip(low, high)], 3), 3)
        self.profiles = [self.envelope(rows, self.line, i / 10) for i in range(5, 12)]

    def envelope(self, rows, line, grip):
        n = len(line)
        profile = [0.] * n
        v2 = 96**2
        # 逆推每段制动余量，横向负载占用同一抓地预算。 Backsolve braking with combined tyre forces.
        for j in range(n + min(n, int(330 / self.ds)), 0, -1):
            i = (j - 1) % n
            k = rows[i][0]
            radius = clamp(1 - k * line[i], .8, 1.2)
            curve = abs(k) / radius
            pace = self.pace - self.hairpin * clamp((curve - .026) * 25, 0., 1.)
            cap = self.base * grip / max(.0001, curve / pace**2 - self.aero * grip)
            mid = .5 * (k + rows[(i + 1) % n][0])
            usage = min(1., abs(mid) * v2 / (radius * (self.base + self.aero * v2) * grip))
            spare = sqrt(1 - usage**2)
            brake = self.braking - self.roll * clamp((1100 - v2) / 600, 0., 1.)
            decel = (min(46., 20 + .0045 * v2) * grip * spare + .001 * v2) * brake
            v2 = profile[i] = min(96**2, cap, v2 + 2 * decel * self.ds * radius)
        return profile

    def traffic(self, obs, target, line, room):
        c = obs["car"]
        v, x = c["v"], c["left"]
        flag = c.get("race_flag", "GREEN")
        if flag != self.flag:
            self.flag = flag
            self.caution = max(6., v * (.64 if flag == "DOUBLE_YELLOW" else .89))
        if flag != "GREEN":
            target = min(target, self.caution, 27. if flag == "DOUBLE_YELLOW" else 44.)
        reference = c.get("vsc_reference")
        if reference is not None:
            target = min(target, max(0., reference - 2 + min(0., 12 * c["vsc_delta"])))
        caution = flag != "GREEN" or reference is not None
        if c.get("blue_for") is not None and abs(obs["curvature"]) < .003:
            target = min(target, max(10., obs["cars"][c["blue_for"]]["v"] - 6))
            line = x
        lower, upper = -room, room
        passing = {}
        nearby = []
        for i, other in enumerate(obs["cars"]):
            if (i == obs["seat"] or other["finish"] is not None or other.get("flag") in ("BLACK", "RETIRED")
                    or other.get("lane", "TRACK") != "TRACK"):
                continue
            gap = other["s"] - c["s"]
            if "total_laps" in obs:
                gap = (gap + obs["length"] / 2) % obs["length"] - obs["length"] / 2
            if -14 < gap < 140:
                nearby.append((abs(gap), gap, i, other))
        for _, gap, i, other in sorted(nearby):
            length = .5 * (c["length"] + other["length"])
            width = .5 * (c["width"] + other["width"])
            closing = v - other["v"]
            y = other["left"]
            drift = clamp((y - self.previous.get(i, y)) / obs["dt"], -5.5, 5.5)
            if gap <= -length - max(2., -.75 * closing) or gap > max(24., .68 * v, length + 1.3 * closing):
                continue
            if caution and gap > 0 and other["v"] > 2:
                target = min(target, other["v"] + .68 * (gap - 4))
            # 在并排前选边，车身分离前不换边。 Commit to a side until both cars are clear.
            dx = x - y
            side = self.passing.get(i, 1 if (dx if abs(dx) > .65 else line - y) > 0 else -1)
            if gap < length + 2 or abs(dx) > width:
                side = 1 if dx > 0 else -1
            elif side * y + width + .45 > room:
                side = -side
            passing[i] = side
            margin = width + .65 + clamp(side * drift * .36, 0., 1.1)
            blocked = y + margin > upper if side > 0 else y - margin < lower
            if side > 0:
                lower = min(upper, max(lower, y + margin))
            else:
                upper = max(lower, min(upper, y - margin))
            if gap >= length and (side * dx < width + .25 or blocked):
                free = gap - length - 1.2
                target = min(target, other["v"] + min(1.25 * free, sqrt(32 * max(0., free))))
            if abs(gap) < length + 2 and abs(obs["curvature"]) > .01:
                target *= .96
        self.previous = {i: o["left"] for i, o in enumerate(obs["cars"])}
        self.passing = passing
        return max(0., target), clamp(line, lower, upper)

    def tyres(self, obs):
        c = obs["car"]
        if not obs["turn"]:
            return 2
        if obs["lap"] >= obs["total_laps"] or c["pit"]["entry_distance"] <= 0:
            return 0
        if not c["stops"] and obs["lap"] >= round(.41 * obs["total_laps"]):
            return 3
        # 进站窗口前估算能否再跑一圈。 Project wear through the following lap.
        distance = c["tyres"]["distance"]
        rate = c["wear"]/max(distance,obs["length"])
        next_entry = c["pit"]["entry_distance"]+obs["length"]
        if c["wear"] > .87 or (next_entry < obs["length"]+250 and c["wear"]+rate*next_entry > .96):
            for i, name in ((3, "HARD"), (2, "MEDIUM"), (1, "SOFT")):
                if c["available_sets"][name]:
                    return i
        return 0

    def drive(self, obs):
        c = obs["car"]
        speed, left = c["v"], c["left"]
        if c.get("lane", "TRACK") != "TRACK" or c["finish"] is not None:
            return dict(v=0., left=0., boost=0, pit=0)
        p = c["s"] / self.ds
        if "tyres" in c or "physics" in obs:
            grip = obs.get("brake_grip",obs["brake"] / min(46., 20 + .0045 * speed**2))
        else:
            grip = (1 - c.get("wear", 0.))**2
        grip *= 1 - .32 * c.get("aero_damage", 0.)
        # 在相邻抓地档的速度平方间插值。 Interpolate squared speed between adjacent grip profiles.
        t = clamp(grip * 10 - 5, 0., len(self.profiles) - 1)
        index = min(int(t), len(self.profiles) - 2)
        pos = p + obs["dt"] * speed / (self.ds * clamp(1 - left * obs["curvature"], .8, 2.5))
        a = sample(self.profiles[index], pos)
        b = sample(self.profiles[index + 1], pos)
        target = sqrt(a + (t - index) * (b - a))
        look = p + self.lead * speed / self.ds
        room = min(self.room[j % len(self.room)] for j in range(floor(p), floor(look) + 2))
        line = clamp(sample(self.line, look), -room, room)
        pit = self.tyres(obs) if "tyres" in c else 0
        if "pit" in c and "phase" not in c["pit"] and obs["turn"] and (pit or c["pit"]["requested"]):
            d = c["pit"]["entry_distance"]
            if d > 0:
                target = min(target, sqrt((c["pit"]["speed_limit"] - .2)**2 + 36 * grip * max(0., d - 9)))
                if d < 120:
                    line = obs["pit_side"] * min(3., room)
        if c["s"] < 16:
            line = left
        target, line = self.traffic(obs, target, line, room)
        for order in obs.get("control",{}).get("give_back",()):
            if order["seat"]==obs["seat"]:
                target = min(target,max(5.,obs["cars"][order["other"]]["v"]-6.))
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
                target = min(target,sqrt((lane["speed_limit"]-.35)**2+28*obs["brake_grip"]*max(0.,d-6)))
        boost = int(target > speed + .7 and (speed < self.boost_max or c["attack_ticks"] > 0)
                    and self.flag == "GREEN" and c.get("vsc_reference") is None)
        return dict(v=target, left=line, boost=boost, pit=pit)

class Pink(Vector):
    def __init__(self,o,params):
        self.gpace,self.gbrake,self.width,self.lead=params
        super().__init__(o)
    def traffic(self,obs,target,line,room):
        target,line=super().traffic(obs,target,line,room)
        c=obs['car']
        v=c['v']
        for i,other in enumerate(obs['cars']):
            if i==obs['seat'] or other.get('lane','TRACK')!='TRACK' or other['finish'] is not None or other.get('flag') in ('BLACK','RETIRED'):continue
            gap=other['s']-c['s']
            if 'total_laps' in obs:gap=(gap+.5*obs['length'])%obs['length']-.5*obs['length']
            if 5<gap<65 and abs(c['left']-other['left'])<2.23 and v>other['v']+1.5:
                target=min(target,other['v']+max(-2.,.91*(gap-6.8-.094*v)))
        return target,line

class SplitStint(Pink):
    # Hard-tyre opening stint in traffic. Switch to a faster profile on fresh mediums.
    def __init__(self,o):
        super().__init__(o,(1.0341, 0.9009, 0.8299, 0.324))
        self.fresh=Pink(o,(1.055,.93,.86,.41))
    def tyres(self,o):
        if not o['turn']:return 3
        return 2 if o['lap']>=7 else 0
    def drive(self,o):
        return self.fresh.drive(o) if o['car']['stops'] else super().drive(o)

class Blossom(PackPilot):
    flag='GREEN'
    def __init__(self,o,params):
        pct,inside,brake,plan,*opts=params
        self.race=opts[0] if opts else 0
        self.brake_scale=brake
        super().__init__(o,"normal","base",pct)
        self.line=[inside*min(3.,r[1]-2)*tanh(r[0]*250) for r in o['layout']]
        self.plan=plan
    def traffic(self,o,k,speed,aim):
        if not self.race or 'total_laps' in o or o['car'].get('race_flag','GREEN')!='GREEN':
            return super().traffic(o,k,speed,aim)
        c=o['car']
        v,x=c['v'],c['left']
        margin=2.84 if self.race==1 else 3.3
        lo,hi=1.46-o['halfWidth'],o['halfWidth']-1.46
        for j,other in enumerate(o['cars']):
            if j==o['seat'] or other['finish'] is not None or other.get('flag') in ('BLACK','RETIRED'):continue
            gap=other['s']-c['s']
            if not -7.5<gap<60: continue
            y=other['left']
            dx=x-y
            closing=v-other['v']
            if gap<max(14.,.4*v+max(0.,closing)*1.9):
                side=1 if dx>0 else -1
                if gap>10 and abs(dx)<.7:
                    side=1 if y<0 else -1
                if side>0:lo=max(lo,y+margin)
                else:hi=min(hi,y-margin)
            if gap>4.8 and abs(dx)<2.42:
                speed=min(speed,other['v']+.9*(gap-6.4-.09*v))
                if gap-6.<closing*.8:self.emergency=True
        return speed,max(lo,min(hi,aim)) if lo<=hi else x

    def drive(self,o):
        c=o['car']
        a,s,b,p,q=super().drive(o)
        if c.get('lane','TRACK')!='TRACK':return a,s,b,p,q
        v=c['v']
        spin=max(c['slip_ratio'][2:])
        if a<0:
            a=max(-.75,a*self.brake_scale)
        elif a>.57 and spin<.08 and abs(c['ay'])<12 and abs(c['yaw'])<.1:
            a=min(1.,a+.07)
            b=int(a>.84 and v<88)
        f=c.get('race_flag','GREEN')
        if self.flag!=f:
            self.flag=f
            self.limit=min(34.,max(10.,v*.57)) if f=='DOUBLE_YELLOW' else min(58.,max(12.,v*.83))
        if f in ('YELLOW','DOUBLE_YELLOW'):
            a=min(a,max(-.54,.3*(self.limit-v)))
            b=0
        for i,x in enumerate(o['cars']):
            if i==o['seat'] or x.get('lane','TRACK')!='TRACK' or x['finish'] is not None or x.get('flag') in ('BLACK','RETIRED'):continue
            gap=x['s']-c['s']
            if 'total_laps' in o:gap=(gap+self.length*.5)%self.length-self.length*.5
            if gap<0 or gap>90:continue
            closing=v-x['v']
            dx=x['left']-c['left']
            if f in ('YELLOW','DOUBLE_YELLOW') and x['v']>5 and gap<9+max(0,closing)*1.3:
                a=min(a,.18*(gap-6)-.22*closing)
            if abs(dx)<2.55 and gap>4.7 and closing>1.3 and gap<7+.18*v+1.3*closing:
                a=min(a,.10*(gap-6.6-.11*v)-.17*closing)
        if a<-.60:a=-.60
        if min(c['slip_ratio'])<-.19 and self.emergency:a=max(-.23,a)
        return a,s,int(b and a>.5),p,q

# frozen profiles
SPRINT={(0, 'abudhabi'): [1.0295, 0.9852, 0.9366, 0.4346], (0, 'baku'): [1.18, 0.97, 0.45, 0.29], (0, 'barcelona'): [1.0396, 0.9738, 0.7337, 0.3239], (0, 'miami'): [1.18, 0.97, 0.45, 0.29], (0, 'monaco'): [1.1165, 0.9788, 0.5907, 0.323], (0, 'monza'): [1.01, 0.97, 0.45, 0.29], (0, 'shanghai'): [1.0787, 0.9434, 0.8933, 0.5186], (0, 'silverstone'): [1.0371, 1.0212, 0.8385, 0.4556], (0, 'spa'): [1.0693, 0.9998, 0.6509, 0.2885], (0, 'suzuka'): [1.055, 0.93, 0.86, 0.41], (1, 'abudhabi'): [109, 0.026, 1.307, [2, [5, 3]], 1], (1, 'baku'): [111, -0.017, 1.207, [2, [5, 3]], 0], (1, 'barcelona'): [105, 0.78, 1.31, [2, [5, 3]], 1], (1, 'miami'): [109, -0.33, 1.31, [2, [5, 3]], 2], (1, 'monaco'): [96, 0, 1, [2, [5, 3]]], (1, 'monza'): [111, 0.13, 1.242, [2, [5, 3]], 0], (1, 'shanghai'): [106, -0.35, 1.15, [2, [5, 3]]], (1, 'silverstone'): [105, 0.77, 1.18, [2, [5, 3]], 0], (1, 'spa'): [109, 0.6, 1.28, [2, [5, 3]], 1], (1, 'suzuka'): [108, 0.512, 1.25, [2, [5, 3]], 0]}
LONG={(0, 'abudhabi'): [1.01, 0.93, 0.86, 0.41], (0, 'baku'): [1.18, 0.93, 0.86, 0.41], (0, 'barcelona'): [1.055, 1.01, 0.72, 0.46], (0, 'miami'): [1.18, 0.97, 0.45, 0.29], (0, 'monaco'): [1.14, 1.01, 0.72, 0.46], (0, 'monza'): [1.055, 0.97, 0.45, 0.29], (0, 'shanghai'): [1.055, 0.93, 0.86, 0.41], (0, 'silverstone'): [1.01, 0.93, 0.86, 0.41], (0, 'spa'): [1.01, 0.93, 0.7, 0.41], (0, 'suzuka'): [1.055, 0.93, 0.86, 0.41], (1, 'abudhabi'): [106, 0.48, 1.16, [2, [4, 3], [8, 2]]], (1, 'baku'): [106, 0.48, 1.16, [2, [4, 3], [8, 2]]], (1, 'barcelona'): [106, 0.48, 1.16, [2, [5, 3]]], (1, 'miami'): [106, 0.48, 1.16, [2, [5, 3]]], (1, 'monaco'): [94, 0.45, 1.26, [2, [5, 3]]], (1, 'monza'): [106, 0.48, 1.16, [2, [4, 3], [8, 2]]], (1, 'shanghai'): [103, 0.48, 1.14, [3, [7, 2]]], (1, 'silverstone'): [104, 0.45, 1.26, [2, [5, 3]]], (1, 'spa'): [106, 0.48, 1.16, [2, [5, 3]]], (1, 'suzuka'): [105, 0.45, 1.26, [2, [5, 3]]]}
if __name__=="__main__":
    for line in sys.stdin:
        o=json.loads(line)
        direct='driving' in o
        if not o['turn']:
            key=(int(direct),o['track'])
            tune=LONG if 'total_laps' in o else SPRINT
            pilot=Blossom(o,tune.get(key,[98,0,1,[2,[5,3]]])) if direct else Pink(o,tune.get(key,[1.01,.93,.8,.41]))
            if not direct and o['track']=='shanghai' and o.get('total_laps')==12 and o['seat']>0:
                pilot=SplitStint(o)
        x=pilot.drive(o)
        if direct:
            print('D',*x[:5 if 'qualifying' in o else 4],flush=True)
        else:
            print(x['v'],x['left'],x['boost'],*([x['pit']] if 'total_laps' in o else []),flush=True)
