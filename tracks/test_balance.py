"""Regression checks for setup geometry, two-car airflow and ERS."""
from copy import deepcopy
import json
import math
from random import Random
import shutil
import subprocess
import unittest

from constructor import Machine, normalize
from dynamics import battery_draw, motor_limit, wake_strength
from game import Game, ROOT
from grand_prix import GrandPrix
from ladder import ticket
from physics import aero
from suspension import Suspension
from workshop import PRESETS, quote


def design(front=48, height=0, shift=0, load=100):
    d = deepcopy(PRESETS[0])
    d["suspension"].update(front_weight=front, cg_offset_mm=height)
    d["floor"].update(cp_offset_mm=shift, load_pct=load)
    return d


def forces(m, speed, gap=0., offset=0.):
    c = dict(aero_damage=0.,straight=False)
    drag,down = aero(c,m,speed,0.,*wake_strength(gap,offset,speed))
    return drag,down,c["aero_front"]


class Balance(unittest.TestCase):
    def test_legacy_defaults_and_tickets(self):
        old = json.loads((ROOT/"designs/astra.json").read_text("utf8"))
        self.assertEqual(normalize(old),design())
        before = Game(1,0,[old],physics="grip-12")
        new = Game(1,0,[design()],physics="grip-14")
        self.assertEqual(before.header()["designs"],[old])
        self.assertEqual(before.by_seat,new.by_seat)
        for speed in [96]*30+[0]*8:
            for game in (before,new):
                game.step({0:dict(v=speed,left=0.,boost=1)})
            self.assertEqual(before.cars,new.cars)
        def key(d):
            return ticket(dict(design=d,version=1,setups={}),"spa")
        self.assertEqual(key(old),key(design()))
        for d in (design(50),design(height=-1),design(shift=15),design(load=101)):
            self.assertNotEqual(key(d),key(old))
            self.assertEqual(quote(Machine(d),old)["price"],0)
            with self.assertRaises(ValueError):
                Game(1,0,[d],physics="grip-12")

    def test_moments_and_braking(self):
        for share in (44,48,52):
            for height in (-40,40):
                m = Machine(design(share,height))
                drag,down,front = forces(m,60.)
                self.assertEqual((drag,down,front),forces(Machine(design()),60.))
                self.assertAlmostEqual(m.geometry.a,3.4*(1-share/100))
                car = dict(aero_front=front,aero_rear=down-front,fy_front=4.,fy_rear=5.)
                s = Suspension(car,m)
                self.assertAlmostEqual(sum(car["wheel_load"][:2]),m.mass*9.81*share/100,delta=.011)
                s.drive = -18.
                for _ in range(100):
                    s.step(car,.025,2.,[1.]*4,[0.]*4)
                h = .29+height/1000
                self.assertAlmostEqual(sum(s.loads[:2]),m.mass*(9.81*share/100+18*h/3.4)+front,places=4)
                self.assertAlmostEqual(s.loads[1]-s.loads[0],8*m.mass*h/1.62,places=4)
                self.assertAlmostEqual(sum(s.loads),m.mass*9.81+down)

    def test_pressure_and_race_response(self):
        low, high = [forces(Machine(design(load=n)),55.) for n in (85,115)]
        self.assertGreater(high[0],low[0])
        self.assertGreater(high[1],low[1])
        a,b = [forces(Machine(design(shift=n)),55.) for n in (-200,200)]
        self.assertEqual(a[:2],b[:2])
        self.assertGreater(a[2],b[2])
        def run(d):
            game = Game(1,0,[d])
            c = game.cars[0]
            c.update(s=3700.,v=50.,left=0.,passed=39)
            for _ in range(4):
                frame = game.step({0:dict(v=0.,left=2.)})
            return c["yaw_rate"],frame["telemetry"][0]["brake_n"],game.by_seat[0]
        base = run(design())
        for d in (design(44),design(52),design(shift=-150),design(height=40)):
            result = run(d)
            self.assertNotEqual(result[0],base[0])
            self.assertNotEqual(result[1],base[1])
            if d["suspension"]["cg_offset_mm"]==0:
                self.assertNotEqual(result[2],base[2])

    def test_two_cars(self):
        m = Machine(design())
        drag,down,f = forces(m,60.)
        trailing = forces(m,60.,10.)
        self.assertAlmostEqual(trailing[0],drag*.86)
        self.assertAlmostEqual(trailing[1],down*.88)
        self.assertLess(trailing[2]/trailing[1],f/down)
        self.assertAlmostEqual(forces(m,60.,-6.)[0],drag*.975)
        for gap,offset in ((10,2.8),(55,0),(-18,0)):
            self.assertEqual(forces(m,60.,gap,offset),(drag,down,f))
        race = GrandPrix(2,0,mode="short")
        for c,s in zip(race.cars,(race.length-8.,2.)):
            c.update(s=s,v=60.,left=0.)
        frame = race.step({i:dict(v=96.,left=0.) for i in (0,1)})
        self.assertEqual(frame["telemetry"][0]["draft"],1.)
        self.assertAlmostEqual(frame["telemetry"][1]["relief"],2/3,places=5)

    def test_ers(self):
        for power in (0,50,100,101,132,165,264):
            self.assertAlmostEqual(motor_limit(battery_draw(power)),power)
        game = Game(2,0)
        a,b = game.cars
        a.update(s=110.,left=0.,v=54.)
        b.update(s=100.,left=0.,v=54.)
        frame = game.step({i:dict(v=96.,left=0.,boost=1) for i in (0,1)})
        for i,c in enumerate((a,b)):
            delivered = frame["telemetry"][i]["motor_kw"]
            self.assertEqual(delivered,(100.,165.)[i])
            self.assertAlmostEqual(c["deployment_kw"],battery_draw(delivered))
            self.assertAlmostEqual(800-c["energy_kj"],.1*c["deployment_kw"])
        b["energy_kj"] = 3.
        game.step({1:dict(v=96.,left=0.,boost=1)})
        self.assertAlmostEqual(b["energy_kj"],0.)
        self.assertAlmostEqual(b["deployment_kw"],30.)
        game.step({1:dict(v=0.,left=0.,boost=1)})
        self.assertGreater(b["regen_kw"],0.)
        self.assertAlmostEqual(b["energy_kj"],.1*b["regen_kw"])

    @unittest.skipUnless(shutil.which("node"),"requires Node")
    def test_preview_matches_engine(self):
        rng = Random(13)
        cases = []
        for _ in range(120):
            d = design(rng.randrange(88,105)/2,rng.randint(-40,40),rng.randint(-40,40)*5,rng.randint(85,115))
            d["power_unit"]["boost_kw"] = rng.randrange(60,161,5)
            d["front_wing"]["angle"] = rng.randint(0,35)
            d["rear_wing"]["angle"] = rng.randint(0,40)
            d["floor"].update(channel_depth=rng.randint(40,120)/1000,diffuser_angle=rng.randint(4,16))
            d["suspension"].update(ride_height=rng.randint(30,75)/1000,stiffness=rng.randint(35,95))
            for gap,offset in ((0,0),(10,0),(20,1),(65,0),(-6,0),(-12,.8)):
                cases.append([d,rng.randint(50,340),gap,offset])
        script = """
          import {simulate,battery} from './arena-aero.js'
          import fs from 'node:fs'
          const rows=JSON.parse(fs.readFileSync(0,'utf8'))
          console.log(JSON.stringify(rows.map(([d,v,g,o])=>[simulate(d,v,undefined,undefined,undefined,g,o),battery(v,d.power_unit.boost_kw)])))
        """
        result = subprocess.run(["node","--input-type=module","-e",script],cwd=ROOT,input=json.dumps(cases),
                                capture_output=True,text=True,check=True)
        for (d,v,g,o),(sim,ers) in zip(cases,json.loads(result.stdout),strict=True):
            m = Machine(d)
            drag,down,f = forces(m,v/3.6,g,o)
            self.assertAlmostEqual(ers["draw"],m.motor/100*battery_draw(v*100/m.motor))
            for k,n in dict(down=down,drag=drag,front=100*f/down,cp=3400*(1-f/down),cg=1000*m.cg_height,
                            x=1000*m.geometry.a,frontN=m.mass*9.81*m.geometry.front+f,
                            transfer=m.mass*9.81*m.cg_height/3.4).items():
                self.assertTrue(math.isclose(sim[k],n,abs_tol=1e-7),(k,sim[k],n))
