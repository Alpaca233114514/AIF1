#!/usr/bin/env python3
"""Meow Arena rank client for AIF1. Remote commands use only the Python standard library."""
from __future__ import annotations

import argparse
import gzip
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

ARENA = "https://arena.meowllm.top"
REPLAYS = "https://rank-origin.meowllm.top"
GAME = "aif1"
WAITING = {"queued", "compiling", "preflight", "running"}
FINISHED = {"done", "finished", "completed", "ok", "success"}


class RankError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    # Never forward a bearer token or a source upload to a redirect target.
    def redirect_request(self, *args):
        return None


def origin(url):
    url = url.rstrip("/")
    p = urlsplit(url)
    if (not p.hostname or p.username is not None or p.password is not None or p.query or p.fragment
            or not (p.scheme=="https" or (p.scheme=="http" and p.hostname in ("localhost","127.0.0.1","::1")))):
        raise RankError("请使用 HTTPS 服务地址或本机 HTTP 地址")
    return url


def segment(value):
    if not value or value in (".",".."):
        raise RankError("项目、版本或比赛 ID 不能为空或相对路径")
    return quote(value, safe="")


def save_replay(data, path):
    """Meow may return raw bytes, transport gzip, or a gzip file. Save precisely one layer."""
    path = Path(path)
    if not data:
        raise RankError("回放为空")
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
    if not data:
        raise RankError("回放为空")
    if path.suffix.lower()==".gz":
        data = gzip.compress(data, compresslevel=2, mtime=0)
    with path.open("xb") as out:
        out.write(data)
    return dict(file=str(path), bytes=len(data))


def output_path(args):
    if args.out:
        return args.out
    if not re.fullmatch(r"[\w.-]+", args.match_id):
        raise RankError("该 ID 需要用 -o 指定文件名")
    return Path(args.match_id+".replay.json.gz")


def source(path):
    data = path.read_bytes()
    text = data.decode("utf-8-sig")
    if path.suffix.lower() not in (".cpp",".cc",".cxx") or not text.strip() or "\0" in text:
        raise RankError("线上试跑和提交需要单个 C++17 源文件")
    if len(data)>1048576 or len(text)>262144:
        raise RankError("源码超过 262144 字符或 1 MiB")
    return text


