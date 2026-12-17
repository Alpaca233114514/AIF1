"""Direct controller with a persistent, clearance-based passing line."""
import json
import sys

if __package__:
    from .free import Driver, clip
else:
    from free import Driver, clip


class Passer(Driver):
    def __init__(self, obs, **opts):
        super().__init__(obs, **opts)
        self.rival = None
        self.side = 0
        self.tight = [0.]*self.n
        distance = self.length
        for j in range(2*self.n-1,-1,-1):
            i = j%self.n
            distance = 0. if abs(self.k[i])>.032 else distance+self.ds
            self.tight[i] = distance

    @staticmethod
    def follow(rivals,x,v,speed,aim):
        for gap,o in rivals.values():
            if 0<gap<55 and abs(x-o["left"])<2.4:
                speed = min(speed,o["v"]+.8*(gap-7-.16*v))
        return speed,aim

    def traffic(self, obs, k, speed, aim):
        c = obs["car"]
        x,v,s = c["left"],c["v"],c["s"]
        rivals = {}
        for i,o in enumerate(obs["cars"]):
            if (i==obs["seat"] or o.get("lane","TRACK")!="TRACK"
                    or o.get("flag") in ("BLACK","RETIRED","CHEQUERED")):
                continue
            gap = (o["s"]-s+self.length/2)%self.length-self.length/2
            if -20<gap<65:
                rivals[i] = gap,o

        lane = c.get("pit",{})
        racing = (obs["turn"]>=150 and c.get("race_flag","GREEN")=="GREEN"
                  and c.get("vsc_reference") is None and lane.get("phase","RACING") in ("RACING","REQUESTED"))
        if self.rival not in rivals or not racing:
            self.rival = None
            if not racing:
                return self.follow(rivals,x,v,speed,aim)

        tight = self.tight[int(s/self.ds)%self.n] < max(90.,v*2.5)
        if self.rival is None and not tight:
            front = [(gap,i) for i,(gap,o) in rivals.items() if 7<gap<42 and v>=o["v"]-2]
            if front and v>24 and abs(k)<.003:
                gap,i = min(front)
                p = int(s/self.ds)
                straight = all(abs(self.k[j%self.n])<.004 for j in range(p,p+int(2.3*v/self.ds),3))
                if straight:
                    other = rivals[i][1]
                    self.side = (1 if x>other["left"] else -1) if abs(x-other["left"])>.6 else (
                                 1 if other["left"]<0 else -1)
                    self.rival = i

        if self.rival is None:
            return self.follow(rivals,x,v,speed,aim)
        gap,o = rivals[self.rival]
        if gap < -12 or gap>50 or (gap>12 and abs(k)>.006) or (tight and gap>7):
            self.rival = None
            return self.follow(rivals,x,v,speed,aim)

        # Keep the passing side past overlap. 完全驶过车身前不松开侧向间距。
        room = obs["halfWidth"]-1.65
        aim = clip(o["left"]+self.side*3.3,room)
        if gap>0 and abs(x-o["left"])<2.55:
            speed = min(speed,o["v"]+.65*(gap-9-.08*v))
        for i,(d,other) in rivals.items():
            if i==self.rival:
                continue
            if -8<d<15 and abs(aim-other["left"])<2.4:
                aim = x
            if d>0 and abs(x-other["left"])<2.4:
                speed = min(speed,other["v"]+.8*(d-7-.16*v))
        return speed,aim


if __name__=="__main__":
    for raw in sys.stdin:
        obs = json.loads(raw)
        if not obs["turn"]:
            driver = Passer(obs,pace=1.06)
        values = driver.drive(obs)
        print("D",*values[:5 if "qualifying" in obs else 4],flush=True)
