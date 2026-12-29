"""Local match CLI and optional keyboard bridge for the web viewer."""
import argparse
import gzip
import io
import json
import sys
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from arena import core, recording
from game import DT, Game, PLAY_TRACKS, ROOT, GRIP19, RIGID, carry_over, physics_for
from constructor import AERO_TRIAL, Machine, load_grid
from grand_prix import race_class
from race_formats import FORMATS
from dynamics import brake_limit, clamp
from functools import partial

RUNS = ROOT / "runs"


def keyboard(car, keys):
    speed = car["v"]
    pedal = float(-keys["brake"] if keys["brake"] else keys["gas"])
    if "wheel_load" in car:
        v = 96. if pedal>0 else 0. if pedal<0 else speed
    elif keys["brake"]:
        v = max(0, speed-(brake_limit(speed)+.001*speed**2)*DT*keys["brake"])
    elif keys["gas"]:
        v = min(96, speed+DT*(12-.00095*speed**2+4*keys["boost"])*keys["gas"])
        if keys["gas"] == 1:
            v = 96
    else:
        v = max(0, speed-.3)
    reach = min(1.5,.4+.055*speed)
    if "yaw" in car:
        reach *= 1-.28*clamp((speed-25)/60,0.,1.)
    if "wheel_load" in car and speed:
        # 低速时保留摇杆全行程。 Map full stick inside the low-speed controller envelope.
        reach = min(reach, .24*speed/2.7)
    left = clamp(car["left"]+reach*(keys["left"]-keys["right"]),-9.,9.)
    order = dict(v=v,left=left,boost=int(keys["boost"]))
    if "wheel_load" in car:
        order["pedal"] = pedal
    return order


def pedals(keys, previous):
    # 数字键渐进打舵，带方向松刹时退压。 Ramp digital steering and trail off brake on turn-in.
    last, brake, prior = previous
    raw = target = keys["left"]-keys["right"]
    if isinstance(keys["left"],bool) and isinstance(keys["right"],bool):
        target = .4*(raw+last)+.2*prior
    else:
        raw = last = 0.
    pressure = keys["brake"]
    if isinstance(pressure,bool) and not pressure and target and not keys["gas"]:
        pressure = max(0.,brake-.32)
    return dict(keys,left=max(0.,target),right=max(0.,-target),brake=pressure), (raw,pressure,last)


def validate_inputs(inputs, humans, multi):
    if not isinstance(inputs, list) or len(inputs) != humans:
        raise ValueError("bad controls")
    for keys in inputs:
        if (not isinstance(keys, dict) or type(keys.get("boost")) is not bool or
                not all(isinstance(keys.get(a), (float, int)) and 0 <= keys[a] <= 1
                        for a in ("gas", "brake", "left", "right"))):
            raise ValueError("bad controls")
        pit = keys.get("pit", 0)
        if multi and (type(pit) is not int or not 0 <= pit <= 4):
            raise ValueError("bad tyre request")


def save(replay):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    RUNS.mkdir(exist_ok=True)
    path = RUNS / f'{stamp}-{replay["header"]["track"]}.json.gz'
    with gzip.open(path, "xt", encoding="utf-8") as f:
        json.dump(replay, f, ensure_ascii=False, separators=(",", ":"))
    return path