class Arena:
    def __init__(self):
        self.base = origin(os.getenv("MEOW_ARENA") or ARENA)
        self.replays = origin(os.getenv("MEOW_REPLAY_ORIGIN") or (REPLAYS if self.base==ARENA else self.base))
        self.opener = build_opener(NoRedirect())

    def request(self, path, query=None, *, body=None, private=False, replay=False, raw=False):
        base = self.replays if replay else self.base
        url = base+"/api/rank/"+path
        if query:
            url += "?"+urlencode({k:v for k,v in query.items() if v is not None})
        headers = {"Accept-Encoding":"gzip", "User-Agent":"aif1-rank-cli/1"}
        if private:
            token = os.getenv("MEOW_TOKEN")
            if not token:
                raise RankError("此操作需要 MEOW_TOKEN")
            headers["Authorization"] = "Bearer "+token
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf8")
        req = Request(url, data=data, headers=headers)
        try:
            with self.opener.open(req, timeout=60) as response:
                data = response.read()
                if response.headers.get("Content-Encoding","").lower()=="gzip":
                    data = gzip.decompress(data)
        except HTTPError as exc:
            with exc:
                message = exc.reason
                try:
                    error = exc.read()
                    if exc.headers.get("Content-Encoding")=="gzip":
                        error = gzip.decompress(error)
                    obj = json.loads(error)
                    if isinstance(obj,dict):
                        message = obj.get("message") or obj.get("code") or message
                except (ValueError, OSError, EOFError):
                    pass
                retry = exc.headers.get("Retry-After")
                hint = f"，请在 {retry} 秒后重试" if exc.code==429 and retry else ""
                raise RankError(f"HTTP {exc.code} {message}{hint}") from None
        if raw:
            return data
        result = json.loads(data)
        if not isinstance(result,dict):
            raise RankError("服务返回的内容不是 JSON 对象")
        return result

    def wait(self, route, key, result, seconds):
        end = time.monotonic()+seconds
        while result.get(key) in WAITING:
            left = end-time.monotonic()
            if left<=0:
                raise RankError(f"等待超时，任务仍可按 ID 查询 {route.split('/')[-1]}")
            before = time.monotonic()
            result = self.request(route, {"wait":min(25,max(1,int(left)))}, private=True)
            if result.get(key) in WAITING:
                time.sleep(max(0., 1.-(time.monotonic()-before)))
        return result

    def run(self, args):
        cmd, game = args.cmd, args.game
        if cmd=="logs":
            return self.request("matches/"+segment(args.match_id)+"/logs", private=True)
        if cmd in ("replay","test-replay"):
            match = segment(args.match_id)
            if cmd=="replay":
                data = self.request(f"replays/{match}.txt.gz", replay=True, raw=True)
            else:
                data = self.request(f"test-games/{match}/replay", private=True, raw=True)
            return save_replay(data, output_path(args))
        catalog = self.request("games")
        if cmd=="games":
            return catalog
        ids = [g["game_id"] for g in catalog["games"]]
        if game not in ids:
            raise RankError(f"服务端未注册 {game}。可用项目 {', '.join(ids)}。本机试跑请加 --local")
        if cmd=="spec":
            return self.request("games/"+segment(game)+"/spec")
        if cmd=="me":
            return self.request("auth/me", {"game":game}, private=True)
        if cmd=="board":
            return self.request("leaderboard", dict(game=game, only=args.only, page=args.page,
                    page_size=args.page_size, around_me=1 if args.around_me else None), private=args.around_me)
        if cmd=="opponents":
            return self.request("opponents", dict(game=game, q=args.q, page_size=50))
        if cmd=="matches":
            return self.request("matches", dict(game=game, page=args.page, page_size=args.page_size,
                    bot_id=args.bot_id, mine=1 if args.mine else None), private=args.mine)
        if cmd in ("test","submit"):
            if game in ("boomerang-1v1","soccer_2v2"):
                raise RankError("赛车程序不能上传到足球或回旋镖项目")
            if cmd=="test" and args.design:
                raise RankError("--design 仅用于本地试跑，Meow 的 C++17 接口只上传源码")
            payload = dict(game_id=game, lang="cpp17", source=source(args.file))
        if cmd=="test":
            if len(args.opp)>1:
                raise RankError("Meow 接口只允许指定一名对手，多车试跑请加 --local")
            if args.out and args.out.exists():
                raise RankError(f"回放文件已存在 {args.out}")
            payload["swap_seats"] = args.swap
            if args.seed is not None:
                payload["seed"] = args.seed
            if args.track:
                payload["map_id"] = args.track
            if args.opp:
                payload["opponent_bot_id"] = args.opp[0]
            result = self.request("test-games", {"wait":25}, body=payload, private=True)
            route = "test-games/"+segment(result["test_game_id"])
            result = self.wait(route, "status", result, args.timeout)
            if args.out and result["status"] in FINISHED:
                result["replay"] = save_replay(self.request(route+"/replay", private=True, raw=True), args.out)
            return result
        if cmd=="submit":
            payload.update(note=args.note, force=args.force)
            if args.bot_name:
                payload["bot_name"] = args.bot_name
            result = self.request("submissions", body=payload, private=True)
            if not args.wait:
                return result
            vid = result["version_id"]
        else:
            vid = args.version_id or self.request("auth/me", {"game":game}, private=True).get("latest_version_id")
            if not vid:
                raise RankError(f"{game} 还没有提交记录")
        route = "submissions/"+segment(vid)
        result = self.request(route, private=True)
        return self.wait(route, "state", result, args.timeout) if args.wait else result


def positive(text):
    n = int(text)
    if n<1:
        raise argparse.ArgumentTypeError("需要正整数")
    return n


