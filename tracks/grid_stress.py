"""Compare eight-car short Q against each entrant's solo lap."""
from concurrent.futures import ProcessPoolExecutor
import json
import sys
from statistics import quantiles

from direct import DirectQ, ALLOWANCE
from qualifying import RELEASE_TICKS
from drivers.free import Driver
from drivers.passer import Passer
from game import PLAY_TRACKS
from workshop import PRESETS

ORDERS = ((0,7,1,6,2,5,3,4), (7,6,5,4,3,2,1,0), (3,1,4,0,6,2,7,5))
PACES = (0.99, 1., 1.005, 1.01, 1.015, 1.02, 1.025, 1.035)


def simulate(case):
    track, gap, index = case
    current = gap == -1
    ids = ORDERS[index] if gap else (index,)
    n = len(ids)
    g = DirectQ(n, 0, [PRESETS[0]]*n, track=track, stage="Q", legacy_release=not current, physics="grip-20",
                allowance=[ALLOWANCE]*n)
    g.sample_stride = 0
    bots = [(Passer if k%2 else Driver)(g.observe(i), pace=PACES[k]) for i,k in enumerate(ids)]
    while not g.done:
        moves = {}
        for i,bot in enumerate(bots):
            if g.driver_active(i):
                wait = g.turn < 10*gap*i
                moves[i] = g.decode(i, "D 0 0 0 0 0" if wait else bot.command(g.observe(i)))
        g.step(moves)
    q = g.result()["stats"]["qualifying"]
    if current:
        assert [c["release_turn"] for c in g.cars] == [i*RELEASE_TICKS for i in range(n)]
        gap = RELEASE_TICKS//10
    return dict(track=track, gap=gap, ids=ids, times=q["best_ms"],
                valid=[sum(not a["deleted"] for a in log) for log in q["attempts"]],
                order=[ids[i] for i in q["order"]])


def report(rows):
    solo = {(r["track"],r["ids"][0]):r["times"][0] for r in rows if not r["gap"]}
    assert all(solo.values())
    for gap in sorted({r["gap"] for r in rows if r["gap"]}):
        delta, valid, inversions = [], [], 0
        for r in rows:
            if r["gap"] != gap:
                continue
            t, order = r["track"], r["order"]
            valid.extend(r["valid"])
            inversions += sum(solo[t,i]>solo[t,j] for p,i in enumerate(order) for j in order[p+1:])
            delta.extend((ms-solo[t,k],t,k) for k,ms in zip(r["ids"],r["times"]) if ms is not None)
        absolute = [abs(d) for d,t,k in delta]
        print(gap, len(valid), valid.count(2), inversions, sum(x<=20 for x in absolute),
              quantiles(absolute,n=20,method="inclusive")[-1], min(delta),max(delta))


if __name__ == "__main__":
    if sys.argv[1].endswith(".jsonl"):
        rows = []
        for path in sys.argv[1:]:
            with open(path, encoding="utf8") as stream:
                rows.extend(json.loads(line) for line in stream)
        report(rows)
    else:
        cases = [(t,g,i) for g in map(int,sys.argv[1:]) for t in PLAY_TRACKS
                 for i in range(len(ORDERS) if g else 8)]
        with ProcessPoolExecutor(8) as pool:
            for row in pool.map(simulate,cases):
                print(json.dumps(row),flush=True)
