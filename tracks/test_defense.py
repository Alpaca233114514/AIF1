"""Deterministic defense fixtures. Scripted paths isolate rules from actual Grip-20 drives."""
import json
import unittest
from unittest.mock import patch

from arena import recording
from direct import DirectQ, DirectRace
from direct_lab import inputs
from game import GRIP19, RIGID
from grip20.weather import WeatherRace
from test_weaving import MirrorDriver
from verify import verify
from workshop import PRESETS


def race(n=2, **kw):
    return DirectRace(n, 0, [PRESETS[0]]*n, track="monza", mode="short",
                      physics=RIGID, **kw)


class Sequence:
    """Inject pre-contact race samples into the same callback as the live judge."""
    def __init__(self, n=2, s=140.):
        self.g = race(n)
        self.r = self.g.control
        self.s = s
        self.j = 1
        self.r.touching = set()
        for k,c in enumerate(self.g.cars):
            c.update(s=s-80*k, v=45., left=0., ax=0.)

    def tick(self, x, y, *, gap=18., closing=1., slow=False, brake=0., contact=False, flags=()):
        g,r = self.g,self.r
        r.turn += 1
        self.s += 4.5
        r.previous = [dict(c) for c in g.cars]
        g.cars[0].update(s=self.s, left=x, ax=-7. if slow else 0.)
        g.cars[self.j].update(s=self.s-gap, left=y, v=45.+closing)
        r.free_left = {i:c["left"] for i,c in enumerate(g.cars)}
        traces = [dict(reasons=set()) for _ in g.cars]
        traces[self.j]["brake"] = brake
        traces[0]["reasons"].update(flags)
        r.touching = {(0,self.j)} if contact else set()
        if contact:
            for i in (0,self.j):
                traces[i]["reasons"].add("contact")
        r.weaving.review(r, traces)

    def hold(self, n, *args, **kw):
        for _ in range(n):
            self.tick(*args, **kw)

    def cover(self, start, end):
        for k in range(1,6):
            self.tick(start, start+(end-start)*k/5.)
        for k in range(1,9):
            self.tick(start+(end-start)*k/8., end)

    def first(self):
        self.hold(4,0.,0.)
        self.cover(0.,2.4)

    def second(self):
        self.cover(2.4,-2.4)
        self.hold(4,-2.4,-2.4)

    def calls(self):
        return [(p["seat"],p["reason"],p["seconds"]) for p in self.r.penalties]


