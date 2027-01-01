"""Physical and adjudication regressions for second-generation impact review."""
from copy import deepcopy
from types import SimpleNamespace as NS
import unittest

from arena.recording import Recorder
from duels import Approach, following_fault, displaced_follower
from road_space import RacingSpace, Pose
from test_grip20_contacts import race, command
from verify import verify


def approach(sign=1):
    return [Approach(6+1.4*i,sign*offset,44,30,sign*offset,0,.4,.5,0,False)
            for i,offset in zip(range(9,-1,-1),[2.3,2,1.8,1.5,1.1,.5,-.1,-.3,-.3,-.03])]


class ImpactV2(unittest.TestCase):
    def test_following(self):
        for side in (-1,1):
            rows = approach(side)
            def decide(h,normal=14,shift=(.6,.1)):
                return following_fault(h,1.9,5.394,tuple(side*x for x in shift),normal)
            self.assertTrue(decide(rows))
            self.assertFalse(decide(rows,normal=6.9))
            self.assertFalse(decide(rows,shift=(1.2,-.3)))
            self.assertFalse(decide(rows[-5:]))
            for opts in (dict(lead=4), dict(brake=.85), dict(lead_brake=.81),
                         dict(disturbed=True),dict(rear=36),dict(offset=1.8),dict(gap=5)):
                self.assertFalse(decide(rows[:-3]+[rows[-3]._replace(**opts)]+rows[-2:]))
            cut = [p._replace(offset=x*side,rear_x=0,lead_x=-x*side)
                   for p,x in zip(rows[-4:],[2.2,1.7,1.2,.6])]
            self.assertTrue(displaced_follower(cut,1.9))
            self.assertFalse(displaced_follower(rows,1.9))
            self.assertFalse(decide(rows[:-4]+cut))

    def test_corner_release_requires_clean_recovery(self):
        def verdict(v,slot,sliding=False):
            space = RacingSpace([dict(length=5.4,width=1.9)]*3,corner_review=True)
            space.entries = [100.]
            space.bends = {100.:(130.,160.,-1)}
            rows = []
            for n in range(7):
                x = max(0,n-3)*.2
                p = Pose(110+n,x,2.6,.96,111+n,5)
                q = Pose(111+n,2.7,2.6,.96,112+n,5)
                nearby = {0:(p.s,p.x,0),1:(q.s,q.x,0),2:(p.s,-2. if n==slot else -5.,0)}
                slip = n>=4 or (sliding and n==slot+1)
                rows.append({1:q} if slip else {0:p,1:q})
                space.corner_history.append(({0:p} if slip else {},nearby))
            rc=NS(game=NS(length=1000.,impact_review=v,blue_pairs=None),
                  previous=[dict(s=116,left=.6),dict(s=117,left=2.7)],duels=NS(pending={}))
            return space.corner_cut(rc,rows,(0,1),lambda i:(.84,2.7)[i])
        self.assertIsNone(verdict(1,0))
        self.assertIsNone(verdict(2,3))
        self.assertIsNone(verdict(2,0,True))
        self.assertEqual(verdict(2,0)[:2],(0,1))

    def test_replay_versions(self):
        for version,cushion in [(0,False),(1,False),(2,False),(2,True)]:
            game = race(impact_review=version,wing_damage=cushion)
            rec = Recorder(game,["A","B"],actions_only=True)
            game.sample_stride = rec.stride
            while not game.done:
                frame = game.step({i:game.decode(i,"D 0 0 0 0") for i in range(2)})
                rec.append(frame,game.turn,game.done)
            rec.doc["result"] = game.result()
            self.assertEqual(rec.doc["header"].get("impact_review",0),version)
            self.assertEqual(bool(rec.doc["header"].get("wing_damage")),cushion)
            self.assertEqual(verify(rec.doc),game.turn)
            for value in (None,1,True,2.0,3,"2"):
                bad=deepcopy(rec.doc)
                bad["header"]["wing_damage"]=value
                with self.assertRaises(ValueError):
                    verify(bad)

    def test_wing_damage_and_impulse(self):
        def run(speed,cushion):
            g = race(wing_damage=cushion)
            a,b = g.cars
            a.update(s=370.,v=40.,left=0.)
            b.update(s=364.5,v=speed,left=0.)
            g.step({0:command(a,40.),1:command(b,speed)})
            grid = g.engine.grid
            self.assertGreater(grid.hits,0)
            return grid.impacts[0].impulse,grid.bodies[1].damage[0],grid.bodies[0].damage[1],g.control.penalties
        old,new = run(49.,False),run(49.,True)
        self.assertEqual(old[0],new[0])
        self.assertTrue(0<new[1]<old[1] and 0<new[2]<old[2])
        self.assertEqual(old[3],new[3])
        self.assertEqual(run(70.,True),run(70.,False))
