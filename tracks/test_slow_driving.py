import unittest

from arena import budget
from game import Game
from grand_prix import GrandPrix
from ladder_rules import points
from race_control import running
from verify import verify


class PaceTests(unittest.TestCase):
    def drive(self, game, speed, ticks):
        for _ in range(ticks):
            if game.done:
                break
            game.step({i: game.decode(i, f"{speed} 0") for i in range(len(game.cars)) if running(game.cars[i])})

    def test_warning_then_disqualification_and_replay(self):
        g = GrandPrix(1,0,mode="short")
        frames, actions = [g.frame()], []
        g.sample_stride = 0
        for turn in range(1,351):
            frame = g.step({0:g.decode(0, "5 0")})
            actions.append(frame["actions"])
            if turn in (149,150,349,350):
                expected = None if turn<150 else "BLACK_WHITE" if turn<350 else "BLACK"
                self.assertEqual(g.cars[0]["flag"],expected)
            if g.done:
                frames.append(frame)
        self.assertTrue(g.done)
        car = g.cars[0]
        self.assertEqual((car["reason"],car["ghost"],car["classified"]),("slow_driving",True,False))
        self.assertEqual(g.result()["score"],[0])
        self.assertEqual(points([dict(car,status="DSQ")],"short")[0]["points"],0)
        self.assertEqual([(r["turn"],r["decision"]) for r in g.control.reviews
                          if r["reason"]=="slow_driving"],[(150,"warning"),(350,"disqualified")])
        doc = dict(header=g.header(),names=["slow"],frames=frames,actions=actions,stride=0,result=g.result())
        self.assertEqual(verify(doc,expand=True),350)
        self.assertEqual(verify(doc),350)

    def test_whole_field_slow_and_recovery(self):
        g = Game(2,0)
        self.drive(g,5,180)
        self.assertEqual(g.cars[0]["flag"],"BLACK_WHITE")
        self.drive(g,60,100)
        self.assertIsNone(g.cars[0]["flag"])
        self.assertEqual(g.control.pace_review.ticks[0],0)
        g = Game(2,0)
        self.drive(g,5,800)
        self.assertTrue(g.done)
        self.assertTrue(all(c["flag"]=="BLACK" for c in g.cars))

    def test_brief_throttle_does_not_reset_warning(self):
        g = GrandPrix(1,0,mode="short")
        self.drive(g,5,180)
        self.drive(g,60,1)
        self.drive(g,5,190)
        self.assertEqual(g.cars[0]["flag"],"BLACK")
        self.assertEqual(sum(r["decision"]=="warning" for r in g.control.reviews),1)

    def test_stops_faults_and_archives(self):
        g = GrandPrix(1,0,mode="short")
        self.drive(g,0,350)
        self.assertEqual((g.turn,g.cars[0]["flag"],g.cars[0]["reason"]),(100,"RETIRED","stopped"))
        for options in (dict(legacy_limits=True), dict(physics="grip-16"), dict(penalties=False)):
            g = GrandPrix(1,0,mode="short",**options)
            self.drive(g,5,370)
            self.assertTrue(running(g.cars[0]))
            self.assertFalse(g.control.pace_review)
        g = GrandPrix(1,0,mode="short",legacy_limits=True)
        first = g.frame()
        self.assertNotIn("race_limits",g.header())
        frames = [first]
        for _ in range(370):
            frames.append(g.step({0:g.decode(0,"5 0")}))
        result = dict(g.result(),match_wall_exceeded=True,limits=budget.policy(mode="short"),wall_ms=120001)
        self.assertEqual(verify(dict(header=g.header(),names=["old"],frames=frames,result=result)),370)

    def test_exemptions_at_black_flag_boundary(self):
        g = GrandPrix(2,0,mode="short")
        control = g.control
        control.turn = 400
        a,b = g.cars
        for excuse in ("vsc","yellow","traffic","pit","exit","wear","damage","collision","no_action","high_target"):
            with self.subTest(excuse=excuse):
                control.zones.clear()
                control.vsc = excuse=="vsc"
                a.update(s=10.,v=5.,left=0.,wear=1. if excuse=="wear" else 0.,
                         aero_damage=.1 if excuse=="damage" else 0.,lane="IN" if excuse=="pit" else "TRACK")
                b.update(s=18. if excuse=="traffic" else 500.,v=5.,left=0.)
                g.pits[0]["phase"] = "EXIT_LANE" if excuse=="exit" else "RACING"
                if excuse=="yellow":
                    control.zones[1]=dict(start=0.,length=50.,seat=1,double=False)
                control.begin([c.copy() for c in g.cars],[0,1])
                control.pace_review.ticks[0] = 299
                orders = {} if excuse=="no_action" else {0:dict(v=80 if excuse=="high_target" else 5)}
                trace = dict(reasons={"contact"} if excuse=="collision" else set())
                control.pace_review.review(control,orders,[trace,dict(reasons=set())])
                self.assertTrue(running(a))
                self.assertLess(control.pace_review.ticks[0],299)

    def test_hard_deadlines_for_all_modes_even_during_cooldown(self):
        for g,limit in ((Game(1,0),3000),(GrandPrix(1,0,mode="short"),30000),(GrandPrix(1,0),75000)):
            with self.subTest(limit=limit):
                self.assertEqual(g.max_ticks,limit)
                g.turn = limit-1
                frame = g.step({0:g.decode(0,"30 0")})
                self.assertTrue(g.done)
                self.assertEqual(frame["turn"],limit)
                self.assertEqual(frame["cars"][0]["reason"],"race_time_limit")
                self.assertEqual(frame["cars"][0]["flag"],"RETIRED")
                with self.assertRaisesRegex(ValueError,"race finished"):
                    g.step({})
        g = Game(1,0)
        g.turn = g.max_ticks-1
        g.cars[0].update(s=g.length-.2,v=30.,left=0.,passed=len(g.checkpoints),splits=[80.,160.])
        g.step({0:g.decode(0,"30 0")})
        self.assertTrue(g.done)
        self.assertIsNotNone(g.cars[0]["finish"])
        self.assertEqual(g.turn,g.max_ticks)

    def test_post_winner_limit_preserves_the_winner(self):
        g = GrandPrix(2,0,mode="short")
        g.turn = 12000
        g.cars[0].update(s=g.length*12-.2,v=30.,left=0.,passed=len(g.checkpoints),
                         completed=11,lap=12,splits=[1100.,1150.],used=["SOFT","MEDIUM"])
        g.step({0:g.decode(0,"30 0")})
        self.assertEqual(g.winner,12)
        self.assertLessEqual(g.max_ticks-g.turn,2500)
        winner = g.cars[0]["finish"]
        g.turn = g.max_ticks-1
        g.step({1:g.decode(1,"30 0")})
        self.assertTrue(g.done)
        self.assertEqual(g.cars[0]["finish"],winner)
        self.assertEqual(g.cars[1]["reason"],"race_time_limit")
