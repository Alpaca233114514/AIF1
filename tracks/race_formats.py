"""Race formats shared by the CLI, simulation, standings and recorder."""
from dataclasses import dataclass

from arena import recording


@dataclass(frozen=True)
class RaceFormat:
    laps: int | None
    points: tuple[int, ...]
    replay_stride: int = recording.FULL

    @property
    def multi(self):
        return self.laps != 1


SHORT_POINTS = (8, 7, 6, 5, 4, 3, 2, 1)
FORMATS = {
    "sprint": RaceFormat(1, SHORT_POINTS),
    "short": RaceFormat(12, SHORT_POINTS),
    # 全程圈数由赛道长度决定。 Full-distance laps depend on the circuit.
    "gp": RaceFormat(None, (25, 18, 15, 12, 10, 8, 6, 4, 2, 1), recording.COMPACT),
}


def short_laps(track):
    return 4 if track=="nordschleife" else FORMATS["short"].laps


def race_format(mode):
    try:
        return FORMATS[mode]
    except KeyError as exc:
        raise ValueError(f"unknown race mode: {mode}") from exc
