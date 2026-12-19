# 直接驾驶 · direct-1

单文件 C++17 车手、配套设计和干湿地换位对照见 [Nova N19](NOVA19.md)。

本地合测版默认以方向和踏板控制 AI。车辆零件、造车成本和赛道不变。沿用 Grip-17、#31 的复算及 #30 本地试验开关。2026-12-16 复核 [Arena 首页](https://arena.meowllm.top/rank/)所指的 [agents.md](https://arena.meowllm.top/rank/agents.md)，对应回旋镖。以下是 AIF1 本地扩展，各阶段仍按 [budget.py](arena/budget.py) 各自计时。

```powershell
python -X utf8 tracks/race.py --shared --mode short --track shanghai --aero-trial --car tracks/designs/astra.json --car tracks/designs/astra.json tracks/drivers/free.py tracks/drivers/feedback.py
```

- Q 每步输出 `D pedal steer boost pit intent`，正赛或练习输出 `D pedal steer boost pit`。踏板从 −1（全刹）至 1（全油），0 滑行。前轮角以弧度为单位，正值左转，范围 ±0.55。执行器保留转向速率和响应延迟，车辆仍受轮胎、负荷、碰撞和传动限制。增压为 0 或 1，轮胎代码 0–4。[天气天梯正赛](PROTOCOL.md#直接驾驶天梯天气-surface-2)另接受 5 半雨胎和 6 全雨胎，各两套。排位意图 0 等待或冷却，1 出场或开飞驰圈，2 放弃。Q 只有一个阶段，每车两次飞驰。完整 GP 按人数分段。
- 首帧 `layout` 每行只含曲率和赛道半宽。每步有几何预览、车阵、横向速度、车头相对道路方向、横摆率、轮载、滑移、温度、磨损、旗语和维修区边界。无建议弯速、跟车速度、制动能力、轮胎抓地系数或进出站目标线。Bot 决定入弯、制动、出站并线。赛道上无目标速度和目标横移控制，缺动作时回零舵和滑行。
- 维修区保留限速线和安全接管。收旗后幽灵车自动靠边。变速箱、能量限制和 VSC 参照仍属原有车辆或赛事机制。慢驶审查沿用 #31 的实际速度、持续时间和豁免，直接模式以踏板不超过 0.25 作为低请求判据。该映射是待校准的本地试验。
- `race.py` 的非真人非直播模式及 `ladder.py` 命令行默认使用直接驾驶。原有单圈排位账本在 `--legacy-guided` 下访问，旧共享排位账本可用 `--legacy-shared` 查询或审计。旧车手需明确使用 `race.py --legacy-guided`。不自动按输出回退。直接驾驶版报名与排行独立，需使用新版车手。直播、人类控制、旧版造车搜索、rank_local、league 和 Arena 部署未切换。旧回放仍按各自版本复算。
- 天梯示例车手可用 `free.py` 和 `feedback.py`。后者的报名快照还收录同目录的 free.py。赛道地图可以公开使用，决策仅在车手进程内计算。此次批量研究在进程内运行，真实协议独立做子进程和回放验证。
