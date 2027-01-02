# Arena 网页关系与 AIF1 接入位置

## AIF1 上线范围

- 站方决定发布形式。观赛使用 Meow 内嵌播放器，独立 FUHD 仅保留在开发和对照工具中。
- [日常天梯](../tracks/LADDER.md)采用 Grip-20，每次匹配包括排位和 12 圈正赛，最多 22 车。历史物理版本用于对照，各版本成绩分开。
- [独立 FP](../tracks/MEOW.md#grip-20-练习和正式提交)不写入天梯。保留[真人驾驶](../tracks/README.md#手柄与键盘)的键盘和手柄入口。现有 FP 通过本地 CLI 运行，真人驾驶使用本地驾驶页面。站方接入时分别提供入口，静态赛季快照本身只提供展示与回放。
- 车库和观赛统一使用 LC26，车衣采用 AI 娘和有素材的社区款。部署时由站方提供获准使用的素材，保留作者署名。

2026-12-14 依据公开 HTML、页面直接引用的 JS 和[项目列表](https://arena.meowllm.top/api/rank/games)核对。下面的路径均相对于 `https://arena.meowllm.top`。图中实线表示页面跳转，虚线表示脚本复用，框内列出的功能留在本页。

## 1. 页面之间怎么走

```mermaid
flowchart TD
  Home["节目首页 /"] --> E8
  Home --> E13
  Home --> Hall
  subgraph Episodes["节目区"]
    E8["/ep8/ · 成绩、选手、精选回放"] --> Play["play.html · 人机"]
    E8 --> Watch["watch.html · Bot 对战"]
    E8 --> Replay["replay.html · 节目回放"]
    E8 --> Source["source.html · 选手源码"]
    Source --> Play
    Play -.-> Arena["arena-page · 节目播放器"]
    Watch -.-> Arena
    Replay -.-> Arena
    E13["/ep13/ · 训练专题"]
  end
  E8 --> Board
  E13 --> Board
  subgraph Ranking["排位区"]
    Hall["/rank/ · 项目大厅"] --> Board["/rank/soccer/ · 总榜"]
    Hall --> Studio["studio.html · 写 Bot"]
    Hall --> Guide["guide.html · 指引"]
    Hall --> Other["/rank/boomerang/ · 另一项目"]
    Board -->|"选手行或实力尺"| Bot["bot.html · 选手档案"]
    Board -->|"对局号回车"| Match["m.html · 单局复盘"]
    Bot -->|"对局记录"| Match
    Match -->|"重打入口"| Studio
    Match -.-> Stage["stage · 排位播放器"]
    Studio -.-> Stage
    Board -->|"公共导航"| Forum["/rank/forum/ · 跨项目讨论"]
  end
```

[第 8 期](https://arena.meowllm.top/ep8/)与[第 13 期](https://arena.meowllm.top/ep13/)各自保留节目成绩，都指向[足球排位总榜](https://arena.meowllm.top/rank/soccer/)。项目列表中的足球 ID 为 `soccer_2v2`，当前 `play_page` 指向 `/ep13/play.html`。节目期号、排位路径名和后端项目 ID 要分别配置。

### 同页嵌套与独立地址

| 所在页 | 页内区域及切换 | 点击后离开本页的目标 |
| --- | --- | --- |
| 第 8 期 | 成绩区切换团队榜、个人榜，选手区切换程序组，精选区筛选场次。三组标签互相独立 | `play.html#me=…&bots=…`、`watch.html#bots=…`、`source.html#选手ID`、`replay.html#f=场次ID` |
| 排位大厅 | 多个项目卡片，各自展示榜单摘要和入口 | 同级项目的总榜、编辑器、指引及选手档案 |
| 足球总榜 | 评测状态、个人排名、全景实力尺、可折叠的前十交手矩阵、搜索、可排序表格、加载更多 | `bot.html#选手ID` 或 `m.html#对局ID` |
| 选手档案 | 实力曲线、版本、邻近选手交手矩阵、对局记录。`#me` 与其他选手共用模板 | 对局记录进入 `m.html#对局ID` |
| 单局复盘 | 回放、技术统计、关键时刻 | 可用时通过 `studio.html#rematch=对局ID` 带回编辑器 |
| 编辑器 | 源码、试跑、试跑回放、提交入口 | 共用项目导航可去总榜、我的 Bot、讨论和指引 |

排位导航按当前项目生成。切换项目时，编辑器和指引保留页面类型，`bot.html#me` 保留自己的档案入口，其他选手档案及单局页回到目标项目总榜。讨论区使用公共路径 `/rank/forum/`。

## 2. 从页面定位 JS

先看对应 HTML 的 `script[src]`，再顺着模块的 `import` 查共享代码。下列链接是本次取到的构建版本，部署更新后应从 HTML 重新找文件名。表中搜索词用于定位压缩代码，不依赖压缩后的函数名。

| 入口或模块 | 可直接搜索的词 | 负责的逻辑 |
| --- | --- | --- |
| [ep8_index](https://arena.meowllm.top/assets/ep8_index-53RyOnmO.js) | `boardtable`、`dataset.b`、`dataset.g`、`dataset.t` | 更新成绩表、选手卡与精选回放三个区域，生成跨页链接 |
| [play](https://arena.meowllm.top/assets/ep8_play-CcH2r0Sd.js) / [watch](https://arena.meowllm.top/assets/ep8_watch-DxQcJ6p_.js) / [replay](https://arena.meowllm.top/assets/ep8_replay-DFLKtqx7.js) → [arena-page](https://arena.meowllm.top/assets/arena-page-B-u-tAP_.js) | `location.hash`、`replay.html#r=`、`watch.html#bots=` | 三个入口传不同模式，共用参数读取和比赛界面。精选回放 ID 与分享回放码分开处理 |
| [ep8_source](https://arena.meowllm.top/assets/ep8_source-DfHWkfEo.js) → [source-viewer](https://arena.meowllm.top/assets/source-viewer-DmoH6Qa3.js) | `hashchange`、`defaultId` | 切换选手源码，保留可分享地址 |
| [rank_index](https://arena.meowllm.top/assets/rank_index-Dtt5rJIB.js) → [排位 kit](https://arena.meowllm.top/assets/kit-C2WrcgLE.js) | `routes.board`、`soccer_2v2`、`botHref`、`matchHref`、`parseReplay` | 大厅生成卡片，kit 提供项目配置、路由、导航、请求和回放解析。另一个同名 kit 属于站点通用界面 |
| [board](https://arena.meowllm.top/assets/board-DQkD4C1a.js) | `pano`、`top-mx`、`dataset.sort`、`page_size`、`intervalMs` | 首批 200 条，支持翻页追加和服务端搜索。交手矩阵首次展开请求前十。榜单首批与评测状态分别配置 60 秒和 45 秒刷新间隔 |
| [bot](https://arena.meowllm.top/assets/bot-ByV3-rKe.js) | `nearby_matrix`、`version_id`、`match_id` | 选手档案、邻近交手、版本与比赛链接 |
| [match](https://arena.meowllm.top/assets/match-B1SBiRea.js) / [studio](https://arena.meowllm.top/assets/studio-CDv9rFXi.js) → [stage](https://arena.meowllm.top/assets/stage-DVKqOhg-.js) | `matchReplay`、`rematch`、`loadView3D`、`mode2d` | 单局页分别加载成绩和回放，编辑器加载规格与对手。两处复用排位播放界面 |
| [soccer-stats](https://arena.meowllm.top/assets/soccer-stats-B2gOOxPb.js) | `goal_diff_pg`、`possession_pct` | 足球专用统计，供总榜、档案与单局页使用 |
| [guide](https://arena.meowllm.top/assets/guide-CL8tsq-F.js) / [forum](https://arena.meowllm.top/assets/rank_forum_index-CUvvsY2b.js) | `template`、`limits` / `games`、`cats` | 项目指引与跨项目讨论各有入口 |

## 3. 在 AIF1 中接入

### Meow 站内接入

[组件](../tracks/aif1-arena.js)使用普通外部脚本。将 `aif1-arena.js` 与 `aif1-3d/` 目录并排部署，后者包含项目现有 Three.js 运行库、赛车底盘和八站赛道数据。服务器应将 `.js` 和 `.mjs` 作为 JavaScript 模块返回。下面的 `/rank/aif1/` 和 `/ep-aif1/` 为建议路径，由站方确定。保留原有 Meow 样式、顶栏初始化与账号逻辑。

当排位页的 `boardLabel` 为 `AIF1 · 12 车天梯` 时，点新年标语旁的光标会加载 `aif1-3d/arena-newyear.js`。默认在浏览器合成音乐。要配合指定音轨，可在主脚本上设置 `data-new-year-audio="/music/newyear.m4a"`，或在组件上设置 `panel.newYearAudio`。音轨由站方单独提供，导出程序不会收集本地音乐。动画按 128 BPM、首拍 0.445 秒编排。

**公共入口**放在站方公共模板中，每页引入一次。已有项目页无需增设 AIF1 内容容器。

```html
<script defer src="/assets/aif1-arena.js" data-rank-base="/rank/aif1/" data-episode-url="/ep-aif1/"></script>
```

- 在 `#rk-hdr .rk-gsw` 追加与足球、回旋镖同级的 AIF1。一旦顶栏重建，再检查入口是否缺失。站方已有相同 `data-game="aif1"` 时复用该节点。
- 在 AIF1 排位路径下，项目与主导航按地址标记选中，保留公共讨论、节目网站、主题按钮、账号菜单和事件处理。其他项目切换到 AIF1 时，写 Bot、新手指引和我的 Bot 保留对应位置，其他档案及对局回到总榜。
- 在节目区的 `.mw-header .mw-nav` 中加入节目链接。没有确定期号时可省去 `data-episode-url`，原有导航仍由站方负责。

**AIF1 内容**放进站方页面的 `main#page`。每页只放一个对应视图，避免同时加载足球榜单等也会重写该容器的页面脚本。

| 站方 URL 示例 | 内容容器 |
| --- | --- |
| `/rank/aif1/` | `<aif1-arena view="rank" src="/season.json"></aif1-arena>` |
| `/rank/aif1/bot.html#me` 或 `#车队ID` | `<aif1-arena view="bot" src="/season.json"></aif1-arena>` |
| `/rank/aif1/m.html#场次ID` | `<aif1-arena view="match" src="/season.json"></aif1-arena>` |
| `/rank/aif1/studio.html` | `<aif1-arena view="studio" src="/season.json"></aif1-arena>`，由站方接入试跑和提交 |
| `/rank/aif1/guide.html` | `<aif1-arena view="guide"></aif1-arena>` |
| `/ep-aif1/` | `<aif1-arena view="episode" src="/season.json"></aif1-arena>` |

站方仍需提供这些路由、注册项目并接入真实数据。公共入口脚本只处理导航，不会创建后端项目、替换登录会话或发起提交。原生顶栏适配依赖本次核对的 DOM 结构，站方改版后需要重新验证选择器。

### 本地预览

只有在没有 Meow 顶栏的预览页才使用 `data-shell="meow"`。预览沿用同一组导航，头像显示示例队名首字母。写 Bot 可编辑、打开和下载 Python 草稿，提供 `templates.cpp` 后可切换 C++。点击节目网站回到本地节目页，足球、回旋镖和讨论指向公开站点。

```html
<script src="/aif1-arena.js" data-view="rank" data-shell="meow" data-router="aif1" data-src="/season.json"></script>
```

单页入口的地址片段为 `#aif1/episode`、`#aif1/featured`、`#aif1/rank`、`#aif1/bot/me`、`#aif1/bot/车队ID`、`#aif1/races` 和 `#aif1/match/场次ID`。同一份数据传给节目页和总榜，两页分别显示。浏览器前进、后退和刷新均可保留页面位置。每个网页只给一个实例分配该路由前缀。

**自定义路由**时移除 `data-router`，通过 `links` 覆盖目标。档案和单局读取 `#me`、`#车队ID` 或 `#场次ID`，亦可通过 `item` 明确指定。已用自定义元素的页面可直接给 `panel.data` 赋值。未配置路由和目标链接时，按钮在当前组件内切换，不改宿主 URL。

```js
const panel = document.querySelector('aif1-arena')
panel.data = {
  ...snapshot,
  links: {
    episode: '/ep-aif1/', rank: '/rank/aif1/', bot: '/rank/aif1/bot.html',
    match: '/rank/aif1/m.html', studio: '/rank/aif1/studio.html',
    guide: '/rank/aif1/guide.html', forum: '/rank/forum/'
  }
}
```

| 公开字段 | 页面行为 |
| --- | --- |
| `result`、`featured`、`layouts` | 节目赛果与内嵌的 2D / 3D 回放。提供 `featured` 时直接播放这场记录 |
| `board.standings` 或 `entries` | 车队名、版本、名次和实力分。稳定 ID 优先取 `bot_id`，本地账本使用队名。可排序、搜索，每批展示 200 行 |
| `board.poles`、`reliability`、`peak_kmh` | 现役版本杆位数、完赛率与极速，直接使用天梯统计 |
| `events[].id / track / cars` | 赛历、档案、单局成绩与交手矩阵。矩阵只比较双方现役版本，按对手查看的历史记录保留对手版本。按车队 ID 关联，按场次 ID 回车直达复盘 |
| `events[].playback` | 该场的共享时间轴与赛车姿态数据。没有回放时只显示裁判成绩 |
| `events[].records` | 按过线顺序保留单圈纪录，另记本场最快的全程纪录。每条含 `kind`（`lap` 或 `race`）、发车席位 `seat`、圈数 `lap`、起点和过线秒数 `start/time`、官方成绩 `elapsed`、可选提升秒数 `gain` 和是否仍保持 `current` |
| `links.play / battle / submit / rules` | 可选的人机、Bot 对战、提交和规则入口，未配置则隐藏 |

### 纪录判定

用同一账本的完整天梯榜单、按结算顺序排列的赛历和 `--replays` 导出。仅在榜单场次数与赛历长度一致时计算。纪录范围限该账本，按赛道、物理版本、规则和赛制分开，总用时还要求规定圈数相同。试跑、精选节目和无回放的榜单不生成纪录。每个类别的首次有效成绩建立基准，之后须严格更快，计时比较精确到微秒。纪录不影响积分。

仅采纳正式分类且状态为 OK 的车手。单圈要求连续过线、该圈没有新增赛道界限违规或判罚。全程要求跑满规定圈数，按最后过线时间加罚时和完赛修正比较。被套圈车手可以创造单圈纪录。紫色 WR 表示仍保持，浅紫色保留历史成绩。点击单圈纪录定位到起圈前 3 秒，点击总用时纪录定位到冲线前 10 秒，并跟随对应车手。

### 四个页面的布局和交互

页面布局依据 [Meow 排位样式](https://arena.meowllm.top/assets/kit-UpCQFftX.css)、[Studio 样式](https://arena.meowllm.top/assets/studio-yfeb0DhT.css)和[播放器样式](https://arena.meowllm.top/assets/stage-DRPsQNXG.css)核对。上面的 JS 索引列出对应行为。组件在 Shadow DOM 中实现，继承站方主题变量，不依赖线上构建文件名。

- **排位总榜**按标题、状态、个人排位与编辑入口、实力尺、交手矩阵、搜索和榜单排列。可整行点击或按 Enter 打开档案。站方提供 `p99_step_ms` 时显示该指标。本地赛历只保留单场汇总，因此单独标明最高单场 p99。
- **写 Bot**左侧代码区支持语言切换、行号、着色、模板恢复、文件读写和浏览器本机草稿。右侧显示赛道舞台与诊断。桌面可拖动中间分隔条，手机切换代码、舞台、诊断。Ctrl + S 下载，Ctrl + Enter 试跑，Ctrl + Shift + Enter 请求确认提交。无服务时只展示存档与本地命令。
- **我的 Bot**把技术统计、交手明细放在版本历史之前。按时间和按对手可切换，现役对手与旧版记录分开。曲线和版本列表在宽屏并列。悬停曲线显示对应场次及分数。
- **对局复盘**左侧是 16:9 舞台和进度控制，右侧是名次、步时、关键时刻和重打入口。空格播放或暂停，左右箭头切换采样帧。支持复制对局号、分享链接、导出 PNG 战报和脱敏回放。重打会把对手、赛道、种子带入 Studio，需主动试跑。

### 导出脱敏回放

「导出回放」在浏览器内把当前比赛转成 `.json.gz`，用 `AIF1-UHD.html` 顶部的导入按钮打开，可以换视角、看赛道图和拍视频。文件只有位置、速度、车身朝向、旗语、圈速、成绩、罚时、轮胎配方与圈龄、进站次数和可见车损。调校、踏板与转向、悬挂与气动、胎温与余量、电量、进站预约和种子都不写入，播放器里的档位和转速按车速估算。这种文件不能用于复算，`header.redacted` 为 1。

字段由 `aif1-arena.js` 和 `tracks/replay_share.py` 中相同的 `SHARED` 白名单决定，新增遥测默认不导出。加字段前先确认对手在比赛中本来就能看到它，并同时改两处。

[东京站 CLI](../tokyo-cli/README.md#下载回放) 下载同样格式的文件，由站方服务器提供以下两个接口。CLI 遇到没有 `redacted` 标记、含调校或含动作记录的文件会拒绝保存。

| 接口 | 权限 | 返回 |
| --- | --- | --- |
| `GET /api/rank/matches/{id}/replay` | 公开 | 脱敏回放 `.json.gz` |
| `GET /api/rank/test-games/{id}/replay` | 试跑本人 | 脱敏回放 `.json.gz` |

两个接口都返回 `replay_share.write(playback, path)` 写出的文件。`playback` 是 `arena_export.project()` 的结果，压缩过的也可以。只有原始录像时运行 `python -X utf8 tracks/replay_share.py 原始录像.json.gz 新文件.json.gz`。每场生成一次后直接发送文件，不要把原始录像或网页用的完整遥测接到这两个接口。没有回放返回 404，比赛未结束返回 409。

### 内嵌 3D 与剧场模式

试跑、对局复盘和精选回放共用同一个播放器。画面按钮切换 2D 俯视与 WebGL 2 渲染。新快照默认尝试 3D，浏览器用 `rk_aif1_view` 记录上次选择。资源加载失败时保留可操作的 2D 画面，可以点击 3D 重试。

点击车手名切换焦点，3D 支持跟车、环绕、自由、航拍。环绕随车头转向，自由以固定观察方向跟随车手，适合观察过弯和并排攻防。两种视角都可拖动旋转、滚轮缩放、双击复位。总榜有回放数据时可直接打开最近一场，赛道缩略图和 2D 回放用橙、蓝、金标出三个赛段。点击剧场放大原舞台，按 Esc 或点击收起还原，不打开新页。画面切换、剧场和关键时刻共用相同的进度、倍速与播放状态。

Meow 内嵌播放器提供 2D、标准 3D、HD 和 UHD。3D 首次使用 UHD，像素预算上限为 3840 × 2160。浏览器记住画质和赛车线选择。旧版保存的 FUHD 选择回到 UHD。

2D 和 3D 赛车线按当前跟随车辆的速度与 Vector 标准抓地力下各段参考速度的差值变色。绿色表示有加速余量，黄色提示收油，红色提示制动。维修区引导段和缺少参考速度的旧数据沿用预设颜色。跟车时显示速度、名次、圈数、旗语和未执行的罚时。遥测面板展示实际踏板、制动力、能量、走线、转向、轮胎、四轮载荷及圈速。裁判列表按时间列出旗语、判罚和进站执行罚时的记录。点击带有车手的判罚会定位并跟车，最终成绩使用裁判结算后的时间。

站方试跑回调需返回对应场次的 `event.playback` 与 `layout`。字段由 `arena_export.project` 产生，`track` 使用天梯目录中的赛道 ID，`frames` 每行为秒数与按发车顺序排列的累计里程。`poses[帧][车手]` 按 `poseKeys` 提供横向位置、速度、转向、进站状态等。`pitLane` 和 `designs` 为可选渲染参数。旧数据缺少姿态时仅能根据里程估算中心线上的运动。三维赛车按席位着色，不依赖私有角色贴图。

### 本机试跑

在完整演示包中运行 `AIF1-Arena.cmd`，或在仓库根目录执行以下命令。需要 Python 3.10+ 和支持 C++17 的 g++ 或 clang++，内置对手也有 C++ 车手。双击离线 HTML 只播放存档。

```powershell
python -X utf8 tracks/arena_local.py --review --open
```

源码预览统一从 `dist/Meow/site` 读取赛季、回放和车衣。首次使用先按下方示例导出站点，安装仓库锁定的前端依赖。每次启动会用当前源码重新构建临时页面，修改源码后重启即可。显式传入网站目录时原样运行该导出包，便于复查旧版本。

本地服务仅绑定 127.0.0.1，默认端口 8766。试跑为演示车队 apex-reserve 新建临时账本，执行准入、单车排位、按排位结果发车、12 圈比赛及动作复算。种子控制对手抽取，赛道决定原裁判使用的赛道编号。试跑不计入已导出的排行榜。Ctrl+C 停止。

此服务**没有不可信程序沙箱**，只用于自己的电脑。默认仅运行内置车手和启动时 `--trust 路径` 指定的源码快照。启动器开启 `--review`，修改后的草稿须在本机终端按提示检查临时文件并输入 `RUN` 才会执行。不要运行陌生代码，不要将服务公开部署。站方使用自己的隔离执行环境与下方服务接口。

### 站方服务

在赋值 `panel.data` 之前将异步函数绑定到 `panel.services`。由宿主接入已经鉴权的服务，页面不接收密钥或直接执行源码。

| 方法 | 入参 | 返回内容 |
| --- | --- | --- |
| `run(payload, {signal})` | `source, language, opponent, track, seed, name, note`，同局重打另带 `rematch` | `{message, stderr, event, layout}`，event 和 layout 对应公开快照中的单个场次与赛道。stderr 只供当前会话显示 |
| `submit(payload, {signal})` | 用户确认后的代码和表单值 | `{message}`，服务端返回本次提交的状态 |
| `restore({botId, versionId}, {signal})` | 本人确认要换回的历史版本 | 含新出战版本的完整页面快照。未提供方法时隐藏换回操作 |

切页时组件中止本页等待。回调失败可抛出供用户查看的错误。草稿保存在当前浏览器的 localStorage，按用户 ID 或车队 ID 区分。API Token 管理由宿主提供 `links.tokens`，组件不保存令牌。

### 我的 Bot

参考[官网档案入口](https://arena.meowllm.top/rank/soccer/bot.html#me)与[公开脚本](https://arena.meowllm.top/assets/bot-ByV3-rKe.js)。`#me` 是当前用户的别名。由宿主在获得会话结果后为**当前实例**设置 `panel.data`。不要把私人信息、源码、凭证或用户身份写入共用快照。

- `me: null` 表示未登录，按需提供 `links.login`。已登录未提交用 `me: {bot:null}`，入口为 `links.studio`。
- 已有 Bot 用 `me: {bot:{id:'…'}}`，对应车队须在载入的榜单中。本地演示可用 `myId`。没有身份数据时隐藏个人入口。
- 当前版本取行内的 `version` 或 `version_no`。可选的 `versions[]` 提供 `version_no`、`version_id`、`state`、`queue_ahead`、`eta_sec`。最新提交尚未出战时独立展示，旧版战绩仍可查看。
- 在车队行提供 `rating_snapshots[]`，每项带 `version_id`、`games_played` 和 `rating`。同一版本至少两个采样点才画曲线。版本切换同步更新技术统计与参赛记录。页面顶部展示现役版本总览。
- 登录、提交、排队进度更新、版本换回和源码权限由站方服务处理。组件仅展示已提供的数据，未访问个人后台。站方可重新赋值或调用 `panel.reload()` 刷新数据地址。筛选、分页和交手统计均只覆盖已载入的记录。

#### 赛车设定与车衣

在「我的 Bot」点选车衣即可设为出战款。「进入 3D 车库」打开页内全屏 LC26 车库，点选正式车衣直接同步，点击「我的 Bot」返回。素车、无社区贴图的秋日版和临时上传的图片仅用于预览。独立打开的车库没有绑定 Bot。00 号在 Meow 使用 adachi，在车库对应 adachi-autumn。

构建前使用 Node.js 24 和 npm ci --ignore-scripts 安装锁定依赖。网页导出包含 aif1-3d/garage.js，需与同目录车衣一起提供。单文件预览内置车库。两种形式都使用仓库内的 S01 车衣和显式传入的素材，不额外扫描本机原画。

东京站按 Bot 保存车衣。登录后打开「我的 Bot → 赛车设定」，如果服务器尚无有效选择，车库会尝试补传当前浏览器保留的款式。换设备时优先使用服务器记录。回放中若已指定座位车衣，按回放显示，否则读取榜单记录。

自建站可接入 `panel.services.saveLivery({botId,livery})`，按已登录账号核验 Bot 归属并保存车衣键。保存失败时抛出异常或返回 `{ok:false}`，页面保留上次成功的出战款。站方将选择写入榜单或比赛的车衣字段后，其他观众才能看到。没有接入服务时只在当前浏览器生效。

「我的 Bot」的社区车衣包括 [Subitto（@Subittox）的 08 Yakumo 和 09 Saigyouji](s01.md)。两款从仓库内的模型读取侧箱剪影，使用独立键名 yakumo、saigyouji，保留原车号，与官方 MiMo、千问分开。选择、保存、车库、模型导出和回放均使用键名。

71 我心里危险的东西（`bokuyaba.webp`）、72 终将成为你（`bloom-into-you.webp`）、73 上伊那牡丹（`botan.webp`）、74 绫濑沙季（`saki.webp`）在名称下署名 Alpaca233114514。社区车衣不参与车队默认分配。四款均参照用户提供的图片重绘，成品侧箱贴图位于 `assets/community/`，站点、单文件预览和独立车库默认包含这四款。原图保留在本机。

45 Irréel（`irreel.webp`）署名 renellis-dev。黑白两条蛇沿车身绕行一周，在左前与右后互相衔尾，图案由 [fantasque.js](../itasha/fantasque.js) 程序绘制，使用单独的车身贴图布局。

00 安达与岛村（`adachi.webp`）署名 soyo174，插画 ©Moke Yuzuhara/Hitoma Iruma 2020。站点、单文件预览和[秋日车库](garage.md#adachi-00-秋日涂装)默认使用仓库内的双人版。可用 `--livery-art` 指定目录中的同名 WebP 覆盖。00 号使用独立的车身贴图布局，其他车衣沿用各自的布局。

Meow 的赛车侧视图与三维回放均保留空座舱。网页和单文件赛事预览共用车衣，动态车手仅在独立 FUHD 观赛器中显示。

本人档案按所选版本展示左视图。优先读取 `versions[].design`，现役版本也可用榜单行的 `design`。否则取该版最近一场可回放比赛的 `playback.designs`，按 `names` 匹配座位。重导出时会从回放头按造车字段白名单取出车名与最多 20 项参数。旧版设计如 [Apex 样例](../tracks/designs/apex.json) 缺少的四项调校使用 [grip-13 默认值](../tracks/PROTOCOL.md#grip-13-重心双车气流与-ers)。

车衣来自 [车库目录](../liveries.js)。本人的车衣优先采用站方提供的字段。站方没有记录时用当前浏览器保存的选择，接入 `saveLivery` 后首次打开「我的 Bot」会自动补传。站方可按座位设置 `playback.liveries[]` 或提供榜单行的 `livery`，如 `astra` 或 `gpt`。未指定时按车队 ID 分配。3D 使用车库贴图，2D 标记与图例使用同款配色，序号仍表示座位。个人对局默认跟拍本人，显式 `playback.focus` 优先。

本机可用 `npm run pack:garage` 生成车库，再给 `arena_export.py` 指定 `--livery-art AIF1-Garage.html`。导出器仅取烘焙车衣，保留车队图案及车号，不复制原画或执行车库脚本。使用旧侧箱文件或个人涂装时仍可指定 WebP 目录。

站点需更新整个 `aif1-3d/` 目录和主脚本。默认使用条纹与车号。制作本地预览可在 `arena_export.py` 命令中加 `--livery-art 目录`，目录中只放要打包的 `<车衣键>.webp` 侧箱图。站点按需加载图片，单文件预览内嵌图片。角色图的来源及发布限制见[车库说明](garage.md)。

有完整参数时，可切换到「气动模拟」调整前后翼、底板负荷与作用点、前轴配重、重心高度、离地间隙和增压释放。页面按 [Machine.forces](../tracks/constructor.py) 和 [physics.aero](../tracks/physics.py) 的平路工况计算，假定无损伤、未启用直道减阻。双车模式按同速和相对位置计算前后车的气流影响。差值以同速单车原设定为基准。

「保存到本机」按 Bot ID 和版本保存在浏览器当前来源下。当前版本在本机裁判试跑时通过 `payload.design` 传入排位和正赛，历史回放和线上报名不变。离线 HTML 与本机裁判网站的浏览器存储相互独立，可用「导出 JSON」将配置交给造车台或 `race.py --car`。试调车速与两车相对位置不会写入设计。

grip-13 回放的 `poses` 包含前后轴下压力、ERS 电量、放电和回收功率。`telemetry[帧][车手]` 在原有八项之后追加空气阻力、尾流强度、后车减阻强度和电机释放功率，旧回放可缺省这些字段。

### 导出与本地验证

在项目根目录使用同一账本、同一赛制的 [ladder board 与 ladder history](../tracks/LADDER.md) JSON。下例使用 PowerShell 7，输出文件选择新路径。本机车衣放在 `tmp/meow-wraps`，站点和单文件版一次生成。无图环境或公开打包时省略 `--livery-art tmp/meow-wraps`。默认本机源码预览逐车查找赛季站点图片、根目录 `AIF1-Garage.html`、`tmp/meow-wraps`、`assets` 中的车队 PNG。公开导出不自动读取本机图片。

```powershell
./aif1.exe ladder board --db demo.db | Out-File board.json -Encoding utf8 -NoClobber
./aif1.exe ladder history --db demo.db | Out-File history.json -Encoding utf8 -NoClobber
python -X utf8 tracks/arena_export.py --board board.json --history history.json --replays demo.db.races --livery-art tmp/meow-wraps --site dist/Meow/site --preview dist/Meow/Formula-Meow.html
python -X utf8 tracks/test_arena_export.py
python -X utf8 tracks/test_arena_local.py
node tracks/test-arena.mjs
```

[导出工具](../tracks/arena_export.py)只挑选展示字段。原始 history 可能含本机路径，不要原样发布。省略 `--replays` 只导出成绩。增加 `--featured 一场比赛.json.gz` 可加入独立节目回放，或用 `--result results.json` 只加节目成绩。没有节目赛果时离线页面默认进入总榜。可用 `--preview` 生成内嵌组件和数据、可双击的独立 HTML。

### 静态回放站点

`--site` 生成网页、组件、三维资源和独立的 `race-N.gz`，只在打开对应的比赛时读取帧。部署与离线打包需要仓库已锁定的 Three.js 依赖。渲染和解压在客户端执行。站点只提供赛季快照和回放，在线提交、裁判和实时比赛需单独接入后端。

1. 将完整站点目录放到独立的静态目录，入口使用以斜杠结尾的路径或 `index.html`。保留 `LICENSE.txt` 与 `aif1-3d/CREDITS.txt`。默认不包含本地角色侧箱图。
2. 为 `.js` 和 `.mjs` 返回 `text/javascript`，为 `.glb` 返回 `model/gltf-binary`。为 `race-N.gz` 返回 `application/gzip`，原样提供文件字节，避免额外设置 `Content-Encoding: gzip`，播放器会自行解压。
3. 文件名随更新复用。建议让浏览器重新验证缓存，或整包发布到新版本目录再切换入口。保留上一版目录供回退，避免旧榜单配新回放。
4. 上线前检查总榜首屏只取页面、脚本和 `season.json`。进入一场比赛后应按需取得对应的 `race-N.gz`，切换到 3D 后再加载车模和赛道。查看 `#aif1/match/1` 及移动端的 2D 回退。

使用 `--out season.json` 可得到包含全部压缩帧的单个数据文件，适合嵌入其他路径的页面。

离线 HTML 内嵌模块和模型，打开时无需联网。2D 按累计里程和横向偏移插值，3D 使用原观赛器的赛道几何、姿态与镜头算法。仅含动作的 12 圈记录和稀疏采样的大奖赛通过 `verify(..., expand=True)` 复算，不启动车手代码。适用赛道为天梯目录中的八站。[f1-circuits](https://github.com/bacinger/f1-circuits)、赛车底盘及渲染依赖的许可见资源目录的 `CREDITS.txt` 和离线 HTML 内嵌署名。
