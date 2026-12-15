import unittest

from game import Game
from grand_prix import GrandPrix
from contacts import Motion
from test_race_control import full


class DuelTests(unittest.TestCase):
    def start(self, gp=False, **opts):
        self.g = GrandPrix(2,0,mode="short",**opts) if gp else Game(2,0,**opts)
        self.rc = self.g.control
        self.a,self.b = self.g.cars
        self.a.update(s=99.,left=2.1,v=30.)
        self.b.update(s=100.,left=0.,v=30.)

    def tick(self,hit=False,mutual=False,harm=False):
        r=self.rc
        self.g.turn+=1
        r.turn=self.g.turn
        r.begin([c.copy() for c in self.g.cars],[0,1])
        traces=[dict(reasons=set()) for _ in range(2)]
        if hit:
            moves=[Motion(32,1.8,4,False,0),Motion(30,.2 if mutual else 0,2,False,0)]
            if r.duels:
                r.duels.predict(0,1,2.,moves,traces)
            self.a["s"]=self.b["s"]+1
            if harm:
                traces[1]["reasons"].add("track_limits")
            r.contact(0,1,100.,"contact")
        r.review(traces)

    def test_real_contact_bot_and_return(self):
        self.start()
        self.a.update(v=43.,lateral_v=-3.)
        f=self.g.step({0:dict(v=45.,left=1.),1:dict(v=30.,left=0.)})
        orders=f["control"]["give_back"]
        self.assertEqual(orders,[dict(seat=0,other=1,deadline=51,ticks_left=50)])
        self.assertEqual(self.g.observe(0)["control"]["give_back"],orders)
        self.a["s"]=self.b["s"]-2
        for _ in range(3):
            self.tick()
        self.assertEqual(self.rc.reviews[-1]["decision"],"returned")
        self.assertEqual(self.rc.penalties,[])
        self.assertEqual(orders[0]["ticks_left"],50)

    def test_timeout_once(self):
        self.start(True)
        self.tick(True)
        for _ in range(49):
            self.tick()
        self.assertEqual(self.rc.state()["give_back"][0]["ticks_left"],1)
        self.assertFalse(self.rc.penalties)
        self.tick()
        self.tick()
        self.assertEqual(self.a["penalty_s"],10)
        self.assertEqual(len(self.g.stewards.pending(0)),1)
        self.assertEqual(self.rc.penalties[0]["reason"],"no_return")

    def test_mutual_disabled_and_legacy(self):
        for opts in ({},{"penalties":False},{"physics":"grip-16"}):
            self.start(**opts)
            self.tick(True,mutual=not opts)
            self.assertEqual(self.rc.reviews[-1]["decision"],"racing_incident")
            self.assertFalse(self.rc.state().get("give_back"))

    def test_early_finish_and_pit(self):
        for target,action,cost in [(0,dict(finish=1.),10),(0,dict(lane="IN"),10),
                                   (1,dict(lane="IN"),0),(1,dict(finish=1.),0)]:
            self.start(True)
            self.tick(True)
            self.g.cars[target].update(action)
            self.tick()
            self.assertEqual(self.a["penalty_s"],cost)
            self.assertFalse(self.rc.state()["give_back"])

    def test_harm_and_escalation(self):
        self.start(True)
        for level in [10,"DRIVE_THROUGH","STOP_AND_GO","BLACK"]:
            self.tick(True,harm=True)
            self.assertEqual(self.rc.reviews[-1]["level"],level)
            for _ in range(10):
                self.tick()
        self.assertEqual(self.a["flag"],"BLACK")
        self.assertEqual([t["type"] for t in self.g.stewards.pending(0)],["TIME","DRIVE_THROUGH","STOP_AND_GO"])

    def test_full_throttle_repeat(self):
        self.start()
        for _ in range(2):
            self.a.update(s=200.,left=0.,v=30.)
            self.b.update(s=189.,left=0.,v=46.)
            for _ in range(6):
                self.g.step(full(self.g))
        self.assertEqual([p["seconds"] for p in self.rc.penalties],[10,30])
        self.assertEqual(self.rc.reviews[-1]["intent"],"suspected")
