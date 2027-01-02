"""Build a standalone qualifying viewer from verified, presentation-only samples."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent


def project(event, trace):
    if event["id"] != trace["id"] or event["track"] != trace["track"]:
        raise ValueError("race mismatch")
    if trace["track"] not in json.loads((HERE/"circuits.json").read_bytes()):
        raise ValueError("unsupported circuit")
    track = json.loads((HERE/(trace["track"]+".json")).read_bytes())
    grid = {c["grid"]:c for c in event["cars"]}
    seats = trace["grid"]
    n = len(seats)
    if n != 12 or sorted(seats) != list(range(1, n+1)) or len(grid) != n:
        raise ValueError("bad grid")
    names = [grid[i]["team"] for i in seats]
    if len(trace["laps"]) != n or len(trace["release"]) != n:
        raise ValueError("incomplete timing")
    for i, laps in enumerate(trace["laps"]):
        best = min((t for _,_,t,deleted in laps if not deleted),default=0)
        if best != round((grid[seats[i]]["qualifying"] or 0)*1000):
            raise ValueError("public qualifying time mismatch")
    last = 0
    for turn, cars in trace["frames"]:
        last_sample = turn==trace["frames"][-1][0]
        if turn-last != (1 if last<=1 else 2) and not (last_sample and last>0 and turn==last+1):
            raise ValueError("bad frame spacing")
        if len(cars) != n or sorted(c[4] for c in cars) != list(range(1,n+1)):
            raise ValueError("incomplete sample")
        for i, (_,_,_,_,_,_,mask,green) in enumerate(cars):
            if green & ~mask or mask >> n or mask & (1<<i):
                raise ValueError("bad pair mask")
            for j in range(n):
                if bool(mask & (1<<j)) != bool(cars[j][6] & (1<<i)):
                    raise ValueError("asymmetric pair mask")
                if bool(green & (1<<j)) != bool(cars[j][7] & (1<<i)):
                    raise ValueError("asymmetric pass mask")
        last = turn
    if not last or trace["dt"] != .1:
        raise ValueError("bad sampling clock")
    date = datetime.fromisoformat(event["time"]).astimezone(timezone(timedelta(hours=8)))
    data = {k:trace[k] for k in ("id","grid","frames","blue","release","pairs","laps")}
    data.update(names=names,title=track["cn"],code=track["id"].upper(),
                date=date.strftime("%m/%d %H:%M"), length=track["length"], sectors=track["sectors"],
                path=[[r[1],r[3],r[4],r[6]] for r in track["samples"]])
    return data


def build(events, traces):
    races = {e["id"]:e for e in events}
    data = [project(races[t["id"]], t) for t in traces]
    if not data:
        raise ValueError("missing qualifying sessions")
    # Names can contain HTML delimiters. The browser uses only textContent for dynamic labels.
    raw = json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<",r"\u003c")
    arena = (HERE/"aif1-arena.js").read_text(encoding="utf8")
    motion = (HERE/"motion.js").read_text(encoding="utf8")
    # Inline the pure player code so file:// playback needs no module server.
    clock = arena[arena.index("  function replayClock("):arena.index("  // End shared replay functions")]
    pose = motion[motion.index("function arc("):motion.index("// Release the articulated surfaces")]
    player = clock + pose.replace("export function motion(", "function motion(")
    template = (HERE/"qualifying_view.html").read_text(encoding="utf8")
    return template.replace("__PLAYER__", player).replace("__RACES__", raw)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("season",type=Path)
    cli.add_argument("traces",nargs="+",type=Path)
    cli.add_argument("-o",type=Path,required=True)
    args = cli.parse_args()
    html = build(json.loads(args.season.read_bytes())["events"],[json.loads(t.read_bytes()) for t in args.traces])
    with args.o.open("x",encoding="utf8") as f:
        f.write(html)
