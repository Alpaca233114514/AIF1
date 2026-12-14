# Arena 网页关系与 AIF1 接入位置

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

## 3. 对应到 AIF1

以下是接入建议。官方项目列表尚无 AIF1，具体 URL 和项目 ID 待站方分配。

| 接入位置 | 已有内容 | 还需要的连接 |
| --- | --- | --- |
| 节目首页 | [独立脚本](../tracks/aif1-arena.js) 的 `episode` 视图、规则、单场成绩和入口 | 独立部署时给节目页传 `result` 与 `links.rank`，总榜数据单独给排位页。两份数据一起传会在节目页下方也显示总榜 |
| 排位总榜 | `rank` 视图支持 [ladder board](../tracks/LADDER.md) 的 `standings` 和通用 `entries`，可筛选已载入记录 | 服务端分页、搜索、个人排名、交手矩阵与档案深链需要站方提供稳定 ID 和数据。单场名次与天梯实力分分开 |
| 比赛、回放和试跑 | [观赛器](../tracks/viewer.js) 支持 AIF1 观赛回放，组件的 `links.replay` 能跳转到托管页面 | 站内复用需要赛车回放解析、视角控制与多车信息。足球的双边统计、回放格式和球场视图无法直接套用 |
| 站点导航、登录和提交 | 组件可配置 `links.play`、`battle`、`rules`、`submit` 等入口 | 由站点注册项目、提供页面与服务。引入组件本身不会注册项目或创建账号功能 |

核对范围为公开页面、静态脚本与项目元数据。未执行下载的 JS，未试登录、提交、重打或调用用户私有接口。
