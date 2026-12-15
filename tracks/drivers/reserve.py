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
    line = line_offset if pit else c["left"]
    lane = c.get("pit",{})
    if lane.get("phase") and c["lane"]=="TRACK":
        d = lane["entry_distance"]
        if "merge" in lane:
            weight = 0. if lane["blocked"] else lane["merge"]
            line = lane["target_left"]*(1-weight)+line*weight
        elif (lane["requested"] or lane["mandatory"]) and not lane["denial"] and 0<d<300:
            if not lane.get("blocked"):
                u = min(1.,(300-d)/130)
                line += (lane["target_left"]-line)*u*u*(3-2*u)
            safe = min(safe,math.sqrt((lane["speed_limit"]-.35)**2+20*obs["brake_grip"]*max(0.,d-14)))
            if obs["track"] in ("monaco","suzuka","spa","shanghai"):
                safe = min(safe,math.sqrt(16**2+20*obs["brake_grip"]*max(0.,d-180)))
    print(min(96, safe), line, int(boost), *pit, flush=True)
