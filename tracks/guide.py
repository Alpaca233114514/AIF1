"""Generate the spectator guide from an unopposed spec-car run."""
import json
import sys

import game
from drivers.pace import RacingLine, race_line


def guide(track):
    race=game.Game(1,0,track=track)
    plan=RacingLine(race.observe(0),.949)
    car=race.cars[0]
    path=[]
    while not race.done:
        v,left,boost=race_line(race.observe(0),.949,plan)
        old=car.copy()
        frame=race.step({0:dict(v=v,left=left,boost=boost)})
        trace=frame["telemetry"][0]
        # 等距重采样实跑轨迹，颜色取轮上制动和牵引。 Resample actual motion, colouring by pedal use.
        while len(path)<len(race.rows) and len(path)*race.ds<=car["s"]:
            u=(len(path)*race.ds-old["s"])/(car["s"]-old["s"])
            offset=old["left"]+u*(car["left"]-old["left"])
            phase=2 if trace["brake"]>.12 else 1 if trace["throttle"]<.45 else 0
            path.append([round(offset,3),phase])
    if not car["finish"] or car["misses"]:
        raise ValueError(f"invalid demonstration lap for {track}")
    # 起跑格偏移不应让下一圈的示范线跳变。 Blend the grid launch into the periodic plan.
    for i,point in enumerate(path):
        weight=min(1.,min(i,len(path)-i)*race.ds/100)
        point[0]=round(plan.line[i]+weight*(point[0]-plan.line[i]),3)
    return path


if __name__=="__main__":
    key=sys.argv[1]
    if key=="baku":
        game.ROOT=game.ROOT.parent/"circuit-hd"/"baku"
        game.IDS=(key,)
    print(json.dumps(guide(key),separators=(",",":")))
