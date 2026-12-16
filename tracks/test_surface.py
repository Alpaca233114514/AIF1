import json
import unittest

from arena.recording import Recorder
from direct import DirectRace
from surface import SurfaceRace, draw
from verify import verify


def race(weather):
    return SurfaceRace(2,0,track="shanghai",mode="short",weather=weather)


class WeatherTests(unittest.TestCase):
    def test_shared_conditions_and_inventory(self):
        for seed,weather in enumerate(("lasting","dry")):
            g = race(weather)
            self.assertEqual(g.header()["surface"],draw(seed))
            expected = dict(raining=seed==0,water=float(seed==0))
            for i in range(2):
                obs = json.loads(g.encode(i))
                self.assertEqual(obs["surface"],expected)
                self.assertEqual(obs["car"]["available_sets"],
                                 dict(SOFT=3,MEDIUM=2,HARD=2,INTER=2,WET=2))
            g.step({i:g.decode(i,f"D 1 0 0 {5+i}") for i in range(2)})
            self.assertEqual([t.state()["compound"] for t in g.rubber],["INTER","WET"])
            self.assertEqual([s[4:] for s in g.stock],[[1,2],[2,1]])
            self.assertEqual(g.frame()["surface"],expected)
            g.fit(0,5)
            for code,requested in [(6,6),(5,6),(4,0)]:
                g.step({0:g.decode(0,f"D 1 0 0 {code}")})
                self.assertEqual(g.pits[0]["request"],requested)

    def test_grip_and_compatibility(self):
        wet,dry = race("lasting"),race("dry")
        old = DirectRace(2,0,track="shanghai",mode="short")
        for kind in (1,2,3):
            self.assertEqual(dry.make_tyre(kind).state(),old.make_tyre(kind).state())
            self.assertLess(wet.make_tyre(kind).drive,wet.make_tyre(5).drive)
        self.assertGreater(wet.make_tyre(6).brake,wet.make_tyre(5).brake)
        self.assertLess(dry.make_tyre(6).drive,dry.make_tyre(5).drive)
        self.assertLess(dry.make_tyre(5).drive,dry.make_tyre(2).drive)
        for g,code in [(old,5),(old,6),(wet,7)]:
            with self.assertRaises(ValueError):
                g.decode(0,f"D 0 0 0 {code}")
        with self.assertRaises(ValueError):
            race("passing")

    def test_replay(self):
        g = race("lasting")
        g.sample_stride = 0
        rec = Recorder(g,["A","B"],actions_only=True)
        while not g.done:
            frame = g.step({i:g.decode(i,f"D -1 0 0 {5+i}") for i in range(2) if g.driver_active(i)})
            rec.append(frame,g.turn,g.done)
        doc = rec.doc
        doc["result"] = g.result()
        self.assertEqual(verify(doc,expand=True),g.turn)
        self.assertTrue(all(f["surface"]==dict(raining=True,water=1.) for f in doc["frames"]))
        doc["frames"][-1]["surface"]["water"] = 0.
        with self.assertRaises(ValueError):
            verify(doc)
