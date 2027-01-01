"""Tokyo automatic selection only. No driver code or database required."""
from collections import Counter
from copy import deepcopy
import unittest
from unittest.mock import patch

import ladder_rules as rules

CATALOG = dict(a="speed", b="speed", c="slow", d="mixed", e="fast")


def record(teams, track, roster):
    return dict(track=track, kind=CATALOG[track],
                cars=[dict(team=t, version=roster[t]["version"], place=i+1)
                      for i,t in enumerate(teams)])


@patch.object(rules, "LADDER_GRID", 12)
class PlacementTests(unittest.TestCase):
    def setUp(self):
        self.roster = {str(i):dict(version=1, revision=i) for i in range(36)}
        self.history = [record(list(self.roster)[j:j+12], k, self.roster)
                        for k in "acde" for j in range(0,36,12)]
        self.official = {"0", "1"}

    def advance(self):
        plan = rules.schedule(self.history, self.roster, CATALOG, official_teams=self.official)
        self.assertEqual(len(set(plan["teams"])), 12)
        self.history.append(record(plan["teams"], plan["track"], self.roster))
        return plan

    def seats(self):
        return rules.placement_seats(self.history,self.roster,CATALOG,self.official,12)

    def test_current_version_and_kind_coverage(self):
        self.assertFalse(self.seats())
        self.roster["18"]["version"] += 1
        self.roster["0"]["version"] += 1
        self.assertEqual(set(self.seats()), {"18"})
        kinds = []
        for _ in range(4):
            plan = self.advance()
            self.assertIn("18",plan["teams"])
            kinds.append(plan["kind"])
        self.assertEqual(set(kinds),set(CATALOG.values()))
        self.assertFalse(self.seats())
        for t in plan["teams"]:
            if t != "18":
                self.roster[t]["version"] += 1
        self.assertFalse(rules.placement_seats(self.history,self.roster,CATALOG,set(self.roster)-{"18"},12))
        self.roster["18"]["version"] += 1
        self.assertEqual(rules.placement_seats(self.history,self.roster,CATALOG,set(self.roster)-{"18"},12)["18"],
                         set(CATALOG.values()))

    def test_burst_and_regular_rotation(self):
        for i in range(36,45):
            self.roster[str(i)] = dict(version=1,revision=i)
        starts = Counter()
        for _ in range(18):
            seats = self.seats()
            self.assertLessEqual(len(seats),3)
            plan = self.advance()
            self.assertTrue(seats.keys() <= set(plan["teams"]))
            starts.update(plan["teams"])
        self.assertFalse(self.seats())
        self.assertEqual(set(starts), set(self.roster))

    def test_reserves_and_deferred(self):
        self.roster["20"]["version"] += 1
        sample = record(["20","21"],"a",self.roster)
        sample["cars"][0]["reserve"] = True
        self.assertEqual(self.seats(),rules.placement_seats(self.history+[sample],self.roster,CATALOG,self.official,12))
        before = deepcopy(self.history)
        plan = rules.schedule(self.history,self.roster,CATALOG,official_teams=self.official)
        revisions = tuple(sorted(self.roster[t]["revision"] for t in plan["teams"]))
        other = rules.schedule(self.history,self.roster,CATALOG,official_teams=self.official,
                               deferred={(k,revisions) for k in CATALOG})
        self.assertNotEqual(set(plan["teams"]),set(other["teams"]))
        self.assertIn("20",other["teams"])
        self.assertEqual(before,self.history)

    def test_official_exemption_and_legacy(self):
        with patch.object(rules,"placement_seats",side_effect=AssertionError):
            for options in ({},{"classic":True,"official_teams":set()},{"new_only":True,"official_teams":set()}):
                rules.schedule([],self.roster,CATALOG,**options)

    def test_four_races_alone_do_not_cover_four_kinds(self):
        self.roster["24"]["version"] += 1
        self.history.extend(record(list(self.roster)[24:],k,self.roster) for k in "abcd")
        self.assertEqual(self.seats(), {"24":{"fast"}})
        self.assertEqual(self.advance()["kind"],"fast")
        self.assertFalse(self.seats())

    def test_busy_versions_count_for_placement_but_do_not_take_seats(self):
        for t in ("11","12","13","14"):
            self.roster[t]["version"] += 1
        seats, settled, fresh = rules.placement_state(
            self.history, self.roster, CATALOG, self.official, 12, {"11","20"})
        self.assertEqual(set(seats), {"12","13","14"})
        self.assertTrue({"0","20"} <= settled)
        self.assertIn("20",fresh)
        self.assertFalse(self.official & fresh)
        self.assertNotIn("11",settled)

    def test_transition_uses_actual_starts_even_after_opponent_changes(self):
        for t in list(self.roster)[1:11]:
            self.roster[t]["version"] += 1
        for n in (4,7,8):
            games = self.history + [record(["11","12"],"a",self.roster)]*(n-4)
            seats, settled, fresh = rules.placement_state(games,self.roster,CATALOG,self.official,12)
            self.assertIn("11",settled)
            self.assertNotIn("11",seats)
            self.assertEqual("11" in fresh,n<8)


