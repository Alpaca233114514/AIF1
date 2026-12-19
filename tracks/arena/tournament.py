"""正式赛：定赛程 → 跑比赛（可中断续跑）→ 出成绩。

  python tournament.py plan  赛事配置.json  赛事目录
  python tournament.py run   赛事目录 --workers 4
  python tournament.py rate  赛事目录

赛事配置（JSON）：
  game           游戏引擎文件（提供 Game 类）
  anchor         基准的名字，实力值以它为 0
  players        {名字: 程序路径}
  sizes          要打的单局人数列表
  maps_per_size  每种人数用几张地图
  seed           赛程随机种子（可选；不填则随机，写入赛程后冻结）
  replays        是否保存全部回放（默认 true，gzip 压缩）
  build_dir      编译结果放在哪里（可选；默认是赛事目录下的 build/）
  copies         每位选手（含基准）复制几份上场（可选，默认 1）。单局人数超过选手数时用，
                 复制品名为 名字#2、名字#3……，计分时合并，复制品之间不比较

rate 可以一次读多个赛事目录合并计分，比如 2–6 方和补跑的 7–15 方：
  python tournament.py rate 赛事目录A 赛事目录B
成绩写在第一个目录里。
"""
from __future__ import annotations

import argparse
import errno
import gzip
import importlib.util
import json
import math
import os
import secrets
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager, nullcontext
from pathlib import Path
from functools import partial
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bt  # noqa: E402
import core  # noqa: E402
import schedule  # noqa: E402

_GAMES = {}


@contextmanager
def tournament_writer(out):
    # 保留同一个锁文件，关闭句柄即释放。 Keep a stable lock file, release on close or process exit.
    with (out / ".tournament.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            raise SystemExit(f"{out} 已有赛事任务正在运行，请稍后重试。") from exc
        yield


def load_game(path):
    if path not in _GAMES:
        spec = importlib.util.spec_from_file_location(f"game_{len(_GAMES)}", path)
        module = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(Path(path).parent))
        spec.loader.exec_module(module)
        _GAMES[path] = module.Game
    return _GAMES[path]


def plan(config_path, out):
    out = Path(out)
    if (out / "赛程.json").exists():
        raise SystemExit("赛程已存在，不覆盖。要重排请换一个赛事目录。")
    cfg = json.loads(Path(config_path).read_text(encoding="utf-8-sig"))  # 兼容记事本存的带 BOM 文件
    base = Path(config_path).resolve().parent
    players = {n: str((base / p).resolve()) for n, p in cfg["players"].items()}
    copies = cfg.get("copies", 1)   # 人数超过选手数时，每位选手复制几份上场
    players.update({f"{n}#{k}": p for n, p in list(players.items()) for k in range(2, copies + 1)})
    for n, p in players.items():
        if not Path(p).is_file():
            raise SystemExit(f"{n} 的程序不存在：{p}")
    seed = cfg.get("seed", secrets.randbits(48))
    games = schedule.make_schedule(sorted(players), cfg["sizes"], cfg["maps_per_size"], seed)
    if "circuits" in cfg:
        for game in games:
            game["track"] = cfg["circuits"][game["map_index"]]
    if cfg.get("designs_by_track") is not None:
        tracks = cfg["designs_by_track"]
        for game in games:
            roster = tracks[game["map_index"] if "track" in game else game["map_seed"] % len(tracks)]
            game["designs"] = [roster[n] for n in game["seats"]]
    elif cfg.get("designs") is not None:
        for game in games:
            game["designs"] = [cfg["designs"][n] for n in game["seats"]]
    doc = {"game": str((base / cfg["game"]).resolve()), "anchor": cfg["anchor"], "players": players,
           "limits": core.budget.policy(),
           "sizes": cfg["sizes"], "maps_per_size": cfg["maps_per_size"], "seed": seed,
           "replays": cfg.get("replays", True), "build_dir": cfg.get("build_dir"), "audit": schedule.audit(games, sorted(players)), "games": games}
    out.mkdir(parents=True, exist_ok=True)
    with tournament_writer(out):
        try:
            with (out / "赛程.json").open("x", encoding="utf-8") as stream:
                json.dump(doc, stream, ensure_ascii=False, indent=1)
        except FileExistsError as exc:
            raise SystemExit("赛程已存在，不覆盖。要重排请换一个赛事目录。") from exc
    total = len(games)
    print(f"已冻结赛程：{total} 局")
    for k, a in doc["audit"].items():
        print(f"  {k} 人局 {a['games']} 局，每人出场 {a['appear_min']}–{a['appear_max']}，两两交手 {a['meet_min']}–{a['meet_max']}")


