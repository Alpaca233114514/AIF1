#!/usr/bin/env python3
"""Standalone rank client for AIF1. Remote commands use only the Python standard library."""
from __future__ import annotations

import argparse
import gzip
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

ARENA = "https://aif1.meowllm.top"
VERSION = "1.1.0"
GAME = "aif1"
WAITING = {"queued", "compiling", "preflight", "running"}
FINISHED = {"done", "finished", "completed", "ok", "success"}


class RankError(Exception):
    status = None


class NoRedirect(HTTPRedirectHandler):
    # Never forward a bearer token or a source upload to a redirect target.
    def redirect_request(self, *args):
        return None


def segment(value):
    if not value or value in (".",".."):
        raise RankError("项目、版本或比赛 ID 不能为空或相对路径")
    return quote(value, safe="")


def save_replay(data, path):
    """AIF1 may return raw bytes, transport gzip, or a gzip file. Save precisely one layer."""
    path = Path(path)
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
    if not data:
        raise RankError("回放为空")
    # 只接收脱敏回放。 Never write a native recording, even if the server sends one by mistake.
    replay = json.loads(data)
    header = replay.get("header") if isinstance(replay,dict) else None
    if not isinstance(header,dict) or header.get("redacted")!=1 or "designs" in header or "actions" in replay:
        raise RankError("服务返回的不是脱敏回放，没有保存")
    if path.suffix.lower()==".gz":
        data = gzip.compress(data, compresslevel=2, mtime=0)
    with path.open("xb") as out:
        out.write(data)
    return dict(file=str(path), bytes=len(data))


def replay_name(match_id):
    return Path(match_id+".replay.json.gz")


def output_path(args):
    if args.out:
        return args.out
    if not re.fullmatch(r"[\w.-]+", args.match_id):
        raise RankError("该 ID 需要用 -o 指定文件名")
    return replay_name(args.match_id)


def source(path):
    data = path.read_bytes()
    text = data.decode("utf-8-sig")
    if path.suffix.lower() not in (".cpp",".cc",".cxx") or not text.strip() or "\0" in text:
        raise RankError("线上试跑和提交需要单个 C++17 源文件")
    if len(data)>1048576:
        raise RankError("源码超过 1 MiB")
    return text


def design_payload(path):
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict) or not spec:
        raise RankError("请提供非空赛车设计 JSON 对象")
    if "design" not in spec:
        if "setups" in spec:
            raise RankError("分站方案缺少 design")
        return {"design": spec}
    if not isinstance(spec["design"], dict) or not spec["design"]:
        raise RankError("design 需要非空对象")
    if "setups" in spec and not isinstance(spec["setups"], dict):
        raise RankError("setups 需要按赛道 ID 索引的对象")
    return {k:spec[k] for k in ("design","setups") if k in spec}


