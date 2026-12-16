import unittest
from types import SimpleNamespace

from direct_lab import create
from drivers.free import Driver
from drivers.passer import Passer
from pass_diagnosis import Exchanges
from pit_diagnosis import gates, partition, scaled
from workshop import PRESETS


class Timing(unittest.TestCase):
    def test_windows_and_units(self):
        self.assertEqual(gates(1000,3,-100,200),[900,1200,1900,2200])
        self.assertEqual(scaled((1,(3,2),(7,3)),24),(1,(6,2),(14,3)))
        one = dict(track="a",mode="short",pace=1,ok=True,completed=4,start=-100,end=200,
                   stop_laps=[2.],windows=[10,35,10],elapsed=500,time=500)
        two = dict(one,stop_laps=[1.,3.],windows=[35,10,35],elapsed=515,time=520)
        self.assertEqual(partition(one,two),dict(zone=25,recovered=10,adjustment=5,net=20))
        with self.assertRaises(ValueError):
            partition(one,dict(two,pace=1.05))

    def test_clearance(self):
        for cause in ("pit_cycle","contact","flag","track"):
            m = Exchanges()
            g = SimpleNamespace(turn=200,length=5000,
                cars=[dict(s=s,left=0.,lane="TRACK",race_flag="GREEN",finish=None,lap=9,stops=i+1,length=5.4)
                      for i,s in enumerate((100.,101.))],
                pits=[dict(phase="RACING"),dict(phase="RACING")],
                control=SimpleNamespace(touching=set(),vsc=False))
            orders = {i:dict(pedal=1.) for i in range(2)}
            if cause=="pit_cycle":
                g.pits[0]["phase"]="MERGING"
            if cause=="flag":
                g.control.vsc=True
            if cause=="contact":
                g.control.touching.add((0,1))
            m.sample(g,orders)
            g.turn+=20
            m.sample(g,orders)
            self.assertFalse(m.events)
            g.cars[1]["s"]+=6
            g.turn+=1
            m.sample(g,orders)
            self.assertEqual(m.events[0]["kind"],cause)


class Traffic(unittest.TestCase):
    def test_hold_side_through_overlap(self):
        g = create("shanghai",PRESETS[:2],False)
        obs = g.observe(1)
        driver = Passer(obs)
        obs.update(turn=190)
        obs["car"].update(s=20.,v=45.,left=0.)
        other = obs["cars"][0]
        other.update(s=40.,v=41.,left=-.1)
        speed,aim = driver.traffic(obs,0.,80.,0.)
        self.assertGreater(aim,2.4)
        obs["car"]["left"] = 3.
        other.update(s=18.,left=.1)
        self.assertGreater(driver.traffic(obs,0.,80.,0.)[1],2.4)
        other["s"] = 6.
        self.assertEqual(driver.traffic(obs,0.,80.,0.)[1],0.)
        self.assertIsNone(driver.rival)

    def test_unopposed_control_unchanged(self):
        g = create("shanghai",PRESETS[:1],False)
        obs = g.observe(0)
        bot,reference = Passer(obs),Driver(obs)
        obs["turn"] = 300
        self.assertEqual(bot.drive(obs),reference.drive(obs))
