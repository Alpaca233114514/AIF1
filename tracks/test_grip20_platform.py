"""Coupled suspension, pressure distribution, wheel loads and thermal balances."""
from copy import deepcopy
from math import hypot
from unittest import SkipTest, TestCase

from constructor import BUILD_BUDGET, FIELDS, Machine
from direct import DirectSprint
from game import RIGID
from grip20 import native
from physics import TyreWork
from test_grip20 import drive, straight
from tyres import Tyres
from workshop import PRESETS


class PlatformTests(TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            native.library()
        except native.CompilerUnavailable as exc:
            raise SkipTest(str(exc)) from exc

    def test_vertical_equilibrium(self):
        down = []
        for speed in (42.,68.,83.):
            g = straight(speed)
            g.straights = [False]*len(g.straights)
            m = g.machines[0]
            feed = (.6*m.drag*speed**2+120.)*speed/(1000.*m.engine_kw)
            for _ in range(15):
                drive(g,min(1.,max(0.,feed+.35*(speed-g.cars[0]["v"]))))
            y = g.engine.grid.outputs[0]
            down.append((y.front+y.rear)/(m.mass*9.81))
            self.assertAlmostEqual(sum(y.load),m.mass*9.81+y.front+y.rear,delta=1.)
            self.assertEqual(y.bottom,0.)
            self.assertAlmostEqual(y.load[0],y.load[1])
            self.assertAlmostEqual(y.load[2],y.load[3])
            self.assertGreater(min(y.travel),0.)
        self.assertTrue(.5<down[0]<1.2<down[1]<down[2]<4.)

    def test_loaded_corner_does_not_collapse_onto_the_floor(self):
        # Use the same steering step and throttle in both vehicles. A delayed
        # tyre moment made the dampers oppose steady load transfer.
        def corner(previous):
            g = straight(260./3.6,previous=previous)
            g.straights = [False]*len(g.straights)
            drive(g,.58,ticks=10)
            y = g.engine.grid.outputs[0]
            initial = y.front+y.rear
            drive(g,steer=.04,ticks=4)
            c = g.cars[0]
            return c["roll"],c["ay"]/9.81,(y.front+y.rear)/initial,min(y.gap),y.bottom
        old = corner(True)
        roll,lateral,retained,gap,bottom = corner(False)
        self.assertGreater(roll,0.)
        self.assertLess(roll,.5*old[0])
        self.assertTrue(3.5<lateral<5.5)
        self.assertGreater(retained,.8)
        self.assertGreater(gap,0.)
        self.assertEqual(bottom,0.)
        self.assertLess(old[3],0.)
        self.assertGreater(old[4],0.)

    def test_wing_damage_cannot_make_downforce(self):
        for large in ("front_wing","rear_wing"):
            d = deepcopy(PRESETS[0])
            for name in ("front_wing","rear_wing"):
                for field,limits in FIELDS[name].items():
                    d[name][field] = limits[3 if name==large else 2]
            d["suspension"].update(ride_height=.075)
            d["floor"].update(channel_depth=.075,load_pct=85,diffuser_angle=13)
            d["power_unit"].update(power_kw=650)
            self.assertLessEqual(Machine(d).cost,BUILD_BUDGET)
            loads = []
            for part in (None,0,1):
                g = DirectSprint(1,0,[d],track="shanghai",physics=RIGID,penalties=False)
                g.cars[0].update(v=69.,left=0.,s=114.)
                grid = g.engine.grid
                if part is not None:
                    grid.bodies[0].damage[part] = 1.
                drive(g)
                y = grid.outputs[0]
                self.assertGreaterEqual(min(y.front,y.rear),0.)
                loads.append(y.front+y.rear)
            self.assertLessEqual(max(loads[1:]),loads[0])
            self.assertLess(min(loads[1:]),loads[0])

    def test_single_step_energy_and_friction(self):
        g = straight(47.)
        c = g.cars[0]
        c["energy_kj"] = 250.
        for pedal in (.8,.9,.9,0.,-.3,-.7,-1.,-.5):
            old = c["energy_kj"]
            drive(g,pedal,steer=.015,boost=int(pedal>0.))
            y = g.engine.grid.outputs[0]
            self.assertAlmostEqual(c["energy_kj"],old+y.regen-y.electric)
            self.assertAlmostEqual(c["deployment_kw"]*.1,y.electric)
            self.assertAlmostEqual(c["regen_kw"]*.1,y.regen)
            self.assertGreaterEqual(min(y.work),0.)
            for x,z,limit in zip(y.fx,y.fy,y.limit):
                self.assertLessEqual(hypot(x,z),limit+1.e-7)
            self.assertAlmostEqual(sum(v*v for v in g.engine.grid.bodies[0].q),1.)


class TyreEnergyTests(TestCase):
    def test_transfer_and_slip_work_are_local_and_counted_once(self):
        def step(patch,disc,wet):
            tyre = Tyres(1)
            other = (0.,)*3
            work = TyreWork((2000.,)*4,(0.,0.),0.,0.,0.,(patch,*other),
                            ((wet,*other),(0.,)*4),(disc,*other))
            tyre.update(0.,0.,0.,0.,work.slip,0,1.,1.,work.loads,forces=work)
            return tyre
        ref = step(0.,0.,0.)
        heat = step(1000.,620.,-.05)
        self.assertAlmostEqual(heat.skin[0]-ref.skin[0],520./2050.-.05)
        self.assertAlmostEqual(heat.core[0]-ref.core[0],.1)
        self.assertEqual(ref.skin[1:],heat.skin[1:])
        self.assertEqual(ref.core[1:],heat.core[1:])
        self.assertLess(heat.life[0],ref.life[0])

    def test_internal_exchange_conserves_heat(self):
        t = Tyres(2)
        t.skin[:] = [24.]*4
        t.core[:] = [100.]*4
        zeros = (0.,)*4
        work = TyreWork(zeros,(0.,0.),0.,0.,0.,zeros,(zeros,zeros),zeros)
        t.update(0.,0.,0.,0.,work.slip,0,1.,1.,zeros,forces=work)
        for skin,core in zip(t.skin,t.core):
            self.assertGreater(skin,24.)
            self.assertLess(core,100.)
            self.assertAlmostEqual(2050.*(skin-24.)+6200.*(core-100.),0.,places=7)
