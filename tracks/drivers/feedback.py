"""Direct-control driver with lap memory, traffic-based stops and qualifying gaps."""
import json
import sys

if __package__:
    from .free import Driver
else:
    from free import Driver


class Feedback(Driver):
    def __init__(self, obs):
        super().__init__(obs)
        self.memory = [0.]*max(1,round(self.length/40))
        self.prev_damage = 0.
        self.release = None
        self.commit = False

    def strategy(self,obs):
        c = obs["car"]
        if "qualifying" in obs or obs["turn"]==0 or obs["total_laps"]!=12:
            return super().strategy(obs)
        if c["stops"] or c["lane"]!="TRACK":
            return 0
        d = c["pit"]["entry_distance"]
        if c["lap"]==4 and 350<d<600 and c["wear"]<.72:
            # 近距离跟车才尝试提前换胎。 Undercut only when trapped in traffic.
            self.commit |= any(0<(o["s"]-c["s"])%self.length<max(18.,1.4*c["v"])
                              and o["lane"]=="TRACK" and not o["flag"] in ("BLACK","RETIRED","CHEQUERED")
                              for o in obs["cars"])
        return 3 if self.commit or c["lap"]>=5 else 0

    def drive(self,obs):
        c = obs["car"]
        if c.get("lane","TRACK")=="TRACK":
            n = len(self.memory)
            s = c["s"]
            damage = c.get("aero_damage",0.)
            risk = max(c["slip_front"],c["slip_rear"])
            if damage>self.prev_damage or abs(c["left"])>obs["halfWidth"]-1.:
                risk = 1.
            self.prev_damage = damage
            # 记录打滑位置，在下一圈入弯前预留制动距离。 Learn where to back off next lap.
            if risk>.12:
                index = int((s%self.length)*n/self.length)
                for lag in range(4):
                    self.memory[(index-lag)%n] = max(self.memory[(index-lag)%n],risk*(1-.19*lag))
            risk = self.memory[int((s%self.length)*n/self.length)]
            self.pace = (1.035 if self.rigid else 1.095) - .045*risk - .04*max(0.,c.get("wear",0.)-.6)
        pedal,wheel,boost,pit,intent = super().drive(obs)
        if c.get("lane")=="GARAGE":
            if self.release is None:
                self.release = min(500,80+obs["seat"]*18)
            intent = int(obs["turn"]>=self.release)
        return pedal,wheel,boost,pit,intent


if __name__=="__main__":
    for raw in sys.stdin:
        obs = json.loads(raw)
        if not obs["turn"]:
            driver = Feedback(obs)
        values = driver.drive(obs)
        print("D",*values[:5 if "qualifying" in obs else 4],flush=True)
