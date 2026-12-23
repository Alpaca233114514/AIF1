"""Local Grip-19 review of sustained blocking under blue flags."""
from race_control import running

WARNING, PENALTY = 30, 60


class BlueFlags:
    def __init__(self):
        self.windows = {}
        self.penalized = set()

    def clear(self, rc, i, j, traces):
        g = rc.game
        pairs = getattr(g,"blue_pairs",None)
        if pairs and pairs.mask[i] & (1<<j):
            return False
        a, b = g.cars[i], g.cars[j]
        if rc.previous[i]["blue_for"] != j or rc.yellow:
            return False
        for k in (i,j):
            c = g.cars[k]
            if (not g.straights[g.index(c["s"])] or c["v"] < 34 or c["aero_damage"] or c["wear"] >= .95
                    or g.pits[k]["phase"] != "RACING" or c["flag"] or c.get("ghost")
                    or abs(c["lateral_v"]) > .5 or (k==i and (not c["straight"] or c["ax"] < -1))
                    or traces[k]["reasons"].intersection(("contact","wall","off","slip","gate","pit","guard"))):
                return False
        gap = rc.gap(a,b)
        if (not 8 < gap < .8*b["v"] or abs(a["left"]-b["left"]) > 1
                or abs(a["left"]) > 1.25):
            return False
        # 留出变线和制动余量。 Require a clear corridor through the next two seconds.
        for d in range(0,int(2*b["v"])+10,10):
            p = g.index(a["s"]+d)
            if not g.straights[p] or g.rows[p][7] < 4.5:
                return False
        return not any(k not in (i,j) and running(c) and c["lane"]=="TRACK"
                       and -gap-2*max(c["v"],b["v"]) < rc.gap(c,a) < 2*b["v"]
                       for k,c in enumerate(g.cars))

    def review(self, rc, traces):
        cars = rc.game.cars
        windows = {}
        for i,a in enumerate(cars):
            j = a["blue_for"]
            if j is None:
                continue
            b = cars[j]
            # 跨计时线保持同一套圈事件。 Count relative laps, not individual line crossings.
            key = i,j,round((b["s"]-a["s"])/rc.circuit)
            if key in self.penalized or not self.clear(rc,i,j,traces):
                continue
            gap = rc.gap(a,b)
            closing = b["v"]-a["v"]
            if key not in self.windows and closing < 2:
                continue
            start, line, speed, ticks = self.windows.get(key,(gap,a["left"],b["v"],0))
            if abs(a["left"]-line) > .75 or (closing < 1 and speed-b["v"] < 1.5):
                continue
            # 先证明追近，再计持续跟车。 Equal pace alone cannot start the clock.
            if ticks or start-gap >= 3:
                ticks += 1
            windows[key] = start,line,max(speed,b["v"]),ticks
            if ticks in (WARNING,PENALTY):
                decision = "warning" if ticks==WARNING else "penalty"
                rc.record(i,a["s"],"blue_flag",decision,other=j,ticks=ticks,gap=round(gap,2))
                if ticks==PENALTY:
                    rc.warn(i,a,"blue_flag",5)
                    self.penalized.add(key)
        self.windows = windows
