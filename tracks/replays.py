"""Read local ladder records, FM site archives and public Meow replays."""
import argparse
import base64
from contextlib import closing
import gzip
from http.client import HTTPException
from itertools import islice
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
import zlib

from ladder import Parser, dump
from workshop import DB


def fetch(url):
    try:
        request = Request(url, headers={"User-Agent": "Formula-Meow-CLI/1"})
        with urlopen(request, timeout=30) as response:
            if response.headers.get_content_type() == "text/html":
                raise ValueError("收到网页，请核对回放地址")
            data = response.read()
            if response.headers.get("Content-Encoding") == "gzip" and not url.endswith(".gz"):
                return gzip.decompress(data)
            return data
    except HTTPError as exc:
        if exc.code == 429:
            raise ValueError(f"请求过快，请在 {exc.headers.get('Retry-After', '?')} 秒后重试") from exc
        if exc.code in (404, 410):
            raise ValueError("未找到赛季或回放，文件可能已过期") from exc
        raise


def page(rows, args):
    start = (args.page - 1) * args.page_size
    return dict(page=args.page, matches=list(islice(rows, start, start + args.page_size)))


def summary(event, available):
    return dict(match_id=event["id"], track=event["track"], time=event.get("time"),
                teams=[c["team"] for c in event["cars"]], replay_available=available)


def archive(folder, stored):
    # 跟随迁移后的账本目录，不信任旧绝对路径。 Resolve only within the sibling race folder.
    name = stored.replace("\\", "/").split("/")[-1]
    path = (folder / name).resolve()
    if path.parent != folder or not name.endswith(".json.gz"):
        raise ValueError("无效的账本回放文件名")
    return path


def local_matches(db, folder, args):
    for num, series, rules, data in db.execute("SELECT id,series,rules,data FROM races ORDER BY id DESC"):
        event = dict(json.loads(data), id=num)
        if args.team and not any(c["team"] == args.team for c in event["cars"]):
            continue
        yield dict(summary(event, archive(folder, event["file"]).is_file()), series=series, rules=rules)


def local(args):
    path = (args.db or DB).resolve()
    if not path.is_file():
        raise ValueError(f"找不到账本 {path}，请用 --db 指定已有账本")
    folder = path.with_name(path.name + ".races").resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if args.action == "matches":
            return page(local_matches(db, folder, args), args)
        row = db.execute("SELECT data FROM races WHERE id=?", (args.match_id,)).fetchone()
    if not row:
        raise ValueError("账本中没有该场比赛")
    event = json.loads(row[0])
    if args.qualifying:
        car = next((c for c in event["cars"] if c["team"] == args.qualifying), None)
        if not car:
            raise ValueError("这场比赛没有该车队")
        stored, names = car["q_file"], [args.qualifying]
    else:
        stored = event["file"]
        names = [c["team"] for c in sorted(event["cars"], key=lambda c: c["grid"] or 999) if c["grid"]]
    source = archive(folder, stored)
    if not source.is_file():
        raise ValueError(f"缺少回放文件，请检查账本旁的 {folder.name} 目录")
    compressed = source.read_bytes()
    raw = gzip.decompress(compressed)
    doc = json.loads(raw)
    if (doc["header"]["format"] != "AIF1/1" or doc["header"]["track"] != event["track"]
            or doc["names"] != names or not doc["frames"]):
        raise ValueError("回放与比赛记录不匹配")
    if not args.raw and doc.get("stride") == 0:
        from verify import verify
        try:
            verify(doc, expand=True)
        except (ValueError, RuntimeError) as exc:
            raise ValueError(f"回放复算失败 ({exc})，可用 --raw 保存原始记录") from exc
        compressed = None
        raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()
    return save(args, raw, "AIF1/1", compressed, track=event["track"], frames=len(doc["frames"]),
                stride=doc.get("stride", 1))


def site(args):
    url = urlsplit(args.site)
    if url.scheme not in ("http", "https") or not url.netloc or url.username or url.query or url.fragment:
        raise ValueError("--site 需要 HTTP(S) 站点目录地址")
    base = args.site.rstrip("/") + "/"
    season = json.loads(fetch(base + "season.json"))
    events = season["events"]
    if args.action == "matches":
        rows = (summary(e, bool(e.get("playback"))) for e in reversed(events)
                if not args.team or any(c["team"] == args.team for c in e["cars"]))
        return page(rows, args)
    event = next((e for e in events if str(e["id"]) == args.match_id), None)
    if not event or not event.get("playback"):
        raise ValueError("站点没有发布该场回放")
    # 场次号和分包序号可能不同。 Use the manifest pointer, never infer it from the ID.
    playback = event["playback"]
    if "archive" in playback:
        filename = playback.pop("archive")
        if not re.fullmatch(r"race-[0-9]+\.gz", filename):
            raise ValueError("无效的站点回放文件名")
        playback["packed"] = base64.b64encode(fetch(base + filename)).decode()
    frames = playback.get("frames")
    if "packed" in playback:
        frames = json.loads(gzip.decompress(base64.b64decode(playback["packed"], validate=True)))["frames"]
    if not frames or playback["track"] != event["track"]:
        raise ValueError("站点回放内容无效")
    track = event["track"]
    data = dict(events=[event], layouts={track: season["layouts"][track]},
                layoutLicense=season.get("layoutLicense"), board=season.get("board", {}))
    return save(args, dump(data).encode(), "arena", track=track, frames=len(frames))