class DefenseTests(unittest.TestCase):
    def test_physical_second_cover_and_damage(self):
        # Identical driver logic in both versions. No injected positions after launch.
        for current in (False,True):
            for damage in (0.,.0000882):
                with self.subTest(current=current,damage=damage):
                    g = DirectRace(2,0,[PRESETS[0]]*2,track="monza",mode="short",
                                   physics=RIGID,review_version=None if current else 1)
                    for i,c in enumerate(g.cars):
                        c.update(s=120.-20*i,v=45.+i,left=0.,aero_damage=damage)
                    bots = [MirrorDriver(g.observe(i)) for i in range(2)]
                    bots[1].target = 46.
                    for _ in range(85):
                        g.step({i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots)})
                        self.assertFalse(g.control.touching)
                    if current:
                        review, = g.control.reviews
                        self.assertEqual((review["first"],review["at"],review["turn"]),(19,52,55))
                        self.assertEqual(review["reason"],"second_block")
                        self.assertEqual((g.cars[0]["penalty_s"],g.cars[1]["penalty_s"]),(5,0))
                        self.assertEqual(g.stewards.pending(0)[0]["seconds"],5)
                    else:
                        self.assertEqual([p["turn"] for p in g.control.penalties],[] if damage else [77])

    def test_second_cover_once_and_mirrored(self):
        for sign in (-1,1):
            q=Sequence()
            q.hold(4,0.,0.)
            q.cover(0., sign*2.4)
            self.assertEqual(q.calls(),[])
            q.cover(sign*2.4, -sign*2.4)
            q.cover(-sign*2.4, sign*2.4)
            self.assertEqual(q.calls(),[(0,"second_block",5)])
            self.assertEqual(q.r.reviews[0]["other"],1)

    def test_legal_hold_return_and_attacker_weave(self):
        for x in (0.,.2,-.2,2.4):
            q=Sequence()
            q.first()
            q.cover(2.4, x)
            for y in (-3.,3.,-3.,3.):
                q.hold(6,x,y)
            self.assertEqual(q.calls(),[])

    def test_return_then_block_same_side(self):
        q=Sequence()
        q.first()
        q.cover(2.4,0.)
        q.hold(4,0.,0.)
        q.cover(0.,2.4)
        q.hold(4,2.4,2.4)
        self.assertEqual(q.calls(),[(0,"second_block",5)])

    def test_shift_of_pursuer_does_not_refresh_defense(self):
        q=Sequence(n=3)
        q.first()
        q.g.cars[1]["s"] = q.s-100.
        q.j = 2
        q.hold(4,2.4,2.4)
        q.second()
        self.assertEqual(q.calls(),[(0,"second_block",5)])
        e, = q.r.reviews
        self.assertEqual((e["first_other"],e["other"]),(1,2))

    def test_range_gap_and_timing_line(self):
        for s in (140., 5544.):
            q=Sequence(s=s)
            q.first()
            self.assertIn(0, q.r.weaving.defended)
            q.hold(39,2.4,2.4,gap=41.)
            q.hold(4,2.4,2.4)
            q.second()
            self.assertEqual(q.calls(),[(0,"second_block",5)])

    def test_passing_pair_does_not_hide_an_unrelated_defense(self):
        for mode in ("solid","guard","front_only","rear_only","allowed"):
            with self.subTest(mode=mode):
                q = Sequence(n=3)
                g = q.g
                first,second,other = g.cars
                second["s"] = q.s-18.
                other.update(s=q.s-25.+g.length, v=55., left=1.)
                if mode in ("front_only","allowed"):
                    first["blue_for"] = 2
                if mode in ("rear_only","allowed"):
                    second["blue_for"] = 2
                g.blue_pairs.update(q.r)
                second["blue_for"] = None
                tick = q.tick
                def move(*args,**kw):
                    other["s"] = q.s+4.5-9.+(0. if mode=="solid" else g.length)
                    g.blue_pairs.update(q.r)
                    tick(*args,**kw)
                q.tick = move
                q.first()
                q.second()
                self.assertEqual(g.blue_pairs.mask, [0,0,0] if mode=="solid" else [4,4,3])
                expected = {"front_only":[4,0,1],"rear_only":[0,4,2],"allowed":[4,4,3]}
                self.assertEqual(g.blue_pairs.passable, expected.get(mode,[0,0,0]))
                self.assertEqual(q.calls(),[(0,"second_block",5)] if mode=="allowed" else [])

    def test_corner_refreshes_defense(self):
        q=Sequence()
        q.first()
        q.s=920.
        q.hold(4,2.4,2.4)
        self.assertFalse(q.r.weaving.defended)
        q.s=1550.
        q.hold(4,2.4,2.4)
        q.second()
        self.assertEqual(q.calls(),[])

    def test_synchronised_lane_change_and_small_steering(self):
        q=Sequence()
        for x,y in ((3.,3.),(-3.,-3.),(.3,2.4),(-.3,-2.4))*4:
            q.hold(5,x,y)
        self.assertEqual(q.calls(),[])

    def test_stable_rear_lane(self):
        q=Sequence()
        for side in (1,-1):
            q.hold(5, 0., side*2.4)
            for k in range(1,9):
                q.tick(.3*k*side,2.4*side)
        q.hold(4,-2.4,-2.4)
        self.assertEqual(q.calls(),[(0,"second_block",5)])

    def test_cut_under_braking_or_safe_preexisting_line(self):
        for sign in (-1,1):
            for braking in (True,False):
                q=Sequence()
                # 0.65 < projected time to contact < 1.0 s. Isolate the braking rule.
                approach = dict(gap=10., closing=5.5)
                q.hold(5,0.,2.8*sign,**approach)
                q.hold(3,0.,2.8*sign,slow=braking,**approach)
                for dx in (.22,.51,.85,1.1,1.3):
                    q.tick(dx*sign,2.8*sign,slow=braking,**approach)
                q.hold(4,1.3*sign,2.8*sign,**approach)
                self.assertEqual(q.calls(),[(0,"braking_move",10)] if braking else [])
        q=Sequence()
        for k in range(18):
            q.tick(.18*k,3.9,slow=k>=6)
        q.hold(5,3.1,3.9)
        self.assertEqual(q.calls(),[])

    def test_unsafe_first_cut_without_contact(self):
        for closing,penalty in ((1.,False),(6.,True)):
            q=Sequence()
            q.hold(5,0.,2.8,gap=9.,closing=closing)
            for k in range(1,6):
                q.tick(.23*k,2.8,gap=9.,closing=closing)
            q.hold(4,1.15,2.8,gap=9.,closing=closing)
            self.assertEqual(q.calls(),[(0,"unsafe_block",10)] if penalty else [])
            self.assertFalse(q.r.touching)

    def test_rear_evades_and_avoids_contact(self):
        q=Sequence()
        q.hold(5,0.,2.8,gap=8.,closing=6.)
        for k in range(1,6):
            q.tick(.23*k,2.8+.18*max(0,k-2),gap=8.,closing=6.)
        q.hold(4,1.15,3.4,gap=8.,closing=6.)
        self.assertEqual(q.calls(),[(0,"unsafe_block",10)])
        self.assertTrue(q.r.reviews[0]["evading"])

    def test_no_blame_for_rear_lunge_and_brake_alone(self):
        for x in (0.,.13):
            q=Sequence()
            q.hold(5,0.,3.5,gap=8.,closing=6.)
            for k in range(1,10):
                q.tick(x*k,3.5-.39*k,gap=8.,closing=6.,brake=.95)
            q.hold(4,x*9,0.,gap=8.)
            self.assertEqual(q.calls(),[])

    def test_one_car_width_including_equality(self):
        for sign in (1,-1):
            for extra in (.01,0.,-.01):
                q=Sequence()
                a,b=q.g.cars
                def position():
                    return q.g.half_width(q.s+4.5)-a["width"]/2-b["width"]-extra
                # The second car runs against the white line. Moving its centre
                # further in would create a separate cut regardless of edge room.
                def rear():
                    return sign*(q.g.half_width(q.s+4.5)-b["width"]/2)
                for _ in range(5):
                    q.tick(2.65*sign,rear(),gap=3.)
                for t in range(1,6):
                    q.tick(sign*(2.65+(position()-2.65)*t/5.),rear(),gap=3.)
                for _ in range(4):
                    q.tick(sign*position(),rear(),gap=3.)
                self.assertEqual(q.calls(),[(0,"no_space",5)] if extra<0 else [])

    def test_contact_review_has_priority(self):
        q=Sequence()
        q.hold(5,0.,2.8,gap=8.,closing=6.)
        for k in range(1,6):
            q.tick(.23*k,2.8,gap=8.,closing=6.)
        self.assertTrue(q.r.weaving.pending)
        q.tick(1.3,2.8,gap=5.,contact=True)
        q.hold(5,1.3,2.8,gap=5.)
        self.assertEqual(q.calls(),[])

    def test_return_near_turn_with_or_without_one_width(self):
        for station in (315.,620.):
            for end in (3.60,3.94):
                q=Sequence(s=station)
                q.hold(4,4.2,4.2)
                q.cover(4.2,1.8)
                for k in range(1,9):
                    q.tick(1.8+(end-1.8)*k/8.,5.54)
                q.hold(4,end,5.54)
                self.assertEqual(q.calls(),[(0,"no_space",5)] if station==620. and end==3.94 else [])

    def test_no_excuse_from_cosmetic_damage_but_recovery_excluded(self):
        for reason in ("off","track_limits","wall","slip"):
            q=Sequence()
            q.first()
            for k in range(1,8):
                q.tick(2.4-k*.53,-2.4,flags=(reason,))
            q.hold(5,-2.4,-2.4)
            self.assertFalse(q.calls())

    def test_short_gp_and_shared_cli_select_race_only(self):
        import race as cli
        class Chosen(Exception):
            pass
        def inspect(factory,commands,names,seed):
            g=factory(len(commands),seed)
            self.assertEqual(g.header()["stewarding"],"contact-6")
            self.assertEqual(g.header()["weaving_review"],3)
            self.assertEqual(g.header()["blue_collision"],"blue-pair-air-1")
            raise Chosen()
        for args in ("--mode short","--mode gp --weather dry","--mode short --shared"):
            with patch("sys.argv",["race",*args.split()]), \
                    patch.object(cli.core,"run_match",side_effect=inspect), \
                    patch("weekend.qualify",return_value={"grid":[1,0]}) as qualify:
                with self.assertRaises(Chosen):
                    cli.main()
                if qualify.called:
                    self.assertNotIn("review_version",qualify.call_args.kwargs)
                    self.assertNotIn("blue_collision",qualify.call_args.kwargs)

    def test_exclusions_by_reason(self):
        for case in ("yellow","vsc","blue","pit","stopped","lapping","ghost",
                     "interference","obstacle","loss","give_back","turn"):
            with self.subTest(case=case):
                q=Sequence(3)
                g,r=q.g,q.r
                if case=="yellow": r.zones[0]={}
                if case=="vsc": r.vsc=True
                if case=="blue": g.cars[0]["blue_for"]=1
                if case=="pit": g.pits[0]["phase"]="APPROACH"
                if case=="stopped": g.cars[0]["v"]=0.
                if case=="ghost": g.cars[1]["ghost"]=True
                if case=="give_back": r.duels.pending[0,1]={}
                if case=="turn": g.straights=[False]*len(g.rows)
                for n in range(14):
                    if case=="obstacle": g.cars[2].update(s=q.s+18.,left=0.)
                    if case=="interference": g.cars[2].update(s=q.s-8.,left=2.4)
                    q.tick(.25*max(0,min(5,n-4)),2.8,gap=8.+(g.length if case=="lapping" else 0.),
                           closing=6.,flags=("slip",) if case=="loss" else ())
                self.assertEqual(q.calls(),[])

    def test_replay_versions_and_tamper(self):
        for current in (False, True):
            g=WeatherRace(2,0,[PRESETS[0]]*2,track="monza",mode="short",physics=RIGID,
                          weather="dry",weather_seed=0,review_version=None if current else 1)
            log=recording.Recorder(g,["front","rear"],actions_only=True)
            g.sample_stride=log.stride
            while not g.done and g.turn<200:
                f=g.step({i:g.decode(i,"D 0 0 0 0") for i in (0,1)})
                log.append(f,g.turn,g.done)
            self.assertTrue(g.done)
            log.doc["result"]=g.result()
            doc=json.loads(json.dumps(log.doc,allow_nan=False))
            self.assertEqual(doc["header"]["weaving_review"],3 if current else 1)
            self.assertEqual(verify(doc),g.turn)
            for invalid in (True,0,4,"2"):
                doc["header"]["weaving_review"]=invalid
                with self.assertRaisesRegex(ValueError,"defense review version"):
                    verify(doc)

    def test_scope(self):
        self.assertNotIn("weaving_review",DirectQ(2,0,track="monza",stage="Q",physics=RIGID).header())
        self.assertEqual(DirectRace(2,0,mode="gp",physics=RIGID).header()["weaving_review"],3)
        for kw in (dict(legacy_weaving=True),dict(legacy_blue=True),dict(penalties=False),
                   dict(vehicle_model="vehicle-6")):
            g = race(**kw)
            self.assertNotEqual(g.header().get("weaving_review"),3)
            self.assertNotIn("right_of_way",g.observe(0))
            self.assertNotIn("blue_collision",g.header())
        self.assertEqual(DirectRace(2,0,mode="short",physics=GRIP19).header()["weaving_review"],1)
