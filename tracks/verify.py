"""Replay a local race from recorded actions, without launching player code."""
import gzip
import json
import math
import sys
import zlib
from pathlib import Path
from arena import recording

from game import Game, VEHICLE_MODEL, PLAY_TRACKS, SPORTING_VERSIONS, SUSPENSION_VERSIONS, RIGID
from grand_prix import GrandPrix, CONTACT_RULES, CONDUCT, Q_TYRE_RULE
from race_control import SPRINT, CONSTRUCTOR


def driver_events(result, names, humans):
    faults, retired = {}, {}
    if "bots" not in result:
        return faults, retired
    bots = result["bots"]
    if not isinstance(bots, list) or len(bots) != len(names) - humans:
        raise ValueError("invalid bot roster")
    # 超时丢弃的半步可能已有故障。 A discarded deadline tick can still have bot diagnostics.
    end = result["turns"] + int(result.get("match_wall_exceeded", False))
    for seat, bot in enumerate(bots, humans):
        if not isinstance(bot, dict) or bot.get("name", names[seat]) != names[seat]:
            raise ValueError("bot order differs from drivers")
        last = -1
        for fault in bot.get("faults", []):
            if not isinstance(fault, (list, tuple)) or len(fault) != 2:
                raise ValueError("invalid bot fault")
            tick, reason = fault
            if type(tick) is not int or not last < tick < end or not isinstance(reason, str):
                raise ValueError("invalid bot fault")
            faults.setdefault(tick, []).append(dict(team=seat, reason=reason))
            last = tick
        if bot.get("dead"):
            if last < 0:
                raise ValueError("retirement without a fault")
            retired[seat] = last
    return faults, retired


def verify(doc, expand=False, *, observe_step=None):
    try:
        return _verify(doc, expand, observe_step)
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("malformed replay data") from exc


