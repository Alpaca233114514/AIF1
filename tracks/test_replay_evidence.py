"""Offline checks of public replay decisions, ticket IDs and pair permissions."""
import unittest
from types import SimpleNamespace

from arena_export import project, PairLog, frame_pairs


def playback(reviews, penalties=(), pit=(), frames=()):
    names = ["A", "B", "C"]
    doc = dict(header=dict(format="AIF1/1", track="suzuka", dt=.1), names=names, frames=frames,
               result=dict(stats=dict(reviews=reviews, penalties=penalties, pit_events=pit)))
    return project(doc, "suzuka", names, {"suzuka": {}})


class ReplayEvidence(unittest.TestCase):
    review = dict(turn=9, seat=2, other=1, reason="impact_review", decision="reviewed",
                  basis="prior", normal_mps=12.53, debug="private")
    fault = dict(turn=9, seat=2, other=1, reason="rear_end", decision="penalty")
    cost = dict(turn=9, seat=2, reason="rear_end", seconds=10, id=6, type="TIME")

    def test_recovery_and_repairs(self):
        rows = [dict(turn=20,seat=1,reason="limit_recovery",decision="reviewed")]
        pit = [dict(turn=30,seat=1,event="REPAIR_PLAN",mask=66,ticks=180),
               dict(turn=235,seat=1,event="REPAIRED",mask=66)]
        data = playback(rows,pit=pit)
        labels = [m["label"] for m in data["moments"]]
        self.assertEqual(labels,["B · 低速回场 · 本次不重复计罚","B · 维修计划 · 后翼、车身气动 · 额外 18 秒",
                                 "B · 维修完成 · 后翼、车身气动"])

    def test_five_dispositions(self):
        contact = dict(self.fault, reason="contact", decision="racing_incident")
        pending = dict(contact, decision="investigation")
        for rows, label in (([self.fault], "+10s"), ([self.review, self.fault], "+10s"),
                            ([self.review, contact], "不处罚"), ([self.review, pending], "调查中"),
                            ([self.review], None)):
            data = playback(rows, [self.cost] if self.fault in rows else [])
            self.assertNotIn("private", str(data))
            if label is None:
                self.assertEqual(data["moments"], [])
                self.assertEqual(data["impactReviews"][0]["normal_mps"], 12.53)
            else:
                event, = data["moments"]
                self.assertIn(label, event["label"])
                self.assertEqual("impact" in event, len(rows) == 2)

    def test_independent_contacts_and_tickets(self):
        rows = [self.review, self.fault, dict(self.review, other=0), dict(self.fault, other=0)]
        pit = [dict(turn=10, seat=2, event="SERVING", id=6), dict(turn=110, seat=2, event="SERVED", id=6),
               dict(turn=110, seat=2, event="SERVING", id=7)]
        frames = [dict(turn=t, cars=[dict(s=10), dict(s=9), dict(s=8, penalty_s=seconds)])
                  for t, seconds in [(109, 20), (111, 10)]]
        events = playback(rows, [self.cost, dict(self.cost, id=7)], pit, frames)["moments"]
        self.assertEqual([e["other"] for e in events[:2]], [1, 0])
        self.assertEqual([e["impact"]["other"] for e in events[:2]], [1, 0])
        self.assertEqual([e["ticket"] for e in events], [6, 7, 6, 6, 7])
        self.assertEqual(events[0]["service"], [["SERVING", 10], ["SERVED", 110]])
        self.assertEqual(events[1]["service"], [["SERVING", 110]])

    def test_standalone_review_cannot_absorb_another_contact(self):
        data = playback([self.review, dict(self.fault, other=0)], [self.cost])
        self.assertEqual(data["impactReviews"][0]["other"], 1)
        self.assertNotIn("impact", data["moments"][0])

    def test_multiple_parts_and_native_sweep(self):
        from arena_export import collect_contacts, attach_contacts
        from test_grip20_contacts import race, command
        game = race()
        a, b = game.cars
        a.update(s=370., v=40., left=0.)
        b.update(s=364.5, v=50., left=0.)
        frame = game.step({0:command(a,40.), 1:command(b,50.)})
        raw = game.result()
        data = project(dict(header=game.header(), names=["A", "B"], result=raw, frames=[frame]),
                       "monza", ["A", "B"], {"monza": {}})
        item, = [e for e in data["moments"] if e["kind"] == "penalty"]
        self.assertEqual(item["contactId"], "1-1-2")
        self.assertEqual(item["parts"][0][:2], ["rear_wing", "front_wing"])
        contacts = {}
        collect_contacts(game, contacts)
        self.assertEqual(contacts[1,0,1], item["parts"])
        contacts[1,0,1].append(["body","FL",2.5])
        attach_contacts(data, contacts)
        self.assertEqual(item["parts"][-1], ["body","FL",2.5])
        self.assertEqual(game.result(), raw)

    def test_pair_masks_and_full_frames_agree(self):
        log = PairLog()
        frames = []
        for turn, code in enumerate([0, 1, 2, 3, 3, 0]):
            flags = [dict(race_flag="GREEN") for _ in range(2)]
            state = dict(vsc=code==3)
            if code:
                state["blue_guards" if code==1 else "blue_pairs"] = [[1,0,1]]
            frames.append(dict(turn=turn, control=state, cars=flags))
            pairs = SimpleNamespace(mask=[2,1] if code else [0,0], passable=[2,1] if code==2 else [0,0])
            log.observe(SimpleNamespace(turn=turn, blue_pairs=pairs, cars=flags, control=SimpleNamespace(**state)))
        self.assertEqual(log.changes, [[1,0,1,1], [2,0,1,2], [3,0,1,3], [5,0,1,0]])
        header = dict(blue_collision="blue-pair-air-1")
        self.assertEqual(frame_pairs(dict(header=header, frames=frames)), log.changes)
        self.assertIsNone(frame_pairs(dict(header={}, frames=frames)))
        self.assertIsNone(frame_pairs(dict(header=header, frames=frames[::2])))
