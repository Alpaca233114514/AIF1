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
    print(min(96, safe), line_offset if pit else c["left"], int(boost), *pit, flush=True)
