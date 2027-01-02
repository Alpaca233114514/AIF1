# TurboJudge 本地加速

批量比较车手时，可以在单场比赛的 Python 实例上启用这个 C++17 扩展。它继续使用仓库的 Grip-20 物理内核，减少每步准备车辆、读写轮胎、维修区积分、赛会审查和 JSON 编码的开销。无需修改车手或安装第三方 Python 包。

只在可信的本地环境使用。扩展和可选的车手动态库与 Python 在同一进程运行，没有隔离、CPU 预算或超时保护。评测陌生代码、核对成绩和复算争议判罚请走原有裁判路径。服务器、天梯、`race.py` 和历史回放不会自动加载此扩展。

## 先运行对照

在仓库根目录运行以下命令。使用标准的 64 位 CPython 3.10 至 3.14（开启 GIL）、与解释器匹配的开发文件，以及支持 C++17、`__int128` 和浮点 `std::to_chars` 的编译器。Windows 可用 w64devkit 的 g++，还需要 Python 安装目录的 `include` 和 `libs`。Linux 需要对应版本的 Python 开发头文件。编译器沿用 `arena.core.find_compiler`，可通过环境变量 `CXX` 指定可执行文件。

```sh
python -X utf8 tracks/bench_turbojudge.py
python -X utf8 tracks/bench_turbojudge.py --track bahrain --mode gp --weather rain --seats 12 --ticks 1200
python -X utf8 tracks/bench_turbojudge.py --track nordschleife --mode Q --seats 12 --ticks 0 --repeat 1
python -X utf8 tracks/bench_turbojudge.py --track monza --mode gp --weather rain --seats 12 --ticks 6500 --repeat 0
python -X utf8 tracks/bench_turbojudge.py --track spa --mode Q --seats 12 --ticks 0 --repeat 0
python -X utf8 -m unittest discover -s tracks -p test_turbojudge.py -v
```

第一条命令用 `drivers/free.py` 和 `workshop.PRESETS` 在上海跑 4 车、300 步。默认比赛种子为 17，天气种子为 19。可用 `--seed` 和 `--weather-seed` 改动。正赛有 `short`、`gp` 两种模式，天气可选 `dry`、`rain`、`showers`。排位选 `Q`，只用干地。设 `--ticks 0` 跑到该节结束，输出 `done=False` 表示只检查了指定的前缀。

脚本逐步比较可用座位、原始观测字符串、动作解析、四轮未舍入的抓地值、含遥测的帧、罚单和结果。首个差异会终止程序。通过后用相同指令交替计时，默认各跑 3 次并输出中位数。计时包括 `encode`、`decode` 和 `step`，排除编译、创建比赛、样车决策与文件读写。设 `--repeat 0` 只校验。该计时不能代表带车手进程、沙箱或录像导出的端到端耗时。

## 接入 Python 批测

在 `tracks` 目录下运行，或让它位于 Python 模块搜索路径。先创建新比赛并完成调校和遥测设置，再进入上下文。常规循环不需要调用扩展内部接口。

```python
import json
from bench_turbojudge import race
from drivers.free import Driver
from turbojudge import accelerated

game = race(seats=4, mode="short", track="shanghai", weather="dry")
drivers = {}
with accelerated(game) as fast:
    while not game.done:
        orders = {}
        for seat in range(len(game.cars)):
            if not game.driver_active(seat):
                continue
            obs = json.loads(game.encode(seat))
            if seat not in drivers:
                drivers[seat] = Driver(obs)
            orders[seat] = game.decode(seat, drivers[seat].command(obs))
        game.step(orders)
print(game.result())
```

- 支持 1 至 12 车、从第 0 步开始的当前 Grip-20 `WeatherRace` 和 `DirectQ`。请用原始类及其标准状态。运行中不要替换车阵、底层缓冲区或规则，也不要在多个线程同时操作同一场比赛。
- 默认启用观测编码、动作解析和物理及赛会辅助逻辑。设置 `wire=False`、`decode=False` 或 `physics=False` 可分别让普通循环中的相应部分继续调用 Python。初始观测等特殊情况会交给原实现。仍由原来的 `Game.step` 管理帧、完赛与结算。
- 不支持的规则、已有方法覆盖、缺少编译条件或布局不匹配时，默认返回 `fast is None`，可以继续原循环。使用 `strict=True` 让启动错误直接抛出，对照脚本和原生车手调用使用此模式。比赛开始后发生的异常直接传给调用方，避免重复执行已发出的动作。
- 上下文只修改当前比赛实例，退出时恢复方法和争位审查的历史状态。可用 `fast.stats` 查看 `profile`、`encode_seat`、`fused_fast`、`pit_integrate` 等计数。

## 可选的进程内车手调用

已有可信 C++ 车手库时，按座位顺序准备 `bots = [(lib, handle), ...]`。每个 `lib` 都是调用方加载的 `ctypes.CDLL`，导出 `extern "C" const char* answer(void* handle, const char* observation)`。须显式设置 `lib.answer.argtypes = [ctypes.c_void_p, ctypes.c_char_p]` 及 `lib.answer.restype = ctypes.c_char_p`。每席使用独立有效的非空句柄，输入只在本次调用期间有效，输出应为以零结尾的 UTF-8 指令并至少保留至该入口的下一次调用。调用方负责句柄创建、生命周期和释放。

在 `with accelerated(game, strict=True) as fast` 内调用 `orders = fast.tick_bots(bots, threads=1)`，然后调用一次 `game.step(orders)`。也可直接用 `fast.run_race(bots)` 跑完。原生批量调用自带观测编码和解析。首步经 Python 调用各库。线程数默认为 1，可选 1 至 8。相同入口地址的座位串行调用，独立入口需确保可并发且不共享可变状态。不能用此接口处理不可信车手。

## 维护与复验

`_rules.py` 对影响观测、物理和判罚的源文件统一换行后计算指纹，区分仓库规则、公开接触复核版和十一站版。`_build.py` 将匹配的原生扩展放入用户目录下的 `.cache/aif1/turbojudge`，按解释器、编译器、参数和扩展源码分开缓存。加载时还会检查 ctypes 结构体大小与关键字段偏移。更换规则包或重编译后请在新进程里复验。

规则文件升级时，先核对协议、数据布局和变更的判罚路径。用独立分支测试候选指纹，至少覆盖排位、干湿正赛、接触链过期、罚单执行与进出站，检查差异后再更新支持列表。未登记的版本默认使用原裁判。基准程序要求加速确实生效，便于发现未匹配的规则。
