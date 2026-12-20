"""Direct control for local autonomous races. No target-speed or path commands."""
from grand_prix import GrandPrix
from game import Game, DIRECT_VERSIONS, PHYSICS, PREVIOUS_VEHICLE, VEHICLE_MODEL
from qualifying import Qualifying

VERSION = "direct-1"
ENERGY = "weekend-energy-1"
ALLOWANCE = 12800.
RECHARGE = 1000.


class Direct:
    direct = True
    pit_codes = ("0","1","2","3","4")

    def __init__(self,*args,physics=PHYSICS,allowance=None,legacy_rigid=False,legacy_vehicle=False,vehicle_model=VEHICLE_MODEL,**kwargs):
        self.vehicle_model = None if legacy_rigid else PREVIOUS_VEHICLE if legacy_vehicle else vehicle_model
        super().__init__(*args,physics=physics,**kwargs)
        if self.physics not in DIRECT_VERSIONS or (self.multi and not self.current_pits):
            raise ValueError("direct driving requires grip-17 or later and current pit rules")

        self.allowance = None
        if allowance is not None:
            if (getattr(self,"mode",None)!="short" or self.laps!=12 or self.carry is not None
                    or len(allowance)!=len(self.cars)
                    or any(type(x) not in (int,float) or not 0<=x<=ALLOWANCE for x in allowance)
                    or (hasattr(self,"stage") and any(x!=ALLOWANCE for x in allowance))):
                raise ValueError("invalid weekend energy allocation")
            self.allowance = list(allowance)
            for c,x in zip(self.cars,self.allowance):
                c["allowance_kj"] = x

    def header(self):
        h = dict(super().header(),driving=VERSION)
        if self.allowance is not None:
            h["energy_rule"] = dict(version=ENERGY,start_kj=self.allowance[:])
        return h

    def _observe(self,i,*,include_preview):
        obs = super()._observe(i,include_preview=include_preview)
        obs["driving"] = VERSION
        c = obs["car"]
        if self.refined:
            c.update(self.engine.grid.sensors(i))
        c.pop("line_target",None)
        c.pop("wheel_grip",None)
        if self.multi:
            c["tyres"].pop("grip",None)
            for other in obs["cars"]:
                other.pop("corridor_left",None)
            p = c["pit"]
            for key in ("target_left","guide","blocked","merge"):
                p.pop(key,None)
            if "geometry" in p:
                p["geometry"].pop("entry_left",None)
                p["geometry"].pop("edge",None)
        return obs

    def decode(self,i,line):
        parts = line.split()
        count = 6 if hasattr(self,"stage") else 5
        if len(parts)!=count or parts[0]!="D":
            raise ValueError("expected D pedal steer boost pit [intent]")
        pedal,steer = map(float,parts[1:3])
        if not (-1<=pedal<=1 and -.55<=steer<=.55 and parts[3] in ("0","1")
                and parts[4] in self.pit_codes):
            raise ValueError("invalid pedal, front wheel angle, boost or tyre code")
        action = dict(pedal=pedal,steer=steer,boost=int(parts[3]),pit=int(parts[4]))
        if count==6:
            if parts[5] not in ("0","1","2"):
                raise ValueError("invalid qualifying intent")
            action["q"] = int(parts[5])
        return action

    def step(self,orders):
        for cmd in orders.values():
            if cmd and ("pedal" not in cmd or "steer" not in cmd or "v" in cmd or "left" in cmd):
                raise ValueError("direct control required")
        return super().step(orders)


class DirectSprint(Direct,Game):
    pass


class DirectRace(Direct,GrandPrix):
    def __init__(self,*args,recharge=False,**kwargs):
        super().__init__(*args,**kwargs)
        self.recharge = recharge
        if recharge:
            if self.mode!="short" or self.laps!=12 or self.allowance is not None or self.carry is not None:
                raise ValueError("lap recharge requires a fresh short race without a weekend cap")
            for c in self.cars:
                c["recharge_left_kj"] = RECHARGE

    def advance(self,i,ds):
        c = self.cars[i]
        before = c["completed"]
        super().advance(i,ds)
        if self.recharge and before<c["completed"]<self.laps:
            c["recharge_left_kj"] = RECHARGE

    def header(self):
        h = super().header()
        if self.recharge:
            h["lap_recharge_kj"] = RECHARGE
        return h


class DirectQ(Direct,Qualifying):
    pass
