"""Regression probes for grip-18, including negative controls on the archived rules."""
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from arena import budget, core
from contacts import Contacts, Motion
from dynamics import control, settle
from game import Game, PLAY_TRACKS, ROOT
from grand_prix import GrandPrix
from ladder_rules import points, signature
from pit_control import DRIVE, STOP
from race_control import adjusted_time
from test_balance import design
from test_budget import driver
from tyres import Tyres
from verify import verify


def race(n=2,track="shanghai",**kwargs):
    g=GrandPrix(n,0,track=track,mode="short",**kwargs)
    g.turn=500
    for i,c in enumerate(g.cars):
        c.update(s=100.+i,v=30.,left=2.*i)
    return g


def begin(g):
    r=g.control
    r.turn+=1
    r.begin([c.copy() for c in g.cars],list(range(len(g.cars))))
    return [dict(reasons=set()) for _ in g.cars]


class SportingTests(TestCase):
    def test_persistent_limits_and_forced_recovery(self):
        for hit,count in ((False,3),(True,2)):
            g=race()
            for tick in range(50):
                traces=begin(g)
                traces[0]["reasons"].add("track_limits")
                if hit and tick==0:
                    traces[0]["reasons"].add("contact")
                g.control.review(traces)
            self.assertEqual(g.cars[0]["limits_count"],count)
            g.control.review(begin(g))
            self.assertNotIn(0,g.control.limit_ticks)

    def test_solo_width_and_transient_excursion(self):
        for width,vy,extra,count in ((2.,0.,.96,0),(1.881,0.,.96,1),(2.,-4.,1.12,1)):
            d=design()
            d["front_wing"]["width"]=min(2.,round(width,2))
            g=Game(1,0,[d])
            edge=g.rows[g.index(100.)][7]
            c=g.cars[0]
            c.update(s=100.,v=40.,left=edge+extra,line_target=edge+extra,lateral_v=vy)
            g.step({0:dict(v=40.,left=edge+extra)})
            self.assertEqual((c["limits_count"],c["penalty_s"]),(count,5*count))
            if vy:
                self.assertLess(c["left"],edge+1.)

    def test_qualifying_damage_keeps_raw_clock(self):
        g=Game(1,0)
        c=g.cars[0]
        c.update(s=g.length-1.,passed=len(g.checkpoints),splits=[1.,2.],aero_damage=.4,v=30.)
        g.step({0:dict(v=30.)})
        self.assertEqual(adjusted_time(c),round(c["finish"]+10,6))

    def test_off_track_gain_and_return(self):
        for comply in (True,False):
            g=race()
            r=g.control
            t=begin(g)
            g.cars[0]["s"]+=2
            t[0]["reasons"].add("track_limits")
            r.review(t)
            self.assertEqual(r.duels.orders()[0]["other"],1)
            if comply:
                g.cars[0]["s"]-=3
            for _ in range(51):
                r.review(begin(g))
            self.assertEqual(g.cars[0]["penalty_s"],0 if comply else 10)
            self.assertEqual(r.duels.offences[0],int(not comply))

    def test_pass_before_and_after_pit_takeover(self):
        for gap,expected in ((.5,1),(3.,0)):
            g=race()
            g.control.vsc=True
            g.control.ending=1
            s=g.length+g.entry-4.
            for c,x,y,v in zip(g.cars,(s,s+gap),(g.side*6.,0.),(60.,24.)):
                c.update(s=x,v=v,left=y,passed=len(g.checkpoints),splits=[10.,20.])
            g.pits[0].update(phase="COMMITTED",request=3,line=g.length,
                             guide_start=g.side*6.,guide_s=s-100)
            g.step({i:dict(v=c["v"],left=c["left"]) for i,c in enumerate(g.cars)})
            self.assertEqual(g.cars[0]["lane"],"IN")
            self.assertGreater(g.cars[0]["s"],g.cars[1]["s"])
            reasons=[p["reason"] for p in g.control.penalties]
            self.assertEqual(reasons.count("pit_speed"),1)
            self.assertEqual(reasons.count("vsc_pass"),expected)

    def test_slow_obstructions_retire_and_vsc_clears(self):
        g=race(3,"monaco")
        s=min((row[7],row[0]) for row in g.rows if row[0]<g.length-150)[1]
        for i,c in enumerate(g.cars[:2]):
            c.update(s=s,left=1.7*(-1)**i,v=1.5,passed=sum(x["s"]<=s for x in g.checkpoints))
        for k in range(205):
            g.step({0:dict(v=1.5,left=1.7),1:dict(v=1.5,left=-1.7),2:dict(v=10.,left=0.)})
            if k==23:
                self.assertTrue(g.control.vsc)
        self.assertEqual([c["flag"] for c in g.cars[:2]],["RETIRED"]*2)
        self.assertFalse(g.control.vsc)

    def test_delta_is_incremental_and_settled_at_entry(self):
        g=race()
        r,c=g.control,g.cars[0]
        r.delta[0]=-2.
        r.check_delta(0,c,c,True)
        self.assertEqual(c["penalty_s"],5)
        r.delta[0]=-12.
        c["lane"]="IN"
        r.check_delta(0,c,c,False)
        r.check_delta(0,c,c,False)
        self.assertEqual(c["penalty_s"],15)
        self.assertLess(r.delta[0],-11.)

    def test_single_brake_sample_does_not_clear_yellow(self):
        for speed,expected in ((82.,5),(44.,0)):
            g=race()
            r,c=g.control,g.cars[0]
            g.cars[1].update(v=0.,s=250.,left=7.)
            c["v"]=70.
            for tick in range(50):
                r.zones={1:dict(start=100.,s=250.,length=200.,seat=1,double=False,turn=0)}
                t=begin(g)
                c["v"]=66. if not tick else speed
                c["s"]+=c["v"]*.1
                r.review(t)
                if c["s"]>300:
                    break
            self.assertEqual(c["penalty_s"],expected)

    def test_yellow_end_and_pit_do_not_erase_excess_speed(self):
        for entering in (True,False):
            g=race()
            r,c=g.control,g.cars[0]
            r.yellow_entries[0]=((1,True),10.,48.,10)
            if entering:
                c["lane"]="IN"
            r.review(begin(g))
            self.assertEqual([p["reason"] for p in r.penalties],["yellow_speed"])

    def test_two_hour_timing_and_lapped_finish(self):
        for start,finish in ((7199.999999,False),(7200.,True),(7200.000001,True)):
            g=GrandPrix(2,0,mode="gp")
            g.turn=73000
            for c,laps,offset,left in zip(g.cars,(50,43),(1.,2.),(-2.,2.)):
                c.update(completed=laps,lap=laps+1,lap_start=start,used=["MEDIUM","HARD"],
                         passed=len(g.checkpoints),splits=[7220.,7260.],s=(laps+1)*g.length-offset,
                         v=40.,left=left)
            g.step({i:dict(v=40.,left=c["left"]) for i,c in enumerate(g.cars)})
            self.assertEqual(g.winner,51 if finish else None)
            self.assertEqual([c["finish"] is not None for c in g.cars],[finish]*2)
            self.assertFalse(g.cars[1]["classified"])

    def test_monaco_clock_cannot_be_called_by_a_trailing_car(self):
        # The clock expired between the two cars starting lap 72. Crossing
        # its end second must not let the follower flag a still-racing leader.
        for version in ("grip-17","grip-18"):
            g=GrandPrix(2,0,track="monaco",mode="gp",physics=version)
            g.turn=73000
            for c,offset,start,left in zip(g.cars,(1.,6.),(7199.,7201.),(-2.,2.)):
                c.update(completed=71,lap=72,lap_start=start,used=["MEDIUM","HARD"],
                         passed=len(g.checkpoints),splits=[7220.,7260.],s=72*g.length-offset,
                         v=40.,left=left)
            orders={i:dict(v=40.,left=c["left"]) for i,c in enumerate(g.cars)}
            for _ in range(2):
                g.step(orders)
            if version=="grip-17":
                self.assertEqual(g.winner,72)
                self.assertIsNone(g.cars[0]["finish"])
                continue
            self.assertEqual(g.finish_laps,73)
            self.assertIsNone(g.winner)
            self.assertTrue(all(c["finish"] is None for c in g.cars))
            g.turn=74000
            for c,offset in zip(g.cars,(2.,1.)):
                c.update(s=73*g.length-offset,passed=len(g.checkpoints),splits=[7320.,7360.])
            g.step(orders)
            self.assertEqual(g.winner,73)
            self.assertLess(g.cars[1]["finish"],g.cars[0]["finish"])

    def test_clock_uses_leader_in_pit_and_converts_outstanding_tickets(self):
        g=GrandPrix(2,0,track="monaco",mode="gp")
        g.turn=72000
        g.cars[0].update(completed=71,lap=72,lap_start=7200.,lane="OUT",s=71*g.length)
        g.cars[1].update(completed=70,lap=71,lap_start=7199.,s=71*g.length-50.)
        ticket=g.stewards.issue(1,"pit_speed",DRIVE)
        self.assertEqual(ticket["status"],"PENDING")
        g.prepare([0,1],[c.copy() for c in g.cars],{})
        self.assertEqual(g.finish_laps,72)
        self.assertEqual(ticket["status"],"CONVERTED")
        g.stewards.issue(1,"pit_speed",STOP)
        self.assertEqual(g.cars[1]["finish_adjustment_s"],25+38)
        self.assertEqual(g.header()["laps"],g.laps)
        self.assertGreater(g.laps,g.finish_laps)

    def test_flag_last_tick_stalled_victim_and_ties(self):
        for ending,slow in ((1,False),(0,False),(1,True)):
            g=race()
            g.control.vsc=True
            g.control.ending=ending
            if not ending:
                g.max_ticks=g.turn+1
            a,b=g.cars
            b.update(v=2.1 if slow else 30.,left=4.)
            a["v"]=60.
            g.step({0:dict(v=60.),1:dict(v=b["v"],left=4.)})
            self.assertFalse(g.stewards.passes)
            self.assertEqual(a["penalty_s"],0 if slow else 10)
        g=race()
        r=g.control
        r.vsc=True
        begin(g)
        g.cars[0]["s"]=g.cars[1]["s"]
        self.assertEqual(list(r.flag_passes(0,None)),[])
        begin(g)
        g.cars[0]["s"]+=1
        self.assertEqual(list(r.flag_passes(0,None)),[(0.,"VSC",1)])

    def test_withdrawn_process_cannot_reenter_classification(self):
        for version,classified in (("grip-17",True),("grip-18",False)):
            g=race(physics=version)
            g.stewards.issue(0,"earlier",STOP)
            g.cars[0].update(s=10*g.length+25.,completed=10,lap=11,used=["MEDIUM","HARD"])
            g.retire(0)
            g.winner=12
            g.max_ticks=g.turn+1
            g.step({1:dict(v=60.,left=2.)})
            self.assertEqual(g.cars[0]["classified"],classified)
            self.assertEqual(g.result()["score"][0]>0,classified)

    def test_unserved_stop_cannot_be_classified_by_parking(self):
        g=race()
        t=g.stewards.issue(0,"earlier",STOP)
        t.update(counted_crossings=2,crossings_remaining=0)
        g.cars[0].update(s=10*g.length+50.,completed=10,lap=11,v=0.,used=["MEDIUM","HARD"])
        for _ in range(101):
            g.step({1:dict(v=20.,left=2.)})
        g.winner=12
        g.complete_tick(g.cars,False)
        self.assertEqual((t["status"],g.cars[0]["flag"],g.result()["score"][0]),("UNSERVED","BLACK",0))


