import tempfile
import unittest
from pathlib import Path

from game import GRIP19, ROOT
from grand_prix import GrandPrix, LADDER_VERSION
from arena import budget
from ladder import Ladder, audit
from ladder_rules import points
from tyres import Tyres
from workshop import request, PRESETS
from verify import verify


class GrandPrixTests(unittest.TestCase):
    def test_probe_uses_the_requested_grid_size(self):
        from gp_probe import probe_grid
        for size in (2, 8, 9, 22):
            names, drivers, designs = probe_grid(size)
            self.assertEqual((len(set(names)), len(drivers), len(designs)), (size,)*3)
            self.assertTrue(all((ROOT/"drivers"/file).is_file() for file in drivers))
        for size in (1, 23):
            with self.assertRaises(ValueError):
                probe_grid(size)

    def test_grid_encoding_matches_protocol(self):
        from game import Game
        g = GrandPrix(22,0,track="shanghai",mode="short")
        for _ in range(3):
            for i in range(22):
                self.assertEqual(g.encode(i),Game.encode(g,i))
            g.step({})

    def test_wire_preview_wraps_without_caching_live_limits(self):
        from game import Game
        for track in ("shanghai", "monaco", "spa"):
            with self.subTest(track=track):
                g = GrandPrix(2,0,track=track,mode="short")
                g.turn = 40
                for car in g.cars:
                    car["s"] = g.length - .25
                g.rubber[1].life = [.2]*4
                g.rubber[1].refresh()
                for seat in (0,1,0):
                    self.assertEqual(g.encode(seat),Game.encode(g,seat))
                self.assertNotEqual(g.observe(0)["limits"],g.observe(1)["limits"])
                preview = g.observe(0)["preview"]
                preview[0][0] = 12345
                self.assertEqual(g.encode(1),Game.encode(g,1))
                g.step({})
                for seat in (0,1):
                    self.assertEqual(g.encode(seat),Game.encode(g,seat))

    def test_new_grids_and_boxes(self):
        for track,turns in (("monza",11),("silverstone",18),("suzuka",18),("spa",19),("abudhabi",16)):
            with self.subTest(track=track):
                g = GrandPrix(22,0,track=track,mode="short")
                self.assertEqual(len(g.checkpoints),turns*3)
                self.assertEqual(len(set(g.boxes)),22)
                self.assertGreater(g.boxes[0],g.entry+48)
                self.assertLess(g.boxes[-1],g.exit-45)
                self.assertEqual(len(g.cars),22)
                self.assertEqual(g.header()["physics"],GRIP19)

    def test_suzuka_crossing_is_not_a_contact(self):
        g = GrandPrix(2,0,track="suzuka",mode="short")
        bottom,top = g.cars
        bottom["s"],top["s"] = 2554.,4925.
        a,b = (g.rows[g.index(c["s"])] for c in g.cars)
        self.assertLess((a[1]-b[1])**2+(a[3]-b[3])**2,9)
        self.assertGreater(b[2]-a[2],10)
        self.assertGreater(abs(g.control.gap(top,bottom)),2300)

    def test_twelve_laps_and_archive(self):
        for track,laps in (("shanghai",54),("monaco",78),("barcelona",63),("miami",54)):
            race=GrandPrix(1,0,track=track,mode="short")
            self.assertEqual(race.header()["laps"],12)
            self.assertEqual(race.observe(0)["total_laps"],12)
            self.assertEqual(race.scale,laps/12)
            self.assertEqual(race.max_ticks,30000)
            self.assertEqual(race.match_ms,budget.policy(mode="short")["match_ms"])
            old=GrandPrix(1,0,track=track,mode="short",legacy_six=True)
            self.assertEqual(old.laps,6)
            self.assertGreater(race.service,old.service)
            self.assertEqual(race.service,25)
            self.assertEqual(race.cap,race.transit)
            self.assertLess(race.transit,old.transit)
            self.assertNotEqual(race.rules,old.rules)

    def test_truncated_compact_replay(self):
        g = GrandPrix(1,0)
        g.sample_stride = 10
        first = g.frame()
        tick = g.step({0:g.decode(0,"95 0 0 3")})
        self.assertNotIn("cars",tick)
        result = dict(g.result(),match_wall_exceeded=True,limits={"match_wall_ms":600000},wall_ms=600001)
        doc = dict(header=g.header(),names=["Driver"],actions=[tick["actions"]],stride=10,
                   frames=[first],result=result)
        self.assertEqual(verify(doc),1)
        self.assertEqual(doc["header"].pop("finish_required"),1)
        self.assertEqual(verify(doc),1)
        doc["actions"][0][0]["pit"]=1
        with self.assertRaises(ValueError):
            verify(doc)

    def test_stock_and_release(self):
        g = GrandPrix(2,0,physics="grip-13")
        g.step({0:dict(v=70,pit=3)})
        g.stock[0][2]=0
        g.step({0:dict(v=70,pit=3)})
        self.assertEqual(g.pits[0]["request"],0)
        a,b=g.cars
        a.update(lane="OUT",s=g.length+g.exit-1,completed=1,v=g.cap,left=0.)
        g.pits[0]["line"]=g.length
        b.update(s=g.exit-2,v=60.)
        g.pit_step(0,False)
        self.assertTrue(g.pits[0]["release"])
        self.assertEqual(a["lane"],"OUT")
        b["s"]+=150.
        g.pit_step(0,False)
        self.assertEqual(a["lane"],"TRACK")

    def test_layout(self):
        for track,laps in zip(("shanghai","monaco","barcelona","miami"),(54,78,63,54)):
            g = GrandPrix(22,0,track=track)
            self.assertEqual(g.laps,laps)
            self.assertLess(g.entry,g.boxes[0])
            self.assertLess(g.boxes[-1],g.exit)
            self.assertEqual(g.decode(0,"80 0 1 3")["pit"],3)
            self.assertNotIn("pit",g.decode(0,"80 0"))
            with self.assertRaises(ValueError):
                g.decode(0,"80 0 0 7")
            self.assertEqual(g.observe(0)["match_ms"],80000)

    def test_load_and_heat(self):
        cold = Tyres(2)
        hot = Tyres(2)
        for _ in range(200):
            cold.update(1,10,0,0,False,False,1,1)
            hot.update(5,50,-16,.01,False,False,1,1)
        self.assertLess(hot.life[1],hot.life[0])
        self.assertLess(hot.life[1],hot.life[3])
        self.assertGreater(hot.skin[1],cold.skin[1])
        before = hot.grip[1]
        hot.life[1]=0
        hot.refresh()
        self.assertLess(hot.grip[1],before)

    def test_request_cancel_privacy_and_grip(self):
        g = GrandPrix(2,0,mode="short")
        g.step({0:g.decode(0,"80 0 0 1")})
        old = g.frame()
        g.step({0:g.decode(0,"80 0 0 3")})
        self.assertEqual(g.observe(0)["car"]["pit"]["requested"],3)
        self.assertNotIn("tyres",g.observe(1)["cars"][0])
        self.assertNotIn("pit",g.observe(1)["cars"][0])
        g.step({0:g.decode(0,"80 0 0 4")})
        self.assertEqual(g.pits[0]["request"],0)
        self.assertEqual(old["cars"][0]["stock"],[2,2,2])
        self.assertEqual(old["cars"][0]["pit"]["request"],0)
        for p in (0,len(g.rows)-1):
            self.assertEqual(g.preview_limits(0,p),super(GrandPrix,g).preview_limits(0,p))

    def test_lap_traffic(self):
        g = GrandPrix(2,0)
        a,b = g.cars
        a.update(s=g.length+3,completed=1,lap=2,left=0.)
        b.update(s=-3.,left=0.,v=50.)
        f=g.step({0:dict(v=1),1:dict(v=80)})
        self.assertLessEqual(b["s"],a["s"]-g.length-a["length"]+1e-6)
        self.assertEqual(g.control.reviews[0]["decision"],"racing_incident")
        self.assertIn("contact",f["telemetry"][1]["reasons"])
        self.assertFalse(g.control.yellow)
        self.assertEqual(g.control.penalties,[])
        for _ in range(4):
            f=g.step({0:dict(v=1),1:dict(v=80)})
        self.assertEqual(f["control"]["flag"],"DOUBLE_YELLOW")
        self.assertEqual([z["reason"] for z in f["control"]["incidents"]],["stopped"])

    def test_blue_flag_has_no_automatic_yield(self):
        g=GrandPrix(2,0)
        a,b=g.cars
        a.update(s=g.length+10,completed=1,lap=2,left=0.,v=60.)
        b.update(s=32.,left=0.,v=45.)
        g.step({0:dict(v=60,left=0),1:dict(v=45,left=0)})
        self.assertEqual(g.observe(1)["car"]["blue_for"],0)
        self.assertEqual((b["v"],b["left"]),(45,0))
        self.assertIsNone(a["blue_for"])

    def test_pit_speed_and_serving_before_tyre_change(self):
        g=GrandPrix(1,0,mode="short",physics="grip-13")
        c,p=g.cars[0],g.pits[0]
        g.turn=800
        c.update(s=g.length+g.entry-1.,passed=len(g.checkpoints),splits=[25.,50.],
                 v=40.,left=-3.,used=["MEDIUM"])
        p["request"]=3
        g.step({0:dict(v=40,left=-3)})
        self.assertEqual((c["lane"],c["penalty_s"]),("IN",5))
        self.assertGreater(c["v"],g.cap)
        self.assertAlmostEqual(c["v"],40.,delta=1e-6)
        for _ in range(150):
            if c["lane"]=="SERVICE":
                break
            g.step({})
        self.assertEqual(g.observe(0)["car"]["pit"]["serving"],50)
        for _ in range(50):
            g.step({})
        self.assertEqual((p["wait"],c["compound"],c["penalty_s"]),(25,"MEDIUM",0))
        for _ in range(25):
            g.step({})
        self.assertEqual((c["compound"],c["stops"]),("HARD",1))
        self.assertEqual(g.control.penalties,[dict(turn=801,seat=0,reason="pit_speed",seconds=5)])

    def test_stops_overlap_and_rejoin(self):
        g = GrandPrix(2,0,physics="grip-2")
        for i,c in enumerate(g.cars):
            c.update(s=g.length+g.entry-i*9,lane="IN",passed=len(g.checkpoints),
                     splits=[35,65],v=80.,used=["MEDIUM"])
            g.pits[i].update(request=3,line=g.length)
        g.turn=1000
        g.control.minimum=200
        for _ in range(450):
            g.step({0:dict(v=60),1:dict(v=60)})
            a,b=g.cars
            if a["lane"]!="TRACK" and b["lane"]!="TRACK":
                self.assertGreaterEqual(a["s"]-b["s"],5.999)
                self.assertLessEqual(a["v"],g.cap+1e-6)
            if all(c["lane"]=="TRACK" for c in g.cars):
                break
        for c in g.cars:
            self.assertEqual((c["lane"],c["stops"],c["completed"],c["strikes"]),("TRACK",1,1,0))
            self.assertEqual(c["used"],["MEDIUM","HARD"])

    def test_pit_ghost_and_ordered_release(self):
        for seed in range(4):
            g=GrandPrix(22,seed,mode="short")
            g.turn=1000
            for i,c in enumerate(g.cars):
                c.update(s=g.length+g.entry,lane="IN",passed=len(g.checkpoints),
                         splits=[35,65],v=g.cap,used=["MEDIUM"])
                g.pits[i].update(request=3,line=g.length)
            service=[0]*22
            passed_service=False
            for _ in range(900):
                exiting = [c for c in g.cars if c["lane"]=="OUT"]
                # 实体交还后留在实线内。 Stay in the protected lane after handoff.
                g.step({i:dict(v=18,left=g.stewards.guide(i,c["s"]+3)
                               if g.pits[i]["phase"]=="EXIT_LANE" else 0)
                        for i,c in enumerate(g.cars)})
                for car in exiting:
                    if car["lane"]=="TRACK":
                        self.assertLess(car["s"]-g.length,g.checkpoints[0]["s"])
                        self.assertFalse(car.get("ghost"))
                a,b=g.cars[:2]
                passed_service |= a["lane"]=="SERVICE" and b["s"]>a["s"]
                for i,c in enumerate(g.cars):
                    service[i]+=c["lane"]=="SERVICE"
                    if c["lane"]!="TRACK":
                        self.assertLessEqual(c["v"],g.cap+.001)
                road=[c for c in g.cars if c["lane"]=="TRACK"]
                for c in road:
                    for other in road:
                        if c is other or abs(c["left"]-other["left"])>=2:
                            continue
                        self.assertGreaterEqual(abs(g.control.gap(c,other)),5.394-1e-6)
                if len(road)==22:
                    break
            self.assertTrue(passed_service)
            self.assertEqual(service,[25]*22)
            self.assertEqual(len(road),22)
            for c in road:
                self.assertEqual((c["stops"],c["completed"],c["strikes"]),(1,1,0))

    def test_finish_and_two_hours(self):
        g = GrandPrix(3,0)
        g.turn = 73000
        for i,c in enumerate(g.cars):
            c.update(completed=49-i,lap_start=7201.,passed=len(g.checkpoints),splits=[7220,7260],
                     s=(50-i)*g.length-1-i*8,v=55.,left=0.,used=["MEDIUM","SOFT"] if i!=1 else ["MEDIUM"])
        for _ in range(5):
            if not g.done:
                g.step({j:dict(v=60) for j in range(3)})
        self.assertEqual(g.winner,50)
        self.assertEqual(g.cars[1]["reason"],"tyre_rule")
        self.assertTrue(g.cars[2]["classified"])
        self.assertGreater(g.result()["score"][0],g.result()["score"][2])

    def test_points(self):
        rows = [dict(status="OK",completed=l,lap_start=t,classified=valid) for l,t,valid in
                [(54,6100,True),(53,6030,True),(54,6100,True),(47,6110,False)]]
        self.assertEqual([r["points"] for r in points(rows,"gp")],[21.5,21.5,15,0])

    def test_time_penalties_preserve_laps_and_share_ties(self):
        for mode in ("gp","short"):
            g = GrandPrix(4,0,mode=mode)
            for i,c in enumerate(g.cars):
                laps = g.laps-int(i==3)
                raw = [100.25,103.25,105.25,95.25][i]
                c.update(completed=laps,lap_start=raw,finish=raw,classified=True,status="OK")
            g.control.warn(0,g.cars[0],"squeeze")
            self.assertEqual(g.observe(1)["cars"][0]["penalty_s"],5)
            result = g.result()
            scores = result["score"]
            self.assertGreater(scores[1],scores[0])
            self.assertEqual(scores[0],scores[2])
            self.assertGreater(scores[2],scores[3])
            rows = points(result["stats"]["cars"],mode)
            self.assertEqual([r["place"] for r in rows],[1,2,2,4])
            self.assertEqual(rows[1]["points"],16.5 if mode=="gp" else 6.5)
            self.assertEqual(rows[1]["adjusted_time"],105.25)
            self.assertEqual(g.cars[0]["lap_start"],100.25)

    def test_short_ladder(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"ladder.db"
            ladder = Ladder(db,shared=False)
            try:
                for team,driver in (("A","attack.py"),("B","pace.py")):
                    request(team,"build",PRESETS[0],db=db)
                    ladder.register(team,ROOT/"drivers"/driver)
                event=ladder.run(1)["events"][0]
                self.assertEqual(event["distance"],"short")
                self.assertEqual(event["laps"],12)
                self.assertEqual(max(c["completed"] for c in event["cars"]),12)
                self.assertEqual(ladder.standings()["rules"],LADDER_VERSION)
                self.assertEqual(ladder.events(six=True),[])
                self.assertEqual(ladder.race_rules(six=True),"constructor-gp-2")
                self.assertNotEqual(ladder.race_rules("Cup"),ladder.race_rules(six=True))
                self.assertTrue(any(c["classified"] for c in event["cars"]))
                self.assertEqual(audit([event])["replays"],3)
                event["cars"][0]["completed"]+=1
                with self.assertRaises(ValueError):
                    audit([event])
            finally:
                ladder.close()
