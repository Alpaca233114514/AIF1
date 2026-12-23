"""Pairwise lapping protection in Grip-20 short races and Grands Prix."""
import json
import unittest

from arena import recording
from blue_pairs import VERSION
from direct import DirectQ, DirectRace, DirectSprint
from game import GRIP19, IDS, VEHICLE_6
from grip20.weather import WeatherRace
from verify import verify
from workshop import PRESETS


def race(n=2, enabled=True):
    return WeatherRace(n, IDS.index("silverstone"), [PRESETS[0]]*n,
                       track="silverstone", mode="gp", physics="grip-20",
                       weather="dry", weather_seed=0, **({} if enabled else {"review_version":1}))


def position(g, i, s, v):
    c = g.cars[i]
    lap = int(s//g.length)
    t = -(s%g.length)/(v or 40.)
    c.update(s=s, v=v, left=0., completed=lap, lap=lap+1, lap_start=t,
             passed=sum(p["s"]<=s%g.length for p in g.checkpoints),
             splits=[t+d/(v or 40.) for d in g.gates if d<=s%g.length])


def drive(g, n=2):
    return g.step({i:dict(pedal=.14, steer=0., pit=0, boost=0) for i in range(n)})


class BluePairTests(unittest.TestCase):
    def test_race_scope_and_replay_marker(self):
        args = (1,0,[PRESETS[0]])
        for g in (DirectQ(*args,track="monza",stage="Q"),
                  DirectSprint(*args,track="monza"),
                  DirectRace(*args,physics=GRIP19),
                  DirectRace(*args,vehicle_model=VEHICLE_6),
                  DirectRace(*args,penalties=False),
                  DirectRace(*args,legacy_blue=True)):
            self.assertNotIn("blue_collision",g.header())
            self.assertNotIn("blue_pass_mask",g.observe(0))
            self.assertNotIn("non_contact_mask",g.observe(0))
        for options in ({},{"review_version":1}):
            g = DirectRace(*args,mode="short",track="monza",**options)
            self.assertEqual(g.header().get("blue_collision"),None if options else VERSION)
            log = recording.Recorder(g,["preset"],actions_only=True)
            g.sample_stride = log.stride
            while not g.done and g.turn < 200:
                f = g.step({0:g.decode(0,"D 0 0 0 0")})
                log.append(f,g.turn,g.done)
            self.assertTrue(g.done)
            log.doc["result"] = g.result()
            self.assertEqual(verify(log.doc),g.turn)
            log.doc["header"]["blue_collision"] = "unknown"
            with self.assertRaises(ValueError):
                verify(log.doc)

    def test_same_lap_timing_line(self):
        results = []
        for enabled in (False, True):
            g = race(enabled=enabled)
            position(g, 0, g.length+6., 38.)
            position(g, 1, g.length-1., 58.)
            if not enabled:
                self.assertNotIn("blue_collision", g.header())
                self.assertNotIn("blue_pass_mask", g.observe(1))
            drive(g)
            self.assertGreater(g.engine.grid.hits, 0)
            results.append((g.cars, g.control.penalties))
        self.assertEqual(*results)

    def test_lapping_and_fading_flag(self):
        for laps in (1, 2):
            g = race()
            position(g, 0, 1300., 40.)
            position(g, 1, 1287.+laps*g.length, 50.)
            seen = crossed = False
            for _ in range(32):
                drive(g)
                self.assertFalse(g.engine.grid.hits)
                self.assertEqual(g.blue_pairs.mask, [2, 1])
                if g.cars[0]["blue_for"] == 1:
                    seen = True
                if g.control.gap(*g.cars)<0. and g.cars[0]["blue_for"] is None:
                    crossed = True
            self.assertTrue(seen and crossed)
            self.assertLess(g.control.gap(*g.cars), -7.)
            self.assertFalse(g.control.penalties)
            self.assertEqual(g.header()["blue_collision"], VERSION)

    def test_first_tick_and_rear_attack(self):
        for backmarker_behind in (False, True):
            for enabled in (False, True):
                g = race(enabled=enabled)
                front = int(backmarker_behind)
                position(g, front, 1300.+g.length*front, 32.)
                position(g, 1-front, 1293.9+g.length*(1-front), 52.)
                drive(g)
                self.assertEqual(bool(g.engine.grid.hits), not enabled)
                if enabled and backmarker_behind:
                    self.assertEqual(g.blue_pairs.passable, [0, 0])

    def test_release_and_multiple_pursuers(self):
        g = race(3)
        position(g,0,1300.,40.)
        position(g,1,1270.+g.length,50.)
        position(g,2,1250.+g.length,54.)
        drive(g,3)
        self.assertEqual(g.cars[0]["blue_for"],1)
        self.assertEqual(g.blue_pairs.passable,[6,1,1])
        self.assertEqual(g.control.state()["blue_pairs"],[[0,1,1],[0,2,1]])
        # One car has passed and separated, the other is still alongside.
        position(g,1,1360.+g.length,50.)
        position(g,2,1306.+g.length,50.)
        g.cars[0]["blue_for"] = None
        g.blue_pairs.update(g.control)
        self.assertEqual(g.blue_pairs.mask,[4,0,1])
        self.assertEqual(g.blue_pairs.passable,[4,0,1])
        self.assertEqual([a.blue_mask for a in g.engine.grid.inputs],[4,0,1])
        position(g,2,1365.+g.length,50.)
        g.blue_pairs.update(g.control)
        self.assertFalse(any(g.blue_pairs.mask))
        self.assertNotIn("blue_pairs",g.control.state())
        self.assertNotIn("blue_guards",g.control.state())

    def test_backmarker_cannot_knock_a_wheel_off_after_lapping(self):
        for slow in (0,1):
            for offset in (-1.7,1.7):
                for laps,enabled in ((1,False),(0,True),(1,True)):
                    g = race(enabled=enabled)
                    position(g, slow, 1278., 86.)
                    g.cars[slow]["left"] = offset
                    position(g, 1-slow, 1300.+laps*g.length, 32.)
                    hits = []
                    for _ in range(30):
                        if g.done:
                            break
                        drive(g)
                        if g.engine.grid.hits:
                            hits.append(g.turn)
                    leader = g.cars[1-slow]
                    if enabled and laps:
                        self.assertFalse(hits)
                        self.assertIsNone(leader["flag"])
                        self.assertEqual(leader["aero_damage"], 0.)
                    else:
                        self.assertEqual(hits, [4])
                        self.assertEqual(leader["flag"], "RETIRED")
                        self.assertEqual(leader["reason"], "wheel_loss")

    def test_highest_seat_and_shared_observation(self):
        g = race(22)
        for i in range(1,21):
            position(g, i, 2000.+100*i, 40.)
        position(g, 0, 1300., 40.)
        position(g, 21, 1287.+g.length, 50.)
        drive(g, 22)
        for i, bits in [(0, 1<<21), (21, 1), (5, 0), (0, 1<<21)]:
            message = json.loads(g.encode(i))
            self.assertEqual(message["blue_pass_mask"], bits)
            self.assertEqual(message["non_contact_mask"], bits)
            self.assertEqual(len(message["cars"]), 22)
            self.assertTrue(all("non_contact_mask" not in c for c in message["cars"]))

    def test_racing_pair_still_solid(self):
        g = race(3)
        position(g, 0, 1300., 40.)
        position(g, 1, 1294.+g.length, 50.)
        position(g, 2, 1293.9, 52.)
        drive(g, 3)
        grid = g.engine.grid
        pairs = {tuple(sorted((int(x.a),int(x.b)))) for x in grid.impacts[:grid.hits]}
        self.assertEqual(pairs, {(0, 2)})

    def test_saturated_grid_all_231_pairs_and_one_exception(self):
        # Synthetic pile-up. Vary both timing sheets and seat order.
        for reverse in (False, True):
            for same in (False, True):
                g = race(22)
                order = list(range(22))
                if reverse:
                    order.reverse()
                for rank, i in enumerate(order):
                    laps = rank - int(same and rank > 0)
                    position(g, i, 1300. - .5*rank + laps*g.length, 30.+rank)
                actual = set()
                for _ in range(12):
                    drive(g, 22)
                    grid = g.engine.grid
                    for h in grid.impacts[:grid.hits]:
                        actual.add(tuple(sorted((int(h.a), int(h.b)))))
                    masks = g.blue_pairs.mask
                    self.assertEqual(sum(m.bit_count() for m in masks), 2*(231-int(same)))
                    for rank, i in enumerate(order):
                        expected = ((1<<22)-1) ^ (1<<i)
                        if same and rank < 2:
                            expected ^= 1<<order[1-rank]
                        self.assertEqual(masks[i], expected)
                self.assertEqual(actual, {tuple(sorted(order[:2]))} if same else set())

    def test_overlap_does_not_lift_neutralisation(self):
        for virtual in (False, True):
            g = race(2 if virtual else 3)
            position(g, 0, 1300., 40.)
            position(g, 1, 1292.+g.length, 48.)
            if not virtual:
                position(g, 2, 1400., 0.)
            for step in range(18):
                if virtual and step == 4:
                    g.control.vsc = g.control.course_hold = True
                    g.blue_pairs.update(g.control)
                drive(g)
                self.assertFalse(g.engine.grid.hits)
                if step >= 4:
                    self.assertFalse(any(g.blue_pairs.passable))
                    self.assertEqual(g.blue_pairs.mask[:2], [2, 1])
            self.assertEqual(g.stewards.passes[1], ("VSC" if virtual else 2, {0}))

    def test_clear_retired_or_pit_lane(self):
        for key, val in (("lane", "IN"), ("lane", "OUT"), ("flag", "RETIRED"),
                         ("flag", "BLACK"), ("finish", 100.)):
            g = race()
            position(g, 0, 1300., 40.)
            position(g, 1, 1287.+g.length, 50.)
            drive(g)
            self.assertTrue(g.blue_pairs.active)
            g.cars[0][key] = val
            g.blue_pairs.update(g.control)
            self.assertFalse(any(g.blue_pairs.mask))
            self.assertFalse(any(g.blue_pairs.passable))
            self.assertFalse(any(x.blue_mask for x in g.engine.grid.inputs))


if __name__ == "__main__":
    unittest.main()
