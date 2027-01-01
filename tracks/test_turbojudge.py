"""Local TurboJudge differential tests. Never import or run submissions."""
import ctypes as ct
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from unittest.mock import patch

from arena.core import find_compiler
from bench_turbojudge import check, race
from turbojudge import accelerated, _rules


class FallbackTests(unittest.TestCase):
    def test_unsupported(self):
        with accelerated(object()) as fast:
            self.assertIsNone(fast)
        with self.assertRaisesRegex(ValueError, "Unsupported session"):
            with accelerated(object(), strict=True):
                self.fail("expected an unsupported session")

    def test_unknown_rules(self):
        with patch.object(_rules, "fingerprint", return_value="unknown"):
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                _rules.identify(Path(__file__).parent)


class TurboJudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if (sys.implementation.name != "cpython" or sysconfig.get_config_var("Py_GIL_DISABLED")
                or sys.maxsize <= 2**32 or not (3, 10) <= sys.version_info[:2] <= (3, 14)):
            raise unittest.SkipTest("TurboJudge requires 64-bit CPython 3.10–3.14 with the GIL")
        if not find_compiler() or not (Path(sysconfig.get_path("include")) / "Python.h").is_file():
            raise unittest.SkipTest("Install a C++17 compiler and CPython headers")
        if _rules.fingerprint(Path(__file__).parent) not in _rules.PROFILES:
            raise unittest.SkipTest("No TurboJudge profile for the current rules")

    def test_paired_replays(self):
        for seats, mode, track, weather in [(1, "short", "monaco", "dry"),
                                           (4, "Q", "spa", "dry"),
                                           (6, "gp", "silverstone", "showers"),
                                           (12, "short", "monza", "rain")]:
            with self.subTest(mode=mode, track=track, weather=weather):
                args = seats, mode, track, weather
                tape, stats = check(race(*args), race(*args), 140)
                self.assertEqual(len(tape), 140)
                self.assertGreater(stats["encode_seat"], 0)
                self.assertGreater(stats["decode_action"], 0)
                self.assertGreater(stats["pit_integrate" if mode == "Q" else "fused_fast"], 0)

    def test_new_circuit_rules(self):
        for track, laps in (("bahrain", 12), ("nordschleife", 4)):
            with self.subTest(track=track):
                args = 12, "short", track, "dry"
                reference, game = race(*args), race(*args)
                with accelerated(game, strict=True):
                    wire = game.encode(0)
                    self.assertEqual(wire, reference.encode(0))
                    obs = json.loads(wire)
                    self.assertEqual(obs["total_laps"], laps)
                    self.assertEqual(obs.get("optional_stop", False), laps == 4)
                    self.assertEqual(len(obs["layout"]), reference.length // 2)
                tape, stats = check(reference, race(*args), 60)
                self.assertEqual(len(tape), 60)
                self.assertGreater(stats["fused_fast"], 0)

    def test_fallback_keeps_methods(self):
        game = race()
        original = game.encode, game.decode, game.engine.step
        with patch("turbojudge._load_native", side_effect=RuntimeError("build failed")):
            with accelerated(game) as fast:
                self.assertIsNone(fast)
                self.assertEqual(original, (game.encode, game.decode, game.engine.step))
            with self.assertRaisesRegex(RuntimeError, "build failed"):
                with accelerated(game, strict=True):
                    self.fail("expected a build failure")
        with patch.object(_rules, "fingerprint", return_value="unknown"):
            with accelerated(game) as fast:
                self.assertIsNone(fast)
        game.step({})
        with accelerated(game) as fast:
            self.assertIsNone(fast)
        self.assertEqual(original, (game.encode, game.decode, game.engine.step))

    def test_exception_and_nested_contexts(self):
        game = race()
        original = game.encode, game.decode, game.engine.step
        with self.assertRaisesRegex(RuntimeError, "caller"):
            with accelerated(game, strict=True) as fast:
                outer = game.encode
                with accelerated(game) as nested:
                    self.assertIsNone(nested)
                    self.assertIs(game.encode, outer)
                game.step({})
                raise RuntimeError("caller")
        self.assertFalse(fast.stats["enabled"])
        self.assertEqual(original, (game.encode, game.decode, game.engine.step))
        self.assertEqual(game.turn, 1)
        with self.assertRaises(RuntimeError):
            fast.tick_bots([])

    def test_handoff_mid_duel(self):
        # A small field forms a defending pair early on the Shanghai straight.
        original, game = race(), race()
        check(original, game, 42)
        a, b = original.control.weaving, game.control.weaving
        self.assertEqual(vars(a.space), vars(b.space))
        self.assertEqual(a.pairs.keys(), b.pairs.keys())
        for key, pair in a.pairs.items():
            self.assertEqual(pair.frames, b.pairs[key].frames)
            self.assertEqual(vars(pair.pursuit), vars(b.pairs[key].pursuit))
        for _ in range(40):
            self.assertEqual(original.step({}), game.step({}))

    def test_contact_history_expires(self):
        # A previous contact must not suppress a new investigation after three clean ticks.
        original, game = race(), race()
        with accelerated(game, strict=True):
            for ref in (original, game):
                ref.control.space.last[(0, 1)] = 0
            for turn in range(1, 5):
                self.assertEqual(original.step({}), game.step({}))
                self.assertEqual(original.control.space.last, game.control.space.last)
                self.assertEqual((0, 1) in game.control.space.last, turn <= 3)

    def test_committed_drive_through(self):
        original, game = race(), race()
        with accelerated(game, strict=True) as fast:
            for ref in (original, game):
                ref.step({})
                ref.stewards.issue(1, "test", 5)
                ticket = ref.stewards.issue(1, "test", "DRIVE_THROUGH")
                ref.stewards.change(ticket, "COMMITTED")
            for seat in (0, 1):
                self.assertEqual(original.encode(seat), game.encode(seat))
            obs = json.loads(game.encode(1))
            self.assertEqual(obs["cars"][1]["penalties"], ["TIME", "DRIVE_THROUGH"])
            self.assertEqual(obs["car"]["pending_penalties"][-1]["status"], "COMMITTED")
            self.assertGreater(fast.stats["encode_seat"], 0)

    def test_thin_frames_and_retirement(self):
        original, game = race(), race()
        for ref in (original, game):
            ref.sample_stride = 0
            ref.record_telemetry = False
        with accelerated(game, strict=True):
            for tick in range(20):
                if tick == 6:
                    original.retire(2)
                    game.retire(2)
                self.assertEqual(original.encode(0), game.encode(0))
                orders = {0: original.decode(0, "D 1 0 0 0")}
                self.assertEqual(original.step(orders), game.step(orders))
        self.assertEqual(original.result(), game.result())

    def test_hook_conflict(self):
        g = race()
        original = g.engine.grid.publish
        g.engine.grid.publish = original
        with accelerated(g) as fast:
            self.assertIsNone(fast)
        self.assertIs(g.engine.grid.publish, original)
        self.assertNotIn("encode", vars(g))
        self.assertNotIn("step", vars(g.engine))

    def test_switches(self):
        for options in (dict(physics=False), dict(wire=False, decode=False)):
            with self.subTest(options=options):
                original, game = race(), race()
                with accelerated(game, strict=True, **options):
                    for _ in range(15):
                        self.assertEqual(original.encode(1), game.encode(1))
                        orders = {1: game.decode(1, "D 1 0 0 0")}
                        self.assertEqual(original.step(orders), game.step(orders))

    def test_parser_matches_direct(self):
        lines = [
            "D 0 0 0 0", "E -1 +.55 3 6", "D 0.1234567890123456789 -1e-8 1 2",
            "R 1 -.55 0 0", "R 1 0 1 0", "D 0x1p-2 0 0 0", "D inf 0 0 0",
            "D 0 0 0 2 7", "D 0 -0 0 0 1", "D -0 0 0 0 3", "D nan 0 0 0",
            "D 1.00001 -.5 0 0", "D .5 0.56 0 0", "D 0 0 2 2", "D \x000 0 0 0",
            "D 0_0 0 0 0", "D\u30001 0 0 0", "D 0 0 0 0 bad", "D 1 0 0 0 1 2",
        ]
        for mode in ("short", "Q"):
            game = race(mode=mode)
            decode = game.decode
            with accelerated(game, strict=True, physics=False):
                for line in lines:
                    with self.subTest(mode=mode, line=line):
                        try:
                            expected = decode(0, line)
                        except ValueError as exc:
                            with self.assertRaises(ValueError) as caught:
                                game.decode(0, line)
                            self.assertEqual(str(exc), str(caught.exception))
                        else:
                            self.assertEqual(json.dumps(expected), json.dumps(game.decode(0, line)))

    def test_trusted_dispatch(self):
        # Run in a child to release the loaded Windows DLL before deleting the directory.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "probe.cpp").write_text(PROBE, encoding="ascii")
            options = ["-shared", "-static"] if sys.platform == "win32" else ["-shared", "-fPIC"]
            subprocess.run([find_compiler(), "-std=c++17", *options, "probe.cpp", "-o", "probe.dll"],
                           cwd=root, check=True, timeout=90)
            subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()),
                            "--dispatch", str(root / "probe.dll")], check=True, timeout=120)


