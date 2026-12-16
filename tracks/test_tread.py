import unittest
from arena.recording import Recorder
from surface_lab import TreadRace
from surface import SurfaceRace
from direct_lab import inputs
from wet_probe import Pilot
from workshop import PRESETS
from verify import verify


class DrainageTests(unittest.TestCase):
    def game(self,cls,weather):
        return cls(1,0,[PRESETS[0]],track="miami",mode="short",weather=weather)

    def test_same_new_grip_and_dry_wear(self):
        for weather in ("dry","lasting"):
            a,b = (self.game(cls,weather) for cls in (SurfaceRace,TreadRace))
            for k in (1,2,3,5,6):
                x,y = a.make_tyre(k),b.make_tyre(k)
                self.assertEqual(x.state(),y.state())
                for t in (x,y):
                    t.life = [.3,.7,1.,0.]
                    t.refresh()
                if k in (5,6) and weather=="lasting":
                    self.assertLess(y.grip[0],x.grip[0])
                    self.assertEqual(y.grip[2:],x.grip[2:])
                    self.assertGreater(y.grip[1],y.grip[0])
                else:
                    self.assertEqual(x.state(),y.state())

    def test_full_rain_replay(self):
        g = self.game(TreadRace,"lasting")
        g.sample_stride = 0
        b = Pilot(g.observe(0),"normal","wwi",98)
        rec = Recorder(g,["wet"],actions_only=True)
        while not g.done:
            obs = g.observe(0)
            self.assertEqual(obs["surface"],dict(raining=True,water=1.))
            frame = g.step({0:inputs(g,0,b,obs)} if g.driver_active(0) else {})
            rec.append(frame,g.turn,g.done)
        rec.doc["result"] = g.result()
        self.assertEqual([h["compound"] for h in g.history[0]],["WET","WET","INTER"])
        self.assertEqual(g.cars[0]["completed"],12)
        self.assertEqual(verify(rec.doc),g.turn)
        rec.doc["header"].pop("tread")
        with self.assertRaises(ValueError):
            verify(rec.doc)
