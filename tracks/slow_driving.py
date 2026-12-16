"""AIF1 local evidence thresholds for unnecessary slow driving."""
from race_control import running

START_GRACE = 50
WARNING = 100
DISQUALIFY = 300
MAX_SPEED = 15.
PIT_PHASES = {"APPROACH", "CLEARED", "COMMITTED", "EXIT_LANE", "MERGING"}


def clear_road(control, seat, car):
    if control.vsc:
        return False
    old = control.previous[seat]
    # 自己造成的黄旗不能成为免责理由。 A car's own yellow zone is not an exemption.
    for position in (old["s"], car["s"]):
        zone = control.zone(position)
        if zone and zone["seat"] != seat:
            return False
    for j in control.active:
        other = control.previous[j]
        if (j != seat and running(other) and other.get("lane","TRACK") == "TRACK"
                and 0 < control.gap(other,old) < max(12.,2*old["v"])
                and abs(other["left"]-old["left"]) < (other["width"]+old["width"])*.5+.5):
            return False
    return True


class SlowDriving:
    def __init__(self, count):
        self.ticks = [0]*count
        self.warned = set()

    def review(self, control, orders, traces):
        game = control.game
        if control.turn <= START_GRACE:
            return
        for i,car in enumerate(game.cars):
            command = orders.get(i, {})
            speed = car["v"]
            target = command.get("v")
            if getattr(game,"direct",False) and command:
                target = 96. if command["pedal"]>.25 else 0.
            if not self.ticks[i] and (speed >= MAX_SPEED or target is None or target >= MAX_SPEED):
                continue
            if not running(car):
                continue
            threshold = min(MAX_SPEED, .4*game.limits[game.index(car["s"])])
            if (car.get("lane","TRACK") != "TRACK" or car.get("ghost")
                    or (game.multi and game.pits[i].get("phase") in PIT_PHASES)
                    or car.get("aero_damage",0) > 0 or car.get("wear",0) >= .95
                    or traces[i]["reasons"].intersection(("contact","wall","off","slip","gate","pit"))
                    or not clear_road(control,i,car)):
                self.ticks[i] = 0
            elif target is not None and 0 <= target < threshold and .2 <= speed < threshold:
                self.ticks[i] += 1
            else:
                # 短暂补油不能清零，恢复正常速度后逐步消退。 Brief throttle pulses don't erase sustained evidence.
                self.ticks[i] = max(0,self.ticks[i]-2)
            ticks = self.ticks[i]
            if not ticks:
                self.warned.discard(i)
                if car["flag"] == "BLACK_WHITE" and car["reason"] == "slow_driving":
                    car.update(flag=None,reason=None)
            elif ticks >= DISQUALIFY:
                car.update(flag="BLACK",reason="slow_driving")
                if game.multi:
                    car["classified"] = False
                control.new.pop(i,None)
                control.record(i,car["s"],"slow_driving","disqualified",ticks=ticks)
            elif ticks >= WARNING and i not in self.warned:
                self.warned.add(i)
                if car["flag"] is None:
                    car.update(flag="BLACK_WHITE",reason="slow_driving")
                control.record(i,car["s"],"slow_driving","warning",ticks=ticks)
