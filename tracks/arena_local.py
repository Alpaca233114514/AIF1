"""Local-only Studio runner. Only trusted drivers may run with the current user's privileges."""
import argparse
from contextlib import closing, ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import random
import re
import shutil
import tempfile
import threading
import webbrowser

from arena_export import export, write_frontend
from arena_assets import artwork
from constructor import normalize
from game import IDS, GRIP19, ROOT
from grand_prix import LADDER_LAPS
from ladder import Ladder
from workshop import PRESETS, request

DRIVERS = ROOT / "drivers"
PLAYER = "apex-reserve"
TEAMS = {"astra-vector": "vector.py", "swift-attack": "attack.py", PLAYER: "reserve.py",
         "astra-nova": "nova.cpp", "swift-pace": "pace.py", "apex-starter": "starter.cpp",
         "astra-cruise": "cruise.py", "swift-vector": "vector.py", "apex-attack": "attack.py"}
TYPES = {".py": "python", ".cpp": "cpp"}
PRESET = dict(zip(("astra", "swift", "apex"), PRESETS))
STATIC = re.compile(r"/(?:aif1-3d/garage\.html|index\.html|season\.json|race-\d+\.gz|aif1-arena\.js|aif1-3d/[\w-]+(?:\.[\w-]+)*\.(?:m?js|json|glb|webp|png))")
MIME = {".png": "image/png", ".webp": "image/webp", ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json", ".html": "text/html"}


def normalized(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def approved(driver_files):
    return {(TYPES[p.suffix], normalized(p.read_text("utf-8-sig"))) for p in driver_files}


def lineup(payload, season):
    track, seed = payload.get("track"), payload.get("seed")
    opponent = payload.get("opponent")
    if track not in IDS or (seed is not None and (type(seed) is not int or not 0 <= seed < 2**53)):
        raise ValueError("赛道或种子无效")
    if opponent and (opponent not in TEAMS or opponent == PLAYER):
        raise ValueError("没有此试跑对手")
    prior = next((e for e in season["events"] if str(e["id"]) == str(payload.get("rematch"))), None)
    pool = [team for team in TEAMS if team != PLAYER]
    random.Random(seed if seed is not None else IDS.index(track)).shuffle(pool)
    preferred = [c["team"] for c in prior["cars"] if c["team"] in pool] if prior else []
    order = ([opponent] if opponent else []) + preferred + pool
    return [PLAYER, *list(dict.fromkeys(order))[:7]]


def player_design(payload, season):
    if "design" in payload:
        return normalize(payload["design"])
    for event in reversed(season["events"]):
        replay = event.get("playback", {})
        if PLAYER in replay.get("names", []) and replay.get("designs"):
            design = replay["designs"][replay["names"].index(PLAYER)]
            if design:
                return normalize(design)
    return PRESET["apex"]


def trial(payload, season, trusted, review=False):
    teams = lineup(payload, season)
    design = player_design(payload, season)
    track = payload["track"]
    lang, text = payload["language"], normalized(payload["source"])
    if lang not in TYPES.values() or not text.strip() or len(text) > 262144 or "\0" in text:
        raise ValueError("请检查代码类型和长度")
    with tempfile.TemporaryDirectory(prefix="aif1-trial-") as tmp:
        root = Path(tmp)
        path = root / ("driver.cpp" if lang == "cpp" else "driver.py")
        path.write_text(text, "utf8", newline="\n")
        if (lang, text) not in trusted:
            if not review:
                raise ValueError("仅运行内置或启动时用 --trust 指定的代码。自定义草稿请在本机使用 --review 模式。")
            # 始终执行审核过的内存快照。 Only the exact locally reviewed source may run.
            print(f"\n请打开 {path} 检查本次草稿。它将以当前系统用户权限运行，没有沙箱。")
            if input("仅限自己信任的代码。输入 RUN 放行本次，其余取消 > ").strip() != "RUN":
                raise ValueError("本次试跑已取消")
            if path.read_text("utf8") != text:
                raise ValueError("审核文件已变化，请重新试跑")
        shutil.copyfile(DRIVERS / "pace.py", root / "pace.py")
        with closing(Ladder(root / "trial.db",shared=False)) as league:
            for team in teams:
                request(team, "build", design if team == PLAYER else PRESET[team.split("-")[0]], db=league.path)
                league.register(team, path if team == PLAYER else DRIVERS / TEAMS[team])
            print(f"{track} · {len(teams)} 车 · 单车排位与 {LADDER_LAPS} 圈正赛", flush=True)
            event = league.weekend(dict(track=track, teams=teams, mode="trial"), league.roster(), "", 0)
            data = export(dict(standings=[]), dict(events=[event]), replays=league.folder, packed=True)
            race = data["events"][0]
            car = next(c for c in race["cars"] if c["team"] == PLAYER)
            result = f'P{car["place"]}' if car.get("place") else car["status"]
            message = f'{league.physics} · {LADDER_LAPS} 圈 · 发车 {car["grid"] or "—"} · {result} · 进站 {car.get("stops", 0)} 次'
            race["playback"]["focus"] = PLAYER
            return dict(event=race, layout=data["layouts"][track], message=message)


BRIDGE = """<script>
const panel=document.querySelector('aif1-arena')
panel.services={local:true,async run(payload,{signal}){
  const response=await fetch('/trial',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(payload),signal})
  const result=await response.json()
  if (!response.ok) throw Error(result.message)
  return result
}}
</script>"""


def current_frontend(folder, destination):
    # 逐车补图，保留赛季指定的车衣。 Resolve each team separately, keeping season overrides.
    art = {}
    def add_panels(directory):
        for path in sorted(directory.glob("*.webp")):
            key = path.stem.removesuffix("-atlas")
            if (re.fullmatch("[a-z-]+", key) and key not in art
                    and path.is_file() and not path.is_symlink()):
                art[key] = (path.name, path.read_bytes())

    add_panels(folder / "aif1-3d")
    garage = ROOT.parent / "AIF1-Garage.html"
    if garage.is_file() and not garage.is_symlink():
        try:
            for name, data in artwork(garage).items():
                art.setdefault(name.removesuffix("-atlas"), (name + ".webp", data))
        except (ValueError, OSError, EOFError) as exc:
            print(f"跳过旧版或损坏的车库 {garage} ({exc})")
    add_panels(ROOT.parent / "tmp/meow-wraps")
    # 只允许车队原画，避免发布素材目录里的其他文件。 Only expose team portraits locally.
    for key in ("gemini gpt claude astra sol fable opus sonnet gemini-s deepseek deepseek-s glm glm-s "
                "grok grok-s kimi kimi-s mimo mimo-s qwen qwen-s ernie ernie-s doubao quartermaster-race").split():
        path = ROOT.parent / "assets" / (key + ".png")
        if key not in art and path.is_file() and not path.is_symlink():
            art[key] = (path.name, path.read_bytes())
    write_frontend(destination, dict(art.values()))
    return len(art)


def server(folder, port, trusted, review=False, frontend=None):
    folder = folder.resolve()
    frontend = frontend.resolve() if frontend else folder
    season = json.loads((folder / "season.json").read_text("utf8"))
    busy = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, raw, mime="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def error(self, code, message):
            self.reply(code, json.dumps(dict(message=message)).encode())

        def do_GET(self):
            route = "/index.html" if self.path == "/" else self.path
            if self.headers.get("Host") != host or not STATIC.fullmatch(route):
                return self.send_error(404)
            # 仅复用比赛数据，界面取自同一次构建。 Keep archived races separate from the current UI.
            root = folder if route == "/season.json" or route.startswith("/race-") else frontend
            file = (root / route[1:]).resolve()
            if not file.is_relative_to(root) or not file.is_file():
                return self.send_error(404)
            raw = file.read_bytes()
            if route == "/index.html":
                raw = raw.replace(b"</body>", BRIDGE.encode() + b"</body>")
            self.reply(200, raw, MIME.get(file.suffix, "application/octet-stream"))

        def do_POST(self):
            if (self.path != "/trial" or self.headers.get("Host") != host or
                    self.headers.get("Origin") != "http://" + host or self.headers.get("Content-Type") != "application/json"):
                return self.error(403, "仅限本机试跑页")
            if not busy.acquire(blocking=False):
                return self.error(409, "已有比赛正在运行")
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 2**20:
                    return self.error(400, "请求长度无效")
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict) or not isinstance(payload.get("source"), str):
                    return self.error(400, "请求格式无效")
                answer = trial(payload, season, trusted, review)
                self.reply(200, json.dumps(answer, allow_nan=False, separators=(",", ":")).encode())
            except (ValueError, RuntimeError, KeyError, TypeError, OSError, EOFError) as exc:
                self.error(400, str(exc)[:3000])
            finally:
                busy.release()

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    host = "127.0.0.1:" + str(http.server_port)
    return http


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", help="serve an exported site as-is")
    parser.add_argument("--trust", type=Path, action="append", default=[])
    parser.add_argument("--review", action="store_true", help="review edited source in the local console")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    allowed = approved([*(DRIVERS / name for name in set(TEAMS.values())), *args.trust])
    with ExitStack() as stack:
        folder = args.folder or ROOT.parent / "dist/Meow/site"
        if not (folder / "season.json").is_file():
            parser.error(f"缺少 {folder / 'season.json'}，请先用 arena_export.py --site 导出赛季")
        frontend = folder
        if args.folder is None:
            frontend = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="aif1-preview-")))
            count = current_frontend(folder, frontend)
            print(f"当前源码 · {count} 张车衣 · {folder}")
        http = stack.enter_context(server(folder, args.port, allowed, args.review, frontend))
        url = f"http://127.0.0.1:{http.server_port}/#aif1/studio"
        print(f"本机裁判 · {GRIP19} · {LADDER_LAPS} 圈\n{url}\nCtrl+C 停止")
        if args.open:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
