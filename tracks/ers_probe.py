from concurrent.futures import ProcessPoolExecutor
from direct import DirectRace, ALLOWANCE
from drivers.free import Driver
from drivers.passer import Passer
from drivers.ers_passer import ERSPasser
from game import PLAY_TRACKS
from workshop import PRESETS


def race(job):
    track, legacy, pace, plain = job
    g = DirectRace(2,0,[PRESETS[0]]*2,track=track,mode="short",physics="grip-20",
                   allowance=[ALLOWANCE]*2,legacy_ers=legacy)
    g.sample_stride = 0
    plan = (2,(6,3))
    bots = [Driver(g.observe(0),plan=plan), (Passer if plain else ERSPasser)(g.observe(1),pace=pace,plan=plan)]
    lead = available = used = 0
    passed = end = None
    while not g.done:
        g.step({i:g.decode(i,b.command(g.observe(i))) for i,b in enumerate(bots) if g.driver_active(i)})
        if end is not None:
            continue
        a,b = g.cars
        if any(c["lane"]!="TRACK" or c["flag"] or c["stops"] for c in g.cars):
            end = g.turn
            continue
        available += bool(b["attack_ticks"])
        used += bool(b["overtake"])
        lead = lead+1 if b["s"]-a["s"] > max(a["length"],b["length"]) else 0
        if lead == 20 and passed is None:
            passed = g.turn-19
    res = g.result()
    events = [e["reason"] for e in res["stats"]["reviews"] if e.get("turn",1e9)<end]
    both = all(c["classified"] for c in res["stats"]["cars"])
    return (track,legacy,pace,passed, bool(passed and not events and both),
            events.count("contact"),both, res["score"][1]>res["score"][0],available,used)


if __name__ == "__main__":
    import json, sys
    plain = '--legacy-driver' in sys.argv
    with ProcessPoolExecutor(5) as pool:
        for r in pool.map(race,[(t,l,p,plain) for p in (1.025,1.06) for t in PLAY_TRACKS for l in ((False,) if plain else (True,False))]):
            print(json.dumps(r),flush=True)
