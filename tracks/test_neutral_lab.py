import unittest
from neutral_lab import PitCall, EventRace, car, solo


class Neutral(unittest.TestCase):
    def test_live_call(self):
        g = EventRace("monza",[car("stock")],False,event=0)
        obs = g.observe(0)
        b = PitCall(obs,"normal","flex",106)
        c = obs["car"]
        self.assertEqual(b.strategy(obs),2)
        obs["turn"] = 2800
        c.update(lap=3,lane="TRACK",stops=0)
        c["pit"]["entry_distance"] = 850
        self.assertEqual(b.strategy(obs),0)
        obs["control"]["flag"]="VSC_ENDING"
        self.assertEqual(b.strategy(obs),0)
        obs["control"]["flag"]="VSC"
        c["pit"]["entry_distance"] = 200
        self.assertEqual(b.strategy(obs),0)
        c["pit"]["entry_distance"] = 850
        self.assertEqual(b.strategy(obs),3)
        self.assertEqual(b.call,(2800,3))
        c.update(lap=4,stops=1)
        self.assertEqual(b.strategy(obs),0)
        c.update(lap=7)
        self.assertEqual(b.strategy(obs),3)
        self.assertEqual(b.call,(2800,3))

    def test_optional_late_service(self):
        g = EventRace("monza",[car("stock")],False,event=0)
        obs = g.observe(0)
        b = PitCall(obs,"normal","rescue",106)
        obs.update(turn=8000)
        c = obs["car"]
        c.update(lap=8,lane="TRACK",stops=1)
        c["pit"]["entry_distance"] = 800
        self.assertEqual(b.strategy(obs),0)
        obs["control"]["flag"] = "VSC"
        self.assertEqual(b.strategy(obs),2)
        self.assertEqual(b.call,(8000,8))
        c.update(stops=2)
        self.assertEqual(b.strategy(obs),0)

    def test_identical_without_event(self):
        base,flex = [solo(("monza",0,p)) for p in ("base","flex")]
        self.assertIsNone(flex["trigger"])
        self.assertIsNone(flex["start"])
        self.assertEqual(flex["calls"],[None])
        self.assertEqual(base["cars"][0]["laps"],flex["cars"][0]["laps"])

    def test_timing(self):
        r = solo(("barcelona",2.70,"flex"))
        self.assertEqual(r["start"],r["trigger"]+1)
        self.assertEqual(r["end"]-r["start"],650)
        turn,lap = r["calls"][0]
        self.assertLessEqual(r["start"],turn)
        self.assertLess(turn,r["end"]-100)
        self.assertEqual(r["cars"][0]["stop_laps"],[lap,lap+4])
        self.assertEqual(r["cars"][0]["completed"],12)


if __name__=="__main__":
    unittest.main()
