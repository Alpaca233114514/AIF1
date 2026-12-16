from copy import deepcopy
import unittest
from unittest.mock import patch

from dominance_probe import Trial, PackPilot, setup, PRESETS
from dominance_report import scores, matrix


class ProbeTests(unittest.TestCase):
    def test_pairs(self):
        key = lambda r: ((0,),r)
        for rows in (["a"],["a","b","b"],["a","c"]):
            with self.assertRaises(ValueError):
                matrix(rows,[(0,)],["a","b"],key)

    def test_tied_and_missing(self):
        group = [dict(a=dict(ms=1000),b=dict(ms=1000),c=dict(ms=None)),
                 dict(a=dict(ms=1001),b=dict(ms=1000),c=dict(ms=None))]
        a,b,c = scores(group,"abc")
        self.assertEqual(a[1:4],(2,1,2))
        self.assertEqual(b[1:4],(2,2,2))
        self.assertEqual(c[1:6],(0,0,0,None,None))

    def test_preset(self):
        before = deepcopy(PRESETS)
        car = setup(1,(10,15))
        self.assertEqual(car["floor"]["load_pct"],115)
        self.assertEqual(PRESETS,before)

    @patch.object(PackPilot,"drive",return_value=(1.,.2,0,2,1))
    def test_only_requested_controls(self,drive):
        b = Trial.__new__(Trial)
        b.extra_requests = 0
        b.delay = 12
        obs = dict(turn=119,car=dict(lane="GARAGE",v=0))
        b.mode = "normal"
        self.assertEqual(b.drive(obs),(1.,.2,0,2,0))
        obs["turn"] = 120
        self.assertEqual(b.drive(obs),drive.return_value)
        obs["car"]["lane"] = "TRACK"
        for v in (54,55,82):
            obs["car"]["v"] = v
            for mode,enabled in (("full",True),("exit",v<55),("fast",v>=55),("off",False)):
                b.mode = mode
                self.assertEqual(b.drive(obs),(1.,.2,int(enabled),2,1))
        self.assertEqual(b.extra_requests,3)
        drive.return_value = (.7,.2,0,2,1)
        b.mode = "full"
        self.assertEqual(b.drive(obs),drive.return_value)
