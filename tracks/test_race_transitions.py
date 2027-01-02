"""Regression cases for returning defenders, first VSC gates and qualifying traffic."""
import json
import unittest
from pathlib import Path

from arena.recording import Recorder
from constructor import normalize
from defense import Defense, Duel, Sample
from direct import DirectQ
from game import PLAY_TRACKS
from grip20.weather import WeatherRace
from test_blue_pairs import position
from test_defense import race
from verify import verify


class ReturnTests(unittest.TestCase):
    def returning(self, sign, net, speed, closing, brake=False, legacy=False, away=False):
        d = Duel()
        for t,x in enumerate((0.,.20,.60,1.),1):
            room = 2.8-x
            y = 3.+(.45 if away and t>=3 else 0.)
            d.add(Sample(t,x*sign,y*sign,net+5.4,closing if t<=2 else 0.,5.4,2.,
                         room if sign>0 else 5.,room if sign<0 else 5.,
                         .75 if t>=3 and brake else 0.,False))
        first = Defense(0,1,-sign,0.,150.)
        return d.danger(first,True,1.92,check_closing=True,return_speed=None if legacy else speed)

    def test_distant_return_and_close_attack(self):
        for sign in (-1,1):
            for net,speed,closing in ((38.86,94.,.63),(30.,85.,-4.),(15.01,45.,0.)):
                self.assertIsNone(self.returning(sign,net,speed,closing))
                self.assertEqual(self.returning(sign,net,speed,closing,legacy=True)[0],"no_space")
            for net,speed,closing in ((15.,45.,-1.),(23.,92.,0.),(32.,92.,32.)):
                code,fields = self.returning(sign,net,speed,closing)
                self.assertEqual(code,"no_space")
                self.assertEqual(fields["context"],"defense_return")
                self.assertEqual(fields["clearance_m"],net)

    def test_evasion_keeps_protection(self):
        for sign in (-1,1):
            self.assertIsNone(self.returning(sign,27.,75.,18.))
            for opts in (dict(brake=True),dict(away=True)):
                event = self.returning(sign,27.,75.,18.,**opts)
                self.assertEqual(event[0],"no_space")
                self.assertTrue(event[1]["evading"])
                self.assertIsNone(self.returning(sign,38.86,94.,.63,**opts))


