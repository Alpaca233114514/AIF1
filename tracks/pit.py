"""Pit autopilot. Supplies references to the normal vehicle controller, in SI units."""
from math import atan, hypot, sqrt

from dynamics import clamp
from pit_control import conflict, DRIVE
from race_control import running
from steering import WHEELBASE


# 冻结示范线在出口的偏移与前后 5 m 割线斜率，复算不依赖车手版本。
# Freeze guide.py offsets and ±5 m slopes so replay physics never runs a driver.
EXIT_LINE = {
    "bahrain": (-0.289, -0.0072),
    "nordschleife": (1.507, 0.0801),
    "shanghai": (0.001, 0.0001),
    "monaco": (-0.132, 0.0709),
    "barcelona": (0.050, 0.0045),
    "miami": (-0.437, -0.0292),
    "monza": (0.543, -0.0282),
    "silverstone": (-1.438, -0.0291),
    "suzuka": (-0.039, -0.0011),
    "abudhabi": (2.559, 0.06554),
    "spa": (-0.089, -0.0117),
    "baku": (0.525, 0.0349),
}
SETTLE = 14.


def aligned(g,c,p):
    if getattr(g,"stewards",None):
        if not g.legacy_guidance:
            return g.stewards.exit_side*c["left"]>=g.stewards.geometry["exit_inner"]
        return abs(c["left"]-g.stewards.edge)<.4 and abs(c["yaw"])<.08 and abs(c["lateral_v"])<1.5
    left,slope = EXIT_LINE.get(g.track["id"],(0.,0.))
    target = left+slope*(c["s"]-p["line"]-g.exit)
    # 回正相对赛车线判断，弯道仍需保留随动转角。 Allow the steering needed to follow a curved road.
    k = g.rows[g.index(c["s"])][8]
    return (abs(c["left"]-target)<.12 and abs(c["yaw"]-atan(slope))<.015
            and abs(c["lateral_v"]-slope*c["v"])<.25
            and abs(c["steer"]-atan(WHEELBASE*k))<.02 and abs(c["yaw_rate"]-k*c["v"])<.08)


def offset(game):
    return game.side*(10. if game.track["id"]=="monaco" else 13.)


def walls(g,c,ds,lo,hi):
    # 与五站模型的通道外墙渐变一致。 Match the tapered outer wall in the five-circuit model.
    x = c["s"]%g.length
    if x>g.length*.5:
        x -= g.length
    t = clamp(min(x-g.entry+1,g.exit+1-x-ds)/32,0.,1.)
    tunnel = g.track.get("pitUnderpass")
    if tunnel and x>=tunnel["crossStart"]:
        return lo,max(hi,15.2)
    start = hi if g.side>0 else -lo
    outer = start+(abs(offset(g))+2.2-start)*t*t*(3-2*t)
    return (lo,outer) if g.side>0 else (-outer,hi)


def occupied(g,i,room):
    c = g.cars[i]
    if getattr(g,"stewards",None):
        return conflict(g,i,g.cars,g.stewards.edge,1.+max(0.,room)/g.transit)
    handoff = g.guided_exit and room<=0.
    speed = c["v"] if handoff else g.transit
    t = 0. if handoff else clamp(room/speed,0.,1.6)
    for j,other in enumerate(g.cars):
        if j==i or other["lane"]!="TRACK" or not running(other):
            continue
        relative = other["v"]-speed
        gap = g.control.gap(other,c)+relative*t
        margin = 7+(.35*abs(relative) if handoff and gap*relative<0 else 0.)
        if -max(10,margin+max(0.,relative)**2/50)<gap<max(12,margin+max(0.,-relative)**2/50):
            return True
    return False


def queued(g,i,room):
    # 幽灵车可以共用通道，但要错开最终汇入。 Stagger the final merge even when pit cars overlap.
    for j,other in enumerate(g.cars):
        if j==i or other["lane"]!="OUT" or not running(other):
            continue
        ahead = g.pits[j]["line"]+g.exit-other["s"]
        if (ahead,j)<(room,i) and room-ahead<16.:
            return True
    return False


