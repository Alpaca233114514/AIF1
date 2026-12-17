from pathlib import Path
from direct_lab import run
from short_lab import simulate
from traffic_lab import PackPilot
from nomination import NominationRace
from surface import SurfaceRace


def sample(job):
    t,p,soft = job
    def factory(track,designs,q):
        return (NominationRace if soft else SurfaceRace)(len(designs),0,designs,mode="short",track=t,weather="dry")
    r = simulate(t,100,[("normal",p,106)],driver=PackPilot,factory=factory)
    return dict(r,soft=soft,plan=p)


if __name__=="__main__":
    run(sample,[(t,p,s) for t in ("miami","monza","shanghai","suzuka")
                for p in ("base","reverse","early","late","mhh","hmh","mmh") for s in (True,False)],
                Path("runs/energy-weekend/nomination.jsonl"),4)
