# AI 车手指令 · direct-1

[Grip-20](GRIP20.md) 延续 Grip-19 的 AI 控制协议，车手负责方向、踏板、能量释放和轮胎选择。轮端遥测、赛程及雨胎库存见[选手协议](PROTOCOL.md#grip-20-比赛引擎)。

各阶段按 [budget.py](arena/budget.py) 单独计时。以下命令在上海运行共享排位和 12 圈正赛。

```powershell
python -X utf8 tracks/race.py --shared --mode short --track shanghai --car tracks/designs/astra.json --car tracks/designs/astra.json tracks/drivers/free.py tracks/drivers/feedback.py
```

- Q 每步输出 `D pedal steer boost pit intent`，正赛或练习输出 `D pedal steer boost pit`。踏板从 −1（全刹）至 1（全油），0 滑行。前轮角以弧度为单位，正值左转，范围 ±0.55。执行器保留转向速率和响应延迟，车辆仍受轮胎、负荷、碰撞和传动限制。增压为 0 或 1，轮胎代码 0–4。天气正赛另接受 5 半雨胎和 6 全雨胎。库存和用胎条件见 [Grip-19 固定天气](PROTOCOL.md#直接驾驶天梯天气-surface-2)与 [Grip-20 动态天气](PROTOCOL.md#动态雨战-surface-3)。排位意图 0 等待或冷却，1 出场或开飞驰圈，2 放弃。Q 只有一个阶段，每车两次飞驰。完整 GP 按人数分段。
- 首帧 `layout` 每行只含曲率和赛道半宽。每步有几何预览、车阵、横向速度、车头相对道路方向、横摆率、轮载、滑移、温度、磨损、旗语和维修区边界。无建议弯速、跟车速度、制动能力、轮胎抓地系数或进出站目标线。Bot 决定入弯、制动、出站并线。赛道上无目标速度和目标横移控制，缺动作时回零舵和滑行。
- 维修区保留限速线和安全接管。收旗后的车辆自动靠边。变速箱、能量限制及 VSC 参照速度由裁判处理。慢驶审查结合实际车速、持续时间与豁免条件，踏板请求不超过 0.25 时计为低动力请求。
- `race.py` 和 `ladder.py` 默认采用 Grip-20。复现 Grip-19 比赛时指定 `--physics grip-19`。旧目标速度和横移协议使用 `--legacy-guided`，旧共享引导榜使用 `--legacy-shared`。裁判按指定协议解析指令，录像按文件头中的版本复算。
- 示例车手为 `free.py` 和 `feedback.py`。登记 `feedback.py` 时，车手快照一并保存同目录的 `free.py`。车手可使用公开赛道数据，所有决策须在车手进程内完成。
