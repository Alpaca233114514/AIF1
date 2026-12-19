"""Independent review of repeated, reactive straight-line covers."""
from collections import deque
from duels import on_track

WINDOW = 80
RESPONSE = 22
UNSAFE = {"contact","wall","off","slip","gate","pit","guard","track_limits","lateral"}


class Pursuit:
    def __init__(self):
        self.recent = deque(maxlen=9)
        self.opening = None
        self.covers = deque(maxlen=3)

    def step(self,turn,front,rear):
        delta = rear-front
        if self.opening is None and abs(delta)>=1.4:
            sign = 1 if delta>0 else -1
            # 后车先抽头，排除同步循迹和前车先变线。 Require the attacker to move first.
            for x,y in self.recent:
                if abs(y-x)<=.95 and abs(front-x)<=.65 and sign*(rear-y)>=1.2:
                    self.opening = turn,sign,x,front,rear
                    break
        last = self.recent[-1] if self.recent else (front,rear)
        self.recent.append((front,rear))
        if self.opening is None:
            return False
        start,sign,origin,lead,attack = self.opening
        if sign*(rear-attack)>0:
            self.opening = start,sign,origin,lead,rear
        if turn-start>RESPONSE or sign*(rear-attack)<-.6 or sign*(front-lead)<-.6:
            self.opening = None
            return False
        # 后车自行回线不算封堵。 The defender must close the lane by its own movement.
        if (abs(delta)>.95 or sign*(front-origin)<1.25 or sign*(front-lead)<.8
                or sign*(front-last[0])<=max(.04,sign*(last[1]-rear))):
            return False
        self.opening = None
        self.recent.clear()
        self.recent.append((front,rear))
        if self.covers and self.covers[-1][1]==sign:
            self.covers.clear()
        self.covers.append((turn,sign))
        return len(self.covers)==3 and turn-self.covers[0][0]<=WINDOW


class Weaving:
    def __init__(self):
        self.pairs = {}
        self.charged = set()

    def review(self,rc,traces):
        g = rc.game
        cars = g.cars
        self.charged = {i for i in self.charged if g.straights[g.index(cars[i]["s"])]}
        previous,self.pairs = self.pairs,{}
        if rc.yellow or len(cars)<2:
            return
        # 按实际赛道位置排除夹车和套圈干扰。 Physical neighbours can be on different laps.
        line = sorted((c["s"]%g.length,i) for i,c in enumerate(cars) if on_track(c))
        n = len(line)
        if n<2:
            return
        for pos,(s,i) in enumerate(line):
            rear_s,j = line[pos-1]
            a,b = cars[i],cars[j]
            gap = a["s"]-b["s"]
            if i in self.charged or not 8<gap<min(40.,.85*b["v"]):
                continue
            if n>2 and ((line[(pos+1)%n][0]-s)%g.length<25 or
                        (rear_s-line[pos-2][0])%g.length<8):
                continue
            if any(c["v"]<34 or not g.straights[g.index(c["s"])] or c["ax"]<-3
                   or c["flag"] or c["blue_for"] is not None or c["aero_damage"]
                   or g.pits[k]["phase"]!="RACING" or UNSAFE.intersection(traces[k]["reasons"])
                   for k,c in ((i,a),(j,b))):
                continue
            if (i,j) in rc.duels.pending or (j,i) in rc.duels.pending:
                continue
            pair = previous.get((i,j))
            if pair is None:
                pair = Pursuit()
            self.pairs[i,j] = pair
            if pair.step(rc.turn,a["left"],b["left"]):
                rc.record(i,a["s"],"weaving","penalty",other=j,
                          covers=[t for t,_ in pair.covers],gap=round(gap,2))
                rc.warn(i,a,"weaving",5)
                self.charged.add(i)
