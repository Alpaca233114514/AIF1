"""Single-car GP stints. One sample per simulation tick, FL FR RL RR."""
from concurrent.futures import ProcessPoolExecutor
import json
from direct import DirectRace
from direct_lab import inputs
from drivers.free import Driver
from traffic_lab import PackPilot
from workshop import PRESETS


def stint(job):
    track, bot, kind, laps, model, pace = job
    g = DirectRace(1, 0, [PRESETS[0]], track=track, mode="gp", vehicle_model=model)
    g.sample_stride = 0
    obs = g.observe(0)
    pilot = Driver(obs, pace=pace/100) if bot == "free" else PackPilot(obs, "normal", "base", pace)
    # 固定旧控制器以隔离热模型。 Freeze the original inputs policy for thermal comparisons.
    if bot == "pack":
        pilot.grip20_control = False
    pilot.plan = (kind,)
    c = g.cars[0]
    first = [None]*4
    full, peak, drop, temp = [[0.]*4 for _ in range(4)]
    ticks = steady = 0
    while not g.done and c["completed"] < laps:
        cmd = inputs(g, 0, pilot, g.observe(0))
        cmd["pit"] = kind if not g.turn else 0
        lap = c["completed"]+1
        g.step({0: cmd})
        t = g.rubber[0]
        assert t.kind == kind and not c["stops"]
        ticks += 1
        steady += lap > 3
        for j, w in enumerate(g.engine.grid.bodies[0].wheel):
            if w.grain >= 1:
                first[j] = first[j] or lap
                full[j] += 1
            peak[j] = max(peak[j], w.grain)
            drop[j] = max(drop[j], peak[j]-w.grain)
            if lap > 3:
                temp[j] += t.skin[j]
    def avg(values, n=1):
        return [round(v/n, 4) for v in values]
    return dict(track=track, bot=bot, pace=pace, compound=t.compound, model=model, laps=c["completed"],
                ticks=ticks, first=first, full=avg(full,ticks), peak=avg(peak), drop=avg(drop),
                skin=avg(temp,steady) if steady else None, wear=c["wear"], reason=c["reason"])


if __name__ == "__main__":
    import argparse
    from game import VEHICLE_MODEL, VEHICLE_5, VEHICLE_6, IDS

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=(VEHICLE_5, VEHICLE_6, VEHICLE_MODEL), default=VEHICLE_MODEL)
    parser.add_argument("--track", choices=IDS, default="shanghai")
    parser.add_argument("--laps", type=int, default=19)
    parser.add_argument("--pace", type=int, nargs=2, default=(78,81), metavar=("FREE","PACK"))
    args = parser.parse_args()
    jobs = [(args.track,b,k,args.laps,args.model,pace)
            for b,pace in zip(("free","pack"),args.pace) for k in (1,2,3)]
    with ProcessPoolExecutor(6) as pool:
        for row in pool.map(stint, jobs):
            print(json.dumps(row), flush=True)
