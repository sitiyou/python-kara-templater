# 配置开发环境

安装从源码构建 kara-templater 所需的原生库、Rust 工具链和 Python 检查工具。如果你在仓库签出目录中开发，而不是直接安装预构建的 Wheel，请按本页配置环境。

## 前置条件

从源码构建需要 Python 3.12 及以上版本、C++17 编译器，以及 Cargo 和 Rust 1.87 及以上版本：

- **原生文本扩展**（`kara_templater._text_native`）：链接 `native/text/` 中的 Rust 桌面字体注册表和排版引擎，以及 FreeType、HarfBuzz、FriBidi 和 Fontconfig（构建 FreeType 与 Pillow 时还需要 `libpng`）。
- **Rust 场景核心**（`native/core/`）负责歌词排程、分块时间索引、着色器翻译与 Hook 封装，Python 包会加载对应平台的动态库。
- **内置 WGSL 翻译器**（`_kara_wgsl`）：从 `native/wgsl/` 中的锁定 Rust 工程编译而来，用于校验 WGSL 材质并转译为 GLSL，供浏览器预览和着色器播放使用。

修复后的 Wheel 已经打包好 `_kara_wgsl` 和编译产物，下游用户无需安装 C++ 或 Rust 工具链。

## WebAssembly

编译浏览器与 Worker 共用的核心，并运行 JavaScript 绑定测试。

```sh
rustup target add wasm32-unknown-unknown
python -m tools.build_wasm
node native/core/test.mjs build/wasm/kara_core.wasm
```

将 `build/wasm/` 的内容放在同一服务目录，为 Wasm 文件设置 MIME 类型 `application/wasm`。

