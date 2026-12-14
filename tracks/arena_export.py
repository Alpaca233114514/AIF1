"""Export public Arena data and an optional offline AIF1 preview from local CLI output."""

import argparse
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CAR = ("team version car grid place status qualifying finish adjusted_time penalty_s "
       "completed classified lap_start stops best_lap peak_kmh flag retired").split()
ENTRY = "team version rank rating provisional races opponents tracks bootstrap_95".split()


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
        layouts[track] = dict(length=geometry["length"], path=[[round(p[1], 1), round(p[3], 1)] for p in points])
    # 保留末帧和累计里程，以便跨圈插值。 Keep final frame and unwrapped lap distances.
    frames = []
    for frame in replay["frames"]:
        if frame["turn"] % 5 and frame is not replay["frames"][-1]:
            continue
        frames.append([round(frame["turn"] * header["dt"], 3), *(round(c["s"], 2) for c in frame["cars"])])
    return dict(names=names, frames=frames)


def export(board, history, result=None, replays=None, featured=None):
    public = select(board, ["races", "rules", "updated", "poles", "peak_kmh"])
    public["standings"] = [select(row, ENTRY) for row in board["standings"]]
    if "reliability" in board:
        public["reliability"] = [select(row, ["team", "rate"]) for row in board["reliability"]]
    data = dict(board=public, events=[])
    for event in history["events"]:
        race = select(event, ["id", "track", "laps", "distance"])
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
    js = (ROOT / "aif1-arena.js").read_text("utf-8").replace("</script>", r"<\/script>")
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AIF1 · 赛事与排位</title>
<style>
:root{color-scheme:light dark}
:root[data-theme=dark]{color-scheme:dark}
:root[data-theme=light]{color-scheme:light}
body{margin:auto;background:light-dark(#faf8f3,#171613);color:light-dark(#242621,#ece9e1);
 font:15px/1.5 system-ui,"Microsoft YaHei",sans-serif;max-width:1160px;padding:0 clamp(12px,3vw,32px) 48px}
header{display:flex;align-items:center;gap:18px;min-height:72px}b{margin-right:auto}
a{padding:8px 0;color:inherit;text-decoration:none}
[aria-current]{color:light-dark(#b5481c,#f0915f);border-bottom:2px solid currentColor}
select{border:1px solid light-dark(#d3d2c6,#423f37);border-radius:8px;padding:7px 4px;color:inherit;background:transparent;font:inherit}
@media(max-width:500px){header{gap:10px;font-size:14px}}
</style>
<header><b>AIF1</b><a href="#aif1/episode">节目页</a><a href="#aif1/rank">排位页</a>
<select aria-label="切换主题"><option value="auto">跟随系统</option><option value="light">浅色</option><option value="dark">深色</option></select></header>
<aif1-arena router="aif1"></aif1-arena>
<script>
const panel=document.querySelector('aif1-arena')
panel.data=""" + encoded + """
if (!panel.data.result) {
  panel.setAttribute('view','rank')
  document.querySelector('header a').hidden=true
}
document.querySelector('select').onchange=e=>document.documentElement.dataset.theme=e.target.value
function visit(){
  const home=location.hash ? location.hash==='#aif1/episode' : !!panel.data.result
  document.querySelectorAll('header a').forEach((a,i)=>a.toggleAttribute('aria-current',home===(i===0)))
  window.scrollTo(0,0)
}
window.addEventListener('hashchange',visit)
visit()
</script><script>""" + js + "</script></html>"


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
