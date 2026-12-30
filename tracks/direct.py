"""Direct control for local autonomous races. No target-speed or path commands."""
from grand_prix import GrandPrix, REVIEW_VERSION
from game import Game, DIRECT_VERSIONS, PHYSICS, PREVIOUS_VEHICLE, VEHICLE_MODEL
from qualifying import Qualifying, RELEASE_TICKS
from blue_pairs import BluePairs
from ers import RaceERS
from dynamics import CAPACITY

VERSION = "direct-1"
ENERGY = "weekend-energy-1"
ALLOWANCE = 12800.
RECHARGE = 1000.
_DEFAULT_BLUE = object()


class Direct:
    direct = True
    pit_codes = ("0","1","2","3","4")

    def __init__(self,*args,physics=PHYSICS,allowance=None,legacy_rigid=False,legacy_vehicle=False,vehicle_model=VEHICLE_MODEL,
                 legacy_speed=False,**kwargs):
        self.vehicle_model = None if legacy_rigid else PREVIOUS_VEHICLE if legacy_vehicle else vehicle_model
        super().__init__(*args,physics=physics,**kwargs)
        if self.physics not in DIRECT_VERSIONS or (self.multi and not self.current_pits):
            raise ValueError("direct driving requires grip-17 or later and current pit rules")

        self.open_speed = self.rigid and self.vehicle_model == VEHICLE_MODEL and not legacy_speed
        if self.open_speed:
            self.engine.grid.rules.open_speed = 1.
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
        if self.open_speed:
            h["speed_rule"] = 2
        if self.allowance is not None:
            h["energy_rule"] = dict(version=ENERGY,start_kj=self.allowance[:])
        return h

    def _observe(self,i,*,include_preview):
        obs = super()._observe(i,include_preview=include_preview)
        obs["driving"] = VERSION
        if self.rigid and self.vehicle_model==VEHICLE_MODEL:
            obs["reverse"] = True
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
        reverse = len(parts)==count and parts[0]=="R" and self.rigid and self.vehicle_model==VEHICLE_MODEL
        explicit = len(parts)==count and parts[0]=="E" and getattr(self,"ers",None) is not None
        if len(parts)!=count or (parts[0]!="D" and not reverse and not explicit):
            raise ValueError("expected D pedal steer boost pit [intent] or E pedal steer ers pit in ERS races")
        pedal,steer = map(float,parts[1:3])
        if not (-1<=pedal<=1 and -.55<=steer<=.55 and parts[3] in (("0","1","2","3") if explicit else ("0","1"))
                and parts[4] in self.pit_codes):
            raise ValueError("invalid pedal, front wheel angle, boost or tyre code")
        action = dict(pedal=pedal,steer=steer,boost=int(parts[3]),pit=int(parts[4]))
        if explicit:
            action["ers"] = action.pop("boost")
        if reverse:
            if action["boost"] or action["pit"]:
                raise ValueError("reverse requires boost and pit off")
            action["reverse"] = 1
        if count==6:
            if parts[5] not in ("0","1","2"):
                raise ValueError("invalid qualifying intent")
            action["q"] = int(parts[5])
        return action

    def step(self,orders):
        for cmd in orders.values():
            if cmd and "ers" in cmd and (not getattr(self,"ers",None) or "boost" in cmd
                    or cmd.get("reverse") or type(cmd["ers"]) is not int or not 0 <= cmd["ers"] <= 3):
                raise ValueError("invalid ERS action")
            if cmd and cmd.get("reverse") and (not self.rigid or self.vehicle_model!=VEHICLE_MODEL
                                              or cmd.get("boost") or cmd.get("pit")):
                raise ValueError("invalid reverse command")
            if cmd and ("pedal" not in cmd or "steer" not in cmd or "v" in cmd or "left" in cmd):
                raise ValueError("direct control required")
        return super().step(orders)


class DirectSprint(Direct,Game):
    pass


