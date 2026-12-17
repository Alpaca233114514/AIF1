"""Paired unguided comparison. Every entry has its own fresh bot instance."""
import argparse

from direct_lab import create, inputs, Driver, Log, run
from drivers.feedback import Feedback
from game import IDS
from weekend import apply_drops, collision_drops
from workshop import PRESETS
from ladder_rules import points


def session(track, roster, qualifying, matched=False):
    game = create(track,[PRESETS[0]]*len(roster),qualifying)
    game.sample_stride = 0
    pilots = [Feedback(game.observe(i)) if name=="feedback" else Driver(game.observe(i),pace=1.095 if matched else 1.06)
              for i,name in enumerate(roster)]
    if matched and qualifying:
        for pilot in pilots:
            if isinstance(pilot,Feedback):
                pilot.release = 0
    records = [Log() for pilot in pilots]
    while not game.done:
        orders = {i:inputs(game,i,b,game.observe(i)) for i,b in enumerate(pilots) if game.driver_active(i)}
        game.step(orders)
        for i in orders:
            records[i].sample(game,i)
    stats = game.result()["stats"]
    if qualifying:
        q = stats["qualifying"]
        if not any(q["best_ms"]):
            raise RuntimeError("all qualifying laps invalid")
        return q["best_ms"], apply_drops(q["order"],collision_drops(stats,list(range(len(roster))),"Q",[]))
    rows = []
    for i,(name,car,log) in enumerate(zip(roster,stats["cars"],records)):
        status = "DSQ" if car["flag"]=="BLACK" else "OK" if car["finish"] is not None else "DNF"
        rows.append(dict(log.summary(car),pilot=name,grid=i+1,classified=car["classified"],
            status=status,lap_start=car["lap_start"],finish=car["finish"],penalty_s=car["penalty_s"],
            finish_adjustment_s=car["finish_adjustment_s"]))
    return points(rows,"short")


def job(case):
    k,roster,matched = case
    q,order = session(k,roster,True,matched)
    results = session(k,[roster[i] for i in order],False,matched)
    for r in results:
        r["q_ms"] = q[order[r["grid"]-1]]
    return dict(track=k,roster=roster,matched=matched,cars=results)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    parser.add_argument("--workers",type=int,default=3)
    parser.add_argument("--matched",action="store_true")
    args = parser.parse_args()
    run(job,[(k,roster,args.matched) for k in IDS for roster in (("fixed","feedback"),("feedback","fixed"),("feedback",))],
        args.output,args.workers)
