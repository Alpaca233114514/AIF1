# Formula Meow（FM） 造车 CLI · constructor-2

完成 build 后，用 [天梯命令](tracks/LADDER.md) 登记车手、匹配和办积分赛。四条首发赛道是 [可扩充目录](tracks/circuits.json) 的初始内容。进入第一站时固定当前车队的赛历。

Windows x64 用户解压完整工具包后，在包含 `tracks` 的目录执行命令。需将 Python 3.10+ 加入 PATH，造车工具仅使用 Python 标准库。参加 [Grip-20 比赛](tracks/GRIP20.md)还需安装支持 C++17 的 g++ 或 clang++。从源码构建 CLI 可执行 `go build -o aif1.exe ./cmd/aif1`。CLI 负责组装候选、搜索、排序和输出 JSON，Python 裁判负责性能计算、试车与记账。

## 从一辆车开始

以下 PowerShell 命令假定使用新车队。每条成功命令输出单个 UTF-8 JSON，帮助除外。错误写入 stderr 并返回非零退出码。请先检查退出码再读取下一步输入。

```powershell
./aif1.exe schema
./aif1.exe status --team nova
./aif1.exe preview --team nova --preset astra --set car_name=Nova-01 --set rear_wing.angle=26
./aif1.exe edit --preset astra --set car_name=Nova-01 --set rear_wing.angle=26 | ./aif1.exe build --team nova --in -
./aif1.exe search --team nova --track all --grid front_wing.angle=16,22 --grid rear_wing.angle=22,28 --dry-run
./aif1.exe search --team nova --track all --grid front_wing.angle=16,22 --grid rear_wing.angle=22,28
./aif1.exe advance --team nova
./aif1.exe search --team nova --grid rear_wing.angle=20,24,28 --grid reserve=0,800 --weekend --rank race
./aif1.exe test --team nova --set rear_wing.angle=24 --weekend --reserve 400
./aif1.exe tune --team nova --set rear_wing.angle=24
./aif1.exe advance --team nova
python -X utf8 tracks/race.py --track shanghai --team nova tracks/drivers/free.py
```

第一次 advance 从季前进入上海。第二次封存上海，再进入摩纳哥。每次封存使用最后一次成功登记的设计。上例中的 24° 只演示操作，AI 应根据成绩和策略自行决定。用自己的车队名分开计账。不指定 `--team` 时使用本地默认账本。

## 命令契约

| 命令 | 输入和结果 | 资源变化 |
|---|---|---|
| schema | 20 个字段的上下限、步长、单位和免费调校标志 setup，另有赛道顺序和性能卡指标顺序 | 无 |
| status | revision、phase、budget、tests、upgrades、registered、locked、last | 无 |
| edit | 输出可提交的纯设计 JSON。适合管道或保存到新文件 | 无 |
| preview | design、card、quote 与当前 state。quote.price 是按当前登记设计计算的费用 | 无 |
| test | result 返回单圈罚后秒数 finish、原始累计分段 splits、极速 km/h、最高温度 °C、降功率秒数、失控与漏门次数、终态 carry | 单圈 1 次，--weekend 两圈 2 次 |
| search | 按 --grid 的笛卡尔积试跑。candidates 从快到慢，含完整设计、报价、留电量、各站 laps 和 mean_s。未完赛排末位 | 组合数 × 站数 × 圈数，整批成功才扣 |
| build | 先制造，后续按变更的结构部件整件计价。charge 为本次费用，quote 是再次提交该设计的费用 | 首次扣制造费，后续结构变更另扣 1 次升级 |
| tune | 只接受已制造赛车的免费调校，改动结构会失败 | 0 |
| advance | 进入下个阶段，分站结束后将赛车写入 locked。最后一站结束即封赛 | 未用测试不结转，封存后不能回退 |

