"""对战平台核心：编译并启动选手程序，逐回合同时收发，运行单局并保存回放。

所有游戏共用。游戏模块需要提供一个 Game 类：
    Game(n, seed)            n 个参赛方，seed 决定地图
    game.done、game.turn     是否结束、已结算的回合数
    game.encode(i)           发给第 i 方的本回合输入（文本，以换行结尾）
    game.decode(i, line)     把第 i 方的一行回复解析成指令（dict）；格式不对时抛出 ValueError
    game.step(orders)        orders[i] 为第 i 方的指令（缺席为 {}），返回本回合帧（dict）
    game.header()            回放头部：地图等静态信息（dict）
    game.frame()             （可选）当前局面，用作回放的第 0 帧
    game.result()            终局：至少含 "score"（每方得分，越高越好）
    选手 CPU 和墙钟限制见 budget.py。故障步号与观测 turn 一致，从 0 开始。

选手程序可以是 .cpp（自动编译）、可执行文件或 .py。
"""
from __future__ import annotations

import errno
import hashlib
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

if __package__:
    from . import budget, recording
else:
    import budget
    import recording

CXX_FLAGS = ["-std=c++17", "-O2", "-ftemplate-depth=128", "-fconstexpr-depth=128",
             "-Werror=return-type"]
GCC_FLAGS = ["-fconstexpr-ops-limit=10000000", "-fmax-errors=20", "-fno-diagnostics-show-caret"]
MAX_BINARY = 16 * 1024 * 1024


def find_compiler():
    cxx = os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")
    if cxx:
        return cxx
    if os.name == "nt":   # 没加进 PATH 的 w64devkit：仓库根目录下的 tools/，或 C 盘根目录
        here = Path(__file__).resolve()
        for base in [*(p / "tools" for p in here.parents), Path("C:/")]:
            guess = base / "w64devkit" / "bin" / "g++.exe"
            if guess.is_file():
                return str(guess)
    return None


def _compiler_path(path):
    # MinGW's linker can misdecode a non-ASCII absolute checkout path on Windows.
    if os.name=="nt" and path.is_absolute() and not str(path).isascii():
        try:
            return os.path.relpath(path)
        except ValueError:  # source and current directory on different drives
            pass
    return str(path)


def compile_cpp(source, build_dir):
    """编译 C++ 源码，按内容哈希缓存。返回可执行文件路径；失败时抛出 RuntimeError 并附编译器输出。"""
    source = Path(source)
    cxx = find_compiler()
    if not cxx:
        raise RuntimeError("没有找到 C++ 编译器（g++ 或 clang++）")
    raw = source.read_bytes()
    try:
        code = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RuntimeError("源码必须为 UTF-8") from exc
    if len(raw) > 1_048_576 or len(code) > 262_144 or "\0" in code:
        raise RuntimeError("源码超过 262144 字符或 1 MiB，或含 NUL")
    flags = CXX_FLAGS.copy()
    if sys.platform != "darwin":
        flags += ["-static", "-s"]
    if "clang" not in Path(cxx).name.lower() and sys.platform != "darwin":
        flags += GCC_FLAGS
    digest = hashlib.sha256(raw + " ".join([cxx, *flags]).encode()).hexdigest()[:12]
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    exe = build_dir / f"{source.stem}-{digest}{'.exe' if os.name == 'nt' else ''}"
    if not exe.is_file():
        # 不同赛事可能共享同一缓存。 Isolate linker output until a complete binary can be published.
        with tempfile.TemporaryDirectory(dir=build_dir) as staging:
            tmp = Path(staging) / exe.name
            _build_binary(cxx, flags, source, tmp)
            if not exe.is_file():
                try:
                    os.replace(tmp, exe)
                except PermissionError:
                    # Windows 可能已启动先完成的同版本程序。 A concurrent winner may already be running.
                    if os.name != "nt" or not exe.is_file():
                        raise
    if exe.stat().st_size > MAX_BINARY:
        raise RuntimeError("编译产物超过 16 MiB")
    return exe


