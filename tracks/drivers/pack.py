"""Second-generation FP opponents using the repository's PackPilot controller."""
import json
from pathlib import Path
import sys


# 快车先出，避免飞驰圈追上慢车。 Release quicker cars first to space out flying laps.
TIERS = {
    "ai:aif1:weak": ("弱陪练",78,400),
    "ai:aif1:medium": ("中陪练",88,300),
    "ai:aif1:strong": ("强陪练",100,180),
}


def main():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from traffic_lab import PackPilot

    _,pace,release = TIERS[sys.argv[1]]
    for raw in sys.stdin:
        obs = json.loads(raw)
        if not obs["turn"]:
            driver = PackPilot(obs,"normal","base",pace)
        pedal,steer,boost,pit,intent = driver.drive(obs)
        if obs["car"]["lane"]=="GARAGE":
            intent = int(obs["turn"]>=release)
        print("D",pedal,steer,boost,pit,intent,flush=True)


if __name__=="__main__":
    main()
