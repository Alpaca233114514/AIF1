from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import unittest

from constructor import AERO_TRIAL, BUILD_BUDGET, Machine, FIELDS, normalize
from game import Game, ROOT, IDS
from race import Live
from verify import verify
from workshop import PRESETS, frozen_grid, request, transact, trial


class Rules(unittest.TestCase):
    def test_bounds(self):
        for part, fields in FIELDS.items():
            for key,spec in fields.items():
                d = deepcopy(PRESETS[0])
                for bad in (True, "12", float("nan"), spec[3]+spec[4], spec[2]+spec[4]/2):
                    d[part][key] = bad
                    with self.assertRaises(ValueError):
                        normalize(d)
        for d in [dict(PRESETS[0],grip=100),{},None]:
            with self.assertRaises(ValueError):
                normalize(d)

    def test_physics(self):
        base, low, high = map(Machine,PRESETS)
        self.assertLess(low.drag,high.drag)
        self.assertGreater(high.limit(.01),low.limit(.01))
        self.assertEqual(base.forces(40)[0],4*base.forces(20)[0])
        self.assertLessEqual(base.width,2)
        self.assertGreaterEqual(low.mass,800)
        d = deepcopy(PRESETS[0])
        d["cooling"].update(intake_area=.06,core_depth=.03)
        d["power_unit"]["power_kw"] = 800
        self.assertGreater(trial(d,IDS[0])["reduced"],0)

    def test_carry_and_replay(self):
        d = PRESETS[0]
        q = trial(d,IDS[0],400)
        self.assertGreaterEqual(q["carry"]["energy_kj"],400)
        g = Game(1,0,[d],carry=[q["carry"]])
        self.assertTrue(g.observe(0)["hot_start"])
        self.assertEqual(g.cars[0]["temperature"],q["carry"]["temperature"])
        doc = dict(header=g.header(),names=["x"],frames=[g.frame()])
        while not g.done:
            doc["frames"].append(g.step({0:g.decode(0,"96 0 1")}))
        doc["result"] = g.result()
        self.assertEqual(verify(doc),g.turn)
        doc["header"]["designs"][0]["front_wing"]["angle"]=0
        with self.assertRaises(ValueError):
            verify(doc)

    def test_live(self):
        live=Live([],["P1","P2"],2,0,PRESETS[1:])
        self.assertNotEqual(live.game.by_seat[0],live.game.by_seat[1])
        self.assertEqual(live.reset(1)["header"]["designs"],PRESETS[1:])


class AeroTrial(unittest.TestCase):
    def test_wing_drag(self):
        d = deepcopy(PRESETS[0])
        d["front_wing"].update(width=2, chord=.30)
        for chord in (.34, .45, .48):
            d["rear_wing"].update(width=1, chord=chord)
            base = Machine(d)
            trial = Machine(d, aero_model=AERO_TRIAL)
            self.assertAlmostEqual(trial.drag-base.drag, .54*(chord-.45))
            self.assertEqual((trial.design, trial.cost, trial.forces(60)[1]),
                             (base.design, base.cost, base.forces(60)[1]))

    def test_inlet_steps_and_budget(self):
        d = deepcopy(PRESETS[0])
        for depth, limit in ((.100, .130), (.115, .107), (.120, .100)):
            d["floor"]["channel_depth"] = depth
            d["cooling"]["intake_area"] = limit
            Machine(d, aero_model=AERO_TRIAL)
            d["cooling"]["intake_area"] += .001
            Machine(d)
            with self.assertRaisesRegex(ValueError, "cooling.intake_area"):
                Machine(d, aero_model=AERO_TRIAL)
        for part, fields in FIELDS.items():
            for key, spec in fields.items():
                d[part][key] = spec[3]
        d["cooling"]["intake_area"] = .100
        self.assertGreater(Machine(d).cost, BUILD_BUDGET)
        with self.assertRaisesRegex(ValueError, "预算"):
            Machine(d, aero_model=AERO_TRIAL)

    def test_scope(self):
        for opts in (dict(), dict(designs=PRESETS[:1], physics="grip-16"), dict(designs=PRESETS[:1], legacy=True)):
            with self.assertRaises(ValueError):
                Game(1, 0, aero_model=AERO_TRIAL, **opts)
        base = Game(1, 0, PRESETS[:1])
        for obj in (base.header(), base.observe(0), base.result()["stats"]):
            self.assertNotIn("aero_model", obj)

    def test_replay(self):
        g = Game(1, 0, PRESETS[:1], aero_model=AERO_TRIAL)
        self.assertEqual(g.observe(0)["aero_model"], AERO_TRIAL)
        self.assertEqual(g.machines[0].drag, Machine(PRESETS[0], aero_model=AERO_TRIAL).drag)
        doc = dict(header=g.header(), names=["x"], frames=[g.frame()])
        while not g.done:
            doc["frames"].append(g.step({0:g.decode(0,"96 0 1")}))
        doc["result"] = g.result()
        self.assertEqual(doc["result"]["stats"]["aero_model"], AERO_TRIAL)
        self.assertEqual(verify(doc), g.turn)
        doc["header"]["aero_model"] = "unknown"
        with self.assertRaises(ValueError):
            verify(doc)
        del doc["header"]["aero_model"]
        with self.assertRaises(ValueError):
            verify(doc)


