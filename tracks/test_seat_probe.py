import unittest
from seat_probe import focal
from seat_report import classify,flagged,index


class ProbeTests(unittest.TestCase):
    def test_preselection(self):
        q = dict(grid=list(range(10)),roster=[("normal","base",106)]*10)
        for i in (0,6,8):
            q["roster"][i] = ("normal","mhh",106)
        self.assertEqual(focal(q),7)
        q["grid"].reverse()
        self.assertEqual(focal(q),10)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            index([1,1],lambda x:x)

    def test_false_positives(self):
        def entry(time,place):
            car = dict(time=time,place=place,grid=8,penalty=0,finish_adjustment_s=0,hits=0,wear=[.6])
            return dict(sanctions=[],cars=[car]),car
        samples = [entry(99,2),entry(100,2),entry(102,4)]
        self.assertFalse(classify(samples)[0])
        race,car = samples[0]
        car["time"] = 98
        self.assertTrue(classify(samples)[0])
        car["place"] = 3
        self.assertFalse(classify(samples)[0])
        car["place"] = 2
        race["sanctions"] = [{"seat":7},{"seat":7}]
        self.assertTrue(flagged(race,car))
        self.assertEqual(classify(samples)[2],["罚"])
        race["sanctions"] = [{"seat":1}]
        race["cars"].append(dict(car,grid=2))
        car.update(hits=1,wear=[1.])
        self.assertEqual(classify(samples)[2:],(["耗尽","接触"],True))


if __name__=="__main__":
    unittest.main()
