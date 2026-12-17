"""Run two actual subprocess races at identical pace settings and verify their actions."""
import argparse
from functools import partial
import gzip
import json
from pathlib import Path
import sys

from arena import core
from constructor import AERO_TRIAL
from direct import DirectRace
from game import ROOT, IDS
from workshop import PRESETS
from verify import verify


def demo(out):
    out.mkdir(parents=True,exist_ok=True)
    front = core.command_for(ROOT/"drivers/free.py",out)
    rear = core.command_for(ROOT/"drivers/passer.py",out)
    original = [sys.executable,"-X","utf8","-c",
        "import sys,json; sys.path.insert(0,sys.argv[1]); from free import Driver\n"
        "for line in sys.stdin:\n"
        " o=json.loads(line)\n"
        " if not o['turn']: b=Driver(o,pace=1.06)\n"
        " print('D',*b.drive(o)[:4],flush=True)",str(ROOT/"drivers")]
    game = partial(DirectRace,track="barcelona",designs=PRESETS[:1]*2,mode="short",aero_model=AERO_TRIAL)
    for tag,cmd in (("original",original),("passing",rear)):
        result,doc = core.run_match(game,[front,cmd],["P1 fixed","P2 "+tag],IDS.index("barcelona"),record="actions")
        if result["match_wall_exceeded"] or any(b["dead"] or b["faults"] for b in result["bots"]):
            raise RuntimeError([(b["dead"],b["faults"][:1]) for b in result["bots"]])
        with gzip.open(out/(tag+".json.gz"),"xt",encoding="utf8") as f:
            json.dump(doc,f,separators=(",",":"))
        ticks = verify(doc,expand=True)
        # 导出首段直道附近的实际姿态。 Export the actual approach and overlap.
        samples = []
        for frame in doc["frames"][:601]:
            a,b = frame["cars"]
            samples.append([frame["turn"],round(a["s"]-b["s"],3),round(a["left"],3),
                            round(b["left"],3),round(a["v"],3),round(b["v"],3)])
        with (out/(tag+".json")).open("x",encoding="utf8") as f:
            json.dump(samples,f,separators=(",",":"))
        print(tag,ticks,[c["adjusted_time"] for c in result["stats"]["cars"]],flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    demo(p.parse_args().output)
