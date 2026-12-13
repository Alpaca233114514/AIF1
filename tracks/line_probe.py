"""Controlled variants for the sprint-3 diversity experiment."""
import json
import math
import sys


def drive(obs, factor, braking, margin, steer):
    car = obs["car"]
    stride = obs["stride"]
    safe = min((v*factor)**2 + 2*braking*max(0., j*stride-margin)
               for j, v in enumerate(obs["limits"]))
    target = min(96., math.sqrt(safe))
    boost = int(car["v"] < 65 and target > car["v"]+12)
    left = car["left"]
    if steer:
        # 提前向弯内靠，直道维持走线。 Move inside before corners and hold on straights.
        ahead = obs["preview"][:6]
        bend = sum(row[0] for row in ahead) / len(ahead)
        room = min(row[1] for row in ahead) - 1.5
        if abs(bend) > .002:
            left = math.copysign(room, bend)
        left = max(-room, min(room, left))
    return dict(v=target, left=left, boost=boost)


if __name__ == "__main__":
    params = (*map(float, sys.argv[1:4]), sys.argv[4] == "inside")
    for line in sys.stdin:
        order = drive(json.loads(line), *params)
        print(order["v"], order["left"], order["boost"], flush=True)
