"""Offline Grip-20 upset tests. Run with paths to trusted compiled drivers."""
import argparse
import json
import math
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from direct import DirectRace
from workshop import PRESETS

SUITES = {
    "fit": ([("miami", 705), ("miami", 749), ("monza", 2100), ("monza", 480)],
            [-2.1, -1.55, -1.1, 1.1, 1.55, 2.1]),
    "audit": ([("shanghai", 440), ("monza", 2040), ("miami", 692), ("barcelona", 600),
               ("silverstone", 680), ("spa", 510)], [-1.95, -1.45, 1.45, 1.95]),
    "confirm": ([("miami", 719), ("monza", 2085), ("barcelona", 735), ("spa", 430),
                 ("monaco", 315), ("suzuka", 810)], [-1.85, -1.2, 1.2, 1.85]),
    "holdout": ([("miami", 732), ("monza", 2118), ("spa", 376), ("suzuka", 620),
                 ("shanghai", 380), ("silverstone", 920)], [-2., -1.35, 1.35, 2.]),
}


def probe(case):
    driver, track, station, impulse = case
    race = DirectRace(1, 42, [PRESETS[0]], track=track, mode="short", physics="grip-20")
    race.sample_stride = 0
    car = race.cars[0]
    start = None
    peak = offset = 0.
    outside = 0
    with subprocess.Popen([driver], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            while not race.done and race.turn < 1600:
                if not race.driver_active(0):
                    break
                obs = race.observe(0)
                proc.stdin.write(json.dumps(obs, separators=(",", ":")).encode() + b"\n")
                proc.stdin.flush()
                action = race.decode(0, proc.stdout.readline().decode())
                if start is None and car["s"] >= station:
                    start = race.turn
                    # 指令提交后施加一次扰动，下一步才能观测。 One tick of reaction latency.
                    car["yaw_rate"] += impulse
                    car["lateral_v"] -= .8 * impulse
                race.step({0: action})
                if start is not None:
                    peak = max(peak, abs(car["yaw"]))
                    offset = max(offset, abs(car["left"]))
                    outside += abs(car["left"]) > race.half_width(car["s"]) + car["width"]/2
                    if race.turn - start >= 100:
                        break
        finally:
            proc.stdin.close()
            proc.wait(timeout=5)
    if start is None or proc.returncode:
        raise RuntimeError(f"Incomplete trial {case}")
    return dict(driver=driver.name, track=track, station=station, impulse=impulse,
                spin=peak >= math.pi/2, yaw_deg=round(math.degrees(peak), 2),
                peak_offset=round(offset, 2), damage=round(car["aero_damage"], 5),
                outside_ticks=outside, final_speed=round(car["v"], 2),
                final_yaw=round(math.degrees(car["yaw"]), 2), ticks=race.turn-start, flag=car["flag"], reason=car["reason"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drivers", nargs="+", type=Path)
    parser.add_argument("--suite", choices=SUITES, default="fit")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    sites, kicks = SUITES[args.suite]
    cases = [(d.resolve(), t, s, k) for d in args.drivers for t, s in sites for k in kicks]
    with ProcessPoolExecutor(args.jobs) as pool:
        for result in pool.map(probe, cases):
            print(json.dumps(result), flush=True)
