import json
import unittest

from game import Game, ROOT
from race_control import MIN_TICKS, RECOVERY_TICKS, VSC_SPEED, running
from ladder_rules import points
from verify import verify


def grid(*cars):
    g = Game(len(cars), 0,physics="grip-3")
    for c, (s, left, v) in zip(g.cars, cars):
        c.update(s=s, left=left, v=v)
    return g


def full(g):
    return {i: dict(v=96, left=c["left"], boost=1) for i, c in enumerate(g.cars)}


class SportingTests(unittest.TestCase):
    def test_rear_end_is_reviewed_without_yellow_or_auto_brakes(self):
        g=Game(3,0)
        a,b,c=g.cars
        a.update(s=200.,left=0.,v=32.)
        b.update(s=194.,left=0.,v=46.)
        c.update(s=20.,left=0.,v=70.)
        f=g.step(full(g))
        self.assertAlmostEqual(a["s"]-b["s"],a["length"])
        self.assertGreater(b["v"],30)
        self.assertIn("contact",f["telemetry"][1]["reasons"])
        self.assertEqual(b["penalty_s"],10)
        self.assertEqual(f["control"]["flag"],"GREEN")
        self.assertEqual(f["control"]["reviews"][0]["decision"],"penalty")
        self.assertEqual(f["control"]["reviews"][0]["intent"],"unproven")
        self.assertEqual(f["control"]["incidents"],[])
        self.assertEqual([a["penalty_s"],c["penalty_s"]],[0,0])
        self.assertFalse(f["control"]["vsc"])
        self.assertEqual(c["race_flag"],"GREEN")
        self.assertGreater(c["v"],70.)
        self.assertEqual(f["telemetry"][2]["brake"],0)
        self.assertEqual(f["telemetry"][1]["brake"],0)
        for _ in range(12):
            g.step({0:dict(v=32,left=0),1:dict(v=70,left=0),2:dict(v=70,left=0)})
        self.assertEqual(len(g.control.penalties),1)
        self.assertFalse(g.control.yellow)

    def test_minor_contact_does_not_penalise_nearby_pass(self):
        g=Game(3,0)
        a,b,c=g.cars
        a.update(s=100.,left=0.,v=30.)
        b.update(s=94.5,left=0.,v=32.)
        c.update(s=97.,left=3.,v=50.)
        f=g.step(full(g))
        self.assertIn("contact",f["telemetry"][1]["reasons"])
        self.assertLess(c["s"],a["s"])
        self.assertEqual(g.control.reviews[0]["decision"],"racing_incident")
        self.assertFalse(g.control.yellow)
        self.assertTrue(all(car["race_flag"]=="GREEN" for car in g.cars))
        g.step(full(g))
        self.assertGreater(c["s"],a["s"])
        self.assertEqual(g.control.penalties,[])

    def test_side_contact_only_after_gap_closed(self):
        g=Game(2,0)
        a,b=g.cars
        a.update(s=120.,left=2.4,v=30.)
        b.update(s=120.,left=0.,v=30.)
        for _ in range(3):
            f=g.step({0:dict(v=30,left=0),1:dict(v=30,left=0)})
        self.assertAlmostEqual(a["left"],2.)
        self.assertAlmostEqual(b["left"],0.)
        self.assertIn("contact",f["telemetry"][0]["reasons"])
        self.assertEqual(g.control.penalties,[])
        self.assertFalse(g.control.yellow)
        self.assertEqual(len(g.control.reviews),1)

    def test_repeated_full_throttle_impact_is_one_review_per_episode(self):
        g=Game(2,0,physics="grip-16")
        a,b=g.cars
        for _ in range(2):
            a.update(s=200.,left=0.,v=30.)
            b.update(s=189.,left=0.,v=46.)
            for _ in range(6):
                g.step(full(g))
        self.assertEqual([r["intent"] for r in g.result()["stats"]["reviews"]],["unproven","suspected"])
        self.assertEqual(b["penalty_s"],20)
        self.assertFalse(g.control.yellow)

    def test_archived_contact_keeps_original_flag(self):
        g=Game(2,0,physics="grip-11")
        g.cars[0].update(s=100.,left=0.,v=30.)
        g.cars[1].update(s=94.5,left=0.,v=32.)
        f=g.step(full(g))
        self.assertEqual(f["control"]["flag"],"YELLOW")
        self.assertNotIn("reviews",f["control"])
        self.assertNotIn("reviews",g.result()["stats"])

    def test_edge_stall_once_off_track_and_queue_are_clear(self):
        g=Game(4,0)
        a,b,c,d=g.cars
        a.update(s=200.,left=7.)
        b.update(s=194.,left=7.)
        c.update(s=300.,left=-10.)
        d.update(s=0.,left=0.,v=25.)
        for _ in range(25):
            f=g.step({3:dict(v=25,left=0)})
        self.assertEqual(f["control"]["flag"],"YELLOW")
        self.assertEqual(d["race_flag"],"YELLOW")
        self.assertEqual([e["seat"] for e in g.control.reviews],[0])
        self.assertEqual(f["control"]["reviews"],[])
        for _ in range(5):
            g.step(full(g))
        self.assertFalse(g.control.yellow)

    def test_sideways_intrusion_is_local_and_can_be_passed(self):
        g=Game(2,0)
        a,b=g.cars
        a.update(s=200.,left=9.,yaw=1.57,v=5.)
        b.update(s=199.,left=0.,v=30.)
        rc=g.control
        for turn in range(1,7):
            rc.turn=turn
            rc.begin([c.copy() for c in g.cars],[0,1])
            if turn==6:
                b["s"]+=3
            rc.review([dict(reasons=set()) for c in g.cars])
        self.assertEqual(rc.state()["flag"],"YELLOW")
        self.assertEqual([e["reason"] for e in rc.reviews],["sideways"])
        self.assertEqual(rc.penalties,[])
        a["yaw"]=0.
        g.step(full(g))
        self.assertFalse(rc.yellow)

    def test_sustained_squeeze_only_penalises_intruder_once(self):
        for side in (-1,1):
            g=Game(2,0)
            a,b=g.cars
            a.update(s=120.,left=2.*side,v=35.)
            b.update(s=120.,left=0.,v=35.)
            for tick in range(22):
                g.step({0:dict(v=35,left=1.3*side),1:dict(v=35,left=0)})
                self.assertEqual(g.control.squeeze_ticks.get((0,1),0),max(0,tick-1))
                self.assertEqual(a["penalty_s"],0 if tick<11 else 5)
                self.assertEqual(b["penalty_s"],0)
                self.assertFalse(g.control.yellow)
            self.assertEqual(a["reason"],"squeeze")

    def test_sliding_contact_is_not_sustained_squeeze(self):
        g=Game(2,0)
        a,b=g.cars
        a.update(s=120.,left=2.,v=30.)
        b.update(s=120.,left=0.,v=30.)
        for _ in range(15):
            f=g.step({0:dict(v=30,left=0),1:dict(v=30,left=0)})
        self.assertIn("contact",f["telemetry"][0]["reasons"])
        self.assertGreater(a["slides"],0)
        self.assertEqual(g.control.penalties,[])

    def test_mutual_contact_and_interrupted_squeeze_are_inconclusive(self):
        g=Game(2,0)
        a,b=g.cars
        a.update(s=120.,left=2.,v=30.)
        b.update(s=120.,left=0.,v=30.)
        for target in [0]*9+[2]*12+[0]*9:
            g.step({0:dict(v=30,left=0),1:dict(v=30,left=target)})
        self.assertEqual(g.control.penalties,[])
        self.assertFalse(g.control.yellow)

    def test_wall_scrape_and_heavy_impact(self):
        for physics,lateral,flag in [("grip-10",1.,"GREEN"),("grip-10",13.,"YELLOW"),("grip-12",13.,"GREEN")]:
            g=Game(2,0,physics=physics)
            edge=g.walls[g.index(100.)]
            g.cars[0].update(s=100.,left=edge-.01,v=35.,lateral_v=lateral)
            f=g.step(full(g))
            self.assertIn("wall",f["telemetry"][0]["reasons"])
            self.assertEqual(f["control"]["flag"],flag)

    def test_contact_replay_selects_original_ruling(self):
        for physics,legacy in [("grip-10",False),("grip-10",True),("grip-11",True),("grip-12",False),("grip-12",True)]:
            g=Game(2,0,physics=physics)
            g.control.legacy_contact_flags=legacy
            doc=dict(names=["a","b"],header=g.header(),frames=[g.frame()])
            self.assertEqual("stewarding" in doc["header"],not legacy)
            while not g.done:
                doc["frames"].append(g.step({0:g.decode(0,"16 0"),1:g.decode(1,"35 0")}
                                             if g.turn<25 else {}))
            doc["result"]=g.result()
            first=next(f for f in doc["frames"][1:] if "contact" in f["telemetry"][1]["reasons"])
            yellow=legacy and not g.separate_reviews
            self.assertEqual(first["control"]["flag"],"YELLOW" if yellow else "GREEN")
            self.assertEqual(verify(doc),g.turn)
            first["control"]["flag"]="GREEN" if yellow else "YELLOW"
            with self.assertRaises(ValueError):
                verify(doc)

    def test_local_yellow_pass_penalised_after_the_fact(self):
        g=Game(3,0)
        a,b,c=g.cars
        a.update(s=100.,v=30.,left=2.)
        b.update(s=99.,v=50.,left=-2.)
        c.update(s=200.,v=0.,left=0.)
        for _ in range(5):
            g.step({0:dict(v=30,left=2),1:dict(v=50,left=-2)})
        self.assertEqual(b["race_flag"],"DOUBLE_YELLOW")
        self.assertFalse(g.control.vsc)
        self.assertEqual(g.control.penalties,[])
        b["s"]=a["s"]-1
        g.step(full(g))
        self.assertGreater(b["s"],a["s"])
        self.assertEqual(b["reason"],"yellow_pass")
        self.assertGreater(b["v"],50)

    def test_vsc_delta_and_recovery_no_black_for_stall(self):
        g=Game(5,0)
        stalled,fast=g.cars[0],g.cars[-1]
        for c,left in zip(g.cars,(-5.4,-1.8,1.8,5.4)):
            c.update(s=350.,left=left)
        fast.update(s=0.,left=-2.,v=75.)
        for _ in range(23):
            f=g.step({4:dict(v=75,left=-2)})
            self.assertFalse(f["control"]["vsc"])
        f=g.step({4:dict(v=75,left=-2)})
        self.assertTrue(f["control"]["vsc"])
        self.assertIsNone(f["control"]["speed_limit"])
        for _ in range(12):
            g.step({4:dict(v=75,left=-2)})
        self.assertEqual(fast["v"],75.)
        self.assertLess(fast["vsc_delta"],0)
        self.assertIn("vsc_delta",[p["reason"] for p in g.control.penalties])
        for _ in range(64):
            g.step({4:dict(v=19,left=-2)})
        self.assertEqual(stalled["flag"],"RETIRED")
        self.assertEqual(stalled["penalty_s"],0)
        self.assertEqual(g.control.state()["flag"],"VSC_ENDING")
        for _ in range(100):
            g.step({4:dict(v=19,left=-2)})
        self.assertFalse(g.control.vsc)

    def test_track_limits_do_not_stop_car_at_gate(self):
        g=Game(2,0)
        c=g.cars[0]
        gate=g.checkpoints[0]
        c.update(s=gate["s"]-.5,left=gate["halfWidth"]+1.1,v=25.)
        f=g.step({0:dict(v=30,left=9)})
        self.assertGreater(c["s"],gate["s"])
        self.assertGreater(c["v"],20.)
        self.assertEqual(c["limits_count"],1)
        self.assertEqual(c["passed"],1)
        self.assertIn("track_limits",f["telemetry"][0]["reasons"])
        self.assertFalse(g.control.yellow)

    def test_no_automatic_corner_brake(self):
        g=Game(1,0)
        c=g.cars[0]
        c.update(s=4700.,passed=39,v=80.,left=0.)
        wall=False
        for _ in range(28):
            t=g.step({0:dict(v=96,left=0)})["telemetry"][0]
            self.assertFalse({"guard","recovery","saturation"} & set(t["reasons"]))
            self.assertEqual(t["brake"],0.)
            wall |= "wall" in t["reasons"]
        self.assertTrue(wall)
        self.assertGreater(c["aero_damage"],0)