def play(game_path, commands, g, replay_dir):
    Game = load_game(game_path)
    if "track" in g:
        Game = partial(Game, track=g["track"])
    elif hasattr(Game, "legacy_circuits"):
        tracks = Game.legacy_circuits
        Game = partial(Game, track=tracks[g["map_seed"] % len(tracks)])
    if "designs" in g:
        Game = partial(Game, designs=g["designs"])
    t = time.time()
    result, replay = core.run_match(Game, [commands[n] for n in g["seats"]], g["seats"], g["map_seed"],
                                    record=replay_dir is not None)
    if replay is not None:
        path = Path(replay_dir) / f"{g['id']}.json.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(replay, f, ensure_ascii=False, separators=(",", ":"))
    if result["match_wall_exceeded"]:
        raise RuntimeError(f"比赛 {g['id']} 超过整场墙钟，保留回放，不计分")
    return {"id": g["id"], "size": g["size"], "map_seed": g["map_seed"], "seats": g["seats"],
            "score": result["score"], "turns": result.get("turns"), "seconds": round(time.time() - t, 2),
            "faults": {b["name"]: b["dead"] or len(b["faults"]) for b in result["bots"] if b["faults"] or b["dead"]},
            "limits": result["limits"], "match_wall_exceeded": result["match_wall_exceeded"],
            "max_ms": {b["name"]: b["max_ms"] for b in result["bots"]},
            "total_cpu_ms": {b["name"]: b["total_cpu_ms"] for b in result["bots"]},
            "timeouts": {b["name"]: b["timeouts"] for b in result["bots"]},
            "stats": result.get("stats")}


def read_results(path, games, *, allow_missing=False):
    # 续跑与计分共用同一份赛程校验。 Resume and rating must agree on completed games.
    scheduled = {game["id"]: game for game in games}
    if len(scheduled) != len(games):
        raise SystemExit(f"{path.parent} 赛程中存在重复局号")
    if allow_missing and not path.exists():
        return
    seen = set()
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            where = f"{path} 第 {number} 行"
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{where} 结果不完整或格式错误") from exc
            key = row.get("id") if isinstance(row, dict) else None
            game = scheduled.get(key) if isinstance(key, str) else None
            if not game or any(row.get(k) != game[k] for k in ("size", "map_seed", "seats")):
                raise SystemExit(f"{where} 与冻结赛程不符")
            if key in seen:
                raise SystemExit(f"{where} 重复记录比赛 {key}")
            scores = row.get("score")
            if (not isinstance(scores, list) or len(scores) != game["size"] or
                    not all(type(s) is int or (type(s) is float and math.isfinite(s)) for s in scores)):
                raise SystemExit(f"{where} 分数无效")
            seen.add(key)
            yield row


def run(out, workers):
    out = Path(out)
    with tournament_writer(out):
        _run_locked(out, workers)


def _run_locked(out, workers):
    doc = json.loads((out / "赛程.json").read_text(encoding="utf-8"))
    done_file = out / "结果.jsonl"
    done = set()
    prefix = ""
    for row in read_results(done_file, doc["games"], allow_missing=True):
        if row.get("limits") != core.budget.policy(seats=row["size"]):
            raise SystemExit("已有比赛采用不同计时规则，请用新目录排赛。")
        done.add(row["id"])
    if done_file.exists():
        # 最后一条完整记录可能缺少换行。 Keep an unterminated final record separate on resume.
        with done_file.open("rb") as stream:
            if stream.seek(0, os.SEEK_END):
                stream.seek(-1, os.SEEK_END)
                if stream.read(1) not in (b"\r", b"\n"):
                    prefix = "\n"
    todo = [g for g in doc["games"] if g["id"] not in done]
    if doc.get("limits", core.budget.policy()) != core.budget.policy():
        raise SystemExit("赛程时限与当前裁判不同，请用新目录排赛。")
    print(f"共 {len(doc['games'])} 局，已完成 {len(done)}，本次运行 {len(todo)}，并发 {workers}", flush=True)
    if not todo and done:
        return
    # 开赛前在主进程里统一编译一次
    build = Path(doc.get("build_dir") or out / "build")
    commands = {}
    for name, path in doc["players"].items():
        try:
            commands[name] = core.command_for(path, build)
        except RuntimeError as exc:
            raise SystemExit(f"{name}：{exc}")
    print(f"已编译 {len(commands)} 个程序，放在 {build}", flush=True)
    start = time.monotonic()
    # 工作进程只写本轮暂存区，只有持锁的调度器能发布回放。 Only the lock owner publishes worker output.
    replays = out / "回放"
    if doc["replays"]:
        replays.mkdir(exist_ok=True)
    staging = TemporaryDirectory(dir=replays, prefix=".pending-") if doc["replays"] else nullcontext()
    with staging as pending, ProcessPoolExecutor(workers) as pool, done_file.open("a", encoding="utf-8") as f:
        futures = [pool.submit(play, doc["game"], commands, g, pending) for g in todo]
        for i, fut in enumerate(as_completed(futures), 1):
            row = fut.result()
            line = json.dumps(row, ensure_ascii=False, allow_nan=False)
            if pending is not None:
                filename = f"{row['id']}.json.gz"
                (Path(pending) / filename).replace(replays / filename)
            f.write(prefix + line + "\n")
            prefix = ""
            f.flush()
            if i % 25 == 0 or i == len(todo):
                remaining = (len(todo) - i) * (time.monotonic() - start) / i
                print(f"  {len(done) + i}/{len(doc['games'])}  约剩 {remaining / 60:.1f} 分钟", flush=True)


