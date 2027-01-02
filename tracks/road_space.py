"""Occupied space, corner priority and same-lap responsibility in Grip-20 races."""
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass
from math import cos, hypot, sin

from duels import on_track

HORIZON = .5
RESERVE = .20
OVERLAP = 1.
INVALID = {"contact", "wall", "off", "track_limits", "slip", "gate", "pit",
           "guard", "lateral", "rollover", "wheel_loss"}


def half_span(c):
    return .5*(abs(cos(c["yaw"]))*c["width"] + abs(sin(c["yaw"]))*c["length"])


def half_length(c):
    return .5*(abs(cos(c["yaw"]))*c["length"] + abs(sin(c["yaw"]))*c["width"])


def conflict(ds, dx, vs, vx, length, width):
    """Continuous intersection of two swept rectangles, including between ticks."""
    lo, hi = 0., HORIZON
    for offset, speed, span in ((ds, vs, length), (dx, vx, width)):
        if abs(speed) < 1.e-9:
            if abs(offset) > span:
                return False
            continue
        a, b = (-span-offset)/speed, (span-offset)/speed
        lo, hi = max(lo, min(a,b)), min(hi, max(a,b))
        if lo > hi:
            return False
    return True


@dataclass(frozen=True)
class Pose:
    s: float
    x: float
    length: float
    width: float
    axle: float
    edge: float


def position(g, i, c):
    return Pose(c["s"], c["left"], half_length(c), half_span(c),
                c["s"]+g.suspensions[i].geometry.a*cos(c["yaw"]), g.half_width(c["s"]))


def pair_key(i, j):
    return (i,j) if i < j else (j,i)


def side(a, b):
    return 1 if b.x > a.x else -1


def overlap(a, b):
    return a.length+b.length-abs(a.s-b.s)


def reserved(rows, i, j):
    """Two consecutive clean positions on the same side. A centre swap is harmless."""
    if len(rows) < 2:
        return False
    for row in rows[-2:]:
        if i not in row or j not in row or overlap(row[i],row[j]) < OVERLAP:
            return False
    return side(rows[-1][i],rows[-1][j]) == side(rows[-2][i],rows[-2][j])


def in_traffic(g, i, j, cars):
    # A third car can force a change of line. Do not pick a culprit in a sandwich.
    for k,c in enumerate(cars):
        if k == i or k == j or not on_track(c):
            continue
        for seat in (i,j):
            if g.control.space.passable(g,seat) & (1 << k):
                continue
            if (abs(c["left"]-cars[seat]["left"]) < 3.
                    and abs(g.control.gap(c,cars[seat])) < 8.):
                return True
    return False