```js
import {createLyricEngine} from "./wrapper.mjs";

const module = await WebAssembly.compileStreaming(fetch("./kara_core.wasm"));
const engine = await createLyricEngine(module);
const event = engine.readAssText(String.raw`{\k25}春|は{\k25}#|る`);
const lyric = engine.projectLyrics(event.text, event.timing, {start: 1, cues: event.cues});
// 一个正文单元带有两段注音，演唱区间为 1.0 到 1.5 秒。
```

对于在其他组编辑期间保持不变的组，可调用 `engine.prepareSceneBranch(nodes)` 保存快照。每个节点提供 `id` 和以秒为单位的 `lifetime` 起止时间。子节点的 `parent` 指向本分支中先出现且种类为 `"group"` 的父节点。绘制节点接受整数 `layer`（大整数可用 `BigInt`）和布尔值 `extruded`。节点的 `dependencies` 可以引用任意分支中的可视对象 ID。按当前场景顺序调用 `engine.joinSceneBranches(branches)` 可解析引用并求出与祖先生命期的交集。返回值用从零开始的索引指向依次连接的各分支节点，包括依赖顺序 `order`、起止时间交错排列的 `windows`、每个节点继承的引用标记 `referenced`，以及按播放顺序排列、含节点索引 `index` 和侧面标记 `side` 的可见绘制列表 `paints`。同一快照可以多次组合，用完后调用其 `close()`。

使用 `engine.scanlineStrips(path, {width, softness, rows})` 将移动光带展开成互不重叠的裁剪区域。路径点为 `[局部秒数, 中心横坐标, 每像素的局部长度]`。每条色带包含区间、强度、着色和宿主所属的唱前或唱后侧（`sungPaint`、`sungHost`），以及可放入 `definitions.clips` 的局部 `clip`。成对字形可设置 `sides`，用 `sameCoverage` 和 `samePaint` 描述两侧的覆盖和着色是否相同，反向扫色设置 `reverse`。`clip.keyData` 为小端 float64 记录组成的 `Uint8Array`，每条记录依次保存时间、左、上、右、下边界。Python 裁剪定义可接收相同的字节。`rectangleAt` 支持二进制或可读关键帧。`editRectangle(keys, edit)` 返回二进制关键帧，保留瞬时跳变的两侧。可用 `{type:"rows", top, bottom}` 限制纵向范围，`{type:"trimEnd", time}` 保持截断位置，`{type:"release", time}` 从指定时刻显示整个绘制对象，或用 `{type:"outside", paths, offset, left}` 在移动光带之外保留原有扫色。

构造带多层着色的字形时，可调用 `engine.planHighlightPaint(layers, {tilt, scale, blendGlow})`。先传入未唱部分的样式，再传入各高亮样式。每层可包含 `border`、`blur`、`shadowX`、`opacity`、`rimWidth` 和 `glow`。光晕使用整数 RGB 颜色、描边宽度、模糊和不透明度。结果包含字形局部坐标下的公共裁剪留白、各层外描边宽度与光晕的有效不透明度，以及光晕的相对层级。单次连续扫色可设置 `blendGlow: true`，返回的非空 `blend` 给出一个连续光晕的两个端点不透明度。存在外描边时，字面的阴影由外描边承载。

构建可编辑绘制对象时，单次定时扫色传入 `stack: "wipe"`，投影高亮传入 `stack: {projected: {body: [left, right], highlights}}`。按输入顺序为各个高亮提供 `[priority, passes]`，每段使用正文坐标系的 `[left, right, reverse]`。结果的 `stack` 从未唱样式开始，随后按优先级稳定排列。每项包含输入样式序号 `paint`、区域数 `regions`、从零计数的字面绘制序号 `face`，以及可选的外描边序号 `rim` 和光晕序号 `glow`。访问后续区域时，为绘制序号加上 `regionIndex * stride`。混合光晕占用未唱样式的光晕位置。

使用 `engine.planTimingHighlights({length, cells, units, wipe, reverse, readingUnits, vertical, studio, rightToLeft})` 编排已测量的歌词行。源文本长度和各单元的 `range` 以 Unicode 码点计数，`cells` 与 `measureTextRanges` 共用。按时间顺序将各音符写入 `notes`，每项为 `[起始秒, 结束秒, 注音或 null]`。`axis` 是测量得到的左右边界，竖排时取上下边界；设为 null 则只保留时序。单元可指定 `repeat`，并通过 `colors` 为每个音符指定整数颜色或 null。返回值为每个单元提供扫描线的 `parts`（起止秒和归一化进度）和着色 `layers`，每层包含由 `[起始秒, 结束秒, 左边界, 右边界, 轮次]` 组成的 passes。默认启用扫色，单元内换色会生成可独立操作的分段图层。

浏览器可通过 `engine.prepareTimeline(clips)` 采样动画状态。返回的函数接收基础状态和以秒为单位的局部时刻。每个片段包含 `start`、`duration`，以及可选的 `hold` 和 `compose`。例如，`engine.prepareTimeline([{start: 1, duration: 2, target: {position: [8, 4]}}])({}, 2)` 返回 `{position: [4, 2]}`。稀疏目标可设置位置、缩放、切变、阴影偏移（`shadow`）、旋转、不透明度、`face_opacity`、描边宽度、模糊和填充或描边的 RGB 字节三元组。省略的基础通道采用 Python `VisualState` 的默认值。相对动画支持 `type: "fadeIn"`、`"fadeOut"`、`"jump"`（可选 `height`）和 `"slide"`（`offset`、`entering`、可选 `fastReveal`）。补间、淡入淡出和滑动均支持 `linear`、`smooth`、`smoother` 缓动。采样结果保留传入的基础字段，并写入该时刻的活动通道。 单个稀疏目标也可用 `engine.interpolateState(base, target, progress)` 采样。进度值可传入缓动或外推结果。RGB 分量四舍六入、正好一半时取偶数，并限制在字节范围内。

`parseDocument(source)` 返回有序记录、样式和事件的类型化字段、`fields` 中的原始列值及 `meta` 中的脚本元数据。事件时间单位为毫秒。超出 JavaScript 安全整数范围的值使用 `BigInt`。将事件的 `text` 传给 `readAssText` 可获取歌词计时。修改记录后，可用 `serializeDocument(document)` 写回 ASS 文本。类型化字段的值覆盖相应列，自定义列和原始段落保留源文件顺序。可用 `createDocument({width, height, styles})` 创建新脚本。

逐字动画可调用 `face.shapeClusters(text, {size})`。每个字形簇带有 Unicode 码点范围、排版框、墨迹框和字形索引范围。像 “ffi” 这样的连字可以占一个簇。缺少字体覆盖时返回 `null`，遇到无法独立拆分的文字时抛出异常。把返回的簇传给 `measureTextRanges({cells, length: [...text].length, units})`，其中 `units` 是左闭右开的源文本范围。结果包含每个簇所属的歌词单元，以及单元边界是否切开了字形簇。

要跟踪动画中的词，先调用一次 `engine.prepareTextRange({cells, length, start, end})`，其中起止位置是左闭右开的码点范围。返回的 `indices` 按输入顺序列出选中的字形簇。每次采样时调用 `range.boundsAt(index => matrix)`，为每个选中字形提供从局部坐标到脚本坐标的当前仿射矩阵 `[a, b, c, d, tx, ty]`。结果是脚本像素单位的 `[left, top, width, height]`。已排版字形由 `position` 提供笔位，整形输出用测量框左边缘加上 `penOffset[0]`。若字形测量时缩放过，还应传入 `layoutScale: [sx, sy]`。

用 `engine.mergeColorStrips(tracks)` 可以把相邻的局部矩形轨道合并成色带。每条轨道由 `[时间, [左, 上, 右, 下]]` 样本或打包的矩形关键帧字节组成。如果各轨道的时刻和上下边界一致，且每一帧的左右边界首尾相接，结果会给出色条的空间顺序 `order` 和合并后的 `keys`。请按该顺序排列画笔。出现间隙、重叠或时刻不匹配时返回 `null`。同一时刻的两个关键帧会保留跳变前后的边界。

`readAssText` 保留原始词元、解析后的样式名和行内颜色。`projectLyrics` 返回以 Unicode 码点计数的正文与注音切片。向 `openFont` 提供 TTF、OTF 或 TTC 字节后，可调用 `shape` 并按优先级传入已打开的回退字体。结果包含每行的字形位置、前进宽度与矢量轮廓。完成最后一行后对每个字体调用 `close()`。`rasterFill` 将轮廓转换成 8 位覆盖率遮罩，`maskPlanes` 对其执行裁切、模糊与图层合成，也可接收同尺寸的灰度描边遮罩。

测量后的行用于行位排程。`motionShader` 生成内置动画播放程序，`buildRecords` 和 `hookTileIndex` 生成绘制记录与分块索引。`assembleShader` 与 `encodeHook` 将着色器和纹理打包为独立 Hook。自定义 Python 模板可以在编排阶段绑定特效和材质。两端都可用文字选项 `bold` 和 `italic` 为传入的字体生成模拟粗体和斜体。

将已打开的字体按回退顺序传入，使用 ASS 对齐编号指定文字锚点。以下示例在 (80, 480) 放置文本布局的左上角，显示一秒。已有遮罩可通过绘制项的 `planes` 传入。

```js
const face = engine.openFont(new Uint8Array(await (await fetch("./lyrics.ttf")).arrayBuffer()));
let hook;
try {
    hook = engine.exportDraws({
        width: 1280, height: 720, end: 3, fonts: [face],
        draws: [{first: 1, stop: 2, transform: [1, 0, 0, 1, 80, 480],
            text: {value: "春", size: 52, alignment: 7}}],
    });
} finally {
    face.close();
}
```

每个绘制项均可携带连续动画。例如，`motion: {type: "tween", opacity: 0, curve: "smooth"}` 会在显示区间内淡出。传入目标 `transform` 可对六个仿射系数插值，也可用归一化的时间与进度点对指定曲线。字形动画先在局部坐标系生效，再应用绘制项的变换。例如，`motion: {type: "glyph", effect: "stretch", parameters: [8, 15, 1]}` 会在入场时围绕 (8, 15) 伸展。动画区间与显示区间不同时，两类动画都支持以秒为单位的绝对起点 `start` 和时长 `duration`。

场景的 `materials` 对象把 ID 映射到 WGSL 函数。每个绘制项按声明顺序执行材质片段。默认入口 `shade` 接收当前 RGBA、`KaraPaintContext` 和片段参数。若材质需要一个颜色和一条强度曲线，可在绘制项中传入 `materials: [{program: "tint", arguments: [[0.2, 0.6, 1], {keys: [[0, 0], [0.25, 1]]}]}]`，并在场景中提供 `materials: {tint: {wgsl: source}}`。关键帧与片段起点均以相对绘制项起点的秒数表示，两个相同时间的关键帧可产生瞬时变化。

绘制项的 `clip` 可用于矩形擦除。例如，`clip: {space: "local", bounds: [0, 0, 50, 60], keys: [[0, [0, 0, 0, 60]], [0.25, [0, 0, 50, 60]]]}` 在字形局部坐标中从左到右扫过 50 像素。渲染器在关键帧之间插值，在关键帧范围以外保持首尾矩形。

同时播放多段动画或继承父层动画时，可使用 `motion: {type: "layers", layers: [{calls: [{effect: "Jump", channels: ["position"], parameters: [8, Math.PI], start: 1, duration: .25}, {effect: "FadeOut", channels: ["opacity"], start: 1, duration: .25}]}]}`。各层拥有独立的局部初始姿态。动画以绝对秒数指定起点，按声明顺序写入指定通道，默认保持终点状态。

行位分配前，`planTrackWindow({source: [8, 10], timing: [8, 10]})` 返回按轨道参数扩展的源显示区间 `base`、最终请求区间 `display`、必须保留的区间 `reserved` 以及入退场时长。区间均使用绝对秒数。通过 `rules` 传入声明的动画、`scheduled` 传入特效生成的动画，`cues`、`required` 和 `optional` 分别指定提示、必需与可选显示区间。可伸缩的特效会延长请求区间，遇到相邻歌词时可提前结束。

`bindLyricRules(rules, fit)` 会根据可用显示区间调整入场、退场及绝对时间规则。每条规则包含 `at`（绝对秒数、`"enter"` 或 `"exit"`）、`duration` 与 `targets`。目标包含 `id`、`start`、`end`，可指定 `origin`。结果给出各目标的局部动画时间、保留的动画比例，以及共用时钟的绘制层编号。被完全裁掉的规则返回 `null`。

`highlightWipe({body: [0, 50], passes: [[1, 1.25, 50]], origin: 1})` 根据绝对音符区间和每段终点生成绘制项的局部矩形擦除轨道，支持已唱与待唱部分。传入第二个参数 `{packed: true}` 可取得带 `keyData` 的遮罩定义，用于导出、编辑或采样。同一字形需要待唱和已唱遮罩时，调用 `highlightWipeLayers(options, {haloPadding})` 可取得采用打包关键帧的 `waiting` 和 `sung`。若提供以字形局部像素计的辉光边距，还会返回同一局部时钟上的带符号前缘 `front` 及其 `paintKeyData`。制作移动扫描线时，`scanlineClock` 计算停顿前的收尾帧，`scanlineSweeps` 将音符进度映射到正文坐标，`scanlinePaths` 将相邻音符的轨迹裁到字形范围。`scanlineBand(path, {width, pulses})` 返回各关键点的局部时间、位置及每个画布像素对应的局部宽度。线性脉冲使用 `type: "linear"`、`start`、`duration`、`peakAt`、`peak`，缩放脉冲使用 `type: "zoom"`、`start`、`duration`、`note`、`exponent`。

一行含有多个字形时，可用 `prepareScanlineRow({units, glyphs, reverse, transformed})` 一次计算正文共用的时钟和各组注音的时钟。每个单元提供 `active`、`reading_only` 和绝对结束秒数 `end`。每个字形提供单元索引 `unit`、注音标记 `reading`、`axis: [左边界, 宽度]`、延时 `delay`、音符区间 `notes`，以及形如 `[开始秒数, 结束秒数, 起始进度, 结束进度]` 的 `parts`。调用 `row.bands(glyphIndex, {bounds, width, pulses})` 可取得局部轨迹。`glyphX`、`scale`、`origin` 和 `resume` 的含义与 `scanlinePaths` 相同。每条轨迹的 `front` 和 `inverseScale` 以数值对为单位索引返回的 `paintKeyData`。`disjoint` 表示相邻轨迹之间是否都有时间间隔。完成后调用 `row.close()`。辉光材质可通过 `highlightWipeFront(options)` 取得待唱区域的带符号边缘，返回值为 `{front, paintKeyData}`。

调用 `row.paint(glyphIndex, geometry, style)` 可计算字形的扫描线绘制方案。几何参数包括墨迹框 `ink: [x, y, 宽, 高]`、单元顶边 `cellTop`、脚本坐标 `position: [x, y]` 和以脚本像素为单位的扫描线宽度 `width`。可通过 `scale: [sx, sy]`、`slope`、`pivotY`、`origin`、`resume` 和 `pulses` 指定变换与时钟。除轨迹和材质数据外，返回值还包含字形局部纵向区间 `rows`、可选的替代描边宽度 `pen`，以及按绘制顺序排列的 `layers`。每层给出描边或字面标记、是否使用成对遮罩、纵向区间和绘制动作。

样式默认为纯色，描边、羽化和柔化宽度均为零。可提供 `border`、`opacity`、已唱与待唱两侧的 `rims`（各为 null 或 `[描边宽度, 不透明度]`）。注音可通过 `host: [主描边宽度, 已唱描边宽度, 待唱描边宽度]` 沿用正文画笔。其他模式包括 `brighten`、`follow_before` 和 `follow_after`。自定义材质可指定 `keyedPair`、`faceCompatible`、`rimCompatible`、`solidFace`、`solidRim`、`shader` 和 `adjustable`。对 `outsideStrips` 按几何左右顺序将遮罩传给 `cutScanlineMasks(left, right, paths, {width})`。对 `cappedStrips` 还需传入该层的 `rows`。两侧各返回已打包的矩形关键帧 `outside`，裁切上下边缘时还会返回从原始遮罩取得的 `above` 和 `below`。

使用 `prepareLyricFront(cells, {vertical})` 可让发射器跟随扫色前缘。返回的函数将原始前缘的轴坐标映射到排版坐标 `[x, y]`。每个字形用 `bounds: [x, y, 宽, 高]` 表示其位置，用 `body` 和 `drawing` 表示扫色轴上的 `[起点, 终点]`。斜向扫色使用字形中线处的可见区间。到前缘等距时，采用顺序靠前的字形。

替换歌词文字时，用 `replacementClock({fragment, passes, delay, reverse})` 取得同一段文字的擦除时钟。`fragment` 为原文字片段的水平边界，每段匀速擦除用 `[开始秒数, 结束秒数, 左, 右, 轮次]` 表示。返回的绝对时间与进度数值对保留停顿和重复起唱时的重置。对每一版文字调用 `replacementPaint({points, ink, glyphs, slope, padding, reverse})`，其中 `ink` 是文字排版坐标中的墨迹矩形 `[左, 上, 右, 下]`。每个字形使用 `[a, b, c, d, tx, ty, 时钟原点]`，前六项为从字形局部到文字排版坐标的仿射变换，最后一项以秒计。结果提供每个字形的局部 `axis`，以及引用共用 `paintKeyData` 的 `front`。

`planKaraokeTransitions({entry: "tilt_pop", exit: "spin_flip", timing, display, glyphs})` 按绝对秒数规划内置入退场。每个字形传入从零开始的正文宿主索引 `host`。使用按注音分组的 Utopia 退场时，还要传入歌词单元 `unit`、最后一个延时音符的结束时刻 `end`、正文字形是否可见的 `visible`，并在注音字形上设置 `reading: true`。返回的规则给出目标字形索引或整行、锚点、时长和偏移。共用显示行时传入 `adaptive: true`。

分配行后，`fitLyricRow(rules, nodes, fit)` 通过 `nodes` 接收每个目标的时钟 `{start, end, origin}`，其中 origin 默认等于 start。每条规则的 `targets` 存放节点索引。结果包含适配后的规则信息、片段表和每个节点按声明顺序排列的时间线。时钟相同的绘制别名可以共用片段和整条时间线。每个片段通过 `rule` 标识原规则，并给出局部起点、时长、结束保持选项和保留比例。

使用 `bindVisualTimelines(clips, nodes)` 检查组装好的动画。片段声明写入通道和局部时钟，节点给出绝对时钟原点、结束时刻及按顺序排列的 `clips` 索引。当状态引用也会写入节点时，可传入 `referenceChannels`。具有相同片段序列的节点共用返回的数组，数组中的片段保留原对象身份。

分配行位置后使用 `planTransitionOrnaments({display, entry, exit, entryDuration, exitDuration, stagger, exitUnit, glyphs})`。传入适配后以秒计的进退场时长，以及带有正文宿主索引的同一组有序字形。返回值含 `scaleBorder`、按字形顺序排列的未唱层遮罩释放时刻，以及光影和拉伸副本的权重与正文字形时钟。预设退场按适配后的窗口计算整毫秒错峰间隔，逐字退场则分别在正文和注音内部均匀分布。使用 `releaseRectangles([{keys, origin, times}])` 传入绝对释放时刻，每个返回的字节数组都可以直接用作裁剪定义的 `keyData`。

每个字形包含多层绘制时，可调用 `planGlyphPaintEdits({inks, edits})`。每层可提供绝对时钟原点 `origin` 和矩形关键帧 `keys`。共用遮罩的图层应传入同一个关键帧对象。按编排顺序提交编辑。`{scale: [i, j]}` 开启描边缩放，并让两层从原始遮罩重新开始。`{release: [time, [i, j]]}` 在绝对时刻释放两层的关键帧遮罩。`{tint: [material, [i, j]]}` 给两层追加材质。`{clearTints: [i]}` 清除为已替换的绘制对象暂存的材质。每项结果包含图层序号 `index`、请求的描边缩放标志 `scaleBorder`、释放后的可选 `keyData` 和有序材质 `tints`。源遮罩、时钟原点和释放时刻序列相同的图层共用返回的关键帧数据。

用 `retimeGlyphInks(inks, previous, display)` 调整整行的可见区间，同时保留图层原有的局部时钟。两个窗口和每层的 `lifetime` 都是一对绝对秒数。省略 `origin` 时采用原窗口的起点。关键帧遮罩按新的结束时刻裁短，边界处保留瞬间跳变。对必须保留完整遮罩的测量字形，可传入第四个参数 `{trim: false}`。具有独立显示窗口的图层保留原对象。

`layoutRuby({body, readings, units})` 排列已经整形的横排正文和注音。每行提供 `bounds` 与 `cells`，每段注音另提供从零开始的正文单元索引 `unit`。每个字形簇包含码点起止位置 `start`、`end`、排版框 `bounds`、可选的墨迹框 `ink` 以及行坐标中的绝对基线 `baseline`。倾斜字形传入 `italicScale: [scaleX, scaleY]`。每个单元提供正文范围，可用 `join`、`spill` 指定联排和溢出。结果包含各行的边界及逐字形的位移，依次为片段横移、描边避让横移、组横移、组纵移、镜像横移。注音默认共用基线，`groupBaseline: true` 改为各组独立对齐，`rightToLeft: true` 镜像位置并保持字形直立。

`placeMeasuredRows({body, readings, units})` 接受相同的正文、注音和单元数据，返回各字形的最终坐标与边界。每个字形还需提供塑形文本 `text`、落笔点 `position: [x, y]` 和按水平缩放换算成脚本像素的 `em` 大小。可选的 `spacing` 为缩放后的字距，`border` 为主描边半径。设置 `spaceWidthPercent` 为 10–100 可使用 Studio 字距，省略时沿用字体前进宽度。`minOutlineGap`、`reservedBorder` 和 `secondaryWidth` 控制硬描边避让。每个结果字形保留最终落笔点、墨迹框、累计避让位移 `gap`、适用时的 Studio 前进宽度 `fontAdvance`，以及左闭右开的来源单元范围 `sourceUnits`。一个连字可以跨越多个来源单元。

排版时可使用 `rowMetrics`，四个值依次为正文绝对基线、正文上行高度、下行高度和注音所占的额外上方空间，单位均为脚本像素。`sourceUnitRanges` 按正文字形簇顺序给出对应歌词单元索引的左闭右开区间，一个连字可以跨越多个单元。

给定 timed ASS 与模板选定的字体，可对 `parseDocument` 返回的对白记录调用 `face.layoutAssEvent(event, {size: 40})`。Rust 在一次调用中解码歌词与续唱标记、整形并排布正文和注音，同时返回卡拉 OK 时钟。用 `body.cells[i].position` 作为字形笔位，`clocks[cell.unit].timing` 给出绝对秒数的音符区间；注音字形有独立的 `timing`。正文计时边界切开连字时，`cell.unit` 为 `null`，源投影仍保留原始单元范围。通过 `rubyStyle` 和 `rubyFonts` 指定注音专用样式或字体栈。竖排时传入 `vertical: true` 并使用每个字形的 `rotation`。默认从所供字体栈测量“永”的列宽，缺字时采用单元高度。也可用脚本像素显式指定 `cellWidth`、`cellHeight`、`rubyWidth`。

整份 timed ASS 可交给 `face.layoutAssTrack(ass, {size: 40})`。返回的 `lines` 按歌词起唱顺序排列，每行包含源记录索引、以秒为单位的音符区间和显示区间、页号、行号、脚本坐标以及逐字排版结果。用 `track.records` 选择源记录，用 `track.region` 指定脚本像素矩形。行数、锚点、同步和预显收尾参数沿用 `KaraokeRows` 与 `Track` 的语义，JavaScript 字段采用 camelCase。

使用纯色正文和注音时，`face.exportAssTrack(ass, {size: 40}, {sourceFps: 24})` 一次调用即可返回独立 Hook 的 `Uint8Array`。读取、整形、分页和绘制都在 Rust 内完成。导出区间默认从零至最后一行显示结束，也可用 `start` 和 `end` 明确指定。输出选项 `color` 和 `rubyColor` 接受 `0xRRGGBBAA`，低字节是 ASS 透明度。需要提示图形或动画的模板可以在轨道排版结果上用 `exportDraws` 绘制；每个文字绘制项可通过 `text.fonts` 指定场景字体栈中的索引。

设置排版选项 `border` 可为正文描边，默认注音描边宽度是正文的一半，`rubyStyle.border` 可以覆盖它。输出选项 `outlineColor`、`rubyOutlineColor`、`blur`、`shadow: [dx, dy]` 和 `rubyShadow` 控制颜色、模糊与偏移量。注音阴影默认采用正文偏移量的一半。对自定义矢量图形，`engine.paintPath(contours, {border: 2})` 会返回带脚本坐标的已裁切遮罩，可直接放入绘制项的 `planes`。

为 `highlight` 指定 `{type: "switch", color: 0xF9CF4500}` 可在音符起点切换填充色。使用 `type: "wipe"` 则按整形后的字形边界推进。可选的 `rubyColor` 控制注音高亮，`reverse` 反转方向，`angle` 以度指定横排歌词的扫色倾角，`readingUnits: true` 让正文扫色遵循注音的演唱时钟。


绘制项可以用 `gradient: {axis: "y", fill: [[20, [240, 60, 180]], [80, [20, 100, 220]]]}` 为遮罩着色。色标位置使用脚本像素，颜色为 8 位 RGB。默认在画布坐标系中取色。设置 `space: "local"` 可让渐变跟随字形，`outline` 可为描边平面指定渐变。

## Linux 环境

先安装 C/C++ 工具链、Python 头文件、`pkg-config`、原生开发库和预览字体。

Debian 或 Ubuntu：

```sh
sudo apt install build-essential python3-dev python3-venv pkg-config \
  libfreetype-dev libharfbuzz-dev libfribidi-dev libfontconfig-dev \
  libpng-dev fonts-dejavu-core fonts-noto-cjk