- 设计来源可选 `--in 文件`、`--in -` 或 `--preset astra|swift|apex`。省略时用已登记赛车，没有则用 Astra。通过重复的 `--set 部件.字段=数值` 直接改车。车名用 `--set car_name=名字`。AI 不能直接设置极速、抓地、质量和圈速。参考 [完整样例](tracks/designs/astra.json)。只给翼展、翼角、通道深度、刚度、离地间隙、峰值功率和进气面积的九参数方案也可读入，其余字段取默认值。
- `--grid rear_wing.angle=18,24,30` 可以与其他维度组合。单批至多 100 个组合。`--dry-run` 免费检查设计并返回所需次数和余额。`--track all` 只用于季前搜索。默认赛道为当前分站，季前默认为上海。所有排名都在本批候选中比较，跨站取等权平均秒数。
- `--weekend` 使用同一份设计跑两圈，第一圈的电量、胎耗和温度直接进入第二圈。`--rank qualifying` 比第一圈，`--rank race` 比第二圈，`--rank total` 比合计。试车均为单车静止起步，统一试车手沿中心线行驶，没有发车位和尾流。真实多车结果要用下面的 race.py 验证。
- `--reserve 400` 或 `--grid reserve=0,400,800` 指试车手在第一圈为下一圈至少留下多少 kJ。它属于驾驶策略，不随设计登记。正式比赛由车手按观测决定是否增压。
- `search --best` 只输出首名设计，可管道交给 `tune --in -`。这样会登记，单独 search 不改登记。若要核对留电量、报价和候选差距，请看完整输出。可传 `--revision N` 拒绝基于过期账本的提交。
- 每车队一个本地账本，默认保存在 `tracks/runs/constructors.sqlite3`。可用 `--db 文件` 做独立实验，网页启动时也支持 `python -X utf8 tracks/studio.py --db 文件`。`race.py` 和 `league.py` 的 `--team` 同样支持 `--db 文件`，省略时使用默认账本。额度只约束同一账本的操作，公开源码、本地文件和自由练习无法防止场外搜索。正式竞赛应由组织方保管账本和裁判。

## 造车约束和物理模型

每队一亿虚拟资金、季前 100 次测试、按[赛道目录](tracks/circuits.json)的顺序每站 20 次、3 次重大升级。结构成本由翼面面积、底板几何复杂度、动力与散热规格推导。整车首次制造另含 1500 万统一底盘和基础件。前后翼角、悬挂刚度、离地间隙、阻尼比、增压释放比例、前轴配重、重心高度微调、底板负荷和底板气动中心偏移共十项可免费调校。更换整件按新件计价，不折抵旧件。

