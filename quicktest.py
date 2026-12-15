"""Run a one-lap race and verify its replay using only the Python standard library."""
import json
from pathlib import Path
import subprocess
import sys


def main():
    if sys.version_info < (3, 10):
        sys.exit("Formula Meow requires Python 3.10 or later.")
    root = Path(__file__).resolve().parent
    python = [sys.executable, "-X", "utf8"]
    print("Shanghai | 1 lap | attack vs vector", flush=True)
    race = subprocess.run(
        [*python, "tracks/race.py", "--track", "shanghai"],
        cwd=root, stdout=subprocess.PIPE,
    )
    if race.returncode:
        if race.stdout:
            print(race.stdout.decode("utf-8"), file=sys.stderr)
        sys.exit(f"Race failed (exit {race.returncode}).")

    result = json.loads(race.stdout)
    print("Replay:", result["replay"], flush=True)
    cars = result["stats"]["cars"]
    if result["names"] != ["attack", "vector"] or len(cars) != 2:
        sys.exit("Expected both built-in drivers.")
    for name, car in zip(result["names"], cars):
        if car["flag"] != "CHEQUERED" or car["finish"] is None:
            sys.exit(f"{name} did not finish: {car['flag']}")
        print(f"{name:>6}  {car['finish']:.3f} s", flush=True)

    check = subprocess.run([*python, "tracks/verify.py", result["replay"]], cwd=root)
    if check.returncode:
        sys.exit("Replay verification failed.")
    print("PASS - Both drivers finished and the replay matched.")


if __name__ == "__main__":
    main()