def parser():
    common = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common.add_argument("--game", help="Meow 游戏 ID，默认 MEOW_GAME 或 aif1")
    common.add_argument("--json", action="store_true", help="原始 JSON 输出")
    common.add_argument("--local", action="store_true", help="使用本机赛车裁判，无需令牌")
    common.add_argument("--f1", action="store_true", help="配合 --local 使用 Grip-20 天梯，test 只跑练习赛")
    common.add_argument("--db", type=Path, help="本地天梯账本")
    common.add_argument("--team", help="本地车队，默认 AIF1")
    root = argparse.ArgumentParser(description="AIF1 · Meow 排位 CLI", parents=[common])
    subs = root.add_subparsers(dest="cmd", required=True)

    def command(name, help_text):
        return subs.add_parser(name, help=help_text, parents=[common])

    command("games", "项目目录")
    command("spec", "赛车规格")
    command("me", "账号和车手信息")
    test = command("test", "试跑一场，不计入天梯")
    test.add_argument("file", type=Path)
    test.add_argument("--opp", action="append", default=[], help="对手 ID，本地可重复传入，最多七名")
    test.add_argument("--track", help="分站 ID，线上对应 map_id")
    test.add_argument("--seed", type=positive)
    test.add_argument("--swap", action="store_true", help="交换前两个发车位")
    test.add_argument("--design", type=Path, help="本地赛车设计 JSON")
    test.add_argument("-o","--out","--replay", type=Path, help="保存 .json 或 .json.gz 回放")

    submit = command("submit", "提交驾驶程序")
    submit.add_argument("file", type=Path)
    submit.add_argument("--note", default="")
    submit.add_argument("--bot-name")
    submit.add_argument("--force", action="store_true")
    status = command("status", "查询版本状态，默认最近一次提交")
    status.add_argument("version_id", nargs="?")
    for sub in (submit,status):
        sub.add_argument("--wait", action="store_true")
    for sub in (submit,status,test):
        sub.add_argument("--timeout", type=positive, default=900, help="最长轮询秒数，默认 900")

    board = command("board","当前天梯")
    board.add_argument("--around-me", action="store_true")
    board.add_argument("--only", choices=("players","official","all"), default="all")
    command("opponents","搜索对手").add_argument("--q", default="")
    matches = command("matches","比赛列表")
    matches.add_argument("--mine", action="store_true")
    matches.add_argument("--bot-id")
    for sub,size in ((board,30),(matches,20)):
        sub.add_argument("--page", type=positive, default=1)
        sub.add_argument("--page-size", type=positive, default=size)
    for name,description in (("replay","下载比赛回放"),("test-replay","下载线上试跑回放"),("logs","查看本人的线上调试日志")):
        sub = command(name,description)
        sub.add_argument("match_id")
        if name!="logs":
            sub.add_argument("-o","--out", type=Path)
    return root


def display(args, result):
    if not args.json and args.cmd=="board":
        for row in result["entries"]:
            place = "定位" if row.get("provisional") and not row.get("rank") else f"#{row['rank']:>3}"
            print(f"{place}  {row['rating']:>7.1f}  {row['name']}  {row['games_played']} 场")
    elif not args.json and args.cmd=="matches":
        for row in result["matches"]:
            names = " / ".join(s["name"] for s in row["seats"])
            print(row["match_id"], row.get("track") or row.get("map_id",""), names, row.get("score") or "")
    elif not args.json and args.cmd=="opponents":
        for row in result["opponents"]:
            print(row["bot_id"], row["name"])
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


def main(argv=None):
    # Keep common flags on either side of the command. A subparser default
    # must never silently turn a local test or registration into an upload.
    defaults = argparse.Namespace(game=None,json=False,local=False,f1=False,db=None,team=None)
    args = parser().parse_args(argv,namespace=defaults)
    try:
        if args.local:
            if args.game and args.game!=GAME:
                raise RankError("--local 仅提供 aif1")
            tracks = str(Path(__file__).resolve().parent/"tracks")
            if tracks not in sys.path:
                sys.path.insert(0,tracks)
            from rank_local import run
            result = run(args, save_replay, output_path)
        else:
            args.game = args.game or os.getenv("MEOW_GAME") or GAME
            if args.f1:
                raise RankError("--f1 只用于 --local 模式")
            if args.db or args.team:
                raise RankError("--db 和 --team 只用于 --local 模式")
            result = Arena().run(args)
        display(args, result)
        if args.cmd=="test":
            return int(result.get("status") not in FINISHED)
        if args.cmd in ("submit","status") and args.wait:
            return int(result.get("state")!="active")
        return 0
    except (RankError, URLError, OSError, EOFError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        message = str(exc)
        token = os.getenv("MEOW_TOKEN")
        if token:
            message = message.replace(token,"***")
        print(json.dumps({"error":message}, ensure_ascii=False),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
