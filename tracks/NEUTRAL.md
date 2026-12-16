# 临场改停 · 本地 12 圈周末

新增一个可选的比赛情境。参赛者可以带着一停计划出发，看到公开 VSC 后再决定是否用两停拆短赛段。与原一停相比，提前停站释放了首段时间约束，代价是再次通过维修区。所有座位均可选择同一策略，裁判不依据停站数量发放奖励。

## 跑一场

解压复测包或在仓库根目录运行。需要 Python 3.10 以上。每条命令会独立跑一场 22 车共享排位和一场 12 圈正赛，写入新文件。单次只使用一个 Q 阶段，组内车手沿用各自调校。

```powershell
python tracks/neutral_weekend.py early.json --track suzuka --scenario early --seats 8 --policy flex
python tracks/neutral_weekend.py stay.json --track suzuka --scenario early --seats 8 --policy base
python tracks/neutral_weekend.py late.json --track suzuka --scenario rescue --seats 8 --policy rescue
```

- `--track` 为赛道 ID，`--seed` 默认为 7。可用 `--seats 3 8 12` 为几个发车位同时选择策略，其他车保持各自原计划。这里按发车位指定实验对象，不更换车手。
- `--scenario normal` 不注入额外事件，发生自然 VSC 时仍按原有赛控执行。miss、early、late、rescue 分别在领跑车完成 2.10、2.70、3.70、7.70 圈时启动中立化演练。事件持续 55 秒，随后沿用现有 10 秒结束流程。miss 只是场景名，是否赶上由实际位置决定。
- 选策略的车手只能读取当前旗语和自己距入口的位置。不会收到触发里程、持续时间或未来赛况。方向、油门、刹车仍由原 PackPilot 的驾驶逻辑控制。位于入口前 380 至 1100 米，且仍处于 VSC 正式阶段时才允许条件计划触发。此范围仅属示例决策，不限制其他参赛者。
- 输出文件中 qualifying 为共享排位，cars 按罚后成绩排列。grid 从 1 起，calls、sanctions 的 seat 从 0 起，decision 记录触发步与圈数。模拟每步 0.1 秒。程序输出实验数据，未接入正式天梯和录像格式。

|策略|正常计划|观察到窗口时|
|---|---|---|
|base|中 5 硬|保持一停|
|reverse|硬 7 中|保持一停|
|mhh|中 3 硬 7 硬|固定两停|
|single|中 5 硬|第 3 或 4 圈换硬，继续一停|
|flex|中 5 硬|第 3 或 4 圈换硬，四圈后再换硬|
|rescue|中 5 硬|已完成首停，第 8 圈可再换中胎|

## 边界与验收

本地 CompactRace 继承短通道试验的 340 米常规通道、100 km/h、112% 等效磨损。摩纳哥保留原通道及 60 km/h。两组比较中采用相同底板、发动机、抓地、车手、通道、换胎服务时间和积分。没有加速新胎、削弱一停或者为两停增加分数。

人工场景用于测试临场选择，不代表自然 VSC 的频次，也不应把给定触发时间当成可供车手预知的信息。单车试验采用统一调校，整场对照保留原发车表与调校。首轮车阵比较固定 P8，另外 21 辆车仍按原计划比赛。对手可能因为车流反应改变动作。若计时优势不到 1 秒、名次下降或涉及处罚、接触、胎尽，都不能用来宣称胜出。单车有利但车阵失利时也不能据此上线。

## 重建结果

先读 [临场改停结果](NEUTRAL-RESULTS.md) 和 [无注入事件的非杆位对照](SEAT-RESULTS.md)。复测包内已有 results 数据，执行最后一条命令即可重建。若全量重跑，使用新目录并将下列 results 改成该目录。若已有 reg-q.jsonl，不必重做 Q。

```powershell
python tracks/regulation_lab.py q results/reg-q.jsonl
python tracks/neutral_lab.py results/neutral-solo.jsonl
python tracks/neutral_lab.py results/neutral-field.jsonl --grid results/reg-q.jsonl
python tracks/neutral_lab.py results/neutral-reverse.jsonl --grid results/reg-q.jsonl --reverse
python tracks/neutral_lab.py results/neutral-late.jsonl --grid results/reg-q.jsonl --late-stop
python tracks/neutral_report.py results compare.md
```
