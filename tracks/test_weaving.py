import unittest

from direct import DirectRace
from direct_lab import inputs
from drivers.free import Driver
from grand_prix import GrandPrix
from qualifying import Qualifying
from weaving import Pursuit


class MirrorDriver(Driver):
    def traffic(self,obs,k,speed,aim):
        if obs["seat"]==0:
            return 45.,obs["cars"][1]["left"]
        return self.target,3. if obs["turn"]//25%2==0 else -3.


class WeavingTests(unittest.TestCase):
    def race(self,kind=GrandPrix,n=2,**opts):
        g = kind(n,0,track="monza",mode="short",**opts)
        g.cars[0].update(s=100.,v=45.,left=0.)
        g.cars[1].update(s=80.,v=46.,left=0.)
        return g

    def drive(self,g,style="mirror",end=95):
        a,b = g.cars[:2]
        while g.turn<end:
            t = g.turn
            target = 3. if t//20%2==0 else -3.
            lead = dict(mirror=b["left"],hold=0.,early=target,
                        defend=3. if t<22 else 0.,return_once=b["left"] if t<40 else 0.,
                        small=b["left"])[style]
            orders = {0:dict(v=45.,left=lead),1:dict(v=46.,left=target if style!="small" else .6*target/3)}
            if len(g.cars)>2:
                orders[2] = dict(v=45.,left=0.)
            g.step(orders)

    def test_reproduce_then_charge_once(self):
        for legacy in (True,False):
            g = self.race(legacy_weaving=legacy)
            self.drive(g)
            self.assertEqual("weaving_review" in g.header(),not legacy)
            self.assertEqual([(r["seat"],r["reason"],r["seconds"]) for r in g.control.penalties],
                             [] if legacy else [(0,"weaving",5)])
            if not legacy:
                r, = g.control.reviews
                self.assertEqual((r["other"],len(r["covers"])),(1,3))
                self.assertEqual(r["turn"],r["covers"][-1])
                self.assertEqual(g.cars[0]["penalty_s"],5)

    def test_direct_speed_advantages(self):
        for fraction in (.005,.01,.02,.03):
            with self.subTest(fraction=fraction):
                turns = []
                for legacy,reason in ((True,"weaving"),(False,"second_block")):
                    g = self.race(DirectRace,review_version=1 if legacy else None)
                    speed = 45*(1+fraction)
                    g.cars[1]["v"] = speed
                    bots = [MirrorDriver(g.observe(i)) for i in range(2)]
                    bots[1].target = speed
                    for _ in range(80):
                        g.step({i:inputs(g,i,b,g.observe(i)) for i,b in enumerate(bots)})
                        self.assertFalse(g.control.touching)
                    penalty, = g.control.penalties
                    self.assertEqual((penalty["seat"],penalty["reason"],penalty["seconds"]),(0,reason,5))
                    turns.append(penalty["turn"])
                self.assertLess(turns[1],turns[0])

    def test_mixed_field(self):
        for case in ("legacy","mirror","return","switch","crowded","behind"):
            with self.subTest(case=case):
                g = GrandPrix(22,0,track="monza",mode="short",legacy_weaving=case=="legacy")
                for i,c in enumerate(g.cars):
                    c.update(s=120.-20*i,v=45.,left=0.)
                g.cars[0]["s"] = 116. if case=="crowded" else 166.
                g.cars[2]["v"] = 46.
                if case=="behind":
                    g.cars[3].update(s=73.,v=46.,left=-3.)
                for t in range(77):
                    if case=="switch" and t==40:
                        # 交换追击者身份，隔离对手变更。 Change only the identity of the pursuer.
                        g.cars[2],g.cars[3] = g.cars[3],g.cars[2]
                    j = 3 if t>=40 and case=="switch" else 2
                    orders = {i:dict(v=45.,left=0.) for i in range(22)}
                    if case!="return" or t<20:
                        orders[1]["left"] = g.cars[j]["left"]
                    orders[j] = dict(v=46.,left=3. if t//20%2==0 else -3.)
                    if case=="behind":
                        orders[3] = dict(v=46.,left=-3.)
                    g.step(orders)
                self.assertEqual([(p["seat"],p["reason"]) for p in g.control.penalties],
                                 [(1,"weaving")] if case=="mirror" else [])
                if case=="mirror":
                    self.assertEqual(g.control.reviews[0]["other"],2)

    def test_legal_and_synchronised_lines(self):
        for style in ("hold","defend","early","return_once","small"):
            with self.subTest(style=style):
                g = self.race()
                self.drive(g,style)
                self.assertFalse(g.control.penalties)

    def test_lapped_or_constrained(self):
        for case in ("lapping","traffic","corner","damaged"):
            with self.subTest(case=case):
                g = self.race(n=3 if case=="traffic" else 2)
                if case=="lapping":
                    g.cars[1].update(s=g.length+80.,completed=1,lap=2)
                if case=="traffic":
                    g.cars[2].update(s=116.,v=45.,left=0.)
                if case=="corner":
                    g.straights = [False]*len(g.rows)
                if case=="damaged":
                    g.cars[0]["aero_damage"] = .1
                self.drive(g)
                self.assertFalse(any(p["reason"]=="weaving" for p in g.control.penalties))

    def test_interruptions_clear_partial_evidence(self):
        for case in ("yellow","vsc","contact","pit","ghost","brake","give_back","new_rival"):
            with self.subTest(case=case):
                g = self.race()
                self.drive(g,end=40)
                rc = g.control
                self.assertEqual(len(rc.weaving.pairs[0,1].covers),2)
                traces = [dict(reasons=set()) for _ in g.cars]
                if case=="yellow": rc.zones[0]={}
                if case=="vsc": rc.vsc=True
                if case=="contact": traces[1]["reasons"].add("contact")
                if case=="pit": g.pits[0]["phase"]="APPROACH"
                if case=="ghost": g.cars[1]["ghost"]=True
                if case=="brake": g.cars[0]["ax"]=-5.
                if case=="give_back": rc.duels.pending[0,1]={}
                if case=="new_rival": g.cars.reverse()
                rc.weaving.review(rc,traces)
                self.assertNotIn((0,1),rc.weaving.pairs)

    def test_expiry_and_attacker_return(self):
        for interval,move in ((45,2.),(15,0.)):
            duel = Pursuit()
            for n in range(3):
                side = (-1)**n
                for k,(x,y) in enumerate(((0,0),(0,2),(move,move),(0,0))):
                    self.assertFalse(duel.step(n*interval+k,side*x,side*y))

    def test_scope(self):
        for g in (self.race(legacy_blue=True),self.race(physics="grip-18"),
                  self.race(penalties=False),Qualifying(2,0,track="monza",stage="Q")):
            self.assertNotIn("weaving_review",g.header())