```

Arch Linux：

```sh
sudo pacman -S --needed base-devel python python-pip pkgconf \
  freetype2 harfbuzz fribidi fontconfig libpng ttf-dejavu noto-fonts-cjk
```

通过 `rustup` 安装 Rust 1.87 或更高版本，并确保 Cargo 在 `PATH` 中（例如 `rustup default 1.87.0`）。不同发行版的包名可能略有差异，`setup.py` 通过 `pkg-config` 查找 `freetype2`、`harfbuzz`、`fribidi` 和 `fontconfig`。

在仓库根目录创建虚拟环境并安装：

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install .
```

> [!NOTE]
> 发布的 Linux Wheel 面向 x86-64 的 `manylinux_2_28`（要求 `glibc >= 2.28`，不支持 musl/Alpine），并且保持 FreeType、HarfBuzz、FriBidi、Fontconfig、`libpng` 和 C++ 运行时动态链接。在 Linux 上使用 Wheel 时，仍需单独安装这些系统库。

## Windows 环境

使用 x64 CPython 和 MSYS2 UCRT64 工具链。在 MSYS2 UCRT64 终端中运行：

```sh
pacman -Syu
pacman -S --needed mingw-w64-ucrt-x86_64-gcc \
  mingw-w64-ucrt-x86_64-pkgconf mingw-w64-ucrt-x86_64-fontconfig \
  mingw-w64-ucrt-x86_64-freetype mingw-w64-ucrt-x86_64-harfbuzz \
  mingw-w64-ucrt-x86_64-fribidi
```