class ContactTests(TestCase):
    def test_chop_brake_check_and_offset_rear_contact(self):
        for delta,y,brake,chop,want in ((20,0,True,False,"brake_check"),(20,2.1,False,True,"late_chop"),
                                        (9.9,0,False,False,"rear_end"),(12,1.85,False,False,"rear_end")):
            g=race(track="monza")
            a,b=g.cars
            a.update(v=40.,left=y,lateral_v=-4. if chop else 0.)
            b.update(v=40.+delta,s=94.55,left=0.)
            g.step({0:dict(v=0. if brake else 40.,left=0. if chop else y),1:dict(v=70.,left=0.)})
            p=g.control.penalties
            self.assertEqual([(e["reason"],e["seat"]) for e in p],[(want,int(want=="rear_end"))])

    def test_remote_booking_does_not_hide_a_brake_check(self):
        g=race(track="monza")
        g.cars[0].update(v=40.,left=0.)
        g.cars[1].update(v=60.,s=94.55,left=0.)
        g.step({0:dict(v=0.,left=0.,pit=3),1:dict(v=70.,left=0.)})
        self.assertEqual(g.pits[0]["phase"],"REQUESTED")
        self.assertEqual([(e["seat"],e["reason"]) for e in g.control.penalties],[(0,"brake_check")])

    def test_chain_contact_does_not_charge_secondary_impacts(self):
        g=race(3,track="monza")
        for c,s,v in zip(g.cars,(102.,96.5,91.),(20.,40.,60.)):
            c.update(s=s,v=v,left=0.)
        g.step({i:dict(v=70.,left=0.) for i in range(3)})
        for a,b in zip(g.cars,g.cars[1:]):
            self.assertAlmostEqual(a["s"]-b["s"],5.394)
        self.assertEqual([(p["seat"],p["reason"]) for p in g.control.penalties],[(1,"rear_end")])

    def test_one_lift_does_not_reset_repeat_contact_evidence(self):
        g=race()
        r=g.control
        r.last_rear_end[1,0]=0
        for throttle in (1.,1.,0.,1.,1.):
            traces=begin(g)
            traces[1]["throttle"]=throttle
            r.duels.commands(traces)
        r.contact(1,0,101.,"rear_end")
        self.assertEqual(g.stewards.pending(1)[0]["type"],STOP)

    def test_unilateral_pressure_after_first_touch_across_lap(self):
        g=race()
        r=g.control
        g.cars[0]["s"]+=g.length
        t=begin(g)
        r.contact(1,0,101.,"contact")
        r.review(t)
        t=begin(g)
        moves=[Motion(30.,0.,3.,True,0),Motion(30.,1.7,3.,True,0)]
        t[0]["reasons"].add("wall")
        r.duels.predict(1,0,2.,moves,t)
        r.contact(1,0,101.,"contact")
        r.review(t)
        self.assertEqual([p["reason"] for p in r.penalties],["collision_loss"])

    def test_slow_and_intermittent_squeezes(self):
        for move in (.039,.11):
            g=race()
            for k in range(52):
                t=begin(g)
                left=2. if k%10==9 else 2.-move
                moves=[Motion(30.,0.,3.,False,0),Motion(30.,left,3.,False,0)]
                Contacts(g.control).sides(moves,t,g.cars)
                g.control.review(t)
            self.assertEqual([p["reason"] for p in g.control.penalties],["squeeze"])

    def test_victim_cannot_force_no_return_or_manufacture_harm(self):
        for stall in (True,False):
            g=race()
            r=g.control
            r.duels.pending[0,1]=dict(start=0,deadline=50,clear=0,behind=True)
            r.duels.offences[0]=1
            g.cars[0].update(s=110.,v=0.)
            g.cars[1].update(v=2.2 if stall else 30.,left=9.,line_target=9.)
            for _ in range(8):
                t=begin(g)
                if not stall:
                    r.touching.add((0,1))
                    t[1]["reasons"].add("track_limits")
                r.review(t)
            self.assertFalse(r.penalties)
            self.assertEqual(bool(r.duels.orders()),not stall)

    def test_narrow_but_feasible_three_wide(self):
        g=race(3,"monaco")
        for c,y in zip(g.cars,(-2.,0.,2.)):
            c.update(s=100.,left=y,v=30.,yaw_rate=.5)
        t=begin(g)
        moves=[Motion(30.,y,3.,False,0) for y in (-1.7,.2,1.7)]
        Contacts(g.control).sides(moves,t,g.cars,{i:(-2.,2.) for i in range(3)})
        for m,y in zip(moves,(-2.,0.,2.)):
            self.assertAlmostEqual(m.left,y)
        self.assertLess(moves[0].distance,3.)
        self.assertLess(g.cars[0]["yaw_rate"],.5)


