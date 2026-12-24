# AIF1 车库

在仓库根目录执行 `npm ci --ignore-scripts` 安装依赖。用 `npm start` 启动[本地车库](http://127.0.0.1:5173/)，或用 `npm run pack:garage` 生成 `AIF1-Garage.html`，在支持 WebGL 2 的 Chrome 或 Edge 中离线打开。打包只写新文件，可用 `npm run pack:garage -- my-garage.html` 指定文件名。

## 看车与摄影

- 底栏切换涂装，「全部涂装」展示 25 支车队、[08 Yakumo 和 09 Saigyouji 社区车衣](s01.md)、00 号秋日限定和素车。按 A、D 切换涂装，左右方向键切换机位。可用 `?livery=gemini#left` 指定初始涂装和机位。
- 拖动旋转，滚轮缩放，右键拖动平移，双击复位。L 切换日夜，R 开关环绕，H 隐藏或显示界面。
- 按 P 打开摄影模式。照片沿用当前构图，长边可选 1920、2560、3840 像素。每像素采样 8、32、128 或 256 次，首轮完成后即可保存 PNG。停止拍摄会保留最近一张完整照片。也可直接保存不带界面的预览。
- 「导出模型」下载当前车辆的 GLB。素车直接导出原始车体，涂装车内嵌贴图。

## 车体和涂装

[车库](../car.js)与回放共用 `assets/chassis-low.glb`。换装沿用当前机位，连续选择时以最后一次为准。[车队配色和编号](../liveries.js) 与[贴图布局](../paint.js) 分开维护。03、04、06 号沿用[原配色](../legacy.js)。06 是白龙 Astra，16 是绿白 Astra，88 军需官使用 `quartermaster-race`。

启动服务或打包时逐车查找 `assets/<车队键>.png`，缺图时再找 `tmp/meow-wraps/<车队键>.webp`。两处都缺图的车队会在终端列出，使用配色和车号。更换素材后重启服务或重新打包。

离线打包使用本机 Chrome（Edge 可设 `$env:AIF1_BROWSER='msedge'`）将人物、条纹和车号烘焙到同一张 3072 × 2048 WebP。车库保留「查看原画」，导出 GLB 和回放使用整张车衣。用 `npm run test:garage -- --check-wraps` 检查齐备的 25 款车衣，测试会在断网页面中移除原画并比对导出模型侧箱像素。含图成品请保留在本机。

<a id="adachi-00-秋日车库"></a>

## adachi 00 秋日涂装

![00 号秋日双人版、鼻锥接缝修复前后对比和前翼小翼](adachi-autumn.jpg)

在「全部涂装」中选择 00 号秋日限定，或用 `?livery=adachi` 打开双人版。默认使用[社区侧箱贴图](../assets/community/adachi.webp)，两侧人物顺序一致，字标正读。点「查看贴图」可查看成品，点「换图」可载入本地 JPEG、PNG 或 WebP。横图居中，竖图按 750 × 1334 的上半部构图等比缩放。1420 × 710 的 WebP 作为已排版的侧箱图直接使用。

「车衣」导出 1420 × 710 的 `adachi.webp`，可放入 [Meow 的车衣目录](arena-web.md#赛车设定与车衣)。「导出模型」生成 `00-adachi-autumn.glb`，可用于赛事回放。

以下命令可让离线车库默认展示 00 号双人版。指定 JPEG 或 PNG 时，用该文件替代社区贴图。`--race` 在选图工具旁显示「赛事回放」，本地文件链接同目录的 `adachi-race.html`，HTTP 页面链接相对路径 `./race`。

```sh
node garage/pack.mjs adachi.html --autumn
node garage/pack.mjs adachi-preview.html --autumn liveries/cover.jpg --race
```

00 号车衣署名 soyo174。《安达与岛村》秋日双人插画署名 ©Moke Yuzuhara/Hitoma Iruma 2020。仓库提供排版后的侧箱图和展示图。原画、导出的 GLB 和离线 HTML 留在本机。

将导出的 GLB 放入 `liveries/` 后，可按下例打包回放。`tmp/grid/回放/` 需含相应的 `.json.gz` 文件。用实际参赛车手名替换 `--livery` 后的 `adachi`，只有名字完全匹配的车手使用这台车。打开回放时可加 `?driver=adachi&view=orbit&angle=side` 查看侧面。

```sh
npm run build:cars
node tracks/pack.mjs tmp/grid adachi-race.html --livery adachi liveries/00-adachi-autumn.glb
node circuit-hd/pack.mjs tmp/grid adachi-hd.html --fuhd --livery adachi liveries/00-adachi-autumn.glb
```

## 验证

`npm test` 检查服务和换装，`npm run test:garage` 检查默认离线文件。追加 `-- --photo` 实测 1920 × 1080、每像素 8 次采样的摄影输出。生成三款回放车模后，可用 `node itasha/test.mjs` 检查秋日车衣和回放打包。测试默认使用 Chrome，可设置环境变量 `AIF1_BROWSER=msedge` 使用 Edge。

## 角色来源

- [Meow 原仓库](https://github.com/chen-006/meow-ai-arena) 的 art/ 原画按 [MIT](meow-LICENSE.txt) 署名。角色形象设计参考：小叶子XIYZ（B 站）／美术和制作：喵了个猫了个咪了个猫。新形象参考自小叶子XIYZ 的设计，由节目组制作。军需官为节目组原创。
- 绿白 Astra 使用 Meow 的 `art/portraits/GPT_大_Astra.png` 作参考，按原立绘的眼型、微笑和头部倾角重画。Sol、Fable、Opus 沿用本地已有角色贴图。文心大、小以 Meow 主力总览为参考，军需官以 `art/portraits/军需官.png` 为参考。Sonnet 使用 [Meow 旧头像](https://github.com/chen-006/meow-ai-arena/blob/main/ctf/renderer/assets/avatars/Sonnet.png) 参考，该目录的 [NOTICE](https://github.com/chen-006/meow-ai-arena/blob/main/ctf/renderer/assets/avatars/NOTICE.md) 将旧头像排除在 MIT 之外。
- 原三款和 DeepSeek、GLM、Grok、Kimi、MiMo、千问、豆包沿用已有贴图。其余七张小形态按[蓝色大肥鱼](https://xn--pssy23gqgbz2d718b.com/)的角色设定和本地原图的配色，以文字描述做新的小形态。MiMo 原设 @甶丶，沿用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)。多数其他原设来自 [ZipZipPipe](https://space.bilibili.com/4168597)。画集内的来源清单列出本地已有记录。部分旧稿无完整来源记录。
- 角色图、画集和打包成品保留在本机。未确认整套角色图的对外发布和商业授权。车体与角色图的授权分开，车体署名及许可见 [README](../README.md)。

## 壁纸和角色素材

运行 `node pack-art.mjs AIF1-Art` 从本地素材复制原版 PNG 到新目录。运行 `node test-art.mjs AIF1-Art` 验证离线预览、查找、原图和透明背景。打开目录内的 `index.html` 浏览，单击预览，左右方向键翻页，Esc 关闭。浏览器从本地文件打开时用「打开原图」查看或另存。

主力和扩展横图均为 1774 × 887。军需官透明全身像 1024 × 1536 和头像 1254 × 1254 在第三组。立绘与头像中的拟制赞助标记仅为赛车服设计元素。

## 本轮内置 ImageGen 提示词记录

原三款的历史提示词见 [PROMPTS.md](../PROMPTS.md)。首版复用了十四张横图，随后单独重画了 16 号绿白 Astra。下列补画提示词中的赛事字样已统一为 FM，原图未改。横图先使用共用段，后追加各自的角色段。军需官正式稿从原立绘重做，再以新全身像引导头像和横图，使用各自完整提示词。

### 横图共用段

Create ONE finished professional Japanese itasha vinyl texture, 2:1 ultra wide landscape, full bleed rectangular graphic. Flat 2D anime artwork ready to map onto an F1 sidepod. NOT a picture of a vehicle. Single large close-up face and collar, head upright in the middle, both eyes and smile entirely inside the central 28 percent of the image width, eyes just below mid-height. Face looking slightly to viewer's left, gaze toward us. Allow the very top of the head to crop slightly. Hair, layered curved speed ribbons and graphic motifs run all the way out of the right and left edges. Intentional negative space between sharp shapes. High-end detailed cel illustration, delicate crisp linework, expressive luminous iris rendering, rich shadows and controlled highlights, premium motorsport art direction. Completely wholesome, fully covered high collar. No lettering, no words or digits, no border, no car, no mockup, no additional faces, no frames, no blank backdrop.

### sonnet

参考文件 `references/arena/ctf/renderer/assets/avatars/Sonnet.png`。

Character reference is Meow's Sonnet avatar. Match her exact original features: short cinnamon orange bob and curled ahoge, round warm honey-brown eyes, soft smiling cheeks, orange daisy at viewer right with black and white hanging ribbons and a pearl chain, ivory ruffled collar, black bow. Give her a bright, playful little-sister expression. A delicate apricot, ivory, and burnished orange wrap with deep black calligraphic racing arcs, tiny daisy petals, and elegant gold edge pinstripes. Do not replicate the avatar's circular frame.

### quartermaster-alt

参考文件 `tmp/main22.png`。

Use the reference sheet ONLY for the QUARTERMASTER in row 3 column 6, 军需官.png, the blonde wearing the olive peaked cap. Only her, isolated. Confident young adult with long honey blonde hair, soft golden brown eyes, confident wink and smile, dark olive officer cap with scarlet piping and a fictional pierced round gold coin badge. Special outfit: tailor a modern high-collar Formula One driver's racing suit, forest green Nomex, sculpted padded shoulders with black HANS straps, ivory chevron epaulettes, fine gold piping, scarlet tabs and quilted fabric seams, coin insignia. Show enough of both shoulders for this bespoke race suit to be clear while keeping face big. Emerald olive graphite vinyl with gold coin rings and a red and cream chequered flag trailing in the wind. No military gear, no real insignia. Disregard all other cells, labels and backgrounds.

### ernie

参考文件 `tmp/main22.png`。

Use only the girl 文心_大.png in reference row 4 column 3 as the character. Wenxin, elegant serene elder sister, long flowing ultramarine cobalt hair turning periwinkle at tips, white flower hairpins and cyan beads in a Chinese double-loop updo, blue eyes, white and royal blue embroidered Mandarin collar. Porcelain white and intense cobalt wrap, flowing fine blue ink waves, small gilded gingko leaves, fine jade blue streaks. Ignore the rest of the sheet, only one portrait.

### ernie-s

参考文件 `tmp/main22.png`。

Use only 文心_小.png in reference bottom row column 4. Wenxin little sister, adorable cheerful chibi face with big blue eyes and a joyful open smile, vivid bright royal blue hair in two high round buns with short side tails, white flower hair ties, straight fluffy fringe and a blue sailor collar with white trim. Light sky blue and milky white wrap with playful indigo strokes, cyan splashes of ink and a paper swallow motif. Ignore all other cells and labels.

### gemini-s

Gemini little sister in cute chibi anime proportions. Periwinkle cat ears with pink centers, little side buns, shoulder length flowing violet-blue hair with lilac-pink tips, large prismatic four-point star clip, navy sailor collar. Viewer-left raspberry eye and viewer-right honey-gold eye, playful open laughing smile. Shimmering lilac, candy pink and cyan ribbons over deep indigo, scattered oversized glassy four-point stars, magical pastel aurora.

### deepseek-s

DeepSeek little sister, chibi, round face, large bright blue eyes, energetic smile, chin length cornflower blue bob, navy whale-fin ear accessories, white ruffled headband with blue bows, blue sailor collar. A small graphic diving whale tail on the far right among bright aqua foam, electric cobalt wave ribbons on seafoam white. Fun, fresh ocean splash.

### glm-s

GLM little sister, adorable chibi anime girl, fluffy black fox ears tufted white inside, straight short raven hair with blunt bangs, white lace hair ribbon, curious bright gray-lavender eyes, mischievous grin, royal blue satin ribbon at her white ruffled high collar. Flowing stripes like folding book pages in sharp black, pearly white, ice blue and lavender over midnight graphite, ink diamonds.

### grok-s

Grok little sister, exuberant chibi gothic princess, round sky blue eyes, little pointed ears, golden blonde hair in two short curled pigtails with black satin bows, tiny black bat wing and crescent hair tiara, grin with one tiny fang, fully covered black high collar with white lace. Swooping warm gold ribbons and crimson bat silhouettes over obsidian-black and vivid raspberry highlights.

### kimi-s

Kimi little sister, dreamy chibi girl with big violet eyes and a gentle smile, bobbed silver white wavy hair, little side ponytail, white ruffle headband, gold crescent and iridescent triangular hair clip, navy and white lace collar. Flowing curved piano key ribbons like a musical staff, dark celestial blue with ice lavender and fine sparkling silver constellation arcs. A thin rainbow speedline.

### mimo-s

MiMo little sister, very cheerful chibi, two white cyber rabbit ears with orange and black accents, pearly silver-white hair in short pigtails, orange four-petal hairpin, amber eyes with star-shaped catchlights, cheerful round face, white and orange racing jacket collar. Bold orange, warm white and graphite geometric telemetry bands, tiny neon tangerine squares and sweeping carbon lines.

### qwen-s

Qwen little sister. Chibi girl with round violet eyes, a playful smile, periwinkle blue-purple hair in two small buns, tiny blue round cap decorated with white flowers and blue tassels, white and deep blue Chinese high collar embroidered with thin gold. Pale lilac, imperial purple and white ribbons made of folded fan pleats, thin gold traditional cloud scrolls and plum blossom petals.

### quartermaster-race-full

Costume redesign for the character in the supplied ORIGINAL MEOW reference. Draw a new, polished, full-body character sprite in a vertical format with transparent background. She is now a professional FORMULA ONE DRIVER on Grand Prix media day, posing with a gorgeous glossy matching Formula racing helmet tucked under one arm. The identity stays exactly Meow's 军需官: same face, smug toothy little grin with a single fang, both half-lidded vivid green eyes, tilted head, golden blunt bangs and long blonde twin ponytails held with two square-holed round gold Chinese coins. Keep the recognizable peaked cap with square-hole coin badge on her head as the only original costume accessory.
DRAMATIC COSTUME CHANGE from the neck down: unmistakable modern top-tier Formula One team one-piece racing overalls, predominantly PEARL WHITE, bold asymmetric SCARLET RED shoulder and outer leg panels, deep emerald green sweeping side inserts, black ribbed stretch panels at inner elbows and knees, padded extraction loops on shoulders, tall red overlapping velcro neck tab, very visible broad black velcro racing waist belt, stitched cream quilting, natural garment folds. Real pro racing team graphic design is essential: giant readable italic "FM" wordmark across the chest, large black "88" race number on the thigh, multiple small, crisp, colorful fictional motorsports sponsor patches with geometric symbols on BOTH sleeves, breast and collar, little checkered flag patch and gold coin team crest. High contrast white and red gauntlet driving gloves, thin-soled high-top red race boots with ankle straps. Helmet has mirrored black visor, tear-off strip and aerodynamic shell, white, green and red stripes with a gold 88. One arm firmly cradling helmet against her hip, other gloved hand on waist, both feet apart. No jacket, no shoulder chevrons, no military uniform, no skirt or cape, no brown boots, no abacus in hands. Keep the reference's precise detailed 2D anime game illustration style and proportions. ENTIRE cap to soles in frame, visible padding on every side. No surrounding text, floor or scenery, no halo. Real clear alpha background.

### quartermaster-race-avatar

Reference is a definitive character model sheet: preserve this same mischievous girl, exact Meow 军需官 facial identity, blunt blonde bangs, two long golden twin ponytails and gold square-hole coin ties, peaked olive cap with burgundy band and gold square-hole coin badge, green half-lidded eyes, tiny fang, tilted head and her self-satisfied grin. Keep her very recognizable Formula 1 driver outfit in the image: pearl white racing overalls, vivid red racing collar, red shoulder support loops, red sleeves with sponsor patches, dark emerald side stripes, gold team crest. Draw a new square 1:1 transparent portrait avatar of her head, shoulders and upper chest in the same style. Frame just wide enough to show the entire peaked cap and the racing shoulder patches, and "FM" on the scarlet neck tab. Center the face, let the hair flow down. No hands or helmet, no surrounding type, no border, no shadow or glow. Clean transparent background, usable as a game driver icon, remains legible when small.

### quartermaster-race

Reference is a definitive character model sheet: preserve this same mischievous girl, exact Meow 军需官 facial identity, blunt blonde bangs, two long golden twin ponytails and gold square-hole coin ties, peaked olive cap with burgundy band and gold square-hole coin badge, green half-lidded eyes, tiny fang, tilted head and her self-satisfied grin. Keep her very recognizable Formula 1 driver outfit in the image: pearl white racing overalls, vivid red racing collar, red shoulder support loops, red sleeves with sponsor patches, dark emerald side stripes, gold team crest. Draw a full-bleed flat Japanese itasha wrap texture as a beautiful 2:1 horizontal wallpaper, opaque art from edge to edge. Isolate one large head-and-shoulders portrait, face centered between 36% and 64% of image width, eyes at 47% height. Show upper torso and both racing shoulders clearly with graphic patchwork but NO words, letters or numerals on this version. Hair streams to both sides. The backdrop has dynamic red, dark emerald and pearl white racing ribbons, flowing chequered flag, thin gold pinstriping and gold square-hole coins flying at the outer edges. Vivid sophisticated anime cel rendering. Only one portrait, no hands, no helmet, no car, no frame, no text. Wide 2:1 aspect.

### quartermaster-full（旧稿）

The supplied transparent character illustration is the sole character reference. Draw the exact same Meow 军需官 girl in her original charming super-deformed anime proportions, same face, colors, thin lines, watercolor cel finish, and head tilt. Essential details: bright GREEN half-lidded eyes, straight blunt golden bangs with a single loose curved flyaway, long flowing blonde twin ponytails NOT braids, two gold Chinese cash coins with open SQUARE holes as hair ties. Same oversized tilted olive peaked cap with wide burgundy band and ONE gold round coin badge with square hole on the front. Mischievous smug open grin showing a tiny fang, both eyes open. ONLY replace her uniform with a professional Formula 1 driver's long sleeve, high-collared, fully closed ONE PIECE racing suit with trousers. Olive green padded quilted fabric, muted wine red panels at sides, two slim ivory chevrons on each shoulder, narrow gold piping, burgundy collar tab, square-hole coin patch over heart, cream racing gloves, dark brown low-profile racing boots with gold laces. No skirt, cape, necktie or military gear, no letters, no sponsors, no captions. Create a single FULL BODY game character sprite in a vertical portrait format on true transparent background. Show entire cap, both ponytails and both shoes within frame with comfortable margins. Match the posture and playful attitude of the original, one gloved hand at hip, other holding up her iconic wooden abacus with small golden beads. No shadow, no decorations or backdrop.

### quartermaster-avatar（旧稿）

Create a square 1:1 transparent game avatar, close-up head and shoulders of this exact F1 quartermaster character in this exact racing outfit. Center her face in the frame, retain her whole olive peaked cap with burgundy band, square-hole coin emblem and the pair of matching gold coin hair ties, her green half-lidded eyes with smug grin, blonde straight bangs and twin ponytails, white double chevrons and red neck tab of olive racing suit. Match the facial features, colors, tiny fang and line style precisely. No hands or abacus, no outline frame, no background, no extra patterns, no glow, crisp clean alpha edges, readable at small icon size.

### quartermaster（旧稿）

Create ONE finished professional Japanese itasha vinyl texture, 2:1 ultra wide landscape, full bleed rectangular graphic. Flat 2D anime artwork ready to map onto an F1 sidepod. NOT a picture of a vehicle. Single large close-up face and collar, head upright in the middle, both eyes and smile entirely inside the central 28 percent of the image width, eyes just below mid-height. Face looking slightly to viewer's left, gaze toward us. Allow the very top of the head to crop slightly. Hair, layered curved speed ribbons and graphic motifs run all the way out of the right and left edges. Intentional negative space between sharp shapes. High-end detailed cel illustration, delicate crisp linework, expressive luminous iris rendering, rich shadows and controlled highlights, premium motorsport art direction. Completely wholesome, fully covered high collar. No lettering, no words or digits, no border, no car, no mockup, no additional faces, no frames, no blank backdrop. The reference is the exact character and outfit, Meow's quartermaster. Keep her playful smug open grin with tiny fang, both bright GREEN half-lidded eyes looking at us, blunt straight golden bangs, flowing blonde twin ponytails with square-hole coin hair ties, OLIVE cap and burgundy band with one gold square-hole coin. Show olive F1 race suit collar with burgundy tab and double ivory chevron shoulders. No hands, no abacus. Racing background in deep olive green and cream with gold square-hole coin motifs, sweeping burgundy and ivory checkered flag ribbons. Match her identity precisely. Render a solid opaque wide panorama.

### astra（16 号绿白修订版）

内置 ImageGen 以 `references/arena/art/portraits/GPT_大_Astra.png` 为唯一图像参考，使用以下完整提示词。成品为 `assets/astra.png`，车库和壁纸共用。

Identity-preserving illustration edit. Use the supplied Meow GPT_大_Astra character artwork as the exact model. Make a faithful enlarged detail of HER ORIGINAL FACE and upper shoulders, then extend the hair and background on both sides to create a wide 2:1 panorama. Treat her face as a locked drawing: copy the exact proportions, the very slight head tilt towards the viewer's right, same gaze, same soft cheek contours, same little pointed chin, same delicate fine light lines, same small understated nose, and the same tiny gentle closed mouth smile as the original. Keep her original clear open soft green eyes with luminous irises and subtle lashes, exactly the original size and spacing relative to the face. Preserve the fresh, sweet, calm expression. Do not age up or down, glamorize, add lipstick or change to a different anime style. Precisely retain her original airy pale mint long wavy hair, wispy layered bangs, large dark green satin bow with its white-and-green interlocking knot ornament on the viewer's left, white ruffle collar and small green neck bow with gold clasp. Copy the light, soft pastel anime shading and fine detail of the reference. Frame as a close-up of one face and shoulders, face centered at x=50%, eyes around y=48%. Let her long wavy hair unfurl gracefully across the width. Behind her, extend a clean rich emerald green graphic with flowing pearl-white ribbons, delicate gold pinstripes and a subtle green-and-white racing check at the far edge. Full bleed opaque horizontal 2:1 banner, no other faces, no hands over the face, no text, no car, no border. The portrait must look exactly like a close-up of the supplied illustration.