# Four entry points, each with a private static output buffer shared by two seats.
PROBE = r"""
#include <atomic>
#include <chrono>
#include <cstdio>
#include <thread>
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

static std::atomic<int> peak{0}, active{0}, collisions{0};
API int concurrency() { return peak.exchange(0); }
API int conflicts() { return collisions.load(); }
template<int Group>
const char* reply(void* handle, const char* wire) {
    static std::atomic<int> busy{0};
    static char buffer[32];
    if (busy.fetch_add(1)) ++collisions;
    int now = ++active;
    int old = peak.load();
    while (old < now && !peak.compare_exchange_weak(old, now)) {}
    int* data = static_cast<int*>(handle);
    ++data[1];
    std::this_thread::sleep_for(std::chrono::milliseconds(2));
    std::snprintf(buffer, sizeof buffer, "D .%d 0 0 0", data[0]);
    --active;
    --busy;
    if (data[0] == -1) return "\xff";
    return wire && *wire == '{' ? buffer : nullptr;
}
API const char* a(void* p, const char* w) { return reply<0>(p, w); }
API const char* b(void* p, const char* w) { return reply<1>(p, w); }
API const char* c(void* p, const char* w) { return reply<2>(p, w); }
API const char* d(void* p, const char* w) { return reply<3>(p, w); }
"""


