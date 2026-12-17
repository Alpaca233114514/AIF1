"""Meridian: a guided driver for solo qualifying, sprints and multi-lap races."""
import json
from math import floor, sqrt, tanh
import sys

from pace import race_line


def smooth(values, radius):
    """Circular moving average, including both sides of the timing line."""
    total = sum(values[-radius:]) + sum(values[:radius + 1])
    result = []
    for i in range(len(values)):
        result.append(total / (2 * radius + 1))
        total += values[(i + radius + 1) % len(values)] - values[i - radius]
    return result


def sample_at(values, position):
    i = floor(position)
    a = values[i % len(values)]
    return a + (values[(i + 1) % len(values)] - a) * (position - i)


class Meridian:
    def __init__(self, obs):
        layout = obs["layout"]
        n = len(layout)
        self.ds = ds = obs["length"] / n
        self.caution = "GREEN"
        self.caution_speed = 96.
        solo = len(obs["cars"]) == 1 and "total_laps" not in obs
        self.room = [min(w - .24, 9.) for _, w, _ in layout]

        # 短窗口找弯心，长窗口识别需要持续留出侧向抓地的长弯。
        bends = smooth([r[0] for r in layout], max(1, round(14 / ds)))
        sweep = smooth(bends, max(1, round(58 / ds)))
        width = .92 if solo else .80
        line = [w * width * tanh(300 * k) for w, k in zip(self.room, bends)]
        for direction in (1, -1):
            for j in range(2 * n):
                i = (direction * j) % n
                prev = line[(i - direction) % n]
                step = ds * min(.17, 8 / layout[i][2])
                line[i] = max(prev - step, min(prev + step, line[i]))
        self.line = smooth(smooth(line, 3), 3)

        # 从弯心向前一段直道逆推制动点，横向负荷越大，可用制动力越少。
        self.v2 = [0.] * n
        speed2 = 96. ** 2
        pace = 1.11 if solo else 1.01
        for j in range(2 * n - 1, -1, -1):
            i = j % n
            k, _, limit = layout[i]
            radius = max(.8, min(1.2, 1 - k * self.line[i]))
            load = min(1., abs(k) * speed2 / (radius * (20. + .0055 * speed2)))
            decel = .95 * min(46., 20 + .0045 * speed2) * sqrt(1. - load ** 2) + .0012 * speed2
            steady = max(0., min(1., (abs(sweep[i]) - .009) / .008))
            cap = limit * (pace - .08 * steady)
            speed2 = min(96. ** 2, cap * cap * radius, speed2 + 2 * decel * ds * radius)
            self.v2[i] = speed2

    def sample(self, car, grip):
        p = car["s"] / self.ds
        speed = car["v"] / self.ds
        look = p + .57 * speed
        room = min(self.room[j % len(self.room)] for j in range(floor(p), floor(look) + 2))
        speed2 = sample_at(self.v2, p + .105 * speed)
        # 用横向速度预测推向弯外的偏差，给前轴留出修正走线的余量。
        offset = sample_at(self.line, p)
        if abs(offset) > 2.:
            error = offset - car["left"] - .32 * car["lateral_v"]
            outward = error if offset > 0 else -error
            speed2 *= max(.68, 1 - .025 * max(0., outward - 1.8))
        target = sqrt(speed2 * grip * (1 - .36 * car.get("aero_damage", 0.)))
        return target, sample_at(self.line, look), room

    @staticmethod
    def tyres(obs):
        car = obs["car"]
        if not obs["turn"]:
            return 2
        if (car["lane"] != "TRACK" or obs["lap"] >= obs["total_laps"]
                or car["pit"]["requested"] or car["pit"]["entry_distance"] <= 0):
            return 0
        # 中胎起步，优先换硬胎。若下一圈进站前会磨尽，则提前停站。
        distance = max(car["tyres"]["distance"], obs["length"])
        next_stop = car["pit"]["entry_distance"] + obs["length"]
        worn = car["wear"] * (1 + next_stop / distance) > .94
        scheduled = not car["stops"] and obs["lap"] >= round(.42 * obs["total_laps"])
        if scheduled or (worn and car["pit"]["entry_distance"] < 400):
            for code, name in ((3, "HARD"), (2, "MEDIUM"), (1, "SOFT")):
                if car["available_sets"][name]:
                    return code
        return 0

    def drive(self, obs):
        car = obs["car"]
        v, left, _ = race_line(obs, 1., self)
        yielding = False
        for order in obs.get("control", {}).get("give_back", ()):
            if order["seat"] == obs["seat"]:
                yielding = True
                v = min(v, max(5., obs["cars"][order["other"]]["v"] - 6.))
        boost = int(not yielding and v > car["v"] + .7 and (car["v"] < 82 or car["attack_ticks"])
                    and car.get("race_flag", "GREEN") == "GREEN" and car.get("vsc_reference") is None)
        if "total_laps" in obs:
            return v, left, boost, self.tyres(obs)
        return v, left, boost


def main():
    for line in sys.stdin:
        obs = json.loads(line)
        if obs["turn"] == 0:
            driver = Meridian(obs)
        print(*driver.drive(obs), flush=True)


if __name__ == "__main__":
    main()
