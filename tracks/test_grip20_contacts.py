"""Contact rulings after a longitudinal impulse in Grip-20."""
from unittest import SkipTest, TestCase
import json

from arena import recording
from contacts import Motion
from direct import DirectRace
from game import GRIP19, RIGID
from grip20 import native
from verify import verify
from workshop import PRESETS


def race(**options):
    return DirectRace(2,0,[PRESETS[0]]*2,track="monza",mode="short",physics=RIGID,**options)


def command(car,target,steer=0.):
    pedal = max(-1.,min(1.,.14+.33*(target-car["v"])))
    return dict(pedal=pedal,steer=steer,boost=0,pit=0)


class ContactReviewTests(TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            native.library()
        except native.CompilerUnavailable as exc:
            raise SkipTest(str(exc)) from exc

    def test_powered_rear_hit_and_exclusions(self):
        g = race()
        r = g.control
        g.cars[0].update(s=370.,v=64.,left=1.3)
        g.cars[1].update(s=363.4,v=80.,left=.12)
        r.begin(g.cars,range(2))
        r.free_reasons = [set(),set()]
        r.free_left = {0:.40,1:-.39}
        r.duels.inputs.extend([(0.,.98)]*3)
        hit = lambda: r.duels.powered_rear_hit(1,0,-1.18,-.79,1.99)
        self.assertTrue(hit())
        r.contacts.add((0,2))
        self.assertFalse(hit())
        r.contacts.clear()
        r.free_left[1]=.12
        self.assertFalse(hit())
        r.free_left[1]=-.39
        r.duels.inputs.append((0.,0.))
        self.assertFalse(hit())

    def test_shared_grid_keeps_own_sensors_and_braking(self):
        g = race()
        self.assertEqual(g.header()["race_safety"],1)
        self.assertNotIn("race_safety",race(race_safety=False).header())
        for turn in range(10):
            before=[c["v"] for c in g.cars]
            g.step({i:command(c,40. if turn<7 else 0.) for i,c in enumerate(g.cars)})
            for i in range(2):
                data=json.loads(g.encode(i))
                self.assertEqual(data["cars"],g.observe(i)["cars"])
                self.assertEqual(data["car"]["v"],g.cars[i]["v"])
                for j,c in enumerate(g.cars):
                    self.assertLessEqual(abs(data["cars"][j]["s"]-c["s"]),.050001)
                    v=c["v"]
                    expected=round(v-min(.5,max(0.,v-before[j])*.5),0)
                    self.assertEqual(data["cars"][j]["v"],expected)
                    self.assertEqual(g.public_frame()["cars"][j]["v"],v)

    def test_recovering_speed_after_a_rear_impact(self):
        for lead,laps in ((0,0),(0,1),(1,1)):
            with self.subTest(lead=lead,laps=laps):
                # Lapped cars can only produce this impact in archived races.
                g = race(review_version=1) if laps else race()
                a,b = g.cars[lead],g.cars[1-lead]
                a.update(s=370.,v=40.,left=0.)
                b.update(s=320.+laps*g.length,v=47.,left=0.,completed=laps,lap=1+laps)
                for _ in range(65):
                    f = g.step({lead:command(a,40.),1-lead:command(b,47.)})
                self.assertEqual(g.control.contacts,{(0,1)})
                self.assertEqual(f["telemetry"][lead]["brake"],0.)
                self.assertGreater(a["v"],g.engine.grid.free_moves[lead].speed+3)
                f = g.step({lead:command(a,40.),1-lead:command(b,47.)})
                self.assertGreater(f["telemetry"][lead]["brake"],.8)
                self.assertEqual(g.control.contacts,{(0,1)})
                for _ in range(5):
                    g.step({lead:command(a,40.),1-lead:command(b,47.)})
                self.assertFalse(g.control.penalties)
                self.assertEqual([e["reason"] for e in g.control.reviews if e["reason"]=="blue_flag"],
                                 ["blue_flag"] if laps else [])

    def test_first_contact_remains_reviewable(self):
        for front,rear,seat,reason in ((0.,47.,0,"brake_check"),(40.,50.,1,"rear_end")):
            with self.subTest(reason=reason):
                g = race()
                a,b = g.cars
                a.update(s=370.,v=40.,left=0.)
                b.update(s=364.5,v=rear,left=0.)
                g.step({0:command(a,front),1:command(b,rear)})
                self.assertEqual([(p["seat"],p["reason"],p["seconds"]) for p in g.control.penalties],
                                 [(seat,reason,10)])

    def test_only_the_original_pursuer_is_excluded(self):
        g = DirectRace(3,0,[PRESETS[0]]*3,track="monza",mode="short",physics=RIGID)
        r = g.control
        for k,c in enumerate(g.cars):
            c.update(s=370.-6*k,v=40.+k,left=0.)
        r.begin(g.cars,range(3))
        r.free_left = {k:0. for k in range(3)}
        r.free_reasons = [set() for _ in g.cars]
        r.duels.rear_impact(1,0,40.,43.)
        r.contacts = {(0,1)}
        g.cars[0]["v"] = 43.
        traces = [{"brake":1.},{},{}]
        r.turn = 1
        r.duels.commands(traces,{0:Motion(41.,0.,4.,False,0)})
        self.assertEqual(r.duels.longitudinal(1,0,0.,0.,2.),"contact")
        self.assertEqual(r.duels.longitudinal(2,0,0.,0.,2.),"brake_check")
        self.assertEqual(r.duels.longitudinal(1,0,2.,0.,2.),"contact")
        r.free_left[0] = .25
        self.assertEqual(r.duels.longitudinal(1,0,2.,1.75,2.),"late_chop")

    def test_recovery_does_not_renew_or_hide_a_new_brake_check(self):
        g = race()
        r = g.control
        a,b = g.cars
        a.update(s=370.,v=40.,left=0.)
        b.update(s=364.,v=46.,left=0.)
        r.begin(g.cars,range(2))
        r.free_left = {0:0.,1:0.}
        r.free_reasons = [set(),set()]
        for end,speed,separated in ((1,39.,False),(5,41.,False),(2,41.,True)):
            with self.subTest(end=end,speed=speed,separated=separated):
                r.turn = 0
                a["v"] = 40.
                r.contacts = set()
                r.duels.rear_impact(1,0,40.,43.)
                r.contacts = {(0,1)}
                a["v"] = 43.
                for turn in range(1,end+1):
                    r.turn = turn
                    if turn==end and separated:
                        r.contacts.clear()
                    motion = Motion(speed if turn==end else 42.,0.,4.,False,0)
                    r.duels.commands([{"brake":1.},{}],{0:motion})
                    reason = r.duels.longitudinal(1,0,0.,0.,2.)
                    self.assertEqual(reason,"brake_check" if turn==end else "contact")
                    if turn<end:
                        r.duels.rear_impact(1,0,39.,44.)

    def test_contact_replay_uses_its_own_ruling(self):
        for ruling in ("contact-3","contact-4","contact-5","contact-6"):
            g = race(review_version={"contact-5":2,"contact-6":3}.get(ruling,1))
            if ruling=="contact-3":
                g.control.stewarding = ruling
            log = recording.Recorder(g,["a","b"],actions_only=True)
            g.sample_stride = log.stride
            # Start from the normal grid so verification reconstructs the collision.
            while not g.done and g.turn<350:
                orders = {}
                for i,c in enumerate(g.cars):
                    if not g.driver_active(i):
                        continue
                    steer = max(-.06,min(.06,-.017*c["left"]-.014*c["lateral_v"]-.12*c["yaw"]))
                    orders[i] = command(c,(40.,47.)[i],steer)
                    if i and g.turn<3:
                        orders[i] = g.decode(i,"D 0 0 0 0")
                    # Stop the follower first to avoid a second braking incident.
                    if g.turn>(71 if i else 77):
                        orders[i] = g.decode(i,"D -1 0 0 0")
                f = g.step(orders)
                log.append(f,g.turn,g.done)
            self.assertTrue(g.done)
            log.doc["result"] = g.result()
            self.assertEqual([p["reason"] for p in g.control.penalties],["brake_check"] if ruling=="contact-3" else [])
            self.assertEqual(log.doc["header"]["stewarding"],ruling)
            self.assertEqual(verify(log.doc),g.turn)
            log.doc["header"]["stewarding"] = "contact-4" if ruling=="contact-3" else "contact-3"
            with self.assertRaises(ValueError):
                verify(log.doc)
        self.assertEqual(DirectRace(2,0,physics=GRIP19).header()["stewarding"],"contact-3")
