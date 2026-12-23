"""Same-lap driving standards. Public cars, real contacts and scripted branch tests."""
import json
import unittest

from arena import recording
from direct import DirectRace
from game import RIGID
from grip20.weather import WeatherRace
from road_space import conflict, half_length, half_span
from test_defense import Sequence, race
from test_grip20_contacts import command
from verify import verify
from workshop import PRESETS


def cut(*, current=True, sign=1, seat=0, gap=1.5, speed=36., station=230., other=0.,
        third=False, laps=0, move=.025, avoid=False):
    n = 3 if third else 2
    g = DirectRace(n,0,[PRESETS[0]]*n,track="monza",mode="short",physics=RIGID,
                   review_version=None if current else 1)
    for i,c in enumerate(g.cars):
        x = -1.65 if i==seat else 1.65 if i==1-seat else -3.75
        c.update(s=station+(gap if i==seat else g.length*laps if i==1-seat else -1.),
                 v=speed,left=x*sign,passed=sum(p["s"]<=station for p in g.checkpoints))
        if laps and i==1-seat:
            c.update(lap=laps+1,completed=laps)
    warned, hits = [], []
    for t in range(24):
        warning = g.observe(seat).get("right_of_way",{})
        if warning.get("risk_mask",0) & (1 << (1-seat)):
            warned.append(t)
        angle = sign*move if t>=5 else 0.
        if avoid and warned:
            # Countersteer on the first warning. This is a fixture, not a judge intervention.
            angle = -.035*sign if t-warned[0]<4 else 0.
        g.step({i:command(c,speed,angle if i==seat else -other*angle if i==1-seat else 1.4*angle)
                for i,c in enumerate(g.cars)})
        if g.control.touching:
            hits.append((g.turn,set(g.control.touching)))
        if g.done or hits and t>=hits[0][0]+5:
            break
    return g, warned, hits


def recorded_cut(current):
    g = DirectRace(2,0,[PRESETS[0]]*2,track="monza",mode="short",physics=RIGID,
                   review_version=None if current else 1)
    log = recording.Recorder(g,["left","right"],actions_only=True)
    g.sample_stride = log.stride
    while not g.done and g.turn < 380:
        t = g.turn
        orders = {}
        for i,c in enumerate(g.cars):
            if not g.driver_active(i):
                continue
            target = 36. if not i or t>48 else 42.
            steer = -.025 if not i and 54<=t<64 else 0.
            if t>(63 if not i else 62):
                target = 0.
                steer = max(-.055,min(.055,-.016*c["lateral_v"]-.12*c["yaw"]))
            orders[i] = command(c,target,steer)
        f = g.step(orders)
        log.append(f,g.turn,g.done)
    log.doc["result"] = g.result()
    return g,json.loads(json.dumps(log.doc,allow_nan=False))