def meow(args):
    if args.action == "matches":
        query = dict(game=args.game, page=args.page, page_size=args.page_size)
        if args.bot_id:
            query["bot_id"] = args.bot_id
        result = json.loads(fetch("https://arena.meowllm.top/api/rank/matches?" + urlencode(query)))
        if not isinstance(result.get("matches"), list):
            raise ValueError(result.get("message", "未收到 Meow 场次列表"))
        return result
    compressed = fetch(f"https://rank-origin.meowllm.top/api/rank/replays/{args.match_id}.txt.gz")
    raw = gzip.decompress(compressed)
    if not raw.strip() or raw.lstrip().startswith(b"<"):
        raise ValueError("无效的 Meow 回放")
    return save(args, raw, "meow", compressed)


def save(args, raw, kind, compressed=None, **info):
    if args.out.suffix.lower() == ".gz":
        raw = compressed or gzip.compress(raw, compresslevel=2)
    with args.out.open("xb") as stream:
        stream.write(raw)
    return dict(match_id=args.match_id, replay=str(args.out.resolve()), format=kind, bytes=len(raw), **info)


def main(argv=None):
    parser = Parser(prog="aif1")
    commands = parser.add_subparsers(dest="action", required=True)
    matches = commands.add_parser("matches", help="列出场次，默认从最新开始", allow_abbrev=False)
    replay = commands.add_parser("replay", help="保存一场回放", allow_abbrev=False)
    for cmd in (matches, replay):
        source = cmd.add_mutually_exclusive_group()
        source.add_argument("--db", type=Path, help="本地天梯或杯赛账本")
        source.add_argument("--site", help="FM 静态站点目录 URL，包含 season.json")
        if cmd is matches:
            source.add_argument("--game", help="Meow 公开项目，例如 soccer_2v2")
    matches.add_argument("--team", help="本地或站点车队名")
    matches.add_argument("--bot-id", help="Meow Bot ID，配合 --game")
    matches.add_argument("--page", type=int, default=1)
    matches.add_argument("--page-size", type=int, default=20)
    replay.add_argument("match_id", help="场次号或 Meow 的 m_ 对局号")
    replay.add_argument("-o", "--out", type=Path, help="保存路径，.gz 使用 gzip，已有文件不覆盖")
    replay.add_argument("--raw", action="store_true", help="保留本地天梯动作记录，跳过展开")
    replay.add_argument("--qualifying", metavar="TEAM", help="抓取本地指定车队的排位回放")
    args = parser.parse_args(argv)
    if args.action == "matches":
        if args.page < 1 or not 1 <= args.page_size <= 100:
            parser.error("page 从 1 开始，page-size 允许 1..100")
        if (args.bot_id and not args.game) or (args.game and args.team):
            parser.error("Meow 请用 --game 和 --bot-id，本地或站点请用 --team")
        if args.game:
            return meow(args)
    else:
        online = re.fullmatch(r"m_[A-Za-z0-9_-]+", args.match_id) and not (args.site or args.db)
        if (online or args.site) and (args.raw or args.qualifying):
            parser.error("--raw 和 --qualifying 仅用于本地账本")
        if not online and not re.fullmatch(r"[1-9][0-9]*", args.match_id):
            parser.error("请输入正整数场次号，或单独使用 Meow m_ 对局号")
        suffix = ".replay.txt" if online else ".arena.json" if args.site else ".json.gz"
        if args.qualifying:
            suffix = ".qualifying" + suffix
        args.out = args.out or Path(args.match_id + suffix)
        if args.out.exists():
            raise ValueError(f"{args.out} 已存在，请用 -o 另存")
        if online:
            return meow(args)
    return site(args) if args.site else local(args)


if __name__ == "__main__":
    try:
        print(dump(main()))
    except (ValueError, RuntimeError, LookupError, TypeError, OSError, sqlite3.Error,
            EOFError, HTTPException, zlib.error, OverflowError, AttributeError) as exc:
        print(dump(dict(error=str(exc))), file=sys.stderr)
        sys.exit(2)