class Live:
    def __init__(self, commands, names, humans, seed, designs=None,mode="sprint"):
        if type(humans) is not int or not 0 <= humans <= 2 or len(commands)+humans != len(names):
            raise ValueError("one name per occupied seat required")
        self.mode = mode
        self.designs = designs
        self.commands, self.names, self.humans = commands, names, humans
        self.bots = []
        self.reset(seed)

    def close(self):
        for bot in self.bots:
            bot.close()
        self.bots.clear()

    def reset(self, seed):
        self.close()
        self.limits = core.budget.policy(live=True, mode=self.mode)
        self.controls = [(0.,0.,0.)]*self.humans
        self.held_lines = [None]*self.humans
        self.game = race_class(self.mode)(len(self.names), seed, self.designs,track=PLAY_TRACKS[seed%len(PLAY_TRACKS)])
        self.recorder = recording.Recorder(self.game, self.names)
        self.replay = self.recorder.doc
        if self.humans:
            self.replay["human_seats"] = self.humans
        return dict(**self.replay, humans=self.humans)

    def tick(self, inputs):
        g = self.game
        if g.done:
            raise ValueError("finished")
        # 全部座位通过校验后再更新操控历史。 Validate every seat before advancing input filters.
        validate_inputs(inputs, self.humans, g.multi)
        orders = {}
        for i, keys in enumerate(inputs):
            smooth, self.controls[i] = pedals(keys,self.controls[i])
            car = g.cars[i]
            orders[i] = keyboard(car,smooth)
            if smooth["left"] != smooth["right"] or car.get("lane","TRACK") != "TRACK":
                self.held_lines[i] = None
            else:
                # 松杆锁定当前走线，抑制横漂。 Hold the release line and damp lateral drift.
                if self.held_lines[i] is None:
                    self.held_lines[i] = car["left"]
                limit = min(9.,g.bounds[g.index(car["s"])])
                self.held_lines[i] = clamp(self.held_lines[i],-limit,limit)
                orders[i]["left"] = clamp(self.held_lines[i]-.24*car["lateral_v"],-limit,limit)
            if g.multi:
                orders[i]["pit"] = keys.get("pit",0)
                if g.cars[i]["lane"]!="TRACK":
                    orders[i]["left"] = 0.
        # 等玩家发车再启动 AI。 Keep the pre-race pause outside the startup deadline.
        if not g.turn:
            for cmd, name in zip(self.commands, self.names[self.humans:]):
                self.bots.append(core.Bot(cmd, name, self.limits["match_ms"]))
        frame = core.play_turn(g, self.bots, orders, self.humans)
        self.recorder.append(frame, g.turn, g.done)
        out = dict(frame=frame, done=g.done)
        if g.done:
            for bot in self.bots:
                bot.close()
            self.replay["result"] = core.replay_result(dict(
                **g.result(), names=self.names, bots=[b.report() for b in self.bots],
                limits=self.limits))
            out["file"] = save(self.replay).name
            out["score"] = self.replay["result"]["score"]
            self.bots.clear()
        return out


