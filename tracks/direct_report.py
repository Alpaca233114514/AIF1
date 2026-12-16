"""Assemble the offline report from independent run outputs."""
from pathlib import Path
import argparse
import json
from game import IDS

ROOT = Path(__file__).resolve().parent


def assemble(folder):
    def load(name,expected):
        rows = [json.loads(line) for line in (folder/(name+".jsonl")).read_text("utf-8-sig").splitlines()]
        if len(rows)!=expected:
            raise ValueError(f"{name}: expected {expected} records, got {len(rows)}")
        return rows
    solo = load("direct-solo-v2",200)+load("direct-holdout",200)+load("direct-push",40)
    if {r["track"] for r in solo}!=set(IDS):
        raise ValueError("incomplete track coverage")
    paired = load("direct-field-v2",24)
    mirrors = load("direct-mirror",24)
    def key(row):
        return row["track"],row["seed"],row["count"]
    if len(set(map(key,paired)))!=24:
        raise ValueError("duplicate field")
    for a,b in zip(sorted(paired,key=key),sorted(mirrors,key=key)):
        if key(a)!=key(b):
            raise ValueError("missing mirrored field")
        by_grid = lambda row: sorted(row["cars"],key=lambda c:c["grid"])
        left,right = by_grid(a),by_grid(b)
        if ([c["plan"] for c in left]!=[c["plan"] for c in reversed(right)] or
                [c["q_ms"] for c in left]!=[c["q_ms"] for c in right]):
            raise ValueError("mirrored runs do not match")
    data = dict(solo=solo,duel=load("direct-duel-v2",80),field=paired+mirrors,
                feedback=load("feedback-v3",24),matched=load("feedback-matched",24))
    for group in (data["duel"],data["field"],data["matched"],data["feedback"]):
        for row in group:
            for car in row["cars"]:
                car.pop("laps",None)
    raw = json.dumps(data,separators=(",",":"),allow_nan=False).replace("<",r"\u003c")
    return (ROOT/"direct_report.html").read_text("utf8").replace("LAB_RESULTS",raw)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    html = assemble(args.folder)
    with args.output.open("x",encoding="utf8") as out:
        out.write(html)
