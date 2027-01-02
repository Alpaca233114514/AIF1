"""Timed shared qualifying. Uses GrandPrix traffic, gates and pit handoff."""
from game import GRIP19, VEHICLE_MODEL
from grand_prix import GrandPrix, Q_TYRE_RULE
from race_control import running
import pit

FORMAT = "weekend-1"
STAGES = {"Q": (480, None), "Q1": (1080, 16), "Q2": (900, 10), "Q3": (780, None)}


def stage_plan(n, mode):
    if not 2 <= n <= 22 or mode not in ("short", "gp"):
        raise ValueError("shared weekend requires 2–22 cars and short or gp")
    if mode == "short":
        return ["Q"]
    return (["Q1"] if n > 16 else []) + (["Q2"] if n > 10 else []) + ["Q3"]


COUNTBACK = "second-lap-1"
RELEASE_TICKS = 110
SHORT_RELEASE = {8: RELEASE_TICKS, 12: 100}


def rank_laps(laps, fallback, *, countback=False):
    if countback:
        # 同毫秒比次快有效圈，再按抽签。 Never use queue time to break short Q ties.
        inf = float("inf")
        times = [sorted(a["ms"] for a in attempts if not a["deleted"]) for attempts in laps]
        keys = [(row+[inf,inf])[:2] for row in times]
        return sorted(fallback,key=keys.__getitem__), [row[0] if row else None for row in times]
    best = [None] * len(laps)
    for i, attempts in enumerate(laps):
        best[i] = min(((a["ms"], a["end_us"]) for a in attempts if not a["deleted"]), default=None)
    # 无成绩按上轮，完全同分按抽签席位。 Prior order only breaks no-time ties.
    order = sorted(fallback, key=lambda i: (*best[i], i) if best[i] else (float("inf"),))
    return order, [v[0] if v else None for v in best]


