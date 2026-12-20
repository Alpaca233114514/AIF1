import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from direct import DirectQ
from ladder import Ladder
from qualifying import COUNTBACK, Qualifying, rank_laps
from arena.recording import Recorder
from verify import verify


class CountbackTests(unittest.TestCase):
    def test_countback(self):
        def lap(ms,end=0,deleted=None):
            return dict(ms=ms,end_us=end,deleted=deleted)
        logs = [[lap(100),lap(105)], [lap(101),lap(100,999)],
                [lap(100),lap(99,deleted="abort")], [lap(99)], [], [lap(100),lap(105)]]
        order,best = rank_laps(logs,[5,4,3,2,1,0],countback=True)
        self.assertEqual(order,[3,1,5,0,2,4])
        self.assertEqual(best,[100,100,100,99,None,100])
        self.assertEqual(rank_laps(logs,list(range(6)))[0],[3,0,2,5,1,4])

    def test_sessions(self):
        for cls,stage,old,new in ((DirectQ,"Q",False,True),(DirectQ,"Q",True,False),
                                  (DirectQ,"Q3",False,False),(Qualifying,"Q",False,False)):
            g = cls(2,0,track="spa",stage=stage,legacy_timing=old)
            self.assertEqual(g.header()["qualifying"].get("tie_break"),COUNTBACK if new else None)
            for i,delay in enumerate((1000000,0)):
                g.cars[i]["lane"] = "TRACK"
                for end in (100000000,200000000,301000000):
                    g.close_lap(i,end+delay)
            self.assertEqual(g.order,[0,1] if new else [1,0])

    def test_legacy_replay(self):
        g = DirectQ(2,0,track="spa",stage="Q",legacy_timing=True)
        g.sample_stride = 0
        rec = Recorder(g,["a","b"],actions_only=True)
        while not g.done:
            frame = g.step({i:g.decode(i,"D 0 0 0 0 0") for i in range(2) if g.driver_active(i)})
            rec.append(frame,g.turn,g.done)
        rec.doc["result"] = g.result()
        self.assertEqual(verify(rec.doc),g.turn)
        rec.doc["header"]["qualifying"]["tie_break"] = "unknown"
        with self.assertRaises(ValueError):
            verify(rec.doc)

    def test_ladder_history(self):
        with TemporaryDirectory() as d, closing(Ladder(Path(d)/"test.db",shared=True,physics="grip-19")) as league:
            current,cup = league.race_rules(),league.race_rules("cup")
            league.legacy_dry = True
            self.assertEqual(current,league.race_rules()+"-surface-2")
            current = league.race_rules()
            league.legacy_timing = True
            self.assertEqual(current,league.race_rules()+"-"+COUNTBACK)
            self.assertEqual(league.race_rules("cup"),cup)
