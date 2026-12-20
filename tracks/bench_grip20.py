"""Paired 10 Hz judge benchmark using real stdin/stdout endpoints and identical direct inputs."""
from argparse import ArgumentParser
import copy
import json
import math
import statistics
import sys
import time

from arena import core, recording
from direct import DirectQ, DirectRace
from game import GRIP19, RIGID, VEHICLE_MODEL, VEHICLE_5
from workshop import PRESETS

TICKS = 140
WARMUP = 10
BLOCK = 26
# Same buffered replies as a recorded competitor, with no driving computation.
STREAM = """import sys
lines = sys.argv[1].encode('ascii').split(b'|')
for i, _ in enumerate(sys.stdin.buffer):
    sys.stdout.buffer.write(lines[i%len(lines)]+b'\\n')
    sys.stdout.buffer.flush()
"""


def fixture(size, mode, version, *, wet=False, previous=False):
    options = dict(physics=version, track="shanghai", vehicle_model=VEHICLE_5 if previous else VEHICLE_MODEL)
    if mode=="Q":
        g = DirectQ(size,0,[PRESETS[0]]*size,stage="Q",**options)
    elif wet:
        from grip20.weather import WeatherRace
        g = WeatherRace(size,0,[PRESETS[0]]*size,mode=mode,weather="rain",weather_seed=8,**options)
    else:
        g = DirectRace(size,0,[PRESETS[0]]*size,mode=mode,**options)
    # Full field in motion on the same straight. Keep everyone active throughout.
    for i, c in enumerate(g.cars):
        if mode=="Q":
            box = g.track["grid"][i]
            c.update(s=box["s"], left=box["left"], lane="TRACK", lap_type="OUT", ghost=False)
            g.pits[i]["phase"] = "RACING"
        c["v"] = 26.
    return g


def inputs(mode):
    lines = []
    for j in range(TICKS):
        gas = .12 if j<45 else -.12 if j<60 else .18
        steer = .0018*math.sin(.16*j)
        lines.append(f"D {gas} {steer:.6f} {int(j<35)} 0"+(" 1" if mode=="Q" else ""))
    sequence, start = [], 0
    for end in range(WARMUP,TICKS+1,BLOCK):
        sequence.extend(lines[start:end]*2)
        start = end
    assert start==TICKS
    return "|".join(sequence)


def compare(size, mode, repeats, *, previous=False, capture="auto"):
    weather = mode=="weather"
    if previous:
        versions = [VEHICLE_5,VEHICLE_MODEL]
        if weather:
            mode = "short"
        base = [fixture(size,mode,RIGID,wet=weather,previous=old) for old in (True,False)]
    elif weather:
        versions = [RIGID,RIGID+"-rain"]
        mode = "short"
        base = [fixture(size,mode,RIGID,wet=wet) for wet in (False,True)]
    else:
        versions = [GRIP19,RIGID]
        base = [fixture(size,mode,v) for v in versions]
    names = [f"stream{i}" for i in range(size)]
    if capture=="compact":
        for g in base:
            g.replay_stride = recording.COMPACT
    elif capture not in ("auto","actions"):
        raise ValueError("unknown replay sampling mode")
    actions = capture=="actions" or (capture=="auto" and mode=="Q")
    commands = inputs(mode)
    samples = [[],[]]
    cost = [[],[]]
    bots = []
    reference = [None,None]
    try:
        for name in names:
            bots.append(core.Bot([sys.executable,"-B","-S","-X","utf8","-u","-c",STREAM,commands],
                                 name,base[0].match_ms))
        for rep in range(repeats):
            games = [copy.deepcopy(g) for g in base]
            if weather and games[1].film.rules is not games[1].engine.grid.rules:
                raise RuntimeError("rain field lost its native buffer")
            records = [recording.Recorder(g,names,actions_only=actions) for g in games]
            for g,rec in zip(games,records):
                g.sample_stride = rec.stride
            start = 0
            elapsed = [0,0]
            for j,end in enumerate(range(WARMUP,TICKS+1,BLOCK)):
                first = (j+rep)%2
                for index in (first,1-first):
                    g,rec = games[index],records[index]
                    t0 = time.process_time_ns()
                    for tick in range(start,end):
                        before = time.perf_counter_ns()
                        frame = core.play_turn(g,bots,{})
                        rec.append(frame,g.turn,g.done)
                        if start:
                            samples[index].append((time.perf_counter_ns()-before)*1e-6)
                    if start:
                        elapsed[index] += time.process_time_ns()-t0
                start = end
            for index,g in enumerate(games):
                if g.done or not all(g.driver_active(i) for i in range(size)):
                    raise RuntimeError("inactive benchmark seat")
                if any(b.dead or b.faults for b in bots):
                    raise RuntimeError([(b.name,b.dead,b.faults) for b in bots if b.dead or b.faults])
                if rep and g.frame()!=reference[index]:
                    raise RuntimeError("non-deterministic trajectory")
                reference[index] = g.frame()
                cost[index].append(elapsed[index]*1e-6/(TICKS-WARMUP))
    finally:
        for bot in bots:
            bot.close()
    data = {}
    for version,latency,cpu in zip(versions,samples,cost):
        p99 = sorted(latency)[math.ceil(len(latency)*.99)-1]
        data[version] = dict(cpu=statistics.mean(cpu),wall=statistics.mean(latency),p99=p99,
                             ticks=len(latency),repeats=cpu)
    changes = {k:round(100*(data[versions[1]][k]/data[versions[0]][k]-1.),2) for k in ("cpu","wall","p99")}
    return dict(mode="weather" if weather else mode,seats=size,capture=capture,change=changes,ms=data)


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--seats",nargs="+",type=int,default=[2,8,22])
    cli.add_argument("--mode",nargs="+",choices=("Q","short","gp","weather"),default=["Q","short","gp"])
    cli.add_argument("--repeats",type=int,default=8)
    cli.add_argument("--previous",action="store_true",help="compare the previous Grip-20 vehicle model to the current one")
    cli.add_argument("--capture",choices=("auto","actions","compact"),default="auto",
                     help="auto matches local CLI, actions matches the short ladder, compact samples every ten ticks")
    args = cli.parse_args()
    if args.repeats<1 or not all(1<=n<=22 for n in args.seats):
        cli.error("positive repeats and 1 to 22 seats required")
    for mode in args.mode:
        for n in args.seats:
            result = compare(n,mode,args.repeats,previous=args.previous,capture=args.capture)
            print(json.dumps(result),flush=True)