class PenaltyTests(TestCase):
    def test_no_protection_on_request_and_no_ticket_for_aborted_trip(self):
        for phase in ("CLEARED","COMMITTED"):
            g=race()
            s=g.stewards
            g.pits[0].update(phase=phase,request=3,guide_s=90.,guide_start=-6.,line=g.length)
            a,b=g.cars
            a.update(left=-6.,v=22.)
            b.update(left=0.,line_target=-5.)
            t=begin(g)
            b["left"]=-5.
            s.crossings(g.control.previous,t,[(0,1,a["s"],"contact")])
            self.assertFalse(s.tickets[1])
            self.assertEqual(bool(s.deferred),phase=="COMMITTED")
            s.deny(0,"OUTSIDE_ENTRY")
            self.assertFalse(s.deferred)
            self.assertFalse(s.tickets[1])

    def test_entry_speed_cannot_be_laundered_by_contact(self):
        for line,source in ((None,"CONTACT"),((79.8,"CONTACT"),"DRIVER")):
            g=race()
            g.stewards.line_speed[0]=line
            g.stewards.entry_speed(0,g.cap if line else 79.8,source)
            self.assertEqual([t["type"] for t in g.stewards.tickets[0]],[STOP])

    def test_reverse_input_does_not_cancel_exit_crossing(self):
        g=race()
        c=g.cars[0]
        c.update(s=g.exit+4,left=g.stewards.edge,line_target=-9.)
        g.pits[0].update(phase="EXIT_LANE")
        t=begin(g)
        c["left"]+=.9
        g.stewards.crossings(g.control.previous,t,[])
        self.assertIn((0,"exit"),g.stewards.incidents)

    def test_finish_in_pit_converts_once(self):
        for kind,seconds in ((DRIVE,25),(STOP,38)):
            g=race(1)
            c=g.cars[0]
            t=g.stewards.issue(0,"earlier",kind)
            g.stewards.change(t,"SERVING")
            c.update(lane="OUT",ghost=True,s=12*g.length-1,completed=11,lap=12,
                     lap_start=40.,passed=len(g.checkpoints),splits=[42.,46.],
                     used=["MEDIUM","HARD"],left=-13.,v=g.cap)
            g.pits[0].update(phase="OUTBOUND",purpose=kind,penalty_id=t["id"],line=12*g.length)
            g.step({})
            g.stewards.finish(0)
            self.assertEqual((c["flag"],t["status"],c["finish_adjustment_s"]),("CHEQUERED","CONVERTED",seconds))
            self.assertEqual(adjusted_time(c),round(c["finish"]+seconds,6))

    def test_missed_box_and_repeat_block(self):
        g=race(1)
        s=g.stewards
        t=s.issue(0,"earlier",STOP)
        s.change(t,"SERVING")
        g.pits[0].update(phase="OUTBOUND",purpose=STOP,penalty_id=t["id"],missed=True)
        s.release(0)
        self.assertEqual(t["counted_crossings"],1)
        for _ in range(2):
            g.pits[0]["exemption"]="OCCUPIED"
            g.control.turn+=1
            s.crossing(0)
        self.assertEqual((t["counted_crossings"],t["exempt_crossings"]),(2,1))

    def test_old_and_new_notices_in_final_window(self):
        g=race()
        t=g.stewards.issue(0,"prior",DRIVE)
        g.cars[1].update(completed=9,lap=9,used=["MEDIUM","HARD"])
        g.crossings=[(50.,1)]
        g.complete_tick(g.cars,False)
        u=g.stewards.issue(0,"late",DRIVE)
        self.assertEqual([x["status"] for x in (t,u)],["CONVERTED"]*2)
        self.assertEqual(g.cars[0]["finish_adjustment_s"],50)


