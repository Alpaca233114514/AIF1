"""Reject rules outside the tested implementations before installing any hooks."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys


# These files define the step, wire format, ABI and decisions mirrored by the extension.
# Ignore checkout line endings, unrelated documentation, examples and track data.
MODULES = """
arena/budget.py arena/recording.py blue_flags.py blue_pairs.py constructor.py
contacts.py defense.py direct.py duels.py dynamics.py ers.py game.py gearbox.py grand_prix.py
legacy_physics.py physics.py pit.py pit_control.py qualifying.py race_control.py race_formats.py
road_space.py slow_driving.py sporting.py steering.py suspension.py tyres.py weaving.py
grip20/__init__.py grip20/native.py grip20/kernel.cpp grip20/weather.py grip20/contacts3d.py
""".split()

# Profiles describe the rules, not the number of tracks a user installed.
PROFILES = {
    "8e032f2b7b1fb335894773403283856bc06c750ec06c95e412603268f665e019": "main-8d673e6",
    "128349ae95faa41bc5f038de098e1e3a3ab53b56c387ff15e4086e6cbb81d6b4": "contact-review",
    "4766f4258745b1b9a1d7add0863c6fa9afd0cdf8e1621ad420bc6da4264462d4": "rings-0101-r1",
}


def fingerprint(tracks):
    files = MODULES + ["grip20/" + p.name for p in (tracks / "grip20").glob("*.hpp")]
    fingerprint = hashlib.sha256()
    for name in sorted(files):
        data = (tracks / name).read_bytes().replace(b"\r\n", b"\n")
        fingerprint.update(name.encode("utf8") + b"\0" + data + b"\0")
    return fingerprint.hexdigest()


def identify(tracks: Path):
    tracks = tracks.resolve()
    key = fingerprint(tracks)
    if key not in PROFILES:
        raise ValueError(f"Unrecognized Grip-20 sources ({key[:12]}). Use the Python judge.")
    for filename in MODULES:
        if not filename.endswith(".py"):
            continue
        module = filename[:-3].replace("/", ".").removesuffix(".__init__")
        if module in sys.modules:
            origin = getattr(sys.modules[module], "__file__", None)
            if not origin or Path(origin).resolve() != (tracks / filename).resolve():
                raise ValueError("Mixed Grip-20 sources for " + module)
    return PROFILES[key]
