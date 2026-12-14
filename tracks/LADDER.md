# Formula Meow（FM） · 本地资格天梯和大奖赛

单车排位使用 constructor-4。日常天梯使用 constructor-gp-4-short12，统一跑 12 圈。晋级加赛和杯赛保持 [完整大奖赛](GP.md)。启用罚时后按新规则版本独立建榜，需重新报名。旧账本保留，旧回放仍可按原版规则复算。所有 ladder 子命令都支持 --classic 选择单圈赛制。

先解压整个 AI 工具包，或在源码根目录执行 `go build ./cmd/aif1`。在有 aif1.exe 的目录打开 PowerShell。需要 Python 3.10+ 和本机可信的车手程序。编译 C++ 车手另需 g++ 或 clang++。Go CLI 和 Python 裁判共用本地 SQLite 账本。天梯不上传数据。

## 用两个 AI 跑完第一季

以下命令以新的 demo.db 为例。队名可使用中文。所有查询和操作返回 JSON，watch 返回逐行 JSON。先检查每条命令的退出码。多次运行 build 可能改变车队预算，已有车队请先查 status。

```powershell
./aif1.exe build --db demo.db --team Nova --preset astra
./aif1.exe build --db demo.db --team Lynx --preset apex
./aif1.exe ladder register --db demo.db --team Nova --driver tracks/drivers/attack.py
./aif1.exe ladder register --db demo.db --team Lynx --driver tracks/drivers/reserve.py
./aif1.exe ladder next --db demo.db
./aif1.exe ladder run --db demo.db --count 4
./aif1.exe ladder board --db demo.db
./aif1.exe ladder cup --db demo.db --name S1 --count 4
./aif1.exe ladder audit --db demo.db --name S1
```

最多八队时可以直接办 cup，省去 next、run 和 board。天梯和锦标赛独立计分。默认账本为 tracks/runs/constructors.sqlite3。每次使用同一路径，回放在账本旁的同名 .races 目录。数据库内有可执行的车手源代码快照，仅运行可信账本。当前没有隔离不可信程序的服务器沙箱。

## 查询场次与抓取回放

先用 `matches` 找到 `match_id`，再用 `replay` 保存。两个命令使用同一来源。省略 `--db` 时读取默认账本。场次号在同一个账本内唯一，覆盖天梯、杯赛和旧赛制。

```powershell
./aif1.exe matches --db demo.db --team Nova --page 1 --page-size 20
./aif1.exe replay 1 --db demo.db -o race.json.gz
./aif1.exe replay 1 --db demo.db --qualifying Nova -o nova.json.gz
./aif1.exe replay 1 --db demo.db --raw -o actions.json.gz
```

本地列表按场次号倒序排列，`replay_available` 表示正赛文件仍在。默认保存为 `1.json.gz`，可导入对应赛道的观赛器。12 圈动作记录会先复算并展开，整个过程不运行车手。若复算失败，可用 `--raw` 保留原件。动作记录需成功展开才能观看。指定 `-o` 时以 `.gz` 结尾会压缩，其他路径写明文。已有文件一律保留。成功时 JSON 的 `replay` 字段给出绝对路径。

### 从 FM 静态站点取一场

```powershell
./aif1.exe matches --site http://127.0.0.1:8766/
./aif1.exe replay 1 --site http://127.0.0.1:8766/ -o race.arena.json
```

站点目录需要有 `season.json`。命令按清单获取这场的帧、车手和赛道，封装为单场 Arena JSON。可在同一 HTTP 目录放入 `aif1-arena.js` 与以下页面播放，`data-item` 填场次号。站点没有原始驾驶动作，因此这份文件仅供 Arena 组件播放，不能用 `verify.py` 复算。

```html
<!doctype html><meta charset="utf-8"><body>
<script src="./aif1-arena.js" data-view="match" data-item="1" data-src="./race.arena.json"></script>
```

### 下载 Meow 公开对局

```powershell
$recent = ./aif1.exe matches --game soccer_2v2 --page-size 10 | ConvertFrom-Json
$id = ($recent.matches | Where-Object replay_available | Select-Object -First 1).match_id
./aif1.exe replay $id
```

