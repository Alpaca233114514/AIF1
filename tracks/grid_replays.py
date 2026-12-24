"""Summarize short Grip-20 replay files locally without exporting names."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys


def summarize(files):
    totals = Counter()
    for path in files:
        with gzip.open(path) as stream:
            race = json.load(stream)
        h, meta, result = race["header"], race["meow"], race["result"]
        if (h["rules"], h["physics"], len(race["names"])) != ("constructor-gp-11-short12", "grip-20", 8):
            continue
        grid = meta["grid"]
        assert [meta["names"][i] for i in grid] == race["names"]
        draw = meta["qualifying"][0]["entrants"]
        totals["races"] += 1
        totals["pole draw", draw.index(grid[0])+1] += 1
        totals["first draw wins"] += grid.index(draw[0]) == result["score"].index(max(result["score"]))
        if meta["weather"] != "dry":
            continue
        scores = result["score"]
        winner = scores.index(max(scores))
        assert scores.count(scores[winner]) == 1
        # 回放每半秒采样，跨线用线性插值。 Interpolate the first crossing between samples.
        frames = meta["view"]["frames"]
        length = h["length"]
        for prev, cur in zip(frames, frames[1:]):
            passes = [((length-a[0])/(b[0]-a[0]), i) for i, (a,b) in enumerate(zip(prev,cur))
                      if a[0] < length <= b[0]]
            if passes:
                leader = min(passes)[1]
                break
        else:
            raise ValueError(path)
        tyres = [s[0]["compound"] for s in result["stats"]["stints"]]
        totals["dry"] += 1
        totals["winner grid", winner+1] += 1
        totals["pole leads lap one"] += leader == 0
        totals["lap one leader wins"] += leader == winner
        totals["pole tyre", tyres[0]] += 1
        totals["winning tyre", tyres[winner]] += 1
        totals["pole won on", tyres[0]] += winner == 0
        totals.update(tyres)
    return totals


if __name__ == "__main__":
    paths = {p.name:p for folder in sys.argv[1:] for p in Path(folder).rglob("m_*.json.gz")}
    print(summarize(paths.values()))
