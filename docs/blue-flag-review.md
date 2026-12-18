# 蓝旗持续提示后，裁判未单独审查被套圈车是否让行

后续处理见[蓝旗让行审查](../tracks/PROTOCOL.md#蓝旗让行审查)和[回归测试](../tracks/test_blue_flags.py)。以下保留原始报告。新规则分别审查安全让行机会和接触责任，单凭连续 103 步蓝旗无法确定前车应受罚。

Grip-19，基于 `98daa43`。被套圈车可以持续收到蓝旗，保持原有驾驶策略，直到快车追上。双方一旦接触，裁判会审查追尾、急刹或切线，但没有单独审查前车此前是否有安全让行机会。快车为避免接触而一直跟车时，也没有相应的阻挡记录。

## 阿布扎比 T6 入弯

本地 22 车干地短赛，按原始动作逐步复算。座位号从 0 开始。

- 第 7971 至 8073 步，前车（座位 12，第 8 圈）连续 103 步收到 `blue_for = 0`，共 10.3 秒。后车（座位 0）在第 9 圈。两车均在绿旗主赛道，前车有 83 步位于模拟器标记的直道。
- 第 8074 步（13:27.4），接触位置为单圈 2579.16 米，位于 T6 入口和弯心之间。后车快 11.86 m/s，裁判判后车 `rear_end` 加罚 10 秒。
- 接触前一刻，前车前方约 16 米还有其他车，后车也在向前车线路靠拢。需要分别判断此前能否安全让行、这次接触由谁负责。蓝旗本身不足以免除追尾责任。

## 规则位置

- [协议中的蓝旗](../tracks/PROTOCOL.md#碰撞与旗语)要求车手择机让行。[SportingControl.review](../tracks/sporting.py#L490-L502) 每步重算 `blue_for`。后车一旦减速到与前车等速，即使仍紧跟，针对它的蓝旗也会消失。
- [PackPilot.traffic](../tracks/traffic_lab.py#L57-L82) 处理并排间距和跟车，没有依据蓝旗让行的分支。[持续慢驶检查](../tracks/slow_driving.py#L34-L75) 针对异常低速，覆盖不到正常车速下的套圈阻挡。
- [DuelReview.longitudinal](../tracks/duels.py#L89-L102) 判定接触类型，[SportingControl.contact](../tracks/sporting.py#L94-L127) 执行追尾处罚。两处均不追溯此前的蓝旗和让行机会。

## 双车复现

在 `tracks/` 下用 Python 运行。两车起始间距均为 60 米，第三组前车收到蓝旗后才改变横向目标。

```python
from grand_prix import GrandPrix

for laps, offset in [(0, 0), (1, 0), (1, 3)]:
    g = GrandPrix(2, 0, track="monza", mode="short")
    front, back = g.cars
    front.update(s=100., v=40., left=0.)
    back.update(s=40. + laps * g.length, v=50., left=0., completed=laps, lap=1 + laps)
    blue = 0
    for _ in range(85):
        blue += front["blue_for"] == 1
        g.step({0: dict(v=40., left=offset if blue else 0.), 1: dict(v=50., left=0.)})
        if g.control.penalties:
            break
    print(laps, offset, blue, g.turn, g.control.penalties)
```

| 场景 | 前车收到蓝旗的步数 | 结果 |
| --- | ---: | --- |
| 同圈，前车保持线路 | 0 | 第 55 步后车追尾，加罚 10 秒 |
| 套圈，前车保持线路 | 54 | 第 55 步后车追尾，加罚 10 秒 |
| 套圈，前车让出线路 | 59 | 后车通过，至第 85 步双方均无处罚 |

待明确的是，被套圈车在有安全机会时持续不让行，是否应独立触发审查。应区分同圈防守、受前方车流限制和能安全让行却持续阻挡的情形。
