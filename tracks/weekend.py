"""One deterministic grid builder for local races, the ladder and replay audit."""
from collections import Counter
from functools import partial
from random import Random

from arena import core
from game import PLAY_TRACKS, RIGID, VEHICLE_MODEL, physics_for
from direct import ALLOWANCE, ENERGY, DirectQ, VERSION as DIRECT
from grand_prix import Q_TYRE_RULE
from qualifying import FORMAT, STAGES, Qualifying, stage_plan


def locked_q_tyres(report, *, legacy_grid=False):
    """仅复核旧回放。 Reconstruct legacy qualifying tyre locks for replay audit."""
    grid = report["grid"]
    n = len(grid)
    if n < 4:
        return None
    lock_n = min(10, n // 2)
    entries = report["entries"]
    # 先定资格，再按罚退后的席位装胎。 Grid drops must not transfer a tyre lock.
    ranked = grid if legacy_grid else report.get("raw", grid)
    locked = set(ranked[:lock_n])
    tyres = [entries[entry].get("best_tyre") if entry in locked else None for entry in grid]
    return tyres if any(tyres) else None


class VoidWeekend(RuntimeError):
    """A session ended without a scoreable result."""


def apply_drops(order, penalties):
    grid = order[:]
    drops = Counter()
    for p in penalties:
        drops[p["entry"]] += p["places"]
    for entry in reversed(order):
        if drops[entry]:
            pos = grid.index(entry)
            grid.remove(entry)
            grid.insert(pos+min(drops[entry],len(grid)), entry)
    return grid


def collision_drops(stats,entrants,stage,previous):
    penalties = previous[:]
    # 只采用现有裁判的明确碰撞裁决。 Shadow traffic events never trigger grid drops.
    for event in stats["penalties"]:
        if event["reason"] in ("collision_loss","repeat_contact","rear_end","squeeze"):
            entry = entrants[event["seat"]]
            places = 5 if any(p["entry"]==entry for p in penalties) else 3
            penalties.append(dict(entry=entry, stage=stage, turn=event["turn"],
                                  reason=event["reason"], places=places))
    return penalties


def weekend(track, mode, names, designs, draw_seed, run, *, aero_model=None, direct=False, energy=False, physics=None):
    physics = physics_for(direct,physics)
    if energy and (mode!="short" or not direct):
        raise ValueError("shared energy requires a direct short weekend")
    n = len(names)
    draw = list(range(n))
    Random(draw_seed).shuffle(draw)
    prior = draw[:]
    eliminated = []
    sessions, penalties = [], []
    rows = [dict(entry=i, driver=name, q_faults=0) for i,name in enumerate(names)]
    for stage in stage_plan(n, mode):
        entrants = [i for i in draw if i in prior]
        fallback = [entrants.index(i) for i in prior]
        for _ in range(1 if mode=="short" else 2):
            replay, path = run(stage, entrants, fallback)
            h, result = replay["header"], replay["result"]
            expected = [designs[i] for i in entrants] if designs else None
            if (h.get("driving")!=(DIRECT if direct else None) or h.get("aero_model")!=aero_model or h["track"]!=track or h["mode"]!=mode or h["physics"]!=physics
                    or h["qualifying"]["stage"]!=stage or h["qualifying"]["fallback"]!=fallback
                    or h.get("designs")!=expected or replay["names"]!=[names[i] for i in entrants]):
                raise ValueError("排位阵容、赛道或阶段不符")
            expected_energy = dict(version=ENERGY,start_kj=[ALLOWANCE]*n) if energy else None
            if h.get("energy_rule")!=expected_energy:
                raise ValueError("qualifying energy mismatch")
            q = result["stats"]["qualifying"]
            failed = result["match_wall_exceeded"] or not any(q["best_ms"])
            sessions.append(dict(stage=stage, entries=entrants, file=path, void=failed,
                                 best_ms=q["best_ms"], shadow_count=len(q["shadow"]),
                                 valid_laps=[sum(not a["deleted"] for a in log) for log in q["attempts"]]))
            if not failed:
                break
        else:
            reason = "超时" if result["match_wall_exceeded"] else "全员无成绩"
            raise VoidWeekend(f"{stage} {reason}，本场不计分，诊断回放 {path}")
        order = [entrants[i] for i in q["order"]]
        cut = STAGES[stage][1] or len(order)
        prior = order[:cut]
        eliminated = order[cut:] + eliminated
        for seat, entry in enumerate(entrants):
            rows[entry].update(stage=stage, best_ms=q["best_ms"][seat], file=path)
            if "best_tyres" in q and (stage in ("Q", "Q2") or "best_tyre" not in rows[entry]):
                rows[entry]["best_tyre"] = q["best_tyres"][seat]
            if energy:
                rows[entry]["allowance_kj"] = result["stats"]["cars"][seat]["allowance_kj"]
            rows[entry]["q_faults"] += len(result["bots"][seat]["faults"])
        penalties = collision_drops(result["stats"],entrants,stage,penalties)
    raw = prior + eliminated
    grid = apply_drops(raw, penalties)
    return dict(format=FORMAT+"-"+DIRECT if direct else FORMAT, seed=draw_seed, draw=draw, sessions=sessions, entries=rows,
                raw=raw, fastest=raw[0], penalties=penalties, grid=grid, pole=grid[0])


def qualify(track, mode, commands, names, designs, draw_seed, save, *, aero_model=None, direct=True, energy=False,
            physics=None,vehicle_model=VEHICLE_MODEL):
    physics = physics_for(direct,physics)
    seed = PLAY_TRACKS.index(track)

    def run(stage, entrants, fallback):
        game = partial(DirectQ if direct else Qualifying, track=track, physics=physics, aero_model=aero_model,
                       stage=stage, fallback=fallback,
                       **({"vehicle_model":vehicle_model} if physics==RIGID else {}),
                       **({"allowance":[ALLOWANCE]*len(entrants)} if energy else {}),
                       designs=[designs[i] for i in entrants] if designs else None)
        _, replay = core.run_match(game, [commands[i] for i in entrants],
                                   [names[i] for i in entrants], seed, record="actions")
        return replay, str(save(replay))

    return weekend(track, mode, names, designs, draw_seed, run, aero_model=aero_model, direct=direct, energy=energy,
                   physics=physics)
