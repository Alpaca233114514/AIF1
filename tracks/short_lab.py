"""Local 12-lap tyre and passing experiments. All cars use the same race conditions."""
import argparse
import json
from pathlib import Path
from random import Random

from direct_lab import create, inputs, Log, run
from drivers.passer import Passer
from game import FIRST_SEASON, IDS
from ladder_rules import points
from pit_diagnosis import PLANS_TEST
from weekend import apply_drops, collision_drops
from workshop import PRESETS

PLANS = {**PLANS_TEST,"mhh":(2,(3,3),(7,3)),"hmh":(3,(4,2),(7,3)),
         "hmm":(3,(5,2),(8,2)),"shh":(1,(2,3),(7,3)),
         "mhh9":(2,(3,3),(9,3)), "hmh8":(3,(4,2),(8,3))}


class Traffic:
    def __init__(self,n):
        self.order = list(range(n))
        self.pending = {}
        self.last = [-100]*n
        self.hits = [0]*n
        self.active = set()
        self.moves = []

    def sample(self,g):
        now,cars = g.turn,g.cars
        for pair in g.control.touching:
            for i in pair:
                if i is not None:
                    self.last[i] = now
                    self.hits[i] += pair not in self.active
        self.active = set(g.control.touching)
        for i,c in enumerate(cars):
            if (c["lane"]!="TRACK" or g.pits[i]["phase"] not in ("RACING","REQUESTED")
                    or c["race_flag"]!="GREEN" or g.control.vsc or c["finish"] is not None
                    or c["flag"] in ("BLACK","RETIRED")):
                self.last[i] = now
        # Absolute progress ignores lapping. 用累计里程排除套圈，逐对确认名次交换。
        order = sorted(self.order,key=lambda i:-cars[i]["s"])
        if order!=self.order:
            rank = {i:p for p,i in enumerate(self.order)}
            for p,i in enumerate(order):
                for j in order[p+1:]:
                    if rank[i]>rank[j]:
                        self.pending.pop((j,i),None)
                        if now>150:
                            self.pending[i,j] = now
            self.order = order
        for (i,j),start in list(self.pending.items()):
            if max(self.last[i],self.last[j])>=start-30:
                del self.pending[i,j]
            elif now-start>=20 and cars[i]["s"]-cars[j]["s"]>max(cars[i]["length"],cars[j]["length"]):
                self.moves.append(dict(turn=start,confirmed=now,by=i,over=j))
                del self.pending[i,j]


def swap_plans(q):
    # 同一车手保留原发车格和驾驶风格，只交换每对的轮胎策略。 Swap plans within driver pairs.
    roster = []
    for style,plan,pace in q["roster"]:
        other, = [p for s,p,v in q["roster"] if s==style and v==pace and p!=plan]
        roster.append((style,other,pace))
    return dict(q,roster=roster)


def stagger(q):
    changed = {"hmh":"hmh8","mhh":"mhh9"}
    return dict(q,roster=[(s,changed.get(p,p),v) for s,p,v in q["roster"]])


def field(job):
    q,k,cap = job
    grid = q["grid"]
    result = simulate(q["track"],k,[q["roster"][i] for i in grid],cap=cap)
    for c in result["cars"]:
        entry = grid[c["grid"]-1]
        c.update(entry=entry,q_ms=q["times"][entry])
    return dict(result,seed=q["seed"])


def simulate(track, factor, roster, q=False, cap=80, *, driver=None, observer=None, designs=None, factory=create):
    if designs is not None and len(designs)!=len(roster):
        raise ValueError("one setup per seat")
    designs = designs if designs is not None else [PRESETS[0]]*len(roster)
    g = factory(track,designs,q)
    if not q:
        g.scale *= factor/100
        # 窄通道保留低限速。 Only the standard 80 km/h lane gets the trial limit.
        if round(g.cap*3.6)==80:
            g.cap = g.transit = cap/3.6
    g.sample_stride = 0
    driver = driver or pilot
    bots = [driver(g.observe(i),*spec) for i,spec in enumerate(roster)]
    logs = [Log() for b in bots]
    traffic = Traffic(len(roster)) if not q and len(roster)>1 else None
    while not g.done:
        orders = {i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots) if g.driver_active(i)}
        g.step(orders)
        if observer:
            observer.sample(g)
        if traffic:
            traffic.sample(g)
        for i in orders:
            logs[i].sample(g,i)
    stats = g.result()["stats"]
    if q:
        return stats["qualifying"]["best_ms"], apply_drops(stats["qualifying"]["order"],
                collision_drops(stats,list(range(len(roster))),"Q",[]))
    rows = []
    for i,((style,plan,pace),c,log) in enumerate(zip(roster,stats["cars"],logs)):
        status = "DSQ" if c["flag"]=="BLACK" else "OK" if c["finish"] is not None else "DNF"
        rows.append(dict(log.summary(c),style=style,plan=plan,pace=pace,grid=i+1,setup=designs[i],
                         hits=traffic.hits[i] if traffic else 0,defences=bots[i].defences,
                         classified=c["classified"],status=status,lap_start=c["lap_start"],finish=c["finish"],
                         penalty_s=c["penalty_s"],finish_adjustment_s=c["finish_adjustment_s"]))
    return dict(track=track,weather=getattr(g,"weather","dry"),factor=factor,cap=round(g.cap*3.6),cars=points(rows,"short"),
                moves=traffic.moves if traffic else [],sanctions=stats["penalties"],
                **(observer.finish(g,bots) if observer else {}))


