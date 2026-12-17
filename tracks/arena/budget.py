"""AIF1 local judging policy. All budgets are in milliseconds or bytes."""
import ctypes
import functools
import sys
import time

FIRST_MS = 1000
STEP_MS = 10
MATCH_MS = 10_000
MAX_TIMEOUTS = 20
FIRST_WALL_MS = 5000
STEP_WALL_MS = 3000
MATCH_WALL_MS = 35_000
MAX_LINE = 1000
MAX_STDOUT = 8 * 1024 * 1024
MAX_STDERR = 16_384
MULTI_LIMITS = {"short": (13000, 120000), "gp": (80000, 600000)}


def driver_wall_ms(cpu):
    return {13000: 40_000, 80000: 200_000}.get(cpu,15_000)


def policy(live=False, mode=None, seats=1):
    if mode not in (None,"sprint") and mode not in MULTI_LIMITS:
        raise ValueError(f"unknown race mode: {mode}")
    cpu, wall = MULTI_LIMITS.get(mode,(MATCH_MS,MATCH_WALL_MS))
    # More cars require more integrations, observations and contact pairs.
    # The individual CPU and response limits do not grow with the grid.
    if mode in ("short","gp"):
        wall += max(0,seats-2)*driver_wall_ms(cpu)
    else:
        wall += max(0,seats-8)*5_000
    return dict(driver_wall_ms=driver_wall_ms(cpu), first_ms=FIRST_MS, step_ms=STEP_MS, match_ms=cpu,
                max_timeouts=MAX_TIMEOUTS, first_wall_ms=FIRST_WALL_MS,
                step_wall_ms=STEP_WALL_MS, match_wall_ms=None if live else wall,
                max_line=MAX_LINE, max_stdout=MAX_STDOUT, max_stderr=MAX_STDERR)


def _cycles(query, handle):
    ticks = ctypes.c_uint64()
    if not query(ctypes.c_void_p(handle), ctypes.byref(ticks)):
        raise ctypes.WinError()
    return ticks.value


@functools.lru_cache(maxsize=1)
def _cycles_per_ms():
    # 取忙循环最快样本，减少抢占影响。 Calibrate a busy thread, excluding preempted samples.
    kernel = ctypes.windll.kernel32
    thread = kernel.GetCurrentThread()
    rates = []
    for _ in range(5):
        start = time.perf_counter_ns()
        before = _cycles(kernel.QueryThreadCycleTime, thread)
        while time.perf_counter_ns() - start < 4_000_000:
            pass
        delta = _cycles(kernel.QueryThreadCycleTime, thread) - before
        rates.append(delta * 1e6 / (time.perf_counter_ns() - start))
    if max(rates) <= 0:
        raise OSError("Windows CPU cycle counter unavailable")
    return max(rates)


def process_clock(proc):
    """Return the clock name and a cumulative child CPU millisecond reader."""
    if sys.platform == "win32":
        rate = _cycles_per_ms()
        query = ctypes.windll.kernel32.QueryProcessCycleTime
        return "windows_cycles_estimate", lambda: _cycles(query, int(proc._handle)) / rate
    if sys.platform.startswith("linux"):
        clock = ctypes.c_int()
        err = ctypes.CDLL(None).clock_getcpuclockid(proc.pid, ctypes.byref(clock))
        if err:
            raise OSError(err, "clock_getcpuclockid failed")
        return "linux_process_cpu", lambda: time.clock_gettime_ns(clock.value) / 1e6
    if sys.platform == "darwin":
        lib = ctypes.CDLL("/usr/lib/libproc.dylib")
        # PROC_PIDTASKINFO 的前四项为内存和 CPU 纳秒数。 Task info starts with sizes and CPU times.
        info = (ctypes.c_uint64 * 12)()
        def read():
            if lib.proc_pidinfo(proc.pid, 4, 0, ctypes.byref(info), ctypes.sizeof(info)) < 32:
                raise OSError("proc_pidinfo failed")
            return (info[2] + info[3]) / 1e6
        return "macos_task_cpu", read
    raise OSError("Unsupported process CPU clock on " + sys.platform)
