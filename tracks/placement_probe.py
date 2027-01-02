"""Replay 30 synthetic rounds with and without placement priority on a public snapshot."""
from collections import Counter
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from unittest.mock import patch

import ladder_rules as rules


def simulate(roster, history, catalog, official, batch, priority, rounds=30):
    field = roster.copy()
    new = [f"new{i}" for i in range(batch)]
    if field.keys() & set(new):
        raise ValueError("Synthetic team already exists")
    field.update({t: dict(version=1) for t in new})
    events = history.copy()
    counts, last, placed = Counter(), Counter(), {}
    kinds = {t: set() for t in new}
    longest = 0
    override = nullcontext() if priority else patch.object(rules, "placement_seats", return_value={})
    with patch.object(rules, "LADDER_GRID", 12), override:
        for i in range(1, rounds + 1):
            plan = rules.schedule(events, field, catalog, official_teams=official)
            if not plan:
                raise ValueError("Snapshot requires a rotation reset")
            for t in plan["teams"]:
                if t in roster:
                    longest = max(longest, i - last[t] - 1)
                    last[t] = i
                counts[t] += 1
                if t in kinds:
                    kinds[t].add(plan["kind"])
                    if counts[t] >= rules.PLACEMENT_RACES and kinds[t] == set(catalog.values()):
                        placed.setdefault(t, i)
            # 模拟名次仅用于生成下一场。 Order supplies deterministic synthetic results.
            cars = [dict(team=t, version=field[t]["version"], place=j+1)
                    for j, t in enumerate(plan["teams"])]
            events.append(dict(track=plan["track"], kind=plan["kind"], cars=cars))
    return dict(priority=priority, batch=batch, completed=sorted(placed.values()),
                remaining=batch-len(placed), max_absence=max(longest, max(rounds-last[t] for t in roster)))


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_bytes())
    board = data["board"]
    roster = {r["bot_id"]: dict(version=r["version"]) for r in board["entries"]
              if not r["discipline"]["suspended"]}
    official = {r["bot_id"] for r in board["entries"] if r["is_official"]}
    catalog = json.loads(Path(__file__).with_name("circuits.json").read_bytes())
    history = [dict(track=e["track"], kind=e["kind"],
                    cars=[dict(team=c["bot_id"], version=c["version"], place=c["place"])
                          for c in e["cars"] if not c.get("reserve")])
               for e in data["events"] if e["id"] not in board["previous_ids"]]
    if len(roster) < 12 or len(history) != board["scoring_races"]:
        raise ValueError("Expected at least 12 active teams and the full scoring period")
    for batch in (1, 3, 9):
        for priority in (False, True):
            print(json.dumps(simulate(roster, history, catalog, official, batch, priority)), flush=True)
