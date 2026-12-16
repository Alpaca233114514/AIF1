"""Replay a local race from recorded actions, without launching player code."""
import gzip
import json
import sys
from pathlib import Path

from game import Game, PLAY_TRACKS, SPORTING_VERSIONS, SUSPENSION_VERSIONS
from grand_prix import GrandPrix
from race_control import SPRINT, CONSTRUCTOR


def verify(doc, expand=False):
    h = doc["header"]
    if "names" in doc["result"] and doc["result"]["names"] != doc["names"]:
        raise ValueError("driver order differs from result")
    if not doc["frames"]:
        raise ValueError("missing starting state")
    args = len(doc["names"]), PLAY_TRACKS.index(h["track"]), h.get("designs")
    physics = h.get("physics")
    humans = doc.get("human_seats",0)
    if type(humans)!=int or not 0<=humans<=min(2,len(doc["names"])) or (humans and physics not in SUSPENSION_VERSIONS):
        raise ValueError("invalid human seats")
    recovery = physics in ("grip-2","grip-3",*SPORTING_VERSIONS)
    if "qualifying" in h:
        from qualifying import Qualifying
        q = h["qualifying"]
        g = Qualifying(*args,track=h["track"],stage=q["stage"],fallback=q["fallback"],physics=physics)
    elif "mode" in h:
        g = GrandPrix(*args,track=h["track"],carry=h.get("carry"),mode=h["mode"],recovery=recovery,physics=physics,
                      penalties="-gp-3" not in h["rules"],experimental_limits=h.get("experimental_limits",False),
                      legacy_guidance=h.get("pit_lane",{}).get("geometry",{}).get("version")=="corridor-1",
                      legacy_pits=h.get("pit_lane",{}).get("geometry",{}).get("version")=="corridor-2",
                      classic="-gp-2" in h["rules"],legacy_six=h["mode"]=="short" and h["laps"]==6)
    else:
        g = Game(*args,track=h["track"],legacy=h.get("rules") == "constructor-1", carry=h.get("carry"),recovery=recovery,physics=physics,
                 classic=h.get("rules") not in ("constructor-4","sprint-5",CONSTRUCTOR,SPRINT),
                 penalties=h.get("rules") in (CONSTRUCTOR,SPRINT),
                 ghost=h.get("rules") in ("sprint-3", "constructor-2"))
    if "telemetry" not in h and physics not in ("grip-3",*SPORTING_VERSIONS):
        g.record_telemetry = False
    if g.sporting and g.control and "stewarding" not in h:
        g.control.legacy_contact_flags=True
    if g.header() != h or g.frame() != doc["frames"][0]:
        raise ValueError("wrong rules or starting state")
    snapshots = iter(doc["frames"])
    start = next(snapshots)
    stride = doc.get("stride",1)
    if g.multi and not expand:
        g.sample_stride = stride
    if type(stride) is not int or stride not in (0,1,10) or (not g.multi and "actions" in doc):
        raise ValueError("invalid replay mode")
    if stride!=1 and "actions" not in doc:
        raise ValueError("missing replay actions")
    rows = doc["actions"] if "actions" in doc else (f["actions"] for f in doc["frames"][1:])
    output = [start]
    retirements = {}
    if g.current_physics:
        for seat,bot in enumerate(doc["result"].get("bots",[]),humans):
            if bot.get("dead") and bot.get("faults"):
                retirements.setdefault(bot["faults"][-1][0],[]).append(seat)
    for turn, actions in enumerate(rows, 1):
        if g.done or not isinstance(actions, list) or len(actions) != len(g.cars):
            raise ValueError(f"invalid turn {turn}")
        orders = {}
        for i, a in enumerate(actions):
            if not isinstance(a, dict) or a.keys() - {"v", "left", "boost", "pit","pedal","q"}:
                raise ValueError(f"invalid action at {turn}")
            if a:
                if "v" not in a or "left" not in a:
                    raise ValueError(f"incomplete action at {turn}")
                extra = f' {a["pit"]}' if "pit" in a else ""
                if "q" in a:
                    if "qualifying" not in h or "pit" not in a:
                        raise ValueError(f"unexpected qualifying intent at {turn}")
                    extra += f' {a["q"]}'
                orders[i] = g.decode(i, f'{a["v"]} {a["left"]} {a.get("boost", 0)}'+extra)
                if i<humans or "pedal" in a:
                    pedal = a.get("pedal")
                    if i>=humans or type(pedal) not in (int,float) or not -1<=pedal<=1:
                        raise ValueError(f"invalid pedal at {turn}")
                    orders[i]["pedal"] = pedal
        for seat in retirements.get(turn-1,()):
            g.retire(seat)
        actual = g.step(orders)
        if expand:
            output.append(actual)
        if not g.done and (not stride or turn%stride):
            continue
        frame = next(snapshots,None)
        if not frame or frame["actions"]!=actions:
            raise ValueError(f"missing or altered snapshot at {turn}")
        if expand and "faults" in frame:
            actual["faults"] = frame["faults"]
        if (actual["cars"] != frame["cars"] or actual.get("control") != frame.get("control")
                or actual.get("telemetry") != frame.get("telemetry") or frame["turn"] != turn):
            raise ValueError(f"state mismatch at {turn}")
    if next(snapshots,None) is not None:
        raise ValueError("extra snapshot")
    result = doc["result"]
    if result.get("match_wall_exceeded"):
        limit = result.get("limits", {}).get("match_wall_ms")
        if g.done or not limit or result.get("wall_ms", 0) < limit:
            raise ValueError("invalid wall deadline")
    elif not g.done:
        raise ValueError("incomplete race")
    if any(result.get(k) != v for k,v in g.result().items()):
        raise ValueError("incomplete or mismatched result")
    if expand:
        doc.update(frames=output,stride=1)
        doc.pop("actions",None)
    return g.turn


if __name__ == "__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--expand":
        with gzip.open(sys.argv[2],"rt",encoding="utf-8") as f:
            replay = json.load(f)
        verify(replay,expand=True)
        with gzip.open(sys.argv[3],"xt",encoding="utf-8",compresslevel=2) as f:
            json.dump(replay,f,separators=(",",":"))
        sys.exit()
    if len(sys.argv) < 2:
        raise SystemExit("python tracks/verify.py REPLAY_OR_FOLDER [...]")
    count = turns = 0
    for path in map(Path, sys.argv[1:]):
        for file in sorted(path.glob("*.json.gz")) if path.is_dir() else [path]:
            with (gzip.open if file.suffix == ".gz" else open)(file, "rt", encoding="utf-8") as stream:
                turns += verify(json.load(stream))
                count += 1
    if not count:
        raise SystemExit("no replays")
    print(f"{count} races, {turns} ticks reproduced")