class ContactTests(unittest.TestCase):
    def test_both_sides_seats_and_longitudinal_orders(self):
        for sign in (-1,1):
            for seat in (0,1):
                for gap in (-2.6,0.,2.6):
                    with self.subTest(sign=sign,seat=seat,gap=gap):
                        g,warned,hits = cut(sign=sign,seat=seat,gap=gap)
                        self.assertLess(warned[0],hits[0][0]-1)
                        p, = g.control.penalties
                        self.assertEqual((p["seat"],p["reason"],p["seconds"]),(seat,"unsafe_merge",10))
                        e, = [v for v in g.control.reviews if v["reason"]=="unsafe_merge"]
                        self.assertEqual((e["other"],e["turn"]),(1-seat,hits[0][0]))
                        self.assertGreaterEqual(e["overlap_m"],1.)
                        self.assertGreaterEqual(e["shift_m"],.50)
                        self.assertEqual(e["intent"],"unproven")

    def test_both_steering_together_and_lapping(self):
        for kw in (dict(other=1.),dict(other=.45),dict(laps=1,current=False),dict(gap=4.6),dict(current=False)):
            with self.subTest(**kw):
                g,_,hits = cut(**kw)
                self.assertTrue(hits)
                self.assertFalse(any(e["reason"]=="unsafe_merge" for e in g.control.reviews))

    def test_lapped_car_is_not_a_same_lap_contact(self):
        g,warning,hits = cut(laps=1)
        self.assertFalse(warning or hits or g.control.penalties)

    def test_pushed_middle_car(self):
        g,_,hits = cut(third=True)
        self.assertTrue(any((0,2) in events and (0,1) in events for _,events in hits))
        self.assertFalse(any(e["seat"]==0 and e["reason"]=="unsafe_merge" for e in g.control.reviews))

    def test_low_speed_corner(self):
        g,_,hits = cut(station=864.,speed=18.)
        self.assertTrue(hits)
        self.assertEqual(g.control.penalties[0]["reason"],"unsafe_merge")

    def test_driver_can_avoid_without_losing_speed(self):
        g,warning,hits = cut(avoid=True)
        self.assertTrue(warning)
        self.assertFalse(hits)
        self.assertFalse(g.control.penalties)
        self.assertTrue(all(c["v"]>34. for c in g.cars))

    def test_older_rear_end_and_brake_check(self):
        for front,rear,seat,reason in ((0.,47.,0,"brake_check"),(40.,50.,1,"rear_end")):
            g = race()
            a,b = g.cars
            a.update(s=370.,v=40.,left=0.)
            b.update(s=364.5,v=rear,left=0.)
            g.step({0:command(a,front),1:command(b,rear)})
            self.assertEqual([(p["seat"],p["reason"]) for p in g.control.penalties],[(seat,reason)])

    def test_full_replay_and_version_isolation(self):
        for current in (False,True):
            g,doc = recorded_cut(current)
            self.assertTrue(g.done)
            self.assertEqual(verify(doc),g.turn)
            self.assertEqual(doc["header"]["stewarding"],"contact-6" if current else "contact-4")
            self.assertEqual([(p["seat"],p["reason"],p["seconds"]) for p in g.control.penalties],
                             [(0,"unsafe_merge",10)] if current else [])
            doc["header"]["stewarding"] = "contact-4" if current else "contact-6"
            with self.assertRaisesRegex(ValueError,"inconsistent"):
                verify(doc)
            doc["header"]["weaving_review"] = 1 if current else 3
            with self.assertRaises(ValueError):
                verify(doc)


