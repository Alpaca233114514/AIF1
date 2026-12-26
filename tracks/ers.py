"""Grip-20 race ERS. Line timing uses the final committed vehicle trajectories."""
from race_control import running

LEGACY_VERSION = "ers-1"
VERSION = "ers-3"
DUAL_ZONE_VERSIONS = ("ers-2", VERSION)
GAP_MS = 1000
CHASE_MS = 2000
FIRST_ACTIVE_TURN = 250
OVERTAKE_BONUS_KJ = 500.0
CHASE_BONUS_KJ = 200.0


class RaceERS:
    def __init__(self, game, version=VERSION):
        if version not in (LEGACY_VERSION, *DUAL_ZONE_VERSIONS):
            raise ValueError(f"unsupported ERS version: {version}")
        self.version = version
        self.line = game.checkpoints[-3]["s"]
        if version in DUAL_ZONE_VERSIONS:
            mid = round(game.length * 0.5, 2)
            self.lines = sorted(set((mid, self.line)))
        else:
            self.lines = [self.line]
        n = len(game.cars)
        self.seen = [(-1, -1)] * n if version in DUAL_ZONE_VERSIONS else [-1] * n
        self.pending = [False] * n
        self.eligible = [False] * n
        self.chasing = [False] * n
        self.next_chase = [False] * n
        self.last = None
        self.history = [[] for _ in self.lines]
        self.lap_bonus = [(-1, 0.0)] * n

    def header(self):
        base = dict(version=self.version, detection_m=self.line, activation_m=0,
                    gap_ms=GAP_MS, chase_ms=CHASE_MS)
        if self.version in DUAL_ZONE_VERSIONS:
            base.update(detection_zones=self.lines, first_active_turn=FIRST_ACTIVE_TURN,
                        overtake_bonus_kj=OVERTAKE_BONUS_KJ, chase_bonus_kj=CHASE_BONUS_KJ)
        return base

    def detection_distance(self, s, length):
        if self.version == LEGACY_VERSION:
            return (self.line - s) % length
        return min((pos - s) % length for pos in self.lines)

    @staticmethod
    def enabled(g):
        film = getattr(g, "film", None)
        return not g.control.vsc and not (film and (any(film.rain) or film.average >= .1))

    @staticmethod
    def racing(c):
        return (running(c) and c["lane"] == "TRACK" and not c.get("ghost")
                and c["gear"] != -1 and c["race_flag"] == "GREEN")

    def available(self, g, i):
        return self.eligible[i] and self.enabled(g) and self.racing(g.cars[i])

    def _grant_bonus(self, g, i, lap, target_kj):
        # FIA 2026 追击/超车额外充放电额度，每圈封顶且不直接充电池。
        prev_lap, awarded = self.lap_bonus[i]
        if prev_lap != lap:
            awarded = 0.0
        delta = max(0.0, target_kj - awarded)
        if delta > 0.0:
            c = g.cars[i]
            if c.get("allowance_kj") is not None:
                c["allowance_kj"] += delta
            if c.get("recharge_left_kj") is not None:
                c["recharge_left_kj"] += delta
            self.lap_bonus[i] = (lap, awarded + delta)

    def _update_v1(self, g, previous):
        events = []
        enabled = self.enabled(g)
        if not enabled:
            self.last = None
        for i, (old, c) in enumerate(zip(previous, g.cars)):
            if not enabled or not self.racing(c) or not self.racing(old):
                self.pending[i] = self.eligible[i] = False
                self.next_chase[i] = self.chasing[i] = False
                if self.last and self.last[1] == i:
                    self.last = None
                continue
            lap = old["completed"]
            line = lap * g.length + self.line
            if old["s"] < line <= c["s"] and lap > self.seen[i]:
                self.seen[i] = lap
                events.append(((line - old["s"]) / (c["s"] - old["s"]), i))
            if c["completed"] > lap:
                self.chasing[i], self.next_chase[i] = self.next_chase[i], False
                self.eligible[i], self.pending[i] = self.pending[i], False

        # 同一步按实际过线时刻判定。 Resolve simultaneous ticks independently of grid order.
        for fraction, i in sorted(events):
            us = round((g.turn + fraction) * 100000)
            gap = us - self.last[0] if self.last and self.last[1] != i else 0
            self.pending[i] = 0 < gap < GAP_MS * 1000
            self.next_chase[i] = GAP_MS * 1000 <= gap < CHASE_MS * 1000
            self.last = us, i

    def _update_v2(self, g, previous):
        enabled = self.enabled(g)
        if not enabled:
            self.history = [[] for _ in self.lines]
        events = []
        for i, (old, c) in enumerate(zip(previous, g.cars)):
            if not enabled or not self.racing(c) or not self.racing(old):
                self.pending[i] = self.eligible[i] = False
                self.next_chase[i] = self.chasing[i] = False
                continue
            lap = old["completed"]
            ds = c["s"] - old["s"]
            if ds <= 0.:
                continue
            for zi, pos in enumerate(self.lines):
                line = lap * g.length + pos
                if old["s"] < line <= c["s"] and (lap, zi) > self.seen[i]:
                    self.seen[i] = (lap, zi)
                    events.append((zi, (line - old["s"]) / ds, i))

        # 多区段即时判定，跳过已进站或退赛车避免误清零。 Pit-safe per-zone timing.
        for zi, fraction, i in sorted(events, key=lambda e: (e[0], e[1])):
            us = round((g.turn + fraction) * 100000)
            hist = self.history[zi]
            ref_us = None
            for prev_us, prev_i in reversed(hist):
                if prev_i != i and self.racing(g.cars[prev_i]):
                    ref_us = prev_us
                    break
            hist.append((us, i))
            if len(hist) > 16:
                del hist[:-16]
            if g.turn < FIRST_ACTIVE_TURN or ref_us is None:
                self.eligible[i] = self.chasing[i] = False
            else:
                gap = us - ref_us
                self.eligible[i] = 0 < gap < GAP_MS * 1000
                self.chasing[i] = GAP_MS * 1000 <= gap < CHASE_MS * 1000
                cur_lap = g.cars[i]["completed"]
                if self.eligible[i]:
                    self._grant_bonus(g, i, cur_lap, OVERTAKE_BONUS_KJ)
                elif self.chasing[i]:
                    self._grant_bonus(g, i, cur_lap, CHASE_BONUS_KJ)

    def update(self, g, previous):
        if self.version == LEGACY_VERSION:
            self._update_v1(g, previous)
        else:
            self._update_v2(g, previous)
        for i, c in enumerate(g.cars):
            c["attack_ticks"] = int(self.eligible[i])

    def chase(self, g, i):
        return self.chasing[i] and self.enabled(g) and self.racing(g.cars[i])

    def mode(self, g, i, cmd):
        available = self.available(g, i)
        mode = cmd.get("ers")
        if mode is None:
            mode = (3 if available else 2) if cmd.get("boost") else 0
        if mode == 3 and not available:
            mode = 2
        return mode
