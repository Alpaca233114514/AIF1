"""First-impact decisions and replay compatibility."""
import copy
import unittest
from arena.recording import Recorder
from duels import Approach, assess_impact
from test_defense import race
from verify import verify
from discipline import incidents


def assess(rows, reason="contact", **kwargs):
    options = dict(width=1.93,length=5.394,shift=(.964,.473),normal=10.66,
                   curve=.02475,traffic=False,blocked=False,clear=False)
    options.update(kwargs)
    return assess_impact(reason,rows,**options)[0]


def queue(v):
    return [Approach(6+1.2*k,-.2,v+12,v,0,.2,0,0,.8,False) for k in reversed(range(10))]


class Impacts(unittest.TestCase):
    def test_convergence_and_cut_in(self):
        rows = queue(30)[:6]
        for gap,rear,lead,x,y in [(8.59,41.66,30.2,-.07,2.41),(7.74,39.43,27.96,1.42,3.14),
                                 (6.89,37.32,26.49,2.68,3.79),(6.07,35.16,24.93,3.77,4.37)]:
            rows.append(Approach(gap,x-y,rear,lead,x,y,.5,.6,0,False))
        self.assertEqual(assess(rows),"rear_end")
        mirrored = [p._replace(offset=-p.offset,rear_x=-p.rear_x,lead_x=-p.lead_x) for p in rows]
        self.assertEqual(assess(mirrored,shift=(-.964,-.473),curve=-.025),"rear_end")
        for guard in (dict(traffic=True),dict(blocked=True),dict(curve=0),dict(normal=4),
                      dict(shift=(.1,-.5)),dict(shift=(.2,.4))):
            self.assertEqual(assess(rows,**guard),"contact")
        for field in (dict(brake=.9),dict(lead_brake=.85),dict(disturbed=True),dict(lead_x=6)):
            self.assertEqual(assess(rows[:-2]+[rows[-2]._replace(**field),rows[-1]]),"contact")
        for other in ("brake_check","late_chop"):
            self.assertEqual(assess(rows,other),other)

    def test_queue_and_unbraked(self):
        for v in (0.,4.9952,4.99999,5.,5.001,6.):
            rows = queue(v)
            prior = "rear_end" if v>=5 else "contact"
            check = lambda seq,**kw: assess(seq,prior,shift=(.04,.02),**kw)
            self.assertEqual(check(rows),"rear_end")
            self.assertEqual(check(rows,traffic=True),"contact")
            self.assertEqual(check(rows,blocked=True),"contact")
            self.assertEqual(check([p._replace(brake=.6,throttle=0) for p in rows]),"contact")
            self.assertEqual(check([p._replace(gap=6+.4*k) for k,p in enumerate(reversed(rows))]),"contact")
            self.assertEqual(check(rows[1:]),"contact")

    def test_high_closing_speed_and_late_brake(self):
        for closing in (20,40,80):
            rows = [p._replace(rear=5+closing,gap=6+k*.1*closing)
                    for k,p in zip(reversed(range(60)),queue(5)*6)]
            check = lambda seq: assess(seq,shift=(.04,.02))
            self.assertEqual(check(rows[-10:]),"contact")
            self.assertEqual(check(rows),"rear_end")
            rows[-1] = rows[-1]._replace(brake=1,throttle=0)
            self.assertEqual(check(rows),"rear_end")
            rows[-8] = rows[-8]._replace(disturbed=True)
            self.assertEqual(check(rows),"contact")

    def test_sustained_braking_requires_clear_straight(self):
        rows = [p._replace(lead_brake=.7,lead=40-1.8*k,rear=51-1.8*k) for k,p in enumerate(queue(40))]
        self.assertEqual(assess(rows,"rear_end",clear=True),"brake_check")
        self.assertEqual(assess(rows,"rear_end"),"rear_end")
        self.assertEqual(assess(rows,clear=True,traffic=True),"contact")
        self.assertEqual(assess(rows,clear=True,blocked=True),"contact")

    def test_audit_never_scores(self):
        self.assertFalse(incidents(dict(reviews=[dict(turn=1,seat=0,reason="impact_review",
                                                        decision="reviewed",other=1)]),0))

    def test_archive(self):
        for current in (False,True):
            g = race(1,impact_review=current)
            rec = Recorder(g,["A"],actions_only=True)
            g.sample_stride = rec.stride
            while not g.done:
                f = g.step({0:g.decode(0,"D 0 0 0 0")})
                rec.append(f,g.turn,g.done)
            rec.doc["result"] = g.result()
            self.assertEqual(verify(rec.doc),g.turn)
            self.assertEqual("impact_review" in rec.doc["header"],current)
            for invalid in (0,True,1.,"1",3,None):
                bad = copy.deepcopy(rec.doc)
                bad["header"]["impact_review"] = invalid
                with self.assertRaises(ValueError):
                    verify(bad)
            rec.doc["header"]["impact_review"] = 1
            del rec.doc["header"]["braking_review"]
            with self.assertRaises(ValueError):
                verify(rec.doc)
