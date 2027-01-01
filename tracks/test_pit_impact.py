import unittest
from test_grip20_contacts import race, command


class PitImpact(unittest.TestCase):
    def approach(self,distance,*,enabled=True,gap=5.5,speed=22.,accelerate=False):
        g = race(pit_impact=enabled)
        s = g.length+g.entry-distance
        for c,x,v in zip(g.cars,(s,s-gap),(speed,35.)):
            c.update(s=x,v=v,passed=len(g.checkpoints),left=-4.8)
        g.pits[0].update(phase="COMMITTED",request=1,line=g.length,guide_s=s-100,guide_start=-4.8)
        for tick in range(6):
            a,b = g.cars
            target = 40. if tick and accelerate else speed-.4
            g.step({0:command(a,target),1:command(b,35.)})
            if g.cars[0]["lane"]=="IN":
                return g
        self.fail("missed entry")

    def test_impact_and_braking(self):
        for d in (1.9,3.,5.,9.):
            clean = self.approach(d,gap=20.)
            self.assertFalse(clean.stewards.tickets[0])
            old = self.approach(d,enabled=False)
            new = self.approach(d)
            self.assertEqual(old.stewards.tickets[0][0]["reason"],"pit_speed")
            self.assertFalse(new.stewards.tickets[0])
            self.assertTrue(new.stewards.tickets[1])
            def measured(g):
                return next(e for e in g.stewards.log if e["event"]=="SPEED")
            self.assertEqual(measured(new)["source"],"CONTACT")
            self.assertEqual(measured(old)["speed"],measured(new)["speed"])

    def test_own_speeding(self):
        for g in (self.approach(1.9,speed=25.),self.approach(3.,accelerate=True)):
            self.assertEqual(g.stewards.tickets[0][0]["reason"],"pit_speed")

    def test_archive(self):
        from arena.recording import Recorder
        from verify import verify
        for enabled in (True,False):
            g = race(pit_impact=enabled)
            rec = Recorder(g,["A","B"],actions_only=True)
            g.sample_stride = rec.stride
            while not g.done:
                rec.append(g.step({i:g.decode(i,"D 0 0 0 0") for i in range(2)}),g.turn,g.done)
            rec.doc["result"] = g.result()
            self.assertEqual("pit_impact" in rec.doc["header"],enabled)
            self.assertEqual(verify(rec.doc),g.turn)
            rec.doc["header"]["pit_impact"] = True
            with self.assertRaises(ValueError):
                verify(rec.doc)

    def test_both_gates(self):
        for source,other in (("DRIVER","CONTACT"),("CONTACT","DRIVER")):
            g = race()
            g.stewards.line_speed[0] = (g.cap+1,source)
            g.stewards.entry_speed(0,g.cap+2,other)
            self.assertEqual(len(g.stewards.tickets[0]),1)
            self.assertEqual(g.stewards.tickets[0][0]["seconds"],5 if source=="DRIVER" else 10)