class OpponentTests(unittest.TestCase):
    def setUp(self):
        self.rated = [f"car{i:02}" for i in range(60)]
        self.stats = {t:dict(rating=600-10*i,races=20) for i,t in enumerate(self.rated)}
        self.order = self.rated[::-1]
        self.last = dict.fromkeys(self.rated,96)
        self.met = Counter()

    def draw(self, pending=(), fresh=(), busy=()):
        for t in pending:
            self.stats.setdefault(t,dict(rating=0,races=0))
        free = [t for t in self.order if t not in busy]
        order = [free[0],*pending,*free[1:]]
        state = dict.fromkeys(pending),set(self.rated),set(fresh)
        actual = rules.placement_order(order,12,self.stats,state,self.met,self.last,100)
        self.assertCountEqual(actual,order)
        self.assertEqual(actual[0],order[0])
        self.assertEqual(len(set(actual[:12])),12)
        self.assertTrue(set(pending)<=set(actual[:12]))
        return actual[:12]

    def test_tail_pivot_never_limits_placement_to_tail(self):
        for n in (1,2,3):
            pending = [f"new{i}" for i in range(n)]
            grid = self.draw(pending)
            bands = Counter(self.rated.index(t)//10 for t in grid if t in self.rated)
            self.assertEqual(set(bands),set(range(6)))
            self.assertTrue(set(grid).intersection(self.rated[:5]))
            self.assertTrue(set(grid).intersection(self.rated[5:10]))
            self.assertGreaterEqual(sum(bands[b] for b in range(3)),6)
            self.assertLessEqual(max(bands.values()),2)

    def test_fast_placement_gets_extra_peer_and_rotates(self):
        self.stats["new"] = dict(rating=595,races=2)
        first = self.draw(["new"])
        self.assertEqual(len(set(first)&set(self.rated[:10])),3)
        for t in first:
            self.met[tuple(sorted((t,"new")))] += 1
        second = self.draw(["new"])
        self.assertEqual(set(first)&set(second),{"new",self.order[0]})
        self.last[first[2]]=90
        self.assertIn(first[2],self.draw(["new"]))

    def test_depleted_bands_use_only_free_cars(self):
        busy = set(self.rated[:12])
        grid = self.draw(["new"],busy=busy)
        self.assertFalse(busy.intersection(grid))
        self.assertEqual({self.rated.index(t)//10 for t in grid if t!="new"},set(range(1,6)))
        self.draw(["new"],busy=set(self.rated[:49]))

    def test_fresh_leader_is_not_promoted_into_a_race(self):
        leader = self.rated[0]
        self.assertEqual(self.draw(fresh=[leader]),self.order[:12])
        self.order.remove(leader)
        self.order.insert(4,leader)
        self.assertEqual(self.draw(),self.order[:12])
        grid = self.draw(fresh=[leader])
        self.assertIn(leader,grid)
        self.assertGreaterEqual(len(set(grid)&set(self.rated[:10])),4)
        self.assertGreaterEqual(len(set(grid)&set(self.rated[:30])),7)
        self.order = self.rated
        self.assertEqual(self.draw(fresh=[leader]),self.rated[:12])

    def test_no_artificial_bands_at_cold_start(self):
        for item in self.stats.values():
            item["rating"]=0
        self.assertEqual(self.draw(["new"]),[self.order[0],"new",*self.order[1:11]])
