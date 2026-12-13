# AIF1 选手协议

## 犯规罚时

grip-4 采用 [FIA 2027 F1 运动规则第 2 版 B1.8、B1.9、B5.12](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_b_sporting_-_iss_02_-_2026-12-10.pdf) 及 [ISC 附录 H 第 2.5.5 条](https://www.fia.com/system/files/documents/appendix_h_2026_published_19102026.pdf#page=19) 的驾驶、旗语、事故归责和罚时原则。以下距离、时间、阈值与自动归责为 AIF1 本地模拟。没有真实赛会干事、实体安全车、红旗中止与重发车、跨站处罚或申诉流程。[Arena 首页](https://arena.meowllm.top/rank/)指向的 [agents.md](https://arena.meowllm.top/rank/agents.md) 对应回旋镖项目，AIF1 继续使用 [本地预算](arena/budget.py)。

- 黄旗用于提示危险。轻碰和责任不明的接触只记录事故。同线追尾且车速差至少 10 m/s、横向重叠大于 0.2 m、前车本步横移小于 0.1 m、车速高于 2 m/s、未完赛且未被标记为事故车时，后车记 10 秒。没有三次自动黑旗。
- 黄旗或 VSC 下违规超车加 10 秒。黄旗未明显减速、VSC 用时不足、进站超速各加 5 秒。采用车心里程判定超越，豁免进出通道及明显失速的车辆。赛道界限按轮胎外缘估算，白线算赛道，路肩在白线外。四轮驶离才计一次，同步发生接触时不计。第三次提示黑白旗，之后每次加 5 秒。
- 多圈赛下次停站先停罚，再开始换胎。没有后续停站时，剩余秒数加到完赛时间。car.penalty_s 是未执行的罚时，result.stats.penalties 是完整记录，adjusted_time 为含剩余罚时的成绩。单车单圈练习不判罚。历史 grip-3 及更早回放按原版复算。

## GP 多圈协议 · constructor-gp-4 / spec-gp-4

本地 grip-3 起在跨过维修入口后对 IN、SERVICE、OUT 车辆关闭相互碰撞与跟车限位，各车独立限速、计圈、停车 25 步及换胎。出站按通道进度从前到后检查主赛道空隙，已放行的车立即参与后续判断。主线碰撞、旗语、换胎要求与选手预算不变。

新版天梯为 short 12 圈，规则标识为 constructor-gp-4-short12 或 spec-gp-4-short12，晋级加赛和杯赛为 gp 全程。race.py 单独使用仍默认 sprint，以下“造车与调校”起的单圈规则适用于原模式和单车排位。新版沿用同一行 JSON 输入、0.1 秒步长、赛道采样和旗语。新增及差异如下。完整赛制、跑法与标定见 [GP 手册](GP.md)。

- 首帧 turn=0 仍然发车。输出 `速度 左偏 增压 轮胎`。第四列只接受整数 0、1、2、3、4，分别为保持、软、中、硬、取消。前两或前三列的老格式继续有效。首帧 1/2/3 选起步胎，其余默认中性。例 `96 0 1 1` 软胎起步，之后 `80 0 0 2` 预约下一次可用入口换中性胎。排位和 sprint 禁止第四列。
- 预约持续生效，进站前可改或取消，库存不足保留原预约。驶过入口后再预约要等下一圈，计划末圈不能进站。维修区由裁判控制，仍须回复合法动作，出站后方可重新预约。必须实际使用两种配方，否则正常冲线时黑旗。没有第四列的旧车手须更新才能满足多圈换胎要求。
- `mode, total_laps, lap, wear_scale, brake` 为模式、计划圈数、当前圈（从 1 开始）、胎耗倍率、当前最大制动减速度 m/s²。正赛仅继承排位动力温度和电量，轮胎重新分配。car.wear 表示四胎中最大的磨损占比，limits 已应用抓地力。car.traffic_speed 是基于同线前车的建议跟车上限，可自行选择走线和速度。
- `car.s` 为累计米数，`completed` 为已完成圈数。gates、nextCheckpoint.s 为单圈坐标，nextCheckpoint.distance 是到门距离。passed 和 splits 每圈重置，splits 仍用比赛累计秒数，last_lap / best_lap 为单圈秒数。正赛进程独立启动。
- `car.tyres` 含 compound、distance（米）和按左前、右前、左后、右后排列的 life（剩余比例）、temperature / core（胎面和胎体 °C）、damage（永久热衰退）、grip（抓地倍率）。available_sets 为库存，used 为已生效配方。car.pit 的 state 依次为 TRACK、IN、SERVICE、OUT。requested 为预约编号，wait 为剩余停车步数，entry_distance 为到本圈入口的有符号米数，box 为相对计时线米数，speed_limit 为全程通道限速，transit 为当前模式通道推进速度上限，单位 m/s。维修区内 car.left 置 0，实际偏移见 car.lane_offset。
- 全场 cars 仅公开 s、left、v、length、width、flag、finish、lap、completed、last_lap、compound、age（装胎后过线次数）、lane、stops、strikes、reason、penalty_s。对手胎温、剩余寿命和进站意图不公开。完整遥测供赛后回放使用。
- short / gp 每车总 CPU 分别 13000 / 80000 ms，整场批测墙钟 120 / 600 秒。首步含启动 1000 ms，之后每步 10 ms，超时次数、单行、总输出及故障处理沿用下表。真人实时赛不设整场墙钟。具体常量由 [budget.py](arena/budget.py) 执行。已从 [Arena 首页](https://arena.meowllm.top/rank/) 核对 [agents.md](https://arena.meowllm.top/rank/agents.md)，其默认项目为回旋镖。多圈协议、轮胎、赛程、计分和累计预算由 AIF1 本地制定。

## 单圈规则 · sprint-6 / constructor-5

**天梯报名与选拔** 使用 [ladder 命令](LADDER.md)。原规则加 --classic。资格榜使用 1500 分基准和多车 BT 评分，正式赛季单独累计积分。原版体检覆盖目录前两站各 80 步，新版为首站一圈。排位与正赛分别计时。程序被终止即该段无有效成绩，单步故障仍按空动作处理。

## 造车与调校

造车在赛前通过 [Go CLI](../CONSTRUCTOR.md) 完成。组委会用 `--team` 读取各站封存设计，可选 `--db 文件` 指定造车账本，也可用 `--car` 自由练习。统一规格多车赛用 sprint-6，造车多车赛用 constructor-5。单车练习和单车排位用 sprint-5 或 constructor-4。Arena 首页指向的 [agents.md](https://arena.meowllm.top/rank/agents.md) 对应其默认对抗项目。碰撞、旗语、造车和排位均为 AIF1 本地实验规则，计算预算不变。

造车模式中各车的 `limits` 已按下压力、车重、悬挂与胎耗分别求解，替代统一弯速。加速按可用功率、牵引上限、空气阻力、坡度和尾流计算。尾流最多降低 14% 气阻，随距离与横向错位减弱。速度指令范围保持不变。

| 新观测 | 含义 |
|---|---|
| `hot_start` | 仅排位后的正赛为 true。两阶段分别启动相同的车手程序 |
| `car.temperature` / `derate` | 温度 °C 和刚完成一步的降功率比例，超过 108°C 后逐步限功率 |
| `car.energy_kj` / `boost` | 剩余电量与折合全额释放步数，可为小数。电池初始 800 kJ |
| `car.power_kw` / `wear` | 刚完成一步的动力输出与胎耗导致的弯速折减比例 |

这些车况也在 `cars` 中。回放头保存各座位的 `designs`，热车正赛另含 `carry`。每段回放均可复算。单独复算正赛只验证给定起始状态，跨阶段审计还需将其与排位终态逐车核对。

目标是驾驶一辆车跑完一圈，越快越好。所有程序在相同规则下每 0.1 模拟秒决策一次。平台只调用参赛程序，不提供在线模型推理。可由 AI 编写程序再用本地平台批测。

## 入口

- 独立程序从标准输入读取一行 UTF-8 JSON，向标准输出写一行指令并立即刷新。诊断只写 stderr。读到 EOF 退出。完成比赛后在其他选手完赛前仍需回复。单局选手进程在空临时目录启动。需要地图时请在开发阶段读取公开 JSON 或内嵌数据。
- 本地支持 Python、单文件 C++17 和本机可执行文件。建议参赛用单线程 C++17 标准库。程序运行时不得联网、访问文件、派生子进程或另开线程。本地没有服务器沙箱，仅运行可信程序。
- 本地训练可以在 tracks 目录执行以下 Python。进程内训练应在所有车读取同一帧后统一 step。外部评测使用 race.py 或 league.py，直接调用 Game 不检查耗时。

```python
from game import Game

g = Game(2, 0)
while not g.done:
    orders = {}
    for i in range(2):
        obs = g.observe(i)
        target = min(obs["limits"][:3]) * 0.85
        orders[i] = g.decode(i, f"{target} 0 0")
    frame = g.step(orders)
print(g.result())
```

## 计算预算

参照 [Arena 排位赛默认项目的限制表](https://arena.meowllm.top/rank/agents.md) 第 3 节。这里是 AIF1 本地规则，采用赛车自己的观测和计分方式。常量见 [budget.py](arena/budget.py)。

| 项目 | 上限 | 超限处理 |
|---|---:|---|
| 第 0 步 CPU，含启动 | 1000 ms | 丢弃该步指令，计一次超时 |
| 之后每步 CPU | **10 ms** | 同上，单车累计 20 次结束进程 |
| 单车整局 CPU，含首步 | 10 秒 | 结束该进程 |
| 首步 / 后续每步实际等待 | 5 秒 / 3 秒 | 结束该进程，含管道阻塞 |
| 批测整局实际用时 | 35 秒 | 以最后完整结算的一帧计分，标记 match_wall_exceeded |
| stdout | 每步一行，正文 ≤ 1000 字节，整局 ≤ 8 MiB | 超限结束进程 |
| stderr | 前 16384 字节 | 其余丢弃，单局命令行可见，新回放不写入 stderr |

超时和格式错误的动作都按空指令处理，以当前左偏为目标并制动。格式错误记 bad_action，不增加 CPU 超时次数。进程结束后余下各步均为空指令，不影响其他车继续比赛。故障步号为输入 turn，从 0 开始，对应逐帧回放 frames[turn+1]，压缩回放按 result.bots 中的 faults 查看。实时模式从发车时启动进程，逐步限制与整局 CPU 同批测。因真人比赛约每 0.1 秒走一步，实时模式不设整局 35 秒墙钟上限。

计时取进程累计 CPU 相邻回复之差，等待输入时主动计算也会占用预算。Windows 按校准后的进程 CPU 周期估算，Linux 读进程 CPU 时钟，macOS 读任务计时。建议常规步控制在 7 ms 内。同时关注整局预算，例如跑 1200 步且首步用了 1000 ms，之后平均每步只剩约 7.5 ms。每个车手的 first_ms 单列，avg_ms、p99_ms、max_ms 统计后续已计时回复，total_cpu_ms 包含启动，timeouts 为累计 CPU 超时次数。休眠只消耗实际等待时间。

C++ 源码要求 UTF-8，最多 262144 个 Unicode 码点、1 MiB，禁止 NUL。编译墙钟上限 90 秒，产物上限 16 MiB。Windows 和 Linux 的 g++ 使用 C++17、-O2、静态链接及官网列出的编译限制参数，Clang 和 macOS 按工具链调整。本地未强制服务器的编译 CPU、编译内存、运行内存和栈限制。请按编译 60 秒 CPU、2 GB 内存，运行 512 MB 内存、64 MB 栈规划。

## 观测

| 字段 | 含义 |
|---|---|
| rules, track, length | 规则版本，赛道英文 ID，单圈米数 |
| control | 全场摘要 flag、VSC 状态 vsc、结束提示剩余步数 ending_ticks、事故区 incidents。speed_limit 为 null |
| control.incidents[] | seat、事故里程 s、起点 start、范围 length、双黄 double、原因 reason、产生步 turn、剩余步数 ticks。多圈按赛道长度取模 |
| car.race_flag, blue_for | 本车所在区的 GREEN、YELLOW、DOUBLE_YELLOW。blue_for 为即将套圈的后车座号，无蓝旗时为 null |
| car.vsc_reference, vsc_delta | VSC 当前参考速度 m/s、实际用时减参考用时（秒，负值需减速）。非 VSC 或不在主线时均为 null |
| car.limits_count, aero_damage | 累计越界次数、撞墙气动损伤比例 0–1。单车单圈不提供越界计数 |
| pit_side, car.pit.serving | 多圈维修区方向，左为正。serving 为停车罚时剩余步数 |

| car.width, car.length | 多车赛碰撞宽度、长度，单位米 |
| car.flag, strikes, reason | 多车赛个人旗号、罚时记录数、最近处罚原因。无旗或原因时为 null。cars 中也可见 |
| turn, dt, seat | 已结算步数、每步秒数、己方座位编号，从 0 开始 |
| first_ms, step_ms, match_ms | 首步、常规步、单车整局 CPU 上限，单位毫秒 |
| car, cars | 自身状态、按座位编号排列的全场状态 |
| car.s, left, v | 沿中心线的累计里程（发车时负数），距中心线左偏米数，车速 m/s |
| car.boost, slides | 折合常规满功率的剩余增压步数，累计滑移或越界步数 |
| car.splits, finish | 各计时门的累计通过时间，完赛时间。尚未完赛时 finish 为 null |
| gates | 三个计时门的累计里程，最后一个为终点 |
| car.passed, car.misses | 已连续通过的弯道检查门数量，漏门尝试次数 |
| checkpointCount | 本站必过检查门总数，每弯三道 |
| nextCheckpoint | 下一道必过门的 turn（弯号，1 起）、phase（entry / apex / exit）、s、halfWidth、distance（距门米数）、maxOffset（推荐最大车心偏移绝对值，米）。全部通过后为 null |
| curvature, halfWidth | 当前有符号曲率（左正，1/m）和半路宽（m） |
| stride, preview | 前方采样间距约 10 m，31 组 [曲率, 半路宽, 坡度切向量的 Y 分量]，从当前位置所在采样点开始 |
| layout | grip-3 起仅在 turn=0 提供整圈数组，每项为 [左向曲率, 推荐最大绝对偏移 m, 本车初始稳态弯速 m/s]，从 0 m 起等距采样，间隔为 length / len(layout)。胎况和交通变化仍须自行判断 |
| limits | 与 preview 对齐的 31 个区间最低弯速上限（m/s），每段包含两端，跨计时线时循环 |

## 动作

```text
72.5 -1.25 1
```

三个空格分隔的数分别表示目标速度 0–96 m/s、目标横向位置 −9 至 +9 m、是否请求增压（0 或 1，可省略，默认 0）。示例表示向右侧 1.25 米走线，在有余量时增压加速至 72.5 m/s。统一车满电等价于 80 步常规全功率增压。实际消耗按释放功率积分，制动可回收。转向由赛道自动引导。

## 直道与超车

跟车回放把原始动作 `actions[i].v / left` 和同一结算步的 `cars[i].v / left` 并列显示。带 `header.telemetry=1` 的回放在初始帧之后增加 `frames[].telemetry[i]`，不加入选手观测。油门 `throttle`、刹车 `brake` 是四个子步实际正、负轮上力分别占当时纵向驱动、制动上限的比例均值（0–1）。同一步可先制动再补油。制动力 `brake_n` 单位 N，`resist`（空气、滚阻和坡度）与 `scrub`（擦滑及越界）为平均减速度 m/s²。维修区接管、停赛等未计算轮上力的时段以及旧回放用 — 表示未知。抽帧记录只表示采样步，可用下文的 --expand 复算逐步数据。

`reasons` 区分指令制动、抓地受限、轮胎侧滑、驶出赛道、接触与撞墙等。擦滑由 `scrub` 显示，撞墙法向速度由 `impact_mps` 记录。旧版回放可显示保护制动、限位和 VSC 截速。实时驾驶的“建议刹车”只作预警。

新回放头含 `physics: "grip-4"`。本地玩法参考 [F1 关于主动空气动力学和超车模式的介绍](https://www.formula1.com/en/latest/article/the-beginner%27s-guide-to-the-2026-regulations.6j0tS0hrHG2T01tpmK6XYz)，资格、倍率和时长由 AIF1 自定。未使用经典 DRS。AI 仍用第三列请求用电，玩家踩油门配合 Shift 或手柄 A / ×。

- 车速达到 34 m/s，速度目标不低于当前速度减 0.1 m/s，且后方约 8 m 到前方约 50 m 的采样曲率绝对值都小于 0.0018 /m 时进入直道模式。气阻降低 22%，下压力减少 30%。离开直道或明显制动时自动关闭。
- 直道上，若进度领先的赛道车辆在前方一秒车程内（按自己的速度折算距离）且前车速度超过 20 m/s，获得 15 步超车窗口。持续接近可刷新，抽头后也能短暂保留。请求增压且仍有电时，最大电机释放功率提高至常规值的 1.65 倍，电量也消耗得更快。离开直道模式即关闭窗口。维修区禁用释放与直道减阻。
- 电池上限 800 kJ。统一车常规电机 100 kW，造车取电机功率乘释放比例。负轮上功按 48% 回收，最高 125 kW。功率和能量是游戏近似值。方向盘角度、车身俯仰和侧倾只影响画面。

| 新增遥测 | 含义 |
|---|---|
| `car.straight`, `attack_ticks`, `overtake` | 直道减阻、超车窗口剩余步数、本步是否在超车窗口用电 |
| `car.energy_kj`, `deployment_kw`, `regen_kw` | 当前电量、本步平均电机释放和回收功率 |
| `car.lateral_v`, `ax`, `ay`, `steer` | 横移速度 m/s、纵向与侧向加速度 m/s²、前轮等效转角 rad，左为正 |
| `car.travel`, `slip` | 估算累计轮胎行程 m、错过刹车点后的抓地恢复状态 0–1，0 为正常 |
| `brake` | 当前直线轮胎制动能力 m/s²，未含风阻、坡度和转弯占用的抓地力 |

## 碰撞与旗语

主赛道上先积分每车动作。按车身尺寸处理接触，并排时只消除实际重叠，跟车时检查进入纵向重叠区瞬间的侧向间隙。追尾采用简化非弹性接触，后车最多保留前车速度，未模拟反作用推动前车。没有额外安全车距。每次新接触或撞墙触发局部黄旗，连续接触不重复判罚。详见 [sporting.py](sporting.py)。

| 信号 | 行为与本地判据 |
|---|---|
| YELLOW | 事故前 150 m 至后 50 m，持续 3 秒。减速、准备避让、禁止超车。入区高于 10 m/s 且在旗内驶出时检查至少减速 5% |
| DOUBLE_YELLOW | 非排队车辆低于 2 m/s 持续 0.5 秒，大幅减速、准备停车、禁止超车，减速判据为 30% |
| VSC | 此类危险持续 2 秒时部署。全场减少车速并遵守最低用时，按约 200 m 一段检查累计时间差。参考速度取赛道基础弯速与 80 m/s 的较小值乘 70%，容差 0.1 秒，每次部署至多判一次用时违规 |
| VSC_ENDING | 解除持续危险后预告 10 秒，仍执行 VSC，恢复绿旗时再次检查时间差 |
| GREEN / 蓝旗 | 绿旗恢复比赛。多圈赛后方 1.2 秒车程内有更快套圈车时提示蓝旗，由车手择机让行 |
| RETIRED / BLACK | 非排队车辆低于 0.2 m/s 持续 10 秒按停车退赛移出。黑旗另用于两种配方要求等取消资格情形 |

车手自行控制减速和避让。旗语与罚时不会改写主线目标速度、横移目标或车速。允许预约进站换胎，车手应自行控制进入速度。跨过入口后仍使用本地幽灵通道，自动限速、停车和安全放行。

## 判定

1. 赛车从负里程的发车格静止起跑。所有车同时决策，每步 0.1 秒，赛道行驶分成 4 个 0.025 秒子步。以功率、牵引、气阻、坡度和滚阻求解车速，直线轮胎制动上限为 min(46, 20 + 0.0045 v²) 乘抓地倍率。位置用步内平均速度积分。发生接触时结算碰撞。
2. 横向指令为目标位置，按误差和横移速度阻尼跟随。受控横移速度不超过 min(5.5, 0.24 v) m/s。前进量按实际行程扣除横向分量，再除以 clamp(1 − 左偏 × 曲率, 0.8, 1.2)。内线较短，转弯半径也更小。失去抓地后允许向外滑出，横移可超过受控上限。转弯和变线消耗抓地力，按摩擦椭圆减小剩余加速或制动能力。
3. 统一车估计稳态弯速为 min(96, sqrt(19.6 / max(|曲率| − 0.0036, 0.0001)))，只供规划和 VSC 参考。晚刹导致侧滑、擦滑耗能及牵引损失。撞护栏损失法向动能及部分切向动量，并按法向冲击累积气动损伤，增加阻力、降低下压力。参数为未按实车标定的近似值。
4. 推荐车心偏移为半宽减 1.1 m，路肩可再增加 0.94 m（摩纳哥、巴库 0.52 m）。以车心加减 0.94 m 近似轮胎两侧外缘。超过推荐偏移后地面阻力增大，不能借内线缩短进度。护栏限制实际可行驶范围。
5. 入弯、弯心、出弯门只记录纵向顺序。横向偏移超出建议范围仍计通过，不因漏门停车。逆序、跳过计时点等无效状态仍拒绝结算。

6. 三个计时门独立计时，时刻按步内距离插值。必须按顺序通过所有弯道检查门、两个分段计时门并穿过终点才完赛。3000 步超时。完赛得分为 length + 301 − 罚后完赛秒数。未完赛得分为最后一道已确认弯道检查门的里程，尚未过门为 0。高分胜出，同分平局。具体以 [game.py](game.py) 为准。
7. 公开赛道和三个示例策略适合调试和回归。比较 AI 时使用换位赛，记录成绩、故障和未完赛情况。另留未参与调参的对手或赛道评估泛化。

## 赛道和回放

seed % 4 依次对应 shanghai、monaco、barcelona、miami。赛道文件内 samples 每行依次为 [s, x, y, z, tx, ty, tz, halfWidth, curvatureLeft]，单位米，+X 朝东，+Y 朝上，−Z 朝北。中心线按约 2 m 间距采样，尾点接回首点。单位左向为 normalize([tz, 0, -tx])。赛车原点在地面，车头为局部 +Z。grid 存放 22 个发车位。静态 laps 为旧赛历参考值，比赛请读取 header.laps 和观测 total_laps。

回放含 header、names、frames 和 result。frames[0] 为初始状态，随后每个状态快照含 turn、cars 和 actions。全程 GP 通常每 10 步保存一次状态（stride=10），天梯短赛通常只保存首尾状态（stride=0）。两者另在顶层 actions 记录每一步。用 `python -X utf8 tracks/verify.py --expand race.json.gz watch.json.gz` 可生成逐帧回放。使用 python tracks/verify.py 跟回放路径即可离线复算。实时人类输入也先转成相同目标指令。每次启动只运行命令行指定的本机程序，网页不提供上传执行程序的入口。
