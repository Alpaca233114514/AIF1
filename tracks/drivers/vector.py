"""Vector, a standalone driver for sprint and multi-lap races."""
import json
from math import floor, sqrt, tanh
import sys


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def sample(table, p):
    i = floor(p)
    a = table[i % len(table)]
    return a + (p - i) * (table[(i + 1) % len(table)] - a)


class Vector:
    pace = 1.031
    braking = 1.
    hairpin = .029
    roll = .068
    width = .88
    lateral = 4.0
    lead = .41
    boost_max = 82

    def __init__(self, obs):
        rows = obs["layout"]
        n = len(rows)
        self.ds = ds = obs["length"] / n
        self.room = [min(9., w - .24) for _, w, _ in rows]
        self.flag = "GREEN"
        self.caution = 96.
        self.previous = {}
        self.passing = {}
        if "wheel_load" in obs["car"]:
            # 拖刹时后轮卸载，预留入弯余量。 Leave rear grip in reserve during trail braking.
            self.pace = .987
            self.braking = .89
        if "total_laps" not in obs:
            self.pace += .015
            self.braking += .03
        constructor = "temperature" in obs["car"]
        self.base = 9.81 * (2.08 if constructor else 2.)
        # 从限速反推下压力，优先使用路面平整的弯道。 Estimate aero from the least bumpy corners.
        loads = sorted(abs(k) - self.base / v**2 for k, _, v in rows if 38 < v < 72)
        self.aero = loads[int(.93 * len(loads))] if loads and constructor else .0036

        def smooth(values, radius):
            total = sum(values[-radius:]) + sum(values[:radius + 1])
            result = []
            for i in range(n):
                result.append(total / (2 * radius + 1))
                total += values[(i + radius + 1) % n] - values[i - radius]
            return result

        curvature = smooth([k for k, _, _ in rows], max(1, round(14 / ds)))
        line = [w * self.width * tanh(310 * k) for w, k in zip(self.room, curvature)]
        # 双向限制横移速度，跨计时线保持连续。 Limit lateral travel in both directions around the seam.
        speed = self.envelope(rows, line, 1.)
        steps = [ds * min(.17, self.lateral / sqrt(v)) for v in speed]
        low, high = line.copy(), line.copy()
        for direction in (1, -1):
            for j in range(2 * n):
                i = (j * direction) % n
                prev = (i - direction) % n
                step = steps[prev if direction == 1 else i]
                low[i] = min(low[i], low[prev] + step)
                high[i] = max(high[i], high[prev] - step)
        self.line = smooth(smooth([.5 * (a + b) for a, b in zip(low, high)], 3), 3)
        self.profiles = [self.envelope(rows, self.line, i / 10) for i in range(5, 12)]

    def envelope(self, rows, line, grip):
        n = len(line)
        profile = [0.] * n
        v2 = 96**2
        # 逆推每段制动余量，横向负载占用同一抓地预算。 Backsolve braking with combined tyre forces.
        for j in range(n + min(n, int(330 / self.ds)), 0, -1):
            i = (j - 1) % n
            k = rows[i][0]
            radius = clamp(1 - k * line[i], .8, 1.2)
            curve = abs(k) / radius
            pace = self.pace - self.hairpin * clamp((curve - .026) * 25, 0., 1.)
            cap = self.base * grip / max(.0001, curve / pace**2 - self.aero * grip)
            mid = .5 * (k + rows[(i + 1) % n][0])
            usage = min(1., abs(mid) * v2 / (radius * (self.base + self.aero * v2) * grip))
            spare = sqrt(1 - usage**2)
            brake = self.braking - self.roll * clamp((1100 - v2) / 600, 0., 1.)
            decel = (min(46., 20 + .0045 * v2) * grip * spare + .001 * v2) * brake
            v2 = profile[i] = min(96**2, cap, v2 + 2 * decel * self.ds * radius)
        return profile

    def traffic(self, obs, target, line, room):
        c = obs["car"]
        v, x = c["v"], c["left"]
        flag = c.get("race_flag", "GREEN")
        if flag != self.flag:
            self.flag = flag
            self.caution = max(6., v * (.64 if flag == "DOUBLE_YELLOW" else .89))
        if flag != "GREEN":
            target = min(target, self.caution, 27. if flag == "DOUBLE_YELLOW" else 44.)
        reference = c.get("vsc_reference")
        if reference is not None:
            target = min(target, max(0., reference - 2 + min(0., 12 * c["vsc_delta"])))
        caution = flag != "GREEN" or reference is not None
        if c.get("blue_for") is not None and abs(obs["curvature"]) < .003:
            target = min(target, max(10., obs["cars"][c["blue_for"]]["v"] - 6))
            line = x
        lower, upper = -room, room
        passing = {}
        nearby = []
        for i, other in enumerate(obs["cars"]):
            if (i == obs["seat"] or other["finish"] is not None or other.get("flag") in ("BLACK", "RETIRED")
                    or other.get("lane", "TRACK") != "TRACK"):
                continue
            gap = other["s"] - c["s"]
            if "total_laps" in obs:
                gap = (gap + obs["length"] / 2) % obs["length"] - obs["length"] / 2
            if -14 < gap < 140:
                nearby.append((abs(gap), gap, i, other))
        for _, gap, i, other in sorted(nearby):
            length = .5 * (c["length"] + other["length"])
            width = .5 * (c["width"] + other["width"])
            closing = v - other["v"]
            y = other["left"]
            drift = clamp((y - self.previous.get(i, y)) / obs["dt"], -5.5, 5.5)
            if gap <= -length - max(2., -.75 * closing) or gap > max(24., .68 * v, length + 1.3 * closing):
                continue
            if caution and gap > 0 and other["v"] > 2:
                target = min(target, other["v"] + .68 * (gap - 4))
            # 在并排前选边，车身分离前不换边。 Commit to a side until both cars are clear.
            dx = x - y
            side = self.passing.get(i, 1 if (dx if abs(dx) > .65 else line - y) > 0 else -1)
            if gap < length + 2 or abs(dx) > width:
                side = 1 if dx > 0 else -1
            elif side * y + width + .45 > room:
                side = -side
            passing[i] = side
            margin = width + .65 + clamp(side * drift * .36, 0., 1.1)
            blocked = y + margin > upper if side > 0 else y - margin < lower
            if side > 0:
                lower = min(upper, max(lower, y + margin))
            else:
                upper = max(lower, min(upper, y - margin))
            if gap >= length and (side * dx < width + .25 or blocked):
                free = gap - length - 1.2
                target = min(target, other["v"] + min(1.25 * free, sqrt(32 * max(0., free))))
            if abs(gap) < length + 2 and abs(obs["curvature"]) > .01:
                target *= .96
        self.previous = {i: o["left"] for i, o in enumerate(obs["cars"])}
        self.passing = passing
        return max(0., target), clamp(line, lower, upper)

    def tyres(self, obs):
        c = obs["car"]
        if not obs["turn"]:
            return 2
        if obs["lap"] >= obs["total_laps"] or c["pit"]["entry_distance"] <= 0:
            return 0
        if not c["stops"] and obs["lap"] >= round(.41 * obs["total_laps"]):
            return 3
        # 进站窗口前估算能否再跑一圈。 Project wear through the following lap.
        distance = c["tyres"]["distance"]
        rate = c["wear"]/max(distance,obs["length"])
        next_entry = c["pit"]["entry_distance"]+obs["length"]
        if c["wear"] > .87 or (next_entry < obs["length"]+250 and c["wear"]+rate*next_entry > .96):
            for i, name in ((3, "HARD"), (2, "MEDIUM"), (1, "SOFT")):
                if c["available_sets"][name]:
                    return i
        return 0

    def drive(self, obs):
        c = obs["car"]
        speed, left = c["v"], c["left"]
        if c.get("lane", "TRACK") != "TRACK" or c["finish"] is not None:
            return dict(v=0., left=0., boost=0, pit=0)
        p = c["s"] / self.ds
        if "tyres" in c or "physics" in obs:
            grip = obs.get("brake_grip",obs["brake"] / min(46., 20 + .0045 * speed**2))
        else:
            grip = (1 - c.get("wear", 0.))**2
        grip *= 1 - .32 * c.get("aero_damage", 0.)
        # 在相邻抓地档的速度平方间插值。 Interpolate squared speed between adjacent grip profiles.
        t = clamp(grip * 10 - 5, 0., len(self.profiles) - 1)
        index = min(int(t), len(self.profiles) - 2)
        pos = p + obs["dt"] * speed / (self.ds * clamp(1 - left * obs["curvature"], .8, 2.5))
        a = sample(self.profiles[index], pos)
        b = sample(self.profiles[index + 1], pos)
        target = sqrt(a + (t - index) * (b - a))
        look = p + self.lead * speed / self.ds
        room = min(self.room[j % len(self.room)] for j in range(floor(p), floor(look) + 2))
        line = clamp(sample(self.line, look), -room, room)
        pit = self.tyres(obs) if "tyres" in c else 0
        if "pit" in c and "phase" not in c["pit"] and obs["turn"] and (pit or c["pit"]["requested"]):
            d = c["pit"]["entry_distance"]
            if d > 0:
                target = min(target, sqrt((c["pit"]["speed_limit"] - .2)**2 + 36 * grip * max(0., d - 9)))
                if d < 120:
                    line = obs["pit_side"] * min(3., room)
        if c["s"] < 16:
            line = left
        target, line = self.traffic(obs, target, line, room)
        for order in obs.get("control",{}).get("give_back",()):
            if order["seat"]==obs["seat"]:
                target = min(target,max(5.,obs["cars"][order["other"]]["v"]-6.))
        lane = c.get("pit",{})
        if lane.get("phase") and c["lane"]=="TRACK":
            d = lane["entry_distance"]
            if "merge" in lane:
                weight = 0. if lane["blocked"] else lane["merge"]
                line = lane["target_left"]*(1-weight)+line*weight
            elif (lane["requested"] or lane["mandatory"]) and not lane["denial"] and 0<d<300:
                if not lane.get("blocked"):
                    u = max(0.,min(1.,(120-d)/105))
                    line += (lane["target_left"]-line)*u**3*(10-15*u+6*u*u)
                target = min(target,sqrt((lane["speed_limit"]-.35)**2+28*obs["brake_grip"]*max(0.,d-6)))
        boost = int(target > speed + .7 and (speed < self.boost_max or c["attack_ticks"] > 0)
                    and self.flag == "GREEN" and c.get("vsc_reference") is None)
        return dict(v=target, left=line, boost=boost, pit=pit)


def main():
    for raw in sys.stdin:
        obs = json.loads(raw)
        if obs["turn"] == 0:
            driver = Vector(obs)
        a = driver.drive(obs)
        pit = [a["pit"]] if "total_laps" in obs else []
        print(a["v"], a["left"], a["boost"], *pit, flush=True)


if __name__ == "__main__":
    main()