class VscTests(unittest.TestCase):
    def trial(self,first=135,delay=0,release=100,enabled=True,n=1,brake=1.,wet=False):
        design = normalize(json.loads(Path(__file__).with_name("designs").joinpath("astra.json").read_bytes()))
        g = WeatherRace(n,PLAY_TRACKS.index("monza"),[design]*n,track="monza",physics="grip-20",
                        weather="rain" if wet else "dry",weather_seed=6 if wet else 55091031,
                        mode="short",vsc_start=enabled)
        while g.turn < first+50:
            age = g.turn-first
            g.control.course_hold = age >= -1
            self.assertEqual(g.control.vsc,age>=0)
            if wet and age==0:
                self.assertGreater(g.observe(0)["surface"]["local"],.1)
            pedal = -brake if delay<=age<release else 1.
            g.step({i:g.decode(i,f"D {pedal} 0 0 0") for i in range(n)})
        self.assertNotIn(0,g.control.first_gate)
        return g.control.delta[0],[x["seconds"] for x in g.control.penalties
                                  if x["seat"]==0 and x["reason"]=="vsc_delta"]

    def test_immediate_brake_against_legacy(self):
        for n in (1,2,12):
            for first in (135,136):
                old,fine = self.trial(first,n=n,enabled=False)
                new,after = self.trial(first,n=n)
                self.assertEqual(old,new)
                self.assertGreater(new,0.)
                self.assertEqual(fine,[5] if first==135 else [])
                self.assertEqual(after,[])

    def test_delay_and_release(self):
        for t in (135,136):
            for delay in (1,2,5,15):
                self.assertEqual(self.trial(t,delay)[1],[5])
        for age in (4,6,9):
            self.assertEqual(self.trial(release=age)[1],[5])
        self.assertEqual(self.trial(brake=.35)[1],[5])
        self.assertEqual(self.trial(brake=.65)[1],[])
        self.assertEqual(self.trial(brake=.79)[1],[])

    def test_wet_road_needs_more_than_fifteen_steps(self):
        for first in (127,135,136):
            self.assertEqual(self.trial(first,wet=True,enabled=False)[1],[5])
            self.assertEqual(self.trial(first,wet=True)[1],[])
        self.assertEqual(self.trial(135,wet=True,delay=1)[1],[5])

    def test_deep_water_keeps_debt_until_recovered(self):
        g = WeatherRace(1,PLAY_TRACKS.index("monza"),track="monza",physics="grip-20",
                        weather="rain",weather_seed=27,mode="short")
        position(g,0,4*g.control.sector-65.-8.8,88.)
        g.control.course_hold=True
        g.step({0:g.decode(0,"D 0 0 0 0")})
        self.assertGreater(g.observe(0)["surface"]["local"],.5)
        for step in range(1,51):
            g.step({0:g.decode(0,"D -1 0 0 0")})
            if step==35:
                self.assertLess(g.control.delta[0],-.1)
                self.assertIn(0,g.control.first_gate)
        self.assertGreaterEqual(g.control.delta[0],-.1)
        self.assertFalse(g.control.first_gate)
        self.assertFalse(g.control.penalties)

    def test_must_settle_and_never_double_bill(self):
        for case in ("expiry","entry","end","retirement","next_gate","release","speed_gain"):
            g = race()
            rc,c = g.control,g.cars[0]
            rc.turn = 150 if case=="expiry" else 105
            rc.first_gate[0] = 100,True
            rc.delta[0] = -.35
            c.update(v=63.,s=rc.sector+1. if case=="next_gate" else 106.)
            if case=="entry":
                c["lane"] = "IN"
            if case=="retirement":
                c["flag"] = "RETIRED"
            old = dict(c,v=62. if case=="speed_gain" else 66.,s=c["s"]-6.)
            rc.check_delta(0,old,c,case=="end",0. if case=="release" else -1.)
            self.assertNotIn(0,rc.first_gate)
            self.assertEqual(c["penalty_s"],5)
            rc.check_delta(0,old,c,True,-1.)
            self.assertEqual(c["penalty_s"],5)
            rc.delta[0] = -4.3
            rc.check_delta(0,old,c,True,-1.)
            self.assertEqual(c["penalty_s"],10)

    def test_good_first_gate_spends_the_only_chance(self):
        g = race()
        rc,c = g.control,g.cars[0]
        rc.turn = 102
        rc.first_gate[0] = 100,False
        c.update(s=rc.sector+1.,v=77.)
        old = dict(c,v=80.,s=c["s"]-7.)
        rc.check_delta(0,old,c,False,-1.)
        self.assertFalse(rc.first_gate)
        rc.delta[0] = -.2
        rc.check_delta(0,old,c,False,-1.)
        self.assertEqual(c["penalty_s"],5)