如果更新过程中提示重启终端，请先重启再继续。Meson 和 Ninja 会由 [pyproject.toml](../../../pyproject.toml) 中的构建后端自动安装。

随后在仓库根目录打开 PowerShell（如 MSYS2 安装路径不同，请自行调整）：

```powershell
$env:Path = "C:\msys64\ucrt64\bin;C:\msys64\usr\bin;$env:Path"
rustup toolchain install 1.87.0-x86_64-pc-windows-gnu
$env:RUSTUP_TOOLCHAIN = "1.87.0-x86_64-pc-windows-gnu"
$env:CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER = "gcc"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install delvewheel
python -m pip wheel . --no-deps --wheel-dir dist
python -m delvewheel repair --strip --no-mangle libharfbuzz-0.dll --wheel-dir wheelhouse (Get-ChildItem dist\*.whl).FullName
python -m pip install --no-index --find-links wheelhouse kara-templater
```

`delvewheel` 会把所需的运行时 DLL 打包进修复后的 Wheel。测试安装好的 Wheel 时，请移出源码目录并从 `PATH` 中移除 MSYS2 路径。Windows 下的字体选择依赖 Fontconfig 以及显式注册的字体文件。

## 检查工具与本地重编译

[pyproject.toml](../../../pyproject.toml) 中的 `checks` 依赖组锁定了 Ruff 和 ty，并包含 `pytest`、`Pillow`、`setuptools` 和 `fontTools`。使用 `uv` 时：

