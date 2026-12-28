"""复现试玩测试报告里的三项：接触后越墙、低速行驶、极低电量减阻。

在仓库内运行 python3 docs/gameplay-qa/check.py，需要 C++17 编译器。
只调用本机引擎，不联网，不写文件。
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

TRACKS = Path(__file__).resolve().parents[2]/"tracks"
sys.path.insert(0, str(TRACKS))
from constructor import normalize
from game import IDS
from grip20.weather import WeatherRace
from race_control import running


def race(n, track):
    nova = normalize(json.loads((TRACKS/"designs/nova19.json").read_text(encoding="utf-8")))
    return WeatherRace(n, IDS.index(track), [nova]*n, track=track, mode="short", weather="dry", weather_seed=0)


def drive(g, *lines):
    return g.step({i: g.decode(i, line) for i, line in enumerate(lines) if running(g.cars[i])})


def beyond(g, s, left):
    """车心超出实体墙的距离。walls 存的是墙内 1 m 处。"""
    table = g.walls if left > 0 else g.right_walls
    j = int(s//g.ds)
    a, b = table[j%len(table)], table[(j+1)%len(table)]
    return abs(left)-(a+(b-a)*(s/g.ds-j)+1.)


def wall():
    """两辆车从迈阿密发车格起步，按固定输入行驶，第 85 步左右接触。"""
    g = race(2, "miami")
    low = height = g.engine.grid.machines[1].height
    top = far = jump = 0.
    outside = []
    for t in range(150):
        tyre = 0 if t else 2
        if t < 71:
            lines = f"D {1 if t<61 else -.85} 0 0 {tyre}", f"D {int(t>=11)} 0 0 {tyre}"
        elif t < 84:
            a, b = (-.2663,.0609) if t < 74 else (-.131,-.476)
            lines = f"D -0.68 {a} 0 0", f"D 0.668 {b} 0 0"
        else:
            lines = "D 0 0 0 0", "D 0 0 0 0"
        passed = g.cars[1]["passed"]
        drive(g, *lines)
        path = g.engine.grid.outputs[1].path3d
        for p, q in zip(path, path[1:]):
            far = max(far, beyond(g, q.s, q.left))
            jump = max(jump, abs(q.left-p.left))
        if g.cars[1]["passed"] > passed and beyond(g, g.cars[1]["s"], g.cars[1]["left"]) > 0:
            outside.append(g.turn)
    return (f"后车最远在墙外 {far:.2f} m，25 ms 内最大横移 {jump:.2f} m，"
            f"墙外通过检查点的步数 {outside or '无'}")


def pace(burst):
    """单车平均约 5.2 m/s。稳定小油门与每三步踩一次大油门对照。"""
    g = race(1, "monza")
    c, speeds, warned = g.cars[0], [], None
    while running(c) and g.turn < 660:
        t = g.turn
        if c["v"] < 4.9 and t < 25:
            pedal = .5
        elif burst and t%3 == 0:
            pedal = .27
        else:
            pedal = max(-.08, min(.15, ((5. if burst else 5.34)-c["v"])*.11))
        drive(g, f"D {pedal} 0 0 {0 if t else 2}")
        speeds.append(c["v"])
        if warned is None and c["flag"] == "BLACK_WHITE":
            warned = g.turn
    mean = sum(speeds[50:349])/299
    end = f"第 {g.turn} 步黑旗" if c["flag"] == "BLACK" else f"到第 {g.turn} 步仍在比赛"
    return f"{'间歇大油门' if burst else '稳定小油门'}：平均 {mean:.2f} m/s，警告 {warned or '无'}，{end}"


def battery(mode):
    """巴塞罗那直道，80 m/s、0.1 kJ 起步。电量近乎为零时继续请求放电，或停止请求。"""
    g = race(1, "barcelona")
    g.turn = 11000
    g.fit(0, 2)
    c, s = g.cars[0], 12*g.length-210.
    local = s%g.length
    c.update(s=s, v=80., left=2.5, completed=11, lap=12, energy_kj=.1, lap_start=1010., used=["MEDIUM","HARD"],
             gear=1+sum(80.>=v for v in g.engine.grid.rules.shift_speed[:7]),
             passed=sum(p["s"]<=local for p in g.checkpoints), splits=[1040.,1070.])
    g.ers.eligible[0] = True
    left = None
    while c["finish"] is None and running(c):
        request = 3 if mode == "keep" or c["energy_kj"] >= .001 else 0
        drive(g, f"E .98 0 {request} 0")
        left = c["energy_kj"] if c["finish"] is None else left
    return c["finish"], left


def main():
    with ProcessPoolExecutor(5) as pool:
        a = pool.submit(wall)
        slow = [pool.submit(pace, b) for b in (False, True)]
        keep, cut = (pool.submit(battery, m) for m in ("keep", "cut"))
        print("接触后越墙  ", a.result())
        for row in slow:
            print("低速行驶    ", row.result())
        (t1, e1), (t2, _) = keep.result(), cut.result()
        print(f"极低电量减阻 冲线前剩余 {e1:.1e} kJ 仍请求放电，比停止请求早 {(t2-t1)*1000:.1f} ms 到终点")


if __name__ == "__main__":
    main()
