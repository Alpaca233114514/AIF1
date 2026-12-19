# Nova N19 · Grip-19 直接驾驶

[车手](drivers/nova19.cpp)是单文件 C++17 程序，配套[设计](designs/nova19.json)。只读 direct-1 的标准输入，逐步输出踏板、前轮角、增压、换胎请求和排位意图。运行中不读赛道文件，不加载模型，也无需车衣。

## 跑一场

在仓库根目录使用 Python 和支持 C++17 的编译器。下面的短周末包含共享排位，发车顺序由排位决定。

```sh
python -X utf8 tracks/race.py --shared --mode short --track silverstone --car tracks/designs/nova19.json --car tracks/designs/meridian-07.json tracks/drivers/nova19.cpp tracks/drivers/feedback.py
```

## 固定条件对照

[本地对照工具](nova19_lab.py)让每一阶段独立起跑。双车会交换发车位，连同设计一起交换。每场使用仓库的子进程裁判和预算，逐步复算结束才写入压缩回放及 `.report.json`。每次选择新的输出目录。

```sh
python -X utf8 tracks/nova19_lab.py tmp/n19-pair --tracks shanghai monaco silverstone --opponent pack --stages dry lasting
python -X utf8 tracks/nova19_lab.py tmp/n19-solo --tracks shanghai monaco barcelona miami monza silverstone suzuka spa baku abudhabi --opponent solo --stages q dry lasting gp
python -X utf8 -m unittest discover -s tracks -p test_nova19.py -v
```

- `pack` 用 Meridian 07 和仓库的 PackPilot，基础节奏设为 106，持续降雨时改用全雨胎并乘以 0.91。这个参照只支持 Q 和 12 圈。
- `--against path/to/driver.cpp --against-car path/to/car.json` 指定本地对手。用 `--same-car` 将双方固定为 Meridian 07，省略 `--against-car`。使用 `--driver`、`--car` 可替换主车手和设计。
- `q` 是单阶段排位，`dry` 和 `lasting` 分别是干地和持续降雨的 12 圈，`gp` 是按赛道距离确定圈数的完整正赛。排位取有效最好圈，正赛先看裁判的 `score`，同圈完赛再对比含罚时的 `adjusted_time`。被套圈的车可能更早被收旗。
- 默认保存动作回放。加 `--full` 可直接打包为带画面的回放，冲刺赛 `sprint` 一律保存画面。车库及回放的 adachi 00 导出步骤见[秋日车库](../docs/garage.md#adachi-00-秋日车库)。

## 车手如何决策

1. 用首帧的曲率和半宽求闭合走线。先平滑横向偏移，再联合优化走线与速度平方。结合每步预览更新坡度和路肩余量。
2. 沿前方约 330 米反向推算制动点，考虑轮胎、下压力、前后轴载荷转移和横向占用。用四个物理子步预测转向响应，再由位置和航向误差修正。
3. 用相对距离和速度选择跟车、并排或让行，处理黄旗、虚拟安全车和交还位置。堵车持续一段时间后才考虑提前进站，保留最后一段的轮胎寿命。
4. 分开安排排位、短赛和完整正赛的能量与轮胎。降雨开局按持续降雨制定停站计划，不能据此推断天气中途切换时也有同样表现。

## 一组可复查的比赛

在 `5a4b20c` 的 Grip-19 上运行上面的 `n19-pair` 命令。三个赛道各跑两种天气和两个发车位，N19 在这 12 场均先于 PackPilot 完赛。双方没有超时或无效指令，12 份回放均通过复算。这组结果同时包含底盘和策略差异，固定赛道与天气的重复运行也不代表独立的随机样本。下表为 N19 完赛用时，单位为秒。

| 赛道 | 干地 P1 起步 | 干地 P2 起步 | 持续降雨 P1 起步 | 持续降雨 P2 起步 |
| --- | ---: | ---: | ---: | ---: |
| 上海 | 1141.151 | 1147.749 | 1168.738 | 1168.635 |
| 摩纳哥 | 949.431 | 950.254 | 954.305 | 955.540 |
| 银石 | 1069.524 | 1072.490 | 1107.018 | 1108.102 |
