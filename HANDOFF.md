# AIF1 赛制实验交接

最新见 [持续雨战用胎、调校锁定及逐圈回收](tracks/SPORT-FORMAT.md)。雨战双配方豁免覆盖 TREAD.md 的历史条件。保留独立的共享放电与逐圈回收实验榜。

最新为 [单次 Q 和 12 圈正赛共享放电额度](tracks/ENERGY.md)，从 codex/wet-tread 的 02fcf78 继续。使用 --energy 进入独立本地天梯，也支持本地 race.py --shared --mode short --energy。排位余额按发车表重排，不能按原席位直接传递。比赛数据按 grid 匹配。

最新实验见 [满湿排水对照](tracks/TREAD.md)。以天气分支 faa995e 为基线，独立分支 codex/wet-tread。保持整场满湿，未采用旧阵雨实验。仅通过本地 --tread 开启。

2026-12-16 · 分支 `codex/review-30-31` · 赛制实验基线 `4d16992`

**接手先读 [分站结果](tracks/REGULATION-RESULTS.md) 和 [复测方法](tracks/REGULATION-LAB.md)。** 当前任务是用固定车手检验排位和正赛的选择空间。天梯保持一次共享 Q 和 12 圈正赛。车手只负责测试，造车系统与性能优化由其他人负责。尚未选出适合上线的赛制。

## 多人近似最优解

最新结果见 [22 车对照与复跑](tracks/MULTI.md)。直接驾驶短赛同毫秒改比次快有效圈，再同按抽签。旧回放照旧，旧直接驾驶天梯加 `--legacy-timing` 只读，报名与大奖赛保留。不要将全场超车翻倍当作前排竞争改善。限定低阻的实验已否决，正赛规则未改。前两车同策略与仅第二格改用硬中表现不同，比较时按发车格匹配，结果数组已按完赛顺序排序。

## 固定策略复查

[实验与判断](tracks/DOMINANCE.md) · [逐站数据](tracks/DOMINANCE-RESULTS.md)。496 场对照与 48 场复测发现，能量指令和翼角在不同条件下重复占优。先复核剩余电量能否换来赛道位置，再用混合翼角测同站排位与正赛的取舍。共享 Q 的时机收益随对手出库节奏变化。本轮未改正式规则。

## 临场改停实验

见 [本地玩法与命令](tracks/NEUTRAL.md) 和 [逐站对照](tracks/NEUTRAL-RESULTS.md)。新增可选 VSC 情境，常规赛不注入。第 8 圈对照中，两车都先在第 5 圈正常换硬。全场前七圈逐车一致。P8 再进站的最后三圈八站都更快，中位数快 2.52 秒，但零站提升名次。铃鹿总时间快 0.48 秒也有接触。不要把末段速度差或单车净空成绩用作车阵胜率。

## 非杆位与两停选择权

先看 [机会检验](tracks/SEAT-PROBE.md) 和 [同格结果](tracks/SEAT-RESULTS.md)。实际优势是早停后仍能再换胎，尚未证实它能战胜延长首段的一停。注意站内服罚、接触、胎尽以及只比较末圈的假阳性。

## 后续复核