```sh
uv sync --group checks
uv run ruff check .
uv run ty check
uv run python -m pytest
```

也可以用 `pip` 安装该依赖组：

```sh
python -m pip install --group checks
```

不带路径参数运行 `pytest` 只执行核心测试套件。运行 `uv run python -m pytest tests` 则会执行全部回归、示例和文档测试。

在非可编辑安装中修改 `native/` 下的源码后，可用 `python setup.py build_ext --inplace` 就地重新编译原生组件。要在源码树之外验证已安装的 Wheel，请参见[构建与验证发布包](releasing.md)。

## 视频渲染与预览工具

要渲染或检查 Hook 输出，需要安装带 `libplacebo` 滤镜的 FFmpeg 以及可用的 Vulkan 驱动，然后确认滤镜存在：

```sh
ffmpeg -hide_banner -h filter=libplacebo
```

Hook 导出本身只需要正常的 Python 环境，具体渲染命令见[播放与渲染 Hook](../output/hook.md)。

画廊 GIF 编码（`tools.render_gallery`）依赖 FFmpeg，ASS 连续播放与跳转校验（`tools.validate_scene_core`）还需要 FFmpeg 的 `ass` 滤镜。确保原生文本测量与外部播放器使用同一套字体，详见[选择与注册字体](../guides/fonts.md)。

## 下一步

- [检查与文档验证](checks.md)
- [架构概览](architecture.md)
- [编写与构建文档站点](documentation-site.md)