class BalanceTests(TestCase):
    def test_motor_and_floor_tradeoffs(self):
        engines=[]
        for kw in (60,100,160):
            d=design()
            d["power_unit"].update(power_kw=800,boost_kw=kw)
            engines.append(Game(1,0,[d]).machines[0].engine_kw)
        self.assertEqual(engines,[700]*3)
        d=design(load=115)
        old=Game(1,0,[d],physics="grip-17")
        self.assertGreater(Game(1,0,[d]).machines[0].drag,old.machines[0].drag)
        d["floor"].update(channel_depth=.12,diffuser_angle=12)
        d["power_unit"].update(power_kw=795,boost_kw=60)
        self.assertGreater(Game(1,0,[d]).machines[0].cost,100_000_000)
        self.assertGreater(Game(1,0,[design(height=-40)]).machines[0].bump_loss,0)
        self.assertLess(Tyres(3,balanced=True).peak,Tyres(3).peak)

    def test_no_attack_from_far_side_or_regen_under_vsc(self):
        g=race()
        a,b=g.cars
        a.update(v=60.,left=-5.,energy_kj=0.)
        b.update(s=110.,v=60.,left=5.)
        control(g,0,g.cars,[0,1],90.,True,False)
        self.assertEqual(a["attack_ticks"],0)
        g.control.vsc=True
        g.step({0:dict(v=20.,left=-5.),1:dict(v=60.,left=5.)})
        self.assertEqual(a["regen_kw"],0.)

    def test_saturated_steering_has_no_extra_gain(self):
        values=[]
        for offset in (1.5,1.51,2.,2.5,9.):
            g=Game(1,0)
            c=g.cars[0]
            c.update(s=100.,v=55.,left=0.,line_target=offset)
            g.step({0:dict(v=55.,left=offset)})
            values.append(c["lateral_v"])
        self.assertLess(abs(values[1]-values[0]),.01)
        self.assertEqual(values[2:],[values[2]]*3)

    def test_cross_lap_tows_do_not_stack_or_grant_attack(self):
        g=race(3)
        for c,s in zip(g.cars,(g.length-5.,5.,8.)):
            c.update(s=s,v=45.,left=0.)
        self.assertEqual(control(g,0,g.cars,[0,1,2],90.,True,False)[0],1.)
        self.assertEqual(g.cars[0]["attack_ticks"],0)
        self.assertGreater(control(g,1,g.cars,[0,1],90.,True,False)[2],0.)
        self.assertEqual(control(g,0,g.cars,[0,1,2],90.,True,True),(0.,False,0.))

    def test_wall_and_outer_radius(self):
        g=race(track="monaco")
        c=g.cars[0]
        c.update(yaw=.05,lateral_v=1.)
        v=g.engine.impact(0,c,45.,dict(impact_mps=1.))
        self.assertGreater(c["aero_damage"],0.)
        self.assertNotEqual(c["yaw"],0.)
        self.assertLess(v,42.)
        c.update(left=-10.,v=70.)
        self.assertAlmostEqual(settle(c,c.copy(),3.,.1,.1,balanced=True),6.)
        for track in PLAY_TRACKS:
            gp=race(22,track)
            next_gate = 3 if track=="abudhabi" else 0
            self.assertLess(gp.exit+12,gp.checkpoints[next_gate]["s"])


