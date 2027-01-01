"""Persistent, local-only AIF1 ladder. Only run trusted driver programs and databases."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from functools import partial
import gzip
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time
import uuid

from arena import core
from ers import DUAL_ZONE_VERSIONS
from constructor import FIELDS, Machine
from game import (Game, IDS, CIRCUITS, ROOT, GRIP19, RIGID, VEHICLE_MODEL, VEHICLE_3,
                  VEHICLE_4, VEHICLE_5, VEHICLE_6, PREVIOUS_VEHICLE, COUPLED_MODELS, carry_over, physics_for)
from race_control import CONSTRUCTOR
from race_formats import short_laps
from grand_prix import VERSION, OLD_VERSION, LADDER_VERSION, CONDUCT, race_class
from blue_pairs import BluePairs
from ladder_rules import GRID, board, championship, extra_tables, points, schedule, active_rows, fit, qualifying_grid
from workshop import DB, quote, request
from qualifying import COUNTBACK, FORMAT
from direct import DirectSprint, DirectRace, DirectQ, VERSION as DIRECT
import discipline
import weekend
import surface
from copy import deepcopy
from direct import ENERGY, RECHARGE


class StaleWeekend(ValueError):
    pass


VOID_COOLDOWN = 15*60


def dump(data):
    return json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def equipment(entry,track):
    return entry["setups"].get(track,entry["design"])


def ticket(entry,track):
    d = equipment(entry,track)
    setup = [float(d[p].get(k,spec[5])) for p,group in FIELDS.items() for k,spec in group.items() if spec[-1]]
    return dump([entry["version"],*setup])


def source(path):
    if path.suffix.lower() not in (".cpp",".cc",".cxx",".py"):
        raise ValueError("驾驶程序需要单文件 C++ 或 Python")
    contents = path.read_text("utf-8-sig")
    files = {"driver"+path.suffix.lower():contents}
    if path.suffix.lower()==".py" and re.search(r"(?m)^\s*(from pace import|import pace\b)",contents):
        files["pace.py"] = path.with_name("pace.py").read_text("utf-8-sig")
    if path.suffix.lower()==".py" and re.search(r"(?m)^\s*from free import Driver\b",contents):
        files["free.py"] = path.with_name("free.py").read_text("utf-8-sig")
    return files


def command(files,folder,build):
    folder.mkdir()
    for name,content in files.items():
        if name not in ("driver.cpp","driver.cc","driver.cxx","driver.py","pace.py","free.py"):
            raise ValueError("invalid program bundle")
        (folder/name).write_text(content,"utf-8")
    return core.command_for(next(folder/k for k in files if k.startswith("driver.")),build)


class Check(Game):
    def step(self,orders):
        result = super().step(orders)
        self.done = self.done or self.turn>=80
        return result


class OpeningProbe:
    # 只截取开场，沿用正式裁判的逐步预算。 Sample the opening under normal judge limits.
    def step(self,orders):
        frame = super().step(orders)
        self.done = self.done or self.turn>=self.limit
        return frame


class QualifyingProbe(OpeningProbe,DirectQ):
    limit = 160


class RaceProbe(OpeningProbe,DirectRace):
    limit = 240


def session_checks(cmd,design):
    rival = core.command_for(ROOT/"drivers"/"free.py", ROOT/"runs"/"rank-build")
    reports = []
    for label,cls,options in (("Q",QualifyingProbe,dict(stage="Q")),
                              ("race",RaceProbe,dict(mode="short"))):
        limit = cls.limit
        probe = partial(cls,track=IDS[0],designs=[design,design],physics=RIGID,**options)
        result,_ = core.run_match(probe,[cmd,rival],["candidate","free"],0,record=False)
        for bot in result["bots"]:
            if bot["dead"] or bot["faults"] or result["match_wall_exceeded"] or result["turns"]!=limit:
                raise ValueError(f"{label} 体检失败 {bot['name']} {bot['dead']} {bot['faults'][:1]}")
        b = result["bots"][0]
        reports.append(dict(session=label,steps=limit,cpu_clock=b["cpu_clock"],
                            total_cpu_ms=b["total_cpu_ms"],max_ms=b["max_ms"]))
    return reports


def preflight(cmd,design,classic=False,direct=False,physics=None):
    if not classic:
        physics = physics_for(direct,physics)
        result,_ = core.run_match(partial(DirectSprint if direct else Game,designs=[design],physics=physics),[cmd],["check"],0,record=False)
        b = result["bots"][0]
        if b["dead"] or b["faults"] or result["match_wall_exceeded"] or result["stats"]["cars"][0]["finish"] is None:
            raise ValueError(f"单圈准入未通过 {IDS[0]} {b['dead']} {b['faults'][:1]}")
        if direct and physics==RIGID:
            return session_checks(cmd,design)
        return
    for seed in range(min(2,len(IDS))):
        result,_ = core.run_match(partial(Check,designs=[design]),[cmd],["check"],seed,record=False)
        b = result["bots"][0]
        if b["dead"] or b["faults"] or result["match_wall_exceeded"]:
            raise ValueError(f"体检失败 {IDS[seed]} {b['dead']} {b['faults'][:1]}")


def status_of(car,dead):
    if car.get("flag")=="BLACK":
        return "DSQ"
    if dead or car["finish"] is None:
        return "DNF"
    return "OK" if car.get("classified",True) else "NC"


def peak_kmh(replay,seat,mode):
    if mode=="sprint":
        speed = max(frame["cars"][seat]["v"] for frame in replay["frames"])
    else:
        speed = replay["result"]["stats"]["peak"][seat]
    return round(3.6*speed,3)


def save_replay(folder,replay):
    path = folder/(uuid.uuid4().hex+".json.gz")
    with gzip.open(path,"xt",encoding="utf-8",compresslevel=2) as f:
        json.dump(replay,f,ensure_ascii=False,separators=(",",":"))
    return str(path)


def measured(track,commands,names,designs,carry,folder,mode="sprint",*,direct=False,
             weather=None,allowance=None,recharge=False,physics=None,weather_seed=None,vehicle_model=VEHICLE_MODEL,
             legacy_conduct=False):
    physics = physics_for(direct,physics)
    factory = partial(DirectRace,mode=mode) if direct else race_class(mode)
    if weather_seed is not None:
        from grip20.weather import WeatherRace
        factory = partial(WeatherRace,mode=mode,weather=weather,weather_seed=weather_seed)
    elif weather is not None:
        factory = partial(surface.SurfaceRace,mode=mode,weather=weather)
    if physics==RIGID:
        factory = partial(factory,vehicle_model=vehicle_model,review_version=1 if legacy_conduct else None)
    if recharge:
        factory = partial(factory,recharge=True)
    if allowance is not None:
        factory = partial(factory,allowance=allowance)
    game = partial(factory,designs=designs,carry=carry,track=track,physics=physics)
    for _ in range(2):
        result,replay = core.run_match(game,commands,names,IDS.index(track),record="actions" if mode=="short" else True)
        if not result["match_wall_exceeded"]:
            break
    else:
        raise weekend.VoidWeekend("两次触发全场墙钟时限，本场不计分")
    path = save_replay(folder,replay)
    records = {}
    for i,(name,c,b) in enumerate(zip(names,result["stats"]["cars"],result["bots"])):
        records[name] = dict(finish=None if b["dead"] else c["finish"],splits=c["splits"],
            slides=c["slides"],carry=carry_over(c),faults=len(b["faults"]),retired=b["dead"],
            flag=c.get("flag"),strikes=c.get("strikes",0),reason=c.get("reason"),
            peak_kmh=peak_kmh(replay,i,mode))
        if mode=="short" and physics==RIGID and not legacy_conduct:
            records[name]["incidents"] = discipline.incidents(result["stats"],i)
        if "penalty_s" in c:
            if "finish_adjustment_s" in c:
                records[name]["finish_adjustment_s"] = c["finish_adjustment_s"]
            records[name].update(penalty_s=c["penalty_s"],adjusted_time=c["adjusted_time"])
        if mode!="sprint":
            records[name].update({k:c[k] for k in ("completed","classified","lap_start","stops","best_lap","used")})
            records[name]["stints"] = result["stats"]["stints"][i]
    return records,str(path)


def season_entry(team,entry,calendar,sealed=None):
    setups = {}
    for track in calendar:
        d = equipment(entry,track) if sealed is None else sealed.get(track)
        if not d or quote(Machine(d),entry["design"])["parts"]:
            raise ValueError(f"{team} 需要使用相同硬件并提交 {track} 调校")
        setups[track] = d
    frozen = dict(entry,setups=setups)
    packages = {ticket(frozen,k) for k in calendar}
    if len(packages)>3:
        raise ValueError(f"{team} 全季最多三套调校，当前 {len(packages)} 套")
    return dict(revision=entry["revision"],setups=setups,packages=len(packages))


class Ladder:
    def __init__(self,path,*,classic=False,shared=None,legacy_shared=False,physics=None):
        if shared is None:
            shared = not (classic or legacy_shared)
        physics = physics_for(shared,physics)
        if physics not in (GRIP19,RIGID) or physics==RIGID and (not shared or classic or legacy_shared):
            raise ValueError("Grip-20 requires current shared direct driving")
        self.physics = physics
        self.path = Path(path).resolve()
        self.path.parent.mkdir(exist_ok=True,parents=True)
        self.folder = self.path.with_name(self.path.name+".races")
        self.folder.mkdir(exist_ok=True)
        self.db = sqlite3.connect(self.path,timeout=30)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, rules TEXT, team TEXT, data TEXT);
        CREATE INDEX IF NOT EXISTS entryTeam ON entries(rules,team,id);
        CREATE TABLE IF NOT EXISTS qualifications(rules TEXT,team TEXT,track TEXT,ticket TEXT,data TEXT,
          PRIMARY KEY(rules,team,track,ticket));
        CREATE TABLE IF NOT EXISTS races(id INTEGER PRIMARY KEY,rules TEXT,series TEXT,data TEXT);
        CREATE INDEX IF NOT EXISTS raceSeries ON races(rules,series,id);
        CREATE TABLE IF NOT EXISTS deferred_weekends(rules TEXT,track TEXT,revisions TEXT,retry_at REAL,
          PRIMARY KEY(rules,track,revisions));
        CREATE TABLE IF NOT EXISTS ladder_revocations(
          rules TEXT,race INTEGER,team TEXT,turn INTEGER,note TEXT,created TEXT,
          PRIMARY KEY(rules,race,team,turn));
        CREATE TABLE IF NOT EXISTS championships(rules TEXT,name TEXT,data TEXT,PRIMARY KEY(rules,name));
        CREATE TABLE IF NOT EXISTS circuits(rules TEXT,track TEXT,kind TEXT,geometry TEXT,PRIMARY KEY(rules,track));
        """)
        if physics==RIGID:
            self.db.execute("""CREATE TABLE IF NOT EXISTS weather_tickets(
                rules TEXT, position INTEGER, ticket TEXT NOT NULL, PRIMARY KEY(rules,position))""")
        self.shared = shared or legacy_shared
        self.direct = shared
        self.short_version = LADDER_VERSION
        self.legacy_timing = False
        self.legacy_dry = False
        self.energy = False
        self.recharge = False
        self.legacy_surface = False
        self.fixed_weather = False
        self.legacy_vehicle = False
        self.legacy_progress = False
        self.legacy_feedback = False
        self.legacy_grain = False
        self.legacy_thermal = False
        self.legacy_conduct = False
        self.weekend_version = FORMAT+"-"+DIRECT if shared else FORMAT
        if physics==RIGID:
            # One registration pool and locked cup namespace. New short
            # seasons have their own timing key and cups pin their model.
            self.weekend_version += "-"+physics+"-"+PREVIOUS_VEHICLE
        self.rules = VERSION+"-"+self.weekend_version if self.shared else CONSTRUCTOR if classic else VERSION
        # 同一周期内只追加地图，避免旧成绩套用新几何。 Cache only immutable circuit revisions.
        with self.db:
            for track,kind in CIRCUITS.items():
                raw = (ROOT/(track+".json")).read_text("utf-8-sig")
                key = self.rules,track
                lookup = "SELECT kind,geometry FROM circuits WHERE rules=? AND track=?"
                row = self.db.execute(lookup,key).fetchone()
                if row is None:
                    # 并发首开时校验先提交的赛道。 Validate the winner of a concurrent first open.
                    inserted = self.db.execute("INSERT INTO circuits VALUES(?,?,?,?) "
                                               "ON CONFLICT(rules,track) DO NOTHING",(*key,kind,raw))
                    if inserted.rowcount:
                        continue
                    row = self.db.execute(lookup,key).fetchone()
                if row!=(kind,raw) and (row[0]!=kind or json.loads(row[1])!=json.loads(raw)):
                    raise ValueError(f"{track} 已有记录，改变赛道请用新 ID 或新规则周期")
            known = {k for k, in self.db.execute("SELECT track FROM circuits WHERE rules=?",(self.rules,))}
            if known-set(IDS):
                raise ValueError("赛道目录缺少已有赛道")

    def close(self):
        self.db.close()

    def roster(self,*,six=False):
        data = self.db.execute("""SELECT team,id,data FROM entries WHERE id IN
            (SELECT MAX(id) FROM entries WHERE rules=? GROUP BY team) ORDER BY team""",(OLD_VERSION if six else self.rules,))
        out = {}
        for t,num,raw in data:
            e = json.loads(raw)
            e["revision"] = num
            e["tickets"] = {k:ticket(e,k) for k in IDS}
            out[t]=e
        return out

    def register(self,team,driver=None,track=None):
        current = request(team,db=self.path)["state"]
        d = current["registered"]
        if not d:
            raise ValueError("请先通过 build 登记赛车")
        # A previous rules cycle may have priced the same components lower.
        machine = Machine(d)
        if machine.cost>100_000_000:
            raise ValueError("按现行价格整车超过一亿预算，请重新选车")
        roster = self.roster()
        old = roster.get(team)
        if not old and not driver:
            raise ValueError("首次报名需提供 --driver")
        files = source(driver) if driver else old["files"]
        changed = not old or files!=old["files"] or quote(machine,old["design"])["parts"]
        if track and changed:
            raise ValueError("先登记驾驶程序及硬件，再提交分站调校")
        v = (old["version"] if old else 0)+int(bool(changed))
        hint = 1500
        if changed:
            if old:
                hint = next(r["rating"] for r in board(self.events(),roster,CIRCUITS,False) if r["team"]==team)
            with tempfile.TemporaryDirectory() as tmp:
                checks = preflight(command(files,Path(tmp)/"probe",self.folder/"build"),d,self.rules==CONSTRUCTOR,self.direct,self.physics)
        else:
            hint = old["hint"]
        entry = dict(version=v,design=old["design"] if track else d,files=files,
                     setups={} if changed else old["setups"].copy(),hint=hint)
        if track:
            entry["setups"][track] = d
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            # 预检期间两份记录都可能更新。 Recheck both revisions after preflight.
            latest, workshop = self.db.execute("""
                SELECT (SELECT MAX(id) FROM entries WHERE rules=? AND team=?),
                       (SELECT MAX(revision) FROM ledger WHERE team=?)
            """,(self.rules,team,team)).fetchone()
            if latest != (old["revision"] if old else None):
                raise ValueError("报名版本已变化，请重试")
            if workshop != current["revision"]:
                raise ValueError("车队记录已更新，请重试")
            if old and all(entry[k]==old[k] for k in entry):
                return dict(team=team,version=v,revision=old["revision"],change="unchanged")
            entry["created"] = now()
            rev = self.db.execute("INSERT INTO entries(rules,team,data) VALUES(?,?,?)",
                                  (self.rules,team,dump(entry))).lastrowid
        response = dict(team=team,version=v,revision=rev,change="version" if changed else "setup",track=track)
        if changed and checks:
            response["preflight"] = checks
        return response

    def ladder_model(self):
        if self.fixed_weather or self.legacy_vehicle:
            return None  # Events predate per-event vehicle markers.
        if self.legacy_progress:
            return VEHICLE_3
        if self.legacy_feedback:
            return VEHICLE_4
        if self.legacy_grain:
            return VEHICLE_5
        return VEHICLE_6 if self.legacy_thermal else VEHICLE_MODEL

    def ladder_conduct(self):
        if self.physics==RIGID and self.ladder_model()==VEHICLE_MODEL and not self.legacy_conduct:
            return CONDUCT
        return None

    def race_rules(self,series="",six=False):
        if six:
            return OLD_VERSION
        if self.shared:
            timing = "-"+COUNTBACK if self.direct and not self.legacy_timing else ""
            if timing and not self.legacy_dry:
                if self.physics==RIGID and not self.fixed_weather:
                    from grip20.season import LADDER
                    timing += "-"+LADDER
                    model = self.ladder_model()
                    if model:
                        timing += "-"+model
                    if self.ladder_conduct():
                        timing += "-"+CONDUCT
                else:
                    timing += "-"+(surface.LEGACY if self.legacy_surface else surface.VERSION)
                if self.recharge:
                    timing += "-recharge-1"
                if self.energy:
                    timing += "-"+ENERGY
            return self.rules if series else self.short_version+"-"+self.weekend_version+timing
        return self.rules if series or self.rules in (CONSTRUCTOR,"constructor-6") else self.short_version

    def events(self,series="",*,six=False):
        return [dict(json.loads(raw),id=num) for num,raw in self.db.execute(
            "SELECT id,data FROM races WHERE rules=? AND series=? ORDER BY id",(self.race_rules(series,six),series))]

    def qualifying(self,t,e,k,cmd):
        key = self.rules,t,k,self.physics+"/"+ticket(e,k)
        row = self.db.execute("SELECT data FROM qualifications WHERE rules=? AND team=? AND track=? AND ticket=?",key).fetchone()
        if row:
            data = json.loads(row[0])
            if Path(data["file"]).is_file():
                return data,True
        records,file = measured(k,[cmd],[t],[equipment(e,k)],None,self.folder)
        data = dict(records[t],file=file)
        if data["finish"] is not None and not data["faults"]:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO qualifications VALUES(?,?,?,?,?)",(*key,dump(data)))
        return data,False

    def weather_ticket(self,prior):
        """Lock a fresh draw before qualifying, including across process restarts."""
        from grip20 import season
        row = self.race_rules(),prior
        query = "SELECT ticket FROM weather_tickets WHERE rules=? AND position=?"
        existing = self.db.execute(query,row).fetchone()
        if existing:
            return existing[0]
        with self.db:
            self.db.execute("INSERT INTO weather_tickets VALUES(?,?,?) "
                            "ON CONFLICT(rules,position) DO NOTHING",(*row,season.create()))
            return self.db.execute(query,row).fetchone()[0]

    def weekend(self,plan,roster,series,prior):
        mode = "sprint" if self.rules==CONSTRUCTOR else ("gp" if series else "short")
        if not series and plan.get("mode")!="trial" and self.ladder_conduct():
            states = self.eligibility()
            if any(states[t]["suspended"] for t in plan["teams"]):
                raise StaleWeekend("参赛车手已暂停天梯匹配")
        energy = self.energy and self.direct and mode=="short"
        allowance = None
        weather_ticket = None
        model = VEHICLE_MODEL
        conduct = self.ladder_conduct()
        if self.physics==RIGID and mode=="gp":
            model = plan.get("vehicle_model",PREVIOUS_VEHICLE)
            conduct = plan.get("stewarding")
            if conduct is not None and (conduct!=CONDUCT or model!=VEHICLE_MODEL):
                raise ValueError("invalid locked stewarding rules")
        if self.direct and mode=="short":
            if self.physics==RIGID:
                if self.fixed_weather:
                    raise ValueError("fixed Grip-20 weather ladder is read-only")
                if not conduct:
                    raise ValueError("previous Grip-20 ladder is read-only")
                from grip20 import season
                weather_ticket = self.weather_ticket(prior)
                conditions = season.ladder_draw(prior,weather_ticket)
            else:
                conditions = surface.draw(prior)
        else:
            conditions = plan.get("surface",{})
        k = plan["track"]
        teams = plan["teams"]
        # 一次封存，按车队重排。 Keep the same setup through qualifying and grid drops.
        locked = {t:deepcopy(equipment(roster[t],k)) for t in teams}
        q,commands,entries = {},{},{}
        with tempfile.TemporaryDirectory() as tmp:
            for i,t in enumerate(teams):
                e = roster[t]
                cmd = command(e["files"],Path(tmp)/str(i),self.folder/"build")
                commands[t]=cmd
            if self.shared:
                report = weekend.qualify(k,mode,[commands[t] for t in teams],teams,
                    [locked[t] for t in teams],prior,partial(save_replay,self.folder),direct=self.direct,energy=energy,
                    physics=self.physics,vehicle_model=model)
                grid = [teams[i] for i in report["grid"]]
                if energy:
                    allowance = [report["entries"][i]["allowance_kj"] for i in report["grid"]]
                for row in report["entries"]:
                    q[row["driver"]] = dict(finish=None if row["best_ms"] is None else row["best_ms"]/1000,
                                            file=row["file"],faults=row["q_faults"])
            for t in teams:
                e = roster[t]
                hit = False
                if not self.shared:
                    q[t],hit = self.qualifying(t,e,k,commands[t])
                entries[t]=dict(team=t,version=e["version"],revision=e["revision"],ticket=ticket(e,k),
                    car=locked[t]["car_name"],qualifying=q[t].get("adjusted_time",q[t]["finish"]) if q[t]["finish"] is not None else None,q_file=q[t]["file"],
                    cached=hit,q_faults=q[t]["faults"],grid=None,finish=None,slides=0,status="DNS")
            if not self.shared:
                grid = qualifying_grid(q,IDS.index(k))
                if not grid:
                    raise ValueError("全员未通过排位，没有有效比赛")
            results,replay = measured(k,[commands[t] for t in grid],grid,[locked[t] for t in grid],
                                      None if self.shared else [q[t]["carry"] for t in grid],self.folder,mode,direct=self.direct,
                                      weather=conditions.get("weather"),allowance=allowance,
                                      recharge=self.recharge and mode=="short",physics=self.physics,
                                      vehicle_model=model,legacy_conduct=conduct is None,
                                      **({"weather_seed":conditions["seed"]} if "seed" in conditions else {}))
            for slot,t in enumerate(grid,1):
                result = results[t]
                status = status_of(result,result["retired"])
                entries[t].update(result,grid=slot,status=status)
        event = dict(track=k,kind=CIRCUITS[k],mode=plan["mode"],distance=mode,time=now(),cars=points(list(entries.values()),mode),
                     file=replay)
        if self.recharge and mode=="short":
            event["lap_recharge_kj"] = RECHARGE
        if energy:
            event["energy_rule"] = ENERGY
        if conditions:
            event["surface"] = conditions
        if self.physics==RIGID and model!=PREVIOUS_VEHICLE:
            event["vehicle_model"] = model
        if conduct:
            event["stewarding"] = conduct
        if weather_ticket is not None:
            event["weather_ticket"] = weather_ticket
        for key in ("weather_draw","weather_reveal"):
            if key in plan:
                event[key] = plan[key]
        if mode=="short":
            event["laps"] = short_laps(k)
        if self.shared:
            event["qualifying"] = report
        # 结算时再核对快照，避免两个调度进程重复记分。 Reject stale concurrent race commits.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            count = self.db.execute("SELECT COUNT(*) FROM races WHERE rules=? AND series=?",
                                    (self.race_rules(series),series)).fetchone()[0]
            active = self.roster()
            frozen = self.shared and series
            if count!=prior or (not frozen and any(active[t]["revision"]!=roster[t]["revision"] for t in teams)):
                raise StaleWeekend("报名或赛程在比赛期间发生变化，本场未计分")
            num = self.db.execute("INSERT INTO races(rules,series,data) VALUES(?,?,?)",
                                  (self.race_rules(series),series,dump(event))).lastrowid
        return dict(event,id=num)

    def eligibility(self,events=None,roster=None):
        if not self.ladder_conduct():
            return {}
        return discipline.statuses(self,self.events() if events is None else events,
                                   self.roster() if roster is None else roster)

    def revoke(self,race,team,turn,note):
        if not note.strip():
            raise ValueError("需要复核说明")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            event = next((e for e in self.events() if e["id"]==race),None)
            car = next((c for c in event["cars"] if c["team"]==team),None) if event else None
            if not self.ladder_conduct() or not car or not car.get("grid") or not any(
                    r["turn"]==turn for r in discipline.evidence(car,event,self.folder)):
                raise ValueError("未找到对应的天梯判罚")
            self.db.execute("INSERT OR IGNORE INTO ladder_revocations VALUES(?,?,?,?,?,?)",
                            (self.race_rules(),race,team,turn,note.strip(),now()))
            return self.eligibility()[team]

    def standings(self,samples=0,*,six=False):
        events,roster = self.events(six=six),self.roster(six=six)
        table = board(events,roster,CIRCUITS,samples=samples)
        states = {} if six else self.eligibility(events,roster)
        for row in table:
            if row["team"] in states:
                row["discipline"] = states[row["team"]]
        return dict(rules=self.race_rules(six=six),circuits=CIRCUITS,races=len(events),updated=now(),
                    standings=table,**extra_tables(events,roster))

    def next_plan(self,events,roster,new_only):
        rows = self.db.execute("SELECT track,revisions FROM deferred_weekends WHERE rules=? AND retry_at>?",
                               (self.race_rules(),time.time()))
        deferred = {(track,tuple(json.loads(revisions))) for track,revisions in rows}
        states = self.eligibility(events,roster) if events else {}
        roster = {t:e for t,e in roster.items() if not states.get(t,{}).get("suspended")}
        return schedule(events,roster,CIRCUITS,classic=self.rules==CONSTRUCTOR,new_only=new_only,deferred=deferred)

    def run(self,count,*,new_only=False):
        races=[]
        for _ in range(count):
            events,roster = self.events(),self.roster()
            plan = self.next_plan(events,roster,new_only)
            if not plan:
                break
            try:
                races.append(self.weekend(plan,roster,"",len(events)))
            except weekend.VoidWeekend:
                # 作废只临时跳过原阵容，不占用正式场次。 Defer only this exact field without scoring it.
                revisions = sorted(roster[t]["revision"] for t in plan["teams"])
                now_s = time.time()
                with self.db:
                    self.db.execute("DELETE FROM deferred_weekends WHERE retry_at<=?",(now_s,))
                    self.db.execute("INSERT OR REPLACE INTO deferred_weekends VALUES(?,?,?,?)",
                                    (self.race_rules(),plan["track"],dump(revisions),now_s+VOID_COOLDOWN))
                raise
        return dict(completed=len(races),exhausted=len(races)<count,events=races,board=self.standings())

    def cup_config(self,name):
        row = self.db.execute("SELECT data FROM championships WHERE rules=? AND name=?",
                              (self.rules,name)).fetchone()
        return json.loads(row[0]) if row else {}

    def weather_key(self,name):
        return self.cup_config(name).get("weather_key")

    def audit(self,name="",*,six=False):
        events = self.events(name,six=six)
        if self.physics!=RIGID:
            return audit(events)
        from grip20 import season
        if name:
            config = self.cup_config(name)
            check_vehicle(events,config.get("vehicle_model"))
            check_conduct(events,config.get("stewarding"))
            policy = config.get("weather_policy",season.LEGACY_CUP)
            key = config.get("weather_key")
            if not key and ("weather_policy" in config or any("weather_draw" in e for e in events)):
                raise ValueError("missing locked season weather key")
            return audit(events,weather_key=key,weather_policy=policy,calendar=config.get("calendar",IDS))
        check_vehicle(events,self.ladder_model())
        check_conduct(events,self.ladder_conduct())
        if not self.fixed_weather:
            tickets = dict(self.db.execute("SELECT position,ticket FROM weather_tickets WHERE rules=?",
                                           (self.race_rules(),)))
            for i,event in enumerate(events):
                if (i not in tickets or event.get("weather_ticket")!=tickets[i]
                        or event.get("qualifying",{}).get("seed")!=i):
                    raise ValueError("missing or altered ladder weather ticket")
        return audit(events)

    def cup(self,name,count,sealed,*,season_weather=False):
        if season_weather and (self.physics!=RIGID or not self.shared):
            raise ValueError("season weather requires Grip-20 shared qualifying")
        if not re.fullmatch(r"[\w-]{1,40}",name):
            raise ValueError("赛季名称限 1 到 40 个文字、数字、短横线或下划线")
        config = self.cup_config(name)
        if config:
            if season_weather and "weather_key" not in config:
                raise ValueError("season already locked without weather")
            if sealed and not config["sealed"]:
                raise ValueError("本赛季已经按报名制启动")
        elif not count:
            raise ValueError("找不到赛季")
        else:
            roster = self.roster()
            if self.shared:
                if len(roster)<2:
                    raise ValueError("至少需要两支车队")
                seeds = sorted(roster)
                if len(seeds)>22:
                    seeds = [r["team"] for r in self.standings()["standings"] if not r["provisional"]][:22]
                    if len(seeds)<22:
                        raise ValueError("不足 22 支转正车队，请继续天梯匹配")
                frozen = {t:season_entry(t,roster[t],IDS,
                          request(t,db=self.path)["state"]["locked"] if sealed else None) for t in seeds}
                config = dict(seeds=seeds,deciders=[],frozen=frozen)
            else:
                config = admission(self.events(),roster,CIRCUITS)
            config.update(calendar=list(IDS),sealed=sealed)
            if self.physics==RIGID:
                from grip20 import season
                config.update(weather_key=season.create(),weather_policy=season.CUP,vehicle_model=VEHICLE_MODEL,
                              stewarding=CONDUCT)
            with self.db:
                self.db.execute("INSERT INTO championships VALUES(?,?,?)",(self.rules,name,dump(config)))
        events = self.events(name)
        if self.physics==RIGID:
            check_vehicle(events,config.get("vehicle_model"))
            check_conduct(events,config.get("stewarding"))
        key = config.pop("weather_key",None)
        if key is None and ("weather_policy" in config or any("weather_draw" in e for e in events)):
            raise ValueError("missing locked season weather key")
        if key is not None:
            from grip20 import season
            policy = config.pop("weather_policy",season.LEGACY_CUP)
            season.validate(events,config["calendar"],key,policy)
            config["weather_draw"],wet_rounds = season.draw(config["calendar"],key,policy)
        previous = len(events)
        while True:
            playoff = [e for e in events if e["mode"]=="playoff"]
            rounds = [e for e in events if e["mode"]=="grand_prix"]
            entrants = config["seeds"]
            deciders = config["deciders"]
            if len(playoff)<len(deciders):
                mode,track,teams = "playoff",deciders[len(playoff)],entrants[4:12]
                finalists = None
            else:
                finalists = entrants if self.shared else entrants[:GRID]
                if deciders:
                    order = {r["team"]:(-r["points"],*[-x for x in r["places"]]) for r in championship(playoff)}
                    finalists = entrants[:4]+sorted(entrants[4:12],key=order.get)[:4]
                if len(rounds)==len(config["calendar"]):
                    break
                mode,track,teams = "grand_prix",config["calendar"][len(rounds)],finalists
            if len(events)-previous>=count:
                break
            if self.shared:
                roster = {}
                for t,snapshot in config["frozen"].items():
                    rev = snapshot["revision"]
                    row = self.db.execute("SELECT data FROM entries WHERE id=? AND team=? AND rules=?",
                                          (rev,t,self.rules)).fetchone()
                    roster[t] = dict(json.loads(row[0]),revision=rev,setups=snapshot["setups"])
            else:
                roster = self.roster()
            if not self.shared and config["sealed"] and mode=="grand_prix":
                for t in teams:
                    design = request(t,db=self.path)["state"]["locked"].get(track)
                    if not design or quote(Machine(design),roster[t]["design"])["parts"]:
                        raise ValueError(f"{t} 需要封存 {track} 并登记相同硬件")
                    roster[t]["setups"][track] = design
            plan = dict(mode=mode,track=track,teams=teams)
            if "vehicle_model" in config:
                plan["vehicle_model"] = config["vehicle_model"]
            if "stewarding" in config:
                plan["stewarding"] = config["stewarding"]
            if key is not None:
                plan["weather_draw"] = config["weather_draw"]
                conditions = season.conditions(wet_rounds,track,policy)
                if conditions is not None:
                    plan["surface"] = conditions
                if len(events)+1==len(config["calendar"]):
                    plan["weather_reveal"] = key
            events.append(self.weekend(plan,roster,name,len(events)))
        if key is not None and len(rounds)==len(config["calendar"]):
            config["weather_reveal"] = key
        if self.shared:
            config["packages"] = {t:s["packages"] for t,s in config.pop("frozen").items()}
        return dict(name=name,**config,finalists=finalists,played=len(rounds),
                    complete=len(rounds)==len(config["calendar"]),standings=championship(rounds),
                    playoff=championship(playoff),events=events,**extra_tables(rounds))