def rate(outs):
    outs = [Path(o).resolve() for o in outs]
    if len(set(outs)) != len(outs):
        raise SystemExit("不能重复计入同一赛事目录")
    out = outs[0]
    rows, names, anchor = [], set(), None
    for o in outs:
        doc = json.loads((o / "赛程.json").read_text(encoding="utf-8"))
        part = list(read_results(o / "结果.jsonl", doc["games"]))
        if len(part) < len(doc["games"]):
            print(f"注意：{o.name} 只完成了 {len(part)}/{len(doc['games'])} 局，以下为中途成绩。")
        if anchor not in (None, doc["anchor"]):
            raise SystemExit("合并计分的几个赛事目录，基准必须相同")
        anchor = doc["anchor"]
        rows += [r for r in part if not r.get("match_wall_exceeded")]
        names |= {bt.base(n) for n in doc["players"]}
    if not rows:
        raise SystemExit("没有可计分的完整比赛。")
    if any(r.get("limits") != rows[0].get("limits") for r in rows) and not all(
            r.get("limits")==core.budget.policy(seats=r["size"]) for r in rows):
        raise SystemExit("不同计时规则的赛事请分别计分。")
    names = sorted(names)
    doc = {"anchor": anchor}
    ci, per_size = bt.rate(rows, names, doc["anchor"])
    order = sorted(names, key=lambda n: -ci[n][0])
    sizes = sorted(per_size)
    lines = ["| 名次 | 选手 | 实力值 | 95% 区间 | " + " | ".join(f"{k}人" for k in sizes) + " | 故障局 |",
             "|---:|---|---:|---|" + "---:|" * len(sizes) + "---:|"]
    faults = {n: sum(1 for r in rows if any(bt.base(f) == n for f in r["faults"])) for n in names}
    rank = 0
    for n in order:
        if n != doc["anchor"]:
            rank += 1
        v, lo, hi = ci[n]
        lines.append(f"| {'—' if n == doc['anchor'] else rank} | {n} | {v:.0f} | {lo:.0f} ~ {hi:.0f} | " +
                     " | ".join(f"{per_size[k][n]:.0f}" for k in sizes) + f" | {faults[n]} |")
    text = (f"# 成绩\n\n{len(rows)} 局。实力值以{doc['anchor']}为 0，强 10 倍记 +400；各人数等权；"
            f"区间按地图重抽样 200 次。\n\n" + "\n".join(lines) + "\n")
    (out / "成绩.md").write_text(text, encoding="utf-8")
    (out / "成绩.json").write_text(json.dumps({"ratings": ci, "per_size": per_size}, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    print(text)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("config"); p.add_argument("out")
    p = sub.add_parser("run"); p.add_argument("out"); p.add_argument("--workers", type=int, default=4)
    p = sub.add_parser("rate"); p.add_argument("out", nargs="+")
    a = ap.parse_args()
    if a.cmd == "plan":
        plan(a.config, a.out)
    elif a.cmd == "run":
        run(a.out, a.workers)
    else:
        rate(a.out)


if __name__ == "__main__":
    main()
