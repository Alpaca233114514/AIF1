"""Repeatable constructor trials on uniform road, using the race integrator."""
from math import atan
from dynamics import setup
from physics import PhysicsEngine
from steering import WHEELBASE


class TestTrack:
    multi = False
    balanced = True
    progressive_grip = True
    control = None
    suspended = combined = axles = recovery = sporting = True
    ds = 2.
    walls = right_walls = [24.]*8
    bounds = [19.]*8

    def __init__(self,machine,curve=0.,bump=0.,speed=0.):
        self.strategy = machine.strategy
        self.range_top = 4 if self.strategy else None
        self.aero_energy = machine.adjustable
        self.machines = [machine]
        self.bumps = [bump]
        self.rows = [[0.,0.,0.,0.,0.,0.,0.,20.,curve]]*8
        self.cars = [dict(s=0.,left=0.,v=speed,finish=None,temperature=80.,slides=0,width=machine.width)]
        setup(self)
        self.engine = PhysicsEngine(self)
        self.cars[0].update(yaw_rate=speed*curve,steer=atan(WHEELBASE*curve))

    def index(self,s):
        return 0

    def _crossings(self,c,ds,left):
        return 0

    def advance(self,i,ds):
        self.cars[i]["s"] += ds

    def run(self,ticks,v,boost=False):
        orders = {0:dict(v=v,left=0.,boost=boost)}
        c = self.cars[0]
        for _ in range(ticks):
            self.engine.step(orders,[c.copy()],[0],[dict(reasons=set())],.1)
        return c


def corner(machine,radius,bump):
    # 用两秒定圆试验找可维持的速度。 Search for a sustainable speed on a two-second arc.
    lo,hi = 0.,96.
    for _ in range(10):
        speed = (lo+hi)*.5
        c = TestTrack(machine,1/radius,bump,speed).run(20,speed)
        if abs(c["left"])<.5 and c["v"]>speed-.5 and not c["slides"]:
            lo = speed
        else:
            hi = speed
    return lo*3.6


def performance(machine):
    straight = TestTrack(machine)
    launch = straight.run(30,96.,True)["v"]*3.6
    c = straight.run(570,96.,True)
    return [c["v"]*3.6, launch, corner(machine,40.,.4), corner(machine,125.,.15),
            machine.scrub, c["temperature"]]