class Arena:
    def __init__(self):
        self.opener = build_opener(NoRedirect())

    def request(self, path, query=None, *, body=None, private=False, raw=False):
        url = ARENA + "/api/rank/"+path
        if query:
            url += "?"+urlencode({k:v for k,v in query.items() if v is not None})
        headers = {"Accept-Encoding":"gzip", "User-Agent":f"aif1-rank-cli/{VERSION}"}
        if private:
            token = os.getenv("AIF1_TOKEN")
            if not token:
                raise RankError("此操作需要 AIF1_TOKEN")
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
                failure = RankError(f"HTTP {exc.code} {message}{hint}")
                failure.status = exc.code
                raise failure from None
        if raw:
            return data
        result = json.loads(data)
        if not isinstance(result,dict):
            raise RankError("服务返回的内容不是 JSON 对象")
        return result

    def wait(self, route, key, result, seconds):
        end = time.monotonic()+seconds
        retries = 0
        while result.get(key) in WAITING:
            left = end-time.monotonic()
            if left<=0:
                raise RankError(f"等待超时，任务仍可按 ID 查询 {route.split('/')[-1]}")
            before = time.monotonic()
            try:
                result = self.request(route, {"wait":min(25,max(1,int(left)))}, private=True)
            except (URLError, OSError, EOFError, HTTPException) as exc:
                # 仅重试状态查询。 Never replay the upload.
                retries += 1
                if retries > 3:
                    raise RankError(f"查询中断，请按任务 ID 续查 {route.split('/')[-1]}") from exc
                time.sleep(max(0, min(2**retries,end-time.monotonic())))
                continue
            retries = 0
            if result.get(key) in WAITING:
                time.sleep(max(0., min(4.,left)-(time.monotonic()-before)))
        return result

    def replay(self, match_id, path, trial=False):
        route = ("test-games/" if trial else "matches/")+segment(match_id)+"/replay"
        return save_replay(self.request(route, private=trial, raw=True), path)

    def mine(self, args):
        """Fetch recent races that are not in the folder yet."""
        folder = args.out or Path("replays")
        listed = self.request("matches", dict(game=GAME, page=args.page, page_size=args.page_size, mine=1), private=True)
        folder.mkdir(parents=True, exist_ok=True)
        saved, skipped, failed = [], [], []
        for row in listed["matches"]:
            mid = row["match_id"]
            if not re.fullmatch(r"[\w-]+", mid):
                raise RankError("服务返回了无效的比赛 ID")
            path = folder/replay_name(mid)
            if path.exists():
                skipped.append(mid)
                continue
            try:
                saved.append(self.replay(mid, path))
                print("已保存",path,file=sys.stderr,flush=True)
            except RankError as exc:
                # 进行中或没有录像的场次不影响其他场次。 Other failures, including 429, stop the batch.
                if exc.status not in (404,409):
                    raise
                failed.append(dict(match_id=mid, error=str(exc)))
        return dict(saved=saved, skipped=skipped, failed=failed)

    def run(self, args):
        cmd, game = args.cmd, GAME
        if cmd=="logs":
            return self.request("matches/"+segment(args.match_id)+"/logs", private=True)
        if cmd=="replay" and args.mine:
            return self.mine(args)
        if cmd in ("replay","test-replay"):
            if not args.match_id:
                raise RankError("请指定比赛 ID，或用 --mine 下载本人最近的比赛")
            path = output_path(args)
            if path.exists():
                raise RankError(f"回放文件已存在 {path}")
            return self.replay(args.match_id, path, trial=cmd=="test-replay")
        if cmd=="games":
            return self.request("games")
        if cmd=="test-status":
            tid = args.test_id or self.request("auth/me", {"game":game}, private=True).get("latest_test_id")
            if not tid:
                raise RankError("还没有试跑记录")
            route = "test-games/"+segment(tid)
            result = self.request(route, private=True)
            return self.wait(route, "status", result, args.timeout) if args.wait else result
        if cmd=="preview":
            return self.request("constructor/preview", body=design_payload(args.file), private=True)
        if cmd=="spec":
            return self.request("games/"+segment(game)+"/spec")
        if cmd=="me":
            return self.request("auth/me", {"game":game}, private=True)
        if cmd=="car":
            return self.request("constructor", private=True)
        if cmd=="board":
            return self.request("leaderboard", dict(game=game, only=args.only, page=args.page,
                    page_size=args.page_size, around_me=1 if args.around_me else None), private=args.around_me)
        if cmd=="opponents":
            return self.request("opponents", dict(game=game, q=args.q, page_size=50))
        if cmd=="matches":
            return self.request("matches", dict(game=game, page=args.page, page_size=args.page_size,
                    bot_id=args.bot_id, mine=1 if args.mine else None), private=args.mine)
        if cmd in ("test","submit"):
            payload = dict(game_id=game, lang="cpp17", source=source(args.file))
            if args.design:
                payload.update(design_payload(args.design))
        if cmd=="test":
            if args.weather:payload['weather']=args.weather
            if len(args.opp)>1:
                raise RankError("东京站只允许指定一名对手")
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
            print("试跑 ID",result["test_game_id"],file=sys.stderr,flush=True)
            result = self.wait(route, "status", result, args.timeout)
            if args.out and result.get("status") in FINISHED:
                result["replay"] = self.replay(result.get("test_game_id") or route.split("/")[-1], args.out, trial=True)
            return result
        if cmd=="submit":
            payload["note"] = args.note
            if args.bot_name:
                payload["bot_name"] = args.bot_name
            result = self.request("submissions", body=payload, private=True)
            if not args.wait:
                return result
            vid = result["version_id"]
            print("版本 ID",vid,file=sys.stderr,flush=True)
            if result.get("state"):
                return self.wait("submissions/"+segment(vid), "state", result, args.timeout)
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
    common.add_argument("--json", action="store_true", help="原始 JSON 输出")
    root = argparse.ArgumentParser(description=f"AIF1 东京站 CLI · {ARENA}", parents=[common],
                                   allow_abbrev=False)
    root.add_argument("--version", action="version", version=f"AIF1 Tokyo CLI {VERSION}")
    subs = root.add_subparsers(dest="cmd", required=True)

    def command(name, help_text):
        return subs.add_parser(name, help=help_text, parents=[common], allow_abbrev=False)

    command("games", "项目目录")
    command("spec", "赛车规格")
    command("me", "账号和车手信息")
    command("car", "查询现役赛车与分站调校")
    command("preview", "核对赛车造价和调校，不投稿").add_argument("file", type=Path)
    trial = command("test-status", "查询试跑状态，默认最近一次试跑")
    trial.add_argument("test_id", nargs="?")
    test = command("test", "试跑一场，不计入天梯")
    test.add_argument("file", type=Path)
    test.add_argument("--opp", action="append", default=[], help="对手 ID，最多一名")
    test.add_argument("--track", help="分站 ID，线上对应 map_id")
    test.add_argument("--seed", type=positive)
    test.add_argument("--swap", action="store_true", help="交换前两个发车位")
    test.add_argument("--design", type=Path, help="赛车设计或东京站分站方案 JSON")
    test.add_argument("--weather",choices=["auto","dry","rain","showers"],help="东京站试跑天气")
    test.add_argument("-o","--out","--replay", type=Path, help="试跑完成后保存脱敏回放 .json 或 .json.gz")

    submit = command("submit", "提交驾驶程序")
    submit.add_argument("file", type=Path)
    submit.add_argument("--design", type=Path, help="赛车设计或东京站分站方案 JSON")
    submit.add_argument("--note", default="")
    submit.add_argument("--bot-name")
    status = command("status", "查询版本状态，默认最近一次提交")
    status.add_argument("version_id", nargs="?")
    for sub in (submit,status,trial):
        sub.add_argument("--wait", action="store_true")
    for sub in (submit,status,trial,test):
        sub.add_argument("--timeout", type=positive, default=1800, help="最长轮询秒数，默认 1800")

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
    for name,description in (("replay","下载脱敏的比赛回放"),("test-replay","下载本人试跑的脱敏回放"),("logs","查看本人的线上调试日志")):
        sub = command(name,description)
        sub.add_argument("match_id", nargs="?" if name=="replay" else None)
        if name!="logs":
            sub.add_argument("-o","--out", type=Path, help="保存位置，--mine 时为文件夹")
        if name=="replay":
            sub.add_argument("--mine", action="store_true", help="下载本人最近的比赛，已有的跳过，默认存入 replays")
            sub.add_argument("--page", type=positive, default=1)
            sub.add_argument("--page-size", type=positive, default=20)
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
    args = parser().parse_args(argv, namespace=argparse.Namespace(json=False))
    try:
        result = Arena().run(args)
        display(args, result)
        if args.cmd=="test" or (args.cmd=="test-status" and args.wait):
            return int(result.get("status") not in FINISHED)
        if args.cmd in ("submit","status") and args.wait:
            return int(result.get("state")!="active")
        return 0
    except (RankError, URLError, OSError, EOFError, HTTPException, ValueError, RuntimeError, KeyError, TypeError) as exc:
        message = str(exc)
        token = os.getenv("AIF1_TOKEN")
        if token:
            message = message.replace(token,"***")
        print(json.dumps({"error":message}, ensure_ascii=False),file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
