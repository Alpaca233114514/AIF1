"""Export public Arena data and an optional offline AIF1 preview from local CLI output."""

import argparse
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CAR = ("team version car grid place status qualifying finish adjusted_time penalty_s "
       "completed classified lap_start stops best_lap peak_kmh flag retired").split()
ENTRY = "team version rank rating provisional races opponents tracks bootstrap_95".split()
POSE = "left v lateral_v travel ax ay yaw steer heave pitch roll straight lane ghost flag finish".split()


def select(obj, keys):
    return {key: obj[key] for key in keys if key in obj}


def read(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def playback(folder, event, layouts):
    # 只读指定目录内的比赛文件。 Never follow ledger paths outside the supplied directory.
    filename = str(event["file"]).replace("\\", "/").split("/")[-1]
    path = (folder / filename).resolve()
    if path.parent != folder.resolve() or not filename.endswith(".json.gz"):
        raise ValueError("无效的回放文件名")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        replay = json.load(stream)
    names = [c["team"] for c in sorted(event["cars"], key=lambda c: c["grid"] or 999) if c["grid"]]
    return project(replay, event["track"], names, layouts)


def project(replay, track, names, layouts):
    header = replay["header"]
    if (header["format"] != "AIF1/1" or header["track"] != track or names != replay["names"]
            or track not in read(ROOT / "circuits.json")):
        raise ValueError("赛道或发车名单与回放不符，轨迹仅支持天梯目录内的赛道")
    if replay.get("stride") == 0:
        from verify import verify
        verify(replay, expand=True)
    if track not in layouts:
        geometry = read(ROOT / (track + ".json"))
        samples = geometry["samples"]
        points = [samples[i * len(samples) // 360] for i in range(360)]
        layouts[track] = dict(id=track, length=geometry["length"], path=[[round(p[1], 1), round(p[3], 1)] for p in points])
    # 保留原始帧间隔和累计里程，支持逐步复盘。 Keep frame timing and unwrapped distances.
    frames = []
    pose_keys = [key for key in POSE if any(key in c for c in replay["frames"][0]["cars"])]
    poses = []
    moments = []
    previous = None
    leader = None
    for frame in replay["frames"]:
        t = round(frame["turn"] * header["dt"], 3)
        cars = frame["cars"]
        frames.append([t, *(round(c["s"], 2) for c in cars)])
        poses.append([[round(v, 5) if isinstance(v, float) else v
                       for v in (car.get(k) for k in pose_keys)] for car in cars])
        first = max(range(len(cars)), key=lambda i: cars[i]["s"])
        if previous is not None:
            if first != leader and previous[leader].get("finish") is None:
                moments.append(dict(time=t, label=names[first] + " · 取得领先"))
            for name, car, last in zip(names, cars, previous):
                if car.get("stops", 0) > last.get("stops", 0):
                    moments.append(dict(time=t, label=name + " · 进站换胎"))
                if car.get("flag") in ("BLACK", "RETIRED") and car.get("flag") != last.get("flag"):
                    moments.append(dict(time=t, label=name + " · 退赛"))
        previous, leader = cars, first
    result = replay.get("result", {})
    timings = []
    for bot in result.get("bots", []):
        if isinstance(bot, dict):
            row = select(bot, ["avg_ms", "p99_ms", "max_ms"])
            row["faults_count"] = len(bot.get("faults", []))
            timings.append(row)
    output = dict(names=names, frames=frames, dt=header["dt"], moments=moments,
                  track=track, poses=poses, poseKeys=pose_keys, physics=header.get("physics"),
                  timings=timings, seed=result.get("seed"))
    if header.get("pit_lane"):
        output["pitLane"] = select(header["pit_lane"], ["entry", "exit", "side", "boxes"])
    if header.get("designs") and header.get("physics") in {f"grip-{i}" for i in range(5, 12)}:
        output["designs"] = [dict(suspension=select(d["suspension"], ["ride_height"]),
                                  front_wing=select(d["front_wing"], ["angle", "chord", "width"]),
                                  rear_wing=select(d["rear_wing"], ["angle", "chord", "width"]))
                             if d and all(d.get(k) for k in ("suspension","front_wing","rear_wing"))
                             else None for d in header["designs"]]
    return output


def export(board, history, result=None, replays=None, featured=None):
    public = select(board, ["races", "rules", "updated", "poles", "peak_kmh"])
    public["standings"] = [select(row, ENTRY) for row in board["standings"]]
    if "reliability" in board:
        public["reliability"] = [select(row, ["team", "rate"]) for row in board["reliability"]]
    data = dict(board=public, events=[])
    for event in history["events"]:
        race = select(event, ["id", "track", "laps", "distance", "time"])
        race["cars"] = [select(c, CAR) for c in event["cars"]]
        if replays:
            race["playback"] = playback(replays, event, data.setdefault("layouts", {}))
        data["events"].append(race)
    if featured:
        with gzip.open(featured, "rt", encoding="utf-8") as stream:
            doc = json.load(stream)
        recorded = dict(doc["result"], names=doc["names"])
        if result and any(result[k] != recorded[k] for k in ("score", "names", "stats")):
            raise ValueError("节目赛果与精选回放不匹配")
        result = recorded
        data["featured"] = project(doc, result["stats"]["track"], result["names"], data.setdefault("layouts", {}))
    if replays or featured:
        data["layoutLicense"] = "https://github.com/bacinger/f1-circuits\n" + (ROOT / "source/LICENSE.md").read_text("utf-8")
    if result:
        stats = select(result["stats"], ["track", "winner_laps"])
        stats["cars"] = [select(c, CAR) for c in result["stats"]["cars"]]
        data["result"] = dict(names=result["names"], score=result["score"], stats=stats)
    return data


def preview(data):
    from arena_assets import offline
    js = (ROOT / "aif1-arena.js").read_text("utf-8").replace("</script>", r"<\/script>")
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AIF1 · 赛事与排位</title>
<style>
:root{color-scheme:light dark}
:root[data-theme=dark]{color-scheme:dark}
:root[data-theme=light]{color-scheme:light}
body{margin:0;background:light-dark(#faf8f3,#171613);color:light-dark(#242621,#ece9e1);
 --mw-font:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
 --mw-brand:light-dark(#df6636,#e8754a);font:16px/1.6 var(--mw-font)}
</style>
<body class="mw-page rk-page">
<aif1-arena view="rank" router="aif1" shell="meow"></aif1-arena>
<script>
const panel=document.querySelector('aif1-arena')
panel.data=""" + encoded + """
window.addEventListener('hashchange',()=>window.scrollTo(0,0))
</script>""" + offline() + "<script>" + js + "</script></body></html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--result", type=Path)
    parser.add_argument("--featured", type=Path, help="episode replay in AIF1 .json.gz format")
    parser.add_argument("--replays", type=Path, help="directory of ladder .json.gz files")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--preview", type=Path)
    args = parser.parse_args()
    for path in [args.out, args.preview]:
        if path and path.exists():
            parser.error(f"文件已存在，请另选输出路径 {path}")
    board = read(args.board)
    data = export(board.get("board", board), read(args.history),
                  read(args.result) if args.result else None, args.replays, args.featured)
    content = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    with args.out.open("x", encoding="utf-8") as out:
        out.write(content)
    if args.preview:
        with args.preview.open("x", encoding="utf-8") as out:
            out.write(preview(data))


if __name__ == "__main__":
    main()