class DriverTests(TestCase):
    def test_displaced_sprint_drivers_aim_back_inside(self):
        g=Game(1,0,track="silverstone")
        g.cars[0].update(s=2300.,left=8.5,v=35.)
        with TemporaryDirectory() as tmp:
            for name in ("reserve.py","starter.cpp"):
                if name.endswith(".cpp") and not core.find_compiler():
                    continue
                cmd=core.command_for(ROOT/"drivers"/name,Path(tmp))
                reply=subprocess.run(cmd,input=g.encode(0),text=True,capture_output=True,check=True,timeout=15)
                self.assertLessEqual(abs(g.decode(0,reply.stdout.strip())["left"]),g.observe(0)["halfWidth"]-1.)

    def test_sample_drivers_slow_for_own_return_only(self):
        g=Game(3,0,track="monza")
        g.cars[0].update(s=100.,left=0.,v=45.)
        g.cars[1].update(s=99.,left=3.,v=22.)
        g.cars[2].update(s=65.,left=-3.,v=20.)
        def order(seat):
            g.control.duels.pending={(seat,1):dict(start=0,deadline=50,clear=0,behind=True)}
            return g.encode(0)
        own,other=order(0),order(2)
        with TemporaryDirectory() as tmp:
            for name in ("vector.py","attack.py","pace.py","reserve.py","nova.cpp","starter.cpp"):
                if name.endswith(".cpp") and not core.find_compiler():
                    continue
                with self.subTest(driver=name):
                    cmd=core.command_for(ROOT/"drivers"/name,Path(tmp))
                    def speed(line):
                        reply=subprocess.run(cmd,input=line,text=True,capture_output=True,check=True,timeout=15)
                        return g.decode(0,reply.stdout.strip())["v"]
                    self.assertLess(speed(own),speed(other))