class QualifyingPassTests(unittest.TestCase):
    def grid(self,gap=15.,remaining=827.,left=48,n=2,enabled=True):
        g = DirectQ(n,0,track="barcelona",stage="Q",q_cool_pass=enabled)
        g.turn = g.control.turn = g.deadline-left
        for i in range(n):
            g.fit(i,1)
            position(g,i,2*g.length-remaining-i*gap,10. if i==0 else 40.)
            g.cars[i].update(lane="TRACK",ghost=False,lap_type="FLY" if i else "COOL",
                             attempts_left=1,invalid=None if i else "track_limits",flying_us=380000000)
            g.pits[i]["phase"]="RACING"
        return g

    def test_unreachable_or_no_attempts(self):
        for remaining,allowed in ((575.99,False),(576.,False),(576.01,True),(827.,True)):
            g = self.grid(remaining=remaining)
            g.blue_pairs.update(g.control)
            self.assertEqual(g.blue_pairs.passable,[2,1] if allowed else [0,0])
            self.assertEqual(g.observe(1)["blue_pass_mask"],int(allowed))
        g = self.grid(remaining=100.)
        g.cars[0]["attempts_left"]=0
        g.blue_pairs.update(g.control)
        self.assertEqual(g.blue_pairs.mask,[2,1])

    def test_never_arm_under_flags_or_ineligible_phases(self):
        for key,value,seat in (("lap_type","FLY",0),("lap_type","OUT",0),("lap_type","COOL",1),
                               ("invalid","gate",1),("lane","OUT",0),("lane","IN",1),
                               ("race_flag","DOUBLE_YELLOW",0),("race_flag","YELLOW",1),
                               ("ghost",True,0),("flag","RETIRED",1),("phase","COMMITTED",0),
                               ("phase","MERGING",1),("phase","REQUESTED",0)):
            g = self.grid()
            (g.pits if key=="phase" else g.cars)[seat][key] = value
            g.blue_pairs.update(g.control)
            self.assertFalse(any(g.blue_pairs.mask),key)
        for g in (self.grid(enabled=False),self.grid(gap=70.),self.grid(gap=-2.)):
            g.blue_pairs.update(g.control)
            self.assertFalse(any(g.blue_pairs.mask))
        g = self.grid()
        g.control.vsc = True
        g.blue_pairs.update(g.control)
        self.assertFalse(any(g.blue_pairs.mask))

    def test_two_flying_cars_must_still_avoid_each_other(self):
        g = self.grid(n=3)
        g.blue_pairs.update(g.control)
        self.assertEqual(g.blue_pairs.passable,[6,1,1])
        self.assertEqual(g.blue_pairs.mask,[6,1,1])
        self.assertEqual([x.blue_mask for x in g.engine.grid.inputs[:3]],[6,1,1])
        g.cars[0]["flag"]="RETIRED"
        g.blue_pairs.update(g.control)
        self.assertEqual(g.blue_pairs.mask,[0,0,0])

    def test_flying_and_cooling_roles_can_be_inverted(self):
        g = self.grid()
        g.cars.reverse()
        g.blue_pairs.update(g.control)
        self.assertEqual(g.blue_pairs.active,{(1,0,0)})
        self.assertEqual(g.blue_pairs.passable,[2,1])

    def test_revocation_and_overlap(self):
        for case in ("yellow","vsc","invalid","commit"):
            g = self.grid()
            bp = g.blue_pairs
            bp.update(g.control)
            self.assertEqual(bp.passable,[2,1])
            g.cars[1]["s"]=g.cars[0]["s"]+1.
            if case=="yellow":
                g.cars[0]["race_flag"]="YELLOW"
            if case=="vsc":
                g.control.vsc=True
            if case=="invalid":
                g.cars[1]["invalid"]="gate"
            if case=="commit":
                g.pits[1]["phase"]="COMMITTED"
            for _ in range(5):
                g.control.turn+=1
                bp.update(g.control)
                self.assertEqual(bp.passable,[0,0])
                self.assertEqual(bp.mask,[2,1])
                self.assertEqual(g.control.state()["blue_guards"],[[0,1,0]])
            if case=="yellow":
                g.cars[0]["race_flag"]="GREEN"
                bp.update(g.control)
                self.assertEqual(bp.passable,[2,1])
            g.cars[1]["s"]+=19.
            bp.update(g.control)
            self.assertEqual(bp.mask,[0,0])
            self.assertFalse(any(x.blue_mask for x in g.engine.grid.inputs))

    def test_mask_is_pair_local_and_no_wake(self):
        g = self.grid(gap=20.,n=3)
        g.cars[2]["lap_type"]="OUT"
        g.blue_pairs.update(g.control)
        self.assertEqual(g.blue_pairs.mask,[2,1,0])
        self.assertEqual(g.control.state()["blue_pairs"],[[0,1,0]])
        for _ in range(8):
            g.step({i:g.decode(i,"D 0 0 0 0 1") for i in range(3)})
            self.assertNotIn((0,1),g.control.touching)
            a = g.engine.grid.inputs[1]
            self.assertEqual((a.draft,a.dirty_l,a.dirty_r,a.dirty_rear),(0.,0.,0.,0.))
        self.assertGreater(g.cars[1]["s"],g.cars[0]["s"])

    def test_race_and_qualifying_version_scope(self):
        for enabled in (True,False):
            g = race(1,return_review=enabled,vsc_start=enabled)
            rec = Recorder(g,["a"],actions_only=True)
            g.sample_stride=rec.stride
            while not g.done:
                rec.append(g.step({0:g.decode(0,"D 0 0 0 0")}),g.turn,g.done)
            rec.doc["result"]=g.result()
            self.assertEqual(verify(rec.doc),g.turn)
            h=rec.doc["header"]
            self.assertEqual("vsc_start" in h,enabled)
            self.assertEqual("return_review" in h,enabled)
            self.assertNotIn("q_cool_pass",h)
            for field in ("q_cool_pass","vsc_start","return_review"):
                for bad in (True,2,"1",0,1.):
                    with self.assertRaises(ValueError):
                        verify(dict(rec.doc,header=dict(h,**{field:bad})))
            with self.assertRaises(ValueError):
                verify(dict(rec.doc,header=dict(h,q_cool_pass=1)))
            q = self.grid(enabled=enabled).header()
            self.assertEqual("q_cool_pass" in q,enabled)
            self.assertNotIn("return_review",q)
            self.assertNotIn("vsc_start",q)
