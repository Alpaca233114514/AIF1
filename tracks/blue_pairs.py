"""Pairwise contact and wake suppression for Grip-20 lapping encounters."""
from race_control import running

VERSION = "blue-pair-air-1"
# The native sweep rejects inputs separated by at least 20 m of lap distance.
# Do not re-arm a masked pair inside that bound just because a flag changed.
SEPARATION = 20.0


def live(c):
    return running(c) and c["lane"] == "TRACK" and not c.get("ghost")


class BluePairs:
    version = VERSION

    def __init__(self, game):
        self.active = set()
        self.guarded = set()
        self.mask = [0]*len(game.cars)
        self.passable = self.mask.copy()

    def qualifying_pairs(self, rc, active, guarded, mask, passable):
        """Zero laps identifies a same-lap qualifying pair, never a blue flag."""
        g = rc.game
        cars = g.cars
        prior = {key for key in self.active | self.guarded if key[2] == 0}
        green = [i for i,c in enumerate(cars) if not rc.vsc and live(c)
                 and c["race_flag"]=="GREEN" and g.pits[i]["phase"]=="RACING"]
        flying = [j for j in green if cars[j]["lap_type"]=="FLY" and not cars[j]["invalid"]]
        # 四个子步各至多前进 3 米。 Use the hard progress bound, never current speed or intent.
        reachable = max(0,g.deadline-rc.turn)*12.
        for i in green:
            slow = cars[i]
            if slow["lap_type"]!="COOL":
                continue
            remaining = (slow["completed"]+1)*g.length-slow["s"]
            if slow["attempts_left"] and remaining <= reachable:
                continue
            for j in flying:
                key = i,j,0
                gap = slow["s"]-cars[j]["s"]
                if not (0. < gap <= max(35.,1.2*cars[j]["v"]) or
                        (key in prior and abs(gap)<SEPARATION)):
                    continue
                active.add(key)
                mask[i] |= 1 << j
                mask[j] |= 1 << i
                passable[i] |= 1 << j
                passable[j] |= 1 << i
        # 通行立即撤销，重叠时保留物理隔离。 No re-arming inside the contact sweep.
        for i,j,laps in prior-active:
            if (live(cars[i]) and live(cars[j]) and abs(cars[i]["s"]-cars[j]["s"])<SEPARATION
                    and not mask[i] & (1<<j)):
                guarded.add((i,j,laps))
                mask[i] |= 1 << j
                mask[j] |= 1 << i

    def update(self, rc):
        """Called after flags, before releasing the next simultaneous observation."""
        g = rc.game
        cars = g.cars
        L = g.length
        fresh = set()
        # blue_for names only the nearest car. Include a second pursuer only
        # when it independently meets the same live flag criteria as well.
        for i, slow in enumerate(cars):
            owner = slow["blue_for"]
            if owner is None or not live(slow) or slow["race_flag"] != "GREEN" or rc.vsc:
                continue
            for j, fast in enumerate(cars):
                if i == j or not live(fast) or fast["race_flag"] != "GREEN":
                    continue
                laps = round((fast["s"]-slow["s"])/L)
                if laps < 1:
                    continue
                # A different completed-lap count at the finish line is not a lap.
                gap = slow["s"]-fast["s"]+laps*L
                if (0. < gap < 1.2*fast["v"] and (j == owner or fast["v"] > slow["v"])):
                    fresh.add((i,j,laps))

        mask = [0]*len(cars)
        passable = mask.copy()
        active = set()
        for key in self.active | fresh:
            i,j,laps = key
            if laps == 0:
                continue
            a,b = cars[i],cars[j]
            if not live(a) or not live(b):
                continue
            gap = a["s"]-b["s"]+laps*L
            green = not rc.vsc and a["race_flag"] == b["race_flag"] == "GREEN"
            # Once armed, do not flicker with speed reversals, seat changes
            # in blue_for, the timing line, or the two car centres crossing.
            if key not in fresh:
                if not green:
                    if abs(gap) >= SEPARATION:
                        continue
                elif gap <= -max(SEPARATION,.8*b["v"]) or gap >= max(26.,1.45*max(a["v"],b["v"])):
                    continue
            active.add(key)
            mask[i] |= 1 << j
            mask[j] |= 1 << i
            if green:
                passable[i] |= 1 << j
                passable[j] |= 1 << i
        # Protection also applies before the first flag, in a side impact,
        # or when a backmarker closes from behind. It confers no permission
        # to ignore traffic or to overtake under neutralisation.
        guarded = set()
        road = [(i,c["s"]) for i,c in enumerate(cars) if live(c)]
        for pos,(i,s) in enumerate(road):
            for k in range(pos):
                j,t = road[k]
                distance = s-t
                if abs(distance) < L-SEPARATION or mask[i] & (1<<j):
                    continue
                laps = round(distance/L)
                if abs(distance-laps*L) > SEPARATION:
                    continue
                guarded.add((j,i,laps) if laps>0 else (i,j,-laps))
                mask[i] |= 1 << j
                mask[j] |= 1 << i
        if getattr(g,"q_cool_pass",False):
            self.qualifying_pairs(rc,active,guarded,mask,passable)
        self.guarded = guarded
        if mask != self.mask:
            for i, bits in enumerate(mask):
                g.engine.grid.inputs[i].blue_mask = bits
        self.mask = mask
        self.passable = passable
        self.active = active
