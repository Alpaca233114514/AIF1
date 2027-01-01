import base64
import gzip
import json
import tempfile
import unittest
from pathlib import Path

from arena_export import official_moments, export, preview, project, website, race_records


COMMUNITY = {"adachi.webp", "bokuyaba.webp", "bloom-into-you.webp", "botan.webp", "saki.webp", "irreel.webp", "404.webp"}


class ArenaExportTests(unittest.TestCase):
    def test_pit_line_timing_by_ticket_and_incident(self):
        events = [dict(event="CROSS_LINE", turn=505, seat=1, incident_id=3, corridor="entry", others=[]),
                  dict(event="CROSS_LINE", turn=509, seat=1, incident_id=4, corridor="exit"),
                  dict(event="INBOUND", turn=516, seat=0)]
        stats = dict(pit_events=events, tickets=[[], [dict(id=7, seat=1, incident_id=3, status="PENDING")]],
                     penalties=[dict(turn=516, seat=1, reason="pit_line", id=7, seconds=5)])
        def penalty():
            rows, _ = official_moments(stats, ["A", "B", "C"], .1)
            return rows[0]
        m = penalty()
        self.assertEqual((m["crossTime"], m["entryTime"], m["time"]), (50.5, 51.6, 51.6))
        events.append(dict(event="INBOUND", turn=515, seat=2))
        self.assertIsNone(penalty()["entryTime"])
        events[0]["others"] = [2]
        self.assertEqual(penalty()["entryTime"], 51.5)
        ticket = stats["tickets"][1][0]
        ticket["incident_id"] = 4
        self.assertNotIn("entryTime", penalty())
        del ticket["incident_id"]
        self.assertNotIn("crossTime", penalty())

    def test_tread_channels_and_legacy_life(self):
        car = dict(s=2, tyres=dict(life=[1., .5, .25, 0]), graining=[0, .25, .5, 1],
                   flat_spot=[0, .00016, 0, 0], blistering=[0]*4, wheel_water=[1]*4, release_turn=7)
        frames = [dict(turn=0, cars=[dict(s=0)]), dict(turn=1, cars=[car])]
        doc = dict(header=dict(format="AIF1/1", track="shanghai", physics="grip-20", dt=.1),
                   names=["A"],frames=frames)
        def project_car():
            result = project(doc, "shanghai", ["A"], {})
            for row in result["poses"]:
                self.assertEqual(len(row[0]), len(result["poseKeys"]))
            return result, dict(zip(result["poseKeys"], result["poses"][1][0]))

        result, pose = project_car()
        self.assertIsNone(result["poses"][0][0][result["poseKeys"].index("graining_u8")])
        self.assertEqual(pose["life_u8"], 0x004080ff)
        self.assertEqual(pose["graining_u8"], 0xff804000)
        self.assertEqual(pose["flat_spot_u8"], 0x00000100)
        self.assertEqual(pose["blistering_u8"], 0)
        self.assertEqual(pose["wheel_water_u8"], 0xffffffff)
        self.assertEqual(pose["release_turn"], 7)
        frames[1]["telemetry"] = [{}]
        result, pose = project_car()
        self.assertNotIn("life_u8", pose)
        self.assertEqual(result["telemetry"][1][0][4], [100,50,25,0])
        doc["header"]["physics"] = "grip-19"
        _, pose = project_car()
        self.assertFalse(any(key.endswith("_u8") for key in pose))

    def test_weaving_is_not_a_collision(self):
        names = ["A","B"]
        review = dict(turn=59,seat=0,other=1,reason="weaving",decision="penalty",covers=[13,38,59])
        penalty = dict(turn=59,seat=0,reason="weaving",seconds=5)
        doc = dict(header=dict(format="AIF1/1",track="shanghai",dt=.1),names=names,
                   frames=[dict(turn=i,cars=[dict(s=i),dict(s=i-10)]) for i in (0,13,38,59)],
                   result=dict(stats=dict(reviews=[review],penalties=[penalty])))
        labels = [m["label"] for m in project(doc,"shanghai",names,{})["moments"]]
        self.assertEqual(labels,["A · 反复变线封堵 B +5s"])

    def test_blue_flag_is_not_a_collision(self):
        names = ["A","B"]
        reviews = [dict(turn=i,seat=0,other=1,reason="blue_flag",decision=d)
                   for i,d in enumerate(("warning","penalty"),1)]
        penalties = [dict(turn=2,seat=0,reason="blue_flag",seconds=5)]
        doc = dict(header=dict(format="AIF1/1",track="shanghai",dt=.1),names=names,
                   frames=[dict(turn=i,cars=[dict(s=i),dict(s=i-10)]) for i in range(3)],
                   result=dict(stats=dict(reviews=reviews,penalties=penalties)))
        labels = [m["label"] for m in project(doc,"shanghai",names,{})["moments"]]
        self.assertEqual(labels,["A / B · 蓝旗让行警告","A · 蓝旗未让行 B +5s"])

    def test_slow_driving_not_reported_as_contact(self):
        names = ["A", "B"]
        rows = [[dict(s=0),dict(s=0)], [dict(s=10,flag="BLACK_WHITE",reason="slow_driving"),dict(s=11)],
                [dict(s=20,flag="BLACK",reason="slow_driving"),dict(s=23,flag="RETIRED",reason="race_time_limit")]]
        reviews = [dict(turn=i,seat=0,reason="slow_driving",decision=d)
                   for i,d in enumerate(("warning","disqualified"),1)]
        doc = dict(header=dict(format="AIF1/1", track="shanghai", dt=.1), names=names,
                   frames=[dict(turn=i, cars=row) for i,row in enumerate(rows)], result=dict(stats=dict(reviews=reviews)))
        labels = [m["label"] for m in project(doc,"shanghai",names,{})["moments"]]
        self.assertEqual([s for s in labels if "持续慢驶" in s],["A · 持续慢驶 · 黑白旗警告","A · 持续慢驶 · 黑旗"])
        self.assertIn("B · 比赛时间到 · 未完赛",labels)
        self.assertFalse(any("撞击" in s for s in labels))

    def test_record_cycles_and_penalties(self):
        leaders = {}
        def race(physics="grip-17", laps=2, penalty=5):
            cars = [dict(team=n,status="OK",classified=True,finish=t,lap_start=t,completed=2,
                         penalty_s=penalty if n=="A" else 0) for n,t in zip("AB",[199,200])]
            event = dict(track="shanghai",distance="short",cars=cars)
            frames = [dict(cars=[dict(completed=i,last_lap=t,lap_start=end,limits_count=count)
                                 for t,end,count in row]) for i,row in enumerate([
                                     [(100,100,0),(100.000001,100.000001,0)],
                                     [(99,199,1),(99.999999,200,0)]],1)]
            replay = dict(header=dict(physics=physics,rules="short",dt=.1,laps=laps),names=list("AB"),
                          frames=frames,result=dict(stats={}))
            race_records(replay,event,leaders)
            return event.get("records",[])
        first, second, total = race()
        self.assertFalse(first["current"])
        self.assertEqual((second["gain"],second["seat"]),(.000001,1))
        self.assertEqual((total["kind"],total["seat"],total["elapsed"]),("race",1,200))
        self.assertEqual(race(),[])
        self.assertEqual(race(laps=3),[])
        self.assertEqual(race(penalty=0)[0]["elapsed"],199)
        self.assertFalse(total["current"])
        self.assertTrue(second["current"])
        self.assertEqual(len(race("grip-18")),3)

    def test_penalty_exactly_on_crossing_invalidates_ending_lap(self):
        event = dict(track="shanghai", distance="short", cars=[dict(team="A", status="OK", classified=True)])
        replay = dict(header=dict(physics="grip-17", rules="short", dt=.1, laps=3), names=["A"],
                      frames=[dict(cars=[dict(completed=1, lap_start=100.3, last_lap=100.3)]),
                              dict(cars=[dict(completed=2, lap_start=201.3, last_lap=101)])],
                      result=dict(stats=dict(penalties=[dict(seat=0, turn=1003)])))
        race_records(replay, event, {})
        self.assertEqual([r["lap"] for r in event["records"]], [2])

    def test_baked_garage_only_exports_the_wrap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            garage = root / "garage.html"
            wrap = b"RIFF1234WEBPtest"
            def block(name, data):
                encoded = base64.b64encode(gzip.compress(data)).decode()
                return f'<script type="application/octet-stream" id="{name}">{encoded}</script>'
            garage.write_text(block("art-gpt", b"original") + "\n" + block("wrap-gpt", wrap), "utf8")
            website(dict(events=[]), root / "site", garage)
            assets = root / "site/aif1-3d"
            self.assertEqual((assets / "gpt-atlas.webp").read_bytes(), wrap)
            self.assertEqual({p.name for p in assets.glob("*.webp")}, COMMUNITY | {"gpt-atlas.webp"})
            self.assertIn('"gpt-atlas": "gpt-atlas.webp"', (assets / "art.js").read_text("utf8"))

    def test_meow_panels_and_driverless_web_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "webp"):
                preview(dict(events=[]), root)
            (root / "gpt.webp").write_bytes(b"side-panel")
            data = dict(events=[])
            website(data, root / "site", root)
            assets = root / "site/aif1-3d"
            self.assertEqual((assets / "gpt.webp").read_bytes(), b"side-panel")
            self.assertIn('"gpt": "gpt.webp"', (assets / "art.js").read_text("utf8"))
            module = (assets / "garage.js").read_text("utf8")
            studio = base64.b64decode(json.loads(module.removeprefix("export default "))).decode()
            self.assertTrue("<!-- arena-panels -->" in studio)
            manifest = (assets / "art.js").read_text("utf8")
            root = Path(__file__).resolve().parents[1]
            originals = {'yakumo': 'assets/08/s01.glb', 'saigyouji': 'assets/09/s01.glb',
                         'duet': 'models/52-duet.glb', 'wink': 'models/53-wink.glb',
                         'lindverne': 'models/66-lindverne.glb',
                         'geminitwins': 'models/27-geminitwins.glb'}
            for key, path in originals.items():
                original = root / path
                self.assertTrue((assets / f'{key}.glb').read_bytes() == original.read_bytes())
                self.assertTrue(f'"{key}": "{key}.png"' in manifest)
                self.assertTrue((assets / f'{key}.png').read_bytes().startswith(b'\x89PNG'))
            self.assertTrue('"gpt": "gpt.webp"' in manifest)
            self.assertFalse('type="application/octet-stream" id="art-' in studio)
            self.assertFalse((assets / "arena-driver.mjs").exists())
            self.assertNotIn("arena-driver", (assets / "arena-3d.js").read_text("utf8"))

    def setUp(self):
        self.name = "A</script><script>alert(1)</script>"
        self.car = dict(grid=1, team=self.name, place=1, finish=105, ticket="private",
                        q_file="private", version=1, status="OK")
        self.event = dict(id=8, track="shanghai", cars=[self.car], file="/private/race.json.gz")
        self.history = dict(events=[self.event])
        self.board = dict(standings=[dict(team=self.name, rank=1, rating=1500, files="private")])
        self.result = dict(names=[self.name], score=[2], stats=dict(track="shanghai", cars=[self.car]),
                           bots=["private"])

    def test_public_fields_and_embedded_json(self):
        data = export(self.board, self.history, self.result)
        self.assertNotIn("private", json.dumps(data))
        self.assertNotIn(self.name, preview(data))
        self.assertNotIn("playback", data["events"][0])
        self.assertEqual(data["events"][0]["cars"][0]["team"], self.name)

    def test_legacy_season_title_in_both_exports(self):
        data = dict(boardLabel="AIF1 · 赛季总榜", events=[], myId="AIF1")
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory) / "site"
            website(data, site)
            self.assertTrue((site / "LICENSE.txt").is_file())
            self.assertTrue((site / "aif1-3d/fuhd.js").is_file())
            self.assertTrue((site / "aif1-3d/temporal.js").is_file())
            self.assertTrue((site / "aif1-3d/arena-newyear.js").is_file())
            self.assertEqual({p.name for p in site.rglob("*.webp")}, COMMUNITY)
            assets = site / "aif1-3d"
            art = (assets / "art.js").read_text("utf8")
            for name in COMMUNITY:
                self.assertIn(f'"{Path(name).stem}": "{name}"', art)
                self.assertEqual((assets / name).read_bytes(),
                                 (Path(__file__).resolve().parents[1] / "assets/community" / name).read_bytes())
            manifest = json.loads((site / "season.json").read_text("utf8"))
        self.assertEqual(manifest["boardLabel"], "AIF1 · 赛季总榜")
        self.assertEqual(manifest["myId"], "AIF1")
        html = preview(data)
        self.assertIn("AIF1 · 赛季总榜", html)
        self.assertIn('id="aif1-newyear"', html)
        self.assertEqual(data["boardLabel"], "AIF1 · 赛季总榜")

    def test_track_and_order(self):
        doc = dict(header=dict(format="AIF1/1", track="shanghai", dt=.1), names=[self.name],
                   frames=[dict(turn=i, cars=[dict(s=i*6)]) for i in range(8)], result=self.result)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "race.json.gz"
            with gzip.open(path, "wt", encoding="utf-8") as f:
                json.dump(doc, f)
            data = export(self.board, self.history, replays=path.parent, featured=path)
            self.assertEqual(data["featured"], data["events"][0]["playback"])
            self.assertEqual(data["featured"]["frames"], [[i / 10, i * 6] for i in range(8)])
            self.assertEqual(data["featured"]["moments"], [])
            self.assertEqual(len(data["layouts"]["shanghai"]["path"]), 360)
            self.assertNotIn("private", json.dumps(data))
            self.event["track"] = "monaco"
            with self.assertRaises(ValueError):
                export(self.board, self.history, replays=path.parent)
            self.event["track"] = "shanghai"
            self.car["team"] = "Other"
            with self.assertRaises(ValueError):
                export(self.board, self.history, replays=path.parent)

    def test_public_diagnostics(self):
        design = json.loads(Path(__file__).with_name("designs").joinpath("apex.json").read_text("utf8"))
        doc = dict(header=dict(format="AIF1/1", track="shanghai", dt=.1, physics="grip-11",
                               designs=[dict(design, secret="private", cooling=dict(design["cooling"], secret="private"))],
                               pit_lane=dict(entry=-10, exit=25, boxes=[-5], side=1, limit=20, secret="private")),
                   names=[self.name],
                   frames=[dict(turn=i, cars=[dict(s=i*6, stops=i, left=1.2, steer=.02, v=60,
                                                  ghost=bool(i), lane="IN", pit=dict(wait=23, serving=5, request=2,
                                                  denial=None, secret="private"), secret="private")]) for i in range(2)],
                   result=dict(self.result, bots=[dict(avg_ms=.2, p99_ms=.5, max_ms=2,
                                                      faults=["private"], stderr="private")]))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "race.json.gz"
            with gzip.open(path, "wt", encoding="utf-8") as f:
                json.dump(doc, f)
            data = export(self.board, self.history, featured=path)
            self.assertNotIn("private", json.dumps(data))
            self.assertEqual(data["featured"]["timings"][0]["faults_count"], 1)
            self.assertEqual(data["featured"]["moments"][0]["time"], .1)
            race = data["featured"]
            self.assertEqual(race["designs"], [design])
            self.assertEqual(data["layouts"]["shanghai"]["id"], "shanghai")
            self.assertEqual(race["pitLane"]["boxes"], [-5])
            self.assertEqual(race["pitLane"]["limit"], 20)
            self.assertEqual(race["track"], "shanghai")
            self.assertEqual(dict(zip(race["poseKeys"], race["poses"][1][0])),
                             dict(left=1.2, steer=.02, v=60, ghost=True, lane="IN", stops=1,
                                  pit_wait=23, pit_serving=5, pit_request=2, pit_denial=None))

    def test_late_ghost_and_single_contact_verdict(self):
        names=["A","B"]
        frames=[dict(turn=0,cars=[dict(s=0,finish=None),dict(s=-8,finish=None)]),
                dict(turn=1,cars=[dict(s=2,finish=.1,ghost=True),dict(s=-7,finish=None)])]
        reviews=[dict(turn=1,seat=1,other=0,reason="rear_end",decision="penalty",intent="suspected"),
                 dict(turn=0,seat=0,other=1,reason="contact",decision="racing_incident")]
        penalties=[dict(turn=1,seat=1,reason="rear_end",seconds=10)]
        doc=dict(header=dict(format="AIF1/1",track="shanghai",dt=.1,physics="grip-12"),
                 names=names,frames=frames,result=dict(stats=dict(reviews=reviews,penalties=penalties)))
        race=project(doc,"shanghai",names,{})
        key=race["poseKeys"].index("ghost")
        self.assertEqual([[c[key] for c in row] for row in race["poses"]],[[None,None],[True,None]])
        self.assertEqual([e["kind"] for e in race["moments"]],["review","penalty"])
        self.assertIn("不处罚",race["moments"][0]["label"])
        self.assertIn("疑似主动撞击",race["moments"][1]["label"])
        self.assertEqual(race["flags"],["GREEN","GREEN"])

    def test_live_leader_excludes_retired_and_disqualified(self):
        names = ["A", "B", "C"]
        frames = [
            [dict(s=30), dict(s=20), dict(s=10)],
            [dict(s=40, flag="RETIRED"), dict(s=35), dict(s=20)],
            [dict(s=40, flag="RETIRED"), dict(s=39, flag="BLACK"), dict(s=30)],
            [dict(s=40, flag="RETIRED"), dict(s=39, flag="BLACK"), dict(s=35, flag="RETIRED")],
        ]
        doc = dict(header=dict(format="AIF1/1", track="shanghai", dt=.1), names=names,
                   frames=[dict(turn=i, cars=row) for i, row in enumerate(frames)])
        moments = project(doc, "shanghai", names, {})["moments"]
        self.assertEqual([(m["time"], m.get("seat"), m["label"]) for m in moments if "取得领先" in m["label"]],
                         [(.1, 1, "B · 取得领先"), (.2, 2, "C · 取得领先")])

    def test_full_race_signals(self):
        doc = dict(header=dict(format="AIF1/1", track="shanghai", dt=.1, physics="grip-11", laps=12),
                   names=[self.name], frames=[dict(turn=i, cars=[dict(s=i*6, lap=1, v=60, penalty_s=p,
                   tyres=dict(life=[.92]*4, temperature=[80]*4), wheel_load=[2000]*4)],
                   control=dict(flag="YELLOW" if i==1 else "GREEN"), actions=[dict(secret="private")],
                   telemetry=[dict(throttle=.75, brake=0, secret="private")]) for i,p in enumerate([0,5,0])],
                   result=dict(self.result, stats=dict(self.result["stats"],
                               penalties=[dict(turn=1, seat=0, reason="yellow_speed", seconds=5)])))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "race.json.gz"
            with gzip.open(path, "wt", encoding="utf-8") as f:
                json.dump(doc, f)
            data = export(self.board, self.history, featured=path, packed=True)
            race = data["featured"]
            self.assertEqual(race["laps"], 12)
            self.assertGreater(len(data["layouts"]["shanghai"]["guide"]), 1000)
            self.assertEqual([m["kind"] for m in race["moments"]], ["control","penalty","control","control"])
            rows = json.loads(gzip.decompress(base64.b64decode(race["packed"])))
            self.assertNotIn("private", json.dumps(rows))
            self.assertEqual(rows["flags"], ["GREEN","YELLOW","GREEN"])
            self.assertEqual(rows["telemetry"][1][0][:6], [.75,0,None,[2000]*4,[92]*4,[80]*4])


if __name__ == "__main__":
    unittest.main()
