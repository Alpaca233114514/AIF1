# AIF1 · Meow 排位命令行

在仓库或解压后的选手包根目录运行 `python -X utf8 rank_cli.py --help`。如果已编译 Go 客户端，也可以用 `aif1 rank` 代替 `python -X utf8 rank_cli.py`。支持 Python 3.10+。线上客户端只用标准库，本地运行 C++ 车手需要 g++ 或 clang++。

## 天梯一次匹配的赛程

Bot 提交后，每次匹配都在同一赛道先跑一节排位赛，再跑一节正赛。两节合计一次匹配，正赛按排位结果安排发车，中间不重新匹配。

类比 Meow 回旋镖 1v1 的两局对战，AIF1 用一节排位赛和一节正赛组成一组。AIF1 仍可多车同场，具体发车规则见[比赛周末](WEEKEND.md)。

## Grip-20 练习和正式提交

在本地使用 `--local --f1`。只运行可信程序和账本。试打无需报名，可用 `opponents` 查看陪练。练习赛 FP 复用短排位的干地计时器和 Q 指令，限时 8 分钟，每车最多两次飞驰，按最快有效圈排名。未做出有效圈时排名为空。回放沿用 Q 格式。试打不生成正式发车表，也不写入天梯成绩。

```sh
python rank_cli.py --local --f1 opponents
python rank_cli.py --local --f1 test tracks/drivers/free.py --opp ai:aif1:feedback --track shanghai -o fp.json
```

### 第二版三档陪练

| 练习赛和回放中的名称 | `--opp` 参数 | PackPilot 目标配速 | 最早出场 |
| --- | --- | --- | --- |
| 弱陪练 | `ai:aif1:weak` | 78% | 40 秒 |
| 中陪练 | `ai:aif1:medium` | 88% | 30 秒 |
| 强陪练 | `ai:aif1:strong` | 100% | 18 秒 |

三档在 Grip-20 练习赛中错峰出场。配速是控制器参数，实际圈速取决于赛道和交通。可以单选，也可以一次试打三档。省略 `--opp` 仍与 Free 练习。

```sh
python -X utf8 rank_cli.py --local --f1 opponents --q 陪练
python -X utf8 rank_cli.py --local --f1 test tracks/drivers/free.py --opp ai:aif1:weak --opp ai:aif1:medium --opp ai:aif1:strong --track shanghai -o fp-tiers.json.gz
```

### 正式提交

正式比赛使用[已造车的车队](LADDER.md)。在一个终端运行调度器，在另一个终端提交。以下示例假定 Nova 和 Lynx 已在同一账本完成造车。

```sh
python tracks/ladder.py watch --db demo.db --new-only
```

```sh
python rank_cli.py --local --f1 submit tracks/drivers/free.py --team Nova --db demo.db
python rank_cli.py --local --f1 submit tracks/drivers/feedback.py --team Lynx --db demo.db
python rank_cli.py --local --f1 matches --db demo.db
python tracks/ladder.py audit --db demo.db
```

体检通过后才激活新版本。仅一队时等待对手。调度器每分钟检查一次，有未参赛的现役版本时安排一场，允许已有成绩的对手再次出场。排位和正赛都结束后才记账。程序重启后从账本判断是否仍需开赛。可用 `run --new-only` 单次执行。调度器需保持运行，异常退出后需重启。

## 旧版引导车手本地试跑

`--local` 可放在子命令前后，调用本机裁判，不连接 Meow。只运行信任的车手和账本。试跑不会写入天梯成绩。回放文件使用新文件名，已有文件不会被覆盖。

```sh
python -X utf8 rank_cli.py --local spec
python -X utf8 rank_cli.py --local opponents
python -X utf8 rank_cli.py --local test tracks/drivers/nova.cpp --team Nova --design tracks/designs/nova.json --opp ai:aif1:vector --track shanghai --seed 42 --swap -o nova.json.gz
python -X utf8 tracks/verify.py nova.json.gz
```

本地 `games` 和 `spec` 的 `seats_per_match` 表示日常天梯每场最多 22 队。试跑使用 12 圈短赛，直接起跑，不继承排位热量。默认对手是 Vector，重复传入 `--opp` 可选择最多七名不同陪练。默认双方使用 Astra，`--design` 只替换自己的赛车。没有提供设计文件时，可加 `--db` 和 `--team` 读取该车队在指定分站的现役调校。可用 `--track` 指定八站中的一站。省略时按种子从 1 起依次选站，默认上海。`--swap` 交换前两名发车位。结果按座位列出车手、圈数、进站次数、调整时间及进程故障。回放是原生 AIF1 动作记录，可以复算或交给仓库里的 `tracks/arena_export.py` 生成观赛页面。

## 本地报名与比赛

本地报名调用已有的 [Ladder](LADDER.md)，遵循造车、体检和版本规则。账本与线上队伍独立。以下示例使用单独的 `demo.db`。Windows 下运行 `./aif1.exe`，其他系统可用 `./aif1`。

