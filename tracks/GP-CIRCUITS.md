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


## 巴林和纽博格林北环

| 分站 | ID | 单圈 | 短赛 | 分段参考（米） | 维修区 |
| --- | --- | ---: | ---: | --- | --- |
| 巴林国际赛车场 · 萨基尔 | bahrain | 5,412 m | 12 圈 | 1580 / 2340 / 1492 | 右侧 80 km/h |
| 纽博格林北环 · T13 | nordschleife | 20,832 m | 4 圈 | 5910 / 6140 / 8782 | 右侧 60 km/h |

巴林按 [BIC 的 15 弯大奖赛布局](https://www.bahraingp.com/blog/events/bahrain-gp-history/) 和 [FIA 巴林赛道图](https://www.fia.com/system/files/decision-document/2025_bahrain_grand_prix_-_event_notes_-_circuit_map_v4.pdf#page=2) 校准。S1 在 T5，S2 在 T13 前约 48 米。T1、T8 和 T10 段局部平滑，留足护栏空间。中心线 [bh-2002.geojson](source/bh-2002.geojson) 来自 [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits/blob/fda4a2f74728fa033c81ba8d3b628966a4a095d2/circuits/bh-2002.geojson)，© Tomislav Bacinger，[MIT 许可](source/LICENSE.md)。

北环采用[官方完整计时圈](https://nuerburgring.de/info/nuerburgring/records?locale=en)，由 T13 顺时针，经 Flugplatz、Fuchsröhre、Breidscheid、Karussell、Brünnchen、Döttinger Höhe 和 Hohenrain 回到 T13。仅使用北环，未接入 GP 赛道。按[场地方的 73 弯统计](https://nuerburgring.de/driving/touristdrives?locale=en)选取代表性弯心，每处三道检查门。维修区参考 [T13 入口与汇入位置](https://nuerburgring.de/news/pitstop-area-bei-den-touristenfahren-tanken-und-pause-machen-direkt-an-der-nordschleife?locale=en)。计时分段、过门位置、宽度、限速、维修位和高程为游戏近似。部分狭窄段加宽到 10 米，未模拟倾斜弯的横坡。单圈落差 300.07 米。最低点位于 Breidscheid（约 7.98 公里），最高点在 Hohe Acht（约 13.13 公里）。Fuchsröhre 约 4.44 公里处下坡约 11.1%，Karussell 之后约 12.63 公里处上坡约 16.6%。参照[保时捷赛道介绍](https://newsroom.porsche.com/en_US/company/porsche-klassik-nuerburgring-nordschleife-stories-19900.html)和[赛道纵断面资料第 13 页](https://www.tuningakademie.de/wp-content/uploads/2015/01/Tuning_Akademie_Suspension_Setup_Nuerburgring_PMW_2012_v2.pdf#page=13)对地形栅格的谷底、坡顶和陡坡位置做了校正。坡度按竖直高度变化除以水平距离计算。Grip-20 通过路面法向和重力分量计算负荷与纵向加速度。

北环[原始中心线](source/de-nordschleife.geojson)和[派生赛道数据](nordschleife.json)使用 © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) 的数据，按 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。2026-12-31 UTC 通过 Overpass 取得 highway=raceway 路段，以 T13 为起点按共享节点拼接闭环，排除停车区、其他赛道和连接道。高程参考 [Mapzen Terrain Tiles](https://github.com/tilezen/joerd/blob/master/docs/attribution.md) 的 Terrarium 12 级地形，含 SRTM 等来源。沿中心线平滑并周期插值，不能用于实车导航。

运行 `node tracks/build.mjs bahrain nordschleife` 生成两条赛道和基础模型。短赛圈数读取 `total_laps`，排位与正赛规则见[选手协议](PROTOCOL.md#巴林和纽博格林北环)。北环可以一套胎跑完全程，正常预约换胎、维修和强制服罚均保留。两站共用 Grip-20 计时与物理。
