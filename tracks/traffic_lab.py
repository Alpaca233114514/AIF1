"""Paired direct-control tests, reusing a saved single shared Q per track."""
import argparse
from collections import deque
import json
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
    def traffic(self,obs,k,speed,aim):
        speed,aim = super().traffic(obs,k,speed,aim)
        c = obs["car"]
        if c["pit"]["phase"] not in ("RACING","REQUESTED","MERGING"):
            return speed,aim
        s,x,v = c["s"],c["left"],c["v"]
        lo,hi = 1.6-obs["halfWidth"],obs["halfWidth"]-1.6
        for j,o in enumerate(obs["cars"]):
            if j==obs["seat"] or o["lane"]!="TRACK" or o["flag"] in ("BLACK","RETIRED","CHEQUERED"):
                continue
            d = (o["s"]-s+.5*self.length)%self.length-.5*self.length
            if not -9<d<46:
                continue
            dx = x-o["left"]
            # 并排时给对方保留一条车道。 Hold separation even if a pass is aborted.
            if abs(d)<8.5 and abs(dx)>1.3:
                if dx>0:
                    lo = max(lo,o["left"]+2.65)
                else:
                    hi = min(hi,o["left"]-2.65)
            if 0<d and abs(dx)<2.55:
                closing = max(0.,v-o["v"])
                headway = 8.5+.20*v+.28*closing
                speed = min(speed,o["v"]+.8*(d-headway))
        return speed,max(lo,min(hi,aim)) if lo<=hi else x


class WindowPilot(PackPilot):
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