def admission(events,roster,catalog):
    if len(roster)<2:
        raise ValueError("至少需要两支车队")
    if len(roster)<=GRID:
        return dict(seeds=sorted(roster),deciders=[])
    table = board(events,roster,catalog,False)
    seeds = [r["team"] for r in table if not r["provisional"]]
    if len(seeds)<GRID:
        raise ValueError("不足八支转正车队，请继续天梯匹配")
    rows = list(active_rows(events,roster))
    unstable = False
    if len(seeds)>GRID:
        for track in catalog:
            ratings = fit([r for r in rows if r["track"]!=track],roster)
            if min(ratings[t] for t in seeds[:GRID])<=max(ratings[t] for t in seeds[GRID:])+1e-7:
                unstable = True
                break
    deciders = []
    if unstable:
        for kind in ("speed","technical"):
            options = [k for k in catalog if catalog[k]==kind and k not in deciders]
            if options:
                deciders.append(options[0])
        deciders = list(dict.fromkeys(deciders+list(catalog)))[:2]
    return dict(seeds=seeds,deciders=deciders)


def check_vehicle(events,expected):
    if expected not in (None,*COUPLED_MODELS) or any(e.get("vehicle_model")!=expected for e in events):
        raise ValueError("vehicle model does not match the locked rules")


