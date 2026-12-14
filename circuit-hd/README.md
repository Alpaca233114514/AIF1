# Formula Meow（FM） 九站赛道 HD、UHD 与 FUHD

## FUHD

运行 `npm run build:race -- --fuhd`，或用 `--replays` 复用一批九站回放。默认文件为 `AIF1-FUHD.html`。FUHD 是本项目的实验画质档，输出像素取决于运行模式。

两种模式都包含斜阳、带云层的室外环境反射、清漆、沥青颗粒法线与粗糙度、分层山脊、林地、路肩草簇和护栏紧固件。九站查看器还复用赛事页的动态车手。所有几何增强仅用于显示。植被仍使用交叉面片，天空在换站时烘焙。

跟车回放从未来 0.45 和 1.2 秒对应的真实记录中取里程，按倍速提前准备分区细节、静态阴影和车漆反射。自由、环绕和航拍按当前相机裁剪，保留能投影到近处的画外物体。跳转时直接准备当前路段。基础模型仍按整站加载，48 米分区只针对围网、草簇、护栏螺栓和路肩分缝等细节。近景另有树冠小枝和巴库沿街窗框，远处沿用原模型。

沿赛道约每 28 米设一个局部光照采样点，按需生成周围立面和植被的简化全景，最多缓存八个。两点之间平滑混合车漆反射和环境补光。它近似静态景物的遮挡与反弹色，无法反射动态对手，也没有求解完整的实时全局光照。近、远阴影按接收面斜率分别修正各采样点深度，减少低角度光照在水泥带和护栏上的波纹。

`node circuit-hd/test-stream.mjs` 检查快进、跨圈、镜头反转、跳转、近景树冠和预取回收。巴库可选 Vector 并跳至首圈 1:14.7，检查 T13 前右侧路肩。

| 模式 | 使用方法 | 成本控制 |
| --- | --- | --- |
| 流畅 | 双击离线包，或在赛事页选择 FUHD | 回放目标 30 帧，实时驾驶目标 60 帧。3D 像素预算从 1440 × 810 到 960 × 540 四档，日光阴影 1536²，直接绘制到画布 |
| 原生 | 离线页面 URL 末尾加 `?native=1` | 按屏幕尺寸和最高 2 倍像素比绘制，使用 3072² 近景阴影、屏幕空间环境光遮蔽、高光扩散和暗角，负载较高 |

流畅模式每约 1.2 秒统计一次绘制间隔，持续超时降一档，连续五个稳定窗口再升一档。拖动时间轴、暂停看车、实时裁判与视频导出不受回放限帧影响。录制沿用拍摄台指定的输出分辨率和帧率。运行 `node circuit-hd/test-pacing.mjs` 可检查节奏和分辨率策略。

2026-12-14 在本机 Intel Graphics、Chrome WebGL 2 上抽测。流畅模式使用上海前三车开局里程和简化姿态，1280 × 720 下约 1.78 秒绘制 54 帧。分区渲染前，含同步读回的单帧耗时中位数 9.5 毫秒、P95 为 14.1 毫秒。接入分区和局部光照后分别为 11.1、17.4 毫秒。这个片段只覆盖发车，不足以验证全圈预取命中率、巴库街区性能、长时间温度或八车满场。

另用三车回放在九站发车和弯道交替测原生模式，18 景各取 3 轮中位数再等权平均。1600 × 900 每轮 18 帧，UHD 7.72、FUHD 原生 21.83 毫秒。3840 × 2160 每轮 8 帧，分别为 22.39、64.54 毫秒。这个基准与上面的限帧短测方法不同。要在相同像素预算下复测原生档，可在运行 `bench.mjs` 前设置环境变量 `NATIVE=1`。

## UHD

新增[蒙扎、银石、铃鹿和斯帕](../tracks/GP-CIRCUITS.md)。在顶部选择赛道，在三维模型模式点左下角的弯道名称，回放会同步到首圈该处。可切到跟车或座舱继续播放。铃鹿第二个机位在立交上方，斯帕第一个机位看红河弯上坡。下方性能表为历史五站对照。

