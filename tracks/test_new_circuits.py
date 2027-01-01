"""Bahrain GP and the four-lap Nordschleife short event."""
import json
from math import hypot
import unittest

from direct import DirectQ, DirectSprint
from game import Game, RIGID
from grand_prix import GrandPrix
from grip20.weather import WeatherRace
from pit_control import DRIVE, NORMAL, STOP
from pit_probe import trial
from workshop import PRESETS


class CircuitTests(unittest.TestCase):
    def test_schedule_and_lane(self):
        for name, length, turns, laps, limit in (
                ("bahrain",5412,15,12,80), ("nordschleife",20832,73,4,60)):
            with self.subTest(track=name):
                g = WeatherRace(12,0,[PRESETS[0]]*12,track=name,physics=RIGID,mode="short",
                                weather="dry",weather_seed=12,recharge=True)
                self.assertEqual((g.length,len(g.checkpoints)),(length,turns*3))
                self.assertEqual((g.laps,g.header()["laps"],g.max_ticks),(laps,laps,30000))
                self.assertTrue(g.rules.endswith(f"-short{laps}"))
                obs = json.loads(g.encode(0))
                self.assertEqual(obs["total_laps"],laps)
                self.assertEqual(obs.get("optional_stop",False),laps==4)
                self.assertEqual(len(obs["layout"]),length//2)
                self.assertAlmostEqual(g.cap*3.6,limit)
                self.assertEqual(g.tyre_eligible(dict(used=["HARD"],wet_distance=0)),laps==4)
                self.assertTrue(g.tyre_eligible(dict(used=["MEDIUM","HARD"],wet_distance=0)))
                self.assertEqual(len(set(GrandPrix(22,0,track=name,mode="short").boxes)),22)
                self.assertLess(g.checkpoints[-1]["s"],length+g.entry)
                self.assertLess(g.exit,g.checkpoints[0]["s"])
                q = DirectQ(12,0,[PRESETS[0]]*12,track=name,stage="Q")
                self.assertEqual((q.deadline,q.max_ticks),(7200,14700) if laps==4 else (4800,7300))
                self.assertEqual(Game(1,0,track=name).max_ticks,7500 if laps==4 else 3000)

    def test_nordschleife_profile_and_gravity(self):
        rows = Game(1,0,track="nordschleife").rows
        grade = lambda r:r[5]/hypot(r[4],r[6])
        high,low = (fn(rows,key=lambda r:r[2]) for fn in (max,min))
        self.assertAlmostEqual(high[2]-low[2],300,delta=1)
        self.assertTrue(7800<low[0]<8100 and 12900<high[0]<13300)
        down,up = min(rows,key=grade), max(rows,key=grade)
        self.assertTrue(4100<down[0]<4800 and -.115<grade(down)<-.105)
        self.assertTrue(12200<up[0]<13000 and .16<grade(up)<.175)

        def coast(s):
            g = DirectSprint(1,0,[PRESETS[0]],track="nordschleife",physics=RIGID,penalties=False)
            c = g.cars[0]
            c.update(s=s,left=0.,v=30.,passed=sum(cp["s"]<=s for cp in g.checkpoints),
                     splits=[1.] * sum(gate<=s for gate in g.gates))
            for _ in range(10):
                g.step({0:dict(pedal=0.,steer=0.,boost=0,pit=0)})
            self.assertLess(abs(c["left"]),.4)
            return c["v"]
        self.assertGreater(coast(4422)-coast(12604),2.)

    def test_single_compound_finish(self):
        for name, allowed in (("nordschleife",True),("bahrain",False),("spa",False)):
            g = GrandPrix(1,0,track=name,mode="short")
            g.turn = 14000
            c = g.cars[0]
            c.update(s=g.length*g.laps-1,completed=g.laps-1,lap=g.laps,splits=[10.,30.],
                     passed=len(g.checkpoints),v=24.,left=0.,used=["MEDIUM"])
            g.step({0:dict(v=24.,left=0.)})
            self.assertEqual(c["completed"],g.laps)
            self.assertEqual(c["stops"],0)
            self.assertEqual(c["flag"],"CHEQUERED" if allowed else "BLACK")
            self.assertEqual(c["reason"]=="tyre_rule",not allowed)
            self.assertEqual(g.result()["score"][0]>0,allowed)
        self.assertFalse(GrandPrix(1,0,track="nordschleife",mode="gp").optional_stop)

    def test_nordschleife_service_and_sanctions(self):
        for purpose in (NORMAL,DRIVE,STOP):
            out = trial("nordschleife",purpose)
            self.assertEqual((out["phase"],out["walls"],out["stops"]),("RACING",0,int(purpose==NORMAL)))
            if purpose!=NORMAL:
                self.assertEqual(out["status"],["SERVED"])
        self.assertEqual(trial("nordschleife","wrong")["denial"],"WRONG_SIDE")


if __name__=="__main__":
    unittest.main()
