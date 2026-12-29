"""Cross-race eligibility for settled short ladder races."""
from collections import defaultdict, deque
import time
import gzip
import json
from pathlib import Path

WINDOW = 10
CONTACT = {"rear_end", "collision_loss", "unsafe_merge", "late_chop", "brake_check", "repeat_contact"}
OFFENCES = CONTACT | {"second_block", "weaving", "no_space", "braking_move", "unsafe_block",
                      "yellow_pass", "vsc_pass", "yellow_speed", "vsc_delta", "blue_flag",
                      "no_return", "squeeze", "slow_driving", "pit_speed", "unsafe_pit_crossing",
                      "abandoned_entry", "pit_line", "track_limits"}
NOTICE = "场外作弊经复核确认，涉事车当场取消资格，涉事 Bot 永久停用。请提交不同的新 Bot，通过体检并上线后恢复匹配。"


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


def account_discipline(starts, now, *, blocked=False):
    """Only a reviewed off-track decision can suspend an account. Incidents are descriptive."""
    window = deque(starts, maxlen=WINDOW)
    notice = NOTICE if blocked else ""
    details = [dict(i,race=e["id"],track=e["track"],version=c["version"],seconds=i["turn"]/10)
               for e,c in reversed(window) for i in c["incidents"]]
    return dict(suspended=bool(blocked),triggers=["场外作弊"] if blocked else [],window=WINDOW,races=len(window),
                violations=sum(bool(c["incidents"]) for _,c in window),
                collisions=sum(any(i["collision"] for i in c["incidents"]) for _,c in window),
                violation_limit=None,collision_limit=None,incidents=details,notice=notice,
                resume_at=None,count_unit="race")


def disqualify(cars, teams):
    """Apply a confirmed ruling to a fresh copy of the original classification."""
    teams = set(teams)
    if not teams or not teams <= {c["team"] for c in cars if not c.get("reserve")}:
        raise ValueError("裁决必须指定本场正式参赛车手")
    removed = [c["place"] for c in cars if c["team"] in teams and c.get("place")]
    for c in cars:
        if c["team"] in teams:
            c.update(place=None,points=0,status="DSQ",flag="BLACK",classified=False,reason="cheating")
        elif c.get("place"):
            c["place"] -= sum(p < c["place"] for p in removed)


def statuses(league, events, roster):
    revoked = set(league.db.execute("SELECT race,team,turn FROM ladder_revocations WHERE rules=?",
                                    (league.race_rules(),)))
    now = time.time()
    starts = defaultdict(list)
    for event in reversed(events):
        if event.get("mode") == "trial":
            continue
        for car in event["cars"]:
            team = car["team"]
            if team not in roster or not car.get("grid") or car.get("reserve") or len(starts[team])>=WINDOW:
                continue
            rows = [i for i in evidence(car,event,league.folder) if (event["id"],team,i["turn"]) not in revoked]
            starts[team].append((event,dict(car,incidents=rows)))
    return {team:account_discipline(reversed(starts[team]),now) for team in roster}
