"""Compare a weekend starting-tyre rule in isolation. Same Vector, car and driving logic."""
from concurrent.futures import ProcessPoolExecutor
from game import IDS
from qualifying import Qualifying
from grand_prix import GrandPrix
from drivers.vector import Vector
from workshop import PRESETS
from constructor import AERO_TRIAL
from weekend import apply_drops, collision_drops
from race_control import adjusted_time


def simulate(game, plans):
    game.sample_stride = 0
    drivers = [Vector(game.observe(i)) for i in range(2)]
    while not game.done:
        orders = {}
        for i,driver in enumerate(drivers):
            if not game.driver_active(i):
                continue
            obs = game.observe(i)
            cmd = driver.drive(obs)
            compound, stop, next_tyre = plans[i]
            car = obs["car"]
            if "qualifying" in obs:
                cmd.update(pit=compound if car["lane"]=="GARAGE" else 0,q=1)
            elif not game.turn:
                cmd["pit"] = compound
            elif car["stops"]==0:
                cmd["pit"] = next_tyre if car["lap"]>=stop and car["lane"]=="TRACK" else 0
            else:
                cmd["pit"] = 0
            orders[i] = cmd
        game.step(orders)
    return game.result()["stats"]


def compare(job):
    track, reverse, linked, first, second = job
    plans = [second,first] if reverse else [first,second]
    kwargs = dict(track=track, designs=[PRESETS[0]]*2, aero_model=AERO_TRIAL)
    q = simulate(Qualifying(2,0,stage="Q",**kwargs),plans if linked else [(1,3,3)]*2)
    ranks = q["qualifying"]
    if not all(ranks["best_ms"]):
        raise ValueError((track,ranks))
    grid = apply_drops(ranks["order"],collision_drops(q,[0,1],"Q",[]))
    race = simulate(GrandPrix(2,0,mode="short",**kwargs),[plans[i] for i in grid])
    cars = {plans[i][0]:c for i,c in zip(grid,race["cars"])}
    times = {plans[i][0]:t for i,t in enumerate(ranks["best_ms"])}
    a,b = first[0],second[0]
    if any(c["completed"]!=12 or c["stops"]!=1 or not c["classified"] for c in cars.values()):
        return track, reverse, linked, "unclassified", [(c["completed"],c["stops"],c["reason"]) for c in cars.values()]
    return track,reverse,linked,plans[grid[0]][0],times[a]-times[b],round(adjusted_time(cars[a])-adjusted_time(cars[b]),3)


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--hard",action="store_true")
    args = parser.parse_args()
    first, second = ((3,7,2),(2,5,3)) if args.hard else ((1,3,3),(2,5,3))
    with ProcessPoolExecutor(max_workers=4) as pool:
        for row in pool.map(compare,[(k,r,b,first,second) for k in IDS for r in (0,1) for b in (0,1)]):
            print(*row,sep=",",flush=True)
