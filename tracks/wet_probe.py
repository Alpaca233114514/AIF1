"""Frozen ladder tyre crossover, pressure from traffic without weather changes."""
from pathlib import Path
import argparse
from direct_lab import run
from short_lab import simulate
from traffic_lab import PackPilot
from surface import SurfaceRace
from surface_lab import TreadRace
from constructor import AERO_TRIAL

PLANS = {"w9":(6,(9,5)),"w6":(6,(6,5)),"i3":(5,(3,6)),"w7":(6,(7,5)), "w8":(6,(8,5)), "i5":(5,(5,6)), "i4":(5,(4,6)),
         "wiw":(6,(5,5),(7,6)), "wwi":(6,(5,6),(10,5)), "iww":(5,(2,6),(7,6)),
         "splash":(6,(5,5),(6,6))}
GRID = ("w7","i5","wiw","w8","i4","wwi","iww","splash","w7","i5","wiw")*2


class Pilot(PackPilot):
    def __init__(self,obs,style,plan,pace):
        super().__init__(obs,style,"base",pace)
        self.plan = PLANS[plan]


def sample(job):
    track,seat,plan,tread = job
    def factory(t,designs,q):
        return (TreadRace if tread else SurfaceRace)(len(designs),0,designs,track=t,mode="short",weather="lasting",aero_model=AERO_TRIAL)
    grid = list(GRID)
    grid[seat] = plan
    r = simulate(track,100,[("normal",p,98) for p in grid],driver=Pilot,factory=factory)
    return dict(r,plan=plan,seat=seat,tread=tread)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=8)
    p.add_argument("--originals",action="store_true")
    args = p.parse_args()
    jobs = [(t,i,p,d) for t,i in (("miami",2),("miami",7),("monza",2))
            for p in ("w6","w7","w8","w9","i3","wwi") for d in (True,False)
            if d or (t=="miami" and i==2 and p in ("i3","w9","w6"))]
    if args.originals:
        jobs = [("miami",2,p,d) for p in PLANS if p not in ("w6","w9","i3") for d in (False,True)]
    run(sample,jobs,args.output,args.workers)
