import unittest
from arena.recording import Recorder
from direct import DirectRace, RECHARGE
from surface import SurfaceRace, LEGACY
from verify import verify
from direct_lab import inputs
from drivers.free import Driver
from workshop import PRESETS


class SportTests(unittest.TestCase):
    def test_legacy_weather_requires_countback(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import ladder
        with TemporaryDirectory() as tmp:
            db = str(Path(tmp)/"season.db")
            for action in ("board","history","audit"):
                args = ["ladder.py",action,"--db",db,"--legacy-surface","--legacy-timing"]
                with self.subTest(action=action), patch("sys.argv",args):
                    with self.assertRaisesRegex(ValueError,"--legacy-surface"):
                        ladder.main()
            args = ["ladder.py","board","--db",db,"--samples","0","--legacy-surface"]
            with patch("sys.argv",args):
                self.assertTrue(ladder.main()["rules"].endswith("-"+LEGACY))
            with patch("sys.argv",args+["--energy"]):
                self.assertTrue(ladder.main()["rules"].endswith("-"+LEGACY+"-"+ladder.ENERGY))

    def test_rain_classification(self):
        for wet,old,kind,ok in ((True,False,5,True),(True,False,6,True),(True,False,3,False),
                                (False,False,6,False),(True,True,6,False)):
            opts = dict(surface_version=LEGACY) if old else {}
            g = SurfaceRace(1,0,track="shanghai",mode="short",weather="lasting" if wet else "dry",**opts)
            g.turn = 500
            g.fit(0,kind)
            c = g.cars[0]
            c.update(s=g.length*12-1,completed=11,lap=12,splits=[10.,30.],passed=len(g.checkpoints),
                     v=35.,left=0.,used=[c["compound"]])
            g.step({0:g.decode(0,"D 0 0 0 0")})
            self.assertEqual(c["completed"],12)
            self.assertEqual(c["flag"]!="BLACK",ok)
            self.assertEqual(g.winner is not None,ok)
            if not ok:
                self.assertEqual(c["reason"],"tyre_rule")

    def test_nomination_replay(self):
        from nomination import NominationRace
        for physics,medium_km in (("grip-17",151.5),("grip-18",154.5)):
            with self.subTest(physics=physics):
                g = NominationRace(1,0,mode="short",track="miami",weather="dry",physics=physics)
                self.assertEqual(g.make_tyre(2).km,medium_km)
                self.assertEqual(g.make_tyre(3).km,232.5)
                g.sample_stride = 0
                rec = Recorder(g,["test"],actions_only=True)
                while not g.done:
                    frame = g.step({0:g.decode(0,"D -1 0 0 1")} if g.driver_active(0) else {})
                    rec.append(frame,g.turn,g.done)
                rec.doc["result"] = g.result()
                self.assertEqual(verify(rec.doc),g.turn)

    def test_setup_and_recharge_audit(self):
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from ladder import Ladder, audit, audit_grid
        from workshop import request
        from game import ROOT
        import gzip
        import json
        with TemporaryDirectory() as tmp,closing(Ladder(Path(tmp)/"season.db",shared=True,physics="grip-19")) as league:
            for t in ("A","B"):
                request(t,"build",PRESETS[0],db=league.path)
                league.register(t,ROOT/"drivers/free.py")
            league.recharge = True
            e = league.run(1)["events"][0]
            self.assertEqual(audit([e])["replays"],2)
            def read(path):
                with gzip.open(path,"rt",encoding="utf8") as f:
                    return json.load(f)
            race = read(e["file"])
            self.assertEqual(race["header"]["lap_recharge_kj"],RECHARGE)
            q = read(e["qualifying"]["sessions"][0]["file"])
            self.assertEqual(q["header"]["physics"],"grip-19")
            q["header"]["physics"] = "grip-17"
            with self.assertRaisesRegex(ValueError,"排位阵容"):
                audit_grid(e,race,lambda path:q)
            q["header"]["physics"] = "grip-19"
            q["header"]["qualifying"].pop("tie_break")
            with self.assertRaisesRegex(ValueError,"countback qualifying"):
                audit_grid(e,race,lambda path:q)
            race["header"]["designs"][0]["front_wing"]["angle"] += 1
            with self.assertRaises(ValueError):
                audit_grid(e,race,read)
            league.recharge = False
            self.assertFalse(league.events())

    def test_recharge(self):
        with self.assertRaises(ValueError):
            DirectRace(1,0,mode="short",allowance=[800],recharge=True)
        g = DirectRace(1,0,PRESETS[:1],mode="short",track="monza",recharge=True)
        g.sample_stride = 0
        b = Driver(g.observe(0))
        rec = Recorder(g,["test"],actions_only=True)
        draw = [0.]*12
        while not g.done:
            c = g.cars[0]
            lap = c["completed"]
            frame = g.step({0:inputs(g,0,b,g.observe(0))} if g.driver_active(0) else {})
            rec.append(frame,g.turn,g.done)
            if lap<12:
                draw[lap] += g.cars[0]["regen_kw"]*.1
                if lap<11 and g.cars[0]["completed"]!=lap:
                    self.assertEqual(g.cars[0]["recharge_left_kj"],RECHARGE)
        self.assertTrue(all(x<=RECHARGE+1e-6 for x in draw))
        self.assertGreater(max(draw),RECHARGE-.01)
        rec.doc["result"] = g.result()
        self.assertEqual(verify(rec.doc),g.turn)
        rec.doc["header"]["lap_recharge_kj"] += 1
        with self.assertRaises(ValueError):
            verify(rec.doc)

    def test_old_weather_replay(self):
        g = SurfaceRace(1,0,track="miami",mode="short",weather="lasting",surface_version=LEGACY)
        g.sample_stride = 0
        rec = Recorder(g,["test"],actions_only=True)
        while not g.done:
            frame = g.step({0:g.decode(0,"D -1 0 0 6")} if g.driver_active(0) else {})
            rec.append(frame,g.turn,g.done)
        rec.doc["result"] = g.result()
        self.assertEqual(verify(rec.doc),g.turn)
