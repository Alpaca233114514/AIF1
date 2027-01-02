"""Grip-20 review of defensive driving. Distances in metres, time in 100 ms ticks."""
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass
from duels import on_track
from road_space import INVALID, RacingSpace, half_length, half_span
from weaving import Pursuit

# Decisions use unrounded samples. Only the copy for the replay is rounded.
SECONDS = {"second_block": 5, "weaving": 5, "no_space": 5,
           "braking_move": 10, "unsafe_block": 10}


def next_gate(g, s, gates):
    # Use unwrapped progress so crossing the timing line cannot buy a new defence.
    u = s % g.length
    k = bisect_right(gates, u)
    return s-u+(gates[k] if k < len(gates) else g.length+gates[0])


@dataclass(frozen=True)
class Sample:
    tick: int
    x: float
    y: float
    gap: float
    closing: float
    half: float
    width: float
    room_left: float
    room_right: float
    brake: float
    slowing: bool

    def room(self, sign):
        return self.room_left if sign > 0 else self.room_right


@dataclass
class Defense:
    tick: int
    other: int
    sign: int
    origin: float
    until: float
    returned: bool = False


class Duel:
    """Continuous clean samples for a single ordered pair. Reset on interference."""
    def __init__(self):
        self.frames = deque(maxlen=23)
        self.pursuit = Pursuit()
        self.braking = None
        self.coasting = 0

    def add(self, point):
        frames = self.frames
        if point.slowing:
            if self.braking is None and frames and frames[-1].slowing:
                self.braking = frames[-1].tick
            self.coasting = 0
        else:
            self.coasting += 1
            if self.coasting >= 3:
                self.braking = None
        frames.append(point)

    def cover(self):
        """Recognise a reactive cover or closure of an already occupied lane."""
        p = self.frames[-1]
        tracker = self.pursuit
        opening = tracker.opening
        triple = tracker.step(p.tick, p.x, p.y)
        if tracker.covers and tracker.covers[-1][0] == p.tick:
            start, sign, origin, _, _ = opening
            return sign, origin, start, triple
        # A stationary pursuer can be blocked too. Count the crossing once.
        if len(self.frames) < 4 or abs(p.y-p.x) > .95:
            return None
        prev = self.frames[-2]
        if abs(prev.y-prev.x) <= .95:
            return None
        sign = 1 if prev.y > prev.x else -1
        if sign*(p.x-prev.x) <= max(.04, sign*(prev.y-p.y)):
            return None
        for old in self.frames:
            if p.tick-old.tick < 3:
                break
            if (sign*(old.y-old.x) >= 1.65 and sign*(p.x-old.x) >= 1.25
                    and all(abs(q.y-old.y) <= .35 for q in self.frames if q.tick >= old.tick)):
                return sign, old.x, old.tick, False
        return None

    def danger(self, defense, approach, car_width, *, check_closing=False, return_speed=None):
        """Separate a newly made cut from steering already in progress."""
        frames = self.frames
        if len(frames) < 4:
            return None
        p = frames[-1]
        for age in range(min(6, len(frames)-1), 1, -1):
            old = frames[-age-1]
            sign = 1 if old.y > old.x else -1
            move = sign*(p.x-old.x)
            if move < .60 or sign*(p.y-old.y) < -.25:
                continue
            # Track the lane occupied before the evasive manoeuvre. Do not let
            # the following car manufacture a claim by lunging into the leader.
            if any(sign*(q.y-old.y) < -.25 for q in list(frames)[-age:]):
                continue
            clear = sign*(old.y-old.x)-old.width
            room = p.room(sign)
            alongside = (old.gap <= old.half-1. and frames[-age].gap <= frames[-age].half-1.
                         and clear >= -.10)
            returning = (defense is not None and defense.sign == -sign and approach
                         and old.tick >= defense.tick and sign*(old.y-old.x) >= 1.4)
            if ((alongside or returning) and old.room(sign) >= car_width
                    and room < car_width-1.e-8):
                fields = dict(start=old.tick, room_m=round(room,4),
                              required_m=round(car_width,4), alongside=alongside)
                if return_speed is None or alongside:
                    return "no_space", fields
                # 只缩小未并排回线的保护范围。 A late evasive brake can hide the initial closing speed.
                window = list(frames)[-age:]
                started = next(q for q in window if sign*(q.x-old.x) >= .15)
                evading = any(q.tick > started.tick and (
                    sign*(q.y-started.y) >= .40 or q.brake >= max(.35,started.brake+.25))
                    for q in window)
                closing = max(0.,old.closing,p.closing)
                net = p.gap-p.half
                limit = max(15.,.25*return_speed,(1.5 if evading else 1.)*closing)
                if net <= limit:
                    fields.update(context="defense_return",clearance_m=round(net,4),
                                  closing_mps=round(closing,4),evading=evading,limit_m=round(limit,4))
                    return "no_space", fields
            if move < .8 or clear < .10 or sign*(old.y-p.x) > old.width-.10:
                continue
            # Rear movement must follow the defender's move. Already vacating
            # a lane or braking independently is not proof of having been forced.
            started = next((q for q in list(frames)[-age:] if sign*(q.x-old.x) >= .15), None)
            if not started or abs(started.y-old.y) > .15:
                continue
            evading = (sign*(p.y-started.y) >= .40 or
                       any(q.tick > started.tick and q.brake >= max(.35, started.brake+.25)
                           for q in frames))
            if not evading and sign*(p.y-p.x) > p.width-.10:
                continue
            # New lateral movement must start AFTER deceleration. A 0.3 s
            # stable history disambiguates a driver already going that way.
            if self.braking is not None and old.tick >= self.braking and len(frames) >= age+4:
                before = frames[-age-4]
                if abs(old.x-before.x) <= .25 and p.gap <= 25.:
                    fields = dict(start=old.tick, braking=self.braking, shift_m=round(move,4))
                    if not check_closing:
                        return "braking_move", fields
                    # 前车入弯时，后车可能仍在远处减速。 Test body clearance, not line similarity.
                    clearance = p.gap-p.half
                    closing = max(0., old.closing, p.closing)
                    horizon = 1.5 if evading else 1.
                    if clearance <= max(1., horizon*closing):
                        fields.update(clearance_m=round(clearance,4), closing_mps=round(closing,4),
                                      evading=evading)
                        return "braking_move", fields
            net = p.gap-p.half
            imminent = net <= 0. or (old.closing > 0. and net <= .65*old.closing)
            if imminent:
                return "unsafe_block", dict(start=old.tick, clearance_m=round(net,4),
                                            closing_mps=round(old.closing,4), evading=evading)
        return None