def dispatch_probe(path):
    test = unittest.TestCase()
    drivers = []
    for name in "abcd":
        lib = ct.CDLL(path)
        lib.answer = getattr(lib, name)
        lib.answer.argtypes = [ct.c_void_p, ct.c_char_p]
        lib.answer.restype = ct.c_char_p
        drivers.append(lib)
    state = [(ct.c_int * 2)(i, 0) for i in range(8)]
    bots = [(drivers[i % 4], ct.addressof(row)) for i, row in enumerate(state)]
    game = race(len(bots))
    with accelerated(game, strict=True) as fast:
        for bad in (bots[:-1], [(drivers[0], 0)] + bots[1:]):
            with test.assertRaises(ValueError):
                fast.tick_bots(bad)
        for tick, threads in enumerate((1, 4, 2, 1, 3, 2), 1):
            if tick == 4:
                bots[0], bots[1] = bots[1], bots[0]
            orders = fast.tick_bots(bots, threads=threads)
            test.assertEqual(list(orders), list(range(8)))
            test.assertEqual([row[1] for row in state], [tick] * 8)
            test.assertEqual([order["pedal"] for order in orders.values()],
                             [ct.c_int.from_address(ptr).value / 10 for _, ptr in bots])
            test.assertLessEqual(lib.concurrency(), threads)
            test.assertEqual(lib.conflicts(), 0)
            game.step(orders)
        test.assertEqual(fast.stats["tick_bots"], 5)
        game.retire(7)
        test.assertNotIn(7, fast.tick_bots(bots, threads=2))
        test.assertEqual(state[7][1], 6)
        # A failed reply must propagate once, without dispatching the batch again.
        state[6][0] = -1
        with test.assertRaises(UnicodeDecodeError):
            fast.tick_bots(bots, threads=2)
        test.assertEqual(state[6][1], 8)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--dispatch":
        dispatch_probe(sys.argv[2])
    else:
        unittest.main()
