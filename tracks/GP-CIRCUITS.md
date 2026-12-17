# 大奖赛赛道

| 2026 FIA 赛道图 | ID | 单圈 | 三段长度（米） | 弯道 | 高差 | 调校方向 |
| --- | --- | ---: | --- | ---: | ---: | --- |
| [蒙扎](https://www.fia.com/system/files/decision-document/2026_italian_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf#page=2) | monza | 5,793 m | 1909 / 1823 / 2061 | 11 | 12.8 m | 长直道末端重刹，优先试低阻与高动力 |
| [银石](https://www.fia.com/system/files/decision-document/2026_british_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf#page=2) | silverstone | 5,891 m | 1823 / 2464 / 1604 | 18 | 11.3 m | 高速连弯，关注下压力 |
| [铃鹿](https://www.fia.com/system/files/decision-document/2026_japanese_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_battery_containment_area_and_red_zone.pdf#page=2) | suzuka | 5,807 m | 2184 / 2526 / 1097 | 18 | 40.4 m | 连续 S 弯，关注转向响应和车身平衡 |
| [斯帕](https://www.fia.com/system/files/decision-document/2026_belgian_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf#page=2) | spa | 7,004 m | 2254 / 2820 / 1930 | 19 | 102.2 m | 长距离起伏，平衡动力与下压力 |

原始中心线来自 [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits/tree/fda4a2f74728fa033c81ba8d3b628966a4a095d2/circuits)，© Tomislav Bacinger，[MIT 许可](source/LICENSE.md)。使用 it-1922、gb-1948、jp-1962、be-1925 四份 GeoJSON。高差参考 [Formula 1 高程资料](https://www.formula1.com/en/latest/article/highs-and-lows-which-f1-track-has-the-most-elevation-changes-.7I9JEcBw3R2AqXbnJ6hyvc)。

生成器沿距离平滑中心线，校准起点和圈长，斯帕 La Source 略加宽以容纳防撞墙。弯心里程、沿程坡度、路宽、维修区、地形与建筑均为近似。每弯有入弯、弯心、出弯三道检查门。铃鹿 T9 之后从下层穿过，T15 前从上层返回。调校方向仅供试车参考，各站共用同一物理模型。数据中的 laps 为现实赛历参考，比赛圈数按 FM 模式决定。

根目录运行 `node tracks/build.mjs monza silverstone suzuka spa` 可重新生成这四站的 JSON 和基础 GLB。运行 `npm run build:race` 会生成十站 UHD 离线版。可在地图查看分段，在模型模式选择机位后切到跟车。实时驾驶示例为 `python -X utf8 tracks/race.py --track suzuka --humans 1 --mode short`。

## 阿布扎比夜赛 · abudhabi

亚斯码头现行逆时针布局为 5,281 米、16 弯、58 圈，三段为 1,203 / 2,349 / 1,729 米。分段、弯序和出站方向参照 [FIA 2026 阿布扎比站图册第 2–3 页](https://www.fia.com/system/files/decision-document/2026_abu_dhabi_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf)。中心线使用上列 bacinger/f1-circuits 同版本的 ae-2009.geojson，© Tomislav Bacinger，[MIT 许可](source/LICENSE.md)。

右侧维修区出口下穿 T1，在 T2 前从左侧汇入。隧道下沉 6.4 米、净高约 4.4 米，坡度、洞口、灯位、酒店、码头和控制塔均为近似建模。高差供回放显示，行车使用沿程里程与横向偏移。沿用游戏的 80 km/h 托管速度直到交接，实际 FIA 限速结束线在下坡前。

在仓库根目录依次运行以下命令可生成单站回放。三维视图选择「出站隧道」，再切换「跟车」播放即可随车穿行。

```powershell
node tracks/build.mjs abudhabi
python -X utf8 tracks/gp_probe.py tmp/yas-demo --track abudhabi --cars 2
node circuit-hd/pack.mjs tmp/yas-demo/short Yas-Marina-UHD.html --single --uhd
```
