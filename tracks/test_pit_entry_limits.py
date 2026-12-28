"""Track limits against the pit takeover point."""
import unittest

from arena.recording import Recorder
from direct import DirectRace
from race_control import running
from test_departure import place
from verify import verify


TRACKS = "monza", "miami", "shanghai"


class PitEntryTests(unittest.TestCase):
    def enter(self, track, distance, inside, enter=True, current=True, limits=3):
        g = DirectRace(1,0,track=track,mode="short")
        g.entry_limits = current
        g.turn = 4200
        g.fit(0,2)
        line = 4*g.length+g.entry
        s = line-distance
        left = g.side*(g.half_width(s)+.5*g.cars[0]["width"]-inside)
        c = place(g,0,s,g.cap-.5,left,lateral_v=2.*g.side,yaw=.09*g.side,limits_count=limits,used=["MEDIUM"],
                  lap_start=355.)
        if enter:
            g.pits[0].update(phase="COMMITTED",line=4*g.length,guide_start=4.*g.side,guide_s=s-75.,request=3)
        g.step({0:g.decode(0,"D 0 0 0 0")})
        self.assertEqual(c["lane"],"IN" if enter else "TRACK")
        return g

    def test_departure_before_takeover_is_counted_once(self):
        for track in TRACKS:
            with self.subTest(track=track):
                g = self.enter(track,1.85,.06)
                c = g.cars[0]
                self.assertLess(g.engine.grid.departures[0][0],4*g.length+g.entry)
                self.assertEqual((c["limits_count"],c["penalty_s"]),(4,5))
                for _ in range(900):
                    if c["stops"]:
                        break
                    g.step({0:g.decode(0,"D 0 0 0 3")})
                self.assertEqual((c["stops"],c["limits_count"],c["penalty_s"]),(1,4,0))
                self.assertEqual([t["status"] for t in g.stewards.tickets[0]],["SERVED"])

    def test_same_road_departure_without_a_stop(self):
        for track in TRACKS:
            with self.subTest(track=track):
                c = self.enter(track,1.85,.06,enter=False).cars[0]
                self.assertEqual((c["limits_count"],c["penalty_s"]),(4,5))

    def test_departure_after_takeover_belongs_to_the_pit_lane(self):
        for track in TRACKS:
            with self.subTest(track=track):
                g = self.enter(track,.2,.12)
                self.assertGreater(g.engine.grid.departures[0][0],4*g.length+g.entry)
                self.assertEqual((g.cars[0]["limits_count"],g.cars[0]["penalty_s"]),(3,0))

    def test_unmarked_races_skip_the_entry_tick(self):
        c = self.enter("monza",1.85,.06,current=False).cars[0]
        self.assertEqual((c["limits_count"],c["penalty_s"]),(3,0))

    def test_marker_and_unmarked_replays(self):
        for current in (True,False):
            g = DirectRace(1,0,mode="short")
            if not current:
                g.entry_limits = False
            rec = Recorder(g,["a"],actions_only=True)
            g.sample_stride = rec.stride
            while not g.done:
                frame = g.step({0:g.decode(0,"D 0 0 0 0")} if running(g.cars[0]) else {})
                rec.append(frame,g.turn,g.done)
            rec.doc["result"] = g.result()
            header = rec.doc["header"]
            self.assertEqual(header.get("entry_limits"),1 if current else None)
            self.assertEqual(verify(rec.doc),g.turn)
            header["entry_limits"] = 2
            with self.assertRaises(ValueError):
                verify(rec.doc)


if __name__ == "__main__":
    unittest.main()
