"""Offline short-Q traffic sensitivity with controlled release requests."""
import json
from concurrent.futures import ProcessPoolExecutor
from statistics import mean, quantiles

from direct import DirectQ
from drivers.free import Driver
from workshop import PRESETS

TRACKS = ("shanghai", "monza", "spa", "miami")
GAPS = (2, 4, 6, 8, 10)
ORDER = [2, 7, 0, 5, 3, 6, 1, 4]


def run(case):
    track, gap, rotation = case
    ids = ORDER[rotation:] + ORDER[:rotation] if gap else [rotation]
    game = DirectQ(len(ids), 0, [PRESETS[0]]*len(ids), track=track, stage="Q", legacy_release=True, physics="grip-20")
    game.sample_stride = 0
    bots = [Driver(game.observe(i), pace=1 + k*.005) for i,k in enumerate(ids)]
    while not game.done:
        moves = {}
        for i, bot in enumerate(bots):
            if game.driver_active(i):
                # 同步请求作为基线。 Stagger requests without changing the referee.
                wait = gap > 2 and game.turn < 10*gap*i
                moves[i] = game.decode(i, "D 0 0 0 0 0" if wait else bot.command(game.observe(i)))
        game.step(moves)
    q = game.result()["stats"]["qualifying"]
    return dict(track=track, gap=gap, rotation=rotation, ids=ids, times=q["best_ms"],
                valid=[sum(not a["deleted"] for a in log) for log in q["attempts"]],
                order=[ids[i] for i in q["order"]])


def report(rows):
    solo = {(r["track"], r["rotation"]):r["times"][0] for r in rows if not r["gap"]}
    assert all(solo.values())
    for gap in GAPS:
        losses, inversions, poles, valid, spread = [], 0, 0, [], []
        for t in TRACKS:
            group = [r for r in rows if r["track"] == t and r["gap"] == gap]
            assert len(group) == 8
            for r in group:
                order = r["order"]
                poles += solo[t,order[0]] == min(solo[t,i] for i in order)
                inversions += sum(solo[t,i] > solo[t,j] for pos,i in enumerate(order) for j in order[pos+1:])
                valid.extend(r["valid"])
                losses.extend(ms - solo[t,k] for k,ms in zip(r["ids"],r["times"]) if ms is not None)
            for k in ORDER:
                ranks = [r["order"].index(k) for r in group]
                spread.append(max(ranks)-min(ranks))
        print(gap, "pole", poles, "inversions", inversions, "mean_rank_range", mean(spread),
              "p95_ms", quantiles(losses,n=20,method="inclusive")[-1], "worst",max(losses),
              "no_time",valid.count(0),"two_valid",valid.count(2))


if __name__ == "__main__":
    import sys
    if len(sys.argv)>1:
        with open(sys.argv[1]) as f:
            report([json.loads(line) for line in f])
    else:
        with ProcessPoolExecutor(7) as pool:
            for row in pool.map(run, [(t,g,i) for g in (0,*GAPS) for t in TRACKS for i in range(8)]):
                print(json.dumps(row), flush=True)
