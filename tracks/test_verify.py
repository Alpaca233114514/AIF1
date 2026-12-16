import json
import unittest

from grand_prix import GrandPrix
from verify import verify


def retirement_replay(stride):
    game = GrandPrix(2, 0, mode="short")
    names = ["A", "B"]
    frames = [game.frame()]
    bots = [dict(name=name, dead="eof", faults=[(turn, "eof")]) for turn, name in zip((0, 10), names)]
    rows = []
    for turn in range(11):
        seat = 0 if turn == 0 else 1
        if turn in (0, 10):
            game.retire(seat)
        frame = game.step({})
        if turn in (0, 10):
            frame["faults"] = [dict(team=seat, reason="eof")]
        rows.append(frame["actions"])
        if game.done or (stride and game.turn % stride == 0):
            frames.append(frame)
    doc = dict(header=game.header(), names=names, frames=frames, result=dict(game.result(), bots=bots))
    if stride != 1:
        doc.update(stride=stride, actions=rows)
    return json.loads(json.dumps(doc))


class VerifyTests(unittest.TestCase):
    def test_expand_recovers_unsampled_faults(self):
        full = retirement_replay(1)
        for stride in (0, 10):
            doc = retirement_replay(stride)
            self.assertEqual(verify(doc, expand=True), 11)
            self.assertEqual(doc["frames"][1].get("faults"), full["frames"][1]["faults"])
            self.assertEqual(doc["frames"], full["frames"])
            self.assertEqual(verify(doc), 11)

    def test_dead_driver_cannot_act(self):
        for stride in (0, 1, 10):
            doc = retirement_replay(stride)
            row = doc["frames"][2]["actions"] if stride == 1 else doc["actions"][1]
            row[0] = dict(v=90, left=0)
            with self.subTest(stride=stride), self.assertRaises(ValueError):
                verify(doc)

    def test_inconsistent_reports(self):
        for bad in (dict(name="B"), dict(faults=[]), dict(faults=[[42, "eof"]]),
                    dict(faults=[[]]), dict(faults=[[0, "eof"], [0, "duplicate"]])):
            doc = retirement_replay(0)
            doc["result"]["bots"][0].update(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify(doc)
        doc = retirement_replay(1)
        doc["frames"][1]["faults"][0]["team"] = 1
        with self.assertRaises(ValueError):
            verify(doc)

    def test_invalid_containers_and_trailing_null(self):
        doc = retirement_replay(0)
        for broken in (None, {}, dict(doc, actions=None), dict(doc, frames=doc["frames"]+[None]),
                       dict(doc, result=dict(doc["result"], bots=[None, None]))):
            with self.assertRaises(ValueError):
                verify(broken)

    def test_action_fields_cannot_shift_tokens(self):
        game = GrandPrix(1, 0, mode="short")
        start = game.frame()
        action = game.decode(0, "42 0 0 2")
        game.step({0: action})
        result = dict(game.result(), match_wall_exceeded=True, limits=dict(match_wall_ms=1), wall_ms=2)
        doc = dict(names=["A"], header=game.header(), frames=[start], result=result,
                   actions=[[action]], stride=0)
        self.assertEqual(verify(doc), 1)
        doc["actions"] = [[dict(v="42 0", left=0, boost=2)]]
        with self.assertRaises(ValueError):
            verify(doc)

    def test_boolean_scores_are_not_zero(self):
        doc = retirement_replay(0)
        doc["result"]["score"] = [False, False]
        with self.assertRaises(ValueError):
            verify(doc)

    def test_deadline_discards_last_partial_tick(self):
        game = GrandPrix(1, 0, mode="short")
        bot = dict(name="A", dead="eof", faults=[[0, "eof"]])
        result = dict(game.result(), bots=[bot], match_wall_exceeded=True,
                      limits=dict(match_wall_ms=1000), wall_ms=1001)
        doc = dict(header=game.header(), names=["A"], frames=[game.frame()], result=result)
        self.assertEqual(verify(doc), 0)
        for key, value in (("wall_ms", float("nan")), ("wall_ms", float("inf")),
                           ("limits", dict(match_wall_ms=-1)), ("match_wall_exceeded", "false")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                verify(dict(doc, result=dict(result, **{key: value})))
