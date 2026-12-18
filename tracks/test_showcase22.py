"""Local showcase invariants without running a league or an entire race."""
import json
import unittest

from constructor import BUILD_BUDGET, Machine
from showcase22 import grid, snapshot
from surface import SurfaceRace


class ShowcaseTests(unittest.TestCase):
    def test_distinct_hardware(self):
        cars = grid()
        self.assertEqual(len(cars),22)
        self.assertEqual(len({car["car_name"] for car in cars}),22)
        parts = [{k:v for k,v in car.items() if k!="car_name"} for car in cars]
        self.assertEqual(len({json.dumps(d,sort_keys=True) for d in parts}),22)
        self.assertTrue(all(Machine(d).cost<=BUILD_BUDGET for d in cars))

    def test_snapshot_preserves_source_and_surface(self):
        race = SurfaceRace(1,0,grid()[:1],track="silverstone",mode="short",weather="lasting")
        frame = race.frame()
        original = json.dumps(frame)
        row = json.loads(snapshot(frame))
        self.assertEqual(json.dumps(frame),original)
        self.assertTrue(row["surface"]["raining"])
        self.assertEqual(row["cars"][0]["yaw"],frame["cars"][0]["yaw"])
        self.assertIn("life",row["cars"][0]["tyres"])
        self.assertNotIn("wheel_grip",row["cars"][0])