class SpaceTests(unittest.TestCase):
    def test_swept_intervals_must_actually_coincide(self):
        self.assertTrue(conflict(9.,4.,-12.,-10.,5.,2.))
        self.assertFalse(conflict(9.,0.,-12.,10.,5.,2.))
        self.assertFalse(conflict(9.,1.,0.,0.,5.,2.))
        self.assertTrue(conflict(10.,2.,-10.,0.,5.,2.))
        self.assertFalse(conflict(10.01,2.,-10.,0.,5.,2.))

    def test_fast_approach_crossing_between_forecast_endpoints(self):
        g = race()
        a,b = g.cars
        a.update(s=110.,left=0.,v=25.)
        b.update(s=90.,left=0.,v=95.)
        # Both endpoints are far apart, but the cars cross in under 0.3 s.
        for i in (0,1):
            self.assertEqual(g.observe(i)["right_of_way"]["risk_mask"],1<<(1-i))
        b["v"] = 35.
        for i in (0,1):
            self.assertEqual(g.observe(i)["right_of_way"]["risk_mask"],0)

    def test_symmetry_centre_swap_and_clearance(self):
        q = Sequence()
        q.tick(-1.35,1.35,gap=1.)
        self.assertEqual(q.g.observe(0)["right_of_way"]["protected_mask"],0)
        for gap in (0.,-.01,-2.):
            q.tick(-1.35,1.35,gap=gap)
            a,b = (q.g.observe(i)["right_of_way"] for i in (0,1))
            self.assertEqual((a["left_mask"],b["right_mask"]),(2,1))
            self.assertEqual((a["protected_mask"],b["protected_mask"]),(2,1))
            self.assertAlmostEqual(a["max_left"],1.35-1.881-.2)
            self.assertAlmostEqual(a["max_left"],-b["min_left"])
            self.assertEqual(a["risk_mask"],0)
        q.tick(-1.35,1.35,gap=-6.)
        self.assertEqual(q.g.observe(0)["right_of_way"]["left_mask"],0)

    def test_visible_seat_21_and_timing_line(self):
        g = WeatherRace(22,0,[PRESETS[0]]*22,track="monza",mode="gp",weather="dry",
                        weather_seed=0,physics=RIGID)
        for i,c in enumerate(g.cars):
            c.update(s=100.+i*70.,left=0.,v=33.)
        g.cars[0].update(s=g.length+1.,left=-1.5)
        g.cars[21].update(s=g.length-1.,left=1.5,lateral_v=-2.)
        g.cars[1].update(s=1.,left=0.)
        for i, mask in ((0,1<<21),(21,1),(1,0),(0,1<<21)):
            state = json.loads(g.encode(i))
            w = state["right_of_way"]
            self.assertEqual(w["risk_mask"],mask)
            self.assertEqual(w["left_mask"] | w["right_mask"],mask)
            self.assertNotIn("right_of_way",state["cars"][0])
        g.cars[21]["lane"] = "IN"
        self.assertFalse(g.observe(0)["right_of_way"]["left_mask"])

    def test_no_safe_lateral_room(self):
        g = race(3)
        for c,x in zip(g.cars,(0.,2.,-2.)):
            c.update(s=100.,left=x,v=30.)
        w = g.observe(0)["right_of_way"]
        self.assertEqual((w["left_mask"],w["right_mask"],w["risk_mask"]),(2,4,6))
        self.assertGreater(w["min_left"],w["max_left"])
        g.cars[2]["ghost"] = True
        self.assertFalse(g.observe(0)["right_of_way"]["right_mask"])

    def test_yaw_and_overlap(self):
        g = race()
        a,b = g.cars
        a.update(s=90.,v=30.,left=1.25,yaw=.22)
        b.update(s=95.45,v=30.,left=-1.25)
        self.assertGreater(half_span(a),a["width"]/2)
        self.assertGreater(half_length(a),a["length"]/2)
        self.assertEqual(g.observe(0)["right_of_way"]["risk_mask"],2)

    def test_no_field_on_legacy_rules(self):
        g = DirectRace(2,0,track="monza",mode="short",physics=RIGID,review_version=1)
        self.assertNotIn("right_of_way",g.observe(0))
        q = Sequence()
        q.first()
        self.assertTrue(q.g.observe(0)["right_of_way"]["defense_used"])
        self.assertFalse(q.g.observe(1)["right_of_way"]["defense_used"])

    def test_inside_before_and_at_apex_and_outside_ahead(self):
        # Monza T1. The right-hand attacker is inside. All test positions
        # include physical overlap and use the same car dimensions.
        for sign,prior,gap,expected in ((-1,1.,1.,True),(-1,1.4,.9,False),
                                        (-1,1.,1.5,False),(1,.4,0.,False),
                                        (1,.4,-.5,True),(1,.4,.3,False)):
            with self.subTest(sign=sign,prior=prior,gap=gap):
                q = Sequence(s=872.)
                q.hold(11,0.,3.*sign,gap=prior)
                q.tick(0.,3.*sign,gap=gap)
                a,b = (q.g.observe(i)["right_of_way"] for i in (0,1))
                self.assertEqual(a["give_room_mask"],2 if expected else 0)
                self.assertEqual(b["priority_mask"],1 if expected else 0)
                self.assertFalse(q.calls())
                q.hold(3,0.,3.*sign,gap=gap)
                self.assertFalse(q.g.observe(0)["right_of_way"]["give_room_mask"])

    def test_interpolation_between_ticks(self):
        for s, expected in ((876.,False),(872.,True)):
            q = Sequence(s=s)
            q.hold(11,0.,3.,gap=.4)
            q.tick(0.,3.,gap=-.1)
            self.assertEqual(bool(q.g.observe(1)["right_of_way"]["priority_mask"]),expected)

    def test_exit_lane_and_neutralisation(self):
        for case in ("short","room","vsc","late"):
            q = Sequence(s=1327.)
            q.hold(14,-2.65,-5.55,gap=1.4 if case=="late" else .8)
            if case=="vsc":
                q.r.vsc = True
            for x in (2.85,3.15,3.45,3.5 if case=="room" else 3.72):
                q.tick(-x,-5.55,gap=.8)
            q.hold(4,-3.5,-5.55,gap=.8)
            self.assertEqual(q.calls(),[(0,"no_space",5)] if case=="short" else [])
            if case=="short":
                self.assertEqual(q.r.reviews[0]["priority"],1)

    def test_lateral_cuts_by_attacker_and_defender_without_a_hit(self):
        for gap in (-2.,2.):
            q = Sequence(s=1327.)
            q.hold(4,0.,2.8,gap=gap)
            for k in range(1,6):
                q.tick(.23*k,2.8+.18*max(0,k-2),gap=gap)
            q.hold(4,1.15,3.4,gap=gap)
            self.assertEqual(q.calls(),[(0,"unsafe_block",10)])

    def test_no_claim_if_other_car_was_already_departing(self):
        for gap in (2.,8.):
            q = Sequence()
            q.hold(5,0.,2.8,gap=gap,closing=6.)
            for k in range(1,6):
                q.tick(.23*k,2.8+.3*k,gap=gap,closing=6.)
            q.hold(4,1.15,4.3,gap=gap,closing=6.)
            self.assertFalse(q.calls())
