"""Track limits against the finish line."""
import unittest

from arena.recording import Recorder
from direct import DirectRace
from race_control import running
from test_departure import place, sliding
from verify import verify


TRACKS = "monza", "miami", "shanghai"
LINE = {"inside":(.5,.4), "after":(.5,.07), "before":(6.,.07)}  # metres to the line, metres left inside


class FinishTests(unittest.TestCase):
    def finish(self, track, case, limits=3, rival=None, current=True):
        g = DirectRace(2,0,track=track,mode="short")
        g.finish_limits = current
        g.turn = 11000
        line = g.laps*g.length
        distance,inside = LINE[case]
        last = dict(lap_start=1010.)
        a = sliding(g,0,line-distance,inside,limits_count=limits,**last)
        ahead,speed = rival or (-30.,60.)
        b = place(g,1,line-distance+ahead,speed,-3.,**last)
        g.step({i:g.decode(i,"D 0 0 0 0") for i in range(2)})
        self.assertIsNotNone(a["finish"])
        for _ in range(100):
            if g.done:
                break
            g.step({i:g.decode(i,"D 0 0 0 0") for i in range(2) if running(g.cars[i])})
        self.assertIsNotNone(b["finish"])
        self.assertLess(a["finish"],b["finish"])
        return a["limits_count"],[p["reason"] for p in g.control.penalties if p["seat"]==0]

    def test_only_departures_before_the_line_count(self):
        for track in TRACKS:
            for case,expected in (("inside",(3,[])),("after",(3,[])),("before",(4,["track_limits"]))):
                with self.subTest(track=track,case=case):
                    self.assertEqual(self.finish(track,case),expected)

    def test_clean_pass_before_the_line_needs_no_return(self):
        rival = .2,40.
        for track in TRACKS:
            with self.subTest(track=track):
                self.assertEqual(self.finish(track,"after",0,rival),(0,[]))
                self.assertEqual(self.finish(track,"before",0,rival),(1,["no_return"]))

    def test_unmarked_races_judge_the_whole_tick(self):
        self.assertEqual(self.finish("monza","after",current=False),(4,["track_limits"]))
        self.assertEqual(self.finish("monza","after",0,(.2,40.),current=False),(1,["no_return"]))

    def test_marker_and_unmarked_replays(self):
        for current in (True,False):
            g = DirectRace(1,0,mode="short")
            if not current:
                g.finish_limits = False
            rec = Recorder(g,["a"],actions_only=True)
            g.sample_stride = rec.stride
            while not g.done:
                frame = g.step({0:g.decode(0,"D 0 0 0 0")} if running(g.cars[0]) else {})
                rec.append(frame,g.turn,g.done)
            rec.doc["result"] = g.result()
            header = rec.doc["header"]
            self.assertEqual(header.get("finish_limits"),1 if current else None)
            self.assertEqual(verify(rec.doc),g.turn)
            header["finish_limits"] = 2
            with self.assertRaises(ValueError):
                verify(rec.doc)


if __name__ == "__main__":
    unittest.main()