class DirectRace(Direct,GrandPrix):
    def __init__(self,*args,recharge=False,legacy_ers=False,ers_version=None,blue_collision=_DEFAULT_BLUE,
                 race_safety=None,braking_review=None,**kwargs):
        super().__init__(*args,**kwargs)
        if self.rigid and self.vehicle_model == VEHICLE_MODEL and not legacy_ers:
            self.ers = RaceERS(self) if ers_version is None else RaceERS(self, version=ers_version)
        else:
            self.ers = None
        eligible = self.rigid and self.vehicle_model == VEHICLE_MODEL and self.control.blue is not None
        combined = eligible and getattr(self.control.weaving,"version",1) == REVIEW_VERSION
        if blue_collision is _DEFAULT_BLUE:
            blue_collision = BluePairs.version if combined else None
        if (combined or blue_collision is not None) and (not eligible or blue_collision != BluePairs.version):
            raise ValueError("unsupported blue collision rule")
        self.blue_pairs = BluePairs(self) if blue_collision else None
        self.race_safety = combined if race_safety is None else race_safety
        if self.race_safety and not combined:
            raise ValueError("race safety requires current contact review")
        self.braking_review = self.race_safety if braking_review is None else braking_review
        if self.braking_review and not self.race_safety:
            raise ValueError("braking review requires race safety")
        self._traffic_turn = -1
        self.recharge = recharge
        if recharge:
            if self.mode!="short" or self.laps!=12 or self.allowance is not None or self.carry is not None:
                raise ValueError("lap recharge requires a fresh short race without a weekend cap")
            for c in self.cars:
                c["recharge_left_kj"] = RECHARGE

    def complete_tick(self,previous,yellow,traces=None):
        result = super().complete_tick(previous,yellow,traces)
        if self.ers:
            self.ers.update(self,previous)
        return result

    def step(self,orders):
        if self.turn == 0 and self.blue_pairs:
            self.blue_pairs.update(self.control)
        return super().step(orders)

    def _observe(self,i,*,include_preview):
        obs = super()._observe(i,include_preview=include_preview)
        if self.race_safety:
            # 只降低共享车阵的精度。 Keep own sensors, physics and replay frames exact.
            if self._traffic_turn != self.turn:
                previous = self.control.previous if self.turn else obs["cars"]
                self._traffic = []
                for row, prior in zip(obs["cars"],previous):
                    # 减速立即反映，加速最多滞后 0.5 m/s。 Never smooth braking.
                    v = row["v"]
                    v -= min(.5,max(0.,v-prior["v"])*.5)
                    self._traffic.append(dict(row,v=round(v,0),s=round(row["s"],1)))
                self._traffic_turn = self.turn
            obs["cars"] = self._traffic
        if self.ers:
            obs["ers"] = self.ers.header()
            c = obs["car"]
            c.update(energy_capacity_kj=CAPACITY, overtake_available=self.ers.available(self,i),
                     chase_available=self.ers.chase(self,i),
                     overtake_active=c["overtake"],
                     detection_distance=self.ers.detection_distance(c["s"], self.length))
        if self.blue_pairs:
            # Neither the shared public frame nor other drivers' state is modified.
            obs["non_contact_mask"] = self.blue_pairs.mask[i]
            obs["blue_pass_mask"] = self.blue_pairs.passable[i]
        return obs

    def advance(self,i,ds):
        c = self.cars[i]
        before = c["completed"]
        super().advance(i,ds)
        if self.recharge and before<c["completed"]<self.laps:
            c["recharge_left_kj"] = RECHARGE

    def header(self):
        h = super().header()
        if self.race_safety:
            h["race_safety"] = 1
        if self.braking_review:
            h["braking_review"] = 2
        if self.ers:
            h["ers"] = self.ers.header()
        if self.blue_pairs:
            h["blue_collision"] = self.blue_pairs.version
            if self.control.space and self.control.space.pair_aware:
                h["pair_review"] = 1
        if self.recharge:
            h["lap_recharge_kj"] = RECHARGE
        return h


class DirectQ(Direct,Qualifying):
    def __init__(self,*args,blue_collision=_DEFAULT_BLUE,legacy_spacing=False,**kwargs):
        super().__init__(*args,**kwargs)
        eligible = self.free_start and not kwargs.get("legacy_timing") and len(self.cars) > 1
        self.tokyo_spacing = eligible and self.countback and len(self.cars)==12 and not legacy_spacing
        if self.tokyo_spacing:
            self.release_ticks = RELEASE_TICKS
        if blue_collision is _DEFAULT_BLUE:
            blue_collision = BluePairs.version if eligible else None
        if blue_collision is not None and (not eligible or blue_collision != BluePairs.version):
            raise ValueError("unsupported qualifying collision rule")
        self.blue_pairs = BluePairs(self) if blue_collision else None

    def header(self):
        h = super().header()
        if self.tokyo_spacing:
            h["qualifying"]["series"] = "tokyo-11"
        if self.blue_pairs:
            h["blue_collision"] = self.blue_pairs.version
        return h

    def _observe(self,i,*,include_preview):
        obs = super()._observe(i,include_preview=include_preview)
        if self.blue_pairs:
            obs["non_contact_mask"] = self.blue_pairs.mask[i]
            obs["blue_pass_mask"] = self.blue_pairs.passable[i]
        return obs
