"""Track limits against the timing line in qualifying."""
import unittest

from arena.recording import Recorder
from direct import DirectQ
from race_control import running
from test_departure import sliding
from verify import verify


TRACKS = "monza", "miami", "shanghai"
LINE = {"inside":(.5,.4), "after":(.5,.07), "before":(6.,.07)}  # metres to the line, metres left inside


class QualifyingTests(unittest.TestCase):
    def cross(self, track, case, stage="Q", current=True):
        g = DirectQ(2,0,track=track,stage=stage)
        g.line_limits = current
        g.turn = 1700
        g.fit(0,1)
        line = 2*g.length
        distance,inside = LINE[case]
        c = sliding(g,0,line-distance,inside,lane="TRACK",ghost=False,lap_type="FLY",attempts_left=1,
                    flying_us=90_000_000,lap_start=90.)
        g.step({0:g.decode(0,"D 0 0 0 0 1"),1:g.decode(1,"D 0 0 0 0 0")})
        self.assertGreater(c["s"],line)
        trip = g.engine.grid.departures.get(0)
        if current:
            self.assertEqual(trip and trip[0]>line,{"inside":None,"after":True,"before":False}[case])
        return g.lap_log[0][0]["deleted"],c["invalid"]

    def test_finished_lap_survives_a_departure_after_the_line(self):
        for track in TRACKS:
            for stage in ("Q","Q3"):
                for case,expected in (("inside",(None,None)),("after",(None,"track_limits")),
                                      ("before",("track_limits","track_limits"))):
                    with self.subTest(track=track,stage=stage,case=case):
                        self.assertEqual(self.cross(track,case,stage),expected)

    def test_unmarked_sessions_judge_the_whole_tick(self):
        self.assertEqual(self.cross("monza","after",current=False),("track_limits",None))

    def test_marker_and_unmarked_replays(self):
        for current in (True,False):
            g = DirectQ(1,0,track="spa",stage="Q")
            if not current:
                g.line_limits = False
            rec = Recorder(g,["a"],actions_only=True)
            g.sample_stride = rec.stride
            while not g.done:
                frame = g.step({0:g.decode(0,"D 0 0 0 0 0")} if running(g.cars[0]) else {})
                rec.append(frame,g.turn,g.done)
            rec.doc["result"] = g.result()
            header = rec.doc["header"]["qualifying"]
            self.assertEqual(header.get("line_limits"),1 if current else None)
            self.assertEqual(verify(rec.doc),g.turn)
            header["line_limits"] = 2
            with self.assertRaises(ValueError):
                verify(rec.doc)


if __name__ == "__main__":
    unittest.main()
