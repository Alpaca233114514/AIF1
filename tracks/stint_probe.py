"""Frozen 22-car stop comparisons with identical allocation for every car."""
from direct_lab import run
from short_lab import simulate
from traffic_lab import PackPilot
from sport_probe import WetPilot
from surface import SurfaceRace
from nomination import NominationRace
from pathlib import Path

def field(job):
    wet,soft,seat,plan = job
    def factory(track,designs,q):
        return (NominationRace if soft else SurfaceRace)(22,0,designs,track=track,mode="short",
                                                           weather="lasting" if wet else "dry")
    lineup = ("ww6","ww5","w7","ww7","wwi") if wet else ("base","reverse","hmh","mhh")
    roster = [("normal",plan if i==seat else lineup[i%len(lineup)],98 if wet else 106) for i in range(22)]
    r = simulate("miami",100,roster,driver=WetPilot if wet else PackPilot,factory=factory)
    return dict(r,seat=seat,plan=plan,soft=soft,wet=wet)


if __name__=="__main__":
    jobs = [(False,s,i,p) for s in (False,True) for i in (2,7) for p in ("base","reverse","mhh","hmh")]
    jobs += [(True,False,2,p) for p in ("ww5","ww6","ww7","wwi")]
    run(field,jobs,Path("runs/energy-weekend/stint.jsonl"),6)
