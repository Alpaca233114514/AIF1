"""Corner squeeze review with public cars, real impacts and isolated edge cases."""
import json
import unittest
from math import atan

from arena import recording
from blue_pairs import VERSION as BLUE_RULE
from direct import DirectRace
from game import RIGID
from grip20.weather import WeatherRace
from test_grip20_contacts import command
from verify import verify
from workshop import PRESETS


def public_bend(track, seat, speed, current, *, wing_damage=None):
    # The inside car tries to hold a smaller radius at unchanged speed.
    # Change only the speed for the control, and exchange seats for symmetry.
    station, sign, gap = {"monaco":(1077.,-1,3.4), "shanghai":(3129.,1,2.9)}[track]
    g = DirectRace(2,0,[PRESETS[0]]*2,track=track,mode="short",physics=RIGID,
                   review_version=None if current else 2,blue_collision=BLUE_RULE,wing_damage=wing_damage)
    targets = {}
    for i,c in enumerate(g.cars):
        s = station+(0. if i==seat else 3.4)
        targets[i] = sign*(1. if i==seat else 1.-gap)
        c.update(s=s,left=targets[i],v=speed if i==seat else 15.,
                 passed=sum(p["s"]<=s for p in g.checkpoints))
    events = []
    for _ in range(16):
        orders = {}
        for i,c in enumerate(g.cars):
            v,x = c["v"],c["left"]
            curve = g.rows[g.index(c["s"]+.12*v)][8]
            k = curve/(1.-curve*x)
            steer = (atan(3.4*k)+.07*(k*v-c["yaw_rate"])+.018*(targets[i]-x)
                     -.04*c["lateral_v"]-.35*c["yaw"])
            wheel = (1.3 if i==seat else 1.)*steer
            orders[i] = command(c,speed if i==seat else 15.,max(-.52,min(.52,wheel)))
        g.step(orders)
        if (0,1) in g.control.touching:
            events.append(g.turn)
        if events and g.turn >= events[0]+4:
            break
    return g,events


def avoidance(case="clear"):
    # Feed positions through the normal review callback. These are directional
    # evidence tests, not simulated accidents. Both cars are on a right turn.
    passing = case in ("both_clear","one_clear","late_clear","old_review")
    n = 3 if case=="crowded" or passing else 2
    g = DirectRace(n,0,[PRESETS[0]]*n,track="monza",mode="short",
                   physics=RIGID)
    rc = g.control
    rc.touching = set()
    for t in range(10):
        rc.turn = t+1
        rc.previous = [dict(c) for c in g.cars]
        s = (200. if case=="straight" else 900.)+1.8*t
        x = -1.25+.25*min(5,max(0,t-1))
        y = 1.55+.2*min(3,max(0,t-3))
        if case=="departing":
            y = 1.55+.22*t
        elif case=="both":
            y = 1.55-.12*t
        elif case=="room":
            y += 1.
        elif case=="pinned":
            y = 1.55
        elif case=="outside":
            x,y = -x,-y
        g.cars[0].update(s=s,v=18.,left=x,slip_front=.9,slip_rear=0.)
        g.cars[1].update(s=s+1.,v=18.,left=y)
        if passing:
            # Only tick 4 is close enough for the third car to interfere.
            # A permission granted later must not erase that obstruction.
            if case=="old_review":
                rc.space.pair_aware = False
            if t == (4 if case=="late_clear" else 0):
                g.cars[0]["blue_for"] = 2
                if case!="one_clear":
                    g.cars[1]["blue_for"] = 2
            else:
                g.cars[0]["blue_for"] = g.cars[1]["blue_for"] = None
            gap = -6. if t==3 else (-12. if t<3 or case=="late_clear" else 35.)
            g.cars[2].update(s=s+gap+g.length,v=25.,left=0.)
            g.blue_pairs.update(rc)
            if t==3:
                assert g.blue_pairs.mask == [4,4,3]
                assert g.blue_pairs.passable == {"one_clear":[4,0,1],"late_clear":[0,0,0]}.get(case,[4,4,3])
        elif n>2:
            g.cars[2].update(s=s+(6. if t==3 else 35.),v=18.,left=-2.)
        if case=="vsc":
            rc.vsc = True
        if case=="pit":
            g.pits[0]["phase"] = "APPROACH"
        if case=="order":
            rc.duels.pending[0,1] = dict(deadline=None)
        if case=="rear":
            g.cars[0].update(slip_front=.05,slip_rear=.9)
        if case=="angle":
            g.cars[0]["yaw"] = .4
        traces = [dict(reasons=set()) for c in g.cars]
        traces[0]["reasons"].add("slip")
        if case=="other_slip":
            traces[1]["reasons"].add("slip")
        if case=="wall" and t==3:
            traces[0]["reasons"].add("wall")
        if case=="hit" and t==7:
            for tr in traces:
                tr["reasons"].add("contact")
            rc.touching = {(0,1)}
        rc.free_left = {i:c["left"] for i,c in enumerate(g.cars)}
        rc.weaving.review(rc,traces)
        if t==5:
            assert not g.observe(0)["right_of_way"]["protected_mask"]
            assert not g.observe(0)["right_of_way"]["priority_mask"]
    return g


