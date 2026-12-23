"""Cross-race eligibility for settled short ladder races."""
from collections import defaultdict
import gzip
import json
from pathlib import Path

WINDOW, LIMIT, CRASH_LIMIT = 10, 5, 3
CONTACT = {"rear_end", "collision_loss", "unsafe_merge", "late_chop", "brake_check", "repeat_contact"}
OFFENCES = CONTACT | {"second_block", "weaving", "no_space", "braking_move", "unsafe_block",
                      "yellow_pass", "vsc_pass", "yellow_speed", "vsc_delta", "blue_flag",
                      "no_return", "squeeze", "slow_driving", "pit_speed", "unsafe_pit_crossing",
                      "abandoned_entry", "pit_line", "track_limits"}
NOTICE = ("当前 Bot 因多次违规或多次造成有责碰撞，已暂停参与天梯匹配。请查看判罚记录和回放，"
          "修正驾驶逻辑或更换合规 Bot，重新提交并通过检查后即可恢复参赛。")


def incidents(stats, seat):
    # 仅用最终处罚和明确归责，不从车损推断。 Never infer fault from damage.
    decisions = {}
    cancelled = {ticket["id"] for tickets in stats.get("tickets",()) for ticket in tickets
                 if ticket["seat"] == seat and ticket["status"] in ("CANCELLED","REVOKED")}
    for source in ("penalties", "reviews"):
        for item in stats.get(source, ()):
            reason = item["reason"]
            if item["seat"] != seat or reason not in OFFENCES:
                continue
            key = item["turn"], reason
            if (item.get("revoked") or item.get("id") in cancelled
                    or item.get("status") in ("CANCELLED", "REVOKED")
                    or item.get("decision") in ("cancelled", "revoked", "overturned")):
                decisions[key] = None
                continue
            if source == "reviews" and item["decision"] not in ("penalty", "disqualified"):
                continue
            if decisions.get(key,False) is not None:
                fault = reason in CONTACT and source == "reviews" and item.get("other") not in (None,seat)
                decisions[key] = decisions.get(key,False) or fault
    rows = []
    last_contact = None
    for (turn, reason), fault in sorted(decisions.items()):
        if fault is None:
            continue
        # 连环接触按相邻时间合并。 Merge a chain even when the other seat changes.
        if fault and last_contact is not None and turn-last_contact <= 30:
            last_contact = turn
            continue
        if fault:
            last_contact = turn
        if rows and rows[-1]["turn"] == turn:
            if not fault:
                continue
            rows.pop()
        rows.append(dict(turn=turn, reason=reason, collision=fault))
    return rows


def program(files):
    return tuple(sorted(("driver.cpp" if name in ("driver.cc","driver.cxx") else name,
                         text.replace("\r\n","\n").rstrip()) for name,text in files.items()))


def evidence(car, event, folder):
    if "incidents" in car:
        return car["incidents"]
    # 旧账本只从本地原始回放补读。 Backfill only from the ledger's replay directory.
    if not event.get("file"):
        return []
    path = Path(event["file"]).resolve()
    if path.parent != folder or not path.is_file():
        return []
    with gzip.open(path,"rt",encoding="utf8") as stream:
        doc = json.load(stream)
    seat = car["grid"]-1
    if doc["names"][seat] != car["team"]:
        raise ValueError("正赛回放座位不匹配")
    return incidents(doc["result"]["stats"],seat)


def statuses(league, events, roster):
    current = {team: program(entry["files"]) for team,entry in roster.items()}
    revisions = set()
    for team,rev,raw in league.db.execute("SELECT team,id,data FROM entries WHERE rules=?", (league.rules,)):
        if team in current and program(json.loads(raw)["files"]) == current[team]:
            revisions.add((team,rev))
    revoked = set(league.db.execute("SELECT race,team,turn FROM ladder_revocations WHERE rules=?",
                                    (league.race_rules(),)))
    rows = defaultdict(list)
    races = defaultdict(int)
    for event in reversed(events):
        if event.get("mode") == "trial":
            continue
        for car in event["cars"]:
            team = car["team"]
            if (team,car.get("revision")) not in revisions or not car.get("grid") or races[team] >= WINDOW:
                continue
            races[team] += 1
            for item in evidence(car,event,league.folder):
                if (event["id"],team,item["turn"]) not in revoked:
                    rows[team].append(dict(item,race=event["id"],track=event["track"],
                                           version=car["version"],seconds=item["turn"]/10))
    out = {}
    for team in roster:
        count = len(rows[team])
        crashes = sum(item["collision"] for item in rows[team])
        triggers = []
        if count >= LIMIT:
            triggers.append("多次违规")
        if crashes >= CRASH_LIMIT:
            triggers.append("多次有责碰撞")
        out[team] = dict(suspended=bool(triggers), triggers=triggers, window=WINDOW, races=races[team],
                         violations=count, collisions=crashes, violation_limit=LIMIT,
                         collision_limit=CRASH_LIMIT, incidents=rows[team], notice=NOTICE if triggers else "")
    return out