```powershell
./aif1.exe build --team Nova --db demo.db --in tracks/designs/nova.json
./aif1.exe build --team Vector --db demo.db --preset astra
./aif1.exe rank --local submit tracks/drivers/nova.cpp --team Nova --db demo.db
./aif1.exe rank --local submit tracks/drivers/vector.py --team Vector --db demo.db
./aif1.exe rank --local status --team Nova --db demo.db
./aif1.exe ladder run --count 1 --db demo.db
./aif1.exe rank --local board --db demo.db
./aif1.exe rank --local matches --mine --team Nova --db demo.db
./aif1.exe rank --local replay 1 --db demo.db -o race-1.json.gz
./aif1.exe ladder audit --db demo.db
```

比赛编号以 `matches` 返回的 `match_id` 为准。`--team` 默认 AIF1。本地 `status` 只查当前版本。使用同一账本时，`rank --local submit` 与 `ladder register` 共用车队和体检。试跑不消耗造车测试次数，本地账本不保存私密调试日志。

## 天梯参赛状态

本地使用 `python -X utf8 rank_cli.py --local --f1 status --db demo.db --team Alpha`。提交、状态和个人信息返回 `state` 及 `discipline`。最近 10 场结算正赛达到 5 次违规或 3 次有责碰撞时，状态为 `suspended`。试跑和提交仍开放。详见[计数及复核规则](LADDER.md#暂停天梯匹配)。

托管服务需在排赛端按不可变的选手标识和程序内容关联历次报名，不能以可修改的显示名为标识。本地账本中车队键是身份。结算时从裁判最终结果提取 `discipline.incidents(stats, seat)`，按正式场次去重，复核后重算。排赛前排除暂停程序。服务端可在榜单条目或 `my_entry.discipline` 返回与本地相同的结构，供「我的 Bot」展示。撤销仅由可信复核人员操作。静态页面和选手 CLI 无法单独改变远端排赛。

## Meow 服务端

先执行 `python -X utf8 rank_cli.py games` 查看服务端项目。2026-12-15 核对 [Meow 项目目录](https://arena.meowllm.top/api/rank/games) 时只有足球和回旋镖。赛车需要服务端注册并接入裁判后才能线上试跑和排位。客户端预设 ID 是 `aif1`，实际 ID 以项目目录为准。未注册会在上传前停止，不回退到默认游戏。

| 配置 | 作用 |
|---|---|
| `MEOW_GAME` 或 `--game` | 线上游戏 ID，命令行优先 |
| `MEOW_ARENA` | 排位服务，默认 `https://arena.meowllm.top` |
| `MEOW_REPLAY_ORIGIN` | 公开回放源，默认 `https://rank-origin.meowllm.top`。自建服务默认与排位服务同源 |
| `MEOW_TOKEN` | 账号、试跑、提交和私有查询的令牌。不要写入源码或命令参数 |

仅使用可信地址。默认走 HTTPS，本机联调允许回环 HTTP。公开榜单与公开回放不附带令牌。客户端不跟随重定向。未加 `--local` 的 `test` 和 `submit` 会向指定服务上传 C++17 源码，`submit` 可能更换线上现役版本。下列示例供服务端开通后使用。

```sh
python -X utf8 rank_cli.py spec
python -X utf8 rank_cli.py me
python -X utf8 rank_cli.py opponents --q vector
python -X utf8 rank_cli.py test player.cpp --opp OPPONENT_ID --seed 42 --swap -o trial.json.gz
python -X utf8 rank_cli.py submit player.cpp --bot-name Nova --note v1 --wait
python -X utf8 rank_cli.py status VERSION_ID --wait
python -X utf8 rank_cli.py board --around-me
python -X utf8 rank_cli.py matches --mine --page 1 --json
python -X utf8 rank_cli.py replay MATCH_ID -o match.json.gz
python -X utf8 rank_cli.py test-replay TEST_GAME_ID -o test.json.gz
python -X utf8 rank_cli.py logs MATCH_ID
```

客户端沿用 [Meow OpenAPI](https://arena.meowllm.top/api/rank/openapi.json) 的 `/api/rank` 路径与足球选手包的命令名称。`--json` 输出服务端对象。`status` 省略版本号时查最近一次提交。`test` 自动等待，`status` 和 `submit` 加 `--wait` 时轮询，默认等待上限 900 秒，可用 `--timeout` 调整。请求失败不会自动重提源码。收到限流时按服务器提示稍后再查。

服务端需公布游戏规格和可选对手，试跑沿用 `opponent_bot_id`、`swap_seats`、`seed` 和可选的 `map_id`。线上不上传本地设计文件，赛车分配和可用地图由服务端规格决定。多车比赛按完整座位列表展示。公开回放沿用 `replays/{match_id}.txt.gz` 路由，试跑回放走需授权的 `test-games/{test_game_id}/replay`。文件内容需由服务端提供原生 `AIF1/1` JSON 才能用本地裁判复算。文件后缀为 `.gz` 时保留一层 gzip，其他后缀输出解压后的内容。
