# AIF1 离线赛段诊断

在仓库根目录运行。使用 Python 标准库。输入沿用原 Demo 的 JSON 汇总，每个 races 项包含 id、track。回放放在汇总旁的 replays/<id>.json.gz，赛道使用仓库 tracks/<track>.json。下面均为命令示例。

```sh
python tracks/analysis_demo.py summary.json report.html --team MyBot
python tracks/analysis_demo.py summary.json delta.html --team MyBot --version 12 --baseline-version 11
python tracks/analysis_demo.py new/summary.json delta.json --team MyBot --version 12 --baseline old/summary.json --baseline-version 11
python -m unittest discover -s tracks -p test_analysis_demo.py
```

- --team 必填，精确匹配 replay.names 唯一座位。成绩按该座位读取。不借用汇总所有者的名次、评分或车衣。问号表示该字段未知。HTML 可离线打开，不需要车库资源。输出文件名以 .json 结尾时导出同一份结构化数据。
- 优先核对成绩车的 version 与 header.versions（按座位列表或按车名映射）。仅在汇总行或文档的 team 明确对应时采纳其 version。存在冲突会跳过。无版本记录可做单场分析，不自动纳入版本比较。
- 已独立确认两份旧汇总各自只含一个版本时，可在第三条命令后加 --assume-version 12 --assume-baseline-version 11。它们只补缺，报告会披露假设。同一文件禁止用两个不同假设。不同场次须有不同 id。
- 无基准版本时，每场比较当场可解析的最快对手。指定基准版本后，按赛道、长度、天气、物理版本、规则和比赛圈数匹配，选基准组最快有效非起步圈，显示来源 id。未知天气不跨版本配对。其余分组字段同为缺失时标记疑似。只看最快圈会偏向样本量较大的一方，应结合矩阵反复落后的区段验证。不同对手的相对差值不能直接当作版本提升。
- 沿用 meow.view 累计距离和 m/s 速度，按 dt × every 插值。无 view 时可读原始 frames 的 turn、cars[].s 和 v。排除起步圈和残圈，若有官方 best_lap，要求差距不超过 0.15 秒。每圈 201 个采样点，每 10 个区间一段。正差表示目标更慢。样本损坏、无对手或无配对会给出提示，无可比场次时退出报错。
- 差距达到 0.025 秒且两边没有检测到干扰时标记“可确认用时落后”。若任一方前后 40 米内有车（按环形距离，含套圈）、有进站或非绿旗、配方不同、平均胎龄差超过一圈，或原始遥测不足等，则标记“疑似丢时”。间隔超过 0.51 秒或段内无原始帧视为遥测不足。只有压缩轨迹仍能看差距，无法排除胎况影响。阈值是启发式筛查，不能排除燃油、能量、节胎、采样误差等影响。
- 在矩阵点击反复落后的格子，沿速度曲线查入弯、弯心和出弯速度。优先复测两边干扰较少的赛段，再用相同条件复跑。JSON 中 races[].sectors 依次给出 20 段的 gap（秒）、label、flags，mine/ref.context 分别保留两侧证据。

测试只使用临时生成的合成回放，不代表真实车手成绩。
