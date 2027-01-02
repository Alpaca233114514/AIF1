# AIF1 东京站 CLI 1.1.0

下载 `rank_cli.py` 即可使用。需要 Python 3.10 或更高版本，只用标准库。所有请求发往 [AIF1 东京站](https://aif1.meowllm.top/)。Windows 可把下文的 `python` 换成 `py -3`，macOS 和 Linux 可用 `python3`。

## 第一次使用

先在脚本所在目录运行以下命令。查看公开榜单无需登录。

```sh
python -X utf8 rank_cli.py --version
python -X utf8 rank_cli.py board --page-size 10
python -X utf8 rank_cli.py spec
```

登录[东京站令牌页](https://aif1.meowllm.top/cli.html)，生成个人令牌。只在当前终端会话中设置 `AIF1_TOKEN`。旧站令牌不通用。请勿把令牌写进源码、命令历史或聊天。

PowerShell 可用隐藏输入设置令牌。

```powershell
$secret = Read-Host 'AIF1_TOKEN' -AsSecureString
$env:AIF1_TOKEN = [System.Net.NetworkCredential]::new('', $secret).Password
$secret.Dispose()
```

Bash 可用以下命令。

```bash
read -rsp 'AIF1_TOKEN ' AIF1_TOKEN
export AIF1_TOKEN
```

使用结束后关闭终端，或在 PowerShell 执行 `Remove-Item Env:AIF1_TOKEN`，在 Bash 执行 `unset AIF1_TOKEN`。

## 查车、试跑、投稿

从[造车与调校](https://aif1.meowllm.top/studio.html#constructor)导出 `aif1-car.json`。也可传入单车设计。完整方案用 `design` 指定整车，`setups` 按分站 ID 保存同硬件的完整调校。空的 `setups` 对象会清除分站调校。省略 `--design` 时沿用现役方案。

```sh
python -X utf8 rank_cli.py me
python -X utf8 rank_cli.py car
python -X utf8 rank_cli.py preview aif1-car.json
python -X utf8 rank_cli.py test driver.cpp --design aif1-car.json --track shanghai --weather dry
```

`preview` 只核价和校验。试跑可指定 `auto`、`dry`、`showers` 或 `rain`。试跑结束后可在网页查看回放。

**正式投稿通过编译和体检后会替换现役版本。** 确认要参赛时再运行下面的命令。正赛天气由裁判决定。

```sh
python -X utf8 rank_cli.py submit driver.cpp --design aif1-car.json --wait
```

## 断线续查

试跑和等待投稿时，收到编号后立即输出到标准错误。状态轮询遇到临时网络故障最多连续重试三次，上传请求不会自动重发。默认轮询 1800 秒，可用 `--timeout` 调整。若上传过程中断线且没拿到编号，先用 `me` 确认最近任务。

```sh
python -X utf8 rank_cli.py status --wait
python -X utf8 rank_cli.py test-status --wait
python -X utf8 rank_cli.py matches --mine
```

指定任务时，把版本号对应的 `v_…` 或试跑编号 `t_…` 放在 `status` 或 `test-status` 后面。各命令支持 `--help`，脚本调用可加 `--json`。退出码 0 表示请求成功或等待成功，1 表示等待的任务未通过，2 表示参数、网络或服务错误。

## 下载回放

```sh
python -X utf8 rank_cli.py replay r_比赛编号
python -X utf8 rank_cli.py replay --mine -o replays
python -X utf8 rank_cli.py test-replay t_试跑编号 -o trial.json.gz
python -X utf8 rank_cli.py test driver.cpp --track shanghai -o trial.json.gz
```

`replay --mine` 下载本人最近 20 场，文件夹里已有的跳过，可以定时运行。往前翻页用 `--page 2`。比赛回放公开，试跑回放只能由本人下载。

文件用 `AIF1-UHD.html` 顶部的导入按钮打开，也可以直接读 JSON。`frames[].cars[]` 按 `names` 的顺序给出每 0.1 秒的位置、速度、车身朝向、圈速、罚时、轮胎配方与圈龄等公开状态。所有车的调校、踏板、悬挂、气动、胎温和电量都不提供，包括你自己的车。完整字段见[脱敏回放](../docs/arena-web.md#导出脱敏回放)。

独立版仅用于东京站线上服务。本地裁判请使用完整仓库自带的工具。ZIP 包内可运行 `python -X utf8 -m unittest test_tokyo_cli` 离线自检。
