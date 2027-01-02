"""Redacted AIF1/1 replays for download. 站方提供给车手下载的脱敏回放。"""
import argparse
import base64
import gzip
import json
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parent

# 与 aif1-arena.js 的 SHARED 一致。 New pose fields stay private until listed in both places.
SHARED = ("left v lateral_v ax ay yaw straight lane ghost flag finish reason lap completed lap_start best_lap last_lap "
          "compound age stops penalty_s finish_adjustment_s race_flag blue_for part_damage fragments").split()


def unpack(playback):
    if not playback.get("packed"):
        return playback
    return {**playback, "packed": None, **json.loads(gzip.decompress(base64.b64decode(playback["packed"])))}


def rows(playback):
    """Yield one public frame at a time."""
    columns = [(key, i) for i, key in enumerate(playback.get("poseKeys") or []) if key in SHARED]
    flags, poses = playback.get("flags"), playback.get("poses")
    rain = (playback.get("surface") or {}).get("rain")
    for i, (seconds, *distances) in enumerate(playback["frames"]):
        flag = flags[i] if flags else "GREEN"
        cars = []
        for seat, s in enumerate(distances):
            pose = poses[i][seat] if poses else ()
            cars.append({"s": s, **{key: pose[k] for key, k in columns if k < len(pose) and pose[k] is not None}})
        row = dict(turn=round(seconds/playback["dt"]), control=dict(flag=flag, vsc=flag.startswith("VSC")), cars=cars)
        if rain:
            row["surface"] = dict(raining=rain[i])
        yield row


def write(playback, path):
    """Write the redacted copy of an arena_export playback, packed or not. 先写临时文件再改名，可直接当缓存。"""
    playback = unpack(playback)
    track = json.loads((ROOT / (playback["track"] + ".json")).read_text(encoding="utf-8"))
    header = dict(format="AIF1/1", track=playback["track"], length=track["length"], sectors=track["sectors"],
                  dt=playback["dt"], physics=playback.get("physics"), rules=playback.get("rules"),
                  laps=playback.get("laps", 1), redacted=1)
    if header["laps"] > 1:
        header["mode"] = "short" if "-short" in (header["rules"] or "") else "gp"
    if playback.get("pitLane"):
        header["pit_lane"] = playback["pitLane"]
    if playback.get("surface"):
        header["surface"] = {k: playback["surface"].get(k) for k in ("version", "weather")}
    head = dict(header=header, names=playback["names"], stride=1,
                result=dict(names=playback["names"], score=playback.get("score")))

    def dump(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()

    path = Path(path)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".part")
    try:
        with os.fdopen(handle, "wb") as raw, gzip.GzipFile("", "wb", 5, raw, 0) as out:
            out.write(dump(head)[:-1] + b',"frames":[')
            for i, row in enumerate(rows(playback)):
                out.write((b"," if i else b"") + dump(row))
            out.write(b"]}")
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
    return path


def main():
    parser = argparse.ArgumentParser(description="把裁判原始录像转成可公开下载的脱敏回放")
    parser.add_argument("replay", type=Path, help="裁判录像 .json 或 .json.gz")
    parser.add_argument("output", type=Path, help="新文件 .json.gz")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"{args.output} 已存在")
    from arena_export import project
    data = args.replay.read_bytes()
    replay = json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)
    write(project(replay, replay["header"]["track"], replay["names"], {}), args.output)
    print(args.output)


if __name__ == "__main__":
    main()