def serve(live, port, html, auto_open):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, mime="application/json"):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path != "/" or self.headers.get("Host") != host:
                return self.send_error(404)
            self.reply(html.read_bytes().replace(b"<body", b'<body data-live="1"', 1), "text/html; charset=utf-8")

        def do_POST(self):
            if (self.headers.get("Host") != host or self.headers.get("Origin") != "http://"+host
                    or self.headers.get("Content-Type") != "application/json"):
                return self.send_error(403)
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 2048:
                    raise ValueError()
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("expected request object")
                if self.path in ("/session", "/replay"):
                    out = live.recorder.live_snapshot()
                    if self.path == "/replay":
                        if data.get("track") != out["header"]["track"] or data.get("turn") != live.game.turn:
                            return self.send_error(409)
                        # 保留长赛全部动作，浏览器只缓存近期帧。 Export from the full log, not the rolling viewer cache.
                        if not live.game.done:
                            out["partial"] = True
                        self.send_response(200)
                        self.send_header("Content-Type", "application/gzip")
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        with gzip.GzipFile(fileobj=self.wfile, mode="wb", compresslevel=2) as stream:
                            with io.TextIOWrapper(stream, encoding="utf-8") as writer:
                                json.dump(out, writer, ensure_ascii=False, separators=(",", ":"))
                        return
                    out.update(humans=live.humans, done=live.game.done)
                    out.pop("actions", None)
                elif self.path == "/start":
                    out = live.reset(PLAY_TRACKS.index(data["track"]))
                elif self.path == "/tick" and data["turn"] == live.game.turn:
                    out = live.tick(data["inputs"])
                else:
                    return self.send_error(409)
            except (ValueError, TypeError, KeyError):
                return self.send_error(400)
            self.reply(json.dumps(out, separators=(",", ":")).encode())

    with HTTPServer(("127.0.0.1", port), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        print("http://"+host+"/", flush=True)
        if auto_open:
            webbrowser.open("http://"+host+"/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def qualify(commands, names, seed, designs, *, sprint=Game):
    results = []
    for i, design in enumerate(designs):
        result, replay = core.run_match(partial(sprint, designs=[design],track=PLAY_TRACKS[seed]), [commands[i]], [names[i]], seed)
        path = save(replay)
        car = result["stats"]["cars"][0]
        bot = result["bots"][0]
        if result["match_wall_exceeded"] or bot["dead"] or bot["faults"] or car["finish"] is None:
            raise RuntimeError(f"排位未有效完赛，请检查 {path}")
        results.append(dict(entry=i, driver=names[i], car=design["car_name"], finish=car["finish"],
                            adjusted_time=car.get("adjusted_time",car["finish"]),
                            carry=carry_over(car), replay=str(path)))
    return sorted(results, key=lambda r:r["adjusted_time"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--track", choices=PLAY_TRACKS, default=PLAY_TRACKS[0])
    parser.add_argument("--mode",choices=tuple(FORMATS),default="sprint")
    entries = parser.add_mutually_exclusive_group()
    entries.add_argument("--car", type=Path, action="append", help="one design per seat, humans first")
    entries.add_argument("--team", action="append", help="frozen team entry per seat")
    parser.add_argument("--db", type=Path, help="constructor ledger for --team")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--actions-only", action="store_true",
                        help="save actions and boundary frames for a headless short or GP race")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--weekend", action="store_true", help="legacy solo qualifying and hot start")
    formats.add_argument("--shared", action="store_true", help="timed qualifying and fresh short or GP race")
    parser.add_argument("--physics", choices=(RIGID,GRIP19),
                        help="AI race engine (default: grip-20; use grip-19 to reproduce older races)")
    parser.add_argument("--legacy-guided",action="store_true",help="use the old target-speed and offset protocol")
    parser.add_argument("--soft-range",action="store_true",help="experimental softer dry short race range")
    parser.add_argument("--recharge",action="store_true",help="short race lap recovery limit")
    parser.add_argument("--energy",action="store_true",help="share a deployment allowance between Q and race")
    parser.add_argument("--tread",action="store_true",help="fixed wet short race with groove wear")
    parser.add_argument("--weather",choices=("dry","rain","showers"),help="surface-3 weather in a Grip-20 short or GP race")
    parser.add_argument("--weather-seed",type=int,help="independent weather draw, default 0")
    parser.add_argument("--draw", type=int, default=0, help="published draw seed for shared qualifying")
    parser.add_argument("--aero-trial", action="store_true", help="experimental wing drag and shared inlet area for local constructor sprints or shared weekends")
    parser.add_argument("--humans", type=int, choices=(0, 1, 2), default=0)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    viewer = ROOT.parent/"AIF1-UHD.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Grip9.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Grip8.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Grip7.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Grip6.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Steering.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Vector.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Sporting.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Racing.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Penalties.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Tracks-12L.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Tracks-GP.html"
    if not viewer.is_file():
        viewer = ROOT.parent/"AIF1-Tracks-VSC.html"
    parser.add_argument("--viewer", type=Path, default=viewer if viewer.is_file() else ROOT.parent/"AIF1-Tracks.html")
    parser.add_argument("players", nargs="*", type=Path)
    args = parser.parse_args()
    if args.actions_only and (args.mode=="sprint" or args.live or args.humans):
        parser.error("--actions-only requires a headless short or GP race")
    if args.db and not args.team:
        parser.error("--db requires --team")
    if args.aero_trial and ((args.mode != "sprint" and not args.shared) or args.live or args.humans or not (args.car or args.team)):
        parser.error("--aero-trial requires an AI sprint or --shared weekend and --car or --team without --live")
    direct = not (args.live or args.humans or args.legacy_guided)
    args.physics = physics_for(direct,args.physics)
    if args.weather_seed is not None and (not args.weather or not 0<=args.weather_seed<2**63):
        parser.error("--weather-seed requires --weather and a seed in [0, 2^63)")
    if args.weather and (args.physics!=RIGID or args.mode not in ("short","gp") or args.tread
                         or args.soft_range or args.weekend):
        parser.error("--weather requires a fresh Grip-20 short or GP race without --soft-range or --tread")
    if args.physics==RIGID:
        if not direct:
            parser.error("Grip-20 requires direct driving")
        from grip20.native import library
        try:
            library()
        except (OSError,RuntimeError) as exc:
            parser.error(str(exc))
    if direct:
        from direct import DirectSprint, DirectRace
    if args.soft_range and (not direct or args.mode!="short" or args.weekend or args.tread):
        parser.error("--soft-range requires a dry direct short race without legacy qualifying")
    if args.recharge and (not direct or args.mode!="short" or args.weekend or args.energy):
        parser.error("--recharge requires a fresh direct short race without --energy")
    if args.energy and (not direct or args.mode!="short" or not args.shared):
        parser.error("--energy requires a shared direct short race")
    if args.tread and (not direct or args.mode!="short" or args.weekend):
        parser.error("--tread requires direct short without legacy weekend")
    drivers = args.players
    if not drivers and direct:
        drivers = [ROOT/"drivers"/"free.py"]*2
    if not drivers and args.humans < 2:
        drivers = [ROOT/"drivers"/"vector.py"]
        if not args.humans:
            drivers.insert(0, ROOT/"drivers"/"attack.py")
    if not 1 <= len(drivers)+args.humans <= 22:
        parser.error("expected 1 to 22 seats")
    if not all(p.is_file() for p in drivers):
        parser.error("driver file missing")
    sprint = partial(DirectSprint,physics=args.physics) if direct else Game
    try:
        designs = load_grid(args.car, len(drivers)+args.humans)
        if args.team:
            from workshop import frozen_grid
            designs = frozen_grid(args.team, len(drivers)+args.humans, args.track, args.db)
        if args.aero_trial:
            # 先验完整阵容，避免部分车手已跑完排位。 Validate all entries before qualifying.
            for design in designs:
                Machine(design, aero_model=AERO_TRIAL)
            sprint = partial(sprint, aero_model=AERO_TRIAL)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.weekend and (args.live or args.humans or not designs):
        parser.error("--weekend requires AI drivers and --car or --team entries")
    if args.shared and (args.live or args.humans or args.mode=="sprint" or len(drivers)<2):
        parser.error("--shared requires --mode short or gp and 2–22 AI drivers")
    commands = [core.command_for(p.resolve(), RUNS/"build") for p in drivers]
    names = [f"P{i+1}" for i in range(args.humans)] + [p.stem for p in drivers]
    seed = PLAY_TRACKS.index(args.track)
    if args.live or args.humans:
        if not args.viewer.is_file():
            parser.error(f"找不到观赛文件 {args.viewer}。在源码根目录运行 npm run build:race，或用 --viewer 指定已有 HTML")
        live = Live(commands, names, args.humans, seed, designs,args.mode)
        try:
            serve(live, args.port, args.viewer, not args.no_browser)
        finally:
            live.close()
    else:
        grid, carry = None, None
        if args.shared:
            from weekend import qualify as shared_qualify
            grid = shared_qualify(args.track,args.mode,commands,names,designs,args.draw,save,direct=direct,energy=args.energy,physics=args.physics,
                                  aero_model=AERO_TRIAL if args.aero_trial else None)
            order = grid["grid"]
            commands = [commands[i] for i in order]
            names = [names[i] for i in order]
            if designs:
                designs = [designs[i] for i in order]
        elif args.weekend:
            grid = qualify(commands, names, seed, designs, sprint=sprint)
            order = [r["entry"] for r in grid]
            commands = [commands[i] for i in order]
            names = [names[i] for i in order]
            designs = [designs[i] for i in order]
            carry = [r["carry"] for r in grid]
        race = sprint if args.mode == "sprint" else race_class(args.mode)
        if direct and args.mode!="sprint":
            race = partial(DirectRace,mode=args.mode)
        if args.weather:
            from grip20.weather import WeatherRace
            race = partial(WeatherRace,mode=args.mode,weather=args.weather,weather_seed=args.weather_seed or 0)
        if args.tread:
            from surface_lab import TreadRace
            race = partial(TreadRace,mode="short",weather="lasting")
        if args.soft_range:
            from nomination import NominationRace
            race = partial(NominationRace,mode="short",weather="dry")
        if direct and args.mode!="sprint":
            race = partial(race,physics=args.physics)
        if args.recharge:
            race = partial(race,recharge=True)
        if args.energy:
            race = partial(race,allowance=[grid["entries"][i]["allowance_kj"] for i in order])
        if args.shared and args.aero_trial:
            race = partial(race, aero_model=AERO_TRIAL)
        recording = {"record": "actions"} if args.actions_only else {}
        result, replay = core.run_match(partial(race, designs=designs, carry=carry,track=args.track),
                                        commands, names, seed, **recording)
        if grid:
            result["qualifying"] = grid
        result["replay"] = str(save(replay))
        print(json.dumps(result, ensure_ascii=True))
        if result["match_wall_exceeded"] or any(b["dead"] or b["faults"] for b in result["bots"]):
            sys.exit(2)


if __name__ == "__main__":
    main()
