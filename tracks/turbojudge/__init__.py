"""Opt-in, in-process accelerator for trusted local Grip-20 simulations."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes as ct
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import sys
import threading

from . import _build, _rules

__all__ = ["accelerated"]


def _jdump(obj):
    return json.dumps(obj, separators=(",", ":"))


@lru_cache(maxsize=2)
def _load_native(extended):
    mod = _build.load(extended)
    core = sys.modules["grip20.native"]
    ok = mod.check_layout(
        ct.sizeof(core.Sample),
        ct.sizeof(core.Rules),
        ct.sizeof(core.Machine),
        ct.sizeof(core.Input),
        ct.sizeof(core.Body),
        ct.sizeof(core.Output),
        ct.sizeof(core.Wheel),
        ct.sizeof(core.Knot),
        ct.sizeof(core.Impact),
        core.Input.dirty_l.offset,
        core.Body.damage.offset,
        core.Output.disc_transfer.offset,
        core.Output.water.offset,
        core.Rules.water.offset,
    )
    if not ok:
        raise RuntimeError("_turbojudge ABI layout mismatch against grip20.native")
    from contacts import Motion
    from physics import TyreWork
    mod.init_types(Motion, TyreWork)
    return mod


def _check_game(g):
    from direct import DirectQ
    from grip20.weather import WeatherRace

    if type(g) not in (WeatherRace, DirectQ):
        raise ValueError(f"Unsupported session: {type(g).__name__}")
    if g.turn or g.done:
        raise ValueError("Enable TurboJudge at the start of a fresh session")
    if (g.physics != "grip-20" or not g.refined or not g.current_physics or not g.balanced
            or not g.open_speed or not g.current_pits or not g.live_pit_penalties
            or not g.separate_reviews or g.classic or g.legacy_guidance
            or (type(g) is WeatherRace and (not g.race_safety or not g.braking_review or not g.ers))
            or (type(g) is DirectQ and not g.free_start)):
        raise ValueError("Only current Grip-20 rules are supported")
    grid = getattr(g.engine, "grid", None)
    if grid is None or not 1 <= len(g.cars) <= 12:
        raise ValueError("Expected a 1–12 car native Grip-20 grid")
    if "encode" in vars(g) or "decode" in vars(g) or "step" in vars(g.engine):
        raise ValueError("Game already wrapped")
    tracks = Path(sys.modules["direct"].__file__).resolve().parent
    profile = _rules.identify(tracks)
    extended = hasattr(type(grid.rules), "wing_cushion")
    if extended != (profile != "main-8d673e6"):
        raise RuntimeError("Unexpected Grip-20 Rules layout")
    return profile, extended


def _build_session(g, ext):
    from arena import budget
    from game import DT, DESIGN_RULES, CONSTRUCTOR

    grid = g.engine.grid
    is_weather = type(g).__name__ == "WeatherRace"
    is_q = type(g).__name__ == "DirectQ"
    has_ers = getattr(g, "ers", None) is not None
    has_space = getattr(g.control, "space", None) is not None
    has_blue_pairs = getattr(g, "blue_pairs", None) is not None
    stew = g.stewards

    # Match the JSON key order of the active game class.
    pre_turn = "{"
    if g.strategy:
        pre_turn += f'"dry_softest":{_jdump(g.range_top)},'
    if g.engine:
        pre_turn += f'"physics":{_jdump(g.physics)},'
    pre_turn += '"turn":'

    after_seat = f',"track":{_jdump(g.track["id"])},"length":{_jdump(g.length)}'
    if g.refined:
        after_seat += f',"vehicle_model":{_jdump(g.vehicle_model)}'
    if g.aero_model:
        after_seat += f',"aero_model":{_jdump(g.aero_model)}'
    if g.rules in (DESIGN_RULES, "constructor-3", "constructor-4", "constructor-5", CONSTRUCTOR):
        after_seat += f',"hot_start":{_jdump(g.carry is not None)}'
    after_seat += ',"control":'

    after_control = f',"dt":{_jdump(DT)},"car":'
    after_car = f',"stride":{_jdump(5 * g.ds)},"cars":'
    after_k = f',"checkpointCount":{len(g.checkpoints)},"nextCheckpoint":'
    after_preview = (
        f',"gates":{_jdump(list(g.gates))}'
        f',"rules":{_jdump(g.rules)}'
        f',"step_ms":{_jdump(budget.STEP_MS)}'
        f',"first_ms":{_jdump(budget.FIRST_MS)}'
        f',"match_ms":{_jdump(g.match_ms)}'
    )

    mode_pre_lap = f',"mode":{_jdump(g.mode)},"total_laps":{_jdump(g.laps)},"lap":'
    after_lap = f',"wear_scale":{_jdump(g.scale)}'
    if getattr(g, "optional_stop", False):
        after_lap += ',"optional_stop":true'
    if g.sporting:
        after_lap += f',"pit_side":{_jdump(g.side)}'
    after_lap += f',"hot_start":{_jdump(g.carry is not None)}'

    driving_tail = ',"driving":"direct-1"'
    if g.rigid and g.vehicle_model == sys.modules["game"].VEHICLE_MODEL:
        driving_tail += ',"reverse":true'
    if has_ers:
        driving_tail += f',"ers":{_jdump(g.ers.header())}'

    # Checkpoints and road rows can differ even when the track ID is the same.
    cps = []
    for gate in g.checkpoints:
        g_str = _jdump(gate)
        pre = g_str[:-1] + ',"distance":'
        post = f',"maxOffset":{_jdump(g.gate_limit(gate))}}}'
        cps.append((float(gate["s"]), pre, post))
    rows_w = [float(r[7]) for r in g.rows]
    rows_k = [_jdump(r[8]) for r in g.rows]
    rows_b = [f"[{_jdump(r[8])},{_jdump(r[7])},{_jdump(r[5])}]" for r in g.rows]
    box_json = [_jdump(b) for b in g.boxes]
    ers_lines = [float(x) for x in g.ers.lines] if has_ers else []

    green_ctrl = {"flag": "GREEN", "vsc": False, "ending_ticks": 0, "incidents": [], "speed_limit": None}
    if g.separate_reviews:
        green_ctrl["reviews"] = []
    if getattr(g.control, "duels", None) is not None:
        green_ctrl["give_back"] = []

    cfg = {
        "n_cars": len(g.cars),
        "length": float(g.length),
        "ds": float(g.ds),
        "entry": float(g.entry),
        "exit": float(g.exit),
        "side": float(g.side),
        "exit_side": float(stew.exit_side),
        "cap": float(g.cap),
        "transit": float(g.transit),
        "commit": float(stew.commit),
        "deadline_pit": float(stew.deadline if (g.legacy_guidance or g.current_pits) else 0.0),
        "solid": float(stew.solid),
        "entry_inner": float(stew.geometry["entry_inner"]),
        "space_extent": float(g.control.space.extent) if has_space else 0.0,
        "is_weather": is_weather,
        "is_q": is_q,
        "has_ers": has_ers,
        "is_ers_v1": bool(has_ers and g.ers.version == "ers-1"),
        "has_space": has_space,
        "has_blue_pairs": has_blue_pairs,
        "has_penalties": g.control.penalties is not None,
        "service_review": bool(getattr(g, "service_review", False)),
        "optional_stop": bool(getattr(g, "optional_stop", False)),
        "race_safety": bool(getattr(g, "race_safety", False)),
        "geometric_progress": bool(g.geometric_progress),
        "balanced": bool(g.balanced),
        "q_attempts": int(getattr(g, "attempts", 2)),
        "q_cut": int(getattr(g, "cut", 0) or 0),
        "q_deadline": int(getattr(g, "deadline", 4800)),
        "q_stage": str(getattr(g, "stage", "")),
        "cap_json": _jdump(g.cap),
        "transit_json": _jdump(g.transit),
        "entry_inner_json": _jdump(stew.geometry["entry_inner"]),
        "energy_cap_json": _jdump(sys.modules["dynamics"].CAPACITY),
        "seg_pre_turn": pre_turn,
        "seg_after_seat": after_seat,
        "seg_after_control": after_control,
        "seg_after_car": after_car,
        "seg_after_k": after_k,
        "seg_after_preview": after_preview,
        "seg_mode_pre_lap": mode_pre_lap,
        "seg_after_lap": after_lap,
        "seg_driving_tail": driving_tail,
        "static_green_control_json": _jdump(green_ctrl),
    }

    in_view = memoryview(grid.inputs).cast("B")
    bd_view = memoryview(grid.bodies).cast("B")
    out_view = memoryview(grid.outputs).cast("B")
    rules_view = memoryview(grid.rules).cast("B")

    cap = ext.create_session(
        cfg, rows_w, rows_k, rows_b, cps, box_json, ers_lines,
        in_view, bd_view, out_view, rules_view,
    )
    # Pin the official native grid and bind grip20_step.
    grip20_mod = sys.modules["grip20"]
    if grid.rows is None:
        grid.rows = grip20_mod.circuit(g)
    native_lib = sys.modules["grip20.native"].library()
    step_fn_addr = int(ct.cast(native_lib.grip20_step, ct.c_void_p).value)
    rows_view = memoryview(grid.rows).cast("B")
    mach_view = memoryview(grid.machines).cast("B")
    start_in_obj = getattr(grid, "start_inputs", None)
    start_bd_obj = getattr(grid, "start_bodies", None)
    sin_view = memoryview(start_in_obj).cast("B") if start_in_obj is not None else in_view
    sbd_view = memoryview(start_bd_obj).cast("B") if start_bd_obj is not None else bd_view

    gb_speeds = list(sys.modules["gearbox"].SPEEDS)
    n_c = len(g.cars)
    step_cfg = {
        "has_machines": bool(g.machines),
        "refined": bool(grid.refined),
        "coupled": bool(grid.rules.coupled),
        "endpoint_forces": bool(g.endpoint_forces),
        "multi": bool(g.multi),
        "direct": bool(getattr(g, "direct", False)),
        "wake": bool(getattr(g, "aero_energy", False)),
        "native_wake": bool(getattr(g, "refined", False)),
        "progressive_grip": bool(g.progressive_grip),
        "strategy": bool(g.strategy),
        "live_pit_penalties": bool(getattr(g, "live_pit_penalties", False)),
        "current_physics": bool(getattr(g, "current_physics", False)),
        "current_pits": bool(getattr(g, "current_pits", False)),
        "sporting": bool(g.sporting),
        "separate_reviews": bool(g.separate_reviews),
        "record_telemetry": bool(g.record_telemetry),
        "ers_cur_version": bool(has_ers and g.ers.version == sys.modules["ers"].VERSION),
        "has_recharge": bool(getattr(g, "recharge", False)),
        "total_laps": int(g.laps),
        "wear_scale": float(getattr(g, "scale", 1.0)),
        "entry_depth": float(stew.geometry["entry_depth"]),
    }
    masses = [float(grid.machines[i].mass) for i in range(n_c)]
    cools = [float(g.machines[i].cool) if g.machines else 0.0 for i in range(n_c)]
    draws = [float(g.machines[i].draw) if g.machines else 100.0 for i in range(n_c)]
    scrubs = [float(g.machines[i].scrub) if g.machines else 1.0 for i in range(n_c)]
    ext.bind_step(
        cap, step_cfg, g.straights, list(g.gates), gb_speeds,
        masses, cools, draws, scrubs,
        rows_view, mach_view, sin_view, sbd_view, step_fn_addr,
    )

    # Keep buffer references alive alongside capsule
    pins = (
        grid.inputs, grid.bodies, grid.outputs, grid.rules, grid.rows, grid.machines,
        start_in_obj, start_bd_obj,
        in_view, bd_view, out_view, rules_view, rows_view, mach_view, sin_view, sbd_view,
    )
    return cap, pins


_dispatch = threading.Lock()


class TurboHandle:
    """Statistics and optional dispatch of trusted, in-process native drivers."""

    def __init__(self, g, ext, capsule, pins, stats, encode, decode):
        self.g = g
        self.ext = ext
        self.sess_cap = capsule
        self._pins = pins
        self.stats = stats
        self._orig_encode = encode
        self._orig_decode = decode
        self._bots = None

    def _bind(self, bots):
        if len(bots) != len(self.g.cars):
            raise ValueError("Exactly one driver handle is needed per seat")
        # Re-read the pointers even when a caller changes an existing ctypes handle in place.
        entries, addrs, handles = [], [], []
        for lib, ptr in bots:
            if not isinstance(lib, ct.CDLL):
                raise TypeError("Expected a trusted ctypes.CDLL driver")
            answer = lib.answer
            if answer.restype is not ct.c_char_p or tuple(answer.argtypes or ()) != (ct.c_void_p, ct.c_char_p):
                raise TypeError("answer must declare (c_void_p, c_char_p) -> c_char_p")
            handle = ptr.value if isinstance(ptr, ct.c_void_p) else ptr
            if type(handle) is not int or not 0 < handle <= ct.c_size_t(-1).value:
                raise ValueError("Invalid native driver handle")
            address = ct.cast(answer, ct.c_void_p).value
            if not address:
                raise ValueError("Invalid native driver entry point")
            entries.append((lib, handle))
            addrs.append(address)
            handles.append(handle)
        if len(entries) != len(self.g.cars):
            raise ValueError("Driver list changed during binding")
        self._bots = entries  # Pin the libraries until all replies have been copied.
        self._fn_addrs = addrs
        self._bot_ptrs = handles

    def _python_tick(self):
        self.stats["fallback_wire"] += 1
        orders = {}
        for i, (lib, ptr) in enumerate(self._bots):
            if self.g.driver_active(i):
                reply = lib.answer(ptr, self._orig_encode(i).encode())
                orders[i] = self._orig_decode(i, (reply or b"").decode())
        return orders

    def tick_bots(self, bots, *, threads=1):
        """Return orders from trusted drivers. This local API has no process sandbox."""
        if not self.stats["enabled"] or self.g.done:
            raise RuntimeError("Native dispatch requires an active session")
        if type(threads) is not int or not 1 <= threads <= 8:
            raise ValueError("threads must be in 1..8")
        # The native worker pool is process-wide and releases the GIL while waiting.
        with _dispatch:
            self._bind(bots)
            return self._tick(threads)

    def _tick(self, threads):
        g = self.g
        turn = g.turn
        grid = g.engine.grid
        if (turn == 0 or g.q_tyres or grid.inputs is not self._pins[0]
                or grid.bodies is not self._pins[1] or grid.outputs is not self._pins[2]):
            return self._python_tick()
        ers = getattr(g, "ers", None)
        ctrl = g.control
        if threads > 1:
            res = self.ext.tick_bots_mt(
                self.sess_cap, g, turn,
                g.cars, g.pits, g.stewards.tickets, g.rubber, g.stock,
                ctrl, getattr(ctrl, "previous", None),
                ers.eligible if ers else None,
                ers.chasing if ers else None,
                self._fn_addrs, self._bot_ptrs,
                self._orig_decode, int(threads), self._orig_encode,
            )
        else:
            res = self.ext.tick_bots(
                self.sess_cap, g, turn,
                g.cars, g.pits, g.stewards.tickets, g.rubber, g.stock,
                ctrl, getattr(ctrl, "previous", None),
                ers.eligible if ers else None,
                ers.chasing if ers else None,
                self._fn_addrs, self._bot_ptrs,
                self._orig_decode, self._orig_encode,
            )
        if res is None:
            return self._python_tick()
        self.stats["tick_bots"] += 1
        return res

    def run_race(self, bots, *, max_ticks: int | None = None, threads: int = 1):
        """Run until the game ends or reaches the absolute turn max_ticks."""
        if not self.stats["enabled"]:
            raise RuntimeError("Native dispatch requires an active session")
        g = self.g
        limit = g.max_ticks if max_ticks is None else min(g.max_ticks, max_ticks)
        while not g.done and g.turn < limit:
            orders = self.tick_bots(bots, threads=threads)
            g.step(orders)
        return g.result()


def _install_physics(g, ext, sess_cap, pins, stats, hooks):
    """Install per-session hooks for the grid, tyres, pits and sporting decisions."""
    from grip20 import pit_times, departure
    from dynamics import settle
    from ers import VERSION as ERS_VERSION, DUAL_ZONE_VERSIONS
    from grip20.contacts3d import RigidContacts
    from contacts import Contacts
    from race_control import running
    from physics import reset

    grid = g.engine.grid
    eng = g.engine
    n = len(grid.bodies)
    src_in, src_bd, src_out = pins[0], pins[1], pins[2]
    in_ro = [memoryview(src_in[i]).cast("B").toreadonly() for i in range(n)]
    in_rw = [memoryview(src_in[i]).cast("B") for i in range(n)]
    bd_ro = [memoryview(src_bd[i]).cast("B").toreadonly() for i in range(n)]
    out_ro = [memoryview(src_out[i]).cast("B").toreadonly() for i in range(n)]

    has_machines = 1 if g.machines else 0
    multi = 1 if g.multi else 0
    refined = 1 if grid.refined else 0
    coupled = 1 if grid.rules.coupled else 0
    endpoint_forces = 1 if g.endpoint_forces else 0
    geom_prog = 1 if g.geometric_progress else 0
    masses = [float(grid.machines[i].mass) for i in range(n)]
    cools = [float(g.machines[i].cool) if g.machines else 0.0 for i in range(n)]
    draws = [float(g.machines[i].draw) if g.machines else 100.0 for i in range(n)]
    slow_publish = grid.publish

    def fast_publish(game, i, c, trace, dt):
        if grid.inputs is not src_in or grid.bodies is not src_bd or grid.outputs is not src_out:
            stats["fallback_phys"] += 1
            return slow_publish(game, i, c, trace, dt)
        need_pit, need_outside, motion, twork = ext.grid_publish(
            in_ro[i], bd_ro[i], out_ro[i],
            masses[i], cools[i],
            has_machines, multi, refined, coupled, endpoint_forces,
            1 if grid.hits else 0, geom_prog,
            draws[i], dt, c, trace, trace["reasons"],
        )
        if need_pit:
            pit_times(game, i, c, src_in[i], src_out[i])
        if need_outside:
            y = src_out[i]
            if y.outside or (geom_prog and grid.hits and
                             any(abs(left) - 0.5 * c["width"] > game.half_width(s) for s, left, _ in y.path)):
                trace["reasons"].add("track_limits")
                a = src_in[i]
                grid.departures[i] = departure(game, c["width"], a.s, a.left, y.path)
                if grid.free_outside is None or i in grid.free_outside:
                    trace["outside_free"] = True
        stats["grid_publish"] += 1
        return motion, twork

    length = float(g.length)
    ers_obj = getattr(g, "ers", None)
    has_ers = 1 if ers_obj is not None else 0
    ers_cur = 1 if (has_ers and ers_obj.version == ERS_VERSION) else 0
    pit_entry_m = float(g.entry) if multi else 0.0
    entry_depth = float(g.stewards.geometry["entry_depth"]) if (multi and getattr(g, "stewards", None)) else 0.0
    entry_inner = float(g.stewards.geometry["entry_inner"]) if (multi and getattr(g, "stewards", None)) else 0.0
    pit_side = float(g.side) if multi else 0.0
    pit_cap = float(g.cap) if multi else 0.0
    slow_prepare = grid.prepare

    def fast_prepare(game, i, c, cmd, draft, boost, relief):
        if grid.inputs is not src_in:
            stats["fallback_phys"] += 1
            return slow_prepare(game, i, c, cmd, draft, boost, relief)
        ers_mode = 0
        ers_chase = 0
        if has_ers and boost:
            ers_mode = game.ers.mode(game, i, cmd)
            if ers_mode == 2:
                ers_chase = 1 if game.ers.chase(game, i) else 0
        pitting = 1 if (multi and game.pits[i]["phase"] in ("CLEARED", "COMMITTED")) else 0
        rev_req = 1 if cmd.get("reverse") else 0
        rev_allowed = 0
        rev_floor = 0.0
        if c["gear"] == -1 or rev_req:
            allowed = bool(
                geom_prog and c.get("lane", "TRACK") == "TRACK"
                and (not multi or game.pits[i]["phase"] in ("RACING", "REQUESTED"))
            )
            rev_allowed = 1 if allowed else 0
            if c["gear"] == -1 or (allowed and rev_req and c["v"] <= 0.35):
                base = c.get("completed", 0) * length
                rev_floor = min(c["s"], base + game.reverse_floor(c))
        ext.grid_prepare(
            in_rw[i], c, cmd, game.rubber[i],
            draft, 1 if boost else 0, relief, float(game.control.vsc),
            has_ers, ers_mode, ers_chase, ers_cur,
            refined, multi, int(game.turn), pitting, rev_allowed, rev_req,
            length, pit_entry_m, entry_depth, entry_inner, pit_side, pit_cap, rev_floor,
        )
        stats["grid_prepare"] += 1

    machines = g.machines
    strategy = g.strategy
    balanced = g.balanced
    prog = 1 if g.progressive_grip else 0
    scale = float(getattr(g, "scale", 1.0))

    def fast_engine_publish(i, old, c, motion, work, ds, trace, dt):
        v = c["v"]
        reasons = trace["reasons"]
        racing = grid is not None and work.patch_work is not None
        if racing and ds == motion.distance and c["left"] == grid.bodies[i].left and "wall" not in reasons:
            travel = grid.outputs[i].travel_m
            c["travel"] = old["travel"] + travel
            c["ax"] = (v - old["v"]) / dt
        else:
            travel = settle(c, old, ds, g.rows[g.index(old["s"])][8], dt,
                            balanced=balanced and old.get("lane", "TRACK") == "TRACK", preserve_pose=racing)
            if grid and not racing:
                grid.handoff(i, c, travel)
        t = g.rubber[i]
        scrub = machines[i].scrub if machines else 1.0
        if strategy and t.compound:
            mass = machines[i].mass if machines else 800.0
            scrub *= 1.0 + 0.12 * max(0.0, sum(work.loads) / (mass * 9.81) - 1.0)
        ext.tyre_update(
            t, travel, motion.speed, work.lateral, work.braking, work.drive, scrub, scale, prog,
            work.loads, work.slip, work.patch_work, work.thermal, work.disc_transfer,
        )
        stats["tyre_update"] += 1
        if "wall" in reasons or "contact" in reasons or not v:
            trace["tyre_slip"] = list(work.slip)
            trace["tyre_load"] = [round(x, 2) for x in work.loads]
        if multi or machines:
            c["wear"] = min(1.0 if multi else 0.12, 1.0 - min(t.life))
        if "line_target" not in c:
            g.cars[i].pop("line_target", None)
        g.cars[i].update(c)

    direct = getattr(g, "direct", False)
    balanced_i = 1 if g.balanced else 0
    wake = 1 if getattr(g, "aero_energy", False) else 0
    native_wake = 1 if getattr(g, "refined", False) else 0
    ds_track = float(g.ds)
    straights = g.straights
    film = getattr(g, "film", None)
    stew = getattr(g, "stewards", None)
    PROTECTED_PHASES = ("CLEARED", "COMMITTED", "EXIT_LANE")

    has_curr_phys = bool(getattr(g, "current_physics", False))
    has_imp_rev = bool(getattr(g, "impact_review", False))
    is_multi = bool(g.multi)
    cars_ref = g.cars
    pits_ref = g.pits
    STOP_FLAGS = ("BLACK", "RETIRED")

    def _finish_post_commit(orders, previous, active, traces, dt, events, rc, all_racing_fast):
        if stew:
            if not all_racing_fast or stew.incidents or stew.guide_drift or any(stew.guided):
                stew.crossings(previous, traces, events)
            else:
                for j in active:
                    if pits_ref[j]["phase"] in PROTECTED_PHASES:
                        stew.crossings(previous, traces, events)
                        break
        if events:
            for event in events:
                rc.contact(*event)
        provisional = g.complete_tick(previous, False, traces) if is_multi else None
        if rc:
            rc.review(traces, orders)
            if provisional:
                g.confirm_finish(*provisional)
            if stew:
                for i in range(n):
                    c = cars_ref[i]
                    if c["finish"] is not None or c["flag"] in STOP_FLAGS:
                        pc = previous[i]
                        if pc["finish"] is None and pc["flag"] not in STOP_FLAGS:
                            stew.finish(i)
        if all_racing_fast and not eng.parking:
            all_still_run = True
            for i in range(n):
                c = cars_ref[i]
                if c["finish"] is not None or c["flag"] in STOP_FLAGS:
                    all_still_run = False
                    break
            if all_still_run:
                return
        for i in range(n):
            c = cars_ref[i]
            c_run = (c["finish"] is None and c["flag"] not in STOP_FLAGS)
            if has_curr_phys and not c_run:
                c["ghost"] = True
                pc = previous[i]
                if (pc["finish"] is not None or pc["flag"] in STOP_FLAGS) and i not in eng.parking:
                    c.update(straight=False, attack_ticks=0, overtake=False, deployment_kw=0., regen_kw=0., ax=0.)
                    if "power_kw" in c:
                        c["power_kw"] = 0.
                if c["finish"] is not None:
                    if pc["finish"] is None:
                        eng.parking[i] = g.turn
                    elif i in eng.parking:
                        eng.park(i, traces[i], dt)
                    continue
            if not c_run and (grid.outputs[i].rollover or grid.outputs[i].terminal):
                continue
            if not c_run or (not c["v"] and not grid):
                c["v"] = 0.
                reset(c, g.suspensions[i])
                grid.handoff(i, c)

    def fast_engine_step(orders, previous, active, traces, dt):
        rc = g.control
        if rc:
            rc.begin(previous, active)

        # Fuse the common path while retaining Python contact resolution.
        if (active and dt == 0.1
                and grid.inputs is src_in and grid.bodies is src_bd and grid.outputs is src_out):
            grid.hits = 0
            grid.free_moves = None
            grid.free_outside = None
            ers_en = (not rc.vsc and not (film and (any(film.rain) or film.average >= 0.1))) if has_ers else False
            has_duels = bool(rc and g.balanced and rc.duels)
            has_rec = bool(has_duels and rc.duels.recovery)
            if has_duels and not hasattr(rc, "free_left"):
                rc.free_left = {}
            status, states = ext.fused_physics_commit(
                sess_cap, g.turn, dt,
                orders, previous, active, traces,
                g.cars, g.pits, g.rubber,
                film.removed if film is not None else None,
                bool(film.declared) if film is not None else False,
                int(film.end) if film is not None else 0,
                g.crossings, g.peak, grid.departures,
                ers_obj.eligible if ers_obj else None,
                ers_obj.chasing if ers_obj else None,
                ers_en,
                bool(rc.vsc) if rc else False,
                rc.free_left if has_duels else None,
                rc.accelerating if (rc and g.separate_reviews) else None,
                has_duels, has_rec,
            )
            if status == 0:
                stats["fused_fast"] += 1
                if has_duels:
                    rc.free_reasons = [t["reasons"].copy() for t in traces]
                    du = rc.duels
                    if has_imp_rev:
                        du.approach.append((rc.previous, traces, rc.contacts, rc.vsc))
                    du.inputs.append(tuple([t.get("throttle", 0) if t.get("brake", 0) < 0.1 else 0 for t in traces]))
                    dpend = du.pending
                    for j in active:
                        if traces[j].get("brake", 0) > 0.8:
                            if not dpend or not any(a == j and case["deadline"] is not None for (a, _), case in dpend.items()):
                                if du.free_straight(j):
                                    du.braking[j] = (rc.turn, set())
                _finish_post_commit(orders, previous, active, traces, dt, [], rc, True)
                return
            elif status in (1, 2):
                stats["fused_edge"] += 1
                # grip20_step ran once. Use its start snapshots for contact resolution.
                if status == 1:
                    grid.combine(g, states)
                moves, work, rollovers = {}, {}, {}
                for i, c in states.items():
                    moves[i], work[i] = grid.publish(g, i, c, traces[i], dt)
                    grid.inputs[i].active = 0.
                    if grid.outputs[i].rollover:
                        rollovers[i] = grid.outputs[i].rollover
                        traces[i]["reasons"].add("rollover")
                    elif grid.outputs[i].terminal:
                        rollovers[i] = grid.outputs[i].terminal
                events = []
                transitions = eng.transitions(active, moves, previous, rollovers) if (rc and g.current_physics) else None
                contacts = RigidContacts(rc, events, transitions) if (rc and grid.refined) else (Contacts(rc, events, transitions) if rc else None)
                bounds = {i: eng.constrain(previous[i], states[i], moves[i], traces[i]) for i in active}
                if has_duels:
                    free_moves = grid.free_moves if grid.free_moves else moves
                    rc.free_left = {i: m.left for i, m in free_moves.items()}
                    rc.free_reasons = [t["reasons"].copy() for t in traces]
                    rc.duels.commands(traces, moves)
                if contacts:
                    contacts.sides(moves, traces, states, bounds)
                if grid.refined:
                    for i, c in states.items():
                        grid.impacts_done(g, i, c, traces[i])
                        if grid.outputs[i].terminal:
                            rollovers[i] = grid.outputs[i].terminal
                if contacts and g.balanced and transitions:
                    contacts.ghost_at = transitions = eng.transitions(active, moves, previous, rollovers)
                for pos, i in enumerate(active):
                    ds = eng.commit(i, previous[i], states[i], moves[i], work[i], contacts, active[:pos], traces, dt)
                    if transitions and ds != moves[i].distance:
                        moves[i].distance = ds
                        transitions = contacts.ghost_at = eng.transitions(active, moves, previous, rollovers)
                if rc and g.separate_reviews:
                    for i, t in enumerate(traces):
                        pushing = t.get("throttle", 0) >= 0.8 and not t.get("brake")
                        rc.accelerating[i] = rc.accelerating[i] + 1 if pushing else 0
                _finish_post_commit(orders, previous, active, traces, dt, events, rc, False)
                return

        # No physics step ran for status 3 (pits, reverse or recovery).
        stats["fused_fb"] += 1
        states, moves, work = {}, {}, {}
        if active:
            targets, reqs, cmds = [], [], []
            for i in active:
                c = states[i] = g.cars[i].copy()
                cmd = orders.get(i, {})
                cmds.append(cmd)
                targets.append((96.0 if cmd.get("pedal", 0.0) > 0.0 else 0.0) if direct else cmd.get("v", 0.0))
                reqs.append(cmd.get("ers", cmd.get("boost")))
            ctrl_res = ext.control_batch(
                previous, active, straights, states, targets, reqs,
                length, ds_track, 0, multi, balanced_i, wake, native_wake,
            )
            stats["control_batch"] += 1
            prep = grid.prepare
            for idx_k, i in enumerate(active):
                draft, boost, relief = ctrl_res[idx_k]
                prep(g, i, states[i], cmds[idx_k], draft, boost, relief)

        rollovers = grid.run(g, states, traces, moves, work, dt) if states else None
        events = []
        transitions = eng.transitions(active, moves, previous, rollovers) if (rc and g.current_physics) else None
        contacts = RigidContacts(rc, events, transitions) if (rc and grid.refined) else (Contacts(rc, events, transitions) if rc else None)
        bounds = {i: eng.constrain(previous[i], states[i], moves[i], traces[i]) for i in active}
        if contacts and g.balanced and rc.duels:
            free_moves = grid.free_moves if grid.free_moves else moves
            rc.free_left = {i: m.left for i, m in free_moves.items()}
            rc.free_reasons = [t["reasons"].copy() for t in traces]
            rc.duels.commands(traces, moves)
        if contacts:
            contacts.sides(moves, traces, states, bounds)
        if grid.refined:
            for i, c in states.items():
                grid.impacts_done(g, i, c, traces[i])
                if grid.outputs[i].terminal:
                    rollovers[i] = grid.outputs[i].terminal
        if contacts and g.balanced and transitions:
            contacts.ghost_at = transitions = eng.transitions(active, moves, previous, rollovers)
        for pos, i in enumerate(active):
            ds = eng.commit(i, previous[i], states[i], moves[i], work[i], contacts, active[:pos], traces, dt)
            if transitions and ds != moves[i].distance:
                moves[i].distance = ds
                transitions = contacts.ghost_at = eng.transitions(active, moves, previous, rollovers)
        if rc and g.separate_reviews:
            for i, t in enumerate(traces):
                pushing = t.get("throttle", 0) >= 0.8 and not t.get("brake")
                rc.accelerating[i] = rc.accelerating[i] + 1 if pushing else 0
        _finish_post_commit(orders, previous, active, traces, dt, events, rc, False)

    hooks.append((grid, "publish", fast_publish))
    hooks.append((grid, "prepare", fast_prepare))
    hooks.append((eng, "publish", fast_engine_publish))
    hooks.append((eng, "step", fast_engine_step))

    # RaceERS.update for ers-2/ers-3
    if ers_obj is not None and ers_obj.version in DUAL_ZONE_VERSIONS:
        def fast_ers_update(game, previous):
            en = not game.control.vsc and not (film and (any(film.rain) or film.average >= 0.1))
            ext.ers_update_v2(
                sess_cap, game.turn, en, previous, game.cars,
                ers_obj.seen, ers_obj.pending, ers_obj.eligible,
                ers_obj.chasing, ers_obj.next_chase, ers_obj.history, ers_obj.lap_bonus,
            )
            stats["ers_update"] += 1
        hooks.append((ers_obj, "update", fast_ers_update))

    # grand_prix.prepare for clean racing ticks (WeatherRace only; DirectQ uses Qualifying.prepare)
    if type(g).__name__ == "WeatherRace" and g.stewards and g.current_pits:
        orig_prepare = g.prepare
        def fast_gp_prepare(active, previous, orders):
            if g.leader_clock and g.time_laps is None and g.turn * 0.1 >= 7200:
                return orig_prepare(active, previous, orders)
            res = ext.gp_prepare_fast(sess_cap, g.turn, active, previous, orders, g.cars, g.pits, g.stewards.tickets)
            if res is None:
                return orig_prepare(active, previous, orders)
            g.crossings = []
            g.cached = None
            stats["gp_prepare"] += 1
            return res
        hooks.append((g, "prepare", fast_gp_prepare))

    # Keep Game.step and its validation, finish records and telemetry in Python.
    from road_space import Pose
    bends = []
    for entry_g, apex_g, end_g in zip(g.checkpoints[::3], g.checkpoints[1::3], g.checkpoints[2::3]):
        kv = g.rows[g.index(apex_g["s"])][8]
        if abs(kv) >= 0.0015:
            bends.append((float(entry_g["s"]), float(apex_g["s"]), float(end_g["s"]), 1 if kv > 0 else -1))
    bends.sort(key=lambda b: b[0])
    cp_entries = [float(gate["s"]) for gate in g.checkpoints if gate["phase"] == "entry"]
    turn_gates = [float(x) for x in g.track["turns"]]
    susp_a = [float(g.suspensions[i].geometry.a) for i in range(n)]
    sp_obj_init = getattr(g.control, "space", None)
    stew_cfg = {
        "corner_review": bool(sp_obj_init and sp_obj_init.corner_history is not None),
        "pair_aware": bool(sp_obj_init and sp_obj_init.pair_aware),
        "braking_review": bool(getattr(g, "braking_review", False)),
        "return_review": bool(getattr(g, "return_review", False)),
        "q_cool_pass": bool(getattr(g, "q_cool_pass", False)),
        "max_ticks": int(getattr(g, "max_ticks", 30000)),
    }
    ext.bind_stewards(sess_cap, stew_cfg, susp_a, bends, cp_entries, turn_gates, Pose)

    rc = g.control
    bp_obj = getattr(g, "blue_pairs", None)
    if bp_obj is not None:
        def fast_bp_update(ctrl):
            ext.blue_pairs_update(
                sess_cap, ctrl.turn, bool(ctrl.vsc),
                g.cars, g.pits, bp_obj, bp_obj.mask, bp_obj.passable,
            )
            stats["bp_update"] += 1
        hooks.append((bp_obj, "update", fast_bp_update))

    weav_obj = getattr(rc, "weaving", None)
    space_obj = getattr(rc, "space", None)
    if weav_obj is not None and space_obj is not None and type(weav_obj).__name__ == "DefenseReview":
        def update_contact_chain(ctrl):
            # SportingControl.contact reads this dict before calling space.hit.
            # Keep it in Python, including clean ticks and multiple hits in one tick.
            if space_obj.last:
                space_obj.last = {
                    pair: ctrl.turn if pair in ctrl.touching else tick
                    for pair, tick in space_obj.last.items() if ctrl.turn - tick <= 3
                }

        def fast_def_review(ctrl, traces):
            ext.defense_review(
                sess_cap, ctrl.turn, bool(ctrl.vsc), bool(ctrl.yellow), bool(g.done),
                ctrl, g.cars, g.pits, traces,
                getattr(ctrl, "free_left", None),
                ctrl.touching,
                ctrl.duels.pending if ctrl.duels else None,
            )
            update_contact_chain(ctrl)
            stats["def_review"] += 1
        hooks.append((weav_obj, "review", fast_def_review))

        orig_hit = space_obj.hit
        def fast_space_hit(ctrl, i, j, *, lateral=True):
            ext.sync_space_to_py(sess_cap, space_obj)
            if space_obj.bends is None:
                space_obj.corners(ctrl, [])
            return orig_hit(ctrl, i, j, lateral=lateral)
        hooks.append((space_obj, "hit", fast_space_hit))

        def fast_space_observe(ctrl, i):
            return ext.space_observe_dict(sess_cap, i, g.cars)
        hooks.append((space_obj, "observe", fast_space_observe))

    if rc is not None and type(rc).__name__ == "SportingControl" and g.balanced and g.separate_reviews:
        orig_rc_review = rc.review
        has_blue_obj = rc.blue is not None
        blue_win = rc.blue.windows if has_blue_obj else None
        pace_ticks = rc.pace_review.ticks if rc.pace_review else None
        has_weav_def = (weav_obj is not None and space_obj is not None and type(weav_obj).__name__ == "DefenseReview")

        def fast_rc_review(traces, orders=None):
            if (not rc.vsc and not rc.zones and not rc.new and not rc.touching
                    and not rc.candidates and not rc.pushes and not rc.pressure
                    and not rc.yellow_entries and not rc.squeeze_ticks
                    and not getattr(rc, "recoveries", None) and not rc.limit_ticks and not rc.off_track
                    and not getattr(rc, "course_hold", False)
                    and not (rc.duels and rc.duels.pending)
                    and not (stew and stew.passes)
                    and rc.turn < g.max_ticks and len(g.cars) > 1
                    and (weav_obj is None or has_weav_def)):
                handled = ext.sporting_review_fast(
                    sess_cap, rc.turn, bool(g.done),
                    rc, rc.active, g.cars, rc.previous, g.pits, traces, orders,
                    rc.slow, rc.stationary, rc.obstructing, rc.slow_debt, rc.recovery_until,
                    pace_ticks, getattr(rc, "free_left", None),
                    bp_obj, bp_obj.mask if bp_obj else None, bp_obj.passable if bp_obj else None,
                    has_blue_obj, blue_win,
                )
                if handled:
                    if has_weav_def:
                        update_contact_chain(rc)
                    if rc.investigated:
                        rc.investigated.clear()
                    rc.contacts = rc.touching
                    rc.blocked_ticks = 0
                    if rc.ties:
                        rc.ties.clear()
                    stats["rc_fast"] += 1
                    return
            stats["rc_fb"] += 1
            return orig_rc_review(traces, orders)
        hooks.append((rc, "review", fast_rc_review))

    # Bind pit_integrate() + weather.Film.update()
    from contacts import Motion
    from physics import TyreWork
    import pit as pit_mod
    rows_k_f = [float(r[8]) for r in g.rows]
    rows_grade_f = [float(r[5]) for r in g.rows]
    bumps_f = [float(b) for b in g.bumps] if g.machines else [0.0] * len(g.rows)
    mach_cfgs = []
    for i in range(n):
        m = g.machines[i] if g.machines else None
        su = g.suspensions[i]
        mach_cfgs.append({
            "present": m is not None,
            "legacy": bool(m.legacy) if m else False,
            "mass": float(su.mass),
            "engine_kw": float(m.engine_kw) if m else 620.0,
            "motor": float(m.motor) if m else 100.0,
            "deploy": float(m.deploy) if m else 1.0,
            "draw": float(m.draw) if m else 100.0,
            "drag": float(m.drag) if m else 1.4,
            "wings": float(m.wings) if m else 1.2,
            "floor": float(m.floor) if m else 1.2,
            "aero_bias": float(m.aero_bias) if m else 0.0,
            "floor_shift": float(m.floor_shift) if m else 0.0,
            "sensitivity": float(m.sensitivity) if m else 1.0,
            "gap": float(m.gap) if m else 40.0,
            "bump_loss": float(m.bump_loss) if m else 0.0,
            "spring": float(m.spring) if m else 0.0,
            "damper": float(m.damper) if m else 0.0,
            "balance": float(m.balance) if m else 0.0,
            "cool": float(m.cool) if m else 0.0,
            "front": float(su.geometry.front),
            "a": float(su.geometry.a),
            "b": float(su.geometry.b),
            "cg_height": float(su.height),
            "susp_k": float(su.k),
            "sprung": [float(x) for x in su.sprung],
            "susp_d": [float(x) for x in su.d],
        })
    ext.bind_pit(sess_cap, rows_k_f, rows_grade_f, bumps_f, mach_cfgs, 1 if g.machines else 0, 1 if getattr(g, "aero_energy", False) else 0)

    def fast_pit_step(i, trace, dt):
        old = g.cars[i]
        c = old.copy()
        c["straight"] = False
        c["attack_ticks"] = 0
        c["overtake"] = False
        route = pit_mod.Route(g, i)
        command = route.command(c, dt)
        trace["reasons"].add("pit")
        trace["pit_target"] = round(command["v"], 4)
        motion, work, rt_peak = ext.pit_integrate(
            sess_cap, i, g.turn, dt, c,
            float(command.get("v", 0.0)), float(command.get("left", c["left"])),
            bool(g.control and g.control.vsc),
            g.rubber[i], g.suspensions[i], trace,
            float(route.start), float(route.end), float(route.origin), float(route.length),
            route.tangent is not None, float(route.tangent or 0.0), float(route.peak),
            Motion, TyreWork,
        )
        route.peak = rt_peak
        eng.constrain(old, c, motion, trace)
        if stew:
            trace["controller"] = "CONTROLLER"
            trace["target_left"] = c["line_target"]
        speed = eng.impact(i, c, motion.speed, trace) if "wall" in trace["reasons"] else motion.speed
        c["v"] = speed
        c["left"] = motion.left
        if motion.slide:
            c["slides"] += 1
        if g.track.get("pitUnderpass") and c["lane"] == "OUT" and c["s"] < g.pits[i]["line"] + g.exit:
            x = c["s"] - g.pits[i]["line"]
            for gate in g.checkpoints[:3]:
                if x < gate["s"] <= x + motion.distance:
                    c["passed"] += 1
        elif g.guided_exit and c["lane"] == "OUT" and c["s"] + (motion.distance if g.balanced else 0.0) >= g.pits[i]["line"] + g.exit:
            c["passed"] = g._crossings(old, motion.distance, c["left"])
        eng.publish(i, old, c, motion, work, motion.distance, trace, dt)
        g.advance(i, motion.distance)
        stats["pit_integrate"] += 1
        return route.peak
    hooks.append((eng, "pit_step", fast_pit_step))

    if film is not None and film.end != 0:
        def fast_film_update(second):
            ws, decl = ext.film_update(
                sess_cap, int(second), int(film.start), int(film.end),
                float(film.centre), float(film.width), float(film.intensity),
                float(film.drift), float(film.wind),
                film.drain, film.removed, int(film.wet_seconds), bool(film.declared),
            )
            film.wet_seconds = ws
            film.declared = decl
            stats["film_update"] += 1
        hooks.append((film, "update", fast_film_update))


def _restore_review(game, ext, capsule):
    """Hand rolling defence and corner state back to the Python judge."""
    from defense import Defense, Duel, Sample

    rc = game.control
    review = rc.weaving
    space = rc.space
    ext.sync_space_to_py(capsule, space)
    if space.bends is None:
        space.corners(rc, [])  # initialize static bend metadata without taking another sample
    approach, defended, charged, pending, pairs = ext.review_state(capsule)
    space.approach = dict(approach)
    review.entries = [gate["s"] for gate in game.checkpoints if gate["phase"] == "entry"]
    review.defended = {i: Defense(*row) for i, row in defended}
    review.charged = dict(charged)
    review.pending = dict(pending)
    review.pairs = {}
    for key, braking, coasting, opening, samples, recent, covers in pairs:
        pair = review.pairs[key] = Duel()
        pair.braking = None if braking < 0 else braking
        pair.coasting = coasting
        pair.frames.extend(Sample(*sample) for sample in samples)
        pair.pursuit.opening = opening
        pair.pursuit.recent.extend(recent)
        pair.pursuit.covers.extend(covers)


@contextmanager
def accelerated(g, *, wire=True, decode=True, physics=True, strict=False):
    """Wrap one fresh game. On unsupported setups yield None, or raise with strict=True.

    Only setup failures fall back. Never retry a step or driver call after mutation.
    """
    stats = {
        "enabled": False,
        "profile": None,
        "fallback_wire": 0,
        "fallback_phys": 0,
        "encode_seat": 0,
        "decode_action": 0,
        "tick_bots": 0,
        "fused_fast": 0,
        "fused_edge": 0,
        "fused_fb": 0,
        "ers_update": 0,
        "gp_prepare": 0,
        "rc_fast": 0,
        "rc_fb": 0,
        "bp_update": 0,
        "def_review": 0,
        "pit_integrate": 0,
        "film_update": 0,
        "grid_publish": 0,
        "grid_prepare": 0,
        "tyre_update": 0,
        "control_batch": 0,
    }
    try:
        profile, extended = _check_game(g)
        ext = _load_native(extended)
        sess_cap, pins = _build_session(g, ext)
    except (ValueError, OSError, RuntimeError, ImportError, subprocess.SubprocessError):
        if strict:
            raise
        yield None
        return

    stats["profile"] = profile
    hooks = []
    orig_encode = g.encode
    orig_decode = g.decode

    if wire:
        src_in, src_bd, src_out = pins[0], pins[1], pins[2]
        ers = getattr(g, "ers", None)
        ctrl = g.control

        def fast_encode(i):
            if type(i) is not int or not 0 <= i < len(g.cars):
                return orig_encode(i)
            turn = g.turn
            if (turn == 0 or g.q_tyres
                    or g.engine.grid.inputs is not src_in
                    or g.engine.grid.bodies is not src_bd
                    or g.engine.grid.outputs is not src_out):
                stats["fallback_wire"] += 1
                return orig_encode(i)
            res = ext.encode_seat(
                sess_cap, g, turn, i,
                g.cars, g.pits, g.stewards.tickets, g.rubber, g.stock,
                ctrl, getattr(ctrl, "previous", None),
                ers.eligible if ers else None,
                ers.chasing if ers else None,
                False,
            )
            if res is None:
                stats["fallback_wire"] += 1
                return orig_encode(i)
            stats["encode_seat"] += 1
            return res

        hooks.append((g, "encode", fast_encode))

    if decode:
        def fast_decode(i, line):
            if type(line) is not str or not line.isascii() or "\0" in line:
                return orig_decode(i, line)
            res = ext.decode_action(sess_cap, line)
            if res is None:
                return orig_decode(i, line)
            stats["decode_action"] += 1
            return res

        hooks.append((g, "decode", fast_decode))

    if physics:
        try:
            _install_physics(g, ext, sess_cap, pins, stats, hooks)
        except (ValueError, OSError, RuntimeError, ImportError):
            if strict:
                raise
            yield None
            return

    if any(attr in vars(obj) for obj, attr, _ in hooks):
        if strict:
            raise ValueError("An existing hook would be overwritten")
        yield None
        return
    applied = []
    try:
        for obj, attr, fn in hooks:
            setattr(obj, attr, fn)
            applied.append((obj, attr))
        stats["enabled"] = True
        yield TurboHandle(g, ext, sess_cap, pins, stats, orig_encode, orig_decode)
    finally:
        stats["enabled"] = False
        for obj, attr in reversed(applied):
            delattr(obj, attr)
        if stats["def_review"] or stats["rc_fast"]:
            space = getattr(g.control, "space", None)
            if space is not None:
                _restore_review(g, ext, sess_cap)
