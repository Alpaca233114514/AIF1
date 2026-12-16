"""Isolate release timing with identical cars and driving code, without driver IPC."""
from drivers.vector import Vector
from game import IDS
from qualifying import Qualifying
from workshop import PRESETS


def probe(track, delay, rival_delay):
    g = Qualifying(2,0,[PRESETS[0]]*2,track=track,stage="Q")
    g.sample_stride = 0
    drivers = [Vector(g.observe(i)) for i in range(2)]
    test = 1
    while not g.done:
        orders = {}
        for i, driver in enumerate(drivers):
            if not g.driver_active(i):
                continue
            cmd = driver.drive(g.observe(i))
            cmd.update(pit=0, q=int(g.turn >= (delay if i==test else rival_delay)*10))
            if i!=test:
                cmd["boost"] = 0
            orders[i] = cmd
        g.step(orders)
    return g.best[test],sum(not a["deleted"] for a in g.lap_log[test])


if __name__=="__main__":
    print("track,rival_delay_s,early_ms,wait_12s_ms,early_valid,wait_valid")
    for track in IDS:
        for rival in (0,12):
            fast,a = probe(track,0,rival)
            wait,b = probe(track,12,rival)
            print(track,rival,fast,wait,a,b,sep=",",flush=True)
