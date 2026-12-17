"""Local constructor season ledger, engineering preview and standardized solo lap."""
from contextlib import closing
import json
from math import sqrt
from pathlib import Path
import re
import sqlite3

from constructor import BUILD_BUDGET, Machine, FIELDS, normalize
from game import Game, IDS, ROOT, DT, carry_over, CIRCUITS, DESIGN_RULES, FIRST_SEASON

DB = ROOT / "runs" / "constructors.sqlite3"
PRESETS = [normalize(json.loads((ROOT/"designs"/(name+".json")).read_text("utf-8")))
           for name in ("astra", "swift", "apex")]


def trial(design, track, reserve=0, carry=None):
    game = Game(1, IDS.index(track), [design], carry=[carry] if carry else None)
    c = game.cars[0]
    peak, temp, reduced = 0., 0., 0
    while not game.done and c["finish"] is None:
        obs = game.observe(0)
        safe = min(sqrt((v*.98)**2+54*max(0, k*obs["stride"]-15))
                   for k,v in enumerate(obs["limits"]))
        m = game.machines[0]
        push = (c["energy_kj"]-min(c["energy_kj"], m.draw*DT) >= reserve
                and c["v"] < 65 and safe > c["v"]+12)
        game.step({0: dict(v=min(96, safe), left=0., boost=int(push))})
        peak = max(peak, c["v"])
        temp = max(temp, c["temperature"])
        reduced += c["derate"] > 0
    gtime = game.result()["stats"]["cars"][0].get("adjusted_time",c["finish"])
    return dict(track=track, name=design["car_name"], finish=gtime, splits=c["splits"],
                peak=round(peak*3.6,1), temperature=round(temp,1), reduced=round(reduced*DT,1),
                slides=c["slides"], misses=c["misses"], carry=carry_over(c))


def quote(m, registered):
    if not registered:
        return dict(action="制造", price=m.cost, parts=list(FIELDS))
    parts = [part for part,fields in FIELDS.items() if any(
        not spec[-1] and m.design[part][key] != registered[part][key] for key,spec in fields.items())]
    return dict(action="升级" if parts else "调校", parts=parts, price=sum(m.costs[k] for k in parts))


def initial():
    return dict(revision=0, phase=0, calendar=list(IDS), budget=BUILD_BUDGET, upgrades=3, tests=100,
                registered=None, locked={}, last=None)


def update(state, action, machine, track, reserve):
    calendar = state["calendar"]
    if state["phase"] > len(calendar):
        raise ValueError("赛季已封存")
    if action == "advance":
        if not state["registered"]:
            raise ValueError("先制造赛车")
        if state["phase"]:
            state["locked"][calendar[state["phase"]-1]] = state["registered"]
        state["phase"] += 1
        state["tests"] = 20 if state["phase"] <= len(calendar) else 0
        state["last"] = None
    elif action in ("test","weekend"):
        debit = 2 if action == "weekend" else 1
        if state["tests"] < debit:
            raise ValueError("测试额度不足")
        if state["phase"] and track != calendar[state["phase"]-1]:
            raise ValueError("分站测试仅限本站")
        state["last"] = trial(machine.design, track, reserve)
        if action == "weekend":
            state["last"]["race"] = trial(machine.design, track, carry=state["last"]["carry"])
        state["tests"] -= debit
    elif action == "build":
        q = quote(machine, state["registered"])
        if q["price"] > state["budget"]:
            raise ValueError("剩余预算不足")
        if q["action"] == "升级":
            if not state["upgrades"]:
                raise ValueError("重大升级机会已用完")
            state["upgrades"] -= 1
        state["budget"] -= q["price"]
        state["registered"] = machine.design
    else:
        raise ValueError("未知操作")
    state["revision"] += 1


