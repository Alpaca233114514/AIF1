"""Pit autopilot. Supplies references to the normal vehicle controller, in SI units."""
from math import hypot, sqrt

from dynamics import clamp
from race_control import running


def offset(game):
    return game.side*(10. if game.track["id"]=="monaco" else 13.)


def walls(g,c,ds,lo,hi):
    # 与五站模型的通道外墙渐变一致。 Match the tapered outer wall in the five-circuit model.
    x = c["s"]%g.length
    if x>g.length*.5:
        x -= g.length
    t = clamp(min(x-g.entry+1,g.exit+1-x-ds)/32,0.,1.)
    start = hi if g.side>0 else -lo
    outer = start+(abs(offset(g))+2.2-start)*t*t*(3-2*t)
    return (lo,outer) if g.side>0 else (-outer,hi)


def occupied(g,i,room):
    c = g.cars[i]
    speed = g.transit
    t = clamp(room/speed,0.,1.6)
    for j,other in enumerate(g.cars):
        if j==i or other["lane"]!="TRACK" or not running(other):
            continue
        relative = other["v"]-speed
        gap = g.control.gap(other,c)+relative*t
        if -max(10,7+max(0.,relative)**2/50)<gap<max(12,7+max(0.,-relative)**2/50):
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
        self.start = self.end = offset(g)
        self.length = 48.
        self.origin = p["line"]+g.entry
        if c["lane"]=="IN":
            self.start = p["start"]
            self.origin = p["line"]+p.get("turn_in",g.entry)
            self.length = max(1.,p["line"]+g.entry+48-self.origin)
            self.room = p["line"]+g.boxes[i]-c["s"]
        elif c["lane"]=="OUT":
            self.length = 45.
            self.origin = p["line"]+g.exit-self.length
            self.end = g.side*min(3.,g.bounds[g.index(g.exit)])
            room = p["line"]+g.exit-c["s"]
            p["release"] = room<55. and occupied(g,i,room)
            if p["release"]:
                self.room = max(0.,room-24.)

    def sample(self,s,v,ratio):
        # 三次曲线只定义走线。速度和曲率前馈取其一、二阶导数。
        # The cubic is a reference only. Differentiate it for velocity and curvature feed-forward.
        u = (s-self.origin)/self.length
        t = clamp(u,0.,1.)
        d = self.end-self.start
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
            limit = sqrt(15.*self.grip/bend)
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
