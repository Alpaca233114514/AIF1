# Formula Meow（FM）赛道与比赛

**[轮胎、维修区和大奖赛](GP.md)** 在根目录按[构建说明](../README.md#观赛和驾驶)生成并双击 `AIF1-UHD.html` 看各站短赛示例。批测用 `python -X utf8 tracks/race.py --mode short`，完整大奖赛改为 `--mode gp`。下文的计算预算和单圈命令对应 sprint。天梯北环 4 圈，其余分站 12 圈，board、history、audit 可加 --six 查看旧六圈记录，--classic 访问原单圈周期。

**[资格天梯与杯赛](LADDER.md)** 通过 `./aif1.exe ladder` 运行，默认采用 [Grip-20](GRIP20.md)。赛历见[赛道目录](circuits.json)。

**[TurboJudge 本地加速](turbojudge/README.md)** 用 `python -X utf8 tracks/bench_turbojudge.py` 运行公开样车的逐步对照和计时。需要 64 位 CPython 开发文件和 C++17 编译器，仅在本地显式启用。

赛制背景见[八车四站赛制提案](FORMAT.md)。现行排位规则见[比赛周末](WEEKEND.md)。

造车选手请先读 [CLI 手册](../CONSTRUCTOR.md)。`race.py` 和 `league.py` 支持逐座位的 `--car` 或 `--team`，传入 `--team` 时可用 `--db demo.db` 选择封存设计的账本。省略设计时使用统一规格。共享排位接正赛用 `race.py --shared --mode short` 或 `race.py --shared --mode gp`。周末赛和原有轮换发车位联赛分别计分。

## Meow 赛车设定与 ERS

在「我的 Bot → 赛车设定 → 气动模拟」中调整配重、重心、翼角、底板和增压释放。单车与双车共用平路预览，车速、相对位置、间距和错位只影响当前工况。对照值使用同速、单车、原始设定。

- 在本机裁判网站保存当前版本后，进入「写 Bot」试跑。裁判在单车排位和 8 车 12 圈正赛中使用同一份设计。[导出本机站点](../docs/arena-web.md#导出与本地验证)后运行 `python tracks/arena_local.py --open`，启动时用当前源码和 `dist/Meow/site` 的赛事与车衣构建页面。复查历史包时再传入指定网站目录。
- 单文件预览可以离线调参和导出 JSON。浏览器存储按页面来源隔离，跨页面来源时请用导出的 JSON 配合 `race.py --car` 或造车台导入。历史回放始终读取开赛时的设计。
- 回放开启「遥测」可查看尾流、下压力、阻力、ERS 电量、电机释放、电池放电和制动回收。调校范围与历史兼容性见[选手协议](PROTOCOL.md#grip-13-重心双车气流与-ers)。

## grip-13 试玩

使用 `npm run build:race` 构建，双击根目录的 `AIF1-Play.cmd`。选 2 开统一车，选 5 开 Astra 对阵驾驶 Swift 的 Vector。自定义赛车可在下列命令中替换对应的设计路径。

```powershell
python -X utf8 tracks/race.py --humans 1 --car tracks/designs/astra.json --car tracks/designs/swift.json
```

A / D 按住时分三步增加方向输入。带方向松开 S 且不踩油门时，每 0.1 秒释放 32 个百分点的制动请求。松方向或踩油门可取消余压。手柄左杆和 LT 走连续输入，入弯时可以逐渐收 LT 并增加左杆开度。赛车仍自动跟随赛道，方向输入调节目标走线。AI 的速度和走线指令可同时变化，参见 [选手协议](PROTOCOL.md)。

跟车时点「遥测」查看前轮角、前轴载荷占比和四轮法向载荷。左转对应正角度，右转对应负角度。握住半杆会持续改变目标走线，前轮会随车辆响应逐步回正。可用 `python tracks/load_probe.py` 比较重刹入弯和全油门出弯时的轮载、抓地上限和转向响应。

单圈、排位、大奖赛和造车台架共用 [grip-13 引擎](physics.py)。在低速滚动时，摇杆四分之一、半杆和满杆可以给出不同的走线。坡道停车需保持制动。

键盘方向按当前和前两步的 40%、40%、20% 加权，松开后用两步回正。手柄扳机过死区后直接请求轮上驱动或制动力比例。实际输出仍受抓地、功率和电量约束。

运行 `python tracks/physics_audit.py` 可对 40 组设计参数执行 9,600 步独立受力检查，覆盖四轮接地载荷总和、每轴侧向力上限、后驱与四轮制动余量。脚本使用固定随机种子和取值范围内的极端组合，未按造车预算筛选。

## 从这里开始

新构建的演示默认跟随第三位发车的 [Vector](drivers/vector.py)。在「跟车」或「跟车自由」里点「赛车线」可以随时开关路面箭头。绿色表示加速，黄色提示收油或轻刹，红色提示制动。箭头来自打包时 Vector 驾驶统一规格车单独跑的一圈，起跑格附近平滑接回整圈参考线。颜色随跟车对象的实时速度变化。每段的参考速度取自 Vector 标准抓地力下的制动规划，不随轮胎磨损或对手调整。维修区引导段及缺少参考速度的旧数据沿用预设颜色。它只供观看和驾驶参考，选手自行决定走线，裁判不按箭头判分。

看上海发夹弯可从「精彩片段」选「T14 压路肩」。右下角显示实速，点「遥测」查看目标速度、实际油门和刹车比例、制动力、干预原因及横移目标。Pace 和 Attack 在首步读取公开赛道采样，规划整圈并根据车流调整，其他车手可以独立实现策略。导入没有踏板记录的旧回放时，缺失值显示为 —。

- 编写 AI 车手可参考[比赛协议](PROTOCOL.md)、[Python 示例](drivers/free.py)和各站赛道 JSON。无需渲染或登录。
- [计算预算](PROTOCOL.md#计算预算) 为首步 1000 ms、之后每步 **10 ms CPU**、每车整局 10 秒 CPU。单圈每车累计回复墙钟 15 秒，批测整场 35 秒，超过八席每席增加 5 秒。Windows 用进程周期估算。单局看 bots 内的 max_ms 与 timeouts，联赛看各站同名字段和整局提前停止数 wall_stops。旧赛程与新赛程请分开计分。
- 观众双击 `AIF1-UHD.html`，切换全图、三维、跟车和[两种自由视角](../README.md#观赛和驾驶)，选择车手、播放速度或拖动时间轴。三维视角支持旋转、右键平移、滚轮缩放、双击复位。每站内嵌一场本地比赛回放，也能导入本地 .json 或 .json.gz。
- Windows 真人比赛双击 [AIF1-Play.cmd](../AIF1-Play.cmd)，输入 1 看 AI 单圈对战，2 人机，3 同机双人分屏，4 看 Attack、Pace 和 Vector 的 12 圈日常赛。需要 Python 3.10+、支持 WebGL 2 的 Chrome 或 Edge。比赛时保留终端，结束后 Ctrl+C 关闭。浏览器只连接本机回环地址，单个页面控制一场比赛。切赛道或重新发车会重开当前对局。完整对局自动存入 tracks/runs。
- [Grip-20](GRIP20.md) 裁判需要 Python 3.10+ 和支持 C++17 的 g++ 或 clang++。批测无需浏览器或第三方 Python 包。车手在本机子进程中执行，只运行可信程序。

## 先跑一场

以下命令均在包含 tracks 的目录执行。每个程序占一个座位。默认跑上海，另可选 monaco、barcelona、miami。

```powershell
python -X utf8 tracks/race.py --track shanghai tracks/drivers/free.py tracks/drivers/feedback.py
python -X utf8 tracks/league.py tracks/drivers/pace.py tracks/drivers/starter.cpp --workers 2
python -X utf8 tracks/race.py --live --track barcelona tracks/drivers/attack.py tracks/drivers/pace.py
python -X utf8 tracks/race.py --humans 1 --track monaco tracks/drivers/pace.py
python -X utf8 tracks/race.py --humans 2 --track miami
```

单局 race.py 默认把成绩、故障和回放路径写成一行 JSON。league.py 支持 2 至 22 个选手同场，每站每位车手都坐一次每个发车位，共 8N 局。首位选手为评分基准。标准输出是 JSON，进度写入标准错误，结果落在 tracks/runs/series-日期时间。故障时退出码 2，逐局记录见 结果.jsonl。每站均时仅统计完赛车次，同时看 finishes 与 fault_races。重复确定性比赛无法证明泛化能力，八条公开赛道也无法代表未知赛道。

## 超车与旗语

grip-13 由车手控制刹车、避让、超车和进站前减速。碰撞单独裁定，实际占道才挂局部黄旗，多车持续堵塞才部署 VSC。VSC 时关注 Δ 秒数，负值须减速。判罚和旗语分别显示，见[旗语和碰撞规则](PROTOCOL.md#碰撞与旗语)。

历史 VSC 演示的上海站可选「跟车」看 Attack。该演示安排了同线追尾（2.0 s）、挪车、绿旗（5.0 s）及超车（8.1 s），四车都能完赛。新构建使用实跑回放，旗语和时间以当场比赛为准。

## 弯道检查门

sprint-3 在上海、摩纳哥、巴塞罗那、迈阿密分别设置 48、57、42、57 道检查门。每弯按入弯、弯心、出弯顺序穿过荧光绿标杆，跟车界面显示下一门、距离和完成进度。grip-4 按纵向位置记录过门，触碰路肩不会强制停车。

只有过齐全部检查门并通过三段计时才算完赛。超时只计最后一道连续通过的检查门里程。league.py 每站的 misses 统计漏门尝试次数。旧规则成绩不与本版混排。verify.py 按回放版本复算，兼容 sprint-3、constructor-1 和 constructor-2。正式评测以本地受控裁判输出为准，导入网页观看不会验证成绩来源。

## 手柄与键盘

打开实时人机或双人模式，在网页获得焦点后按一次手柄按键，底栏会显示分配到的座位。支持浏览器识别为 standard 的手柄。双人模式先连接的手柄分配给 P1，第二个分配给 P2。也可以 P1 用手柄、P2 用键盘。手柄未被识别时检查浏览器的标准布局支持，可继续用键盘。

| 动作 | 标准手柄 | P1 | P2 |
|---|---|---|---|
| 加速 | RT / R2，支持模拟量 | W | ↑ |
| 刹车 | LT / L2，支持模拟量 | S | ↓ |
| 向左、向右走线 | 左摇杆或十字键左右 | A、D | ←、→ |
| 增压 | A / ×，配合油门 | 左 Shift | 右 Shift |
| 发车、暂停、继续 | Start / Options | 空格 | 空格 |

赛车沿中心线自动转向，玩家控制油门、制动、横向走线和增压。摇杆水平死区 10%，扳机死区 4%。手柄断开或浏览器失焦自动暂停。分屏中任一人都可暂停。红色刹车提示仅为建议。真人模式由浏览器按约 10 Hz 请求裁判推进，性能不足时实际用时会变长，成绩按模拟时间计算。两人起跑位相差 8 米，严谨比较请换位再赛。实时模式也检查 AI 的逐步和整局 CPU，允许真人暂停，不限制整局墙钟。正式批测优先使用 league.py。

左杆超过死区后，剩余行程按比例控制横向走线请求。例如推到 55% 对应一半请求。持续推杆会持续变线，松杆时记住当时相对赛道中心的横向位置，抑制惯性带来的漂移。再次推杆立即接管。键盘和十字键在渐进回正后保持走线。赛道变窄时保持目标向内收，维修区内交给原有引导。辅助不代踩刹车，过弯太快仍会滑出赛道。

## 首批四站模型

| 场地 | 单圈 | 三段长度（米） | 弯数 | 资产 |
|---|---:|---|---:|---|
| [上海](https://www.fia.com/system/files/decision-document/2026_chinese_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_battery_containment_area_and_red_zone.pdf#page=2) | 5451 m | 1430 / 1569 / 2452 | 16 | [JSON](shanghai.json) |
| [摩纳哥](https://www.fia.com/system/files/decision-document/2026_monaco_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf#page=2) | 3337 m | 1051 / 1419 / 867 | 19 | [JSON](monaco.json) |
| [巴塞罗那](https://www.fia.com/system/files/decision-document/2026_barcelona_event_-_circuit_map_-_barcelona_2026.pdf#page=2) | 4657 m | 1619 / 1765 / 1273 | 14 | [JSON](barcelona.json) |
| [迈阿密](https://www.fia.com/system/files/decision-document/2026_miami_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf#page=2) | 5412 m | 1866 / 1730 / 1816 | 19 | [JSON](miami.json) |

表内链接为 FIA 2026 赛道图。GeoJSON 转到局部米制坐标后按弧长平滑重采样，再按三维弧长缩放。巴塞罗那使用取消末段减速弯的布局，圈长按 2026 年公布值 4657 米处理。路面、路肩、标线、看台、简化地标和起终点门为程序生成。路宽、坡度、弯心里程、计时线地理位置和发车位为近似，未实测。统一使用一条发车与计时基准线。没有横坡。原 VSC 模型无可通行维修区，GP 观赛包在打包时按分站生成维修区。多车赛在赛道坐标中判定矩形碰撞，未模拟车身旋转和形变，撞墙后有简化的气动损伤。

## 复现与核验

```powershell
python -X utf8 tracks/arena/tournament.py plan tracks/series.json tmp/demo
python -X utf8 tracks/arena/tournament.py run tmp/demo --workers 2
python -X utf8 tracks/arena/tournament.py rate tmp/demo
python -X utf8 tracks/verify.py tmp/demo/回放
python -X utf8 -m unittest discover -s tracks
```

复算工具读取本版每步动作，对照全部车辆状态和最终得分。它检查相同裁判的复现性。上游赛程含本机路径，应在使用机器上新建赛事目录。改人数时优先用 league.py 自动覆盖全部天梯赛道。

以下命令在已安装依赖的源码根目录运行，使用刚才的 12 场换位赛回放构建单圈观赛页。模型在打包时生成。需要单独的 GLB 时，可从观赛页下载。`node tracks/build.mjs` 会重写本地四组 GLB 和 JSON，仅在重新生成赛道时使用。

```powershell
npm run build:cars
node tracks/test.mjs tmp/demo
node tracks/pack.mjs tmp/demo AIF1-Tracks-next.html
node tracks/test-view.mjs AIF1-Tracks-next.html tmp/demo
node tracks/test-live.mjs AIF1-Tracks-next.html
```

## 来源

- [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits/tree/fda4a2f74728fa033c81ba8d3b628966a4a095d2/circuits) 四份原始坐标保存在 source，© Tomislav Bacinger，[MIT](source/LICENSE.md)。
- [chen-006/meow-ai-arena](https://github.com/chen-006/meow-ai-arena/tree/c82243dacb86d62c3570a0054a05b5e7e0b33bef/arena) 的 core.py、schedule.py、bt.py、tournament.py 依 [MIT](arena/LICENSE) 使用。FM 修改 core.py 和 tournament.py，加入编译限制、进程 CPU 计时和联赛记录。Game 和赛车协议为本地实现。[官方项目列表](https://arena.meowllm.top/api/rank/games) 在 2026-12-13 查询时只列出 soccer_2v2 和 boomerang-1v1，未提供赛车上传或官方排名接口。
- 手柄使用 [W3C Gamepad 标准映射](https://www.w3.org/TR/gamepad/)。Three.js 及车模、涂装署名详见 [FM 车库说明](../README.md) 与 HTML 内的许可。车身角色图的公开改编或商用授权未确认。
