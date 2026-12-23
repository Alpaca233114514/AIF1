"""Transmission, replay selection and season isolation for Grip-20."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, SkipTest, mock

from arena import recording
from arena.core import find_compiler
from direct import DirectRace
from game import IDS, RIGID, VEHICLE_MODEL, VEHICLE_3, VEHICLE_4, VEHICLE_5, VEHICLE_6, PREVIOUS_VEHICLE
from grip20 import native
from ladder import Ladder, check_vehicle, check_conduct, main
from test_grip20 import drive, straight
from verify import verify


class TransmissionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            native.library()
        except native.CompilerUnavailable as exc:
            raise SkipTest(str(exc)) from exc

    def test_all_ratios_and_traction_guards(self):
        compiler = find_compiler()
        if not compiler:
            self.skipTest("requires a C++17 compiler")
        with TemporaryDirectory() as folder:
            output = Path(folder)/"gearbox.exe"
            source = Path(__file__).resolve().with_suffix(".cpp")
            subprocess.run([compiler,"-std=c++17","-O2",str(source),"-o",str(output)],check=True,timeout=90)
            subprocess.run([str(output)],check=True,timeout=20)

    def test_full_throttle_and_braking(self):
        # A high-drag car can settle below the nominal road-speed threshold
        # while both rear rims have already reached the torque taper.
        for preset,highest in enumerate((8,8,7)):
            with self.subTest(preset=preset):
                g = straight(preset=preset)
                gears = [1]
                for _ in range(140):
                    drive(g,1.,boost=1)
                    gear = g.cars[0]["gear"]
                    if gear!=gears[-1]:
                        gears.append(gear)
                self.assertEqual(gears,list(range(1,highest+1)))
                for _ in range(45):
                    drive(g,-.70)
                    gear = g.cars[0]["gear"]
                    if gear!=gears[-1]:
                        gears.append(gear)
                self.assertEqual(gears[highest:],list(reversed(range(1,highest))))
        archived = straight(preset=2,previous=True)
        drive(archived,1.,ticks=140,boost=1)
        self.assertEqual(archived.cars[0]["gear"],6)

    def test_replay_selects_its_own_vehicle(self):
        for model in (None,PREVIOUS_VEHICLE,VEHICLE_3,VEHICLE_4,VEHICLE_5,VEHICLE_6,VEHICLE_MODEL):
            with self.subTest(model=model):
                g = DirectRace(1,0,mode="short",physics=RIGID,vehicle_model=model)
                self.assertEqual(g.header().get("vehicle_model"),model)
                self.assertEqual(g.observe(0).get("vehicle_model"),model)
                self.assertEqual(bool(g.engine.grid.rules.coupled),model in (VEHICLE_3,VEHICLE_4,VEHICLE_5,VEHICLE_6,VEHICLE_MODEL))
                self.assertEqual(bool(g.engine.grid.rules.geometric_progress),model in (VEHICLE_4,VEHICLE_5,VEHICLE_6,VEHICLE_MODEL))
                self.assertEqual(g.endpoint_forces,model in (VEHICLE_5,VEHICLE_6,VEHICLE_MODEL))
                self.assertEqual(bool(g.engine.grid.inputs[0].rolling_cleanup),model in (VEHICLE_6,VEHICLE_MODEL))
                self.assertEqual(bool(g.engine.grid.inputs[0].front_conduction),model==VEHICLE_MODEL)
                log = recording.Recorder(g,["fixture"],actions_only=True)
                g.sample_stride = log.stride
                while not g.done and g.turn<250:
                    pedal = 1 if g.turn<38 else -1
                    frame = g.step({0:g.decode(0,f"D {pedal} 0 0 2")})
                    log.append(frame,g.turn,g.done)
                self.assertTrue(g.done)
                log.doc["result"] = g.result()
                replay = json.loads(json.dumps(log.doc,allow_nan=False))
                self.assertEqual(verify(replay),g.turn)
                replay["header"]["vehicle_model"] = PREVIOUS_VEHICLE if g.coupled else VEHICLE_MODEL
                with self.assertRaises(ValueError):
                    verify(replay)

    def test_standings_and_locked_cups(self):
        with TemporaryDirectory() as tmp, closing(Ladder(Path(tmp)/"board.db",shared=True,physics=RIGID)) as league:
            current = league.race_rules()
            cup = league.race_rules("Cup")
            league.legacy_vehicle = True
            previous = league.race_rules()
            self.assertNotEqual(current,previous)
            self.assertEqual(cup,league.race_rules("Cup"))
            plan = dict(track=IDS[0],teams=[],mode="grand_prix")
            with self.assertRaisesRegex(ValueError,"read-only"):
                league.weekend(plan,{},"",0)
            league.legacy_vehicle = False
            league.legacy_progress = True
            self.assertEqual(league.race_rules(),previous+"-"+VEHICLE_3)
            self.assertEqual(current,previous+"-"+VEHICLE_MODEL+"-contact-6")
            self.assertEqual(cup,league.race_rules("Cup"))
            with self.assertRaisesRegex(ValueError,"read-only"):
                league.weekend(plan,{},"",0)
            league.legacy_progress = False
            league.legacy_feedback = True
            self.assertEqual(league.race_rules(),previous+"-"+VEHICLE_4)
            self.assertEqual(cup,league.race_rules("Cup"))
            with self.assertRaisesRegex(ValueError,"read-only"):
                league.weekend(plan,{},"",0)
            league.legacy_feedback = False
            league.legacy_grain = True
            self.assertEqual(league.race_rules(),previous+"-"+VEHICLE_5)
            with self.assertRaisesRegex(ValueError,"read-only"):
                league.weekend(plan,{},"",0)
            league.legacy_grain = False
            league.legacy_thermal = True
            self.assertEqual(league.race_rules(),previous+"-"+VEHICLE_6)
            with self.assertRaisesRegex(ValueError,"read-only"):
                league.weekend(plan,{},"",0)
            league.legacy_thermal = False
            with mock.patch("ladder.weekend.qualify",side_effect=RuntimeError("before start")) as q:
                for model in (None,VEHICLE_3,VEHICLE_4,VEHICLE_5,VEHICLE_6,VEHICLE_MODEL):
                    if model:
                        plan["vehicle_model"] = model
                    with self.assertRaisesRegex(RuntimeError,"before start"):
                        league.weekend(plan,{},"Cup",0)
                    self.assertEqual(q.call_args.kwargs["vehicle_model"],model or PREVIOUS_VEHICLE)
                    check_vehicle([plan],model)
            with self.assertRaises(ValueError):
                check_vehicle([plan],VEHICLE_3)
            check_vehicle([{}],None)
            check_vehicle([plan],VEHICLE_MODEL)
            with self.assertRaises(ValueError):
                check_vehicle([plan],None)
            with self.assertRaises(ValueError):
                check_vehicle([{}],VEHICLE_MODEL)

    def test_cup_keeps_the_stewarding_locked_before_qualifying(self):
        with TemporaryDirectory() as tmp, closing(Ladder(Path(tmp)/"cup.db")) as league:
            plan = dict(track=IDS[0],teams=[],vehicle_model=VEHICLE_MODEL)
            with mock.patch("ladder.weekend.qualify",return_value=dict(grid=[],entries=[])), \
                    mock.patch("ladder.measured",side_effect=RuntimeError("before lights")) as start:
                for locked in (None,"contact-6"):
                    if locked:
                        plan["stewarding"] = locked
                    with self.assertRaisesRegex(RuntimeError,"before lights"):
                        league.weekend(plan,{},"Cup",0)
                    self.assertEqual(start.call_args.kwargs["legacy_conduct"],not locked)
                    self.assertEqual(start.call_args.kwargs["vehicle_model"],VEHICLE_MODEL)
                plan["vehicle_model"] = VEHICLE_6
                with self.assertRaisesRegex(ValueError,"invalid locked stewarding"):
                    league.weekend(plan,{},"Cup",0)

    def test_stewarding_isolated_without_changing_registration(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp)/"board.db"
            with closing(Ladder(db)) as league:
                current,registration,cup = league.race_rules(),league.rules,league.race_rules("Cup")
                league.legacy_conduct = True
                old = league.race_rules()
                self.assertEqual(current,old+"-contact-6")
                self.assertEqual((league.rules,league.race_rules("Cup")),(registration,cup))
                with self.assertRaisesRegex(ValueError,"read-only"):
                    league.weekend({},{},"",0)
                with league.db:
                    league.db.execute("INSERT INTO races(rules,series,data) VALUES(?,?,?)",
                                      (old,"",'{"track":"silverstone"}'))
                league.legacy_conduct = False
                self.assertEqual(league.events(),[])
            with mock.patch("sys.argv",["ladder","history","--db",str(db),"--legacy-conduct"]):
                self.assertEqual(main()["events"],[{"track":"silverstone","id":1}])
            with mock.patch("sys.argv",["ladder","board","--db",str(db),"--legacy-conduct","--legacy-thermal"]):
                with self.assertRaisesRegex(ValueError,"legacy-conduct"):
                    main()
            check_conduct([{}],None)
            check_conduct([{"stewarding":"contact-6"}],"contact-6")
            for events,locked in (([{}],"contact-6"),([{"stewarding":"contact-6"}],None)):
                with self.assertRaisesRegex(ValueError,"locked rules"):
                    check_conduct(events,locked)