class WeekendPilot(Passer):
    sample_control = False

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


def pilot(obs,style,plan,pace):
    return WeekendPilot(obs,style,plan,pace)


def entrants(seed):
    rows = []
    for i,style in enumerate(("normal","qualify","manage","attack","defend","normal",
                              "qualify","manage","attack","defend","normal")):
        pace = 106 if i<5 else 108 if i<10 else 107
        rows.extend([(style,"base" if i%2==0 else "reverse",pace),
                     (style,("mhh","hmh","shh")[i%3],pace)])
    Random(seed).shuffle(rows)
    return rows


def qualify(job):
    track,seed = job
    roster = entrants(seed)
    times,grid = simulate(track,100,roster,q=True)
    if not any(times):
        raise ValueError("no valid qualifying times")
    return dict(track=track,seed=seed,grid=grid,times=times,roster=roster)


def repeat(job):
    q = qualify(job)
    return dict(field((q,112,100)),qualifying=q)


def experiment(job):
    return simulate(*job)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("suite",choices=("sweep","duel","check","lane","contrast","solo","field","swap","stagger","q","repeat"))
    parser.add_argument("output")
    parser.add_argument("--workers",type=int,default=7)
    parser.add_argument("--grid",type=Path)
    args = parser.parse_args()
    cases = [(t,k,[("normal",plan,106)]) for k in (115,120,110) for t in FIRST_SEASON
             for plan in ("base","reverse","two","mhh","hms","mmh")]
    if args.suite=="duel":
        cases = [(t,k,[("normal",p,106) for p in pair]) for k in (115,118,100)
                 for t in IDS for pair in (("base","mhh"),("mhh","base"),("reverse","mhh"),("mhh","reverse"))]
    if args.suite=="check":
        cases = [(t,k,[("normal",p,106)]) for k in (115,118)
                 for t in IDS for p in ("base","reverse","mhh","hmh","shh","hmm","early","late")]
    if args.suite=="lane":
        cases = [(t,k,[("normal",p,106) for p in pair],False,cap)
                 for k,cap in ((110,100),(112,100),(110,110))
                 for t in ("barcelona","suzuka","silverstone","shanghai","spa","miami","monaco","monza")
                 for pair in (("base","mhh"),("mhh","base"))]
    if args.suite=="contrast":
        cases = [(t,k,[("normal",p,106) for p in pair],False,cap)
                 for k,cap in ((112,100),(100,100),(112,80))
                 for t in IDS for one in ("base","reverse")
                 for pair in ((one,"mhh"),("mhh",one))]
    if args.suite=="solo":
        cases = [(t,112,[("normal",p,106)],False,100)
                 for t in IDS for p in ("base","reverse","mhh","hmh","shh","two","hmm","mmh")]
    if args.suite in ("field","swap","stagger"):
        if args.grid is None:
            parser.error("--grid is required for field, swap and stagger")
        grids = [json.loads(line) for line in args.grid.read_text().splitlines()]
        if sorted(q["track"] for q in grids)!=sorted(IDS):
            raise ValueError("one qualifying session per circuit required")
        transform = {"swap":swap_plans,"stagger":stagger}.get(args.suite)
        jobs = ([(transform(q),112,100) for q in grids] if transform else
                [(q,k,cap) for k,cap in ((112,100),(100,80)) for q in grids])
        run(field,jobs,args.output,args.workers)
    elif args.suite=="repeat":
        run(repeat,[(t,11) for t in IDS],args.output,args.workers)
    elif args.suite=="q":
        run(qualify,[(t,7) for t in IDS],args.output,args.workers)
    else:
        run(experiment,cases,args.output,args.workers)