根目录运行 `npm run build:race` 生成 `AIF1-UHD.html`，双击即可离线播放。UHD 是独立画质档，按窗口及屏幕像素比绘制，像素比上限与 HD 同为 2。在 3840 × 2160、像素比 1 的窗口中按原生 4K 绘制。四站兼容页使用 `--standard`，五站 HD 使用 `--hd`。

UHD 增加路肩倒角、护网斜撑、信号灯遮光罩、树枝和透空叶片、分层窗框与城塔细节。沥青纹理升到 2048 × 1024。跟车近景的日光投影覆盖宽度从 210 米缩小到 80 米，每个阴影像素覆盖约 6.25 厘米，HD 约为 10.25 厘米。赛车底板和轮胎共用一张接触阴影贴图，赛车可见网格保持原精度。玻璃、车漆等保留环境反射，其他表面按材质简化光照。远处树叶不投射逐叶阴影。跟车时按画面高度剔除远处护网、反光片等小部件，连续护栏仍保留。

赛道按空间分块剔除，远景建筑的窗格和百叶烘入外墙，阳台保留立体轮廓。导出 GLB 复用三角形索引。离线包按站解压示例回放，最多缓存两站。画质档只影响打包和查看器，不参与服务器判罚、比赛步进和回放数据生成。

用同一批回放对照三个档位。将 `$races` 设为构建打印的目录，输出文件名需尚未占用。

```powershell
npm run build:race -- --standard --replays $races --output tmp/base.html
npm run build:race -- --hd --replays $races --output tmp/hd.html
npm run build:race -- --uhd --replays $races --output tmp/uhd.html
node circuit-hd/verify.mjs tmp/uhd.html
node circuit-hd/test-view.mjs tmp/uhd.html $races
node circuit-hd/bench.mjs tmp/base.html tmp/hd.html tmp/uhd.html
```

基准在离线 Chrome 内交替测量各版本。每站测发车与首弯跟车，巴库测发车与 T8。按固定回放时间推进，批次前后同步读回一个像素，取各批平均帧耗时的中位数。默认 1600 × 900、5 轮、每轮 36 帧，可用环境变量 `WIDTH`、`ROUNDS`、`FRAMES` 调整。原始数据和截图在 `tmp/render-时间戳`。该指标包含渲染和界面更新，不代表显示器实际帧率或每一帧的上限。

### 2026-12-13 本机对照

Windows 上的 Intel Graphics、Chrome 无头模式、WebGL 2 和 D3D11。三个 RacingLine 离线包使用同一批双车 12 圈回放，示范赛车线开启。每个场景测 5 轮，1600 × 900 每轮 36 帧，3840 × 2160 每轮 12 帧。下表单位为毫秒/帧，取各场景中位数再等权平均。

| 画幅 | 对照范围 | 基准 | UHD | 变化 | 最大场景增幅 |
| --- | --- | ---: | ---: | ---: | ---: |
| 1600 × 900 | 普通版四站 8 景 | 4.64 | 4.58 | −1.3% | +24.3% |
| 1600 × 900 | HD 五站 10 景 | 8.22 | 4.61 | −43.9% | −35.5% |
| 3840 × 2160 | 普通版四站 8 景 | 13.15 | 14.32 | +8.8% | +38.7% |
| 3840 × 2160 | HD 五站 10 景 | 21.42 | 14.44 | −32.6% | −23.6% |

相对 HD，全部测试场景耗时均下降。相对普通版，摩纳哥首弯在两种画幅均超过 15% 增幅，分别由 3.70 增到 4.60 毫秒、由 11.71 增到 16.24 毫秒。其余七个场景均在限额内。未覆盖其他显卡、全圈尾延迟、22 车负载、显存峰值或线上服务器压测。

已核对五站包内回放，除查看器附加的示范线外，全部比赛字段与输入回放一致。离线播放没有服务器请求。UHD 文件 145,805,394 字节，HD 文件 152,176,997 字节，普通版 75,820,988 字节。若改用服务器分发，需单独计入下载流量。