grip-13 可用 `aif1 edit --set suspension.front_weight=49 --set suspension.cg_offset_mm=-15 --set floor.cp_offset_mm=-80 --set floor.load_pct=106` 生成设计。字段范围、气流和电量模型见[选手协议](tracks/PROTOCOL.md#grip-13-重心双车气流与-ers)。重心和气动中心都从前轴向后量，性能卡给出 `cg_mm`、`cg_height_mm` 和 200 km/h 时的 `cp_mm`。调校不会改写已封存的分站设计。

统一车身长 5.394 m，车宽取 1.881 m 和前翼翼展的较大者。车长上限 5.5 m，车宽上限 2 m，不足 800 kg 加配重。前后翼角不超过 35° / 40°，静态离地间隙不低于 30 mm，power_kw 不超过 800 kW，以 100 kW 电机作为标定基准。这里的范围是 FM 游戏规则。

Grip-20 沿用 Grip-19 的造价与功率分配规则。前后翼各增加等效阻力面积 `0.08 × (翼面升力面积 / 翼展)²`，以反映翼尖涡损失。尾流会降低散热器的有效风速。电机普通释放受高速削减，攻防窗口保留高功率，低电量时受功率和效率限制。[造价与功率规则](tracks/PROTOCOL.md#grip-19-规则周期)和[悬挂、气动模型](tracks/GRIP20.md#车辆与接触)分别说明静态约束与行驶中的载荷变化。

grip-18 按参考电机分配功率，发动机基准为 `power_kw − 100`，实际用电另计。通道深度相对于 0.08 m 的倍数记为 d，扩散角相对于 10° 的倍数为 a，底板负荷相对于 100% 的倍数为 l，散热芯厚度相对于 0.055 m 的倍数为 c。新增等效阻力面积为 `0.35 d a (l² − 1) + 0.12 max(0, c − 1)²`。重心下调 40 mm 时起伏压缩项增加 6 mm，较小下调量按平方缩放。底板与动力单元分项成本分别增加 `26 max(0, d − 1)²` 和 `5 (max(0, power_kw − 750) / 50)²` 百万。Nova 预设改为 775 kW。现行价格用于新造车和竞技报名，旧账本不自动扣款。

阻力和下压力都由动压乘等效面积得到。底板离地间隙受气动压缩与路面起伏影响，起伏用约 12 米内的坡度变化近似。grip-5 起将相同的路面起伏和悬挂抓地修正用于比赛子步。前后翼产生的有符号气动偏差分配到两轴，弯速预估按先饱和的一轴计算。直道减阻、尾流和损伤影响实际载荷。胎耗随里程、横向加速度和负载不平衡累积。热模型按输出和迎风散热积分，108°C 起降功率，最高降 45%。物理与费用公式见 [constructor.py](tracks/constructor.py)。性能卡是固定工况的归一化指标，不用于判定比赛胜负。

grip-6 四轮各自积分弹簧和阻尼器。悬挂刚度影响压缩量，阻尼比影响瞬态，静态离地间隙同时影响重心高度和底板效率。前后翼与底板形成的下压力加入轮载，制动和驱动产生的纵向力改变前后轴载荷。性能卡从 grip-8 起在[模拟台架](tracks/bench.py)调用比赛引擎。直线测起步 3 秒和 60 秒的车速及末温。慢弯、快弯分别在 40 m 和 125 m 半径、起伏系数 0.4 和 0.15 下二分试跑两秒，以末速损失小于 0.5 m/s、末偏移小于 0.5 m 且未记录滑胎为通过。胎耗项仍显示设计磨耗系数。赛道提前量中的弯速为稳态规划参考。实跑对照和模型范围见[四轮悬挂](tracks/PROTOCOL.md#grip-6-四轮悬挂与抓地)。

## 排位、正赛与复核

```powershell
python -X utf8 tracks/race.py --shared --mode short --track shanghai --car tracks/designs/astra.json --car tracks/designs/astra.json tracks/drivers/free.py tracks/drivers/feedback.py
python -X utf8 tracks/league.py --car tracks/designs/swift.json --car tracks/designs/apex.json tracks/drivers/attack.py tracks/drivers/attack.py --workers 2
```

每个座位按报名顺序给一份 --car 自由练习设计，或各给一个 --team 名称读取该站封存设计。联赛用 --team 时每站均需已封存。自由练习不消耗车队资源。只运行可信的本地车手程序。

- `race.py --shared` 按[比赛周末规则](tracks/WEEKEND.md)组织同场排位和正赛。排位与正赛使用相同的车手、硬件和调校。`qualifying.entries` 按报名顺序排列，`qualifying.grid` 给出最终发车顺序，`stats.cars` 按发车位排列。`--weekend` 保留旧单车排位及热启动流程。
- `league.py` 是轮换发车位的全赛道对照，不含排位。省略全部 --car 和 --team 可跑统一规格的多人 sprint-4。
- 用 `python -X utf8 tracks/verify.py 回放路径` 复算记录。车手协议和运行时限见 [PROTOCOL.md](tracks/PROTOCOL.md)。[同质化实验](tracks/CONVERGENCE.md) 记录了目前的局限。
- 完整开发目录中的 AIF1-Design.cmd 是可选观察界面，需本地 Three.js 和车模。三维工坊仅对翼片与车身高度做近似变形，grip-5 起播放器同样映射车身高度及翼片的翼展、弦长和攻角，其他部件沿用统一车模。AI 包不含图形资源。

本地裁判沿用 [meow-ai-arena](https://github.com/chen-006/meow-ai-arena/tree/c82243dacb86d62c3570a0054a05b5e7e0b33bef/arena) 的调度和车手进程模块，改动包括时限、计时和按车手冻结设计，见 [MIT 许可](tracks/arena/LICENSE)。八站坐标源自 [f1-circuits](https://github.com/bacinger/f1-circuits/tree/fda4a2f74728fa033c81ba8d3b628966a4a095d2/circuits)，见 [MIT 许可](tracks/source/LICENSE.md)。
