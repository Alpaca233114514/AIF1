"""Where a car leaves the road inside one tick. Also seeds the timing-line and pit-entry tests."""
import unittest

from grip20 import departure


def place(g, i, s, speed, left, **state):
    c = g.cars[i]
    lap,local = divmod(s,g.length)
    c.update(s=s, v=speed, left=left, lateral_v=0., yaw=0., yaw_rate=0., steer=0., completed=int(lap), lap=int(lap)+1,
             used=["MEDIUM","HARD"], gear=1+sum(speed>=v for v in g.engine.grid.rules.shift_speed[:7]),
             passed=sum(p["s"]<=local for p in g.checkpoints),
             splits=[lap*90.+10.*k for k,gate in enumerate(g.gates,1) if gate<=local])
    c.update(state)
    return c


def sliding(g, i, s, inside, speed=70., **state):
    """A car drifting left across the white line, 'inside' metres before it is fully outside."""
    left = g.half_width(s)+.5*g.cars[i]["width"]-inside
    return place(g,i,s,speed,left,lateral_v=2.,yaw=2./speed,**state)


class Road:
    def half_width(self, s):
        return 5.


class DepartureTests(unittest.TestCase):
    def test_stations(self):
        def at(left, *path):
            return departure(Road(),2.,0.,left,[(s,y,50.) for s,y in path])
        self.assertIsNone(at(0.,(1.,5.),(2.,6.)))
        self.assertEqual(at(5.,(1.,7.),(2.,7.)),(.5,2.))
        self.assertEqual(at(-5.,(1.,-7.),(2.,-5.)),(.5,1.5))
        self.assertEqual(at(7.,(1.,5.),(2.,5.)),(0.,.5))
        self.assertEqual(at(7.,(1.,5.),(2.,7.)),(0.,2.))
        self.assertEqual(at(7.,(0.,7.),(0.,5.)),(0.,0.))


if __name__ == "__main__":
    unittest.main()