def check_conduct(events,expected):
    if expected not in (None,CONDUCT) or any(e.get("stewarding")!=expected for e in events):
        raise ValueError("stewarding does not match the locked rules")


def audit_grid(event,race,read):
    report = event["qualifying"]
    names = [row["driver"] for row in report["entries"]]
    if len(set(names))!=len(names) or sorted(names)!=sorted(race["names"]) or race["header"].get("carry") is not None:
        raise ValueError("共享排位阵容或重置状态不符")
    cars = dict(zip(race["names"],race["header"]["designs"]))
    sessions = iter(report["sessions"])
    tyre_formats = set()

    def run(stage,entrants,fallback):
        session = next(sessions,None)
        if not session:
            raise ValueError("排位阶段缺失")
        replay = read(session["file"])
        q = replay["result"]["stats"]["qualifying"]
        rules = replay["header"]["qualifying"]
        free = rules.get("starting_tyres") == "free"
        marked = "tyre_snapshot" in rules
        if "starting_tyres" in rules and (not free or marked or "best_tyres" in q):
            raise ValueError("inconsistent qualifying tyre rules")
        tyre_formats.add((free, marked, "best_tyres" in q))
        # Both weather ladders were introduced after short Q switched to countback.
        if replay["header"].get("vehicle_model")!=race["header"].get("vehicle_model"):
            raise ValueError("qualifying uses a different vehicle model")
        if "surface" in replay["header"]:
            raise ValueError("qualifying must be dry")
        if ("surface" in race["header"] and race["header"].get("mode")=="short"
                and replay["header"]["qualifying"].get("tie_break")!=COUNTBACK):
            raise ValueError("weather weekend requires countback qualifying")
        return replay,session["file"]

    expected = weekend.weekend(event["track"],event["distance"],names,[cars[t] for t in names],report["seed"],run,
                                direct=race["header"].get("driving")==DIRECT,energy="energy_rule" in event,
                                physics=race["header"]["physics"])
    if "energy_rule" in event:
        start = [expected["entries"][i]["allowance_kj"] for i in expected["grid"]]
        if event["energy_rule"]!=ENERGY or race["header"].get("energy_rule")!=dict(version=ENERGY,start_kj=start):
            raise ValueError("race energy does not match qualifying")
    if len(tyre_formats) != 1:
        raise ValueError("inconsistent qualifying tyre rules")
    free, marked, snapshots = tyre_formats.pop()
    if not free and not snapshots and (marked or race["header"].get("ers",{}).get("version") in DUAL_ZONE_VERSIONS):
        raise ValueError("missing qualifying tyre snapshots")
    locked = weekend.locked_q_tyres(expected, legacy_grid=not marked) if snapshots else None
    rule = dict(version=weekend.Q_TYRE_RULE, tyres=locked) if locked else None
    if race["header"].get("q_tyre_rule") != rule:
        raise ValueError("race starting tyres do not match qualifying")
    if report!=expected or [names[i] for i in expected["grid"]]!=race["names"]:
        raise ValueError("共享排位发车顺序不符")
    by_team = {c["team"]:c for c in event["cars"]}
    for row in expected["entries"]:
        c = by_team[row["driver"]]
        seconds = None if row["best_ms"] is None else row["best_ms"]/1000
        if (c["qualifying"]!=seconds or c["q_faults"]!=row["q_faults"] or c["q_file"]!=row["file"]
                or c["cached"] or not c["grid"]):
            raise ValueError("共享排位成绩不符")