class Route:
    def __init__(self,g,i):
        c,p = g.cars[i],g.pits[i]
        self.cap = g.transit
        self.peak = 0.
        self.grip = g.rubber[i].brake
        self.stationary = c["lane"]=="SERVICE"
        self.room = None
        self.tangent = None
        self.start = self.end = offset(g)
        self.length = 48.
        self.origin = p["line"]+g.entry
        if c["lane"]=="IN":
            self.start = p["start"]
            self.origin = p["line"]+p.get("turn_in",g.entry)
            self.length = max(1.,p["line"]+g.entry+48-self.origin)
            self.room = p["line"]+g.boxes[i]-c["s"]
            if g.stewards:
                self.tangent = 0.
                self.length = min(72.,g.boxes[i]-p.get("turn_in",g.entry)-2.)
                if p["purpose"]==DRIVE:
                    self.room = None
        elif c["lane"]=="OUT":
            if g.stewards:
                self.end,self.tangent = g.stewards.edge,0.
                self.origin = p["line"]+g.exit-g.stewards.bend
                self.length = g.stewards.bend-SETTLE
            elif g.guided_exit:
                self.end,self.tangent = EXIT_LINE.get(g.track["id"],(0.,0.))
                self.origin = p["line"]+max(g.exit-45.,g.boxes[i])
                self.length = p["line"]+g.exit-self.origin-SETTLE
            else:
                self.length = 45.
                self.origin = p["line"]+g.exit-self.length
                self.end = g.side*min(3.,g.bounds[g.index(g.exit)])
            tunnel = g.track.get("pitUnderpass")
            if tunnel:
                # 从 T1 下方换侧，随后独立汇入。 Cross below T1 before the merge.
                if c["s"] < p["line"]+tunnel["crossEnd"]:
                    self.origin = p["line"]+tunnel["crossStart"]
                    self.length = tunnel["crossEnd"]-tunnel["crossStart"]
                    self.end,self.tangent = -self.start,0.
                else:
                    self.start = -self.start
                    if not g.stewards and g.guided_exit:
                        self.origin = p["line"]+g.exit-80.
                        self.length = 80.-SETTLE
            room = p["line"]+g.exit-c["s"]
            p["release"] = room<(75. if g.stewards else 55.) and occupied(g,i,room)
            if g.guided_exit and room<65. and queued(g,i,room):
                p["release"] = True
                self.room = max(0.,room-40.)
            elif p["release"]:
                self.room = max(0.,room-(32. if g.stewards else 24.))

    def sample(self,s,v,ratio):
        u = (s-self.origin)/self.length
        t = clamp(u,0.,1.)
        d = self.end-self.start
        if self.tangent is not None:
            # 五次混合使位置、方向和曲率连续，末段沿赛车线切线收稳。
            # Blend into the tangent with continuous slope and curvature, then settle.
            d += self.tangent*(s-self.origin-self.length-SETTLE)
            weight = t**3*(10-15*t+6*t*t)
            rate = 30*t*t*(1-t)**2/self.length
            line = self.start+d*weight
            slope = d*rate+self.tangent*weight
            bend = d*60*t*(1-t)*(1-2*t)/self.length**2+2*self.tangent*rate
        else:
            line = self.start+d*t*t*(3-2*t)
            slope = d*6*t*(1-t)/self.length
            bend = d*6*(1-2*t)/self.length**2 if 0<=u<1 else 0.
        norm = hypot(ratio,slope)
        return line,(v*slope/norm,v*v*ratio*bend/norm**3)

    def command(self,c,dt):
        v = c["v"]
        speed = min(self.cap,v+11.*dt)
        # 通道口侧向位移较大时提前减速，为转向保留抓地。 Slow for wide transitions.
        if abs(self.end-self.start)>1 and c["s"]<self.origin+self.length:
            bend = 6*abs(self.end-self.start)/self.length**2
            limit = sqrt((13. if self.tangent is not None else 15.)*self.grip/bend)
            speed = min(speed,sqrt(limit**2+24.*max(0.,self.origin-c["s"])))
        if self.stationary:
            speed = 0.
        elif self.room is not None:
            # 预留本步平均速度所需距离。 Include this tick in the braking envelope.
            a = 12.*self.grip
            b = .5*a*dt
            safe = sqrt(max(0.,b*b+2*a*(self.room-.5*v*dt)))-b
            speed = min(speed,max(0.,safe))
            if self.room<.035:
                speed = 0.
        return dict(v=speed)