def transact(team, jobs, revision=None, db=DB):
    if not isinstance(team,str) or not re.fullmatch(r"[\w-]{1,24}", team):
        raise ValueError("车队名限 1–24 个汉字、字母、数字、下划线或短横线")
    if not 1 <= len(jobs) <= 100:
        raise ValueError("每批允许 1 至 100 项")
    db.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(db, timeout=30)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS ledger(team TEXT, revision INTEGER, event TEXT, "
                     "design TEXT, state TEXT, PRIMARY KEY(team,revision))")
        # 读取和扣款在同一事务中。 Serialize checks and debits across clients.
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT state FROM ledger WHERE team=? ORDER BY revision DESC LIMIT 1",
                           (team,)).fetchone()
        state = json.loads(row[0]) if row else initial()
        state.setdefault("calendar", list(FIRST_SEASON))
        if state["phase"] == 0:
            state["calendar"] = list(IDS)
        if revision is not None and revision != state["revision"]:
            raise ValueError("车队记录已更新，请重新加载")
        if sum({"test":1,"weekend":2}.get(j["action"],0) for j in jobs) > state["tests"]:
            raise ValueError("测试额度不足")
        answers = []
        for job in jobs:
            action, design = job["action"], job.get("design")
            reserve, track = job.get("reserve",0), job.get("track",IDS[0])
            if type(reserve) is not int or not 0 <= reserve <= 800:
                raise ValueError("留电量需为 0–800 kJ")
            if track not in IDS:
                raise ValueError("未知赛道")
            if design is None and action in ("build","tune","test","weekend"):
                raise ValueError("请提供设计稿")
            m = Machine(design if design is not None else state["registered"] or PRESETS[0])
            charge = quote(m, state["registered"])
            if action == "tune":
                if charge["action"] != "调校":
                    raise ValueError("tune 仅允许已制造赛车的免费调校，结构变动请使用 build")
                action = "build"
            if action != "preview":
                update(state, action, m, track, reserve)
                conn.execute("INSERT INTO ledger VALUES(?,?,?,?,?)",
                             (team, state["revision"], action, json.dumps(m.design), json.dumps(state)))
            answers.append(dict(design=m.design, card=m.card(), charge=charge,
                                quote=quote(m, state["registered"]),
                                result=state["last"] if action in ("test","weekend") else None))
    return dict(state=state, answers=answers)


def request(team, action="preview", design=None, track=IDS[0], revision=None, db=DB, reserve=0):
    job = dict(action=action,design=design,track=track,reserve=reserve)
    answer = transact(team,[job],revision if action != "preview" else None,db)
    return dict(state=answer["state"], **answer["answers"][0])


def frozen_grid(teams, n, track, db=None):
    if len(teams) != n:
        raise ValueError("每个座位需要一个 --team")
    db = DB if db is None else Path(db)
    if not db.is_file():
        raise ValueError(f"找不到车队账本 {db}")
    grid = []
    for team in teams:
        locked = request(team, db=db)["state"]["locked"]
        if track not in locked:
            raise ValueError(f"{team} 尚未封存 {track}")
        grid.append(locked[track])
    return grid


def schema():
    fields = {}
    for part,group in FIELDS.items():
        for key,(label,unit,low,high,step,base,tune) in group.items():
            fields[part+"."+key] = dict(label=label,unit=unit,min=low,max=high,step=step,
                                       default=base,setup=tune)
    return dict(rules=DESIGN_RULES,fields=fields,tracks=IDS,circuits=CIRCUITS,presets=["astra","swift","apex"],
                scores=["speed","launch","slow_corner","fast_corner","tyres","cooling"],
                limits=dict(budget=BUILD_BUDGET,preseason=100,per_track=20,upgrades=3,energy_kj=800))


if __name__ == "__main__":
    import sys
    try:
        msg = json.load(sys.stdin)
        if msg.get("schema"):
            out = schema()
        else:
            out = transact(msg["team"],msg["jobs"],msg.get("revision"),Path(msg["db"]) if msg.get("db") else DB)
        print(json.dumps(out))
    except (KeyError,TypeError,ValueError,OSError,sqlite3.Error) as exc:
        print(json.dumps(dict(error=str(exc))))
