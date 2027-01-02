"""Offline commands for rank_cli. No HTTP, no token, only trusted local programs."""
from contextlib import closing
from functools import partial
import json
from pathlib import Path
import sqlite3

from arena import budget, core
from constructor import normalize
from game import IDS, GRIP19, RIGID, ROOT
from direct import DirectQ
from drivers.pack import TIERS
from race_formats import short_laps
from grand_prix import GrandPrix, LADDER_LAPS, LADDER_VERSION
from ladder import Ladder, equipment
from ladder_rules import LADDER_GRID
from workshop import DB, PRESETS

DRIVERS = ROOT/"drivers"
OPPONENTS = {"ai:aif1:"+Path(name).stem:DRIVERS/name for name in
             ("vector.py","attack.py","pace.py","reserve.py","cruise.py","starter.cpp","nova.cpp")}


PRACTICE = {"ai:aif1:"+name:DRIVERS/(name+".py") for name in ("free","feedback","passer")}
PRACTICE.update(dict.fromkeys(TIERS,DRIVERS/"pack.py"))


def local_test(args, save):
    opponents = PRACTICE if args.f1 else OPPONENTS
    ids = args.opp or [next(iter(opponents))]
    if len(set(ids))!=len(ids) or any(k not in opponents for k in ids):
        raise ValueError("请从同一模式的 opponents 中选择不同对手")
    if args.file.suffix.lower() not in (".cpp",".cc",".cxx",".py"):
        raise ValueError("本地试跑需要可信的 C++17 或 Python 源文件")
    if args.out and args.out.exists():
        raise FileExistsError(args.out)
    seed = args.seed or 1
    track = args.track or IDS[(seed-1)%len(IDS)]
    if track not in IDS:
        raise ValueError("未知天梯分站 "+track)
    design = PRESETS[0]
    if args.design:
        design = normalize(json.loads(args.design.read_text("utf-8-sig")))
    elif args.db:
        if not args.db.is_file():
            raise ValueError("找不到本地账本")
        with closing(Ladder(args.db,shared=args.f1)) as league:
            entry = league.roster().get(args.team or "AIF1")
            if not entry:
                raise ValueError("车队尚未报名，请指定已登记的 --team 或使用 --design")
            design = equipment(entry,track)
    slot = int(args.swap)
    names = [TIERS[key][0] if key in TIERS else key for key in ids]
    names.insert(slot,args.team or "player")
    if len(set(names))!=len(names):
        raise ValueError("车队名与对手重名")
    designs = [PRESETS[0]]*len(names)
    designs[slot] = design
    game = partial(GrandPrix, track=track, designs=designs, mode="short")
    if args.f1:
        # 复用计时和删圈判定，不产生发车表。 Reuse lap validation without creating a grid.
        game = partial(DirectQ,track=track,designs=designs,physics=RIGID,stage="Q")
    build = ROOT/"runs"/"rank-build"
    commands = [core.command_for(opponents[key],build)+([key] if key in TIERS else []) for key in ids]
    commands.insert(slot,core.command_for(args.file,build))
    result, doc = core.run_match(game, commands, names, seed, record="actions")
    rows = []
    for name,car,bot in zip(names,result["stats"]["cars"],result["bots"]):
        row = {k:car.get(k) for k in ("flag","classified","completed","stops","adjusted_time","reason")}
        rows.append(dict(row,name=name,dead=bot["dead"],faults=bot["faults"]))
    failed = result["match_wall_exceeded"] or any(r["dead"] or r["faults"] for r in rows)
    out = dict(game_id="aif1",local=True,track=track,seed=seed,seat=slot,rules=doc["header"]["rules"],
               status="error" if failed else "done",steps=result["turns"],seats=rows,score=result["score"],
               match_wall_exceeded=result["match_wall_exceeded"])
    if args.f1:
        timing = result["stats"]["qualifying"]
        out.pop("score")
        out.update(session="FP",ranked=False,physics=RIGID)
        seats = ids[:]
        seats.insert(slot,None)
        for i,row in enumerate(rows):
            if seats[i] in TIERS:
                row["bot_id"] = seats[i]
            best = timing["best_ms"][i]
            row.update(best_ms=best,rank=timing["order"].index(i)+1 if best is not None else None,
                       valid_laps=sum(not lap["deleted"] for lap in timing["attempts"][i]))
        out["diagnostics"] = result["bots"][slot]
    if args.out:
        out["replay"] = save(json.dumps(doc,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode(),args.out)
    return out


def page(items,args):
    start = (args.page-1)*args.page_size
    return items[start:start+args.page_size]


def participation(league,team):
    record = league.eligibility().get(team)
    if not record:
        return dict(state="active")
    return dict(state="suspended" if record["suspended"] else "active",discipline=record)


def ledger(args, league, save, output_path):
    team = args.team or "AIF1"
    if args.cmd=="submit":
        if args.note or args.force:
            raise ValueError("本地账本按程序和硬件自动判断版本，不支持 --note 或 --force")
        if args.bot_name and args.team and args.bot_name!=team:
            raise ValueError("本地 --bot-name 与 --team 必须一致")
        team = args.bot_name or team
        entry = league.register(team,args.file)
        return dict(local=True,**participation(league,team),bot_id=team,version_id=str(entry["version"]),**entry)
    if args.cmd in ("me","status"):
        entry = league.roster().get(team)
        vid = str(entry["version"]) if entry else None
        if args.cmd=="me":
            return dict(local=True,team=team,latest_version_id=vid,**(participation(league,team) if entry else {}),car=entry["design"]["car_name"] if entry else None)
        if not entry or args.version_id and args.version_id!=vid:
            raise ValueError("该车队没有匹配的现役版本")
        return dict(local=True,**participation(league,team),version_id=vid,revision=entry["revision"],bot_id=team)
    if args.cmd=="board":
        rows = league.standings()["standings"] if args.only!="official" else []
        entries = [dict(r,name=r["team"],bot_id=r["team"],games_played=r["races"]) for r in rows]
        if args.around_me:
            i = next((j for j,r in enumerate(entries) if r["team"]==team),None)
            if i is None:
                raise ValueError("本地车队未上榜")
            start = max(0,i-args.page_size//2)
            entries = entries[start:start+args.page_size]
        else:
            entries = page(entries,args)
        return dict(local=True,entries=entries)
    events = league.events()
    if args.cmd=="matches":
        filters = {t for t in (args.bot_id,team if args.mine else None) if t}
        selected = [e for e in reversed(events) if filters.issubset({c["team"] for c in e["cars"]})]
        return dict(local=True,matches=[dict(match_id=str(e["id"]),track=e["track"],
                    seats=[dict(name=c["team"],grid=c["grid"],place=c["place"],status=c["status"])
                           for c in sorted(e["cars"],key=lambda car:car["grid"] or 99)])
                    for e in page(selected,args)])
    if args.cmd=="replay":
        event = next((e for e in events if str(e["id"])==args.match_id),None)
        if event is None:
            raise ValueError("未找到本地比赛")
        return save(Path(event["file"]).read_bytes(),output_path(args))
    raise ValueError("不支持的本地命令")


def run(args, save, output_path):
    if args.cmd=="games":
        return dict(local=True,games=[dict(game_id="aif1",display_name="AIF1",seats_per_match=LADDER_GRID)])
    if args.cmd=="spec":
        return dict(local=True,game_id="aif1",physics=RIGID if args.f1 else GRIP19,rules=LADDER_VERSION,laps=LADDER_LAPS,
                    track_laps={k:short_laps(k) for k in IDS},tracks=IDS,seats_per_match=LADDER_GRID,limits=budget.policy(mode="short",seats=LADDER_GRID))
    if args.cmd=="opponents":
        pool = PRACTICE if args.f1 else OPPONENTS
        rows = [dict(bot_id=k,name=TIERS[k][0] if k in TIERS else p.stem) for k,p in pool.items()]
        return dict(local=True,opponents=[r for r in rows if args.q.casefold() in
                                         (r["bot_id"]+" "+r["name"]).casefold()])
    if args.cmd in ("logs","test-replay"):
        raise ValueError("本地试跑时用 -o 保存回放，本地账本不保留私密日志")
    db = args.db or DB
    try:
        if args.cmd=="test":
            return local_test(args,save)
        if not db.is_file():
            raise ValueError("找不到本地账本，请先用 aif1 build 登记赛车")
        with closing(Ladder(db,shared=args.f1)) as league:
            return ledger(args,league,save,output_path)
    except sqlite3.Error as exc:
        raise ValueError("本地账本读取失败 "+str(exc)) from exc