class RacingSpace:
    def __init__(self, cars, *, corner_review):
        # No pair's projected half-lengths can sum to more than the
        # largest chassis diagonal. Dimensions stay fixed for the race.
        self.extent = max(hypot(c["length"],c["width"]) for c in cars)+RESERVE+1.e-9
        # Slip samples can help establish responsibility, never priority.
        self.corner_history = deque(maxlen=7) if corner_review else None
        self.pair_aware = corner_review
        self.history = deque(maxlen=7)
        self.priority = {}
        self.bends = None
        self.last = {}

    def passable(self, g, i):
        return g.blue_pairs.passable[i] if self.pair_aware and g.blue_pairs else 0

    def observe(self, rc, i):
        """Read-only. The same verdict must be reached during action-only playback."""
        g = rc.game
        a = g.cars[i]
        left = right = protected = risk = give = earned = 0
        span = half_span(a)
        hi = g.half_width(a["s"])-span
        lo = -hi
        rows = list(self.history)
        if on_track(a):
            own_length = half_length(a)
            limit = self.extent
            for j,b in enumerate(g.cars):
                # The cumulative gap stays small across the finish line for cars
                # racing each other. A lapped car never enters these masks.
                ds = b["s"]-a["s"]
                if i == j or abs(ds) > 65.:
                    continue
                speed = b["v"]-a["v"]
                # Linear motion stays outside the longitudinal envelope
                # if both endpoints are beyond the same edge.
                if ((ds > limit and ds+speed*HORIZON > limit)
                        or (ds < -limit and ds+speed*HORIZON < -limit) or not on_track(b)):
                    continue
                dx = b["left"]-a["left"]
                length = own_length+half_length(b)
                width = span+half_span(b)
                bit = 1 << j
                if conflict(ds, dx, speed, b["lateral_v"]-a["lateral_v"],
                            length+RESERVE, width+RESERVE):
                    risk |= bit
                if abs(ds) < length:
                    if dx >= 0.:
                        left |= bit
                        hi = min(hi, b["left"]-width-RESERVE)
                    if dx <= 0.:
                        right |= bit
                        lo = max(lo, b["left"]+width+RESERVE)
                    if reserved(rows,i,j):
                        protected |= bit
                claim = self.priority.get(pair_key(i,j))
                if claim:
                    if claim[0] == i:
                        earned |= bit
                    else:
                        give |= bit
        return dict(left_mask=left, right_mask=right, protected_mask=protected,
                    risk_mask=risk, give_room_mask=give, priority_mask=earned,
                    min_left=round(lo,4), max_left=round(hi,4),
                    defense_used=i in rc.weaving.defended)

    @staticmethod
    def clean(rc, i, c):
        return (on_track(c) and c["v"] >= 8. and abs(c["yaw"]) < .35
                and c["race_flag"] == "GREEN" and not rc.vsc
                and rc.game.pits[i]["phase"] in ("RACING", "REQUESTED"))

    def sample(self, rc, traces):
        g = rc.game
        clean, slipping, nearby = {}, {}, {}
        for i,c in enumerate(g.cars):
            if self.corner_history is not None and on_track(c):
                # A later flag change must not rewrite who was free to pass here.
                nearby[i] = c["s"],c["left"],self.passable(g,i)
            if not self.clean(rc,i,c):
                continue
            reasons = INVALID.intersection(traces[i]["reasons"])
            if not reasons:
                clean[i] = position(g,i,c)
            elif (self.corner_history is not None and reasons == {"slip"}
                  and c["slip_front"] > c["slip_rear"]):
                slipping[i] = position(g,i,c)
        self.history.append(clean)
        if self.corner_history is not None:
            self.corner_history.append((slipping,nearby))
        rows = list(self.history)
        # Three clean ticks end the same impulse chain, even if the cars
        # briefly bounce apart. A fresh manoeuvre is reviewable after that.
        self.last = {key:rc.turn if key in rc.touching else t
                     for key,t in self.last.items() if rc.turn-t <= 3}
        self.corners(rc, rows)
        return rows

    def corners(self, rc, rows):
        """Identify the challenger at entry and award room only after a clean apex."""
        g = rc.game
        if self.bends is None:
            self.bends = {}
            self.approach = {}
            for entry, apex, end in zip(g.checkpoints[::3],g.checkpoints[1::3],g.checkpoints[2::3]):
                k = g.rows[g.index(apex["s"])][8]
                if abs(k) >= .0015:
                    self.bends[entry["s"]] = (apex["s"],end["s"],1 if k > 0 else -1)
            self.entries = sorted(self.bends)
        if len(rows) < 2:
            return
        prev, now = rows[-2:]
        # Only the first car crossing entry identifies the pair's roles.
        for i,a in now.items():
            if i not in prev:
                continue
            base = a.s-a.s%g.length
            k = bisect_right(self.entries, a.s-base)-1
            if k < 0:
                continue
            entry = self.entries[k]
            if prev[i].s >= base+entry:
                continue
            apex, end, inside = self.bends[entry]
            time = (base+entry-prev[i].s)/(a.s-prev[i].s)
            for j,b in now.items():
                if i == j:
                    continue
                key = pair_key(i,j)
                if j not in prev or key in self.approach or key in self.priority:
                    continue
                other = prev[j].s+time*(b.s-prev[j].s)
                if 0. < base+entry-other <= 25.:
                    self.approach[key] = j,base+apex,base+end,inside

        for cases in (self.approach, self.priority):
            for key, (challenger, apex, end, direction) in list(cases.items()):
                i,j = key
                if (i not in now or j not in now or max(now[i].s,now[j].s) >= end
                        or abs(now[i].s-now[j].s) > 25. or in_traffic(g,i,j,g.cars)
                        or (i,j) in rc.duels.pending or (j,i) in rc.duels.pending):
                    del cases[key]
                    continue
                if cases is self.priority:
                    if not reserved(rows,i,j) or side(now[i],now[j]) != direction:
                        del cases[key]
                    continue
                if max(now[i].s,now[j].s) < apex:
                    continue
                del cases[key]
                if len(rows) < 3 or not reserved(rows,i,j) or not reserved(rows[:-1],i,j):
                    continue
                j = challenger
                i = key[0] if key[1] == j else key[1]
                # First centre crossing, not whichever car is in front at tick end.
                t = min((apex-prev[k].s)/(now[k].s-prev[k].s) for k in key if now[k].s >= apex)
                def at(k, field):
                    start = getattr(prev[k],field)
                    return start+t*(getattr(now[k],field)-start)
                if side(now[i],now[j]) == direction:
                    # No mirror geometry in Grip-20. Use a published game proxy.
                    earned = (prev[j].axle >= prev[i].s+.5 and at(j,"axle") >= at(i,"s")+.5)
                else:
                    earned = at(j,"axle") > at(i,"axle")
                if earned:
                    self.priority[key] = j,apex,end,side(now[key[0]],now[key[1]])

    @staticmethod
    def movement(rows, i, j, end_i, end_j):
        """Measure both contributions before any collision impulse. Symmetric in seat order."""
        p, q = rows[-1][i],rows[-1][j]
        sign = side(p,q)
        for age in range(1,min(6,len(rows))+1):
            old = rows[-age]
            if i not in old or j not in old:
                break
            a,b = old[i],old[j]
            if side(a,b) != sign or overlap(a,b) < OVERLAP:
                break
            if not reserved(rows[:len(rows)-age+1],i,j):
                break
            delta = sign*(end_i-a.x)
            other = sign*(b.x-end_j)
            # Small corrections, both closing together or a cut long since
            # abandoned do not establish single-car responsibility.
            if (delta < .5 or delta+other < .35 or other > min(.15,.25*delta)
                    or sign*(end_i-p.x) < -.04):
                continue
            if any(sign*(b.x-row[j].x) > .20 for row in rows[-age:]):
                continue
            if sign*(b.x-a.x) < a.width+b.width-.10:
                continue
            return dict(samples=age, shift_m=round(delta,4), other_shift_m=round(other,4),
                        overlap_m=round(overlap(p,q),4), side="left" if sign>0 else "right")
        return None

    def corner_cut(self, rc, rows, key, at_impact=None):
        """An inside car runs wide onto an occupied line while the outside car holds or yields."""
        if len(rows) < 4 or not self.entries:
            return None
        g = rc.game
        trail = list(self.corner_history)
        # 保留事故和连续打滑保护。 Only restart after two clean, unpressured positions.
        restart = 0
        for index,(clean,(slipping,nearby)) in enumerate(zip(rows,trail)):
            for seat in key:
                if seat not in clean and seat not in slipping:
                    return None
                s,x,allowed = nearby[seat]
                if any(k not in key and not allowed & (1 << k) and abs(y-x)<3.
                       and abs((t-s+g.length/2)%g.length-g.length/2)<8.
                       for k,(t,y,_) in nearby.items()):
                    if not at_impact or getattr(g,"impact_review",0)!=2:
                        return None
                    restart = index+1
        if restart:
            rows,trail = rows[restart:],trail[restart:]
            if len(rows)<5 or not reserved(rows[:2],*key):
                return None
        if any(k in pair for pair in rc.duels.pending for k in key):
            return None
        cars = rc.previous if at_impact else g.cars
        for k in key:
            owner = cars[k].get("blue_for")
            if owner is not None and not self.passable(g,k) & (1 << owner):
                return None

        # Use the bend's entry/exit gates, not which nose was ahead at impact.
        s = max(cars[k]["s"] for k in key)
        base = s-s%g.length
        index = bisect_right(self.entries,s-base)-1
        if index < 0:
            return None
        entry = self.entries[index]
        apex, end, inside = self.bends[entry]
        if s >= base+end:
            return None
        i,j = sorted(key, key=lambda k: -inside*cars[k]["left"])
        if not at_impact and i not in trail[-1][0]:
            return None
        # Only the inside car may supplement its own evidence with slip samples.
        restored = []
        for clean,(slipping,_) in zip(rows,trail):
            row = dict(clean)
            if i in slipping:
                row[i] = slipping[i]
            restored.append(row)
        if not reserved(restored,i,j):
            return None
        sign = -inside
        finish = (at_impact(i),at_impact(j)) if at_impact else (cars[i]["left"],cars[j]["left"])
        for age in range(len(rows)-1,2,-1):
            window = restored[-age-1:]
            if (not any(i in slip for slip,_ in trail[-age:])
                    or not all(i in r and j in r and side(r[i],r[j]) == sign
                               and overlap(r[i],r[j]) >= OVERLAP
                               and min(r[i].s,r[j].s) >= base+entry for r in window)):
                continue
            a,b = window[1][i],window[1][j]
            clear = sign*(b.x-a.x)-a.width-b.width
            if clear < .10:
                continue
            points = [(r[i].x,r[j].x) for r in window[1:]]
            if at_impact:
                points.append(finish)
            # Do not punish a yielding car or resolve a mutual convergence by seat order.
            if any(sign*(u-x) < -.04 or sign*(y-v) > .10
                   for (x,y),(u,v) in zip(points,points[1:])):
                continue
            delta = sign*(finish[0]-a.x)
            other = sign*(b.x-finish[1])
            if (delta < .50 or delta+other < .35 or other > min(.15,.25*delta)
                    or any(sign*(b.x-y) > .20 for x,y in points)):
                continue
            if not at_impact:
                # A free outside lane is not proof of forced avoidance. Require a
                # stationary lateral reference until the inside car moves first.
                if (delta < .80 or other > -.40 or delta-clear < .10
                        or abs(window[0][j].x-b.x) > .10
                        or not any(sign*(x-a.x) >= .20 and abs(y-b.x) <= .10
                                   for x,y in points[1:-1])):
                    continue
            return i,j,dict(context="corner_squeeze", samples=age, apex_m=round(base+apex,4),
                            clearance_m=round(clear,4), shift_m=round(delta,4),
                            other_shift_m=round(other,4), side="left" if sign>0 else "right",
                            overlap_m=round(overlap(restored[-1][i],restored[-1][j]),4),
                            slip_samples=sum(i in slip for slip,_ in trail[-age:]))
        return None

    def hit(self, rc, i, j, *, lateral=True):
        """Return an attribution only for a first, isolated lateral impact."""
        rows = list(self.history)
        g, prev = rc.game, rc.previous
        key = pair_key(i,j)
        standard = reserved(rows,i,j)
        corner = self.corner_history is not None and lateral
        if ((not standard and not corner) or key in rc.contacts or key in self.last
                or (i,j) in rc.duels.pending or (j,i) in rc.duels.pending
                or in_traffic(g,i,j,prev)):
            return None
        grid = g.engine.grid
        # No inference from damage inflicted after the first impact. A separate
        # vehicle or a prior barrier strike can account for the change of line.
        if not grid.free_moves or any(not self.clean(rc,k,prev[k]) for k in key):
            return None
        first = None
        for h in grid.impacts[:grid.hits]:
            pair = pair_key(int(h.a),int(h.b))
            if pair == key:
                first = h.time if first is None else min(first,h.time)
            elif i in pair or j in pair:
                return None
        if first is None or any(grid.outputs[k].impact >= 0. and grid.outputs[k].wall_time <= first
                                for k in key):
            return None
        # The author of a late input must not be blamed for motion that would
        # have occurred only after the first impact. Interpolate its 25 ms segment.
        k = min(3,int(first*4))
        def at_impact(seat):
            path = grid.free_path_left[seat]
            return path[k]+(first*4-k)*(path[k+1]-path[k])
        claim = self.priority.get(key)
        if standard:
            for a,b in (key,key[::-1]):
                fields = self.movement(rows,a,b,at_impact(a),at_impact(b))
                if fields:
                    fields.update(impact=round(first,6), priority=claim[0] if claim else None)
                    return a,b,fields
        if corner:
            cut = self.corner_cut(rc,rows,key,at_impact)
            if cut:
                cut[2].update(impact=round(first,6), priority=claim[0] if claim else None)
                return cut
        return None

    def near_misses(self, rc, rows):
        """Check earned exit room and clearly forced evasions, in either direction."""
        if len(rows) < 4:
            return
        now = rows[-1]
        if self.corner_history:
            # At most one car may be sliding. The other must still be clean.
            for i,pose in self.corner_history[-1][0].items():
                for j,other in now.items():
                    if overlap(pose,other) < OVERLAP:
                        continue
                    cut = self.corner_cut(rc,rows,pair_key(i,j))
                    if cut:
                        a,b,fields = cut
                        yield a,b,"unsafe_block",dict(start=rc.turn-fields["samples"]+1,
                                                       evading=True,**fields)
        line = sorted(now,key=lambda k:now[k].s)
        for p, i in enumerate(line):
            for j in line[p+1:]:
                if now[j].s-now[i].s > 7.:
                    break
                if (not reserved(rows,i,j) or in_traffic(rc.game,i,j,rc.game.cars)
                        or (i,j) in rc.duels.pending or (j,i) in rc.duels.pending):
                    continue
                for a,b in ((i,j),(j,i)):
                    case = self.avoidance(rc,rows,a,b)
                    if case:
                        yield a,b,*case

    def avoidance(self, rc, rows, i, j):
        p,q = rows[-1][i],rows[-1][j]
        sign = side(p,q)
        claim = self.priority.get(pair_key(i,j))
        lane = rc.game.cars[j]["width"]
        room = p.edge-sign*p.x-p.width
        for age in range(2,len(rows)):
            old = rows[-age-1]
            if i not in old or j not in old:
                break
            a,b = old[i],old[j]
            if side(a,b) != sign or overlap(a,b) < OVERLAP:
                break
            shift = sign*(p.x-a.x)
            if shift < .60 or any(sign*(r[j].x-b.x) < -.20 for r in rows[-age:]):
                continue
            if (claim and claim[0] == j and a.edge-sign*a.x-a.width >= lane
                    and room < lane-1.e-8):
                return "no_space", dict(start=rc.turn-age, priority=j, apex_m=round(claim[1],4),
                                        room_m=round(room,4), required_m=round(lane,4))
            if (sign*(b.x-a.x) >= a.width+b.width+.10 and sign*(b.x-p.x) <= a.width+b.width-.10
                    and shift >= .80 and sign*(q.x-b.x) >= .40
                    and any(sign*(r[i].x-a.x) >= .20 and abs(r[j].x-b.x) <= .10
                            for r in rows[-age:-1])):
                return "unsafe_block", dict(start=rc.turn-age, evading=True,
                                             shift_m=round(shift,4), overlap_m=round(overlap(p,q),4))
        return None
