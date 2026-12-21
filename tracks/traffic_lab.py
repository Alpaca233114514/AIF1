"""Paired direct-control tests, reusing a saved single shared Q per track."""
import argparse
from collections import deque
import json
from math import sqrt
from pathlib import Path

from direct_lab import run
from short_lab import PLANS, simulate, WeekendPilot


class Observer:
    def __init__(self):
        self.contacts = []
        self.exit_trace = []
        self.active = set()
        self.merges = []
        self.previous = {}

    def sample(self,g):
        for a,b in g.control.touching-self.active:
            ids = [a] if b is None else [a,b]
            cars = [g.cars[i] for i in ids]
            self.contacts.append(dict(turn=g.turn,seats=ids,phase=[g.pits[i]["phase"] for i in ids],
               speed=[round(c["v"],1) for c in cars],gap=round(abs(cars[0]["s"]-cars[-1]["s"]),1),
               dx=round(abs(cars[0]["left"]-cars[-1]["left"]),2),
               bend=round(abs(g.rows[g.index(cars[0]["s"])][8]),4)))
        self.active = set(g.control.touching)
        for i,(p,c) in enumerate(zip(g.pits,g.cars)):
            if p["phase"]=="EXIT_LANE":
                if g.track["id"]=="silverstone" and i<4:
                    self.exit_trace.append([g.turn,i,round(c["s"]%g.length,2),round(c["left"],3),
                                           round(c["v"],2),round(c["lateral_v"],3),g.rows[g.index(c["s"])][7]])
            if self.previous.get(i)=="EXIT_LANE" and p["phase"]!="EXIT_LANE":
                close = [round((o["s"]-c["s"]+g.length/2)%g.length-g.length/2,1)
                         for j,o in enumerate(g.cars) if i!=j and o["lane"]=="TRACK" and o["finish"] is None]
                self.merges.append(dict(seat=i,lap=c["completed"],turn=g.turn,
                                        nearby=sorted(d for d in close if -70<d<120)))
            self.previous[i] = p["phase"]

    def finish(self,g,bots):
        return dict(contacts=self.contacts,trace=self.exit_trace,merges=self.merges,
                    crossings=[e for e in g.stewards.log if e["event"]=="CROSS_LINE"],
                    decisions=[getattr(b,"decisions",[]) for b in bots])


class ExitPilot(WeekendPilot):
    def __init__(self,obs,*spec):
        super().__init__(obs,*spec)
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
        if not self.grip20_control or obs.get("physics")!="grip-20" or c.get("lane")!="TRACK":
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
        if c["pit"]["phase"] not in ("RACING","REQUESTED","MERGING"):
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


class ReferencePackPilot(PackPilot):
    # 进站窗口和出口实验保留原基线。 Keep the pit-window and corridor experiments on their original controller.
    adaptive_traffic = False


class WindowPilot(ReferencePackPilot):
    def __init__(self,obs,*spec):
        super().__init__(obs,*spec)
        self.anchor = {}
        self.zones = {}
        self.history = deque(maxlen=100)
        self.decisions = []
        self.continue_to = 0
        self.committed = False

    def estimate(self,obs):
        c = obs["car"]
        # 用自己的首次进站标定时间损失。 Calibrate pit loss from the first stop and an earlier green lap.
        first = self.plan[1][0]
        if first not in self.zones or first-1 not in self.zones:
            return None
        loss = self.zones[first]-self.zones[first-1]
        if not 3<loss<45 or len(self.history)<2:
            return None
        behind,blocked = [],False
        for j,o in enumerate(obs["cars"]):
            if j==obs["seat"] or o["finish"] is not None or o["lane"]!="TRACK" or o["flag"] in ("BLACK","RETIRED"):
                continue
            gap = (o["s"]-c["s"]+.5*self.length)%self.length-.5*self.length
            if 0<gap<max(25.,c["v"]*.8) and o["v"]<c["v"]+2:
                blocked = True
            if not self.history[0][0]-c["s"]<=gap<0:
                continue
            # 以自己此前通过对手当前位置的时刻估算落后秒数。 Use recorded passage times, not constant speed.
            _,then = min(self.history,key=lambda item:abs(item[0]-c["s"]-gap))
            delta = loss-(obs["turn"]-then)*obs["dt"]
            if -1.4<delta<2.5:
                behind.append(round(delta,2))
        return dict(loss=round(loss,2),blocked=blocked,traffic=behind)

    def strategy(self,obs):
        c,t = obs["car"],obs["turn"]
        if "qualifying" in obs or len(self.plan)!=3 or c["stops"]>=2:
            return super().strategy(obs)
        lap,d = c["lap"],c["pit"]["entry_distance"]
        if c["lane"]=="TRACK":
            if t%5==0:
                self.history.append((c["s"],t))
            if 350<d<=420:
                self.anchor.setdefault(lap,t)
            if lap-1 in self.anchor and lap-1 not in self.zones and c["s"]>=(lap-1)*self.length+self.geom["solid"]:
                self.zones[lap-1] = (t-self.anchor[lap-1])*obs["dt"]
        if c["stops"]==0:
            return super().strategy(obs)
        if c["lane"]!="TRACK":
            return 0
        nominal,compound = self.plan[2]
        if self.committed or lap>=nominal+1:
            return compound
        if lap<nominal-1 or lap<self.continue_to or d>420:
            return 0
        ctx = self.estimate(obs)
        spent = max(1,lap-self.plan[1][0])
        next_wear = c["wear"]*(spent+1)/spent
        green = c["race_flag"]=="GREEN" and c.get("vsc_reference") is None
        self.committed = self.choose(lap,nominal,ctx,green,next_wear)
        self.decisions.append(dict(lap=lap,turn=t,pit=self.committed,forecast=ctx,
                                   next_wear=round(next_wear,3),green=green))
        self.continue_to = lap+1
        return compound if self.committed else 0

    @staticmethod
    def choose(lap,nominal,ctx,green,next_wear):
        if ctx is None or not green:
            return lap>=nominal
        if lap<nominal:
            return ctx["blocked"] and not ctx["traffic"]
        if ctx["traffic"] and not ctx["blocked"] and next_wear<.89:
            return False
        return True


