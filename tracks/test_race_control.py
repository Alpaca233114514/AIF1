import json
import unittest

from game import Game, ROOT, MARGIN
from race_control import MIN_TICKS, RECOVERY_TICKS, VSC_SPEED, running
from ladder_rules import points
from verify import verify


def grid(*cars):
    g = Game(len(cars), 0)
    for c, (s, left, v) in zip(g.cars, cars):
        c.update(s=s, left=left, v=v)
    return g


def full(g):
    return {i: dict(v=96, left=c["left"], boost=1) for i, c in enumerate(g.cars)}


class Traffic(unittest.TestCase):
    def separated(self, g):
        for i, c in enumerate(g.cars):
            for o in g.cars[:i]:
                if running(o) and running(c):
                    self.assertTrue(abs(c["s"]-o["s"]) >= (c["length"]+o["length"])/2-1e-7 or
                                    abs(c["left"]-o["left"]) >= (c["width"]+o["width"])/2-1e-7,
                                    (g.turn, c, o))

    def test_pass_requires_width(self):
        for lane in [0, 1.99, 2., -2.1]:
            g = grid((100, 0, 32), (106, lane, 28))
            for _ in range(20):
                g.step({0:g.decode(0,"32 0"), 1:g.decode(1,f"28 {lane}")})
                self.separated(g)
            self.assertEqual(g.cars[0]["s"] > g.cars[1]["s"], abs(lane) >= 2)
            self.assertFalse(g.control.yellow)

    def test_impact_protects_whole_train(self):
        g = grid((300,0,20), *((300-8*i,0,85) for i in range(1,22)))
        f = g.step(full(g))
        self.assertEqual(f["control"]["flag"], "YELLOW")
        self.assertEqual(f["cars"][1]["reason"], "rear_end")
        self.assertEqual(f["cars"][1]["v"], 0)
        self.assertEqual(f["control"]["incidents"][0]["seat"], 1)
        self.assertEqual(g.observe(2)["control"], f["control"])
        self.separated(g)
        fuel = [c["boost"] for c in g.cars]
        for _ in range(MIN_TICKS):
            self.assertTrue(g.control.yellow)
            g.step(full(g))
            self.assertTrue(all(c["v"] <= VSC_SPEED+1e-8 for c in g.cars))
            self.separated(g)
        self.assertFalse(g.control.yellow)
        self.assertEqual(fuel, [c["boost"] for c in g.cars])
        self.assertEqual([c["strikes"] for c in g.cars], [0,1]+[0]*20)
        self.assertEqual([c["penalty_s"] for c in g.cars], [0,10]+[0]*20)
        self.assertGreater(g.cars[1]["s"]-f["cars"][1]["s"],12)
        self.assertEqual(f["control"]["incidents"][0]["ticks"], RECOVERY_TICKS)

    def test_missed_gate_no_undertaking_or_phantom_gate(self):
        g = Game(3,0)
        cp = g.checkpoints[0]
        g.cars[0].update(s=cp["s"]-.45, left=cp["halfWidth"]-MARGIN-.01, v=10.)
        g.cars[1].update(s=cp["s"]-8, left=-3, v=95.)
        g.cars[2].update(s=cp["s"]-9, left=0, v=96.)
        g.step({**full(g),0:g.decode(0,"15 9")})
        self.assertEqual(g.cars[0]["reason"], "missed_gate")
        for _ in range(35):
            g.step({**full(g),0:g.decode(0,"0 0")})
            self.assertTrue(g.control.yellow)
            self.assertTrue(all(c["passed"] == 0 for c in g.cars))
            self.assertLess(g.cars[2]["s"],g.cars[1]["s"])
        for _ in range(20):
            g.step(full(g))
        self.assertFalse(g.control.yellow)
        self.assertEqual([c["strikes"] for c in g.cars], [1,0,0])
        self.assertEqual([c["penalty_s"] for c in g.cars], [5,0,0])
        self.assertTrue(all(c["passed"] >= 1 for c in g.cars))

    def test_repeated_squeeze_only_penalizes_intruder(self):
        g = grid((100,0,25),(100,2,25))
        for _ in range(30):
            g.step({0:g.decode(0,"25 2"),1:g.decode(1,"25 2")})
            self.separated(g)
        self.assertEqual(g.cars[0]["flag"], "BLACK")
        self.assertEqual(g.cars[0]["reason"], "squeeze")
        self.assertEqual(g.cars[1]["strikes"],0)
        self.assertEqual([c["penalty_s"] for c in g.cars], [10,0])
        self.assertEqual([p["turn"] for p in g.result()["stats"]["penalties"]], [10,20])
        self.assertEqual(g.result()["score"][0],0)
        self.assertFalse(g.control.yellow)

    def test_penalty_reverses_finish_preserves_clock_and_replays(self):
        for enabled in (False, True):
            g = Game(2,0,penalties=enabled)
            doc = dict(names=["A","B"],header=g.header(),frames=[g.frame()])
            while not g.done:
                doc["frames"].append(g.step({0:g.decode(0,"0 0" if g.turn<11 else "96 0"),
                                             1:g.decode(1,"96 0")}))
            result = doc["result"] = g.result()
            self.assertEqual(verify(doc),g.turn)
            a,b = result["stats"]["cars"]
            self.assertLess(a["finish"],b["finish"])
            self.assertEqual(a["finish"],a["splits"][-1])
            if not enabled:
                self.assertNotIn("penalty_s",a)
                self.assertGreater(result["score"][0],result["score"][1])
                continue
            self.assertEqual(g.observe(1)["cars"][0]["penalty_s"],10)
            self.assertEqual(a["adjusted_time"],round(a["finish"]+10,6))
            self.assertLess(result["score"][0],result["score"][1])
            self.assertEqual(points([a.copy(),b.copy()])[0]["finish"],b["finish"])
            self.assertEqual(result["stats"]["penalties"],
                             [dict(turn=10,seat=0,reason="obstruction",seconds=10)])
            result["stats"]["penalties"][0]["seconds"] = 0
            with self.assertRaises(ValueError):
                verify(doc)

    def test_finish_step_cannot_cancel_squeeze(self):
        g = grid((100,0,25),(100,2,25))
        for c in g.cars:
            c.update(s=g.length-1,passed=len(g.checkpoints),splits=[20.,60.])
        g.turn = 1000
        g.control.squeeze[0] = 9
        g.step({i:g.decode(i,"25 2") for i in (0,1)})
        self.assertEqual(g.cars[0]["flag"],"CHEQUERED")
        self.assertEqual(g.cars[0]["penalty_s"],5)
        self.assertEqual(g.cars[1]["penalty_s"],0)

    def test_stalled_leader_and_braking_queue(self):
        g = grid((180, 0, 0), (168, 0, 70), (160, 0, 75), (152, 0, 80))
        for tick in range(RECOVERY_TICKS):
            orders = full(g) if tick < 2 else {}
            orders[0] = g.decode(0, "0 0")
            f = g.step(orders)
            self.assertTrue(f["control"]["vsc"])
            self.assertEqual(len(f["control"]["incidents"]),1)
            self.assertEqual(f["control"]["incidents"][0]["ticks"],RECOVERY_TICKS-tick)
            self.assertEqual([c["s"] for c in g.cars],[180,168,160,152])
            self.assertEqual([c["strikes"] for c in g.cars],[1,0,0,0])
        g.step({**full(g),0:g.decode(0,"0 0")})
        self.assertEqual(g.cars[0]["flag"],"BLACK")
        self.assertFalse(g.control.yellow)
        for _ in range(20):
            g.step(full(g))
        self.assertGreater(g.cars[1]["s"],180)
        self.assertEqual([c["strikes"] for c in g.cars],[1,0,0,0])

    def test_last_car_cannot_stop_the_field(self):
        g = grid((110, 0, 50), (100, 0, 0))
        for _ in range(25):
            g.step({0:g.decode(0,"80 0")})
            self.assertFalse(g.control.yellow)

    def test_blocker_removed_replay_and_tamper(self):
        g = Game(3,0)
        doc = dict(names=["a","b","c"],header=g.header(),frames=[g.frame()])
        while not g.done:
            orders = full(g)
            orders[0] = g.decode(0,"0 0")
            doc["frames"].append(g.step(orders))
        doc["result"] = g.result()
        self.assertEqual(g.cars[0]["reason"],"recovery_timeout")
        self.assertEqual(g.cars[0]["flag"],"BLACK")
        self.assertEqual(doc["result"]["score"][0],0)
        self.assertTrue(all(c["finish"] and c["flag"]=="CHEQUERED" for c in g.cars[1:]))
        self.assertEqual(verify(doc), g.turn)
        f = next(f for f in doc["frames"] if f["control"]["vsc"])
        f["control"]["flag"] = "GREEN"
        with self.assertRaises(ValueError):
            verify(doc)

    def test_designed_dimensions_and_vsc_battery(self):
        d = json.loads((ROOT/"designs/astra.json").read_text("utf-8-sig"))
        g = Game(2,0,[d,d])
        self.assertEqual(g.rules, "constructor-5")
        self.assertEqual(g.cars[1]["width"],g.machines[1].width)
        for _ in range(10):
            g.step({1:g.decode(1,"96 0 1")})
        energy = g.cars[1]["energy_kj"]
        g.step(full(g))
        self.assertTrue(g.control.yellow)
        self.assertEqual(g.cars[1]["energy_kj"],energy)
