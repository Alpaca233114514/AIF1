"""Dynamic rain, tyre rules, private forecasts and season integrity."""
from collections import Counter
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, SkipTest
from unittest.mock import patch

from arena import recording
from direct import DirectQ, DirectRace
from game import IDS, GRIP19, RIGID, VEHICLE_MODEL
from grip20 import native, season
from grip20.weather import Film, WeatherRace
from ladder import Ladder, main
from test_grip20 import drive, straight
from tyres import Tyres
from verify import verify
from workshop import request, PRESETS


def film(kind="rain",seed=10):
    return Film("monza",5793.,12,kind,seed,native.Rules())


class WeatherTests(TestCase):
    def test_dry_wet_dry_and_interpolation(self):
        f = film()
        self.assertEqual(f.average,0.)
        for t in range(1,451):
            f.step(t*10)
        self.assertTrue(f.declared)
        self.assertGreater(f.average,.4)
        self.assertLess(f.average,.98)
        self.assertGreater(max(max(row)-min(row) for row in f.depth),.02)
        for x in (-79.5,12.4,471.,5792.9):
            self.assertAlmostEqual(f.sample(x,.4,5.),f.sample(x+5793.,.4,5.))
        for t in range(451,1451):
            f.step(t*10)
        self.assertEqual(f.average,0.)
        self.assertTrue(f.declared)
        self.assertFalse(any(f.rain))

    def test_public_short_forecast_and_local_showers(self):
        f = film("showers")
        f.refresh(f.start+10)
        data = f.conditions()
        self.assertEqual(data["rain_60"],list(f.rain_map(f.start+70)))
        self.assertNotIn("seed",data)
        data["rain_60"][0] = -100
        self.assertGreaterEqual(f.conditions()["rain_60"][0],0.)
        for t in range(f.start, f.end):
            f.update(t)
        self.assertFalse(f.declared)
        self.assertLess(min(row[1] for row in f.depth),.02)
        self.assertGreater(max(row[1] for row in f.depth),.1)

    def test_traffic_clears_only_driven_lanes_after_the_shared_step(self):
        a,b = film(),film()
        for f in (a,b):
            for row in f.depth:
                row[:] = [.8]*3
        visits = [(1.,0.,6.,6.,5),(20.,-.35,6.,4.,2),(0.,.6,6.,7.,6)]*10
        for f,order in ((a,visits),(b,reversed(visits))):
            for visit in order:
                f.passage(*visit)
            self.assertEqual(f.sample(0.,0.,6.),.8)
            f.step(10)
        self.assertEqual(bytes(a.depth),bytes(b.depth))
        self.assertLess(a.depth[0][1],a.depth[0][0])
        self.assertLess(a.depth[0][1],a.depth[8][1])

    def test_one_random_rain_round_per_cup(self):
        seen = set()
        for seed in range(200):
            key = f"{seed:032x}"
            public,draw = season.draw(IDS,key)
            self.assertEqual((public,draw),season.draw(IDS,key))
            self.assertNotIn("seed",public)
            self.assertEqual(public["policy"],season.CUP)
            self.assertEqual([v["weather"] for v in draw.values()],["rain"])
            seen.update(draw)
        self.assertEqual(seen,set(IDS))

    def test_ladder_allocation_and_inputs(self):
        choices = [season.ladder_weather(i) for i in range(100)]
        self.assertEqual(Counter(choices),dict(dry=80,showers=12,rain=8))
        for bad in (-1,100,True,91.5):
            with self.assertRaises(ValueError):
                season.ladder_weather(bad)
        key = "1"*32
        for index in range(20):
            self.assertEqual(season.ladder_draw(index,key),season.ladder_draw(index,key))
        self.assertNotEqual(season.ladder_draw(0,key),season.ladder_draw(1,key))
        self.assertNotEqual(season.ladder_draw(0,key),season.ladder_draw(0,"0"*32))

    def test_legacy_draw_keeps_two_rounds_and_original_commitment(self):
        key = "0"*32
        calendar = ("shanghai","monaco","barcelona","miami","monza","silverstone","suzuka","spa","abudhabi")
        public,draw = season.draw(calendar,key,season.LEGACY_CUP)
        self.assertEqual(public,dict(version="surface-3",
            commitment="30ba5bd32404bdb5dd2351568bd4769a9bfea45e84aeb3ab43ad157f780a82c7"))
        self.assertEqual(draw,dict(monaco=dict(version="surface-3",weather="rain",seed=6216229814577165697),
                                 barcelona=dict(version="surface-3",weather="showers",seed=2428118992783530717)))
        events = [dict(track=t,mode="grand_prix",weather_draw=public,surface=draw.get(t)) for t in calendar]
        events[-1]["weather_reveal"] = key
        season.validate(events,calendar)
        with self.assertRaises(ValueError):
            season.validate(events,calendar,key,season.CUP)

    def test_schedule_reveal_and_audit(self):
        key = "9"*32
        public,draw = season.draw(IDS,key)
        races = [dict(track=t,mode="grand_prix",weather_draw=public,surface=season.conditions(draw,t,season.CUP))
                 for t in IDS]
        season.validate(races[:-1],IDS,key)
        with self.assertRaises(ValueError):
            season.validate(races,IDS)
        races[-1]["weather_reveal"] = key
        season.validate(races,IDS)
        with self.assertRaises(ValueError):
            season.validate(races,IDS,1234)
        races[0]["surface"] = {"weather":"invented"}
        with self.assertRaises(ValueError):
            season.validate(races,IDS)

    def test_season_lock_survives_retry_and_private_key_is_withheld(self):
        with TemporaryDirectory() as tmp, patch("ladder.preflight",return_value={}):
            db = Path(tmp)/"race.db"
            fixture = Path(tmp)/"fixture.py"
            fixture.write_text("pass\n",encoding="utf-8")
            with closing(Ladder(db)) as league:
                for t in ("A","B"):
                    request(t,"build",PRESETS[0],db=db)
                    league.register(t,fixture)
                with patch.object(league,"weekend",side_effect=RuntimeError("interrupt")) as weekend:
                    with self.assertRaisesRegex(RuntimeError,"interrupt"):
                        league.cup("season",1,False)
                    plan = deepcopy(weekend.call_args.args[0])
                    first = league.weather_key("season")
                    with self.assertRaisesRegex(RuntimeError,"interrupt"):
                        league.cup("season",1,False)
                    self.assertEqual(plan,weekend.call_args.args[0])
                summary = league.cup("season",0,False)
                self.assertNotIn(first,json.dumps(summary))
                self.assertEqual(plan["weather_draw"],summary["weather_draw"])
                self.assertEqual(plan["vehicle_model"],VEHICLE_MODEL)
                self.assertEqual(plan["stewarding"],"contact-6")
                self.assertEqual(first,league.weather_key("season"))
                self.assertEqual(summary["weather_draw"]["policy"],season.CUP)
                self.assertEqual(league.cup("season",0,False,season_weather=True),summary)

                def played(plan,roster,name,prior):
                    event = dict(plan,cars=[])
                    with league.db:
                        league.db.execute("INSERT INTO races(rules,series,data) VALUES(?,?,?)",
                                          (league.race_rules(name),name,json.dumps(event)))
                    return event

                with patch.object(league,"weekend",side_effect=played):
                    partial = league.cup("season",len(IDS)-1,False)
                    self.assertNotIn(first,json.dumps(partial))
                    self.assertFalse(partial["complete"])
                    result = league.cup("season",1,False)
                    self.assertTrue(result["complete"])
                    self.assertEqual(result["weather_reveal"],first)
                    self.assertEqual(Counter(e["surface"]["weather"] for e in result["events"]),dict(dry=len(IDS)-1,rain=1))
                    season.validate(result["events"],IDS)
                    self.assertEqual(result["events"][-1]["weather_reveal"],first)

    def test_ladder_ticket_is_locked_before_q_and_across_processes(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"race.db"
            with closing(Ladder(db,shared=True,physics=RIGID)) as league:
                with patch("ladder.weekend.qualify",side_effect=RuntimeError("unavailable")):
                    with self.assertRaisesRegex(RuntimeError,"unavailable"):
                        league.weekend(dict(track=IDS[0],teams=[]),{},"",0)
                locked = league.db.execute("SELECT ticket FROM weather_tickets").fetchone()[0]
                current = league.race_rules()
                original = league.race_rules("cup")
            with closing(Ladder(db,shared=True,physics=RIGID)) as league:
                with patch("grip20.season.create",side_effect=AssertionError("redraw")):
                    self.assertEqual(league.weather_ticket(0),locked)
                self.assertNotEqual(league.weather_ticket(1),locked)
                for flag in ("energy","recharge"):
                    setattr(league,flag,True)
                    self.assertNotEqual(league.weather_ticket(0),locked)
                    self.assertTrue(league.race_rules().startswith(current+"-"))
                    setattr(league,flag,False)
                league.fixed_weather = True
                self.assertTrue(league.race_rules().endswith("-surface-2"))
                self.assertNotEqual(current,league.race_rules())
                self.assertEqual(league.race_rules("cup"),original)
                with self.assertRaisesRegex(ValueError,"read-only"):
                    league.weekend({},{},"",0)
            args = ["ladder","board","--db",str(db),"--samples","0"]
            with patch("sys.argv",args+["--fixed-weather"]):
                self.assertTrue(main()["rules"].endswith("-surface-2"))
            with patch("sys.argv",args+["--physics",GRIP19,"--fixed-weather"]):
                with self.assertRaisesRegex(ValueError,"Grip-20"):
                    main()
            with patch("sys.argv",args):
                self.assertEqual(main()["rules"],current)
            with patch("sys.argv",args+["--physics",GRIP19]):
                self.assertTrue(main()["rules"].endswith("-surface-2"))


class DynamicRaceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            native.library()
        except native.CompilerUnavailable as exc:
            raise SkipTest(str(exc)) from exc

    def game(self,mode="short",weather="rain",seed=10):
        return WeatherRace(1,0,[PRESETS[0]],mode=mode,physics=RIGID,track="monza",
                           weather=weather,weather_seed=seed)

    def test_dry_q_legacy_and_telemetry(self):
        q = DirectQ(1,0,physics=RIGID,stage="Q",track="monza")
        self.assertNotIn("surface",q.header())
        with self.assertRaises(ValueError):
            WeatherRace(1,0,mode="short",physics=GRIP19,weather="rain",weather_seed=10)
        for mode in ("gp","short"):
            g = self.game(mode)
            obs = json.loads(g.encode(0))
            self.assertNotIn("seed",obs["surface"])
            self.assertEqual(obs["car"]["available_sets"]["WET"],3)
            self.assertEqual(g.header()["surface"]["seed"],10)
            g.step({0:g.decode(0,"D .5 0 0 5")})
            self.assertEqual(g.cars[0]["compound"],"INTER")
            self.assertEqual(g.stock[0][4],3)
            self.assertFalse(g.tyre_eligible(g.cars[0]))
            self.assertEqual(len(g.frame()["cars"][0]["wheel_water"]),4)

    def test_dry_surface_is_indistinguishable_before_forecast_and_keeps_dry_pace(self):
        dry = self.game(weather="dry")
        future = self.game(weather="showers")
        self.assertGreater(future.film.start,125)
        plain = DirectRace(1,0,[PRESETS[0]],mode="short",physics=RIGID,track="monza")
        for _ in range(35):
            self.assertEqual(dry.encode(0),future.encode(0))
            self.assertEqual(dry.encode(0),json.dumps(dry.observe(0),separators=(",",":"))+"\n")
            for game in (dry,future,plain):
                game.step({0:game.decode(0,"D .55 0 0 0")})
            for field in ("s","v","wear","energy_kj"):
                self.assertEqual(dry.cars[0][field],plain.cars[0][field])
        self.assertEqual(dry.film.second,3)
        self.assertFalse(dry.film.declared)
        self.assertFalse(dry.tyre_eligible(dict(used=["MEDIUM","WET"])))
        self.assertTrue(dry.tyre_eligible(dict(used=["MEDIUM","HARD"])))

    def test_wet_exemption_requires_driving_on_water(self):
        g = self.game()
        g.fit(0,6)
        c = g.cars[0]
        c["used"] = ["WET","MEDIUM"]
        self.assertFalse(g.tyre_eligible(c))
        g.film.declared = True
        self.assertFalse(g.tyre_eligible(c))
        g.check_entry(0,160.)
        self.assertEqual(c["wet_distance"],0.)
        y = g.engine.grid.outputs[0]
        y.mean_load[:] = (3000.,)*4
        y.water[:] = (.7,)*4
        g.check_entry(0,70.)
        self.assertFalse(g.tyre_eligible(c))
        g.check_entry(0,30.)
        self.assertTrue(g.tyre_eligible(c))
        g.film.declared = False
        c["used"] = ["SOFT","HARD"]
        self.assertTrue(g.tyre_eligible(c))

    def test_weather_wire_matches_each_observation_across_seconds(self):
        g = WeatherRace(2,0,[PRESETS[0]]*2,mode="short",physics=RIGID,track="monza",
                        weather="rain",weather_seed=8)
        for _ in range(12):
            for i in range(2):
                self.assertEqual(g.encode(i),json.dumps(g.observe(i),separators=(",",":"))+"\n")
            g.step({i:g.decode(i,"D .5 0 0 0") for i in range(2)})

    @staticmethod
    def capacity(kind,water,life=1.,speed=48.):
        g = straight(speed)
        t = g.rubber[0] = WeatherRace.make_tyre(None,kind) if kind>=5 else Tyres(kind,range_top=5)
        t.life[:] = [life]*4
        t.skin[:],t.core[:] = [t.opt]*4,[t.opt]*4
        t.refresh()
        grid = g.engine.grid
        grid.rules.cells_per_m = 64/g.length
        for row in grid.rules.water:
            row[:] = [water]*3
        drive(g)
        y = grid.outputs[0]
        return sum(y.limit)/sum(y.load),max(y.aquaplane)

    def test_intermediate_has_a_window_and_worn_grooves_drain_less(self):
        for depth,winner in ((0.,1),(.35,5),(.88,6)):
            values = {k:self.capacity(k,depth)[0] for k in (1,5,6)}
            self.assertEqual(max(values,key=values.get),winner)
        fresh,planing = self.capacity(6,1.,speed=70.)
        worn,slide = self.capacity(6,1.,life=.25,speed=70.)
        self.assertLess(worn,fresh)
        self.assertGreater(slide,planing)
        self.assertEqual(self.capacity(1,0.,speed=85.)[1],0.)

    def test_wheel_water_samples_both_sides(self):
        g = straight(45.)
        z = g.engine.grid
        z.rules.cells_per_m = 64/g.length
        for row in z.rules.water:
            row[:] = (0.,.45,1.)
        c = drive(g)["cars"][0]
        self.assertGreater(c["wheel_water"][0],c["wheel_water"][1])
        self.assertLess(c["wheel_grip"][0],c["wheel_grip"][1])

    def test_weather_replay_and_tamper_detection(self):
        g = self.game(seed=4)
        log = recording.Recorder(g,["fixture"],actions_only=True)
        g.sample_stride = log.stride
        while not g.done and g.turn<200:
            frame = g.step({0:g.decode(0,"D 0 0 0 6")})
            log.append(frame,g.turn,g.done)
        log.doc["result"] = g.result()
        replay = json.loads(json.dumps(log.doc,allow_nan=False))
        self.assertEqual(verify(replay,expand=True),g.turn)
        from arena_export import project, pack_playback
        import base64, gzip
        public = project(replay,"monza",["fixture"],{})
        packed = pack_playback(public)
        self.assertNotIn("rain",packed["surface"])
        self.assertNotIn("seed",packed["surface"])
        data = json.loads(gzip.decompress(base64.b64decode(packed["packed"])))
        for key in ("v","lateral_v","vertical_v"):
            column = packed["poseKeys"].index(key)
            self.assertEqual(data["poses"][-1][0][column], round(replay["frames"][-1]["cars"][0][key],5))
        self.assertEqual(data["surface"]["rain"],[x["surface"]["raining"] for x in replay["frames"]])
        self.assertEqual(len(data["frames"]),len(data["surface"]["rain"]))
        replay["frames"][1]["surface"]["depth"][0][0] += 1
        with self.assertRaisesRegex(ValueError,"state mismatch"):
            verify(replay)
