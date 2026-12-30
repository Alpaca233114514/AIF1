"""Export public Arena data and an optional offline AIF1 preview from local CLI output."""

import argparse
import base64
from functools import lru_cache
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CAR = ("team version car grid place status qualifying finish adjusted_time penalty_s finish_adjustment_s "
       "completed classified lap_start stops best_lap peak_kmh flag retired strikes reason").split()
ENTRY = "team version rank rating provisional races opponents tracks bootstrap_95".split()
POSE = ("left v lateral_v travel ax ay yaw steer heave pitch roll straight lane ghost flag finish reason "
        "lap completed lap_start best_lap last_lap compound age stops penalty_s finish_adjustment_s pending_penalties race_flag blue_for "
        "vsc_delta energy_kj deployment_kw regen_kw attack_ticks overtake aero_front aero_rear gear rpm shift_ms").split()
RIGID_POSE = ("yaw_rate vertical_v wheel_speed wheel_angle wheel_z wheel_steer camber wheel_dx wheel_dy "
              "part_damage fragments release_turn").split()
TREAD = ("graining", "blistering", "flat_spot", "wheel_water")
RULINGS = dict(wheel_loss="车轮脱落退赛",rollover="翻覆退赛",
               weaving="反复变线封堵",second_block="二次防守封线",braking_move="减速后封线",
               unsafe_block="危险横切",unsafe_merge="并排切线碰撞",no_space="未留一车宽",
               blue_flag="蓝旗未让行",no_return="未按时还位",collision_loss="碰撞致损",repeat_contact="重复撞击",
               pit_line="分隔线越线", unsafe_pit_crossing="危险横切", unserved_penalty="逾期未服罚", rear_end="追尾", yellow_pass="黄旗下超车", vsc_pass="VSC 下超车", vsc_delta="VSC 用时不足",
               yellow_speed="黄旗未减速", pit_speed="维修区超速", track_limits="超出赛道界限",
               tyre_rule="未使用两种配方", stopped="停车退赛", contact="车辆接触", wall="碰撞护栏")


@lru_cache(maxsize=8)
def racing_line(track):
    from guide import guide
    return guide(track)


def pack_playback(replay):
    # 每场独立压缩，榜单只处理元数据。 Decode just the selected race in the player.
    meta = replay.copy()
    rows = {key: meta.pop(key) for key in ("frames", "poses", "telemetry", "flags") if key in meta}
    if "rain" in meta.get("surface",{}):
        # The public index stays constant-size even for a 75,000-step GP.
        rows["surface"] = meta["surface"]
        meta["surface"] = select(meta["surface"], ["version","weather"])
    meta["duration"] = rows["frames"][-1][0]
    raw = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
    meta["packed"] = base64.b64encode(gzip.compress(raw, compresslevel=2, mtime=0)).decode("ascii")
    return meta


def telemetry(car, trace):
    tyres = car.get("tyres") or {}
    def values(key, scale):
        return [round(x * scale) for x in tyres.get(key, [])]
    return [trace.get("throttle"), trace.get("brake"), trace.get("brake_n"),
            [round(x) for x in car.get("wheel_load", [])], values("life", 100), values("temperature", 1),
            [r for r in trace.get("reasons", []) if r in RULINGS or r in ("slip", "traction_recovery", "pit_brake")],
            bool(trace.get("kerb")), trace.get("drag_n"), trace.get("draft"), trace.get("relief"), trace.get("motor_kw")]


def select(obj, keys):
    return {key: obj[key] for key in keys if key in obj}


def wheel_bytes(values, *, preserve_onset=False):
    """Pack FL, FR, RL, RR in one unsigned integer, least significant wheel first."""
    if not values or len(values) != 4:
        return None
    if values == [0, 0, 0, 0]:
        return 0
    # The first positive flat spot fixes the angular reference even when the
    # initial loss (e.g. 0.00016) is smaller than half a quantization step.
    packed = 0
    for j, value in enumerate(values):
        if not isinstance(value, (int, float)):
            return None
        byte = round(min(1., max(0., value)) * 255)
        if preserve_onset and value > 0 and not byte:
            byte = 1
        packed |= byte << (8 * j)
    return packed