def _verify(doc, expand, observe_step=None):
    h = doc["header"]
    result = doc["result"]
    if (not isinstance(doc["names"], (list, tuple)) or not isinstance(doc["frames"], list)
            or not isinstance(result, dict) or not isinstance(h, dict)
            or type(result.get("match_wall_exceeded", False)) is not bool
            or type(result.get("turns")) is not int
            or not isinstance(result.get("score"), list)
            or any(type(score) not in (int, float) for score in result["score"])):
        raise ValueError("invalid replay metadata")
    if "names" in result and result["names"] != doc["names"]:
        raise ValueError("driver order differs from result")
    if not doc["frames"]:
        raise ValueError("missing starting state")
    args = len(doc["names"]), PLAY_TRACKS.index(h["track"]), h.get("designs")
    physics = h.get("physics")
    review = h.get("weaving_review",1)
    if "race_safety" in h and (type(h["race_safety"]) is not int or h["race_safety"] != 1
                               or "qualifying" in h or "driving" not in h or "mode" not in h
                               or physics != RIGID or h.get("stewarding") != CONDUCT):
        raise ValueError("inconsistent race safety version")
    if "braking_review" in h and (type(h["braking_review"]) is not int or h["braking_review"] != 2
                                  or "race_safety" not in h):
        raise ValueError("inconsistent braking review version")
    if "impact_review" in h and (type(h["impact_review"]) is not int or h["impact_review"] not in (1,2)
                                 or "braking_review" not in h):
        raise ValueError("inconsistent impact review version")
    if "wing_damage" in h and (type(h["wing_damage"]) is not int or h["wing_damage"] != 2
                               or h.get("impact_review") != 2):
        raise ValueError("inconsistent wing damage version")
    if "pit_impact" in h and (type(h["pit_impact"]) is not int or h["pit_impact"] != 1
                              or h.get("wing_damage") != 2):
        raise ValueError("inconsistent pit impact review")
    for key in ("return_review","vsc_start","q_cool_pass"):
        if key not in h:
            continue
        qualifying = key == "q_cool_pass"
        if (type(h[key]) is not int or h[key] != 1 or qualifying != ("qualifying" in h)
                or "driving" not in h or physics != RIGID
                or not (h.get("blue_collision") if qualifying else h.get("pit_impact"))):
            raise ValueError("inconsistent "+key)
    if "service_review" in h and (type(h["service_review"]) is not int or h["service_review"] not in (1,2)
                                  or h.get("wing_damage") != 2):
        raise ValueError("inconsistent service review")
    if type(review) is not int or (review != 1 and review not in CONTACT_RULES):
        raise ValueError("invalid defense review version")
    for version, rule in CONTACT_RULES.items():
        if (review == version) != (h.get("stewarding")==rule):
            raise ValueError("inconsistent defense and contact review versions")
    if "pair_review" in h and (type(h["pair_review"]) is not int or h["pair_review"] != 1
                               or h.get("stewarding") != CONDUCT):
        raise ValueError("invalid pair review version")
    humans = doc.get("human_seats",0)
    if type(humans)!=int or not 0<=humans<=min(2,len(doc["names"])) or (humans and physics not in SUSPENSION_VERSIONS):
        raise ValueError("invalid human seats")
    recovery = physics in ("grip-2","grip-3",*SPORTING_VERSIONS)
    legacy_limits = "race_limits" not in h
    direct = "driving" in h
    if direct:
        from direct import DirectQ, DirectRace, DirectSprint
        if humans:
            raise ValueError("direct control requires bots")
    energy = {}
    if "energy_rule" in h:
        rule = h["energy_rule"]
        if not direct or h.get("mode")!="short" or not isinstance(rule,dict) or not isinstance(rule.get("start_kj"),list):
            raise ValueError("invalid energy rule")
        energy = dict(allowance=rule["start_kj"])
    revision = dict(vehicle_model=h.get("vehicle_model")) if direct and physics==RIGID else {}
    if "speed_rule" in h and (type(h["speed_rule"]) is not int or h["speed_rule"] != 2
                              or revision.get("vehicle_model") != VEHICLE_MODEL):
        raise ValueError("inconsistent speed rule")
    if "spin_rule" in h and (type(h["spin_rule"]) is not int or h["spin_rule"] != 1
                             or "speed_rule" not in h):
        raise ValueError("inconsistent spin rule")
    if revision:
        revision["legacy_spin"] = "spin_rule" not in h
        revision["legacy_speed"] = "speed_rule" not in h
    energy.update(revision)
    if "qualifying" in h:
        from qualifying import Qualifying
        q = h["qualifying"]
        if direct:
            energy["blue_collision"] = h.get("blue_collision")
            energy["legacy_spacing"] = "series" not in q
            energy["q_cool_pass"] = "q_cool_pass" in h
        g = (DirectQ if direct else Qualifying)(*args,**energy,track=h["track"],stage=q["stage"],fallback=q["fallback"],physics=physics,
                       aero_model=h.get("aero_model"),legacy_timing="tie_break" not in q,
                       legacy_release="release_ms" not in q and "starting_tyres" not in q,
                       legacy_tyres="starting_tyres" not in q,legacy_clock="leader_clock" not in h,
                       legacy_limits=legacy_limits,legacy_finish_review="finish_review" not in h)
        if "line_limits" not in q:
            g.line_limits = False
    elif "mode" in h:
        factory = DirectRace if direct else GrandPrix
        if "surface" in h:
            from surface import SurfaceRace
            from functools import partial
            if not direct or not isinstance(h["surface"],dict):
                raise ValueError("invalid weather replay")
            variant = SurfaceRace
            if "nomination" in h:
                from nomination import NominationRace
                variant = NominationRace
            if "tread" in h:
                from surface_lab import TreadRace
                variant = TreadRace
            if h["surface"].get("version")=="surface-3":
                from grip20.weather import WeatherRace
                if variant is not SurfaceRace or physics!=RIGID:
                    raise ValueError("incompatible dynamic weather replay")
                factory = partial(WeatherRace,weather=h["surface"].get("weather"),
                                  weather_seed=h["surface"].get("seed"))
            else:
                factory = partial(variant,weather=h["surface"].get("weather"),
                                  surface_version=h["surface"].get("version"))
        if direct and physics == RIGID:
            # Replays recorded before pair protection retain solid lapped traffic.
            energy["blue_collision"] = h.get("blue_collision")
            energy["legacy_ers"] = "ers" not in h
            energy["race_safety"] = "race_safety" in h
            energy["braking_review"] = "braking_review" in h
            energy["impact_review"] = h.get("impact_review",0)
            energy["wing_damage"] = "wing_damage" in h
            energy["pit_impact"] = "pit_impact" in h
            energy["return_review"] = "return_review" in h
            energy["vsc_start"] = "vsc_start" in h
            energy["service_review"] = h.get("service_review",0)
            if "ers" in h:
                energy["ers_version"] = h["ers"].get("version", "ers-1")
        if "q_tyre_rule" in h:
            rule = h["q_tyre_rule"]
            if not isinstance(rule, dict) or rule.get("version") != Q_TYRE_RULE:
                raise ValueError("unsupported q_tyre_rule")
            energy["q_tyres"] = rule.get("tyres")
        if "lap_recharge_kj" in h:
            if not direct:
                raise ValueError("invalid lap recharge")
            energy["recharge"] = True
        g = factory(*args,**energy,track=h["track"],carry=h.get("carry"),mode=h["mode"],recovery=recovery,physics=physics,
                      aero_model=h.get("aero_model"),
                      penalties="-gp-3" not in h["rules"],experimental_limits=h.get("experimental_limits",False),
                      legacy_clock="leader_clock" not in h,
                      legacy_finish_review="finish_review" not in h,
                      legacy_blue="blue_review" not in h,
                      legacy_weaving="weaving_review" not in h,
                      review_version=review,
                      legacy_limits=legacy_limits,
                      legacy_guidance=h.get("pit_lane",{}).get("geometry",{}).get("version")=="corridor-1",
                      legacy_pits=h.get("pit_lane",{}).get("geometry",{}).get("version")=="corridor-2",
                      classic="-gp-2" in h["rules"],legacy_six=h["mode"]=="short" and h["laps"]==6)
    else:
        g = (DirectSprint if direct else Game)(*args,**revision,track=h["track"],legacy=h.get("rules") == "constructor-1", carry=h.get("carry"),recovery=recovery,physics=physics,
                 legacy_limits=legacy_limits, aero_model=h.get("aero_model"),
                 classic=h.get("rules") not in ("constructor-4","sprint-5","sprint-6","constructor-5","constructor-6","sprint-7",CONSTRUCTOR,SPRINT),
                 penalties=h.get("rules") in ("constructor-5","sprint-6","constructor-6","sprint-7",CONSTRUCTOR,SPRINT),
                 ghost=h.get("rules") in ("sprint-3", "constructor-2"))
    if "finish_limits" not in h:
        g.finish_limits = False
    if g.multi and "finish_required" not in h:
        g.finish_required = False
    if g.multi and "entry_limits" not in h:
        g.entry_limits = False
    if g.multi and "pit_accounting" not in h:
        g.live_pit_penalties = False
    if g.multi and getattr(g.control,"space",None) and "pair_review" not in h:
        # Archived races treated every third car as a potential obstruction.
        g.control.space.pair_aware = False
    if g.refined and g.control.duels and h.get("stewarding")=="contact-3":
        g.control.stewarding = "contact-3"
    if "telemetry" not in h and physics not in ("grip-3",*SPORTING_VERSIONS):
        g.record_telemetry = False
    if not g.balanced and g.sporting and g.control and "stewarding" not in h:
        g.control.legacy_contact_flags=True
    if not g.balanced and g.sporting and g.control and "flag_passes" not in h:
        g.control.pass_at_crossing=False
    if "gain_zones" not in h:
        g.gain_at_crossing = False
    header = g.header()
    if "qualifying" in h and "tyre_snapshot" not in h["qualifying"]:
        # 过渡版本只写结果。 Unmarked Q replays predate the header, not always the snapshots.
        header["qualifying"].pop("tyre_snapshot", None)
        if "best_tyres" not in result["stats"]["qualifying"]:
            g.record_tyres = False
    if header != h or g.frame() != doc["frames"][0]:
        raise ValueError("wrong rules or starting state")
    snapshots = iter(doc["frames"])
    start = next(snapshots)
    stride = doc.get("stride",1)
    if g.multi and not expand:
        g.sample_stride = stride
    if type(stride) is not int or stride not in recording.STRIDES or (not g.multi and "actions" in doc):
        raise ValueError("invalid replay mode")
    if stride!=1 and "actions" not in doc:
        raise ValueError("missing replay actions")
    rows = doc["actions"] if "actions" in doc else (f["actions"] for f in doc["frames"][1:])
    output = [start]
    faults, retired = driver_events(result, doc["names"], humans) if g.current_physics else ({}, {})
    if "actions" in doc and not isinstance(rows, list):
        raise ValueError("invalid replay actions")
    for turn, actions in enumerate(rows, 1):
        if g.done or not isinstance(actions, list) or len(actions) != len(g.cars):
            raise ValueError(f"invalid turn {turn}")
        tick = turn - 1
        issues = faults.get(tick, [])
        if any(actions[f["team"]] for f in issues):
            raise ValueError(f"action during fault at {turn}")
        orders = {}
        for i, a in enumerate(actions):
            if retired.get(i) == tick:
                g.retire(i)
            if a and i in retired and retired[i] <= tick:
                raise ValueError(f"action after retirement at {turn}")
            if direct and a:
                explicit = isinstance(a,dict) and "ers" in a
                fields = ["pedal","steer","ers" if explicit else "boost","pit"] + (["q"] if "qualifying" in h else [])
                if isinstance(a,dict) and "repair" in a:
                    if "service_review" not in h or type(a["repair"]) is not int:
                        raise ValueError("invalid replay repair")
                    fields.append("repair")
                reverse = isinstance(a,dict) and type(a.get("reverse")) is int and a["reverse"]==1
                if not isinstance(a,dict) or set(a)!=set(fields+["reverse"] if reverse else fields) or any(type(v) not in (int,float) for v in a.values()):
                    raise ValueError(f"invalid direct action at {turn}")
                if explicit and reverse:
                    raise ValueError("reverse with ERS")
                orders[i] = g.decode(i,("R " if reverse else "E " if explicit else "D ")+" ".join(str(a[key]) for key in fields))
                continue
            if not isinstance(a, dict) or a.keys() - {"v", "left", "boost", "pit","pedal","q"}:
                raise ValueError(f"invalid action at {turn}")
            if a:
                if any(type(value) not in (int, float) for value in a.values()):
                    raise ValueError(f"non-numeric action at {turn}")
                if "v" not in a or "left" not in a:
                    raise ValueError(f"incomplete action at {turn}")
                extra = f' {a["pit"]}' if "pit" in a else ""
                if "q" in a:
                    if "qualifying" not in h or "pit" not in a:
                        raise ValueError(f"unexpected qualifying intent at {turn}")
                    extra += f' {a["q"]}'
                orders[i] = g.decode(i, f'{a["v"]} {a["left"]} {a.get("boost", 0)}'+extra)
                if i<humans or "pedal" in a:
                    pedal = a.get("pedal")
                    if i>=humans or type(pedal) not in (int,float) or not -1<=pedal<=1:
                        raise ValueError(f"invalid pedal at {turn}")
                    orders[i]["pedal"] = pedal
        actual = g.step(orders)
        if observe_step is not None:
            observe_step(g)
        if expand:
            if issues:
                actual["faults"] = issues
            output.append(actual)
        if not recording.sample_turn(turn, g.done, stride):
            continue
        frame = next(snapshots,None)
        if not frame or frame["actions"]!=actions:
            raise ValueError(f"missing or altered snapshot at {turn}")
        if "faults" in frame:
            if g.current_physics and "bots" in result and frame["faults"] != issues:
                raise ValueError(f"fault mismatch at {turn}")
            if expand:
                actual["faults"] = frame["faults"]
        if (actual["cars"] != frame["cars"] or actual.get("control") != frame.get("control")
                or actual.get("surface") != frame.get("surface")
                or actual.get("telemetry") != frame.get("telemetry") or frame["turn"] != turn):
            raise ValueError(f"state mismatch at {turn}")
    if any(True for _ in snapshots):
        raise ValueError("extra snapshot")
    if result.get("match_wall_exceeded"):
        limit = result.get("limits", {}).get("match_wall_ms")
        elapsed = result.get("wall_ms")
        if (g.done or not all(type(v) in (int, float) and math.isfinite(v) for v in (limit, elapsed))
                or not 0 < limit <= elapsed):
            raise ValueError("invalid wall deadline")
    elif not g.done:
        raise ValueError("incomplete race")
    if any(result.get(k) != v for k,v in g.result().items()):
        raise ValueError("incomplete or mismatched result")
    if expand:
        doc.update(frames=output,stride=1)
        doc.pop("actions",None)
    return g.turn


def main():
    if len(sys.argv)==4 and sys.argv[1]=="--expand":
        with gzip.open(sys.argv[2],"rt",encoding="utf-8") as f:
            replay = json.load(f)
        verify(replay,expand=True)
        with gzip.open(sys.argv[3],"xt",encoding="utf-8",compresslevel=2) as f:
            json.dump(replay,f,separators=(",",":"))
        return
    if len(sys.argv) < 2:
        raise SystemExit("python tracks/verify.py REPLAY_OR_FOLDER [...]")
    count = turns = 0
    for path in map(Path, sys.argv[1:]):
        for file in sorted(path.glob("*.json.gz")) if path.is_dir() else [path]:
            with (gzip.open if file.suffix == ".gz" else open)(file, "rt", encoding="utf-8") as stream:
                turns += verify(json.load(stream))
                count += 1
    if not count:
        raise SystemExit("no replays")
    print(f"{count} races, {turns} ticks reproduced")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, EOFError, zlib.error) as exc:
        raise SystemExit(f"Replay verification failed: {exc}") from None
