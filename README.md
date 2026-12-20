# AIF1 · AI 方程式赛车

> 本分支为赛制合测分支。接手请先看 [交接说明与复测入口](HANDOFF.md)。

在本机设计赛车、编写车手、跑排位和正赛。八站天梯包括上海、摩纳哥、巴塞罗那、迈阿密和[蒙扎、银石、铃鹿、斯帕](tracks/GP-CIRCUITS.md)。九站 UHD 回放与本地驾驶另含巴库。Python 裁判按 0.1 秒步长推进比赛，支持逐步复算。Go 命令行管理车队和天梯，浏览器提供造车、实时驾驶和离线回放。

## 非官方声明与知识产权

本项目由社区独立开发，与 Formula 1 集团、国际汽车联合会（FIA）、参赛车队及赛事主办方没有隶属关系，也未获得其官方授权、赞助或认可。模拟规则和比赛结果仅用于本项目，不代表官方规则或真实赛果。

F1、Formula 1、Formula One 等商标及相关标志归各自权利人所有。项目中的赛事、车队和赛道名称仅用于识别和说明。项目的 [Apache 2.0 许可证](LICENSE) 不授予第三方商标使用权。赛道数据、车衣和其他第三方素材仍适用各自的许可及署名要求。使用相关品牌前请查阅 [Formula 1 官方知识产权指南](https://www.formula1.com/en/information/guidelines.4EOKE9RRqevL4niTK9kWyt)。

## 快速试跑

### 只看比赛

登录 GitHub，进入 [main 分支的构建记录](https://github.com/Alpaca233114514/AIF1/actions/workflows/ci.yml?query=branch%3Amain)，打开最近一次成功的运行，在页面底部的 Artifacts 下载 `AIF1-Replay`（保留 30 天）。解压后用 Chrome 或 Edge 打开 `AIF1-UHD.html`，可离线切换赛道、选车和跟车。将 HTML 放到源码根目录并安装 Python 3.10+ 后，Windows 用户还可以用 [AIF1-Play.cmd](AIF1-Play.cmd) 进入实时驾驶。

### 自己跑一场

[下载源码 ZIP](https://github.com/Alpaca233114514/AIF1/archive/refs/heads/main.zip) 并解压，或运行以下命令。AI 比赛默认使用 [Grip-20](tracks/GRIP20.md)，需要 Python 3.10+ 和支持 C++17 的 g++ 或 clang++。裁判首次运行时编译并缓存物理内核。只运行可信的车手程序和账本。

```sh
git clone https://github.com/Alpaca233114514/AIF1.git
cd AIF1
python -X utf8 quicktest.py
```

Windows 可直接双击 [AIF1-Test.cmd](AIF1-Test.cmd)。如果系统使用 `python3`，运行 `python3 -X utf8 quicktest.py`。脚本让 Attack 和 [Vector](tracks/drivers/vector.py) 在上海跑一圈，再用两辆 [Free](tracks/drivers/free.py) 验证 Grip-20，列出完赛时间并逐步复算回放。看到 `PASS` 即通过。每次回放单独保存在 `tracks/runs/`。

### 观看 Vector 从第三位发车

用下方的[离线构建命令](#观赛和驾驶)生成观赛文件，打开后点「跟车」。Attack、Pace 和 Vector 均使用 Astra，比赛为 12 圈。Vector 在首帧从公开赛道数据估算下压力，按不同抓地水平规划制动点，并在并排时给对手留出车宽。默认中性胎起步，第 5 圈进站换硬胎。人机模式默认对手也是 Vector。

Windows 双击 [AIF1-Play.cmd](AIF1-Play.cmd) 选 4，可实时观看三位车手驾驶统一规格车跑 12 圈日常赛。下面两条命令分别跑上海 12 圈和八站单圈换位赛。

```powershell
python -X utf8 tracks/race.py --legacy-guided --mode short --track shanghai tracks/drivers/attack.py tracks/drivers/pace.py tracks/drivers/vector.py
python -X utf8 tracks/league.py tracks/drivers/attack.py tracks/drivers/pace.py tracks/drivers/vector.py --workers 3
```

### 用 Nova 跑换位赛

[Nova](tracks/drivers/nova.cpp) 是可选的 C++17 车手。它在首帧按整圈曲率和不同抓地力规划走线与制动点，在正常行驶时向前试跑 3.3 秒，按出弯速度、滑胎和越界风险选择动作。12 圈赛中，统一规格车通常在第 5 圈由中性胎换硬胎。[Nova N2](tracks/designs/nova.json) 的轮胎磨损较快，计划在第 4、8 圈换硬胎。

在仓库根目录用 g++ 编译。相对路径可以避开部分 MinGW 版本对中文目录的限制。下方两场测试分别是统一规格车对阵 Vector 的八站单圈换位赛，以及 Vector 驾驶 Astra、Nova 驾驶 N2 的巴塞罗那 12 圈赛。交换发车位时要同时交换两份 `--car` 和两位车手的顺序。

```powershell
New-Item -ItemType Directory -Force tmp | Out-Null
g++ -std=c++17 -O2 -static -s tracks/drivers/nova.cpp -o tmp/nova.exe
python -X utf8 tracks/league.py tmp/nova.exe tracks/drivers/vector.py --workers 2
python -X utf8 tracks/race.py --legacy-guided --mode short --track barcelona --car tracks/designs/astra.json --car tracks/designs/nova.json tracks/drivers/vector.py tmp/nova.exe
```

![巴库站 UHD 跟车视角，右下角为车速与能量，左下角为路线和下一道检查门](docs/baku-hud.jpg)

## 自选赛道和赛制

在项目根目录运行以下命令，可指定赛道和赛制。

```powershell
python -X utf8 tracks/race.py --track shanghai
python -X utf8 tracks/race.py --track monaco --mode short
```

每条命令输出一行 JSON。查看 `stats.cars` 的完赛时间、圈数和旗语，查看 `bots` 的耗时和故障。回放保存在 `tracks/runs/`。复制结果中的 `replay` 路径执行 `python -X utf8 tracks/verify.py "回放路径"`。程序正常退出的车手也可能收到黑旗。

| 想做什么 | 从这里开始 |
| --- | --- |
| 写 AI 车手 | [选手协议](tracks/PROTOCOL.md) · [Grip-20 物理与雨战](tracks/GRIP20.md) · [Python 示例](tracks/drivers/free.py) · [AI 指令](tracks/DIRECT.md) |
| 比较策略 | [八站换位赛](tracks/README.md) · [轮胎、进站与大奖赛](tracks/GP.md) |
| 改车和调校 | [造车手册](CONSTRUCTOR.md) · [三份预设](tracks/designs) · [设计趋同实验](tracks/CONVERGENCE.md) |
| 办赛和计分 | [资格天梯与杯赛](tracks/LADDER.md) · [赛道目录](tracks/circuits.json) |
| 键盘或手柄驾驶 | [操作说明](tracks/README.md#手柄与键盘) · [HD 赛道](circuit-hd/README.md) |

单场默认 `sprint` 一圈，天梯采用 `short` 12 圈，杯赛采用 `gp` 全程。正赛须使用两种干胎配方，满足[湿地豁免条件](tracks/PROTOCOL.md#动态雨战-surface-3)的车辆除外。每步 CPU 预算为首步 1000 ms、后续 10 ms，整场预算按模式区分，见 [budget.py](tracks/arena/budget.py)。排名仅在本地账本中计算。

## 造车和天梯

安装 Go 1.22+，确保 Go 和 Python 都在 PATH 中。下面用新的 `demo.db` 跑一个天梯周末。已报名的队伍可从 `ladder next` 继续。Linux 下编译产物为 `./aif1`。

```powershell
go build -trimpath ./cmd/aif1
./aif1.exe build --db demo.db --team Nova --preset astra
./aif1.exe build --db demo.db --team Lynx --preset apex
./aif1.exe ladder register --db demo.db --team Nova --driver tracks/drivers/free.py
./aif1.exe ladder register --db demo.db --team Lynx --driver tracks/drivers/feedback.py
./aif1.exe ladder next --db demo.db
./aif1.exe ladder run --db demo.db --count 1
./aif1.exe ladder board --db demo.db
./aif1.exe ladder audit --db demo.db
```

默认账本为 `tracks/runs/constructors.sqlite3`。车手快照保存在数据库中，赛事回放放在同名 `.races` 目录，备份时需要一并保留。Windows 上运行 `python -X utf8 tracks/pack_constructor.py` 可生成独立的无图形参赛包，打包前先编译 CLI。

## Meow 排位 CLI

在根目录运行 `python -X utf8 rank_cli.py --help` 或 `aif1 rank --help`。[Meow 接入说明](tracks/MEOW.md)包含本地报名、试跑、查询和导出回放的命令。线上赛车项目需要 Meow 服务端开通。下面的命令只使用本机裁判。

```sh
python -X utf8 rank_cli.py --local test tracks/drivers/nova.cpp --design tracks/designs/nova.json --opp ai:aif1:vector --track shanghai -o nova.json.gz
python -X utf8 tracks/verify.py nova.json.gz
```

## 观赛和驾驶

回放底栏可以切换五种视角。用「全图」看车群分布，用「三维」看赛道，用「跟车」稳定跟随当前车手。跟车时点顶部「赛车线」开关半透明箭头，点「遥测」查看踏板、目标走线、轮胎温度和寿命。

### 导出回放与拍摄

顶部「导出回放」保存整场 `.json.gz`，包括车手、动作、轨迹、遥测和已有成绩。实时比赛会先暂停，未完赛的文件带有 `partial: true`，可从发车回看到暂停点。要拍真人比赛，先导出，再双击新版 `AIF1-UHD.html` 导入。顶部 GLB 和 JSON 仍分别下载赛道模型和赛道数据。

1. 拖动进度条或用「精彩片段」找攻防、碰撞和进站，点「拍摄」。默认从当前位置取 6 秒。点「入点」「出点」读取播放头，也可直接输入比赛秒数。
2. 选主车、机位和速度。低位追车跟随赛车实际行驶方向，双车攻防按片段中点锁定附近对手，找不到近车时跟拍主车。弯道摇摄以片段中点设固定机位，建议取过弯前后 1～3 秒。环绕跟拍从车侧绕过车尾，高空推进适合起步。
3. 单段直接「预览」或「导出 MP4」。多段逐个点「加入镜头」，列表有内容时只按列表顺序输出。点列表行可载入参数做新镜头，× 移除。再点「导出回放」可把镜头表随比赛一起保存，重新导入后打开拍摄台继续剪辑。
4. MP4 为 16∶9 无声净画面，支持 720p、1080p、4K 和 30/60 fps，取决于浏览器 H.264 编码能力。导出按比赛时间逐帧插值，播放卡顿不会跳过输出帧。长片（≥60 秒）在支持文件选择器的浏览器中直接写盘，其他情况编码结果会占用内存。停止导出可点「停止」或按 Esc。

离线自由运镜时按 H 隐藏界面和示范线，空格播放或暂停，H 或 Esc 恢复。手动拖动相机的动作不会录入镜头表。固定机位可能被桥梁、护栏或建筑遮挡，先预览再调整入点和出点。整场 GP 按原文件的快照间隔插值，需要逐步快照时可先运行 `python -X utf8 tracks/verify.py --expand 完赛.json.gz 展开.json.gz`。

视频封装使用 [Mediabunny 1.66.7](https://github.com/Vanilagy/mediabunny/tree/v1.66.7)（MPL-2.0），离线包内含许可和源码地址。浏览器回归测试运行 `node tracks/test-director.mjs AIF1-UHD.html`。

跟车和环绕视角共用右下角仪表。车速和 ERS 来自回放，蓝色表示制动回收，黄色表示释放。带 gear 和 rpm 的回放使用物理挡位与转速，旧回放按车速估算。可用 `?track=shanghai&view=free&driver=Vector` 指定离线回放打开时的赛道、视角和车手。

| 回放视角 | 操作 |
| --- | --- |
| 跟车 | 镜头沿赛车实际行驶方向保持固定距离，侧滑时可看到车头偏转。单站回放和导入的录像默认使用此视角。 |
| 自由（赛道自由） | 默认跟随选中的车，过弯时保持观察方向。左键拖动环绕，滚轮缩放，点排名榜换车。按 F 或点左下角切换跟随，右键平移可脱离。离线回放中用 WASD 移动、Q 下降、E 上升、Shift 加速。双击复位并重新跟随。 |
| 环绕（跟车自由） | 左键拖动绕车，滚轮调节距离，双击复位。切换车手或拖动时间轴时保留相对角度和距离。 |

新版回放可从「精彩片段」跳到攻防、进站或出站。玩家按油门配合 Shift 或手柄 A / × 用电，直道追近时亮起「超车就绪」。转向和加速共享抓地，提前刹车可以更快恢复出弯动力。规则和遥测见[选手协议](tracks/PROTOCOL.md#直道与超车)。

本地独立构建可指定新文件名，已有同名文件会保留。默认构建[九站 UHD](circuit-hd/README.md#uhd)，可用 `--standard` 显式选择四站兼容页面。用 `npm run build:race -- --fuhd` 构建[九站 FUHD](circuit-hd/README.md#fuhd)，双击 `AIF1-FUHD.html` 默认进入流畅模式。准备静态服务器时使用[分场次站点包](docs/arena-web.md#静态回放站点)。

```powershell
npm run build:race -- --output AIF1-Vector.html
npm run build:race -- --hd --output AIF1-Vector-HD.html
npm run build:race -- --uhd --output AIF1-Vector-UHD.html
```

从源码构建需要 Node.js 24、npm、本机 Chrome 和 WebGL 2。首次构建会导出三台车模，跑九场三车 12 圈比赛并复算，再生成可用 Chrome 或 Edge 离线打开的 `AIF1-UHD.html`。只需车库和造车工作台时可用 `npm run build:cars` 代替 `npm run build:race`。

```powershell
npm ci --ignore-scripts
npm run build:race
python -X utf8 tracks/race.py --mode short --humans 1
```

Windows 也可双击 [AIF1-Play.cmd](AIF1-Play.cmd) 进入单圈观赛、人机、双人分屏或 12 圈日常赛。使用 [AIF1-Design.cmd](AIF1-Design.cmd) 打开造车工作台。服务仅在本机运行，按 Ctrl+C 停止。

- `npm start` 打开[车库服务](http://127.0.0.1:5173/)，可切换涂装和下载车模。`npm run pack:show` 将车库打包成离线 `AIF1-Garage-25.html`。在线和离线车库都优先使用本地 PNG，缺图的车队自动使用配色和车号。方向键切换涂装，点击「素车」卸下贴图，「下载 GLB」导出当前状态。
- `node pack-show.mjs adachi.html --autumn` 生成 [adachi 00 秋日车库](docs/garage.md#adachi-00-秋日车库)。可以直接看枫叶版，或选取本地 PNG，导出 Meow 侧箱 WebP 和独立回放用的 GLB。
- `npm run build:race -- --hd` 生成高清版。复用先前打印的回放目录可追加 `--replays tmp/viewer-日期时间/short`，九站包需要目录内有八站的 `回放/*.json.gz`，巴库回放缺失时自动生成。只提供原四站回放时仍可构建五站包。同名 HTML 会拒绝覆盖，另存可用 `--output AIF1-Tracks-next.html`。
- 源码不携带历史 ZIP、可执行文件、离线 HTML、车队账本或本地角色图。已有 GLB 会保留，打包前请确认其来源。

## 本地验证

```powershell
go test ./...
go build -trimpath ./cmd/aif1
python -X utf8 -m unittest discover -s tracks -v
npm run test:tracks
npm test
npm run test:studio
node tracks/test-camera.mjs
node tracks/test-cockpit.mjs AIF1-UHD.html
node circuit-hd/test-view.mjs AIF1-UHD.html
node tracks/test-live.mjs AIF1-UHD.html short
```

图形测试需要先执行上面的安装和构建步骤。详见[完整换位赛复现流程](tracks/README.md#复现与核验)和 [GitHub Actions 配置](.github/workflows/ci.yml)。

## 车模与尺寸

车库的 25 款涂装和素车共用一套几何。车号为项目内的美术编号。每个 GLB 独立内嵌材质和贴图，可直接导入支持 glTF 2.0 的工具。原点在地平面，单位为米，+Y 向上，+Z 指向车头，+X 指向车手左侧。模型包围盒实测长 5.394 m、宽 1.881 m、 高 1.099 m，包含轮胎。按前后轮心计算轴距约 3.400 m。每台 178,470 个三角形，适合近景预览。

- [car.js](car.js) 的 `createCar()` 返回独立的 `car` 和异步 `setLivery(key)`。传入 [liveries.js](liveries.js) 中的任一键即可换装，传入 `null` 卸下贴图，保留车辆位置和相机。底模在 [assets](assets)。可选角色版的[提示词](PROMPTS.md)仅作制作记录。
- 车轮节点为 WHEEL_LF、WHEEL_RF、WHEEL_LR、WHEEL_RR。另保留 STEER_BASE、WING_REAR_1/2 和 FRONTWINGMOVING 系列节点。车模没有搭载动力学或自动驾驶系统。

## FIA 规则基准

截至 2026-12-13，按 [FIA 发布目录](https://www.fia.com/regulation/category/110/technical-regulations) 中 2026-12-10 发布的 [2027 赛季 Section C 第 5 版](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf) 整理。车辆为单座、开放式车轮、配 Halo 的概念车。下列条文用于建模和后续玩法参考。

| 项目 | 规则摘要 | 条文 |
| --- | --- | --- |
| 基本尺寸 | 规定检查状态下，轴距不超过 3400 mm。车身受限部件距中心面每侧不超过 950 mm。轮胎、轮辋及 C10.7.6 指定附件例外。外形还受各部件参考体积约束，表前所列长宽高是模型测量值。 | [C2.3、C2.4](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=12) |
| 空气动力学 | 前后翼可按规定在弯道和直道位置间调节。 | [C3.10.10](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=38)、[C3.11.6](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=43) |
| 最低质量 | 排位赛、冲刺排位赛为 726 kg 加标称轮胎质量，其他场次为 724 kg 加标称轮胎质量。高温危险等附加条款另计。 | [C4.1](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=66) |
| 动力 | 1.6 L 四冲程 90° V6 与 ERS-K 混合动力。ERS-K 直流电功率绝对值上限 375 kW，推进功率另受车速、赛段和模式约束。 | [C5.1](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=69)、[C5.2.7–8](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=72) |
| 传动 | 仅后轮驱动，8 个前进挡。 | [C9.1](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=109)、[C9.6](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=115) |
| 轮辋 | 前后轮辋的轮胎安装宽度分别为 315 ± 0.5 mm、401.3 ± 0.5 mm。 | [C10.7.2](https://www.fia.com/system/files/documents/fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf#page=124) |

这是一套以 2026 概念车为基础的可视化资产，未进行 FIA 全部参考体积、结构或安全合规验证。翼片和曲面接缝处可见局部图案拉伸，可选角色版左右车身的人像为镜像，文字与车号单独处理。

## 来源与许可

- [Qvist Designs](https://qvistdesigns.framer.website/) 的 F1 2026 concept (polygon model) 与 [DeX 的 AM26 方向盘](https://skfb.ly/pKNCK) 均采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[LibreCorsa 署名与改动记录](https://github.com/librecorsa/librecorsa/blob/a9ef3d93f981cf2aa95507082cbefa3990ac34df/CREDITS.md) 说明其完成单位调整、减面、部件拆分及方向盘组合。本项目使用其[车模文件](https://librecorsa.org/cars/f12026/model/f12026.glb)，补充 UV、轮胎标记、材质与三套涂装。没有复用其模拟器代码。
- 最初三名角色原案均署名 [ZipZipPipe](https://space.bilibili.com/4168597)。原始参考图、角色贴图、概念图及对应车模仅保留在本地。[蓝色大肥鱼的授权说明](https://xn--pssy23gqgbz2d718b.com/about) 及三幅作品记录均未确认公开改编或商用授权。新增角色来源与本地壁纸导出见[制作记录](docs/garage.md)。三维底模许可不覆盖角色图。公开发布前应另行核实授权。
- 三维渲染和导出使用 [Three.js](https://github.com/mrdoob/three.js)（MIT），其内含的 [meshoptimizer](https://github.com/zeux/meshoptimizer) 解码器采用 MIT。测试使用 [Playwright Core](https://github.com/microsoft/playwright)（Apache-2.0）。
- [赛道数据与裁判来源](tracks/README.md#来源) 分别保留了 [f1-circuits](tracks/source/LICENSE.md) 和 [meow-ai-arena](tracks/arena/LICENSE) 的 MIT 许可。本项目原创部分采用仓库的 [Apache-2.0](LICENSE) 许可，第三方材料适用各自的许可。
