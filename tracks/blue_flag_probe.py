"""Offline blue-flag negotiation experiment. Run python tracks/blue_flag_probe.py."""
import json

from direct import DirectRace
from drivers.free import Driver
from game import DT, RIGID
from workshop import PRESETS

WINDOW = 80
OFFSET = 3.25
PACE = 40.
FREE = 44.


class ProbeDriver(Driver):
    """Fixed pace and line with the public driver's steering feedback."""

    def traffic(self, obs, k, speed, aim):
        return self.speed, self.offset

    def command(self, obs, speed, line, lift=False):
        self.speed, self.offset = speed, line
        wheel = self.drive(obs)[1]
        pedal = .14 + .33*(speed-obs["car"]["v"])
        return dict(pedal=max(0. if lift else -1., min(1., pedal)),
                    steer=wheel, boost=0, pit=0)


def route(g, a, b):
    """Conservative screen for straight, steady, dry test fixtures."""
    rc = g.control
    length = (a["length"]+b["length"])/2
    if rc.yellow or rc.contacts or any(c["flag"] or c["lane"] != "TRACK"
            or c["aero_damage"] or c["wear"] >= .95 for c in (a,b)):
        return None
    if rc.gap(a,b) < length+2.+2.5*max(0., b["v"]-a["v"]):
        return None
    # Reserve the approaching car's existing line through the deadline.
    for d in range(0, int(WINDOW*DT*FREE)+31, 5):
        p = g.index(a["s"]+d)
        if not g.straights[p] or g.rows[p][7] < OFFSET+a["width"]/2+.5:
            return None
    for side in (1,-1):
        if any(-12. < rc.gap(c,a)+(c["v"]-a["v"])*t < 12.
               and -2.5 < side*(c["left"]+t*c["lateral_v"]) < OFFSET+2.5
               for c in g.cars[2:] for t in range(9)):
            continue
        return side
    return None


class Exchange:
    """Fixed messages for the nominated pair, discarded on confirmed passage."""

    def __init__(self):
        self.messages = None
        self.events = {}
        self.separated = 0
        self.passed = 0

    def update(self, g):
        a,b = g.cars[:2]
        gap = g.control.gap(a,b)
        if "closed" in self.events:
            return
        if self.messages is None:
            if a["blue_for"] != 1:
                return
            self.events["opened"] = g.turn
            self.messages = {"fast": "keep"}
            self.initial_gap = gap
            return
        if "agreed" not in self.events:
            if a["blue_for"] != 1:
                self.messages = None
                return
            if self.initial_gap-gap < 3.:
                return
            side = route(g,a,b)
            if side is None:
                return
            self.messages["slow"] = "left" if side == 1 else "right"
            self.events["side"] = self.messages["slow"]
            self.events["agreed"] = g.turn
        # Blue may disappear when the centres cross. Wait for the whole car.
        width = (a["width"]+b["width"])/2
        length = (a["length"]+b["length"])/2
        self.separated = self.separated+1 if abs(a["left"]-b["left"]) >= width+.6 else 0
        if self.separated >= 2:
            self.events.setdefault("clear",g.turn)
        self.passed = self.passed+1 if gap <= -length-1.5 else 0
        if self.passed >= 2:
            self.events["closed"] = g.turn
            self.messages = None

    def targets(self, g, following):
        t = g.turn
        if not self.messages or "slow" not in self.messages:
            return PACE, 0., following, False
        line = OFFSET if self.messages["slow"] == "left" else -OFFSET
        f = min(1., (t-self.events["agreed"]+1)/7)
        line *= f*f*(3.-2.*f)
        if self.separated < 2:
            return PACE, line, following, False
        a,b = g.cars[:2]
        distance = g.control.gap(a,b)+(a["length"]+b["length"])/2+2.
        left = max(.5,(WINDOW-(t-self.events["agreed"]))*DT-.5)
        # Spend only the speed difference still needed to complete the pass.
        reduction = min(6., max(0., distance/left-(FREE-PACE)))
        return PACE-reduction, line, FREE, True


def run(track, traffic, negotiate):
    start = 1300. if track == "silverstone" else 150.
    n = 2+len(traffic)
    # This historical negotiation probe requires the original solid cars.
    g = DirectRace(n,0,[PRESETS[0]]*n,track=track,mode="gp",physics=RIGID,review_version=1)
    a,b = g.cars[:2]
    a.update(s=start,v=PACE,left=0.)
    b.update(s=start-26.+g.length,v=FREE,left=0.,completed=1,lap=2)
    for c,(d,x) in zip(g.cars[2:],traffic):
        c.update(s=start+d,v=PACE,left=x)
    for c in g.cars:
        c["passed"] = sum(p["s"] <= c["s"]%g.length for p in g.checkpoints)
    drivers = [ProbeDriver(g.observe(i)) for i in range(n)]
    channel = Exchange()
    finish = None
    contacts = 0
    min_margin = 100.
    max_deviation = 0.
    for t in range(120):
        # Identical approach in both runs. The fast car never changes its line.
        following = max(PACE, FREE-max(0,t-13)*.35)
        speed,line,target,lift = channel.targets(g,following)
        if "closed" in channel.events:
            target = FREE
        orders = {0: drivers[0].command(g.observe(0),speed,line,lift),
                  1: drivers[1].command(g.observe(1),target,0.)}
        for i,(_,x) in enumerate(traffic,2):
            orders[i] = drivers[i].command(g.observe(i),PACE,x)
        old = a["s"]
        g.step(orders)
        if negotiate:
            channel.update(g)
        contacts += bool(g.control.contacts)
        max_deviation = max(max_deviation,abs(b["left"]))
        min_margin = min(min_margin,*(g.half_width(c["s"])-abs(c["left"])-c["width"]/2 for c in g.cars))
        if a["s"] >= start+400.:
            finish = (t+(start+400.-old)/(a["s"]-old))*DT
            break
    if finish is None:
        raise RuntimeError("slow car did not reach the 400 m timing line")
    return dict(events=channel.events,active=channel.messages is not None,
                time=finish,contacts=contacts,margin_m=round(min_margin,3),
                fast_deviation_m=round(max_deviation,3),
                penalties=[p["reason"] for p in g.control.penalties])


def check(name, base, trial):
    events = trial["events"]
    assert all(not row["contacts"] and row["margin_m"] > 0. for row in (base,trial))
    assert not trial["penalties"] and trial["fast_deviation_m"] < .5
    if name == "boxed":
        assert set(events) == {"opened"} and trial["time"] == base["time"]
        return
    assert events["opened"] < events["agreed"] < events["clear"] < events["closed"]
    assert events["closed"]-events["agreed"] <= WINDOW and not trial["active"]
    if name == "left_busy":
        assert events["side"] == "right"


if __name__ == "__main__":
    for circuit in ("silverstone","monza"):
        for name, traffic in (("pair",()), ("88m",((88.,4.),)), ("89m",((89.,4.),)),
                              ("left_busy",((0.,3.7),)), ("boxed",((0.,3.7),(0.,-3.7)))):
            base = run(circuit,traffic,False)
            trial = run(circuit,traffic,True)
            check(name,base,trial)
            trial["loss_ms"] = round(1000*(trial["time"]-base["time"]),1)
            trial["baseline_penalties"] = base["penalties"]
            print(circuit,name,json.dumps(trial))
