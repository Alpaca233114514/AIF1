"""Synthetic paired manifests. Never count these rows as races."""
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from energy_probe import TARGET, POLICY
from sport_report import audit
from multi_probe import MODES
from workshop import PRESETS
from wet_probe import GRID

STOPS = {"ww5":[5],"ww6":[6],"ww7":[7],"wwi":[5,10],"base":[5],"reverse":[7],
         "mhh":[3,7],"hmh":[4,7],"w7":[7],"w8":[8],"i4":[4],"i5":[5],"wiw":[5,7],
         "iww":[2,7],"splash":[5,6]}


def fixture():
    groups = {key:[] for key in ("lap","wet","lock","stint","qual","grids")}
    grid = list(range(22))

    def race(group,track,plans,**args):
        wet = group=="wet" or args.get("wet")
        cars = [dict(style=MODES[(i//9+i)%3] if group=="lock" else "normal",
                     pace=98 if wet else 106,grid=i+1,place=i+1,plan=p,stop_laps=STOPS[p][:],status="OK",time=1250.+i,
                     completed=12,hits=0,wear=[.5]) for i,p in enumerate(plans)]
        groups[group].append(dict(track=track,cars=cars,sanctions=[],**args))
        return cars

    tracks = ("miami","monza")
    for t,m in product(tracks,("all","off","fly")):
        groups["qual"].append(dict(track=t,mode=m,grid=grid))
        for p in ("all","duel","exit"):
            cars = race("lap",t,["base","reverse"]*11,mode=m,seat=TARGET,entries=grid,
                        draw=[850.]*12,recovered=[900.]*12,policy=p)
            for i,c in enumerate(cars):
                c["style"] = p if i==TARGET else POLICY[i%4]
    for t in tracks+("shanghai","suzuka"):
        groups["grids"].append(dict(track=t,entries=grid))
        for swap in (False,True):
            race("lock",t,[("base","reverse","mhh")[j//3%3] for j in grid],
                 seat=1,entry=1,swap=swap,entries=grid)
    wet = ("ww5","ww6","ww7","wwi")
    for t,b,p in product(tracks,(False,True),wet):
        plans = list(GRID)
        plans[2] = p
        race("wet",t,plans,plan=p,tread=b)
    dry = ("base","reverse","hmh","mhh")
    for w in (True,False):
        line = ("ww6","ww5","w7","ww7","wwi") if w else dry
        for soft,i,p in product((False,) if w else (False,True),(2,) if w else (2,7),wet if w else dry):
            plans = [line[j%len(line)] for j in grid]
            plans[i] = p
            race("stint","miami",plans,plan=p,wet=w,soft=soft,seat=i)
    return groups


class ManifestTests(unittest.TestCase):
    def run_report(self,groups):
        with TemporaryDirectory() as tmp:
            for k,rows in groups.items():
                (Path(tmp)/(k+".jsonl")).write_text("".join(json.dumps(r)+"\n" for r in rows),encoding="utf8")
            out = StringIO()
            with redirect_stdout(out):
                audit(Path(tmp))
            return [s.split()[-3] for s in out.getvalue().splitlines()]

    def test_stop_lap_is_checked_even_without_penalties(self):
        groups = fixture()
        self.assertEqual(self.run_report(groups),["True"]*62)
        groups["wet"][0]["cars"][2]["stop_laps"] = [6.]
        flags = self.run_report(groups)
        self.assertEqual((len(flags),flags.count("False")),(62,1))

    def test_grid_inputs(self):
        groups = fixture()
        for r in groups["wet"]:
            r["weather"] = "lasting"
            for car in r["cars"]:
                car["setup"] = PRESETS[0]
        groups["wet"][0]["cars"].reverse()
        self.assertEqual(self.run_report(groups),["True"]*62)
        groups["wet"][0]["cars"][-2]["setup"] = {}
        with self.assertRaisesRegex(ValueError,"setup"):
            self.run_report(groups)

    def test_pairing_contract(self):
        for change,reason in [
            (lambda g:g["stint"][1]["cars"][1].update(pace=94),"pace"),
            (lambda g:g["wet"][0]["cars"][2].update(style="attack"),"style"),
            (lambda g:g["wet"][0].update(weather="dry"),"weather"),
            (lambda g:g["lap"][0]["cars"][21].pop("pace"),"pace"),
            (lambda g:g["lock"][1].update(cap=70),"changed race inputs"),
            (lambda g:g["qual"].append(g["qual"][0]),"source grid"),
            (lambda g:g["lock"][1].update(seat=2,entry=2),"changed seat"),
            (lambda g:g["stint"][0].update(track="monza"),"changed track"),
            (lambda g:g["lap"][1].update(draw=[900.]),"energy series"),
            (lambda g:g["lap"][1].update(recovered=[float("nan")]*12),"energy series"),
            (lambda g:g["wet"][2].update(seat=0),"changed seat")]:
            groups = fixture()
            change(groups)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError,reason):
                self.run_report(groups)