def audit(events,*,weather_key=None,weather_policy=None,calendar=IDS):
    from verify import verify
    events = list(events)
    if weather_key is not None or any("weather_draw" in e or "weather_reveal" in e for e in events):
        from grip20 import season
        season.validate(events,calendar,weather_key,weather_policy)
    count = ticks = 0
    def read(path):
        nonlocal count,ticks
        with gzip.open(path,"rt",encoding="utf-8") as f:
            replay = json.load(f)
        if "nomination" in replay["header"]:
            raise ValueError("天梯不接受实验干胎配方")
        if "tread" in replay["header"]:
            raise ValueError("天梯不接受实验排水规则")
        if "aero_model" in replay["header"]:
            raise ValueError("天梯不接受试验气动规则回放")
        ticks += verify(replay)
        count += 1
        return replay
    for event in events:
        race = read(event["file"])
        # Older events predate the per-event marker and may have a v1
        # or v2 replay. Dynamic weather was first supported on vehicle-2.
        model = race["header"].get("vehicle_model")
        if (event.get("vehicle_model") or model in COUPLED_MODELS) and event.get("vehicle_model")!=model:
            raise ValueError("vehicle replay mismatch")
        current = race["header"].get("stewarding")==CONDUCT
        if (event.get("stewarding")!=(CONDUCT if current else None)
                or race["header"].get("pair_review")!=(1 if current else None)
                or race["header"].get("blue_collision")!=(BluePairs.version if current else None)):
            raise ValueError("stewarding replay mismatch")
        mode = race["header"].get("mode","sprint")
        if ("energy_rule" in event)!=("energy_rule" in race["header"]) or ("energy_rule" in event and "qualifying" not in event):
            raise ValueError("missing energy weekend")
        if event.get("lap_recharge_kj")!=race["header"].get("lap_recharge_kj"):
            raise ValueError("recharge rule mismatch")
        if "weather_draw" in event:
            if (mode!="gp" or "qualifying" not in event or model!=event.get("vehicle_model",PREVIOUS_VEHICLE)
                    or race["header"].get("surface")!=event.get("surface")):
                raise ValueError("season weather replay mismatch")
        elif "weather_ticket" in event:
            from grip20 import season
            seed = event.get("qualifying",{}).get("seed")
            if (mode!="short" or race["header"].get("physics")!=RIGID
                    or model!=event.get("vehicle_model",PREVIOUS_VEHICLE)
                    or event.get("surface")!=season.ladder_draw(seed,event["weather_ticket"])
                    or race["header"].get("surface")!=event["surface"]):
                raise ValueError("ladder weather draw mismatch")
        elif "surface" in event or "surface" in race["header"]:
            seed = event.get("qualifying",{}).get("seed")
            version = race["header"].get("surface",{}).get("version")
            if (type(seed)!=int or version not in (surface.LEGACY,surface.VERSION)
                    or event.get("surface")!=surface.draw(seed,version)
                    or event["surface"]!=race["header"].get("surface")):
                raise ValueError("weather draw mismatch")
        if event.get("distance","sprint")!=mode:
            raise ValueError("正赛距离不符")
        if mode=="short" and event.get("laps",6)!=race["header"]["laps"]:
            raise ValueError("天梯圈数不符")
        if mode!="sprint" and (mode=="gp")!=(event["mode"] in ("grand_prix","playoff")):
            raise ValueError("赛制与正赛距离不符")
        grid = sorted((c for c in event["cars"] if c["grid"]),key=lambda c:c["grid"])
        if [c["grid"] for c in grid] != list(range(1, len(grid)+1)):
            raise ValueError("发车位重复或缺失")
        if race["names"]!=[c["team"] for c in grid] or race["header"]["track"]!=event["track"]:
            raise ValueError("正赛阵容或赛道不符")
        if event["kind"]!=CIRCUITS[event["track"]]:
            raise ValueError("赛道类别不符")
        shared = "qualifying" in event
        if shared:
            audit_grid(event,race,read)
        else:
            qualifying = {}
            for c in event["cars"]:
                q = read(c["q_file"])
                if (q["names"]!=[c["team"]] or q["header"]["track"]!=event["track"]
                        or q["header"]["physics"]!=race["header"]["physics"]):
                    raise ValueError("排位身份、赛道或物理版本不符")
                if q["header"].get("mode") or q["header"].get("carry") is not None:
                    raise ValueError("排位必须使用冷车单圈")
                car = q["result"]["stats"]["cars"][0]
                driver = q["result"]["bots"][0]
                if driver["name"]!=c["team"] or c["q_faults"]!=len(driver["faults"]):
                    raise ValueError("排位车手或故障记录不符")
                finish = None if driver["dead"] else car.get("adjusted_time",car["finish"])
                qualifying[c["team"]] = dict(finish=finish,splits=car["splits"])
                if finish!=c["qualifying"] or (finish is None)!=(c["grid"] is None):
                    raise ValueError("排位成绩不符")
                if not c["grid"] and (c["status"]!="DNS" or c.get("classified") or c["finish"] is not None):
                    raise ValueError("未发车选手不能计分")
                if c["grid"]:
                    i = c["grid"]-1
                    if (q["header"]["designs"][0]!=race["header"]["designs"][i]
                            or carry_over(car)!=race["header"]["carry"][i]):
                        raise ValueError("正赛设计或继承状态不符")
            if len(qualifying)!=len(event["cars"]) or qualifying_grid(qualifying,IDS.index(event["track"]))!=race["names"]:
                raise ValueError("排位发车顺序不符")
        for c in grid:
            i = c["grid"]-1
            final = race["result"]["stats"]["cars"][i]
            if "incidents" in c and c["incidents"] != discipline.incidents(race["result"]["stats"],i):
                raise ValueError("天梯判罚记录与回放不符")
            bot = race["result"]["bots"][i]
            if (bot["name"] != c["team"] or c["retired"] != bot["dead"]
                    or c["status"] != status_of(final, bot["dead"])
                    or c["faults"] != len(bot["faults"]) or c["slides"] != final["slides"]
                    or c["splits"] != final["splits"] or c["peak_kmh"]!=peak_kmh(race,i,mode)):
                raise ValueError("正赛车手、状态或分段记录不符")
            if mode!="sprint":
                if (any(final[k]!=c[k] for k in ("completed","classified","lap_start","stops","best_lap","used"))
                        or c["stints"]!=race["result"]["stats"]["stints"][i]):
                    raise ValueError("正赛圈数或轮胎记录不符")
            time_s = final["finish"]
            if any(final.get(k)!=c.get(k) for k in ("penalty_s","finish_adjustment_s","adjusted_time")):
                raise ValueError("正赛罚时或罚后时间不符")
            if "flag" in final and (any(final[k] != c.get(k) for k in ("flag","strikes","reason"))
                                    or (c["status"]=="DSQ") != (final["flag"]=="BLACK")):
                raise ValueError("正赛旗语不符")
            if (None if race["result"]["bots"][i]["dead"] else time_s)!=c["finish"]:
                raise ValueError("正赛成绩不符")
        legacy = "finish_required" not in race["header"]
        if points([c.copy() for c in event["cars"]],mode,legacy_classification=legacy)!=event["cars"]:
            raise ValueError("积分不符")
    return dict(events=len(events),replays=count,ticks=ticks)


