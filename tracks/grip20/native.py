"""Local C++17 build and a fixed-layout, one-call-per-grid interface."""
import ctypes as C
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile


def scalars(names):
    return [(name, C.c_double) for name in names.split()]


Four = C.c_double*4
Vector = C.c_double*3


class Sample(C.Structure):
    _fields_ = [("p", Vector), ("f", Vector)] + scalars("curvature width bound wall_l wall_r bump")


class Rules(C.Structure):
    _fields_ = [("shift_speed", C.c_double*8)] + scalars("shift_rpm idle shift_ms capacity cells_per_m") + [
        ("water", Vector*64)] + scalars("coupled geometric_progress open_speed wing_cushion stable_spin")


class Machine(C.Structure):
    _fields_ = scalars("mass front height width spring") + [("damping", C.c_double*2)] + scalars(
        "gap wings bias floor shift sensitivity drag mu rough engine motor deploy")


class Wheel(C.Structure):
    _fields_ = scalars("z dz omega angle sx sy disc flat flat_x flat_y flat_x2 flat_y2 grain blister")


class Knot(C.Structure):
    _fields_ = [("p", Vector), ("v", Vector), ("w", Vector), ("q", Four)] + scalars("s left")


class Impact(C.Structure):
    _fields_ = scalars("a b time closing impulse part_a part_b") + [("normal", Vector), ("point", Vector)]


class Body(C.Structure):
    _fields_ = [("p", Vector), ("v", Vector), ("w", Vector), ("q", Four), ("wheel", Wheel*4)] + scalars(
        "steer s left speed side yaw rate ready") + [("trail", (C.c_double*5)*24)] + scalars("head samples") + [
        ("damage", C.c_double*6)]


class Input(C.Structure):
    _fields_ = scalars("active s left speed side yaw rate steer heave pitch roll "
                      "pedal request draft relief damage straight attack boost vsc "
                      "derate energy allowance recharge gear shift hold from_rpm") + [
        ("grip", Four)] + scalars("entry depth inner pit_side pit_speed refined rolling_cleanup front_conduction kind optimum") + [
        ("skin", Four), ("core", Four), ("life", Four)] + scalars("dirty_l dirty_r dirty_rear lap front_loss rear_loss until reverse_floor blue_mask")


class Output(C.Structure):
    _fields_ = [(field, Four) for field in
                "load mean_load limit travel slip work ratio alpha fx fy gap hub".split()] + [
        ("path", Vector*4)] + scalars("pitch roll heave vertical front rear lateral fy_front fy_rear "
                                     "brake drive mean_fy_front mean_fy_rear drag resistance scrub electric regen power motor heat shifted throttle pressure "
                                     "off outside kerb impact slide bottom lifted travel_m rollover") + [
        (field, Four) for field in "toe camber dx dy shock transfer brake_j exchange wear water aquaplane disc_transfer".split()] + [
        ("path3d", Knot*5)] + scalars("terminal wall_part wall_impulse wall_time damage") + [
        ("wall_point", Vector), ("check_pairs", C.c_double), ("detached", C.c_double*6), ("released", Vector*6)]


ROOT = Path(__file__).resolve().parent
SOURCES = (*sorted(p.name for p in ROOT.glob("*.hpp")), "kernel.cpp")


class CompilerUnavailable(RuntimeError):
    pass


def build():
    """Build only the bundled judge sources. Never invoke a shell or a driver."""
    flags = ["-std=c++17", "-O3", "-ffp-contract=off", "-fno-math-errno"]
    if os.name == "nt":
        suffix = ".dll"
        flags += ["-shared", "-static"]
    elif sys.platform == "darwin":
        suffix = ".dylib"
        flags += ["-dynamiclib", "-fPIC"]
    else:
        suffix = ".so"
        flags += ["-shared", "-fPIC"]
    cxx = os.environ.get("CXX")
    identity = (sys.platform, platform.machine(), C.sizeof(C.c_void_p), flags, cxx)
    digest = hashlib.sha256(repr(identity).encode())
    for name in SOURCES:
        digest.update((ROOT/name).read_bytes())
    cache = Path.home()/".cache"/"aif1"/"grip20"
    dst = cache/(digest.hexdigest()[:24]+suffix)
    if dst.is_file():
        return dst
    from arena.core import find_compiler
    compiler = find_compiler()
    if not compiler:
        raise CompilerUnavailable("Grip-20 requires a C++17 compiler. Set CXX to g++ or clang++.")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        output = Path(tmp)/dst.name
        cmd = [compiler, *flags, str(ROOT/"kernel.cpp"), "-o", str(output)]
        run = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=120)
        if run.returncode:
            raise RuntimeError("Grip-20 build failed\n"+run.stderr.decode(errors="replace"))
        try:
            os.replace(output, dst)
        except PermissionError:
            if not dst.is_file():  # another Windows judge may already have loaded it
                raise
    return dst


@lru_cache(maxsize=1)
def library():
    dll = C.CDLL(str(build()))
    dll.grip20_layout.argtypes = [C.c_int]*7
    dll.grip20_layout.restype = C.c_int
    if not dll.grip20_layout(*map(C.sizeof, (Sample, Machine, Rules, Input, Body, Output, Impact))):
        raise RuntimeError("Grip-20 native layout mismatch")
    dll.grip20_step.argtypes = [C.POINTER(Sample), C.c_int, C.c_double, C.POINTER(Rules),
                                C.POINTER(Machine), C.POINTER(Input), C.POINTER(Body),
                                C.POINTER(Output), C.c_int]
    dll.grip20_step.restype = C.c_int
    dll.grip20_pairs.argtypes = dll.grip20_step.argtypes + [C.POINTER(Impact)]
    dll.grip20_pairs.restype = C.c_int
    return dll
