"""Build the optional CPython extension in the per-user AIF1 cache."""
from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile

SRC = Path(__file__).resolve().parent
SOURCES = ("turbo_core.cpp", *sorted(p.name for p in SRC.glob("turbo_*.hpp")))


def build(extended):
    from arena.core import find_compiler

    if (sys.implementation.name != "cpython" or sysconfig.get_config_var("Py_GIL_DISABLED")
            or not (3, 10) <= sys.version_info[:2] <= (3, 14)
            or sys.maxsize <= 2**32 or sys.float_info.mant_dig != 53):
        raise RuntimeError("TurboJudge requires 64-bit CPython 3.10–3.14 with the GIL")
    compiler = find_compiler()
    if not compiler:
        raise RuntimeError("TurboJudge requires a C++17 compiler. Set CXX to g++ or clang++.")
    compiler = str(Path(shutil.which(compiler) or compiler).resolve())
    include = Path(sysconfig.get_path("include"))
    if not (include / "Python.h").is_file():
        raise RuntimeError("Missing Python.h. Install development headers matching this Python.")
    # Match Grip-20 floating-point evaluation. Do not enable fast-math or contraction.
    # CPython's x**2 calls libm pow. GCC can fold pow(x, 2.0) to x*x at -O3,
    # changing the last bit of tyre grip on glibc and the following frame.
    args = ["-fno-builtin-pow", "-std=c++17", "-O3", "-ffp-contract=off", "-fno-fast-math", "-fno-math-errno",
            "-DNDEBUG", "-pthread", "-I" + str(include)]
    plat = sysconfig.get_path("platinclude")
    if plat and Path(plat) != include:
        args.append("-I" + plat)
    if extended:
        args.append("-DTURBO_EXTENDED_RULES")
    libs = []
    if os.name == "nt":
        args += ["-shared", "-static"]
        suffix = "_d" if hasattr(sys, "gettotalrefcount") else ""
        lib = Path(sys.base_prefix) / "libs" / f"python{sys.version_info.major}{sys.version_info.minor}{suffix}.lib"
        if not lib.is_file():
            raise RuntimeError("Missing CPython import library " + lib.name)
        libs.append(str(lib))
    elif sys.platform == "darwin":
        args += ["-bundle", "-fPIC", "-undefined", "dynamic_lookup"]
    else:
        args += ["-shared", "-fPIC"]
    abi = sysconfig.get_config_var("EXT_SUFFIX")
    digest = hashlib.sha256()
    stamp = Path(compiler).stat()
    digest.update(repr((platform.machine(), sys.version, abi, compiler, stamp.st_mtime_ns,
                        stamp.st_size, args, libs)).encode())
    digest.update(Path(__file__).read_bytes())
    for name in SOURCES:
        digest.update(name.encode() + b"\0" + (SRC / name).read_bytes())
    dest = Path.home() / ".cache" / "aif1" / "turbojudge" / digest.hexdigest()[:24]
    target = dest / ("_turbojudge" + abi)
    if target.is_file():
        return target
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        # Relative paths also work with MinGW when the checkout path is not ASCII.
        for name in SOURCES:
            shutil.copyfile(SRC / name, Path(temp) / name)
        command = [compiler, *args, "turbo_core.cpp", *libs, "-o", target.name]
        result = subprocess.run(command, cwd=temp, capture_output=True, timeout=180)
        if result.returncode:
            raise RuntimeError("TurboJudge compilation failed\n" + result.stderr.decode(errors="replace"))
        try:
            os.replace(Path(temp) / target.name, target)
        except PermissionError:
            if not target.is_file():  # A concurrent Windows process may have loaded it.
                raise
    return target


def load(extended):
    path = build(extended)
    spec = importlib.util.spec_from_file_location("_turbojudge", path)
    if spec is None or spec.loader is None:
        raise ImportError("Cannot load the TurboJudge extension")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