class Ledger(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db=Path(temp.name)/"test.sqlite3"
        self.d=deepcopy(PRESETS[0])

    def act(self,action="preview",**kwargs):
        return request("A",action,self.d,db=self.db,**kwargs)["state"]

    def test_transactions(self):
        with self.assertRaises(ValueError):
            transact("A",[dict(action="test",design=self.d),dict(action="test",design={})],db=self.db)
        self.assertEqual(self.act()["tests"],100)
        with self.assertRaises(ValueError):
            transact("A",[dict(action="weekend",design=self.d)]*51,db=self.db)
        def try_build(i):
            try:
                return self.act("build",revision=0)["revision"]
            except ValueError:
                return None
        with ThreadPoolExecutor(2) as p:
            self.assertCountEqual(p.map(try_build,range(2)),[1,None])
        self.assertEqual(self.act()["budget"],100_000_000-Machine(self.d).cost)

    def test_frozen_grid_uses_selected_ledger(self):
        self.act("build")
        self.act("advance")
        self.act("advance")
        self.assertEqual(frozen_grid(["A"], 1, IDS[0], self.db), [self.d])
        with self.assertRaisesRegex(ValueError, "尚未封存"):
            frozen_grid(["A"], 1, IDS[1], self.db)
        missing = self.db.with_name("missing.db")
        with self.assertRaisesRegex(ValueError, "找不到车队账本"):
            frozen_grid(["A"], 1, IDS[0], missing)
        self.assertFalse(missing.exists())

    def test_technical_upgrade(self):
        first=self.act("build")
        self.d["rear_wing"]["angle"]=29
        tuned=self.act("tune")
        self.assertEqual(first["budget"],tuned["budget"])
        for i in range(3):
            self.d["cooling"]["intake_area"]+=.001
            with self.assertRaises(ValueError):
                self.act("tune")
            self.assertEqual(self.act("build")["upgrades"],2-i)
        self.d["front_wing"]["width"]=1.9
        with self.assertRaises(ValueError):
            self.act("build")

    def test_budget(self):
        for part,fields in FIELDS.items():
            for k,spec in fields.items():
                self.d[part][k]=spec[3]
        with self.assertRaises(ValueError):
            self.act("build")
        self.assertIsNone(self.act()["registered"])

    def test_season(self):
        self.act("build")
        for i,track in enumerate(IDS):
            self.assertEqual(self.act("advance")["tests"],20)
            with self.assertRaises(ValueError):
                self.act("test",track=IDS[i-1])
            self.d["rear_wing"]["angle"]=i+12
            self.act("tune")
            self.assertEqual(self.act("weekend",track=track)["tests"],18)
        state=self.act("advance")
        self.assertEqual([state["locked"][k]["rear_wing"]["angle"] for k in IDS],list(range(12,12+len(IDS))))
        with self.assertRaises(ValueError):
            self.act("build")

    cli_path = ROOT.parent / ("aif1.exe" if sys.platform == "win32" else "aif1")

    @unittest.skipUnless(cli_path.is_file(), "build the Go CLI first")
    def test_cli(self):
        def cli(command,*args,stdin=None):
            out=subprocess.run([self.cli_path,command,"--team","A","--db",self.db,*args],
                               input=stdin,capture_output=True,check=True)
            return json.loads(out.stdout)
        d=cli("edit","--set","car_name=试验车","--set","rear_wing.angle=25")
        self.assertEqual(d["rear_wing"]["angle"],25)
        cli("build","--in","-",stdin=json.dumps(d).encode())
        opts=["--weekend","--rank","race","--grid","rear_wing.angle=23,25","--grid","reserve=0,800"]
        self.assertEqual(cli("search",*opts,"--dry-run")["required"],8)
        result=cli("search",*opts)
        times=[x["mean_s"] for x in result["candidates"]]
        self.assertEqual(times,sorted(times))
        self.assertEqual(self.act()["tests"],92)
        self.assertEqual(self.act()["registered"],d)
        winner=cli("search","--grid","rear_wing.angle=23,25","--best")
        cli("tune","--in","-",stdin=json.dumps(winner).encode())
        self.assertEqual(self.act()["registered"],winner)
