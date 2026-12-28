"""Off-track passes at the start and end of a local yellow."""
import unittest

from arena.recording import Recorder
from direct import DirectRace
from race_control import running
from verify import verify



def place(g, i, s, speed, left, **state):
    c = g.cars[i]
    lap,local = divmod(s,g.length)
    c.update(s=s, v=speed, left=left, lateral_v=0., yaw=0., yaw_rate=0., steer=0., completed=int(lap), lap=int(lap)+1,
             used=["MEDIUM","HARD"], gear=1+sum(speed>=v for v in g.engine.grid.rules.shift_speed[:7]),
             passed=sum(p["s"]<=local for p in g.checkpoints),
             splits=[lap*90.+10.*k for k,gate in enumerate(g.gates,1) if gate<=local])
    c.update(state)
    return c


class FlagZoneTests(unittest.TestCase):
    def overtake(self, edge, offset, outside=True, current=True, track="monza"):
        """Pass a slower car about 'offset' metres beyond the start or end of a local yellow."""
        g = DirectRace(3,0,track=track,mode="short")
        g.gain_at_crossing = current
        g.turn = 4200
        for i in range(3):
            g.fit(i,2)
        place(g,0,g.length+900.,60.,-3.)
        place(g,1,g.length+800.,60.,3.)
        place(g,2,g.length+500.,0.,-4.)
        for _ in range(6):
            g.step({i:g.decode(i,"D 0 0 0 0") for i in range(3)})
        zone = g.control.zones[2]
        s = zone["start"]+(zone["length"] if edge=="exit" else 0.)
        if s<g.length:
            s += g.length
        rear = s+offset-2.3
        place(g,0,rear+1.,40.,-3.)
        left = g.half_width(rear)+.5*g.cars[1]["width"]+.1 if outside else 3.
        place(g,1,rear,70.,left)
        before = g.control.gap(g.cars[0],g.cars[1])
        frame = g.step({i:g.decode(i,"D 0 0 0 0") for i in range(3)})
        after = g.control.gap(g.cars[1],g.cars[0])
        self.assertGreater(after,0)
        where = rear+before/(before+after)*(g.cars[1]["s"]-rear)
        self.assertEqual(where>s,offset>0)
        self.assertLess(rear,s)
        self.assertFalse(g.engine.grid.hits)
        self.assertEqual("track_limits" in frame["telemetry"][1]["reasons"],outside)
        flagged = 1 in g.stewards.passes or any(p["seat"]==1 and p["reason"]=="yellow_pass"
                                                for p in g.control.penalties)
        return flagged,(1,0) in g.control.duels.pending

    def test_each_pass_belongs_to_one_rule(self):
        for track in ("monza","barcelona","suzuka"):  # both zone edges on a near-straight
            for edge,offset,expected in (("exit",1.2,(False,True)),("exit",-1.2,(True,False)),
                                         ("entry",-1.2,(False,True)),("entry",1.2,(True,False))):
                with self.subTest(track=track,edge=edge,offset=offset):
                    self.assertEqual(self.overtake(edge,offset,track=track),expected)

    def test_clean_pass_after_the_zone_is_free(self):
        self.assertEqual(self.overtake("exit",1.2,outside=False),(False,False))

    def test_unmarked_races_use_the_start_of_the_tick(self):
        self.assertEqual(self.overtake("exit",1.2,current=False),(False,False))
        self.assertEqual(self.overtake("entry",1.2,current=False),(True,True))

    def test_marker_and_unmarked_replays(self):
        for current in (True,False):
            g = DirectRace(1,0,mode="short")
            if not current:
                g.gain_at_crossing = False
            rec = Recorder(g,["a"],actions_only=True)
            g.sample_stride = rec.stride
            while not g.done:
                frame = g.step({0:g.decode(0,"D 0 0 0 0")} if running(g.cars[0]) else {})
                rec.append(frame,g.turn,g.done)
            rec.doc["result"] = g.result()
            header = rec.doc["header"]
            self.assertEqual(header.get("gain_zones"),1 if current else None)
            self.assertEqual(verify(rec.doc),g.turn)
            header["gain_zones"] = 2
            with self.assertRaises(ValueError):
                verify(rec.doc)


if __name__ == "__main__":
    unittest.main()
