"""Run the same grid on the selected circuits and report resource use and finishing order."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from pathlib import Path
import gzip
import json
from functools import partial
from arena import core
from grand_prix import GrandPrix
from game import IDS, ROOT
from ladder_rules import GRID, LADDER_GRID
from verify import verify
from workshop import PRESETS


def showcase_grid():
    names = ["Attack", "Pace", "Vector"]
    return names, [name.lower()+".py" for name in names], [PRESETS[0]]*len(names)


def probe_grid(size):
    if not 2 <= size <= LADDER_GRID:
        raise ValueError("unsupported probe grid size")
    if size <= GRID:
        names = ["Attack","Pace","Starter","Reserve","Rush","Smooth","Rookie","Save"][:size]
        drivers = (["attack.py","pace.py","starter.cpp","reserve.py"]*2)[:size]
        return names, drivers, [PRESETS[i%3] for i in range(size)]
    # 大车阵对照固定车型与车手轮换。 Keep the same spec and driver rotation in large-grid comparisons.
    pool = ("attack","vector","pace","reserve","cruise")
    roster = [pool[i%len(pool)] for i in range(size)]
    return ([f"{name}-{i+1}" for i,name in enumerate(roster)],
            [name+".py" for name in roster], [PRESETS[0]]*size)


def run_circuit(track, *, mode, designs, commands, names, path):
    game = partial(GrandPrix,mode=mode,designs=designs)
    record = "actions" if len(names)>GRID else True
    result,replay = core.run_match(game,commands,names,IDS.index(track),record=record)
    ticks = verify(replay)
    target = path/(track+".json.gz")
    with gzip.open(target,"xt",encoding="utf-8",compresslevel=2) as f:
        json.dump(replay,f,separators=(",",":"))
    bots = result["bots"]
    cars = result["stats"]["cars"]
    row = dict(mode=mode,track=track,ticks=ticks,wall_ms=result["wall_ms"],
               cpu_ms=[b["total_cpu_ms"] for b in bots],faults=[len(b["faults"]) for b in bots],
               retired=[b["dead"] for b in bots],wall_stop=result["match_wall_exceeded"],
               classified=[c["classified"] for c in cars],stops=[c["stops"] for c in cars],
               completed=[c["completed"] for c in cars],finish=[c["finish"] for c in cars],
               penalty_s=[c["penalty_s"] for c in cars],adjusted_time=[c["adjusted_time"] for c in cars],
               order=[names[i] for i in sorted(range(len(names)),key=lambda i:-result["score"][i])],
               bytes=target.stat().st_size)
    return row


def run(folder, modes, tracks, size=4, *, showcase=False, workers=1):
    folder.mkdir(parents=True,exist_ok=False)
    names, drivers, designs = showcase_grid() if showcase else probe_grid(size)
    commands = [core.command_for(ROOT/"drivers"/d,folder/"build") for d in drivers]
    report = []
    for mode in modes:
        path = folder/mode/"回放"
        path.mkdir(parents=True)
        race = partial(run_circuit,mode=mode,designs=designs,commands=commands,names=names,path=path)
        # 仅传回汇总，回放由各进程直接落盘。 Return summaries, never pickle full replays.
        with (ProcessPoolExecutor(max_workers=workers) if workers>1 else nullcontext()) as pool:
            for row in (pool.map if pool else map)(race,tracks):
                report.append(row)
                print(json.dumps(row),flush=True)
    (folder/"report.json").write_text(json.dumps(report,indent=2),"utf-8")
    if any(r["wall_stop"] or any(r["retired"]) or any(r["faults"]) for r in report):
        raise SystemExit(2)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("--mode",choices=["short","gp","both"],default="short")
    p.add_argument("--track",choices=IDS)
    p.add_argument("--cars",choices=range(2,LADDER_GRID+1),type=int,default=4)
    a = p.parse_args()
    run(a.folder,["short","gp"] if a.mode=="both" else [a.mode],[a.track] if a.track else IDS,a.cars)