class EarlyPilot(WindowPilot):
    @staticmethod
    def choose(lap,nominal,ctx,green,next_wear):
        return lap>=nominal or WindowPilot.choose(lap,nominal,ctx,green,next_wear)


class CorridorPilot(WindowPilot):
    def traffic(self,obs,k,speed,aim):
        speed,aim = super().traffic(obs,k,speed,aim)
        c = obs["car"]
        if c["pit"]["phase"] not in ("RACING","REQUESTED"):
            return speed,aim
        s = c["s"]%self.length
        if not self.geom["handoff"]-110<s<self.geom["solid"]+20:
            return speed,aim
        side = c["pit"]["side"]
        for o in obs["cars"]:
            if o.get("corridor")!="EXIT":
                continue
            gap = (o["s"]-c["s"]+self.length/2)%self.length-self.length/2
            if -20<gap<max(45.,1.35*c["v"]):
                # 对外侧出站车留出完整车道。 Reserve the exit lane while the other car rejoins.
                limit = max(0.,min(side*o["left"]-3.1,.35*obs["halfWidth"]))
                aim = side*min(side*aim,limit)
                self.rival = None
        return speed,aim


def allocation(q,count):
    from game import IDS
    rows = q["roster"]
    pairs = {(s,v,len(PLANS[p])):p for s,p,v in rows}
    order = []
    for stops in (3,2):
        seats = [i for i,(_,p,_) in enumerate(rows) if len(PLANS[p])==stops]
        offset = (IDS.index(q["track"])*5+q["seed"])%len(seats)
        order.extend(seats[offset:]+seats[:offset])
    chosen = set(order[:count])
    return [(s,pairs[s,v,3 if i in chosen else 2],v) for i,(s,p,v) in enumerate(rows)]


def race(job):
    q,version,count = job
    lineup = allocation(q,count)
    roster = [lineup[i] for i in q["grid"]]
    pilot = {"base":WeekendPilot,"exit":ExitPilot,"pack":PackPilot,"window":WindowPilot,"early":EarlyPilot,"corridor":CorridorPilot}[version]
    result = simulate(q["track"],112,roster,cap=100,driver=pilot,observer=Observer())
    return dict(result,version=version,seed=q["seed"],grid=q["grid"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("version",choices=("base","exit","pack","window","early","validation","corridor"))
    parser.add_argument("--counts",nargs="+",type=int,choices=range(23),default=[11])
    parser.add_argument("grid",type=Path)
    parser.add_argument("output")
    parser.add_argument("--workers",type=int,default=7)
    parser.add_argument("--tracks",nargs="+")
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.grid.read_text().splitlines()]
    grids = [r.get("qualifying",r) for r in rows if not args.tracks or r["track"] in args.tracks]
    versions = ("early","pack","window") if args.version=="validation" else (args.version,)
    run(race,[(q,v,n) for v in versions for n in args.counts for q in grids],args.output,args.workers)


if __name__=="__main__":
    main()
