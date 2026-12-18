"""Grip-19 contracts and archived physics controls."""
import unittest

from game import Game, IDS
from grand_prix import GrandPrix
from surface import SurfaceRace
from tyres import Tyres
from workshop import PRESETS


class StrategyPhysicsTests(unittest.TestCase):
    def test_nomination(self):
        for track in (*IDS, "baku"):
            race = SurfaceRace(1,0,track=track,mode="short",weather="dry")
            top = race.header()["dry_softest"]
            if track=="abudhabi":
                self.assertEqual(top,5)
            self.assertEqual(race.observe(0)["dry_softest"],top)
            tyres = [race.make_tyre(k) for k in (1,2,3)]
            self.assertEqual([t.compound for t in tyres],[top,top-1,top-2])
            self.assertEqual(race.rubber[0].km,tyres[1].km)
            for a,b in zip(tyres,tyres[1:]):
                self.assertGreater(a.peak,b.peak)
                self.assertLess(a.km,b.km)
        wet = SurfaceRace(1,0,mode="short",weather="lasting")
        self.assertEqual([wet.make_tyre(i).name for i in (5,6)],["INTER","WET"])
        self.assertEqual(wet.stock[0][-2:],[2,2])

    def test_continuous_wear(self):
        tyre = Tyres(2,range_top=4)
        grip = []
        for life in (1.,.4,.2,.000001,0.):
            tyre.life = [life]*4
            tyre.refresh()
            grip.append(tyre.grip[0])
        self.assertEqual(grip,sorted(grip,reverse=True))
        self.assertAlmostEqual(grip[-1],grip[-2],places=5)
        self.assertLess(grip[-1],.8*grip[0])
        old = GrandPrix(1,0,physics="grip-18")
        self.assertNotIn("dry_softest",old.header())
        old.rubber[0].life = [0.]*4
        old.rubber[0].refresh()
        self.assertEqual(old.rubber[0].grip,[.3]*4)

    def test_power_and_wake(self):
        def sample(speed,charge,gap,physics="grip-19"):
            g = Game(2,0,[PRESETS[0]]*2,physics=physics)
            g.cars[0].update(s=100.+gap,left=0.,v=speed)
            c = g.cars[1]
            c.update(s=100.,left=0.,v=speed,energy_kj=charge)
            frame = g.step({i:dict(v=96.,left=0.,boost=1) for i in (0,1)})
            self.assertAlmostEqual(charge-c["energy_kj"],.1*(c["deployment_kw"]-c["regen_kw"]))
            return frame["telemetry"][1]["motor_kw"],c["temperature"]
        self.assertLess(sample(54.,50.,130)[0],sample(54.,800.,130)[0])
        self.assertLess(sample(84.,800.,130)[0],sample(84.,800.,130,"grip-18")[0])
        self.assertGreater(sample(84.,800.,12)[0],sample(84.,800.,130)[0])
        self.assertGreater(sample(54.,800.,12)[1],sample(54.,800.,130)[1])

    def test_design_tradeoff(self):
        new = Game(1,0,[PRESETS[0]]).machines[0]
        old = Game(1,0,[PRESETS[0]],physics="grip-18").machines[0]
        self.assertEqual(new.cost,old.cost)
        self.assertGreater(new.drag,old.drag)

    def test_legacy_replay_and_version_marker(self):
        from verify import verify
        for version,rule in (("grip-18","constructor-6"),("grip-19","constructor-7")):
            g = Game(1,0,PRESETS[:1],physics=version)
            self.assertEqual(g.rules,rule)
            doc = dict(header=g.header(),names=["driver"],frames=[g.frame()])
            while not g.done:
                doc["frames"].append(g.step({0:g.decode(0,"96 0 1")}))
            doc["result"] = g.result()
            self.assertEqual(verify(doc),g.turn)
            doc["header"]["dry_softest"] = 99
            with self.assertRaises(ValueError):
                verify(doc)

    def test_previous_ladder(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import ladder
        with TemporaryDirectory() as tmp:
            args = ["ladder.py","board","--db",str(Path(tmp)/"race.db"),"--samples","0"]
            for options,key in (([], "constructor-gp-11-short12"),(["--grip18"],"constructor-gp-10-short12"),
                                (["--grip18","--classic"],"constructor-6")):
                with patch("sys.argv",args+options):
                    self.assertTrue(ladder.main()["rules"].startswith(key))