class DefenseReview:
    def __init__(self, cars, version):
        self.version = version
        self.space = RacingSpace(cars,corner_review=version >= 3)
        self.pairs = {}
        self.defended = {}
        self.charged = {}
        self.pending = {}
        self.entries = None

    def _racing(self, g, i, c, trace):
        owner = c["blue_for"]
        if owner is not None and not self.space.passable(g,i) & (1 << owner):
            return False
        return (not c["flag"] and c["v"] >= 25.
                and g.pits[i]["phase"] in ("RACING", "REQUESTED")
                and not INVALID.intersection(trace["reasons"]))

    def _neighbor(self, g, line, pos, step):
        # A car being lapped must not split an unrelated same-lap battle.
        # A physical guard alone still requires normal driving precautions.
        n = len(line)
        allowed = self.space.passable(g,line[pos][1])
        if not allowed:
            return (pos+step) % n
        for offset in range(1,n):
            k = (pos+step*offset) % n
            if not allowed & (1 << line[k][1]):
                return k
        return pos

    def _crowded(self, g, line, front, rear):
        if len(line) < 3:
            return False
        for pos, step, gap in ((front, 1, 25.), (rear, -1, 8.)):
            k = self._neighbor(g,line,pos,step)
            if k in (front,rear):
                continue
            car,other = g.cars[line[pos][1]],g.cars[line[k][1]]
            distance = (step*(other["s"]-car["s"])) % g.length
            if distance < gap and abs(other["left"]-car["left"]) < 3.:
                return True
        return False

    def _observe(self, rc, traces, i, j, pair):
        g = rc.game
        a, b = g.cars[i], g.cars[j]
        tick = rc.turn
        x, y = rc.free_left[i], rc.free_left[j]
        span, rear = half_span(a), half_span(b)
        half = half_length(a)+half_length(b)
        edge = g.half_width(a["s"]) - span
        point = Sample(tick, x, y, a["s"]-b["s"], b["v"]-a["v"], half, span+rear,
                       edge-x, edge+x, traces[j].get("brake",0.), a["ax"] <= -3.)
        pair.add(point)
        first = self.defended.get(i)
        if first and first.sign*(x-first.origin) <= .45:
            first.returned = True
        cover = pair.cover()
        approach = next_gate(g, a["s"], self.entries)-a["s"] <= 180.
        event = pair.danger(first, approach, b["width"], check_closing=getattr(g,"braking_review",False),
                            return_speed=b["v"] if getattr(g,"return_review",False) else None)
        if cover:
            sign, origin, start, triple = cover
            if first is None:
                self.defended[i] = Defense(tick, j, sign, origin,
                                           next_gate(g, a["s"], g.track["turns"]))
            elif event is None:
                # A return to the original line is not a second block.
                crossed = first.sign*(x-first.origin) <= -.60
                repeated = first.returned and sign == first.sign
                if crossed or repeated or triple:
                    reason = "second_block" if crossed or repeated else "weaving"
                    event = reason, dict(start=start, origin_m=round(first.origin,4),
                                         covers=[t for t,_ in pair.pursuit.covers])
        if event:
            reason, fields = event
            if first:
                fields.update(first=first.tick, first_other=first.other)
            self._note(rc, i, j, reason, dict(at=tick, gap=round(point.gap,4),
                                               lead_m=round(x,4), rear_m=round(y,4), **fields))

    def _note(self, rc, i, j, reason, fields):
        # Three ticks to merge the manoeuvre with an ensuing physical contact.
        # A single movement receives at most one sanction.
        if i in self.charged:
            last, _ = self.charged[i]
            if rc.turn-last <= 10 or reason in ("second_block","weaving"):
                return
        previous = self.pending.get(i)
        if previous and SECONDS[previous[3]] >= SECONDS[reason]:
            return
        start = previous[0] if previous else rc.turn
        self.pending[i] = (start, j, rc.game.cars[i]["s"], reason, fields)

    def _resolve(self, rc):
        g = rc.game
        for i, (tick,j,s,reason,fields) in list(self.pending.items()):
            if ((min(i,j),max(i,j)) in rc.touching
                    or (i,j) in rc.duels.pending or (j,i) in rc.duels.pending):
                # The physical contact review owns this incident.
                del self.pending[i]
                continue
            if (rc.turn-tick < 3 and rc.turn < g.max_ticks and not g.done
                    and on_track(g.cars[i]) and on_track(g.cars[j])):
                continue
            del self.pending[i]
            rc.record(i, s, reason, "penalty", other=j, **fields)
            rc.warn(i, g.cars[i], reason, SECONDS[reason])
            self.charged[i] = rc.turn, next_gate(g,s,g.track["turns"])

    def review(self, rc, traces):
        g = rc.game
        rows = self.space.sample(rc, traces)
        for i,j,reason,fields in self.space.near_misses(rc,rows):
            self._note(rc, i,j,reason,dict(at=rc.turn, **fields))
        if self.entries is None:
            self.entries = [gate["s"] for gate in g.checkpoints if gate["phase"] == "entry"]
        for i, first in list(self.defended.items()):
            if not on_track(g.cars[i]) or g.cars[i]["s"] >= first.until:
                del self.defended[i]
        for i, (_, until) in list(self.charged.items()):
            if not on_track(g.cars[i]) or g.cars[i]["s"] >= until:
                del self.charged[i]
        previous, self.pairs = self.pairs, {}
        if not rc.yellow:
            line = sorted((c["s"] % g.length, i) for i,c in enumerate(g.cars) if on_track(c))
            for pos, (_,i) in enumerate(line):
                rear = self._neighbor(g,line,pos,-1)
                j = line[rear][1]
                a,b = g.cars[i],g.cars[j]
                if not 0. < a["s"]-b["s"] <= min(45., .9*b["v"]):
                    continue
                # The pursuer must also see the defender as the next car.
                # A third car may be passable for just one of them.
                if (self._neighbor(g,line,rear,1) != pos
                        or i not in rc.free_left or j not in rc.free_left
                        or not self._racing(g,i,a,traces[i]) or not self._racing(g,j,b,traces[j])
                        or self._crowded(g,line,pos,rear)
                        or (i,j) in rc.duels.pending or (j,i) in rc.duels.pending):
                    continue
                p, q = g.index(a["s"]), g.index(b["s"])
                pair = previous.get((i,j))
                if g.straights[p] and g.straights[q]:
                    if pair is None:
                        pair = Duel()
                elif pair is None or max(abs(g.rows[p][8]),abs(g.rows[q][8])) >= .0018:
                    continue
                self.pairs[i,j] = pair
                self._observe(rc,traces,i,j,pair)
        self._resolve(rc)
