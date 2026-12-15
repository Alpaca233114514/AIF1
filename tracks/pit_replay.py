"""Exercise drive-through via actual commands from a Vector test driver."""
from pathlib import Path
import gzip
import json
import sys
from drivers.vector import Vector
from grand_prix import GrandPrix
from pit_control import DRIVE
from workshop import PRESETS


def run(folder,mode):
    game = GrandPrix(1,0,[PRESETS[0]],track="shanghai",mode=mode)
    game.sample_stride = 10
    driver = Vector(game.observe(0))
    doc = dict(header=game.header(),names=["Vector · DT probe"],frames=[game.frame()],stride=10,actions=[])
    size = 0
    while not game.done:
        obs = game.observe(0)
        if game.turn:
            size = max(size,len(json.dumps(obs,separators=(",",":"))))
        a = driver.drive(obs)
        c = obs["car"]
        if c["lap"]==2 and c["lane"]=="TRACK":
            a["pit"] = 3
            if 0<c["pit"]["entry_distance"]<35:
                a.update(v=28.,boost=0)
        f = game.step({0:a})
        doc["actions"].append(f["actions"])
        if game.done or not game.turn%10:
            doc["frames"].append(f)
    doc["result"] = game.result()
    folder.mkdir(parents=True,exist_ok=True)
    with gzip.open(folder/(mode+".json.gz"),"wt",encoding="utf8",compresslevel=2) as stream:
        json.dump(doc,stream,separators=(",",":"))
    print(mode,game.turn,size,game.cars[0]["flag"],game.cars[0]["stops"],[(t["type"],t["status"]) for t in game.stewards.tickets[0]][:4],flush=True)
    assert game.cars[0]["finish"] and any(t["type"]==DRIVE and t["status"]=="SERVED" for t in game.stewards.tickets[0])


if __name__=="__main__":
    run(Path(sys.argv[1]),sys.argv[2])