class Parser(argparse.ArgumentParser):
    def error(self,message):
        raise ValueError(message)


def main():
    p = Parser(prog="aif1 ladder",description="AIF1 本地天梯，仅运行可信车手和账本。",allow_abbrev=False)
    actions = p.add_subparsers(dest="action",required=True)
    for name in ["register","next","run","board","history","cup","audit","watch","revoke"]:
        sub = actions.add_parser(name,allow_abbrev=False)
        sub.add_argument("--db",type=Path,default=DB)
        sub.add_argument("--physics",choices=(RIGID,GRIP19),
                         help="默认 Grip-20，指定 grip-19 访问上一周期。各版本报名与成绩分开保存")
        versions = sub.add_mutually_exclusive_group()
        if name not in ("cup","register"):
            versions.add_argument("--recharge",action="store_true",help="独立逐圈回收天梯")
            versions.add_argument("--energy",action="store_true",help="独立的排位与正赛共享放电额度天梯")
        versions.add_argument("--legacy-guided",action="store_true",help="使用旧目标速度和横移协议")
        versions.add_argument("--classic",action="store_true",help="访问原单圈赛季与天梯")
        versions.add_argument("--shared",action="store_true",help="使用默认的同场排位赛制，保留此参数兼容旧命令")
        if name in ("board","history","audit"):
            sub.add_argument("--grip18",action="store_true",help="读取 Grip-18 赛季")
            sub.add_argument("--legacy-surface",action="store_true",help="读取旧双配方天气天梯")
            sub.add_argument("--fixed-weather",action="store_true",help="读取 Grip-20 的旧固定天气天梯")
            sub.add_argument("--legacy-vehicle",action="store_true",help=argparse.SUPPRESS)
            sub.add_argument("--legacy-progress",action="store_true",help=argparse.SUPPRESS)
            sub.add_argument("--legacy-thermal",action="store_true",help=argparse.SUPPRESS)
            sub.add_argument("--legacy-conduct",action="store_true",help="读取套圈通行和同圈争位规则启用前的 Grip-20 天梯")
            sub.add_argument("--legacy-grain",action="store_true",help=argparse.SUPPRESS)
            sub.add_argument("--legacy-feedback",action="store_true",help=argparse.SUPPRESS)
            versions.add_argument("--legacy-dry",action="store_true",help="只读天气上线前的直接驾驶天梯")
            versions.add_argument("--legacy-timing",action="store_true",help="只读旧版同毫秒按过线时刻排序的直接驾驶天梯")
            versions.add_argument("--legacy-shared",action="store_true",help="只读旧版同场排位记录")
            versions.add_argument("--six",action="store_true",help="查看旧六圈天梯")
        if name=="revoke":
            sub.add_argument("--race",type=int,required=True)
            sub.add_argument("--team",required=True)
            sub.add_argument("--turn",type=int,required=True)
            sub.add_argument("--note",required=True)
        if name=="register":
            sub.add_argument("--team",required=True)
            sub.add_argument("--driver",type=Path)
            sub.add_argument("--track",choices=IDS)
        if name in ("run","watch","next"):
            sub.add_argument("--new-only",action="store_true",help="只安排含未参赛现役版本的比赛")
        if name=="board":
            sub.add_argument("--samples",type=int,default=100)
        if name in ("cup","run","watch"):
            sub.add_argument("--count",type=int,default=1,help="周末数，cup 设置 0 仅读取")
        if name in ("cup","history","audit"):
            sub.add_argument("--name",required=name=="cup",default="")
        if name=="cup":
            sub.add_argument("--sealed",action="store_true")
            sub.add_argument("--season-weather",action="store_true",help=argparse.SUPPRESS)
    a = p.parse_args()
    if getattr(a,"six",False) and getattr(a,"name",""):
        p.error("--six 仅用于六圈天梯，不适用于杯赛")
    if hasattr(a,"count") and a.count<int(a.action!="cup"):
        p.error("invalid count")
    shared = not (a.legacy_guided or a.classic or getattr(a,"legacy_shared",False) or getattr(a,"six",False))
    archived = any(getattr(a,key,False) for key in ("grip18","legacy_surface","legacy_dry","legacy_timing"))
    a.physics = physics_for(shared and not archived,a.physics)
    if a.physics==RIGID and (not shared or archived):
        p.error("Grip-20 requires current shared direct driving")
    with closing(Ladder(a.db,classic=a.classic,shared=shared,legacy_shared=getattr(a,"legacy_shared",False),
                        physics=a.physics)) as league:
        if getattr(a,"grip18",False):
            if a.six:
                p.error("--grip18 cannot be combined with --six")
            # 只切换历史查询键，不迁移报名。 Select archived keys without migrating entries.
            league.rules = "constructor-6" if a.classic else "constructor-gp-10"+(
                "-"+league.weekend_version if league.shared else "")
            league.short_version = "constructor-gp-10-short12"
        league.energy = getattr(a,"energy",False)
        league.recharge = getattr(a,"recharge",False)
        league.fixed_weather = getattr(a,"fixed_weather",False)
        league.legacy_vehicle = getattr(a,"legacy_vehicle",False)
        league.legacy_progress = getattr(a,"legacy_progress",False)
        league.legacy_feedback = getattr(a,"legacy_feedback",False)
        league.legacy_grain = getattr(a,"legacy_grain",False)
        league.legacy_thermal = getattr(a,"legacy_thermal",False)
        league.legacy_conduct = getattr(a,"legacy_conduct",False)
        if league.legacy_conduct and (a.physics!=RIGID or league.ladder_model()!=VEHICLE_MODEL
                                       or getattr(a,"name","")):
            p.error("--legacy-conduct requires a separate Grip-20 ladder query")
        if league.legacy_thermal and (a.physics!=RIGID or league.legacy_grain or league.legacy_feedback
                                      or league.legacy_progress or league.legacy_vehicle
                                      or league.fixed_weather or getattr(a,"name","")):
            p.error("--legacy-thermal requires a separate Grip-20 ladder query")
        if league.legacy_grain and (a.physics!=RIGID or league.legacy_feedback or league.legacy_progress
                                    or league.legacy_vehicle or league.fixed_weather or getattr(a,"name","")):
            p.error("--legacy-grain requires a separate Grip-20 ladder query")
        if league.legacy_feedback and (a.physics!=RIGID or league.legacy_progress or league.legacy_vehicle
                                       or league.fixed_weather or getattr(a,"name","")):
            p.error("--legacy-feedback requires a separate Grip-20 ladder query")
        if league.legacy_progress and (a.physics!=RIGID or league.legacy_vehicle or league.fixed_weather or getattr(a,"name","")):
            p.error("--legacy-progress requires a separate Grip-20 ladder query")
        if league.legacy_vehicle and (a.physics!=RIGID or league.fixed_weather or getattr(a,"name","")):
            p.error("--legacy-vehicle requires the Grip-20 dynamic weather ladder")
        if league.fixed_weather and (a.physics!=RIGID or getattr(a,"name","")):
            p.error("--fixed-weather requires the Grip-20 short ladder")
        league.legacy_surface = getattr(a,"legacy_surface",False)
        league.legacy_dry = getattr(a,"legacy_dry",False)
        league.legacy_timing = getattr(a,"legacy_timing",False)
        if league.legacy_surface and (not shared or league.recharge or league.legacy_dry or league.legacy_timing):
            p.error("--legacy-surface requires the original direct weather ladder")
        if (league.energy or league.recharge or league.legacy_surface) and getattr(a,"name",""):
            p.error("weather options only support short races")
        if a.action=="revoke":
            return league.revoke(a.race,a.team,a.turn,a.note)
        if a.action=="register":
            return league.register(a.team,a.driver,a.track)
        if a.action=="next":
            return dict(plan=league.next_plan(league.events(),league.roster(),a.new_only))
        if a.action=="board":
            if a.samples!=0 and not 40<=a.samples<=1000:
                raise ValueError("samples 取 0 或 40 到 1000")
            return league.standings(a.samples,six=a.six)
        if a.action=="history":
            return dict(events=league.events(a.name,six=a.six))
        if a.action=="audit":
            return league.audit(a.name,six=a.six)
        if a.action=="cup":
            return league.cup(a.name,a.count,a.sealed,season_weather=a.season_weather)
        if a.action=="run":
            return league.run(a.count,new_only=a.new_only)
        # 每分钟有变化才输出一行。 Emit JSONL only when the board changes.
        last = None
        while True:
            start = time.monotonic()
            try:
                result = league.run(a.count,new_only=a.new_only)
            except weekend.VoidWeekend as exc:
                print(dump(dict(void=str(exc),cooldown_s=VOID_COOLDOWN)),flush=True)
                time.sleep(max(0.,60+start-time.monotonic()))
                continue
            except StaleWeekend as exc:
                print(dump(dict(retry=str(exc))),flush=True)
                time.sleep(1)
                continue
            key = [(r["team"],r["version"],r["rating"],r["races"],r.get("discipline"))
                   for r in result["board"]["standings"]]
            if key!=last or result["completed"]:
                print(dump(result),flush=True)
                last=key
            time.sleep(max(0.,60+start-time.monotonic()))


if __name__=="__main__":
    try:
        print(dump(main()))
    except KeyboardInterrupt:
        pass
    except (ValueError,RuntimeError,KeyError,TypeError,IndexError,OSError,sqlite3.Error) as exc:
        print(dump(dict(error=str(exc))),file=sys.stderr)
        sys.exit(2)
