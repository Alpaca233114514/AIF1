"""Example explicit ERS requests for Grip-20, with legacy command fallback."""
import json
import sys

if __package__:
    from .passer import Passer
else:
    from passer import Passer


class ERSPasser(Passer):
    def traffic(self, obs, k, speed, aim):
        speed, aim = super().traffic(obs,k,speed,aim)
        if not obs.get("ers"):
            return speed, aim
        c = obs["car"]
        for i,other in enumerate(obs["cars"]):
            if i == obs["seat"] or other["lane"] != "TRACK" or other.get("flag"):
                continue
            gap = (other["s"]-c["s"]) % self.length
            # 依据接近速度留出反应距离。 Allow room for closing speed before pulling alongside.
            if 0 < gap < 55 and abs(other["left"]-c["left"]) < 2.55:
                closing = max(0., c["v"]-other["v"])
                buffer = 8 + .12*c["v"] + .35*closing + closing**2/35
                speed = min(speed, other["v"] + .75*(gap-buffer))
        return speed, aim

    def command(self, obs):
        command = super().command(obs)
        if not obs.get("ers") or not command.startswith("D "):
            return command
        _, pedal, steer, boost, pit = command.split()
        c = obs["car"]
        mode = 2 if boost == "1" else 0
        if float(pedal) > .78:
            # 抽头后再请求高速放电。 Avoid closing directly into a nearby car.
            blocked = any(i != obs["seat"] and other["lane"] == "TRACK" and not other.get("flag")
                          and -6 < (other["s"]-c["s"]+self.length/2)%self.length-self.length/2 < 35
                          and abs(other["left"]-c["left"]) < 2.55
                          for i,other in enumerate(obs["cars"]))
            if blocked and mode:
                mode = 1
            elif c["overtake_available"] and not blocked:
                mode = 3
        return f"E {pedal} {steer} {mode} {pit}"


if __name__ == "__main__":
    for raw in sys.stdin:
        obs = json.loads(raw)
        if not obs["turn"]:
            driver = ERSPasser(obs, pace=1.06)
        print(driver.command(obs), flush=True)
