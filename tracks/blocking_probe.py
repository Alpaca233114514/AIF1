"""Paired P2 driving policies, fixed grid and setup. Offline only."""
import argparse
import json
from statistics import mean

from direct import DirectRace
from direct_lab import inputs
from short_lab import Traffic
from traffic_lab import PackPilot
from workshop import PRESETS


class Probe(PackPilot):
    targets = 0

    def traffic(self,obs,k,speed,aim):
        speed,aim = super().traffic(obs,k,speed,aim)
        c = obs["car"]
        if (obs["turn"]<150 or abs(k)>.0015 or c["pit"]["phase"]!="RACING"
                or c["race_flag"]!="GREEN" or c.get("vsc_reference") is not None):
            return speed,aim
        if self.style=="pace":
            return min(speed,64.),aim
        if self.style=="mirror":
            close = [(c["s"]-o["s"],i) for i,o in enumerate(obs["cars"])
                     if o["lane"]=="TRACK" and 8<c["s"]-o["s"]<40 and o["finish"] is None]
            if close:
                self.targets += 1
                aim = obs["cars"][min(close)[1]]["left"]
        return speed,aim


def run(style,track,legacy=False):
    g = DirectRace(22,0,[PRESETS[0]]*22,track=track,mode="short",legacy_weaving=legacy)
    g.sample_stride = 0
    bots = [Probe(g.observe(i),style if i==1 else "normal","base",
                  109 if i==1 and style=="attack" else 106) for i in range(22)]
    traffic = Traffic(22)
    energy = [0.]*22
    while not g.done:
        orders = {i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots) if g.driver_active(i)}
        g.step(orders)
        for i in orders:
            energy[i] += .1*g.cars[i]["deployment_kw"]
        traffic.sample(g)
    result = g.result()
    stats = result["stats"]
    times = [c["adjusted_time"] for c in stats["cars"]]
    order = sorted(range(22),key=lambda i:-result["score"][i])
    complete = all(c["classified"] and c["completed"]==g.laps for c in stats["cars"])
    return dict(style=style,track=track,grid2_rank=order.index(1)+1,winner=order[0]+1,
                grid1_time=times[0],grid2_time=times[1],mean_rest=mean(times[2:]) if complete else None,
                times=times,energy_kj=energy,mean_rest_kj=mean(energy[2:]) if complete else None,
                laps=[c["completed"] for c in stats["cars"]],moves=len(traffic.moves),
                hits=traffic.hits,targets=bots[1].targets,defences=bots[1].defences,
                penalties=stats["penalties"],blocking=[r for r in g.control.reviews if r["reason"]=="weaving"])


if __name__=="__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("style",choices=("normal","attack","defend","mirror","pace"))
    cli.add_argument("--track",default="abudhabi")
    cli.add_argument("--legacy",action="store_true")
    args = cli.parse_args()
    print(json.dumps(run(args.style,args.track,args.legacy)))
