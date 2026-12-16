# 固定车手，只改赛制和调校

以 e4b519b 合测版本为基础。实验只使用原版 PackPilot，五种既有风格和目标速度保持不变，未修改车手代码、造车公式、核心轮胎数据或默认天梯规则。所有车都是 Astra，Grip-17 与 wing-inlet-1。每组使用同一份调校参加单场共享排位和 12 圈正赛。所有调校通过现有参数、步长和预算检查，每辆造价 70,335,125。

## 选择标准

考察相同车手在不同调校下的单圈和正赛表现。需要看到一停和两停各有优势环境，还要检查是否依赖杆位、轮胎寿命归零或其他车辆的处罚。优先比较相同发车表的配对成绩。没有设定两停胜率目标，也没有给任何策略单独修正时间、积分或车速。

## 赛制参数

|实验代号|常规维修区|常规限速|等效磨损倍率|
|---|---|---:|---:|
|original|沿用各站布局|80 km/h|100%|
|previous|沿用各站布局|100 km/h|112%|
|compact|340 米|100 km/h|112%|
|mild|340 米|100 km/h|110%|
|local|340 米|80 km/h|110%|

倍率作用于短赛原有的磨损和热损伤折算，不改变物理圈长。摩纳哥保留原有 60 km/h 与通道几何，倍率跟随该组设置。local 仅参与四站单车筛选。常规短通道在原出入口范围内安排 70 米进站段、21 段 9 米维修位间距和 81 米出站段。保持服务 2.5 秒、制动、限速、幽灵车授权、合流、判罚及轮胎配额。短通道改变了出入口位置、维修位和合流点，效果包含进出站曲率与车流变化。排位均使用原布局，隔离正赛改动。正式采用前需要另行设计同布局排位与正赛、回放版本及赛道显示。

## 调校与阵容

|调校|前翼 / 后翼角度|底板负荷|弹簧 N/mm|阻尼比|
|---|---|---:|---:|---:|
|stock 默认|18° / 24°|100%|65|0.60|
|drag 低阻|10° / 15°|115%|65|0.60|
|floor 底板|18° / 26°|115%|65|0.60|
|load 高翼|24° / 34°|115%|65|0.60|
|firm 硬悬挂压力测试|18° / 26°|115%|71|0.64|

正赛采用前四种调校。每对车手风格、节奏、调校相同，一位一停，一位两停。首组调校随车手固定，调校和车手存在相关性。轮换组换抽签并按站轮换四套调校，八站内每位车手每套使用两次。对照组据此检查结果对阵容的敏感性。单车组统一均衡型车手、106% 目标节奏，分别比较中硬一停与中硬硬两停。补充扫描用四组翼角交叉 100% 和 115% 底板，再试 115% 搭配 68 N/mm。68 N/mm 只是选手可用的另一套数据，现有系统仍允许 115% 搭配 65 N/mm。

## 决策

短通道在首组拿到 2 胜，低磨损版拿到 3 胜。这五次都从杆位发车。同样的杆位车换成一停，五次中都至少有一套一停方案仍获胜且罚后更快。单独替换试验六组中，两停比该车较快的一停慢 0.98–7.18 秒。斯帕低磨损组的两套一停都受罚。不能把冠军归因于两停。短通道提高了两停车积分，也增加接触与处罚，暂不作为默认规则。

底板由 100% 调到 115% 后，固定其他调校，31 对有成绩的单车 Q 中 30 对更快。上海 5°/8° 的 100% 没有有效圈。短通道单跑中，一停和两停各 32 对全快，剔除任一方受罚或胎尽后仍为 30/30 和 29/29。前后翼随赛道变化有取舍，底板上限在本次离散对照中具有显著优势。没有穷举中间档、其他车型或其他车手，不能断言全局最优。115% 和 68 N/mm 的组合仍在 32 对两停中全部更快，一停为 25/32，巴塞罗那有两次高负荷一停胎尽，不建议硬性锁定该组合。

下一轮优先用车组提供的底板负荷、阻力与轮胎工作量数据做同翼角交叉复测，明确到达上限的代价。赛制侧保留单场 Q、12 圈和原始计时，先在同格换策中验证两停确有净收益，再扩大到车阵。当前结果不支持加快磨损、单纯缩短通道或强制某种停站计划直接上线。

## 复测

从压缩包根目录打开 tracks/REGULATION-RESULTS.md。重建报告执行以下命令。

```powershell
python tracks/regulation_report.py results review.md
python -m unittest discover -s tracks -p test_regulation_lab.py
```

复跑全部实验可使用新目录。每种实验单独创建文件。短通道只在本地实验子类中启用，不进入正式比赛入口。

```powershell
New-Item -ItemType Directory trial
foreach ($s in "baseline","screen","cross","q","rotated","qsolo","wings","floor-race","support-q","support") {
    $name = if ($s -eq "qsolo") {"solo-q"} else {$s}
    python tracks/regulation_lab.py $s "trial/reg-$name.jsonl"
}
python tracks/regulation_lab.py field trial/reg-field.jsonl --grid trial/reg-q.jsonl
python tracks/regulation_lab.py field trial/reg-compact.jsonl --grid trial/reg-q.jsonl --rules compact
python tracks/regulation_lab.py field trial/reg-compact-swap.jsonl --grid trial/reg-q.jsonl --rules compact --swap
python tracks/regulation_lab.py field trial/reg-mild.jsonl --grid trial/reg-q.jsonl --rules mild
python tracks/regulation_lab.py field trial/reg-rotated-field.jsonl --grid trial/reg-rotated.jsonl --rules compact
python tracks/regulation_lab.py pole trial/reg-pole.jsonl --grid trial/reg-q.jsonl
python tracks/regulation_report.py trial trial.md
```

单车和车阵均为进程内直接驾驶实验，未评估线上时限。前四站用于筛选，后四站做扩展验证，均为项目历史赛道。换策复跑与同格复跑互相关联，不能当成独立随机样本。单车排位无有效圈的组合保留在原始数据中，不计入两边都有时间的胜负统计。