class PlatformTests(TestCase):
    def test_bad_actions_and_cumulative_wall_are_seat_local(self):
        for body,reason in (("print('bad')","too_many_bad_actions"),
                            ("time.sleep(.08)\nprint('60 0')","driver_wall_limit")):
            with self.subTest(reason=reason),patch.object(budget,"driver_wall_ms",return_value=500 if reason=="driver_wall_limit" else 15000):
                result,doc=core.run_match(Game,[driver(body)],["A"],0)
                self.assertEqual(result["bots"][0]["dead"],reason)
                self.assertFalse(result["match_wall_exceeded"])
                self.assertEqual(verify(doc),result["turns"])

    def test_signatures_ignore_setup_and_tied_points_stop_at_zero(self):
        a,b=[signature("spa",["a"],{"a":dict(version=1,tickets={"spa":x})}) for x in ("x","y")]
        self.assertEqual(a,b)
        standings=points([dict(finish=min(i,8)) for i in range(1,23)])
        self.assertAlmostEqual(sum(c["points"] for c in standings),36.)
        self.assertGreaterEqual(standings[-1]["points"],0.)

    def test_grid_allows_more_judge_time_only(self):
        for mode in ("sprint","short","gp"):
            pair=budget.policy(mode=mode,seats=2)
            grid=budget.policy(mode=mode,seats=22)
            self.assertLess(pair.pop("match_wall_ms"),grid.pop("match_wall_ms"))
            self.assertEqual(pair,grid)

    def test_over_budget_legacy_registration(self):
        from ladder import Ladder
        from types import SimpleNamespace
        d=design(load=115)
        d["floor"].update(channel_depth=.12,diffuser_angle=12)
        d["power_unit"].update(power_kw=795,boost_kw=60)
        with patch("ladder.request",return_value=dict(state=dict(registered=d))):
            with self.assertRaisesRegex(ValueError,"预算"):
                Ladder.register(SimpleNamespace(path=None),"old")

    def test_wall_timeout_on_discarded_turn(self):
        g=Game(1,0)
        doc=dict(header=g.header(),names=["a"],frames=[g.frame(),g.step({})])
        doc["result"]=dict(g.result(),match_wall_exceeded=True,wall_ms=200,
                          limits=dict(match_wall_ms=200),
                          bots=[dict(dead="wall_timeout",faults=[[1,"wall_timeout"]])])
        self.assertEqual(verify(doc),1)
        doc["result"]["bots"][0]["faults"][0][0]=0
        with self.assertRaises(ValueError):
            verify(doc)

    def test_version_cannot_opt_out_of_stewarding(self):
        g=Game(2,0)
        doc=dict(header=g.header(),names=["a","b"],frames=[g.frame()])
        while not g.done:
            doc["frames"].append(g.step({}))
        doc["result"]=g.result()
        self.assertEqual(verify(doc),g.turn)
        del doc["header"]["flag_passes"]
        with self.assertRaises(ValueError):
            verify(doc)
