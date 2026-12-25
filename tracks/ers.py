"""Grip-20 race ERS. Line timing uses the final committed vehicle trajectories."""
from race_control import running

VERSION = "ers-1"
GAP_MS = 1000
CHASE_MS = 2000


class RaceERS:
    def __init__(self, game):
        self.line = game.checkpoints[-3]["s"]
        n = len(game.cars)
        self.seen = [-1]*n
        self.pending = [False]*n
        self.eligible = [False]*n
        self.chasing = [False]*n
        self.next_chase = [False]*n
        self.last = None

    def header(self):
        return dict(version=VERSION, detection_m=self.line, activation_m=0, gap_ms=GAP_MS, chase_ms=CHASE_MS)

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

    def update(self, g, previous):
        events = []
        enabled = self.enabled(g)
        if not enabled:
            self.last = None
        for i,(old,c) in enumerate(zip(previous,g.cars)):
            if not enabled or not self.racing(c) or not self.racing(old):
                self.pending[i] = self.eligible[i] = False
                self.next_chase[i] = self.chasing[i] = False
                if self.last and self.last[1] == i:
                    self.last = None
                continue
            lap = old["completed"]
            line = lap*g.length+self.line
            if old["s"] < line <= c["s"] and lap > self.seen[i]:
                self.seen[i] = lap
                events.append(((line-old["s"])/(c["s"]-old["s"]),i))
            if c["completed"] > lap:
                self.chasing[i], self.next_chase[i] = self.next_chase[i], False
                self.eligible[i], self.pending[i] = self.pending[i], False

        # 同一步按实际过线时刻判定。 Resolve simultaneous ticks independently of grid order.
        for fraction,i in sorted(events):
            us = round((g.turn+fraction)*100000)
            gap = us-self.last[0] if self.last and self.last[1] != i else 0
            self.pending[i] = 0 < gap < GAP_MS*1000
            self.next_chase[i] = GAP_MS*1000 <= gap < CHASE_MS*1000
            self.last = us,i

        for i,c in enumerate(g.cars):
            c["attack_ticks"] = int(self.eligible[i])

    def chase(self, g, i):
        return self.chasing[i] and self.enabled(g) and self.racing(g.cars[i])

    def mode(self, g, i, cmd):
        available = self.available(g,i)
        mode = cmd.get("ers")
        if mode is None:
            mode = (3 if available else 2) if cmd.get("boost") else 0
        if mode == 3 and not available:
            mode = 2
        return mode
