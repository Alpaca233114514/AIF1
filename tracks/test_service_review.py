import unittest
from arena.recording import Recorder
from test_defense import race
from verify import verify
from pit_control import STOP


class ServiceReview(unittest.TestCase):
    def test_actions_and_archive(self):
        for enabled in (0,1,2):
            g = race(1,service_review=enabled)
            rec = Recorder(g,["A"],actions_only=True)
            g.sample_stride = rec.stride
            for cmd in ("R 0 0 0 1 2","D 0 0 0 4 1","D 0 0 0 1 128","D 0 0 0 2 -1",
                        "D 0 0 0 0 1","D 0 0 0 1 1.0"):
                with self.assertRaises(ValueError):
                    g.decode(0,cmd)
            if not enabled:
                with self.assertRaises(ValueError):
                    g.decode(0,"D 0 0 0 1 2")
            while not g.done:
                line = "E 0 0 0 1 127" if enabled and g.turn==1 else "D 0 0 0 0"
                rec.append(g.step({0:g.decode(0,line)}),g.turn,g.done)
            rec.doc["result"] = g.result()
            self.assertEqual(verify(rec.doc),g.turn)
            self.assertEqual(rec.doc["header"].get("service_review",0),enabled)
            rec.doc["header"]["service_review"] = True
            with self.assertRaises(ValueError):
                verify(rec.doc)

    def test_request_and_cancel(self):
        g = race()
        for line,expected in [("D 0 0 0 1",0),("D 0 0 0 2 66",66),("D 0 0 0 0",66),
                              ("D 0 0 0 3",0),("E 0 0 0 2 7",7),("D 0 0 0 4",0)]:
            g.step({0:g.decode(0,line)})
            self.assertEqual(g.observe(0)["car"]["pit"]["repair"],expected)

    def test_reentry(self):
        g = race()
        c,r = g.cars[0],g.control
        r.active = [0]
        c.update(v=1.,left=-15.)
        for t in range(12):
            r.turn = t
            r.previous = [dict(c)]
            outside = t in (0,5,11)
            c["left"] = -15. if outside else 0.
            self.assertEqual(r.check_limits(0,c,dict(reasons={"track_limits"} if outside else set())),
                             t in (0,11))

    def test_legacy_tariff(self):
        g = race(service_review=1)
        g.engine.grid.bodies[0].damage[:] = [.7]*6
        g.cars[0]["aero_damage"] = .1
        g.pits[0].update(request=2,repair=127,purpose="NORMAL")
        g.stewards.box(0)
        self.assertEqual(g.pits[0]["wait"],25+390)

    def test_service(self):
        for mask,extra in [(0,0),(1,10),(2,20),(4,30),(64,40),(127,190)]:
            g = race()
            c,p,s = g.cars[0],g.pits[0],g.stewards
            grid = g.engine.grid
            damage = grid.bodies[0].damage
            damage[:] = [1.,.92,.1,.2,.3,.4]
            grid.fragments[0][0] = {}
            c.update(aero_damage=.3,lane="SERVICE")
            before = list(damage)
            ticket = s.issue(0,"track_limits",5)
            p.update(request=2,repair=mask,purpose="NORMAL")
            s.box(0)
            self.assertEqual(p["wait"],25+extra)
            for _ in range(50):
                s.service(0)
            self.assertEqual(ticket["status"],"SERVED")
            self.assertEqual(c["penalty_s"],0)
            self.assertEqual(p["wait"],25+extra)
            for _ in range(24+extra):
                s.service(0)
            self.assertEqual(before,list(damage))
            s.service(0)
            self.assertEqual(list(damage),[0 if mask & (1<<k) else v for k,v in enumerate(before)])
            self.assertEqual(c["aero_damage"],0 if mask & 64 else .3)
            self.assertEqual(0 in grid.fragments[0],not mask & 1)
            self.assertEqual(c["stops"],1)

    def test_stop_and_go_and_intact(self):
        g = race()
        p,s = g.pits[0],g.stewards
        p.update(request=1,repair=127,purpose="NORMAL")
        s.box(0)
        self.assertEqual(p["wait"],25)
        damage = g.engine.grid.bodies[0].damage
        damage[1] = 1.
        p.update(purpose=STOP)
        s.box(0)
        for _ in range(100):
            s.service(0)
        self.assertEqual(damage[1],1.)
        self.assertEqual(g.cars[0]["stops"],0)

    def test_recovery(self):
        for mode in ("slow","fast","pass","wall","park","outward","legacy","forced","distance"):
            g = race(service_review=mode!="legacy")
            r,c = g.control,g.cars[0]
            c.update(v=1.,s=100.,left=-16.)
            g.cars[1]["s"]=110.
            r.active = [0,1]
            hits = []
            for t in range(101):
                r.turn = t
                r.previous = [dict(x) for x in g.cars]
                reasons = {"track_limits"}
                if mode=="forced" and t==0:
                    reasons.add("contact")
                if t==12:
                    if mode=="pass":
                        g.cars[1]["s"]=99.
                    if mode=="wall":
                        reasons.add("wall")
                c["v"] = 3. if mode=="fast" and t==12 else 1.
                c["left"] += 0 if mode=="park" else -.1 if mode=="outward" else .04
                c["s"] += .15 if mode=="distance" else .05
                if r.check_limits(0,c,dict(reasons=reasons)):
                    hits.append(t)
            expected = {"slow":[0,100],"forced":[10],"fast":[0,20,100],
                        "wall":[0,20,100],"pass":[0,20,100]}
            self.assertEqual(hits,expected.get(mode,[0,20,40,60,80,100]),mode)
