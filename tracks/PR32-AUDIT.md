# PR #32 处罚统计复核

复核对象为 [PR #32](https://github.com/Alpaca233114514/AIF1/pull/32) 的 `2bc2ae2`，基线 `cb1dd68`。从 PR 的 Git 归档独立运行 test_regulation_lab 和 test_pit_control，28 项通过。未合并 PR。下表是用该版本重新读取原 16 份记录得到的结果。基线分支中 [历史报告](REGULATION-RESULTS.md) 的旧「受罚车次」只反映终点剩余罚时，使用时以本表为准。

|八站主对照|受罚车次|终点加时车次|旧版漏记|
|---|---:|---:|---:|
|原规则|14|10|4|
|上轮|15|5|10|
|短通道|23|12|11|
|短通道换策|29|13|16|
|短通道低磨损|29|18|11|
|短通道轮换调校|19|13|6|
|合计|129|71|58|

每场按发车格去重，终点加时属于受罚车次的子集。站内已执行的处罚已包含在圈时中，不再追加。独立按罚单的零起始座位与发车格对齐，用罚后时间减去逐圈用时合计判定终点是否追加。主对照 1,056 辆次、杆位换策 264 辆次和单车正赛 416 辆次，共 1,736 辆次与 PR 统计一致。该批记录中没有非零 finish_adjustment_s 的真实样例。

修复范围限于报告统计。未改变模拟、积分、赛制或调校。此前的同格换策用时仍然适用。下一步对照见 [四档底板负荷扫描](FLOOR-RESULTS.md)。

在拥有原始 reg-*.jsonl 的目录上使用 PR 版本的 regulation_report.py 重建旧实验。四档扫描独立运行，输出文件名必须尚未使用。

```powershell
python -X utf8 tracks/floor_probe.py floor-grid.jsonl --workers 6
python -X utf8 tracks/floor_summary.py floor-grid.jsonl floor-summary.md
```
