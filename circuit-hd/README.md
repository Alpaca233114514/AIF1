# AIF1 五站赛道 HD

用支持 WebGL 2 的 Chrome 或 Edge 打开 [五站离线版](AIF1-Circuits-Baku.html)。默认停在巴库第一圈 T8 城堡弯前，按「播放」看入弯，按「跟车」从相同进度切换视角。三维模式左下角可重看「T8 城堡弯」、跳到「古城上坡」或回到「发车区」。这三个巴库机位会按所选车手定位回放。拖动旋转、右键平移、滚轮缩放，双击复位。

五站均可在页面内下载 GLB 和 JSON，也可用下方核验命令批量导出模型。旧四站 HTML 继续保留。

## 巴库城市赛道

[巴库模型](models/baku.glb) · [赛道数据](baku/baku.json) · [四车六圈回放](baku/baku.json.gz)

按 [FIA 2026 赛道图和维修区图](https://www.fia.com/system/files/decision-document/2026_azerbaijan_grand_prix_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf#page=2) 设置单圈 6,003 米，三段 2,033 / 2,025 / 1,945 米，20 弯、60 道检查门，维修区在行进方向左侧。T8–T9 采用 [F1 赛道指南](https://www.formula1.com/en/latest/article/circuit-guide-everything-you-need-to-know-about-the-baku-city-circuit.320UGBNQu2ALdgAtax1gRn) 的 7.6 米最窄路宽。高差参考 [F1 高程资料](https://www.formula1.com/en/latest/article/highs-and-lows-which-f1-track-has-the-most-elevation-changes-.7I9JEcBw3R2AqXbnJ6hyvc.7I9JEcBw3R2AqXbnJ6hyvc)，T13 附近为最高点。沿线坡度、其余路宽、弯心、维修区位置和建筑均为近似。T6–T7 与 T19–T20 的相向街道预留了中央隔离带。

[原始坐标](baku/az-2016.geojson) 来自 [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits/blob/fda4a2f74728fa033c81ba8d3b628966a4a095d2/circuits/az-2016.geojson)，© Tomislav Bacinger，[MIT 许可](../tracks/source/LICENSE.md)。`node circuit-hd/baku/build.mjs` 仅在没有 baku.json 时生成数据。巴库只在 HD 演示进程加载，普通比赛目录和天梯赛历保持不变。

GLB 内嵌路面、胎印、围网、观众和环境纹理。动态阴影、天空与雾效由预览页渲染。路肩和周边建筑为程序化近似，未测绘。裁判只读原赛道参数，新增的路肩、树木、标牌等不参与碰撞。默认维修区布局来自打包时的多圈回放，导入不同车数的回放不会重建维修位。

## 独立构建

源文件基于本项目 tracks 的模型生成器、查看器和测试单独维护。没有改动原始源文件、赛事包、CLI 或实时比赛入口。构建使用现有 Node 24、Three.js 和 Playwright Core，测试使用本机 Chrome。在 AIF1 根目录运行以下命令。输出选用不存在的新文件名和目录，避免覆盖原有数据。

```powershell
npm ci --ignore-scripts
python -B -X utf8 circuit-hd/baku/demo.py
npm run build:race -- --hd --output circuit-hd/preview-new.html
node circuit-hd/verify.mjs circuit-hd/preview-new.html circuit-hd/models-new
node circuit-hd/test-view.mjs circuit-hd/preview-new.html
```

巴库演示脚本会复算已有回放，缺少回放时调用项目的 Python 与 C++ 车手生成六圈演示，需要 Python 3.10+ 及 g++ 或 clang++。本次离线版其余四站沿用 tmp/gp-demo-final/short 的四车六圈回放。上述构建命令默认生成缺少的车模和其余四站的双车回放。若已构建普通版，可在 `--hd` 后追加 `--replays tmp/viewer-日期时间/short`，路径用上次构建时打印的目录。核验脚本直接读取已打包文件，对照赛道数据、主路面边界和检查门，并可将 GLB 导出到第二个参数指定的目录。浏览器测试的可选第二个参数用于导入摩纳哥回放，需要文件名含 monaco。

沿用[赛道数据许可](../tracks/source/LICENSE.md)与[项目资产署名](../README.md#来源与许可)。完整署名保留在离线文件中。