## HD

用支持 WebGL 2 的 Chrome 或 Edge 打开离线 HD 或 UHD 文件。默认停在巴库第一圈 T8 城堡弯前，按「播放」看入弯，按「跟车」从相同进度切换视角。三维模式左下角可重看「T8 城堡弯」、跳到「古城上坡」或回到「发车区」。这三个巴库机位会按所选车手定位回放。拖动旋转、右键平移、滚轮缩放，双击复位。

九站均可在页面内下载 GLB 和 JSON，也可用下方核验命令批量导出模型。旧四站 HTML 继续保留。

## 巴库城市赛道

[巴库模型](models/baku.glb) · [赛道数据](baku/baku.json) · [四车六圈回放](baku/baku.json.gz)

按 [FIA 2026 赛道图和维修区图](https://www.fia.com/system/files/decision-document/2026_azerbaijan_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf#page=2) 设置单圈 6,003 米，三段 2,033 / 2,025 / 1,945 米，20 弯、60 道检查门，维修区在行进方向左侧。T8–T9 采用 [F1 赛道指南](https://www.formula1.com/en/latest/article/circuit-guide-everything-you-need-to-know-about-the-baku-city-circuit.320UGBNQu2ALdgAtax1gRn) 的 7.6 米最窄路宽。高差参考 [F1 高程资料](https://www.formula1.com/en/latest/article/highs-and-lows-which-f1-track-has-the-most-elevation-changes-.7I9JEcBw3R2AqXbnJ6hyvc.7I9JEcBw3R2AqXbnJ6hyvc)，T13 附近为最高点。沿线坡度、其余路宽、弯心、维修区位置和建筑均为近似。T6–T7 与 T19–T20 的相向街道预留了中央隔离带。

[原始坐标](baku/az-2016.geojson) 来自 [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits/blob/fda4a2f74728fa033c81ba8d3b628966a4a095d2/circuits/az-2016.geojson)，© Tomislav Bacinger，[MIT 许可](../tracks/source/LICENSE.md)。`node circuit-hd/baku/build.mjs` 仅在没有 baku.json 时生成数据。巴库可在本地比赛与 HD、UHD 中使用，不进入天梯赛历。

GLB 内嵌路面、胎印、围网、观众和环境纹理。动态阴影、天空与雾效由预览页渲染。路肩和周边建筑为程序化近似，未测绘。裁判只读原赛道参数，新增的路肩、树木、标牌等不参与碰撞。默认维修区布局来自打包时的多圈回放，导入不同车数的回放不会重建维修位。

## 独立构建

HD 与 UHD 共用本目录的模型生成器和查看器。构建使用现有 Node 24、Three.js 和 Playwright Core，测试使用本机 Chrome。在 FM 根目录运行以下命令。输出选用不存在的新文件名和目录，避免覆盖原有数据。

```powershell
npm ci --ignore-scripts
python -B -X utf8 circuit-hd/baku/demo.py
npm run build:race -- --hd --output circuit-hd/preview-new.html
node circuit-hd/verify.mjs circuit-hd/preview-new.html circuit-hd/models-new
node circuit-hd/test-view.mjs circuit-hd/preview-new.html
```

新构建的九站演示均为 Attack、Pace 和 Vector 驾驶相同 Astra 的 12 圈比赛，使用 Python 3.10+。直接运行不带参数的巴库脚本仍保留旧六圈演示，生成旧回放需要 g++ 或 clang++。若已构建普通版，可在 `--hd` 后追加 `--replays tmp/viewer-日期时间/short`，路径用上次构建时打印的目录。核验脚本直接读取已打包文件，对照赛道数据、主路面边界和检查门，并可将 GLB 导出到第二个参数指定的目录。浏览器测试的可选第二个参数用于导入摩纳哥回放，需要文件名含 monaco。

沿用[赛道数据许可](../tracks/source/LICENSE.md)与[项目资产署名](../README.md#来源与许可)。完整署名保留在离线文件中。
