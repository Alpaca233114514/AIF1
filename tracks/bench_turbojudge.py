"""Compare two local Grip-20 judges with the bundled driver, then replay its actions."""
import argparse
from contextlib import nullcontext
import json
from statistics import median
from time import perf_counter

from direct import DirectQ
from drivers.free import Driver
from game import RIGID
from grip20.weather import WeatherRace
from turbojudge import accelerated
from workshop import PRESETS


def race(seats=4, mode="short", track="shanghai", weather="dry", seed=17, weather_seed=19):
    options = dict(physics=RIGID, track=track,
                   designs=[PRESETS[i % len(PRESETS)] for i in range(seats)])
    if mode == "Q":
        return DirectQ(seats, seed, stage="Q", **options)
    return WeatherRace(seats, seed, mode=mode, weather=weather, weather_seed=weather_seed, **options)


def _difference(a, b, path):
    """Describe one mismatch without dumping an entire observation or replay."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key, value in a.items():
            if key not in b:
                return f"{path}.{key} missing from accelerated result"
            if value != b[key]:
                return _difference(value, b[key], f"{path}.{key}")
        for key in b:
            if key not in a:
                return f"{path}.{key} missing from reference"
    elif isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return f"{path} lengths {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return _difference(x, y, f"{path}[{i}]")
    return f"{path} {repr(a)[:80]} != {repr(b)[:80]}"


def check(reference, candidate, ticks):
    """Drive once, feeding identical replies to both judges. Return the action tape."""
    drivers = {}
    tape = []
    with accelerated(candidate, strict=True) as fast:
        while not reference.done and (not ticks or reference.turn < ticks):
            turn = reference.turn
            commands, original, native = {}, {}, {}
            for seat in range(len(reference.cars)):
                if reference.driver_active(seat) != candidate.driver_active(seat):
                    raise AssertionError(f"driver_active differs at turn {turn}, seat {seat}")
                if not reference.driver_active(seat):
                    continue
                wire = reference.encode(seat)
                other = candidate.encode(seat)
                if wire != other:
                    prefix = next((i for i, (x, y) in enumerate(zip(wire, other)) if x != y),
                                  min(len(wire), len(other)))
                    raise AssertionError(f"observation differs at turn {turn}, seat {seat}, offset {prefix}")
                obs = json.loads(wire)
                if seat not in drivers:
                    drivers[seat] = Driver(obs)
                line = commands[seat] = drivers[seat].command(obs)
                original[seat] = reference.decode(seat, line)
                native[seat] = candidate.decode(seat, line)
                if original[seat] != native[seat]:
                    raise AssertionError(f"action differs at turn {turn}, seat {seat}")
            tape.append(commands)
            expected = reference.step(original)
            actual = candidate.step(native)
            # Grip enters the next physics step before its rounded wire value can change.
            tyres = zip(reference.rubber, candidate.rubber, strict=True)
            for seat, (left, right) in enumerate(tyres):
                if left.grip != right.grip:
                    detail = _difference(left.grip, right.grip, f"rubber[{seat}].grip")
                    raise AssertionError(f"after turn {turn}, {detail}")
            if expected != actual:
                raise AssertionError(f"after turn {turn}, " + _difference(expected, actual, "frame"))
            if reference.done != candidate.done:
                raise AssertionError(f"completion differs after turn {turn}")
            if reference.stewards.tickets != candidate.stewards.tickets:
                detail = _difference(reference.stewards.tickets, candidate.stewards.tickets, "tickets")
                raise AssertionError(f"after turn {turn}, {detail}")
        if reference.result() != candidate.result():
            raise AssertionError("result differs")
    if reference.frame() != candidate.frame():
        raise AssertionError("frame differs after removing hooks")
    return tape, fast.stats


def measure(game, tape, native, result):
    """Time only observation, action parsing and step. Exclude startup and strategy."""
    with accelerated(game, strict=True) if native else nullcontext():
        start = perf_counter()
        for commands in tape:
            orders = {}
            for seat, line in commands.items():
                game.encode(seat)
                orders[seat] = game.decode(seat, line)
            game.step(orders)
        elapsed = perf_counter() - start
        if game.result() != result:
            raise AssertionError("timed replay diverged from the reference")
    return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seats", type=int, choices=range(1, 13), default=4)
    parser.add_argument("--mode", choices=["short", "gp", "Q"], default="short")
    parser.add_argument("--track", default="shanghai")
    parser.add_argument("--weather", choices=["dry", "rain", "showers"], default="dry")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--weather-seed", type=int, default=19)
    parser.add_argument("--ticks", type=int, default=300, help="0 runs a full session")
    parser.add_argument("--repeat", type=int, default=3, help="0 verifies parity without timing")
    args = parser.parse_args()
    if args.ticks < 0 or args.repeat < 0:
        parser.error("ticks and repeat must be nonnegative")
    if args.mode == "Q" and args.weather != "dry":
        parser.error("DirectQ does not accept a weather setting")

    def create():
        return race(args.seats, args.mode, args.track, args.weather, args.seed, args.weather_seed)

    reference = create()
    tape, stats = check(reference, create(), args.ticks)
    result = reference.result()
    print(f"Parity OK | profile={stats['profile']} track={args.track} mode={args.mode} "
          f"weather={args.weather} seats={args.seats} turns={len(tape)} done={reference.done}")
    print(f"Native observations={stats['encode_seat']} fused steps={stats['fused_fast']} "
          f"pit integrations={stats['pit_integrate']}")
    if not args.repeat:
        return
    timings = {False: [], True: []}
    for i in range(args.repeat):
        for native in ((True, False) if i % 2 else (False, True)):
            timings[native].append(measure(create(), tape, native, result))
    slow, fast = median(timings[False]), median(timings[True])
    print(f"Judge only | median of {args.repeat} fixed-action replays | "
          f"original={slow:.3f}s turbo={fast:.3f}s ratio={slow/fast:.2f}x")


if __name__ == "__main__":
    main()