def read(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def race_records(replay, event, leaders):
    header = replay["header"]
    if event.get("distance") not in ("short", "gp") or not header.get("physics") or not header.get("rules"):
        return
    key = (event["track"], header["physics"], header["rules"], event["distance"])
    cars = {c["team"]: c for c in event["cars"]}
    penalties = replay["result"]["stats"].get("penalties", [])
    candidates, finishes = [], []
    laps = header.get("laps")
    for seat, name in enumerate(replay["names"]):
        car = cars[name]
        if car.get("status") != "OK" or not car.get("classified"):
            continue
        if laps and car.get("completed") == laps and car.get("finish") is not None:
            from race_control import adjusted_time
            elapsed = adjusted_time(car)
            if elapsed and elapsed > 0:
                finishes.append((elapsed, car["lap_start"], seat))
        # 罚时和过线统一到微秒。 Match the precision of official crossings at lap boundaries.
        penalties_at = [round(p["turn"] * header["dt"], 6) for p in penalties if p["seat"] == seat]
        lap, start, limits = 0, 0, 0
        for frame in replay["frames"]:
            c = frame["cars"][seat]
            if c.get("completed", 0) <= lap:
                continue
            # 使用裁判原始过线时间，避免轨迹舍入。 Keep microseconds before pose compression.
            end, elapsed = c.get("lap_start"), c.get("last_lap")
            count = c.get("limits_count", 0)
            if (c["completed"] == lap + 1 and elapsed and elapsed > 0 and end is not None
                    and round(end - start, 6) == elapsed and count == limits
                    and not any(start < t <= end for t in penalties_at)):
                candidates.append((end, elapsed, seat, lap + 1, start))
            if end is None:
                break
            lap, start, limits = c["completed"], end, count
    def offer(kind, end, elapsed, seat, lap, start):
        category = (*key, kind, laps if kind == "race" else None)
        prior = leaders.get(category)
        if prior and elapsed >= prior["elapsed"]:
            return
        record = dict(kind=kind, seat=seat, lap=lap, start=start, time=end, elapsed=elapsed, current=True)
        if prior:
            prior["current"] = False
            record["gain"] = round(prior["elapsed"] - elapsed, 6)
        event.setdefault("records", []).append(record)
        leaders[category] = record

    for candidate in sorted(candidates):
        offer("lap", *candidate)
    if finishes:
        elapsed, end, seat = min(finishes)
        offer("race", end, elapsed, seat, laps, 0)


def playback(folder, event, layouts, race=None, leaders=None):
    # 只读指定目录内的比赛文件。 Never follow ledger paths outside the supplied directory.
    filename = str(event["file"]).replace("\\", "/").split("/")[-1]
    path = (folder / filename).resolve()
    if path.parent != folder.resolve() or not filename.endswith(".json.gz"):
        raise ValueError("无效的回放文件名")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        replay = json.load(stream)
    names = [c["team"] for c in sorted(event["cars"], key=lambda c: c["grid"] or 999) if c["grid"]]
    output = project(replay, event["track"], names, layouts)
    if leaders is not None:
        race_records(replay, race, leaders)
    return output


def live_leader(cars):
    eligible = (i for i, car in enumerate(cars) if car.get("flag") not in ("BLACK", "RETIRED"))
    return max(eligible, key=lambda i: cars[i]["s"], default=None)


def project(replay, track, names, layouts):
    header = replay["header"]
    if (header["format"] != "AIF1/1" or header["track"] != track or names != replay["names"]
            or track not in read(ROOT / "circuits.json")):
        raise ValueError("赛道或发车名单与回放不符，轨迹仅支持天梯目录内的赛道")
    if replay.get("stride", 1) != 1:
        from verify import verify
        verify(replay, expand=True)
    if track not in layouts:
        geometry = read(ROOT / (track + ".json"))
        samples = geometry["samples"]
        points = [samples[i * len(samples) // 360] for i in range(360)]
        layouts[track] = dict(id=track, length=geometry["length"], sectors=geometry["sectors"], guide=racing_line(track),
                              path=[[round(p[1], 1), round(p[3], 1)] for p in points])
    # 保留原始帧间隔和累计里程，支持逐步复盘。 Keep frame timing and unwrapped distances.
    frames = []
    # 幽灵标记只在进站、冲线或退赛后出现。 Late fields can be absent on the starting grid.
    available = set()
    for frame in replay["frames"]:
        for car in frame["cars"]:
            available.update(car)
    pose_keys = [key for key in POSE if key in available]
    if header.get("physics")=="grip-20":
        pose_keys.extend(key for key in RIGID_POSE if key in available)
    if header.get("pit_lane",{}).get("geometry",{}).get("ribbon"):
        pose_keys.append("pit_phase")
    if "pit" in available:
        pose_keys.extend(("pit_request", "pit_wait", "pit_serving", "pit_denial"))
    poses = []
    moments, flags, traces = [], [], []
    last_flag = "GREEN"
    has_trace = any(frame.get("telemetry") for frame in replay["frames"])
    # Old players ignore extra pose columns. Reuse life percentages in
    # telemetry[4] when present instead of storing four duplicate floats.
    tread = [k for k in TREAD if k in available] if header.get("physics") == "grip-20" else []
    if not has_trace and "tyres" in available:
        tread.append("life")
    previous = None
    leader = None
    returns = {}
    for frame in replay["frames"]:
        if frame.get("control",{}).get("give_back"):
            returns[len(frames)] = frame["control"]["give_back"]
        t = round(frame["turn"] * header["dt"], 3)
        cars = frame["cars"]
        flag = frame.get("control", {}).get("flag", "GREEN")
        flags.append(flag)
        if flag != last_flag:
            label = {"GREEN":"绿旗 · 恢复比赛", "YELLOW":"局部黄旗", "DOUBLE_YELLOW":"双黄旗",
                     "VSC":"虚拟安全车", "VSC_ENDING":"VSC 即将结束"}.get(flag, flag)
            moments.append(dict(time=t, label=label, kind="control"))
            last_flag = flag
        if has_trace:
            row = frame.get("telemetry") or []
            traces.append([telemetry(c, (row[i] if i < len(row) else None) or {}) for i, c in enumerate(cars)])
        frames.append([t, *(round(c["s"], 2) for c in cars)])
        row = []
        for car in cars:
            values = [round(v, 5) if isinstance(v, float) else v
                      for v in (car.get("pit",{}).get(k[4:]) if k.startswith("pit_") else car.get(k) for k in pose_keys)]
            for k in tread:
                wheels = (car.get("tyres") or {}).get("life") if k == "life" else car.get(k)
                values.append(wheel_bytes(wheels, preserve_onset=k == "flat_spot"))
            row.append(values)
        poses.append(row)
        first = live_leader(cars)
        if previous is not None:
            if (first is not None and leader is not None and first != leader
                    and previous[leader].get("finish") is None):
                moments.append(dict(time=t, label=names[first] + " · 取得领先", seat=first))
            for i, (name, car, last) in enumerate(zip(names, cars, previous)):
                if car.get("stops", 0) > last.get("stops", 0):
                    moments.append(dict(time=t, label=name + " · 进站换胎", seat=i))
                if car.get("penalty_s", 0) < last.get("penalty_s", 0):
                    moments.append(dict(time=t, label=name + " · 已执行罚时", seat=i, kind="control"))
                if car.get("flag") in ("BLACK", "RETIRED") and car.get("flag") != last.get("flag"):
                    if car.get("reason") == "slow_driving":
                        continue
                    label = "黑旗" if car["flag"] == "BLACK" else "退赛"
                    if car.get("reason") == "race_time_limit":
                        label = "比赛时间到 · 未完赛"
                    moments.append(dict(time=t, label=name + " · " + label,
                                        seat=i, kind="control"))
        previous, leader = cars, first
    result = replay.get("result", {})
    stats = result.get("stats", {})
    reviews = stats.get("reviews", [])
    penalties = {(r["turn"],r["seat"],r["reason"]):r for r in reviews if r["decision"]=="penalty"}
    for r in reviews:
        if r["decision"]=="penalty":
            continue
        seat = r["seat"]
        who = names[seat]
        if "other" in r:
            who += " / " + names[r["other"]]
        verdict = {"wall":"碰撞护栏 · 不处罚", "stopped":"停车占道", "sideways":"横车占道"}.get(
            r["reason"], "比赛接触 · 不处罚")
        verdict = {"investigation":"碰撞调查中","give_back":"责令还位","returned":"已还位",
                   "cancelled":"还位指令解除","disqualified":"重复撞击 · 黑旗"}.get(r["decision"],verdict)
        if r["reason"] == "blue_flag":
            verdict = "蓝旗让行警告"
        if r["reason"] == "slow_driving":
            verdict = "持续慢驶 · " + ("黑旗" if r["decision"]=="disqualified" else "黑白旗警告")
        moments.append(dict(time=round(r["turn"] * header["dt"], 3), label=who+" · "+verdict,
                            seat=seat, kind="review"))
    for event in stats.get("pit_events",[]):
        title = {"APPROACH":"进站申请","DENIED":"拒绝进站","CLEARED":"获准进站","SERVING":"开始服罚",
                 "SERVED":"服罚完成","HOLD":"等待放行","EXIT_LANE":"交还驾驶","MERGING":"汇入"}.get(event["event"])
        if title:
            seat = event["seat"]
            moments.append(dict(time=round(event["turn"]*header["dt"],3),seat=seat,kind="control",
                                label=names[seat]+" · "+title))
    for p in stats.get("penalties", []):
        seat = p["seat"]
        r = penalties.get((p["turn"],seat,p["reason"]))
        reason = RULINGS.get(p["reason"], "违规")
        if r:
            reason += " " + names[r["other"]]
            if r.get("intent")=="suspected":
                reason += " · 疑似主动撞击"
        cost = f'+{p["seconds"]}s' if p["seconds"] else ("DT" if p.get("type")=="DRIVE_THROUGH" else "SG")
        label = f'{names[seat]} · {reason} {cost}'
        moments.append(dict(time=round(p["turn"] * header["dt"], 3), label=label, seat=seat, kind="penalty"))
    moments.sort(key=lambda m: m["time"])
    timings = []
    for bot in result.get("bots", []):
        if isinstance(bot, dict):
            row = select(bot, ["avg_ms", "p99_ms", "max_ms"])
            row["faults_count"] = len(bot.get("faults", []))
            timings.append(row)
    pose_keys.extend(k+"_u8" for k in tread)
    output = dict(names=names, frames=frames, dt=header["dt"], moments=moments,
                  track=track, poses=poses, poseKeys=pose_keys, physics=header.get("physics"),
                  timings=timings, seed=result.get("seed"), flags=flags, laps=header.get("laps", 1),
                  rules=header.get("rules"), score=result.get("score"))
    if "surface" in header:
        output["surface"] = select(header["surface"],["version","weather"])
        if header["surface"].get("version")=="surface-3":
            output["surface"]["rain"] = [bool(f["surface"]["raining"]) for f in replay["frames"]]
    if returns:
        output["giveBack"]=returns
    if has_trace:
        output["telemetry"] = traces
    if header.get("pit_lane"):
        output["pitLane"] = select(header["pit_lane"], ["entry", "exit", "side", "boxes", "geometry", "limit"])
    if header.get("designs") and header.get("physics") in {f"grip-{i}" for i in range(5, 19)}:
        from constructor import FIELDS
        output["designs"] = [
            dict(select(d, ["car_name"]), **{part: select(d.get(part, {}), keys) for part, keys in FIELDS.items()})
            if d and all(d.get(k) for k in ("suspension", "front_wing", "rear_wing")) else None
            for d in header["designs"]]
    return output


def export(board, history, result=None, replays=None, featured=None, packed=False):
    public = select(board, ["races", "rules", "updated", "poles", "peak_kmh"])
    public["standings"] = [select(row, ENTRY) for row in board["standings"]]
    for entry,source in zip(public["standings"],board["standings"]):
        if "discipline" in source:
            state = source["discipline"]
            entry["discipline"] = select(state, ("suspended triggers window races violations collisions "
                                                  "violation_limit collision_limit count_unit notice").split())
            entry["discipline"]["incidents"] = [
                select(item, "race track version turn seconds reason collision".split()) for item in state["incidents"]]
    if "reliability" in board:
        public["reliability"] = [select(row, ["team", "rate"]) for row in board["reliability"]]
    data = dict(board=public, events=[])
    leaders = {} if board.get("races") == len(history["events"]) else None
    for event in history["events"]:
        race = select(event, ["id", "track", "laps", "distance", "time"])
        race["cars"] = [select(c, CAR) for c in event["cars"]]
        if replays:
            race["playback"] = playback(replays, event, data.setdefault("layouts", {}), race, leaders)
            if packed:
                race["playback"] = pack_playback(race["playback"])
        data["events"].append(race)
    if featured:
        with gzip.open(featured, "rt", encoding="utf-8") as stream:
            doc = json.load(stream)
        recorded = dict(doc["result"], names=doc["names"])
        if result and any(result[k] != recorded[k] for k in ("score", "names", "stats")):
            raise ValueError("节目赛果与精选回放不匹配")
        result = recorded
        data["featured"] = project(doc, result["stats"]["track"], result["names"], data.setdefault("layouts", {}))
        if packed:
            data["featured"] = pack_playback(data["featured"])
    if replays or featured:
        data["layoutLicense"] = "https://github.com/bacinger/f1-circuits\n" + (ROOT / "source/LICENSE.md").read_text("utf-8")
    if result:
        stats = select(result["stats"], ["track", "winner_laps"])
        stats["cars"] = [select(c, CAR) for c in result["stats"]["cars"]]
        data["result"] = dict(names=result["names"], score=result["score"], stats=stats)
    return data


def preview(data, art=None):
    from arena_assets import offline
    js = (ROOT / "aif1-arena.js").read_text("utf-8").replace("</script>", r"<\/script>")
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AIF1 · 赛事与排位</title><link rel="icon" href="data:,">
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
</script>""" + offline(art) + "<script>" + js + "</script></body></html>"


def website(data, folder, art=None):
    """Keep bulky frame streams out of the initial ranking request."""
    folder.mkdir(exist_ok=False, parents=True)
    write_frontend(folder, art)
    (folder / "LICENSE.txt").write_bytes((ROOT.parent / "LICENSE").read_bytes())
    manifest = dict(data, events=[dict(e) for e in data["events"]])
    for n, entry in enumerate([*manifest["events"], manifest]):
        key = "featured" if entry is manifest else "playback"
        replay = entry.get(key)
        if not replay:
            continue
        info = replay.copy() if "packed" in replay else pack_playback(replay)
        info["archive"] = f"race-{n + 1}.gz"
        (folder / info["archive"]).write_bytes(base64.b64decode(info.pop("packed")))
        entry[key] = info
    (folder / "season.json").write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":"),
                                                   allow_nan=False), "utf8")


def write_frontend(folder, art=None):
    from arena_assets import build
    build(folder / "aif1-3d", art)
    (folder / "aif1-arena.js").write_bytes((ROOT / "aif1-arena.js").read_bytes())
    (folder / "index.html").write_text("""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>AIF1 · 赛事与排位</title><link rel="icon" href="data:,">
<style>:root{color-scheme:light dark}body{margin:0;background:light-dark(#faf8f3,#171613)}</style>
<body><script src="./aif1-arena.js" data-view="rank" data-shell="meow" data-router="aif1"
 data-src="./season.json"></script></body></html>""", "utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--result", type=Path)
    parser.add_argument("--featured", type=Path, help="episode replay in AIF1 .json.gz format")
    parser.add_argument("--replays", type=Path, help="directory of ladder .json.gz files")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--site", type=Path, help="new directory for the website and per-race archives")
    parser.add_argument("--preview", type=Path)
    parser.add_argument("--livery-art", type=Path, help="local baked garage HTML or directory of <livery>.webp side panels")
    args = parser.parse_args()
    if not any((args.out, args.preview, args.site)):
        parser.error("请选择 --out、--preview 或 --site")
    for path in [args.out, args.preview, args.site]:
        if path and path.exists():
            parser.error(f"文件已存在，请另选输出路径 {path}")
    board = read(args.board)
    data = export(board.get("board", board), read(args.history),
                  read(args.result) if args.result else None, args.replays, args.featured, packed=True)
    if args.site:
        website(data, args.site, args.livery_art)
    if args.out:
        with args.out.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if args.preview:
        with args.preview.open("x", encoding="utf-8") as out:
            out.write(preview(data, args.livery_art))


if __name__ == "__main__":
    main()
