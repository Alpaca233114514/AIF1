"""Deterministic traffic and flag rules in centre-line coordinates."""

SPRINT = "sprint-8"
CONSTRUCTOR = "constructor-7"
PENALTY_SECONDS = {"missed_gate": 5, "squeeze": 5, "rear_end": 10, "obstruction": 10}
VSC_SPEED = 22.
MIN_TICKS = 30
RECOVERY_TICKS = 60
IMPACT_SPEED = 10.
EPS = 1e-8


def running(car):
    return car["finish"] is None and car.get("flag") not in ("BLACK","RETIRED")


def adjusted_time(car):
    # 分类但未收旗的车辆取最后一次过线。 Classified non-finishers retain their last crossing.
    raw = car["lap_start"] if car.get("classified") else car["finish"]
    return None if raw is None else round(raw + car.get("penalty_s", 0) + car.get("finish_adjustment_s", 0), 6)


class RaceControl:
    circuit = None

    def gap(self, a, b):
        d = a["s"]-b["s"]
        if self.circuit:
            return (d+self.circuit/2)%self.circuit-self.circuit/2
        return d

    def __init__(self, cars, machines, *, penalties=True):
        self.penalties = [] if penalties else None
        self.turn = 0
        self.minimum = 0
        self.incidents = {}
        self.slow = [0]*len(cars)
        self.squeeze = [0]*len(cars)
        for i, c in enumerate(cars):
            if penalties:
                c["penalty_s"] = 0
            c.update(width=machines[i].width if machines else 2.,
                     length=machines[i].length if machines else 5.394,
                     flag=None, strikes=0, reason=None)

    @property
    def yellow(self):
        return bool(self.minimum or self.incidents)

    def state(self):
        return dict(flag="YELLOW" if self.yellow else "GREEN", vsc=self.yellow,
                    speed_limit=VSC_SPEED if self.yellow else None, minimum_ticks=self.minimum,
                    incidents=[dict(seat=i, **r) for i, r in sorted(self.incidents.items())])

    def warn(self, i, c, reason):
        c["strikes"] += 1
        c.update(flag="BLACK_WHITE" if c["strikes"] < 3 else "BLACK", reason=reason)
        if c["flag"] == "BLACK":
            c["v"] = 0.
        elif self.penalties is not None:
            seconds = PENALTY_SECONDS[reason]
            c["penalty_s"] += seconds
            self.penalties.append(dict(turn=self.turn, seat=i, reason=reason, seconds=seconds))

    def incident(self, i, c, reason):
        if i in self.incidents:
            return
        self.warn(i, c, reason)
        if running(c):
            self.incidents[i] = dict(s=c["s"], reason=reason, ticks=RECOVERY_TICKS)
            self.minimum = MIN_TICKS

    def lateral(self, i, previous, active, left):
        c = previous[i]
        allowed = left
        # 并排时各自最多占用一半空隙。 Split the free lateral gap symmetrically.
        for j in active:
            other = previous[j]
            if i == j or abs(self.gap(other,c)) >= .5*(c["length"]+other["length"])-EPS:
                continue
            middle = .5*(other["left"]+c["left"])
            half = .25*(other["width"]+c["width"])
            if other["left"] > c["left"]:
                allowed = min(allowed, middle-half)
            else:
                allowed = max(allowed, middle+half)
        return allowed

    def travel(self, i, previous, front, cars, left, distance, yellow, dt):
        c = previous[i]
        room, impact = float("inf"), False
        for j in front:
            lead, after = previous[j], cars[j]
            if after["flag"] == "BLACK":
                continue
            gap = self.gap(lead,c)
            if self.circuit and gap < -EPS:
                continue
            size = .5*(c["length"]+lead["length"])
            width = .5*(c["width"]+lead["width"])
            # 两端在同侧且分离才可穿越纵向区间。 Require clearance over the full sweep.
            a, b = c["left"]-lead["left"], left-after["left"]
            inline = gap >= size-EPS and (a*b <= 0 or min(abs(a),abs(b)) < width-EPS)
            protected = j in self.incidents
            if protected and gap > EPS:
                reserve = 12.
            elif yellow and gap > EPS:
                reserve = 8. if inline else .05
            elif inline:
                reserve = size
            else:
                continue
            available = max(0., after["s"]-c["s"]-reserve) if not self.circuit else max(0.,gap+(after["s"]-lead["s"])-reserve)
            if available < room-EPS:
                room = available
                # 仅归责原本同线的高速追尾。 Exclude cut-ins and queued traffic.
                closing = distance - (after["s"]-lead["s"])
                impact = (not yellow and not protected and inline and abs(a) < width
                          and closing >= IMPACT_SPEED*dt and after["finish"] is None)
        return room, impact and room < distance-EPS

    def update(self, i, c, previous, blocked, impact, missed):
        if c["finish"] is not None:
            # 冲线步仍结算已构成的犯规。 Resolve a final-tick offence before the chequered flag.
            if self.penalties is not None and i not in self.incidents:
                if impact:
                    self.warn(i, c, "rear_end")
                elif self.squeeze[i] >= 10:
                    self.warn(i, c, "squeeze")
                if c["flag"] == "BLACK":
                    c["finish"] = None
                    return
            c["flag"] = "CHEQUERED"
        elif i in self.incidents:
            r = self.incidents[i]
            if c["s"]-r["s"] >= 12 and c["v"] >= 8:
                del self.incidents[i]
            elif not blocked:
                r["ticks"] -= 1
                if not r["ticks"]:
                    c.update(flag="BLACK", reason="recovery_timeout", v=0.)
        elif missed:
            self.incident(i, c, "missed_gate")
        elif impact:
            c["v"] = 0.
            self.incident(i, c, "rear_end")
        else:
            slow = not blocked and c["v"] < 2
            self.slow[i] = self.slow[i]+1 if slow else 0
            stalled = slow and c["s"] >= 0 and c["v"] == 0
            if (stalled or self.slow[i] >= 10) and any(
                    running(p) and p.get("lane","TRACK")=="TRACK" and self.gap(previous[i],p)>0 for p in previous):
                self.incident(i, c, "obstruction")
            elif self.squeeze[i] >= 10:
                self.warn(i, c, "squeeze")
                self.squeeze[i] = 0
        if not running(c):
            self.incidents.pop(i, None)
