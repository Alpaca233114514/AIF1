# 两停为何落后，后车为何难以超越

本地合测分支 codex/review-30-31，从 6968558 继续。车型都是 Astra，Grip-17 + wing-inlet-1，直接驾驶。未修改裁判、进站耗时、轮胎、造车参数或默认车手选择。新增 Passer 只改 Bot 对其他车的响应，保留原踏板、转向和轮胎计划。它是双车实验车手，未验证满编混战。

## 两停

旧四站五种方案交换发车位的 80 场里，软胎起步、第 3 圈换中胎、第 7 圈换硬胎的两停方案输掉全部 32 场。这 80 场中有 35 场由第二位发车的车手获胜。另两组由排位决定发车的车手比较与该组不同。

单车对照的基准一停是中胎起步、第 5 圈换硬胎。分别在第 3、5、7 圈计时线附近取相同路段，入口前 300 米开始，到出口合流区末端后 300 米结束。两车实际沿圈里程插值计时，含提前减速和出站再加速。只在其中一方停站的区间相减，其余里程的收益由总时间差反推。两者都包含胎况和车手操作影响。它们是可核对的路段差，不能全部解释成静止换胎时间或纯轮胎性能。

八站 12 圈，100% 节奏。两停平均在相关区间多耗 22.84 秒，其余路段追回 6.71 秒，最终慢 16.12 秒。额外静止服务仅 2.5 秒。七套两停里最快的仍比四套一停里最快的慢 6.30–22.82 秒。固定 106% 重跑，差距 7.87–23.16 秒。这是有限组合，不能证明所有两停必败。

| 两停减一停，秒 | 12 圈 | 24 圈 | 36 圈 | GP |
|---|---:|---:|---:|---:|
| 上海 | +17.08 | +10.11 | +3.30 | −3.36 |
| 摩纳哥 | +19.17 | +12.98 | +8.57 | −1.55 |
| 巴塞罗那 | +16.57 | +7.75 | −0.10 | −17.22 |
| 迈阿密 | +15.17 | +9.19 | +3.36 | −1.73 |

24、36 圈是离线中间点，沿用完整距离除以当前圈数的磨损倍率，停站圈按比例取整。GP 取实际收旗圈数，上海 54、摩纳哥 72、巴塞罗那 63、迈阿密 54。摩纳哥原计划 78 圈，达到模拟时限后两套策略同为 72 圈。末圈只有进口附近的半个计时窗，已排除，不算无效成绩。

12 圈把轮胎使用里程压缩进少数圈，维修区入口、通道、服务及出口仍按实际时间处理。多一次停车要靠少得多的赛道公里数来收回。GP 单车四站两停更快，但原车手双车交锋两停 0/8。双方换 Passer 后两停 4/8，巴塞罗那两次均在第 60 圈完成决定性超越，迈阿密在第 53、54 圈。上海和摩纳哥仍是一停两胜。短赛双方换 Passer 和 106% 节奏仍为两停 0/16。

## 杆位

- 原反馈型与固定 109.5% 车手同时申请出站。八站两种申请优先级，原杆位车 16/16 胜。正赛重新启动车手，完全复现旧记录的逐车罚后时间。只有 9 个不同的赛道和发车表组合，重复结果只保留原样本权重。强制交换发车位后原杆位车 8/16 胜。双方都加上 Passer 的车流判断再按原表测试，仍为 16/16 与 8/16。排位已经筛选过车手，直接统计杆位胜率会把车手差异和先发优势混在一起，也不能宣称换 Bot 后原排位组就能稳定逆转。
- 隔离超车能力时，固定前车速度计划 100%，后车 106%，都在第 5 圈换硬胎。百分比为目标速度倍率，实际圈速由驾驶和赛况决定。旧后车 0/8，进入 55 米且双方不在进站流程时，89,176 个后车步中 84,882 步处于横向间隔不足 2.4 米的范围，26,038 步在这个范围内制动，满足偏离至少 2.4 米并纵向间隔少于 5.4 米的步数为零。旧 Bot 在 28 米内才尝试横移，横向离开 2.4 米后马上丢掉超车目标，还可能随前车偏移重新选边。
- 第一轮改进锁定一侧直到完全超过，后车赢 7/8，但上海换位附近有接触，摩纳哥和斯帕也出现触碰。第二轮加上直道长度、急弯余量和清空后再回线的检查。后车赢 6/8，八场全程均无接触记录，银石赢车仍有 5 秒实线处罚。上海和摩纳哥后车仍未获胜。双方均使用新版时同样 6/8。106% 车在前时两版都 8/8。未覆盖主动防守车手或大量不同车型。
- 统计要求领先至少 2 秒且纵向超过一个车长。自换位前 3 秒至确认期间检查进出站、接触、旗区，另列开场 15 秒。不同停站次数本身不算进站换位。排除事件仅用于统计，无新罚则。GP 的研究脚本最初复用了短赛积分表，已用对应的 GP 表重算并断言发车位、名次和罚后用时完全一致。

## 复现

在工具包根目录使用 Python。原始数据在 results，报告可在本地直接打开。两场巴塞罗那使用独立 Bot 子进程。后车第一次稳定超过前车的确认时刻为 37.6 秒，35.6 秒车心已经换位。其余批量样本为进程内实验，不代表服务器耗时。实验脚本仅新建输出，复跑请指定空目录或新文件名。

```powershell
python tracks/diagnosis_report.py results review.html
python tracks/verify.py results/pass-example/original.json.gz results/pass-example/passing.json.gz
python tracks/pass_demo.py demo-copy
python tracks/pit_diagnosis.py solo.jsonl --suite base
python tracks/pit_diagnosis.py fast.jsonl --suite pace
python tracks/pit_diagnosis.py full.jsonl --suite gp
python tracks/pit_diagnosis.py sweep.jsonl --suite distance
python tracks/pass_diagnosis.py base control.jsonl
python tracks/pass_diagnosis.py pass challenger.jsonl
python tracks/pass_diagnosis.py memory matched.jsonl
python tracks/pass_diagnosis.py pit stops.jsonl
python tracks/pass_diagnosis.py gp control-gp.jsonl
python tracks/pass_diagnosis.py gp-pass new-gp.jsonl
```

原始文件 confirmed-base、confirmed-pass、confirmed-memory、confirmed-pit、scored-gp、scored-gp-pass 对应上述六组比赛。pit-cost、pit-cost-pace、pit-gp-complete、pit-distance 依次是四组单车数据。feedback-matched、direct-duel-v2 来自上一轮；pass-v1 是改进中间版，不作为正式版安全性证据。