def _build_binary(cxx, flags, source, tmp):
    try:
        r = subprocess.run([cxx, *flags, _compiler_path(source), "-o", _compiler_path(tmp)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=90)
    except subprocess.TimeoutExpired:
        raise RuntimeError("编译超过 90 秒")
    if r.returncode != 0:
        raise RuntimeError("编译失败：\n" + (r.stderr or r.stdout)[-3000:])
    if tmp.stat().st_size > MAX_BINARY:
        raise RuntimeError("编译产物超过 16 MiB")


def command_for(program, build_dir):
    p = Path(program)
    if p.suffix.lower() in (".cpp", ".cc", ".cxx"):
        return [str(compile_cpp(p, build_dir).resolve())]
    if p.suffix.lower() in (".py", ".pyc"):
        return [sys.executable, "-X", "utf8", str(p.resolve())]
    return [str(p.resolve())]


class Bot:
    """One persistent local driver. Each CPU interval ends at a complete reply."""

    def __init__(self, command, name, match_ms=None):
        self.match_ms = match_ms or budget.MATCH_MS
        self.name = name
        self.dead = self.clock_name = self.proc = None
        self.faults = []
        self.timeouts = self.stdout_bytes = 0
        self.cpu_ms = 0.
        self.wall_ms = 0.
        self.wall_limit = budget.driver_wall_ms(self.match_ms)
        self.bad_actions = 0
        self.samples = []
        self.stderr = bytearray()
        self.requests = queue.SimpleQueue()
        self.replies = queue.SimpleQueue()
        self.threads = []
        self.dir = tempfile.TemporaryDirectory(prefix="arena_")
        self.launched = time.perf_counter()
        try:
            self.proc = subprocess.Popen(command, cwd=self.dir.name, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.clock_name, self.read_cpu = budget.process_clock(self.proc)
        except OSError as exc:
            self.retire(0, f"无法启动或计时：{exc}")
            return
        for target in (self._exchange, self._read_stderr):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.threads.append(thread)

    def _exchange(self):
        # 写管道也可能阻塞，裁判线程独立守时。 Cover blocked writes as well as reads.
        while (data := self.requests.get()) is not None:
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
                buf = bytearray()
                error = None
                while True:
                    chunk = self.proc.stdout.read1(budget.MAX_LINE + 2)
                    if not chunk:
                        error = "进程退出或未完整输出一行"
                        break
                    self.stdout_bytes += len(chunk)
                    buf.extend(chunk)
                    if self.stdout_bytes > budget.MAX_STDOUT:
                        error = "标准输出超过整局上限"
                        break
                    if b"\n" in chunk:
                        if buf.find(b"\n") != len(buf)-1:
                            error = "每步只能输出一行"
                        buf = buf[:-1].removesuffix(b"\r")
                        break
                    if len(buf) > budget.MAX_LINE + int(buf.endswith(b"\r")):
                        break
                if len(buf) > budget.MAX_LINE:
                    error = f"单行输出超过 {budget.MAX_LINE} 字节"
                arrived = time.perf_counter()
                cpu = self.read_cpu()
                self.replies.put((arrived, cpu, bytes(buf), error))
                if error:
                    return
            except (OSError, ValueError) as exc:
                self.replies.put((time.perf_counter(), self.cpu_ms, b"", f"进程通信或计时失败：{exc}"))
                return

    def _read_stderr(self):
        try:
            while chunk := self.proc.stderr.read1(4096):
                self.stderr.extend(chunk[:budget.MAX_STDERR-len(self.stderr)])
        except (OSError, ValueError):
            pass

    def send(self, text):
        if self.dead:
            return
        first = not self.samples
        start = self.launched if first else time.perf_counter()
        self.sent = start
        remaining = self.wall_limit-self.wall_ms
        step = budget.FIRST_WALL_MS if first else budget.STEP_WALL_MS
        self.wall_reason = "driver_wall_limit" if remaining<=step else "wall_timeout"
        self.deadline = start + min(step,remaining)/1000
        self.requests.put(text.encode("utf-8"))

    def receive(self, turn, match_deadline):
        if self.dead:
            return None
        end = min(self.deadline, match_deadline)
        cpu = self.cpu_ms
        while True:
            # 接近整局 CPU 上限时，即使没有回复也复查。 Recheck the total even if the bot stalls.
            remaining = max(0., end-time.perf_counter())
            try:
                arrived, cpu, raw, error = self.replies.get(
                    timeout=min(remaining, max(.001, (self.match_ms-cpu)/1000)))
                break
            except queue.Empty:
                if time.perf_counter() >= end:
                    if end == self.deadline:
                        self.wall_ms += (self.deadline-self.sent)*1000
                        self.retire(turn,self.wall_reason)
                    return None
                try:
                    cpu = self.read_cpu()
                except (OSError, ValueError) as exc:
                    return self.retire(turn, f"CPU 计时失败：{exc}")
                if cpu > self.match_ms:
                    self.cpu_ms = cpu
                    return self.retire(turn, "match_cpu_limit")
        if arrived > end:
            if end == self.deadline:
                self.wall_ms += (self.deadline-self.sent)*1000
                self.retire(turn,self.wall_reason)
            return None
        self.wall_ms += max(0.,arrived-self.sent)*1000
        if error:
            return self.retire(turn, error)
        if cpu < self.cpu_ms:
            return self.retire(turn, "CPU 计时异常")
        used = cpu - self.cpu_ms
        self.cpu_ms = cpu
        self.samples.append(used)
        if cpu > self.match_ms:
            return self.retire(turn, "match_cpu_limit")
        limit = budget.FIRST_MS if turn == 0 else budget.STEP_MS
        if used > limit:
            self.timeouts += 1
            self.faults.append((turn, f"cpu_timeout {used:.3f} ms > {limit} ms"))
            if self.timeouts >= budget.MAX_TIMEOUTS:
                self.dead = "too_many_timeouts"
                self.close()
            return None
        return raw.decode("utf-8", errors="replace")

    def retire(self, turn, reason):
        self.dead = reason
        self.faults.append((turn, reason))
        self.close()

    def close(self):
        p = self.proc
        if p is not None:
            self.requests.put(None)
            if p.poll() is None:
                p.kill()
            p.wait()
            for thread in self.threads:
                thread.join()
            p.stdout.close()
            p.stderr.close()
            try:
                p.stdin.close()
            except OSError as exc:
                # close() may retry a buffered write after the driver has already exited.
                if not (isinstance(exc, BrokenPipeError) or
                        (os.name == "nt" and exc.errno == errno.EINVAL)):
                    raise
            self.proc = None
        self.dir.cleanup()

    def report(self):
        steps = sorted(self.samples[1:])
        return dict(name=self.name, response_wall_ms=round(self.wall_ms,3), dead=self.dead, faults=self.faults, cpu_clock=self.clock_name,
                    first_ms=round(self.samples[0], 3) if self.samples else None,
                    avg_ms=round(sum(steps)/max(1, len(steps)), 3),
                    p99_ms=round(steps[(99*len(steps)-1)//100], 3) if steps else None,
                    max_ms=round(max(steps, default=0), 3), total_cpu_ms=round(self.cpu_ms, 3),
                    timeouts=self.timeouts, stdout_bytes=self.stdout_bytes,
                    stderr=self.stderr.decode("utf-8", errors="replace"))


def play_turn(game, bots, orders, humans=0, match_deadline=float("inf")):
    """Use the same input frame, timing and fault handling in live and batch races."""
    turn = game.turn
    active = [(i,bot) for i,bot in enumerate(bots,humans)
              if not hasattr(game,"driver_active") or game.driver_active(i)]
    # Serialize the whole grid before starting any response clock. Otherwise
    # early seats pay for the judge encoding the following seats on every tick.
    requests = [(bot,game.encode(i)) for i,bot in active if not bot.dead]
    for bot,message in requests:
        bot.send(message)
    faults = []
    for i, bot in active:
        line = bot.receive(turn, match_deadline)
        if line is not None:
            try:
                orders[i] = game.decode(i, line)
            except ValueError as exc:
                bot.faults.append((turn, f"bad_action: {str(exc)[:150]}"))
                bot.bad_actions += 1
                if bot.bad_actions>=budget.MAX_TIMEOUTS:
                    bot.dead = "too_many_bad_actions"
                    bot.close()
        if bot.faults and bot.faults[-1][0] == turn:
            faults.append(dict(team=i, reason=bot.faults[-1][1]))
    # 整局截止时不结算半步。 Discard the entire incomplete tick at the match deadline.
    if time.perf_counter() >= match_deadline:
        return None
    for i,bot in active:
        if bot.dead and hasattr(game,"retire"):
            game.retire(i)
    frame = game.step(orders)
    if faults:
        frame["faults"] = faults
    return frame


def replay_result(result):
    # 分享回放时不附带车手调试输出。 Keep driver diagnostics out of shareable replays.
    return {**result, "bots": [{k: v for k, v in bot.items() if k != "stderr"} for bot in result["bots"]]}


def run_match(game_cls, commands, names, seed, record=True):
    if len(names) != len(commands):
        raise ValueError("one driver name per command required")
    game = game_cls(len(commands), seed)
    multi = getattr(game, "multi", False)
    recorder = recording.Recorder(game, names, actions_only=multi and record=="actions") if record else None
    if multi:
        game.sample_stride = recorder.stride if recorder else recording.ACTIONS_ONLY
    bots = []
    start = time.perf_counter()
    limits = budget.policy(mode=getattr(game,"mode",None),seats=len(commands))
    deadline = start + limits["match_wall_ms"] / 1000
    try:
        for cmd, name in zip(commands, names):
            bots.append(Bot(cmd, name,limits["match_ms"]))
        while not game.done and time.perf_counter() < deadline:
            frame = play_turn(game, bots, {}, match_deadline=deadline)
            if frame is None:
                break
            if recorder:
                recorder.append(frame, game.turn, game.done)
        elapsed = time.perf_counter() - start
    finally:
        for bot in bots:
            bot.close()
    result = game.result()
    result.update(seed=seed, names=list(names), bots=[b.report() for b in bots],
                  limits=limits, wall_ms=round(elapsed*1000, 3), match_wall_exceeded=not game.done)
    if not recorder:
        return result, None
    recorder.doc["result"] = replay_result(result)
    return result, recorder.doc


def save_replay(replay, path, viewer=None):
    """保存回放 JSON；给出 viewer 模板时，另存一份可双击打开的 HTML。"""
    import json
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(replay, ensure_ascii=False, separators=(",", ":"))
    path.with_suffix(".json").write_text(raw, encoding="utf-8")
    if viewer:
        html = Path(viewer).read_text(encoding="utf-8").replace("/*__REPLAY__*/null", raw.replace("</", "<\\/"))
        path.with_suffix(".html").write_text(html, encoding="utf-8")
