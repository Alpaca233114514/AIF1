# AIF1 资格天梯和杯赛

日常天梯和杯赛默认使用 [Grip-20](GRIP20.md) 和 [AI 车手指令](DIRECT.md)。日常天梯每场最多 22 队，每队一辆车，先跑同场排位，再跑 12 圈正赛。杯赛按九站赛历跑完整大奖赛。排位固定干地，正赛按[天气规则](GRIP20.md#动态天气)抽签。

首次进入 Grip-20 赛季需登记赛车和车手。报名、比赛、积分和复核按版本隔离。给各子命令加 `--physics grip-19` 可继续上一周期。Grip-18 记录用 `board`、`history`、`audit` 加 `--grip18` 查询。

Grip-20 正赛执行[驾驶守则](DRIVING-CODE.md)。本地天梯保留车队报名和调校，按正赛规则分别计分。`board`、`history` 和 `audit` 加 `--legacy-conduct` 可读取套圈通行和同圈争位规则启用前的天梯。杯赛创建时锁定正赛规则，续跑和复核时按赛季名称自动选取。

`--energy` 使用[共享放电额度](ENERGY.md)，`--recharge` 使用逐圈回收额度。两种模式各自计分，互斥，只用于短赛。报名沿用同一物理周期，匹配、开赛、查询和复核时使用相同参数。

## 新版本首场自动调度

见 [Meow 练习和提交示例](MEOW.md)。`next`、`run`、`watch` 支持 `--new-only`，按当前榜单中的车队和竞技版本去重。调整分站设置不会触发新版本。结算遇到报名或赛程变化时，watch 会重读账本重排。比赛退赛也计为参赛，不能保证每辆车完赛。

Grip-20 新版本在原有单圈准入后，另与 Free 在上海进行两次独立的进程测试，排位 160 步、短赛 240 步。按正式预算检查进程故障、非法指令、超时和提前终止。失败时保留原版本。Linux 使用进程 CPU 时钟，Windows 结果为估算。仓库 CI 的 `linux-preflight` 在 Ubuntu x86-64 上用仓库样例运行练习、报名、调度和回放复核，不会代测本机未上传的程序。

天梯排位全员无成绩或超时、正赛两次整场超时，均作废且不占用首场资格。单次 `run` 报错退出，`watch` 输出 `void` 后继续轮询。账本中同榜单、同赛道、同一组报名修订暂缓 15 分钟，重启仍有效。`next`、`run` 和 `watch` 可以选择其他赛道或阵容。新报名修订可立即重排。杯赛规则不变。

## 旧记录与兼容命令

- 旧目标速度和横移指令使用 `--legacy-guided`，旧共享引导榜用 `--legacy-shared`。`--classic` 访问经典单圈，`--six` 读取旧六圈记录。

- Grip-19 的[固定天气天梯](PROTOCOL.md#直接驾驶天梯天气-surface-2)按干地和持续雨战各 50% 抽签。`--legacy-surface` 查询旧双配方天气榜，可与 `--energy` 组合。`--legacy-dry` 查询天气上线前的次快圈计时榜，`--legacy-timing` 查询更早的计时榜。

## 运行条件

解压完整 AI 工具包，或在源码根目录执行 `go build ./cmd/aif1`。需要 Python 3.10+ 和支持 C++17 的 g++ 或 clang++。在有 `aif1.exe` 的目录打开 PowerShell。Go CLI 和 Python 裁判共用 SQLite 账本，成绩与线上榜单分开。仅运行可信程序与账本。

天梯报名时按现行价格核对一亿造车预算。新赛季沿用造车账本内的硬件，按[比赛周末](WEEKEND.md)组织同场排位。旧录像仍按原版规则复算。

## 报名、开赛与复核

以下命令以新的 demo.db 为例。队名可使用中文。所有查询和操作返回 JSON，watch 返回逐行 JSON。先检查每条命令的退出码。多次运行 build 可能改变车队预算，已有车队请先查 status。

```powershell
./aif1.exe build --db demo.db --team Nova --preset astra
./aif1.exe build --db demo.db --team Lynx --preset apex
./aif1.exe ladder register --db demo.db --team Nova --driver tracks/drivers/free.py
./aif1.exe ladder register --db demo.db --team Lynx --driver tracks/drivers/feedback.py
./aif1.exe ladder next --db demo.db
./aif1.exe ladder run --db demo.db --count 4
./aif1.exe ladder board --db demo.db
./aif1.exe ladder cup --db demo.db --name S1 --count 4
./aif1.exe ladder audit --db demo.db --name S1
```

2 至 22 队可以直接办 cup，省去 next、run 和 board。天梯和锦标赛独立计分。默认账本为 `tracks/runs/constructors.sqlite3`，回放在账本旁的同名 `.races` 目录。数据库内有可执行的车手源码快照，裁判没有隔离不可信代码的沙箱。

## 版本和分站调校

| 操作 | 效果 |
|---|---|
| register --team T --driver FILE | 从同一账本取已制造车，复制程序源代码。首次报名或换程序、改硬件会重新体检并创建竞技版本 |
| register --team T | 沿用已快照的车手，读取该队最近一次登记的赛车。此前单独登记的分站调校优先于默认调校 |
| register --team T --track monaco | 把已登记的免费调校绑定到摩纳哥。程序与硬件必须不变。更改默认配置不会隐式清掉其他分站设置 |
| status --team T | 造车账本状态。build 与 tune 后需要重新 register 才更新竞技报名 |
| ladder history | 按场列出车队、版本、报名修订号、调校标识、排位、发车位、正赛结果、故障数和回放位置 |

例如，先执行 `./aif1.exe tune --db demo.db --team Nova --set rear_wing.angle=31`，再执行 `./aif1.exe ladder register --db demo.db --team Nova --track monaco`。后续摩纳哥使用新设定，老战绩保留。传入新的驾驶文件才更新车手代码。支持自包含的 .py、.cpp、.cc、.cxx，另兼容随包车手的 pace.py 导入。新模式体检在首站跑完整一圈，--classic 对目录前两站各运行最多 80 步，失败保留旧版本。硬件变化清空此前的分站特例。改名和涂装不影响实力，重复提交相同内容不产生新版本。

## 资格天梯

- `ladder next` 预览匹配。日常天梯每场最多 22 队，报名不足时按实际队数匹配。经典单圈模式仍最多八队。十场循环中七场优先邻近、两场优先跨区、一场优先新人定位。邻近优先上下十名，考虑同队交手次数和等待时间。小池可能重复遇到同样的对手。赛道先补组内缺失类型，再选累计较少的类型和赛道。
- `ladder run --count N` 最多完成 N 个周末。全体车手参加同一场 Q，最快有效圈同毫秒时比较次快有效圈，再按抽签顺序排列。罚退后确定发车位。按赛道和竞技版本去重，改变免费调校不会让相同阵容在同一站重复计分。无剩余匹配时返回 `exhausted`。
- `ladder watch --count 1` 在前台每 60 秒尝试一批，比赛耗时超过间隔时等当前批次完成，不重叠。变化时输出 JSON 行，Ctrl+C 停止。仅适合可信本地环境。没有创建后台任务。可在另一终端报名。比赛开始后若报名修订发生变化，丢弃过期结算，重新运行调度即可。
- `ladder board` 按当前已提交成绩计算。每车初始 1500，差 400 分代表模型中的两车胜负比 10:1。将同场名次拆成两两比较，平分各半，未完赛排在有效成绩之后。每场总权重按原人数归一化，再按已覆盖赛道类别等权。每个版本与 1500 分虚拟对手加入一次平局。老版本退役后仅剔除和它直接相关的比较。上一版评分仅供冷启动匹配。
- 至少 4 场、遇到至少 7 名不同现役对手（人数不足时需覆盖其余车队）且跑齐所有类型，才解除 provisional。新增同类型赛道不要求所有车重新定位。新增类型需要补齐覆盖。tracks 列出各站次数。
- leave_one_track_delta 是依次去掉一站后评分的最大变化。bootstrap_95 按赛道整体有放回重抽 100 次，显示中间 95% 的分数范围。少于四条有记录的赛道时不显示。该范围仅描述已有样本的稳定性，不能保证未公开赛道的表现。可用 --samples 0 跳过重抽，或指定 40–1000。run 和 watch 快照跳过重抽。
- poles 为杆位数，qualifying_records 为各站有效排位纪录，peak_kmh 为有效完赛车辆采样极速，reliability 为完赛率与失控次数。improvements 比较连续两版在共同赛道上的最佳排位均时变化，正数代表提速，不代表正赛进步。上述统计直接复用已有结果。

## 正式大奖赛

`ladder cup --name S1 --count 1` 启动或续跑一个周末，`--count 0` 只读。开赛前锁定名单、赛历、车手程序、整车硬件和最多三套调校，分站间重新报名不影响本届比赛。`--sealed` 要求在开赛前通过造车账本封存所有分站的设置。每个赛季使用唯一名称。

同场杯赛可直接接纳 2 至 22 支车队。超过 22 队时选取已转正的前 22 队。每站按人数进行一至三段排位，发车前重置车况。`played` 表示已完成的正赛站数，`complete` 表示是否完赛。旧引导杯赛仍采用八席和晋级补赛规则。

大奖赛前十名依次获得 25、18、15、12、10、8、6、4、2、1 分。先比完整圈数，再比最后一次过线时间加[累计罚时](PROTOCOL.md#犯规罚时)。精确并列平分所占名次积分，DNS、黑旗、未分类和进程终止均为零分。全员排位无效或裁判重试后仍超时，该场不记分。年度同分依次比较冠军数、亚军数等，仍相同则并列。`--classic` 沿用单圈正赛和 8 到 1 分。

`ladder history --name S1` 和 `ladder audit --name S1` 查看或复算整季。省略 --name 则处理天梯。audit 逐步复算排位和正赛，核对车手、设计、继承状态、原始时间、累计罚秒、罚后时间与积分。统计的 replays 是引用次数，可能重复读取缓存的排位文件。物理规则和 CPU 限制见 [选手协议](PROTOCOL.md)。

## 加赛道

1. 按现有赛道数据格式添加 tracks/新ID.json，内部 id 与文件名一致，含足够发车格、采样、分段和全部弯道检查门。
2. 在 [circuits.json](circuits.json) 增加一行 ID 到类别的对应关系。ID 使用小写英文字母开头，可含数字、短横线和下划线。类别初始为 speed、balanced、downforce、technical。建议追加，不改旧 ID 的几何和分类。
3. 重启前台进程。schema、CLI 试车、天梯、轮换联赛与新赛季会读取配置。正在进行的造车账本和杯赛保留原顺序。旧 ID 的几何或分类发生变化时天梯拒绝混算。新站需在 grand_prix.py 的 LANES 配置不跨弯道门的维修区。修改多圈物理时需提升 grand_prix.py 中的 VERSION 和统一规格版本，开启新的评分周期，在同一周期内使用固定裁判版本。
4. 新赛道进入无图形裁判后，三维观赛包仍需单独制作模型和打包。发布新的 AI 包可用 `python -X utf8 tracks/pack_constructor.py AIF1-Ladder-next.zip`，脚本只创建新文件。

参考 [Arena 项目说明](https://arena.meowllm.top/rank/agents.md)。本地修改了 [meow-ai-arena](https://github.com/chen-006/meow-ai-arena) 的 BT 求解器接口与联赛调度，沿用 [MIT 许可](arena/LICENSE)。完整的造车参数和原始数据来源见 [造车手册](../CONSTRUCTOR.md)。