见 [PR #32 处罚复核](tracks/PR32-AUDIT.md) 和 [底板中间档对照](tracks/FLOOR-RESULTS.md)。原六组受罚车次从 71 更正为 129，旧数值对应终点加时。固定车手四档比较中，115% 排位最快 22/31（含并列），一停 30/32，两停 32/32。蒙扎前后翼 10°/15° 与 18°/26° 时，110% 的一停分别快 0.809 秒和 0.293 秒。

## 结论和反例

- **底板上限值得优先处理。** 固定前后翼角和其他参数，比较 100% 与 115% 底板负荷。两边有有效圈的单车 Q 中，115% 在 30/31 组更快。短通道单车正赛中，一停与两停各 32/32 组更快，剔除涉及罚时或轮胎寿命归零的组后仍为 30/30 和 29/29。上海最低翼角的 100% 组没有有效排位圈。这些结果只覆盖 Astra 和已测离散值，不能推断整个参数空间的最优解。
- **两停获胜不足以证明策略有效。** 原规则、上轮候选、340 米短通道、短通道低磨损版在同一张发车表的八站两停胜场分别为 0、0、2、3。后两组的五个两停冠军均从杆位出发。巴塞罗那、铃鹿、斯帕分别在两档规则下固定另 21 辆车的计划，只让杆位车改跑中硬或硬中。六组中较快的一停都比原两停快 0.98–7.18 秒。斯帕低磨损组的两套一停都受罚。
- **保留负面结果。** 340 米短通道增加了接触和部分处罚，同时改变了入站点、维修位和合流位置。高负荷配 68 N/mm 弹簧仍在两停 32/32 组更快。不要据此强制搭配或直接改正式赛制。

## 复现入口

从仓库根目录运行。验证环境为 Windows PowerShell 和 Python 3.13。先做下列检查，无需车库素材、Go 可执行文件或线上服务。

```powershell
git branch --show-current
Push-Location tracks
try {
    python -X utf8 -m unittest test_regulation_lab test_traffic_lab test_short_lab test_strategy_diagnosis
    $sample = Join-Path $env:TEMP ("aif1-q-" + [guid]::NewGuid() + ".jsonl")
    python -X utf8 regulation_lab.py qsolo $sample --workers 4
    (Get-Content -LiteralPath $sample).Count
} finally {
    Pop-Location
}
```

期望 18 项测试通过，单车排位输出 40 条记录。并行任务的输出顺序不固定，按赛道和调校配对比较。交接时已在仅含 Git 跟踪源码和赛道数据的副本上完成这两步，40 条成绩与原记录逐条一致。

完整重跑使用 [REGULATION-LAB.md 的复测命令](tracks/REGULATION-LAB.md#复测)，从创建 `trial` 目录开始。最后用 `python tracks/regulation_report.py trial trial.md` 重建报告。输出文件只允许新建，重复运行请用新的空目录。分支包含报告、调校值、生成脚本和测试。本机 `tracks/runs/`、原始 JSONL、压缩包、回放和构建产物不随分支发布。旧实验文档里的 `results` 指各自复测包解压后的数据目录。

## 代码地图

| 范围 | 入口 | 注意事项 |
|---|---|---|
| 合测基线 | [WEEKEND-TRIAL](tracks/WEEKEND-TRIAL.md) · [WEEKEND](tracks/WEEKEND.md) | 本分支整合 #30 的 `68e540b`、#31 的 `2ccbfaf` 和周末赛制 `57058ff`，不代表两条 PR 当前最新状态。 |
| 自主驾驶 | [DIRECT](tracks/DIRECT.md) · [direct.py](tracks/direct.py) | 本地 AI 命令行支持直接控制。本次使用 `direct-1`、Grip-17 和 `wing-inlet-1`。线上 Arena、直播、人类驾驶的状态另行核实。 |
| 车阵测试 | [traffic_lab.py](tracks/traffic_lab.py) · [TRAFFIC-LAB](tracks/TRAFFIC-LAB.md) | 最新赛制比较固定 `PackPilot`，保留五类驾驶风格和原节奏。早期的动态进站与旧车手实验另见 [SHORT-LAB](tracks/SHORT-LAB.md) 和 [PIT-PASS](tracks/PIT-PASS.md)。 |
| 赛制与调校 | [regulation_lab.py](tracks/regulation_lab.py) · [short_lab.py](tracks/short_lab.py) | `SETUPS`、`WING_GRID`、`SUPPORT` 和 `RULES` 为试验输入。仅使用现有免费调校项。排位保持原布局，正赛通过 `CompactRace` 选择试验通道。 |
| 验证 | [regulation_report.py](tracks/regulation_report.py) · [test_regulation_lab.py](tracks/test_regulation_lab.py) | 核对发车表、调校、计划、圈速和积分。批量测试运行在进程内，未验证线上时限。试验通道未接入正式回放版本。 |

## 下一轮建议

1. 与造车负责人对齐底板负荷、阻力、轮胎工作量的候选数据。保持 Bot 与硬件不变，补测 100% 和 115% 之间的档位及其他车型。同翼角比较 Q、一停、两停，并列出无有效圈、胎尽和受罚样本。
2. 让赛制方案先通过同发车位单车换策。把第二停前后的时间差、剩余圈数和追回速度拆开记录。优先补测非杆位车，保留其他 21 辆车的计划。不同轮胎计划改变车流，重复使用同一张表的实验不能当成独立样本。
3. 有稳定优势环境后再跑跨站调校轮换和新的共享排位。若准备接入正式模式，同步核查布局、回放复算、版本与缓存、天梯审计和协议。按 [AGENTS.md](AGENTS.md) 的项目约定先核对官方规则，走独立 PR 和 CI。
