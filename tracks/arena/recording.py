"""Replay sampling shared by live races, batch runs and verification."""

FULL = 1
ACTIONS_ONLY = 0
COMPACT = 10
STRIDES = (ACTIONS_ONLY, FULL, COMPACT)


def sample_turn(turn, done, stride):
    return done or (stride != ACTIONS_ONLY and turn % stride == 0)


class Recorder:
    def __init__(self, game, names, *, actions_only=False):
        self.stride = ACTIONS_ONLY if actions_only else getattr(game, "replay_stride", FULL)
        if self.stride not in STRIDES:
            raise ValueError("unsupported replay stride")
        frames = [game.frame()] if hasattr(game, "frame") else []
        self.doc = dict(header=game.header(), names=list(names), frames=frames)
        if self.stride != FULL:
            self.doc.update(actions=[], stride=self.stride)
        self.latest = None

    def append(self, frame, turn, done):
        if self.stride != FULL:
            self.doc["actions"].append(frame["actions"])
        if sample_turn(turn, done, self.stride):
            self.doc["frames"].append(frame)
            self.latest = None
        else:
            self.latest = frame

    def live_snapshot(self):
        # 重连需要最近一帧，不能改变存档的采样位置。 Reconnect without changing the archive stride.
        snapshot = self.doc.copy()
        if self.latest is not None:
            snapshot["frames"] = [*snapshot["frames"], self.latest]
        return snapshot