class Qualifying(GrandPrix):
    def __init__(self, n, seed, designs=None, *, track, stage, fallback=None, physics=GRIP19,
                 legacy_limits=False, legacy_finish_review=False, aero_model=None, legacy_timing=False, legacy_clock=True,
                 legacy_release=False, legacy_tyres=False):
        if stage not in STAGES or (stage != "Q" and stage != stage_plan(n, "gp")[0]):
            raise ValueError("人数与排位阶段不符")
        seconds, self.cut = STAGES[stage]
        super().__init__(n, seed, designs, track=track, mode="short" if stage=="Q" else "gp", physics=physics,
                         legacy_limits=legacy_limits,legacy_finish_review=legacy_finish_review,legacy_clock=legacy_clock,
                         aero_model=aero_model,legacy_blue=True)
        self.finish_required = False
        self.countback = stage=="Q" and getattr(self,"direct",False) and not legacy_timing
        # 旧回放没有放行间隔。 Preserve the original queue for unmarked replays.
        spaced = self.countback and self.rigid and not legacy_release
        self.release_ticks = SHORT_RELEASE.get(n, 20) if spaced else 20
        # 冲线后的出界归下一圈，旧回放仍按整步。 Unmarked replays judge the whole tick at once.
        self.line_limits = current = self.rigid and self.vehicle_model == VEHICLE_MODEL
        self.stage = stage
        self.fallback = list(range(n)) if fallback is None else fallback
        if sorted(self.fallback) != list(range(n)):
            raise ValueError("invalid previous order")
        # 北环排位包含完整出场圈。 Allow a full out-lap before the flying lap at T13.
        if track=="nordschleife" and stage=="Q":
            seconds = 720
        self.deadline = seconds * 10
        self.max_ticks = self.deadline + self.lap_ticks
        self.attempts = 2 if stage=="Q" else 3
        self.scale = 1.
        self.queue = []
        self.next_release = 0
        self.lap_log = [[] for _ in self.cars]
        self.free_start = current and not legacy_tyres and not legacy_release
        self.record_tyres = current and legacy_tyres
        self.best_tyres = [None] * n
        self.intent = [1]*n
        self.order, self.best = rank_laps(self.lap_log, self.fallback, countback=self.countback)
        self.shadow = []
        self.close_pairs = {}
        for c in self.cars:
            c.update(lane="GARAGE", s=0., left=pit.offset(self), ghost=True, lap_type="GARAGE",
                     attempts_left=self.attempts, flying_us=None, invalid=None, release_turn=None)

    def header(self):
        return dict(super().header(), qualifying=dict(format=FORMAT, stage=self.stage,
                    seconds=self.deadline//10, attempts=self.attempts, fallback=self.fallback,
                    **({"starting_tyres":"free"} if self.free_start else {}),
                    **({"tyre_snapshot":Q_TYRE_RULE} if self.record_tyres else {}),
                    **({"release_ms":self.release_ticks*100} if self.release_ticks != 20 else {}),
                    **({"line_limits":1} if self.line_limits else {}),
                    **({"tie_break":COUNTBACK} if self.countback else {})))

    def public_frame(self):
        fresh = self.cached is None
        frame = super().public_frame()
        if fresh:
            for rank, i in enumerate(self.order, 1):
                c = self.cars[i]
                frame["cars"][i].update(lap_type=c["lap_type"], best_ms=self.best[i], rank=rank,
                                        attempts_left=c["attempts_left"])
        return frame

    def _observe(self, i, *, include_preview):
        obs = super()._observe(i, include_preview=include_preview)
        q = dict(stage=self.stage, remaining_ms=max(0,self.deadline-self.turn)*100,
                 queue=self.queue[:], next_release_ms=max(0,self.next_release-self.turn)*100,
                 best_ms=self.best[i], rank=self.order.index(i)+1, attempts=self.attempts)
        if self.cut:
            q.update(advance=self.cut, cut_ms=self.best[self.order[self.cut-1]])
        obs["qualifying"] = q
        return obs

    def decode(self, i, line):
        parts = line.split()
        if len(parts) != 5:
            return super().decode(i, line)
        if parts[4] not in ("0","1","2"):
            raise ValueError("qualifying intent must be 0..2")
        return dict(super().decode(i, " ".join(parts[:4])), q=int(parts[4]))

    def prepare(self, active, previous, orders):
        for i, c in enumerate(self.cars):
            if not running(c):
                continue
            cmd = orders.get(i, {})
            intent = cmd.get("q", 1 if cmd else 0)
            self.intent[i] = intent
            if c["lane"]=="GARAGE":
                if intent==1 and i not in self.queue:
                    self.queue.append(i)
                elif intent!=1 and i in self.queue:
                    self.queue.remove(i)
            elif intent==2 and c["flying_us"] is not None:
                self.invalidate(i, "abort")
        self.queue = [i for i in self.queue if running(self.cars[i])]
        if self.queue and self.turn >= self.next_release and self.turn < self.deadline:
            i = self.queue.pop(0)
            choice = orders[i].get("pit",0)
            self.fit(i, choice if choice in (1,2,3) else 1)
            self.cars[i].update(lane="OUT", lap_type="OUT", release_turn=self.turn)
            self.stewards.phase(i, "OUTBOUND")
            self.next_release = self.turn + self.release_ticks
        return super().prepare(active, previous, orders)

    def pit_step(self, i, yellow, trace=None):
        if self.cars[i]["lane"] != "GARAGE":
            super().pit_step(i, yellow, trace)

    def invalidate(self, i, reason):
        c = self.cars[i]
        if c["flying_us"] is not None and not c["invalid"]:
            c.update(invalid=reason, lap_type="COOL")

    def close_lap(self, i, end_us):
        c = self.cars[i]
        start = c["flying_us"]
        if start is not None:
            prev_best = self.best[i]
            ms = (end_us-start+500)//1000
            deleted = c["invalid"]
            self.lap_log[i].append(dict(start_us=start, end_us=end_us,
                ms=ms, deleted=deleted))
            if self.record_tyres and not deleted and (prev_best is None or ms < prev_best):
                t = self.rubber[i]
                self.best_tyres[i] = dict(
                    kind=t.kind,
                    life=[round(x, 6) for x in t.life],
                    overrun=[round(x, 6) for x in t.overrun],
                    damage=[round(x, 6) for x in t.damage],
                    distance=round(t.distance, 3),
                )
            c.update(flying_us=None, invalid=None)
            self.order, self.best = rank_laps(self.lap_log, self.fallback, countback=self.countback)
        if c["lane"]!="TRACK":
            c["lap_type"] = "OUT"
        elif end_us < self.deadline*100000 and self.intent[i]==1 and c["attempts_left"]:
            c.update(flying_us=end_us, lap_type="FLY", attempts_left=c["attempts_left"]-1)
        else:
            c["lap_type"] = "COOL"

    def departure(self, i):
        return self.engine.grid.departures.get(i) if self.line_limits else None

    def left_after_line(self, i):
        # 冲线后才出界，只影响新开的一圈。 The finished lap keeps its time.
        trip = self.departure(i)
        return (trip is not None and any(seat==i for _,seat in self.crossings)
                and trip[0]>self.cars[i]["completed"]*self.length)

    def complete_tick(self, previous, yellow, traces=None):
        super().complete_tick(previous, yellow, traces)
        self.review_traffic(previous, traces)
        for i,c in enumerate(self.cars):
            reasons = traces[i]["reasons"]
            if c["lane"]!="TRACK":
                self.invalidate(i, "pit")
            elif "gate" in reasons:
                self.invalidate(i, "gate")
            elif "track_limits" in reasons and not self.left_after_line(i):
                self.invalidate(i, "track_limits")
            if self.pits[i]["phase"]=="COMMITTED" and c["flying_us"] is None:
                c["lap_type"] = "IN"
        for when,i in self.crossings:
            if running(self.cars[i]):
                self.close_lap(i, round(when*1000000))
                trip = self.departure(i)
                if trip and trip[1]>self.cars[i]["completed"]*self.length:
                    self.invalidate(i, "track_limits")
        for i,c in enumerate(self.cars):
            if not running(c):
                continue
            if ((self.turn+1 >= self.deadline and (c["flying_us"] is None or c["invalid"]))
                    or (not c["attempts_left"] and c["flying_us"] is None)):
                c.update(flag="RETIRED", reason="session_complete", lap_type="DONE", ghost=True)
                self.control.zones.pop(i,None)

    def review_traffic(self, previous, traces):
        # 只保留复核线索，不据此判责。 Proximity and braking are leads, not proof.
        seen = {}
        pairs = getattr(self,"blue_pairs",None)
        for i in self.control.active:
            car = previous[i]
            if car["lap_type"]!="FLY":
                continue
            for j in self.control.active:
                if i==j or (pairs and pairs.mask[i] & (1<<j)):
                    continue
                front = previous[j]
                gap = self.control.gap(front, car)
                if not 0 < gap < 35 or abs(front["left"]-car["left"]) > 2.3:
                    continue
                ticks = seen[i,j] = self.close_pairs.get((i,j),0)+1
                if ticks <= 0:
                    seen[i,j] = -1
                    continue
                contact = "contact" in traces[i]["reasons"]
                if not contact and (ticks<5 or not traces[i].get("brake")):
                    continue
                flag = self.control.vsc or self.control.zone(car["s"]) or self.control.zone(front["s"])
                reason = ("flag" if flag else "both_flying" if front["lap_type"]=="FLY"
                          else "contact_review" if contact else "yield_review")
                self.shadow.append(dict(turn=self.turn+1, seat=i, front=j, reason=reason,
                    s=round(car["s"],3), gap=round(gap,3), ticks=ticks, contact=contact,
                    closing=round(car["v"]-front["v"],3), front_lap=front["lap_type"],
                    brake=traces[i].get("brake",0), lateral=round(front["left"]-car["left"],3)))
                seen[i,j] = -1
        self.close_pairs = seen

    def result(self):
        result = super().result()
        q = dict(order=self.order, best_ms=self.best,
                 attempts=self.lap_log, shadow=self.shadow)
        if self.record_tyres:
            q["best_tyres"] = self.best_tyres
        result["stats"]["qualifying"] = q
        result["score"] = [0 if ms is None else len(self.cars)-self.order.index(i)
                           for i,ms in enumerate(self.best)]
        return result