class CornerSpaceTests(unittest.TestCase):
    def test_inside_slip_is_not_a_licence_to_cut_either_way(self):
        for track in ("monaco","shanghai"):
            for seat in (0,1):
                with self.subTest(track=track,seat=seat):
                    # Match the physics when isolating the sporting decision.
                    g,hits = public_bend(track,seat,19.,True,wing_damage=False)
                    updated,new_hits = public_bend(track,seat,19.,True)
                    old,old_hits = public_bend(track,seat,19.,False)
                    self.assertTrue(hits)
                    self.assertEqual(old_hits,hits)
                    self.assertEqual(new_hits[0],hits[0])
                    self.assertEqual(updated.control.penalties,g.control.penalties)
                    self.assertFalse(any("context" in e for e in old.control.reviews))
                    for a,b in zip(old.cars,g.cars):
                        for field in ("s","left","v","yaw"):
                            self.assertEqual(a[field],b[field])
                    p, = g.control.penalties
                    self.assertEqual((p["turn"],p["seat"],p["reason"],p["seconds"]),
                                     (hits[0],seat,"unsafe_merge",10))
                    e, = [x for x in g.control.reviews if x.get("context")=="corner_squeeze"]
                    self.assertEqual((e["other"],e["intent"]),(1-seat,"unproven"))
                    self.assertGreaterEqual(e["slip_samples"],1)
                    self.assertGreaterEqual(e["clearance_m"],.10)
                    self.assertGreaterEqual(e["shift_m"],.50)
                    self.assertGreaterEqual(e["samples"],3)
                    self.assertGreaterEqual(e["impact"],0.)
                    self.assertLessEqual(e["impact"],1.)

    def test_inside_car_can_gain_the_lead_without_forcing_room(self):
        for track in ("monaco","shanghai"):
            g,hits = public_bend(track,0,15.,True)
            self.assertFalse(hits or g.control.penalties)
            self.assertGreater(g.cars[0]["s"],g.cars[1]["s"])

    def test_forced_evasion_without_collision(self):
        g = avoidance()
        e, = g.control.reviews
        self.assertEqual((e["seat"],e["reason"],e["context"]),(0,"unsafe_block","corner_squeeze"))
        self.assertTrue(e["evading"])
        self.assertEqual(g.control.penalties[0]["seconds"],10)

    def test_no_automatic_attribution_on_ambiguous_or_interrupted_evidence(self):
        for case in ("departing","both","room","pinned","outside","vsc","pit","order",
                     "crowded","other_slip","wall","rear","angle","straight","hit"):
            with self.subTest(case=case):
                self.assertFalse(avoidance(case).control.penalties)

    def test_space_depends_on_each_seats_permission_at_the_time(self):
        verdict, = avoidance("both_clear").control.penalties
        self.assertEqual((verdict["seat"],verdict["reason"],verdict["seconds"]),(0,"unsafe_block",10))
        for case in ("one_clear","late_clear","old_review"):
            with self.subTest(case=case):
                self.assertFalse(avoidance(case).control.penalties)

    def test_recovery_after_rear_impact_stays_exempt(self):
        g = DirectRace(2,0,[PRESETS[0]]*2,track="monza",mode="short",
                       physics=RIGID)
        a,b = g.cars
        a.update(s=370.,v=40.,left=0.)
        b.update(s=320.,v=47.,left=0.)
        for _ in range(71):
            f = g.step({0:command(a,40.),1:command(b,47.)})
            if g.turn==65:
                self.assertIn((0,1),g.control.contacts)
                self.assertEqual(f["telemetry"][0]["brake"],0.)
            if g.turn==66:
                self.assertGreater(f["telemetry"][0]["brake"],.8)
        self.assertFalse(g.control.penalties)

    def test_version_pair_and_action_replay(self):
        for current in (False,True):
            g = WeatherRace(2,0,track="monza",mode="short",physics=RIGID,weather="dry",
                            weather_seed=0,review_version=None if current else 2,blue_collision=BLUE_RULE)
            log = recording.Recorder(g,["inside","outside"],actions_only=True)
            g.sample_stride = log.stride
            while not g.done and g.turn<200:
                f = g.step({i:g.decode(i,"D 0 0 0 0") for i in (0,1)})
                log.append(f,g.turn,g.done)
            self.assertTrue(g.done)
            log.doc["result"] = g.result()
            doc = json.loads(json.dumps(log.doc,allow_nan=False))
            h = doc["header"]
            self.assertEqual(h["blue_collision"],"blue-pair-air-1")
            self.assertEqual((h["weaving_review"],h["stewarding"]),
                             (3,"contact-6") if current else (2,"contact-5"))
            self.assertEqual(verify(doc),g.turn)
            if current:
                self.assertEqual(h.pop("pair_review"),1)
                self.assertEqual(verify(doc),g.turn)
                for invalid in (True,0,2,"1"):
                    h["pair_review"] = invalid
                    with self.assertRaisesRegex(ValueError,"pair review"):
                        verify(doc)
                h["pair_review"] = 1
            h["weaving_review"] = 2 if current else 3
            with self.assertRaisesRegex(ValueError,"inconsistent"):
                verify(doc)

    def test_combined_rule_scope(self):
        for opts in (dict(penalties=False),dict(vehicle_model="vehicle-6"),
                     dict(legacy_weaving=True),dict(legacy_blue=True),dict(blue_collision=None)):
            with self.assertRaises(ValueError):
                DirectRace(2,0,mode="short",physics=RIGID,review_version=3,**opts)
        for version in (0,True,4,"3"):
            with self.assertRaises(ValueError):
                DirectRace(2,0,mode="short",physics=RIGID,review_version=version)
