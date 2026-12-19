import unittest
from grand_prix import GrandPrix, LANES
from pit_control import DRIVE, STOP, NORMAL, conflict, edge
from pit_probe import trial
from race_control import adjusted_time


def race(n=1,**kw):
    g = GrandPrix(n,0,track="shanghai",mode="short",**kw)
    g.turn = 500
    return g


class CorridorTests(unittest.TestCase):
    def test_real_crossing_held_until_the_lead_car_enters(self):
        g = race(2)
        for i,c in enumerate(g.cars):
            x = g.side*(4.85 if i==0 else 2.1)
            c.update(s=g.length+g.entry-28-13*i,v=18.,left=x,line_target=x,splits=[14.,37.])
            c["passed"] = sum(cp["s"]<=c["s"] for cp in g.checkpoints)
        g.pits[0].update(request=3,phase="COMMITTED",line=g.length,
                         guide_start=g.side*4.85,guide_s=g.cars[0]["s"])
        deferred = False
        for _ in range(26):
            g.step({i:dict(v=18.,left=g.side*4.85) for i in (0,1)})
            if g.stewards.deferred:
                deferred = True
                self.assertFalse(g.stewards.tickets[1])
            if g.cars[0]["lane"]=="IN":
                break
        self.assertTrue(deferred)
        self.assertEqual(g.cars[0]["lane"],"IN")
        self.assertEqual(g.stewards.tickets[1][0]["status"],"PENDING")
        self.assertEqual(g.cars[1]["penalty_s"],5)

    def deferred_entry(self,lead,level=5,completed=0):
        g = race(2)
        line = (completed+1)*g.length
        for i,c in enumerate(g.cars):
            c.update(s=line+g.entry-(1 if i==lead else 14),v=18.,left=g.side*4.8,
                     splits=[14.,37.],completed=completed,lap=completed+1)
            c["passed"] = sum(cp["s"]<=c["s"] for cp in g.checkpoints)
            g.pits[i].update(request=3,phase="COMMITTED",line=line)
        # The previous review waits to see if the protected car actually enters.
        g.stewards.deferred[lead] = [(1-lead,dict(level=level,id=1))]
        g.step({i:dict(v=18.,left=g.side*4.8) for i in range(2)})
        self.assertEqual(g.cars[lead]["lane"],"IN")
        return g

    def test_deferred_entry_time_survives_following_car_publication(self):
        for lead in (0,1):
            with self.subTest(lead=lead):
                g = self.deferred_entry(lead)
                c,t = g.cars[1-lead],g.stewards.tickets[1-lead][0]
                self.assertEqual(t["status"],"PENDING")
                self.assertEqual((c["penalty_s"],c["strikes"],c["reason"]),(5,1,"pit_line"))
                for _ in range(500):
                    if c["lane"]=="OUT":
                        break
                    g.step({1-lead:dict(v=18.,left=g.side*4.8)})
                self.assertEqual((c["lane"],t["status"],c["penalty_s"]),("OUT","SERVED",0))

    def test_deferred_drive_through_keeps_final_window_adjustment(self):
        g = self.deferred_entry(0,DRIVE,completed=9)
        self.assertEqual(g.stewards.tickets[1][0]["status"],"CONVERTED")
        c = g.cars[1]
        self.assertEqual((c["finish_adjustment_s"],c["reason"]),(25,"unsafe_pit_crossing"))

    def test_crossing_locks_before_next_order(self):
        for track in ("shanghai","monaco"):
            for choice in (1,4):
                g = GrandPrix(1,0,track=track,mode="short")
                g.turn = 500
                c = g.cars[0]
                c.update(s=g.length+g.entry-g.stewards.commit-.5,v=16.)
                c["passed"] = sum(cp["s"]<=c["s"] for cp in g.checkpoints)
                g.step({0:dict(pit=3,v=16.)})
                pit = g.observe(0)["car"]["pit"]
                self.assertLess(pit["distances"]["commit"],0)
                self.assertEqual(pit["phase"],"COMMITTED")
                g.step({0:dict(pit=choice,v=16.)})
                self.assertEqual(g.pits[0]["request"],3)
        g = race()
        g.cars[0].update(s=g.length+g.entry-1,v=20.,left=-5.,passed=len(g.checkpoints))
        g.step({0:dict(pit=3,v=20.,left=-5.)})
        self.assertEqual((g.cars[0]["lane"],g.pits[0]["request"]),("TRACK",3))

    def test_late_turn_in_keeps_speed_line_measurement(self):
        for legacy,enter,expected in ((False,True,[DRIVE]),(False,False,[]),(True,True,[])):
            g = race(legacy_pits=legacy)
            c,p = g.cars[0],g.pits[0]
            p.update(request=3,phase="COMMITTED",line=g.length)
            c.update(s=g.length+g.entry-1,left=0.,v=g.cap+5.)
            g.check_entry(0,2.,c["v"],0.)
            self.assertFalse(g.stewards.tickets[0])
            c.update(s=c["s"]+2,v=g.cap,left=-5. if enter else 0.)
            g.check_entry(0,11.,g.cap,0.)
            self.assertEqual([t["type"] for t in g.stewards.tickets[0]],expected)
            self.assertIsNone(g.stewards.line_speed[0])

    def test_full_occupancy_only(self):
        for blocked in ("full","partial","clear"):
            g = race(2)
            c,o = g.cars
            for car in g.cars:
                car.update(s=g.length+g.entry-125,splits=[10.,30.],v=18.)
                car["passed"] = sum(cp["s"]<=car["s"] for cp in g.checkpoints)
            c.update(left=0.,line_target=0.)
            lane = g.side*(g.stewards.geometry["entry_inner"]+1.05)
            o.update(left=lane if blocked=="full" else -lane)
            t = g.stewards.issue(0,"earlier",DRIVE)
            t.update(counted_crossings=2,crossings_remaining=0)
            for _ in range(260):
                d = g.length+g.entry-c["s"]
                occupy = blocked=="full" or (blocked=="partial" and d<75)
                v = 18.+max(-4.,min(4.,2*(c["s"]-o["s"])))
                g.step({0:dict(v=18.,left=0.),1:dict(v=v,left=lane if occupy else -lane)})
                if c["completed"]:
                    break
            self.assertEqual(c["completed"],1)
            self.assertEqual(c["flag"]=="BLACK",blocked!="full")
            self.assertEqual(t["exempt_crossings"],int(blocked=="full"))
            event = next(e for e in g.stewards.log if e["event"]=="CROSSING")
            self.assertEqual(event["exempt"],"OCCUPIED" if blocked=="full" else None)

    def test_post_line_stop_counts_once(self):
        for track,extra in (("shanghai",0),("silverstone",10),("miami",10)):
            g = GrandPrix(8,0,track=track,mode="short",physics="grip-17")
            for j in range(7):
                g.retire(j)
            g.turn = 12000
            t = g.stewards.issue(7,"earlier",STOP)
            t.update(counted_crossings=2,crossings_remaining=0)
            c = g.cars[7]
            c.update(lap=12,completed=11,used=["MEDIUM","HARD"],s=12*g.length+g.entry-130,
                     v=g.cap-.25,left=g.stewards.geometry["entry_left"],
                     passed=sum(cp["s"]<=g.length+g.entry-130 for cp in g.checkpoints),
                     splits=[1150.,1175.],lap_start=1120.)
            ticks = 0
            for _ in range(650):
                g.step({7:dict(v=g.cap-.25,left=edge(g,c["s"],c)[1])})
                ticks += c["lane"]=="SERVICE"
                if c["finish"] is not None or g.done:
                    break
            self.assertEqual((ticks,t["status"],c["flag"]),(100,"SERVED","CHEQUERED"))
            self.assertEqual(c["finish_adjustment_s"],extra)
            self.assertEqual(adjusted_time(c),round(c["finish"]+extra,6))

    def test_classified_non_finishers_settle_only_outstanding_tickets(self):
        g = race(3,physics="grip-17")
        rc = g.stewards
        tickets = [rc.issue(0,"earlier",kind) for kind in (DRIVE,STOP,5)]
        rc.issue(1,"earlier",STOP)
        for i in range(2):
            g.retire(i)
        g.cars[0].update(completed=11,lap_start=1050.,used=["MEDIUM","HARD"])
        g.cars[2].update(completed=11,lap=12,s=g.length*12-1,v=20.,passed=len(g.checkpoints),
                         splits=[20.,40.],used=["MEDIUM","HARD"])
        g.turn = 11000
        for _ in range(250):
            g.step({2:dict(v=20.)})
            if g.done:
                break
        self.assertTrue(g.done)
        self.assertEqual([t["status"] for t in tickets],["CONVERTED","CONVERTED","UNSERVED"])
        self.assertEqual(adjusted_time(g.cars[0]),1105.)
        self.assertEqual(g.cars[1]["finish_adjustment_s"],0)
        rc.settle_classified()
        self.assertEqual(g.cars[0]["finish_adjustment_s"],50)

    def test_width_and_permission(self):
        for track in ("shanghai","baku","monaco"):
            for eps in (-.001,0.,.001,.23):
                g = GrandPrix(1,0,track=track,mode="short",legacy_guidance=True)
                c,p = g.cars[0],g.pits[0]
                c.update(s=g.length+g.entry-115,v=24.)
                minimum,target,maximum = edge(g,c["s"],c)
                self.assertLessEqual(abs(target),maximum)
                c["left"] = g.side*min(maximum,minimum+eps)
                p.update(request=3,stable=3)
                g.stewards.prepare(0,g.cars)
                self.assertEqual(p["phase"]=="CLEARED",eps>=0)

    def test_unstable_late_cancel_and_lock(self):
        g = race(legacy_guidance=True)
        c,p = g.cars[0],g.pits[0]
        c.update(s=g.length+g.entry-105,v=25.,lateral_v=3.)
        c["left"] = edge(g,c["s"],c)[1]
        p.update(stable=4,request=3)
        g.stewards.prepare(0,g.cars)
        self.assertEqual(p["failure"],"UNSTABLE")
        c.update(lateral_v=0.,s=g.length+g.entry-81)
        c["left"] = edge(g,c["s"],c)[1]
        p["stable"] = 4
        g.prepare([0],g.cars,{0:dict(pit=4)})
        self.assertEqual(p["phase"],"RACING")
        c["s"] += 4
        g.prepare([0],g.cars,{0:dict(pit=3)})
        self.assertNotEqual(p["phase"],"CLEARED")
        p.update(phase="COMMITTED",request=3)
        g.prepare([0],g.cars,{0:dict(pit=4)})
        self.assertEqual(p["request"],3)

    def test_yas_underpass(self):
        g = GrandPrix(22,0,track="abudhabi",mode="short")
        self.assertEqual((g.side,g.stewards.exit_side),(-1,1))
        self.assertLess(g.boxes[-1],g.track["pitUnderpass"]["down"])
        for purpose in (NORMAL,DRIVE):
            result = trial("abudhabi",purpose)
            self.assertEqual((result["stops"],result["walls"],result["strikes"]),(int(purpose==NORMAL),0,int(purpose==DRIVE)))
            if purpose==DRIVE:
                self.assertEqual(result["status"],["SERVED"])
            for x,target in [(230,-13),(330,0),(410,13)]:
                row = min(result["rows"],key=lambda r:abs(r[0]-x))
                self.assertEqual(row[-1],"OUTBOUND")
                self.assertAlmostEqual(row[1],target,delta=1.)

    def test_all_circuits(self):
        for track in LANES:
            with self.subTest(track=track):
                r = trial(track,NORMAL)
                self.assertEqual((r["walls"],r["stops"],r["phase"],r["strikes"]),(0,1,"RACING",0))
                self.assertEqual(sum(row[-1]=="BOX" for row in r["rows"]),25)
                self.assertEqual(sum(e["event"]=="EXIT_LANE" for e in r["events"]),1)
                wrong = trial(track,"wrong")
                self.assertEqual((wrong["denial"],wrong["stops"],wrong["strikes"]),("WRONG_SIDE",0,0))

    def test_release_prediction(self):
        g = race(2)
        c,o = g.cars
        c.update(lane="OUT",v=22.,left=g.stewards.edge,s=g.exit)
        o.update(v=65.,s=g.exit-40,left=c["left"])
        self.assertTrue(conflict(g,0,g.cars,c["left"]))
        o.update(left=0.)
        self.assertFalse(conflict(g,0,g.cars,c["left"]))
        o.update(left=c["left"],s=g.exit+g.length)
        self.assertTrue(conflict(g,0,g.cars,c["left"]))

    def test_private_intent(self):
        g = race(2)
        g.pits[0].update(request=3,phase="REQUESTED")
        self.assertNotIn("phase",g.observe(1)["cars"][0])
        g.cached = None
        g.pits[0].update(phase="COMMITTED",guide_start=-5.,guide_s=0.,line=g.length)
        car = g.observe(1)["cars"][0]
        self.assertEqual(car["corridor"],"ENTRY")
        self.assertNotIn("request",car)

    def test_speed_boundaries_and_source(self):
        for excess,expected in ((.035,None),(5,5),(5.001,10),(15,10),(15.001,DRIVE),(30,DRIVE),(30.001,STOP)):
            g = race()
            for source in ("CONTROLLER","CONTACT","DRIVER"):
                g.stewards.speed(0,g.cap+excess/3.6,source)
            self.assertEqual([t["seconds"] or t["type"] for t in g.stewards.tickets[0]],
                             [expected] if expected else [])
        g = race(penalties=False)
        g.stewards.speed(0,50.,"DRIVER")
        self.assertFalse(g.stewards.tickets[0])

    def test_separate_trips(self):
        g = race()
        c,p,rc = g.cars[0],g.pits[0],g.stewards
        p.update(request=3)
        for kind in (5,DRIVE,STOP):
            rc.issue(0,"test",kind)
        for kind,ticks in ((DRIVE,0),(STOP,100),(NORMAL,75)):
            c.update(s=(c["completed"]+1)*g.length+g.entry-140,passed=sum(cp["s"]<=g.length+g.entry-140 for cp in g.checkpoints),
                     splits=[20.,40.],v=g.cap-.2,left=g.stewards.geometry["entry_left"],used=["MEDIUM"])
            count = 0
            for _ in range(550):
                g.step({0:dict(left=-6.,v=g.cap-.2)})
                count += c["lane"]=="SERVICE"
                if p["phase"]=="EXIT_LANE":
                    break
            self.assertEqual((p["phase"],count),("EXIT_LANE",ticks))
            self.assertEqual(c["stops"],int(kind==NORMAL))
            self.assertEqual(c["penalty_s"],0 if kind==NORMAL else 5)
            self.assertEqual(g.stock[0][2],1 if kind==NORMAL else 2)
            p["phase"]="RACING"
        self.assertEqual([t["status"] for t in rc.tickets[0]],["SERVED"]*3)

    def test_late_fee_and_deadline(self):
        g = race(2,physics="grip-17")
        rc = g.stewards
        g.cars[1]["completed"] = 8
        t = rc.issue(0,"test",DRIVE)
        g.cars[1]["completed"] = 9
        u = rc.issue(0,"test",STOP)
        rc.convert(u)
        self.assertEqual(t["status"],"PENDING")
        self.assertEqual(adjusted_time(dict(g.cars[0],finish=80.)),110.)
        for n in range(5):
            g.control.turn += 1
            g.control.vsc = n==0
            g.cars[0]["lane"] = "IN" if n==1 else "TRACK"
            rc.crossing(0)
            self.assertEqual(g.cars[0]["flag"]=="BLACK",n==4)
        self.assertEqual(t["exempt_crossings"],2)

    def test_locked_time_and_drive_speed(self):
        g = race()
        rc,p = g.stewards,g.pits[0]
        rc.issue(0,"test",5)
        rc.box(0)
        rc.issue(0,"test",10)
        for _ in range(50):
            rc.service(0)
        self.assertEqual(g.cars[0]["penalty_s"],10)
        p.update(purpose=DRIVE)
        rc.speed(0,g.cap+5,"DRIVER")
        self.assertEqual(rc.tickets[0][-1]["type"],STOP)

    def test_flag_group_and_retirement(self):
        g = race(3)
        rc = g.stewards
        for seats in ([1],[1],[2]):
            rc.pass_zone(0,"VSC",seats)
        rc.pass_zone(0,None,[])
        self.assertEqual([t["type"] for t in rc.tickets[0]],[DRIVE])
        g.retire(0)
        self.assertEqual(rc.tickets[0][0]["status"],"UNSERVED")
        self.assertTrue(g.cars[0]["ghost"])

    def test_missed_box(self):
        g = race()
        t = g.stewards.issue(0,"test",STOP)
        g.pits[0].update(penalty_id=t["id"],purpose=STOP,missed=True)
        g.stewards.change(t,"SERVING")
        g.stewards.release(0)
        self.assertEqual(t["status"],"PENDING")

    def test_no_clearance_when_already_occupied(self):
        g = race(2,legacy_guidance=True)
        c,o = g.cars
        c.update(s=g.length+g.entry-80,v=26.)
        c["left"] = edge(g,c["s"],c)[1]
        o.update(s=c["s"]+9,v=20.,left=c["left"])
        g.pits[0].update(stable=3,request=3)
        g.stewards.prepare(0,g.cars)
        self.assertEqual(g.pits[0]["denial"],"OCCUPIED")

    def test_line_contact_supersedes_crossing(self):
        for hit in (False,True):
            g = race(2)
            c,o = g.cars
            c.update(s=g.exit+4,left=g.stewards.edge,v=30.,line_target=0.)
            o.update(s=c["s"]+2,left=c["left"]+2.5,v=30.)
            g.pits[0].update(phase="EXIT_LANE")
            old = [dict(x) for x in g.cars]
            g.control.begin(old,[0,1])
            c["left"] += .9
            traces = [dict(reasons=set()) for _ in old]
            g.stewards.crossings(old,traces,[(0,1,c["s"],"contact")] if hit else [])
            g.control.turn += 5
            g.stewards.crossings(g.cars,traces,[])
            self.assertEqual([t["type"] for t in g.stewards.tickets[0]],[DRIVE if hit else "TIME"])

    def test_pit_finish_waits_for_drive(self):
        g = race(physics="grip-17")
        c,p = g.cars[0],g.pits[0]
        t = g.stewards.issue(0,"test",DRIVE)
        g.stewards.change(t,"SERVING")
        c.update(lane="OUT",ghost=True,s=12*g.length,completed=12,lap=12,lap_start=1300.,
                 last_lap=100.,used=["MEDIUM","HARD"],left=-13.,v=g.cap)
        p.update(phase="OUTBOUND",purpose=DRIVE,penalty_id=t["id"],line=12*g.length)
        g.crossings = [(1300.,0)]
        g.complete_tick([dict(c,lane="TRACK")],False)
        self.assertIsNone(c["finish"])
        for _ in range(250):
            g.step({})
            if c["finish"]:
                break
        self.assertEqual((c["finish"],t["status"],c["finish_adjustment_s"]),(1300.,"SERVED",0))

    def test_shadow_return(self):
        g = race(2)
        c,o = g.cars
        c.update(s=100.,v=30.)
        o.update(s=101.,v=28.)
        g.control.begin([dict(c),dict(o)],[0,1])
        c["s"] += 2
        g.stewards.shadow(0,[dict(reasons={"track_limits"}),{}])
        self.assertIn((0,1),g.stewards.returns)
        o["s"] += 3
        g.stewards.shadow(0,[dict(reasons=set()),{}])
        self.assertEqual(g.stewards.log[-1]["event"],"RETURNED")
        self.assertFalse(g.control.penalties)

    def test_clearance_leaves_wheel_with_driver(self):
        g = race()
        c,p = g.cars[0],g.pits[0]
        c.update(s=g.length+g.entry-105,left=0.,v=38.,lateral_v=1.8)
        c["passed"] = sum(cp["s"]<=c["s"] for cp in g.checkpoints)
        p["request"] = 3
        frame = g.step({0:dict(v=40.,left=2.)})
        self.assertEqual(p["phase"],"CLEARED")
        self.assertEqual(frame["telemetry"][0]["target_left"],2.)
        self.assertEqual(g.observe(0)["car"]["pit"]["controller"],"DRIVER")
        self.assertFalse(c.get("ghost"))

    def test_region_sweep_and_automatic_ghost(self):
        from contacts import Motion
        for booked,left,expected in [(True,-4.5,True),(True,2.,False),(False,-5.,False),(False,-8.,False)]:
            g = race()
            c,p = g.cars[0],g.pits[0]
            c.update(s=g.length+g.entry+2,left=-3.,v=g.cap)
            if booked:
                p.update(request=3,phase="COMMITTED",line=g.length)
            predicted = g.ghost_times([0],{0:Motion(g.cap,left,3.,False,0)},g.cars)
            c["left"] = left
            g.check_entry(0,3.,g.cap,-3.)
            self.assertEqual(0 in predicted,expected)
            self.assertEqual(bool(c.get("ghost")),expected)
            self.assertEqual(c["lane"]=="IN",expected)
            if not booked:
                self.assertEqual(c["lane"],"TRACK")
                self.assertFalse(g.stewards.log)