`--game` 可搭配 `--bot-id`。已有 `m_` 对局号时可以直接下载。命令匿名访问 [Meow 公开接口](https://arena.meowllm.top/rank/agents.md)，默认保存为 `m_….replay.txt`，使用对应项目的播放器打开。过期对局可能只保留成绩。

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

- `ladder next` 预览匹配。每场最多八队。十场循环中七场优先邻近、两场优先跨区、一场优先新人定位。邻近优先上下十名，考虑同队交手次数和等待时间。小池可能重复遇到同样的对手。赛道先补组内缺失类型，再选累计较少的类型和赛道。
- `ladder run --count N` 最多完成 N 个周末。排位按时间排序，同秒看第二、第一计时线，再按分站轮换的队名顺序。固定规则、同版本、同站同调校复用无故障有效排位及终态。出现新阵容才重跑正赛。相同阵容和设置不重复计分，耗尽返回 exhausted。赛道无随机天气，车手需保持确定性。
- `ladder watch --count 1` 在前台每 60 秒尝试一批，比赛耗时超过间隔时等当前批次完成，不重叠。变化时输出 JSON 行，Ctrl+C 停止。仅适合可信本地环境。没有创建后台任务。可在另一终端报名。比赛开始后若报名修订发生变化，丢弃过期结算，重新运行调度即可。
- `ladder board` 按当前已提交成绩计算。每车初始 1500，差 400 分代表模型中的两车胜负比 10:1。将同场名次拆成两两比较，平分各半，未完赛排在有效成绩之后。每场总权重按原人数归一化，再按已覆盖赛道类别等权。每个版本与 1500 分虚拟对手加入一次平局。老版本退役后仅剔除和它直接相关的比较。上一版评分仅供冷启动匹配。
- 至少 4 场、遇到至少 7 名不同现役对手（人数不足时需覆盖其余车队）且跑齐所有类型，才解除 provisional。新增同类型赛道不要求所有车重新定位。新增类型需要补齐覆盖。tracks 列出各站次数。
- leave_one_track_delta 是依次去掉一站后评分的最大变化。bootstrap_95 按赛道整体有放回重抽 100 次，显示中间 95% 的分数范围。少于四条有记录的赛道时不显示。该范围仅描述已有样本的稳定性，不能保证未公开赛道的表现。可用 --samples 0 跳过重抽，或指定 40–1000。run 和 watch 快照跳过重抽。
- poles 为杆位数，qualifying_records 为各站有效排位纪录，peak_kmh 为有效完赛车辆采样极速，reliability 为完赛率与失控次数。improvements 比较连续两版在共同赛道上的最佳排位均时变化，正数代表提速，不代表正赛进步。上述统计直接复用已有结果。

## 正式大奖赛

`ladder cup --name S1 --count 1` 启动或续跑一个周末。--count 0 只读。每个赛季使用唯一名称，开赛时固定参赛名单和赛历。若要在分站间更新车手和赛车，逐站运行并在下一站前重新 register。第一站前可选 --sealed，此时每站必须先用造车账本 advance 封存本站并登记相同硬件，裁判使用封存的分站设计。默认使用报名快照，便于快速测试。

超过八队时至少八队需已转正。临时排名不参与选拔。比较依次去掉一站后的排名，若前八边界可能交换或出现并列，第 5 至第 12 名参加高速与技术两场补赛，前四席直通。补赛按积分和名次次数选出另外四席，仍同分取天梯顺序。补赛计入 --count，不带入正式积分。参赛人数不足时按现有人数比赛。deciders、playoff、finalists、played、complete 分别表示补赛赛程、补赛积分、八强名单、已完成正赛站数和是否完赛。

每站一圈排位，正赛按分站距离跑 54–78 圈，继承排位的动力温度和电量。八席全额积分为 25、18、15、12、10、8、6、4。先比完整圈数，再比最后一次过线时间加[累计罚时](PROTOCOL.md#犯规罚时)，精确并列平分所占名次积分。DNS、黑旗、未分类和进程终止均为零分。全员排位失效或裁判整场墙钟重试后仍超限则该场不记分。年度同分依次比较冠军数、亚军数等，仍相同并列。旧赛季已完赛的积分不会因更新版本改变。--classic 保留单圈正赛和 8 到 1 分。

`ladder history --name S1` 和 `ladder audit --name S1` 查看或复算整季。省略 --name 则处理天梯。audit 逐步复算排位和正赛，核对车手、设计、继承状态、原始时间、累计罚秒、罚后时间与积分。统计的 replays 是引用次数，可能重复读取缓存的排位文件。物理规则和 CPU 限制见 [选手协议](PROTOCOL.md)。

## 加赛道

1. 按现有赛道数据格式添加 tracks/新ID.json，内部 id 与文件名一致，含足够发车格、采样、分段和全部弯道检查门。
2. 在 [circuits.json](circuits.json) 增加一行 ID 到类别的对应关系。ID 使用小写英文字母开头，可含数字、短横线和下划线。类别初始为 speed、balanced、downforce、technical。建议追加，不改旧 ID 的几何和分类。
3. 重启前台进程。schema、CLI 试车、天梯、轮换联赛与新赛季会读取配置。正在进行的造车账本和杯赛保留原顺序。旧 ID 的几何或分类发生变化时天梯拒绝混算。新站需在 grand_prix.py 的 LANES 配置不跨弯道门的维修区。修改多圈物理时需提升 grand_prix.py 中的 VERSION 和统一规格版本，开启新的评分周期，在同一周期内使用固定裁判版本。
4. 新赛道进入无图形裁判后，三维观赛包仍需单独制作模型和打包。发布新的 AI 包可用 `python -X utf8 tracks/pack_constructor.py AIF1-Ladder-next.zip`，脚本只创建新文件。

参考 [Arena 项目说明](https://arena.meowllm.top/rank/agents.md)。本地修改了 [meow-ai-arena](https://github.com/chen-006/meow-ai-arena) 的 BT 求解器接口与联赛调度，沿用 [MIT 许可](arena/LICENSE)。完整的造车参数和原始数据来源见 [造车手册](../CONSTRUCTOR.md)。
