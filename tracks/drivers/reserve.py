"""Match attack.py's speed targets but save the entire battery for the sprint."""
import json
import math
import sys

line_offset = None
for line in sys.stdin:
    obs = json.loads(line)
    safe = min(math.sqrt((v*.986)**2 + 56*max(0., k*obs["stride"]-14))
               for k,v in enumerate(obs["limits"]))
    c = obs["car"]
    if line_offset is None:
        line_offset = c["left"]
    boost = obs.get("hot_start", False) and c["v"] < 65 and safe > c["v"]+12
    pit = []
    if "total_laps" in obs:
        safe = min(safe,c["traffic_speed"])
        pit = [3 if not obs["turn"] else 2 if not c["stops"] and c["lap"]>=obs["total_laps"]*.56 else 0]
    # A displacement in traffic must not become the new off-track target.
    room = max(0.,obs["halfWidth"]-1.1)
    line = line_offset if pit else min(room,max(-room,c["left"]))
    lane = c.get("pit",{})
    if lane.get("phase") and c["lane"]=="TRACK":
        d = lane["entry_distance"]
        if "merge" in lane:
            weight = 0. if lane["blocked"] else lane["merge"]
            line = lane["target_left"]*(1-weight)+line*weight
        elif (lane["requested"] or lane["mandatory"]) and not lane["denial"] and 0<d<300:
            if not lane.get("blocked"):
                u = max(0.,min(1.,(120-d)/105))
                line += (lane["target_left"]-line)*u**3*(10-15*u+6*u*u)
            safe = min(safe,math.sqrt((lane["speed_limit"]-.35)**2+28*obs["brake_grip"]*max(0.,d-6)))
    for order in obs.get("control",{}).get("give_back",()):
        if order["seat"]==obs["seat"]:
            safe = min(safe,max(5.,obs["cars"][order["other"]]["v"]-6.))
            boost = 0
    print(min(96, safe), line, int(boost), *pit, flush=True)