class ArchivedTraffic(unittest.TestCase):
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
        g = Game(3,0,physics="grip-3")
        cp = g.checkpoints[0]
        g.cars[0].update(s=cp["s"]-.45, left=g.gate_limit(cp)-.01, v=10.)
        g.cars[1].update(s=cp["s"]-8, left=-3, v=95.)
        g.cars[2].update(s=cp["s"]-9, left=0, v=96.)
        g.step({**full(g),0:g.decode(0,"15 9")})
        self.assertEqual(g.cars[0]["reason"], "missed_gate")
        for _ in range(35):
            g.step({**full(g),0:g.decode(0,"0 0")})
            self.assertTrue(g.control.yellow)
            self.assertTrue(all(c["passed"] == 0 for c in g.cars))
            self.assertLess(g.cars[2]["s"],g.cars[1]["s"])
        for _ in range(21):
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
            g = Game(2,0,penalties=enabled,physics="grip-3")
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
        g = Game(3,0,physics="grip-3")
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
        g = Game(2,0,[d,d],physics="grip-3")
        self.assertEqual(g.rules, "constructor-5")
        self.assertEqual(g.cars[1]["width"],g.machines[1].width)
        for _ in range(10):
            g.step({1:g.decode(1,"96 0 1")})
        energy = g.cars[1]["energy_kj"]
        g.step(full(g))
        self.assertTrue(g.control.yellow)
        self.assertEqual(g.cars[1]["energy_kj"],energy)
