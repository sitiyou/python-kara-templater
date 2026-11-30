# 播放与渲染 Hook

将场景导出为独立的 libplacebo 着色器 Hook，即可在 mpv 中实时预览或通过 FFmpeg 直接烧录到视频。Hook 内置了字形覆盖、渐变、裁剪和动画参数，渲染端无需安装 Python 或原始字体。

桌面歌词可使用 `scene.export("song.hook", overlay=True)`。当歌词只占画布的一部分时，Hook 会附上覆盖整曲的绘制范围。支持该约定的宿主可按原分辨率只渲染这块区域，普通播放器仍可按整幅画布播放。

## 导出并用 FFmpeg 渲染

![着色器渐变与缓动动画](../../examples/assets/gpu-gradient.gif)

下方 Python 示例使用模板库和目标字体。播放或压制需要支持 `libplacebo` 的 mpv 或 FFmpeg 以及可用的 Vulkan 设备。

对于由 `Track`（声部轨道）构建的歌词场景，直接调用 `scene.export("song.hook")` 即可。下面这个完整示例手动构建一个带纵向渐变的 `Scene`（场景），并顺带写出一份纯 ASS 兜底文件：

```python
from kara_templater import (
    Color, ColorRamp, ColorStop, Document, Lifetime, Line,
    LinearGradient, Scene, TextObject, Vec2, VisualState,
)

fallback = Document.create(width=640, height=360)
fallback.records.append(Line(
    text=r"{\an7\pos(100,140)\fs56}Sing in color", end_time=3000,
))
scene = Scene(fallback).add(TextObject(
    id="lyric", text="Sing in color", font_size=56, lifetime=Lifetime(0, 3),
    state=VisualState(position=Vec2(100, 140), border=2),
    material=LinearGradient(axis="y", space="local", fill=ColorRamp((
        ColorStop(5, Color.hex("#60E8FF")),
        ColorStop(65, Color.hex("#F075CB")),
    ))),
))
fallback.save("song.ass")
scene.export("song.hook")
```

包含完整动画的版本可参阅[渐变示例脚本](../../../examples/gpu_gradient.py)。要将 `song.hook` 烧录到宽高比匹配、不透明、从歌曲 0 秒开始的 SDR 视频上，可执行：

```sh
ffmpeg -init_hw_device vulkan=vk -i video.mp4 \
  -vf 'fps=60,libplacebo=custom_shader_path=song.hook' \
  -c:v libx264 -pix_fmt yuv420p -c:a copy output.mp4
```

> [!WARNING]
> 请仅保留 Hook 作为唯一的字幕层。如果在 Hook 之上同时加载兜底 `.ass` 文件，歌词会重复绘制两遍。另外，`-c:a copy` 要求输出容器兼容源音频编码，否则请改用 `-c:a aac` 重编码。

## 在浏览器中编译

将构建产物中的 `kara_core.wasm` 和 `wrapper.mjs` 部署在同一目录。传入 timed ASS 和字体即可编译。这个例子在每个音符起点开始扫色。

```js
import {createLyricEngine} from "./wrapper.mjs";

const wasm = await WebAssembly.compileStreaming(fetch("./kara_core.wasm"));
const engine = await createLyricEngine(wasm);
const ass = await (await fetch("./lyrics.ass")).text();
const bytes = await (await fetch("./lyrics.ttf")).arrayBuffer();
const face = engine.openFont(new Uint8Array(bytes));
let hook;
try {
    hook = face.exportAssTrack(ass, {size: 48}, {
        highlight: {type: "wipe", color: 0xF9CF4500},
    });
} finally {
    face.close();
}
```

也可以直接传入带绝对秒数的结构化歌词。下例让正文的两个字母共用一段音符。每行可设置 `chapter`，每个单元的 `range` 按 Unicode 码点计数，每段的 `time` 保留输入精度，`reading` 是独立的注音文本。单元可指定 `repeat: true`，让每段音符重新扫过同一组字。

```js
const song = {width: 1280, height: 720, lines: [{
    id: "intro", display: [1, 2], text: "AV",
    units: [{range: [0, 2], segments: [{time: [1.0257, 1.6682], reading: "av"}]}],
}]};
const readingFace = engine.openFont(new Uint8Array(bytes));
let hookBytes;
try {
    hookBytes = readingFace.exportTrack(song, {size: 48});
} finally {
    readingFace.close();
}
```

返回值为可直接写入 `.hook` 文件的 `Uint8Array`。要获取逐行坐标、显示区间、正文和注音单元，再编排自定义图层，可使用 `face.layoutTrack` 或 `face.layoutAssTrack`。字体栈、场景绘制和构建方法见[开发环境](../contributing/setup.md)。

用 `track.transitions` 在每行的显示时段内安排入退场。入场与退场均支持 `none`、`fade`、`rise`、`char_fade`、`char_drip` 和 `spin_flip`。`slide_in` 和 `slide_out` 可沿水平方向滑动，第一行与后续各行的滑动方向相反。入场还支持 `tilt_pop`、`wave_in` 和 `tracking_in`。入场和退场都可选择 `utopia`，默认绕基线运动，退场跟随各歌词单元的时值。`scatter_out` 让字形向外散开，`converge_out` 让字形聚拢。`glow_in` 和 `glow_out` 在每个正文字形两侧展开残影。`stretch_in` 和 `stretch_out` 横向拉伸字形及其五层描边。用 `output.shine` 指定这些装饰的颜色。散开的方向由整数 `seed` 控制，默认值为零。逐字特效适用于横排。默认情况下，注音跟随所属正文。设置 `entryUnit: "character"` 或 `exitUnit: "character"` 可让注音逐字独立运动。整行淡入淡出的时长由 `entryDuration` 和 `exitDuration` 指定，单位为秒。例如可以用 `{size: 48, track: {transitions: {entry: "tilt_pop", exit: "spin_flip"}}}` 作为排版选项。

用 `track.particles` 在音符开始时生成粒子。例如，`{particles: {kind: "twinkle", size: 0.3, colors: [0xFFCC5500]}}` 在正文字形处绘制星星。`kind` 支持 `ripple`、`note`、`petal`、`snow`、`snow_solid`、`twinkle` 和 `twinkle_classic`。`size` 以字形 em 为单位，默认 0.4。省略 `colors` 使用扫过后的文字颜色。`rate` 可按每秒粒子数覆盖各音符的默认发射数量，涟漪保持固定间隔。入退场也支持 `sparkle`、`ripple`、`note`、`petal`、`snow` 和 `snow_solid`。碎片入场使用 `assemble_in`，退场使用 `dissolve_out`。`track.particles.maxParticles` 限制一行歌词的粒子总数，默认 512。

整轨默认按页排版。使用 `track.policy: "strict"` 可逐行轮换；`"available"` 会从下一行开始寻找空位。两种策略默认一行、使用字体原生宽度。可指定 `rows`、`gap`（行原点间距）、`position`、`offsets` 和 `alignment`。后者接受 `"left"`、`"center"`、`"right"`、`"alternating"` 或逐行对齐数组。

在 `track.cues` 中按预设名绑定歌词提示标记。例如，名为 `intro` 的标记可以使用 `{size: 48, track: {bpm: 120, cues: {intro: {type: "bars"}}}}`。`bars`、`volume` 和 `signal` 根据正文字号和速度计算提示的尺寸和时长。结构化歌曲可直接携带 `bpm`，Python 会保留 `Document.bpm`。也可用 `lead` 和 `duration` 以秒指定计时。行内提示会为正文与注音预留空间，设置 `keepSpace: false` 可在提示结束时收回占位。独立提示可用 `position: [x, y]` 指定画布坐标，或用 `lineEdge: "above"`、`"below"` 跟随歌词行。灯号提示 `signal` 可通过 `shape: "star"` 选择形状、`slide: [x, y]` 指定灭灯时的位移。要在每章的第一行自动插入提示，可将 `track.chapterCue` 设为预设名。已有提示或起始前时间不足的行会跳过。设置 `reverseTiming: true` 可按逆序把时间分配给正文，并隐藏该行注音。可通过 `before`、`after` 和 `outlineColor` 指定 0xRRGGBBAA 颜色，其中 AA 为 ASS 透明度。

`type: "text"` 会测量每步的文字，在同一个占位框内居中显示。默认按顺序显示 3、2、1，可通过 `labels` 为每步设置文字。`fontSize` 使用脚本像素，`fonts` 使用轨道正文字体栈的索引。`type: "wipe"` 可对一个或多个图标连续扫色。设置 `progress: "stepped"` 可在每一步的起点切换，或用 `front: [[0, 0], [0.5, 1], [1, 0]]` 指定局部秒数和进度。在相同时间写入两个关键帧可产生跳变。`engine.sweepFront(keys, {time, position})` 返回采样位置和经过指定位置的所有时刻与方向。

使用 `face.outlineText(text, {size, alignment, fallbacks})` 可将文字转换成可复用的矢量轮廓。`bounds` 依次给出以脚本像素计的左边、顶边、宽和高，`faces` 记录实际字面的索引与 em 比例，`contours` 可直接放入 `paths`。空白保留排版宽度，默认按左上角对齐，与 Python 的 `TextObject` 一致。

设置 `output.strokeFlash: true` 可在每个正文音符起点闪亮显示原始字形轮廓。颜色由 `output.shine` 指定，闪光在 0.24 秒内衰减，显示至该行结束为止。编辑时可用 `engine.rectangleAt(keys, time)` 按局部秒数采样矩形轨道。第三个参数传入 `{before: true}` 可取跳变前的边界。

自行构造行内对象时，可以把 `visuals` 传给 `engine.planTrackWindow`。先列出父组，再用从零开始的 `parent` 索引引用父组。组使用 `group: true`，固定可见时间使用 `lifetime: [start, end]`。与整行原始时间相同的子对象随整行调整，嵌套的固定可见区间取交集。动画区间以 `clockStart` 为原点、以秒为单位，默认原点是对象的开始时间。返回的 `reserved` 包含这些动画占用的时间。排版完成后，`engine.fitTransitions({timing, display, entrance, exit, adaptive})` 返回入场和退场时长各自的缩放系数。`engine.sampleColorRamp(stops, position)` 接受 `[脚本坐标, 0xRRGGBB]` 色标列表，RGB 取整规则与 Python 的 `ColorRamp.at` 相同。

在 `guideSymbols` 中为一个正文字符设置 `{path: contours, advance: 0.8}`，即可用矢量路径显示该字符，并保留它的歌词时值与注音。路径坐标相对基线，y 轴向下。路径的一个单位默认等于正文字号，也可以用 `size` 指定脚本像素大小。字体无需包含标记字符。

可用 `track.select` 在字体排版前按 `id`、`style`、`actor`、`effect` 或结构化歌词的 `chapter` 筛选源行。字段值可以是一个精确字符串或多个备选字符串组成的数组，所有已指定字段都须匹配。例如，`{select: {actor: ["Lead", "Duet"], effect: "chorus"}}` 可选择副歌中的两个声部。在 Python 可编辑轨道中可写 `Track(id="lead", source=SourceFilter(actor=("Lead", "Duet"), effect="chorus"))`，并通过筛选器的 `to_portable()` 将相同条件用于源轨。 使用 `engine.readLyricSources(ass, {select})` 可以在打开字体前读取选中的 ASS 事件。返回值含稳定 ID、记录索引、原始演员和效果字段、以秒为单位的显示区间，以及 `textData` 中解码后的时值、提示和文本段。

扫色方向跟随横排阅读方向，反向时序会将其翻转。也可以用 `output.highlight.reverse` 显式指定最终方向。在高亮选项中设置 `feather` 可按脚本像素指定横向扫色前沿的羽化宽度。注音默认继承该值，也可用 `rubyFeather` 单独指定。`frontColor` 指定羽化前沿的颜色。切色和扫色均可用 `outlineColor` 和 `rubyOutlineColor` 指定已唱文字的描边色。

羽化、光带宽度和柔化宽度都可以使用相对长度。例如 `{field: "Glyph.font_size", steps: [["multiply", 0.16]]}` 根据正文与注音各自的字号求羽化宽度。`Canvas.height` 取画布高度。各步顺序执行，支持 `add`、`multiply`、`divide` 和 `["clamp", min, max]`。Python 可直接传入 `Glyph.font_size * 0.16`，也可用表达式的 `to_portable()` 方法保存为 JSON。自定义规则可调用 `engine.resolveParameter(expression, context)`；`Note.duration` 和 `Animation.duration` 分别读取以秒计的 `noteDuration` 和 `animationDuration`。

在 `highlight` 的 `wipe` 中加入 `pulse: "utopia"`，横排正文和注音就会在各自的音符内围绕基线放大、回落。加入 `scanline: {color: 0xFFDCF000, width: 10, softness: 5}` 可让光带沿扫色边缘移动。`width` 和 `softness` 使用脚本像素，默认根据画布高度缩放。`softness: 0` 产生硬边光带。`strength` 接受 0 到 1 的强度。设置 `readingOnly: true` 后，带有完整注音的音节只在注音上显示光带。 使用 `pulse: "zoom"` 可让字形绕中心缩放，回落最多持续 0.30 秒。若同一字形的下一音符提前开始，回落会随之截短。可选的 `curveLevel` 取值为 0 至 5。

输出选项 `secondaryOutline: {color, width}` 可添加第二层硬描边，`glow: {color, border, blur, opacity}` 可添加独立光晕。宽度、边框与模糊量均使用脚本像素。`afterSecondaryOutline` 和 `afterGlow` 指定唱到音符后的效果。两种光晕的边框相同且模糊量相同并大于零时，光晕颜色随扫色边缘平滑过渡。设置 `blendGlow: false` 可保留清晰的分界。

用 `gradient` 设置待唱字面的渐变，用 `afterGradient` 设置已唱字面的渐变。例如 `{colors: [[164, 241, 255], [88, 200, 244]]}` 以 RGB 三元组指定颜色。默认的纵向渐变覆盖单个字形；`axis: "x"` 让正文和注音共用整行正文的横向范围。`positions` 可按比例指定各颜色的位置。`channel` 可选 `fill`、`outline` 或 `both`。设置 `units: [{text: "論理", reading: "いみ"}]` 后，只有对应词和注音使用渐变。省略 `reading` 可仅按正文匹配。

Python 的 `compile_track_hook` 接受相同的输入、排版和输出选项，也可直接传入同时包含 ASS 记录和结构化歌词的 `Document`。字体集合用 `(font_bytes, index)` 选择字面。注音使用其他字体时，可传入独立的 `ruby_fonts` 字体栈。

```python
from pathlib import Path
from kara_templater import Document, compile_track_hook

hook = compile_track_hook(
    Document.load("lyrics.ass"), {"size": 48},
    {"highlight": {"type": "wipe", "color": 0xF9CF4500}},
    fonts=(Path("lyrics.ttf").read_bytes(),),
)
Path("lyrics.hook").write_bytes(hook)
```

在同一个 Hook 中叠加标题、节拍提示或另一条人声轨时，Python 使用 `compile_scene_hook`，JavaScript 使用 `engine.exportDraws`。`draws` 中靠后的项目覆盖靠前的项目。画布尺寸、导出时间范围和帧率由整个场景指定。插入 `{track: {source: lyrics, layout: {size: 48}}}` 即可绘制歌词轨；可选的 `fonts` 和 `rubyFonts` 是场景字体列表中的索引。各轨默认独立排版。设置场景属性 `reconcileTracks: true` 后，同一父级内相交的歌词轨会缩短可选的预览和收尾时间，并根据交接时刻重新计算进出场。相同来源 ID 的多层歌词可同时显示。Python 的 `layout_tracks(tracks, fonts=...)` 与 JavaScript 的 `engine.layoutTracks(tracks, fonts)` 返回各行实际位置、显示区间，以及无法错开的必需时间区间（`conflicts`）。可在 `paths` 内定义可复用的矢量轮廓，再通过 `{first: 0, stop: 1, path: {shape: "star", color: 0xFFCC3300}}` 引用。每个轮廓指定 `start` 起点和 `segments`，直线段使用两个坐标值，三次贝塞尔段使用六个坐标值。填充、描边和阴影与文字采用相同设置。使用 `path: {icon: "star", size: 40}` 可直接绘制提示图标，`path: {rectangle: [40, 12], rounded: true}` 可绘制圆角矩形。JavaScript 的 `engine.cueIcon(name, size)` 返回图标轮廓，`engine.spritePath(name)` 返回以原点为中心的单位粒子轮廓。

每个 `particle` 绘制项生成一个有独立时间和随机种子的粒子。支持 `ripple`、`note`、`petal`、`snow`、`snow_solid`、`assemble_in` 和 `dissolve_out`。例如，`{particle: {kind: "petal", birth: 2, duration: 1.4, position: [100, 80], box: [60, 40], em: 40, size: 12, seed: 5}}` 从指定的中心和初始时刻生成花瓣。时值单位为秒，尺寸单位为脚本像素。`index` 控制涟漪的发射间隔，`entering` 和 `exiting` 选择入场或退场轨迹，`color` 使用与普通路径相同的 RGBA 颜色格式（末字节为透明度）。调用 `face.layoutTrack` 或 Python 的 `layout_tracks` 时设置 `track.includeTargets: true`，即可取得各行的 `targets`。其中包含整行、音节、重复的时间段、正文字形、注音、倒数提示和擦亮图标。用 `engine.prepareLyricTargets(line.targets)` 可查询它们的层级关系。字形会给出字形序号、脚本字号、局部中心及基线。注音携带所属音段的 `timing` 和自身的 `visualTiming`。音节的 `position` 是它在行内坐标系中的支点。

在浏览器中可用 `engine.planParticle(options)` 查看实际延迟、局部运动及范围。 `starBurst` 可绘制 `sparkle`、`twinkle` 或 `twinkle_classic`。指定 `count` 和有序的 `colors` 数组，整组星星共用 `size`、`box`、`duration`、`position` 和 `seed`。每种颜色的星星按顺序绘制，默认预算 `maxParticles` 为 512。

### 载入用 Python 编写的场景

可将 Python API 构建的场景存成 UTF-8 JSON，交给另一台机器编辑或编译。文字会保存为可复用的矢量轮廓。浏览器拿到场景后，仅需加载 JS 包装器和 Wasm 模块。

```python
import json
from pathlib import Path

recipe = scene.to_portable()
Path("scene.json").write_text(json.dumps(recipe, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
```

```js
const source = new Uint8Array(await (await fetch("./scene.json")).arrayBuffer());
const hook = engine.exportSceneJson(source);
```

在 Python 中可将相同字节交给 `compile_scene_hook`。前端编辑时可用 `response.json()` 载入对象，修改后调用 `engine.exportDraws(recipe)`。条目 `{group: {first, stop, base, calls, clip, draws}}` 将子对象的可见时间限制在组内，并叠加各层的局部变换。组裁剪的关键帧时间相对于本组的 `clockStart`，默认取 `first`。子对象的动画和材质保留各自的时钟。`motionLayers` 保存各层可复用的初始状态和动画调用；每个绘制对象的 `layerRefs` 按照从最外层组到对象自身的顺序引用这些状态。动画层可用 `baseFrom` 复用先前层的初始状态，用 `callsFrom` 复用其动画序列。序列中的起点状态按接收层重新求值。相同的几何、矩形裁剪和材质调用可分别保存到 `definitions.shapes`、`definitions.clips` 和 `definitions.materialClips`。绘制对象通过 `shapeRef`、`clipRef` 和按调用顺序排列的 `materialRefs` 引用从零开始的索引。共享裁剪的时间相对于使用它的绘制对象。

多个绘制对象可以共用父层动画。将从外到内的父层索引数组存入 `definitions.layerStacks`。例如，绘制对象的 `layerStack: [3, 8]` 会依次应用第 3 组的父层，再应用第 8 个运动层。移动色带也可用 `band.paletteRef` 选取 `definitions.bandPalettes` 中的一组色条画笔。每个绘制对象保留自己的色带边界关键帧和投影。

材质片段可以指定 `lyricPaint`。例如 `{wipeTint: {front: {keys: [[0, 0], [0.5, 32]]}, axis: [1, 0], waiting: 0x336699, feather: 2}}` 的前沿在半秒内移动 32 个局部像素。渐变光晕 `glowMix` 接受 `front`、`axis`、`origin`、`sigma`、两个 RGB `colors` 和两个 `alphas`。移动光带 `scanline` 接受 `front`、`inverseScale`、`axis`、`origin`、RGB `color`、`width`、`softness`、上下边界 `rows`、`strength` 及数值 `overlay`。扫描线的颜色、宽度、柔和度和强度均可使用具名参数。引擎自动选择内置着色器。`wipeTint` 默认作用于填充，其余两种着色默认作用于所有覆盖平面。

材质参数可通过 `{trackRange: [offset, count]}` 共用场景中的 `paintKeys`。偏移和长度都以数值对计数，每对依次为局部秒数和标量值。同一时刻的两个值保留突变前后的状态。内存中的场景也可用 `paintKeyData` 传入相同的数值对，每项为小端 float64，Python 使用 `bytes`，JavaScript 使用 `Uint8Array`。预备场景保留一份独立副本。

内存中的场景可以通过 `shapeDrawData` 传入带动画的形状实例，Python 使用 `bytes`，JavaScript 使用 `Uint8Array`。每条记录均为小端格式，开头六个无符号 32 位整数依次表示该记录之前的 `draws` 条目数、形状索引、运动层索引、父层栈索引、裁剪索引和材质数量。无父层栈或裁剪时，相应索引取 `0xffffffff`。接下来三个 64 位浮点数依次为以秒为单位的 `first`、`stop` 和 `clockStart`，最后按应用顺序写入各材质的无符号 32 位索引。记录位置必须单调不减，同一位置按写入顺序绘制，也可以放在最后一个具名条目之后。`Scene.to_portable()` 生成可编辑的具名条目。

独立制作的歌词行或装饰可通过 `compose_scene_fragments([base, row], order=...)` 合并导出。JavaScript 对应 `engine.composeSceneFragments([base, row], order)`。例如 `[1, 0, 1]` 依次取歌词行的第一项、基础场景的第一项、歌词行的第二项。每个片段的全部绘制项均按局部顺序取出，包括嵌套组和轨道展开后的绘制项。工作进程也可以为每个片段分别提供单调不减的 32 位无符号绘制位置。Python 可传入 `positions=[[4, 6], [2, 6]]`，JavaScript 的第二个参数可写作 `{positions: [[4, 6], [2, 6]]}`。Rust 展开绘制项后归并这些位置，位置相同时优先绘制靠前的片段。省略排序参数即按片段依次拼接。需要共同行间交接的轨道应在同一个片段内排版。第一项场景提供导出时钟和设置，各片段共用画布与编译时传入的字体。轮廓名称、形状及裁剪索引、颜料关键帧表和遮罩偏移各自在片段内解析。同名运动或材质程序须使用相同定义。单独打包一个片段即可传给其他工作进程。Python 的 `PreparedPortableScene` 和 `compile_scene_hook`，以及 Wasm 的 `prepareDraws`、`exportDraws` 和 `sceneResources` 均可直接使用打包字节。

分配并行绘制任务时，将按绘制顺序排列的 `(row, band)` 传给 `SceneFragmentPlan(passes, workers=4)`。JavaScript 使用 `engine.planSceneFragments(passes, {workers: 4})`。同一行标识共享编排状态的绘制步骤，空行标识表示交给调用方。空字符串或空值色带表示普通绘制。同名色带内相邻的步骤分配给同一任务，即使它们来自不同行。第零组包含调用方负责的位置，后续各组可独立编译。对一个分组或先前已编译的歌词行，调用 `plan.positions(order, emitted, joins=joins)`（JavaScript 使用 `{joins}`）。依次提供全部源步骤的全局位置、实际产生绘制的局部序号，以及按同一色带检查或合并扫色的每对相邻步骤的左侧局部序号。用返回的位置合并片段。如果得到 `None` 或 `null`，说明最终绘制顺序拆开了要求相邻的步骤，或同名色带延伸到了其他任务。此时应按最终顺序一起编译相关步骤。

多个绘制项复用字形轮廓和外观时，可调用 `engine.createVectorShapes()`。用 `catalog.add({shape: pathName, ...appearance})` 注册矢量形状并取得从零开始的稳定索引，重复的组合会返回同一索引。把 `catalog.packed()` 的结果作为 `vectorShapeData` 传给 `prepareDraws` 或 `exportDraws`，并在场景的 `paths` 中提供对应名称的轮廓。若同时提供 `definitions.shapes`，设置 `shapeRef` 时要在目录索引上加上该数组的长度。打包快照持有独立字节，继续添加形状或调用 `catalog.close()` 后仍可使用。调用 `catalog.named()` 可取得供 `definitions.shapes` 编辑的条目。Python 的 `Scene.to_portable()` 返回可编辑条目，`compile_scene_hook` 也接受同一张表的 `bytes`。

场景可以通过 `motionLayerData` 提供运动层，Python 使用 `bytes`，JavaScript 使用 `Uint8Array`。这些记录与 `motionLayers` 交错排列，共用同一套索引。每条记录以两个小端 uint32 开头，分别给出此前的具名层数和动画时序。时序可取较早层的索引以复用其动画，取 `0xffffffff` 表示静态层，取 `0xfffffffe` 表示内联时间线。接下来的九个 float64 依次表示位置、缩放、倾斜（各含 x、y 两轴）、旋转、不透明度和描边宽度。最后两个 uint32 RGB 颜色分别对应填充和描边。复用的时序会根据接收层的姿态重新计算动画起始状态。

内联时间线先写入以秒为单位的 float64 时钟原点，再写入 uint32 动画片段数。每个片段依次写入 `definitions.animations` 的 uint32 索引、uint32 标志位和两个 float64 秒数（局部开始时间、持续时间）。第 0 位启用叠加，第 1 位关闭结束保持。第 2、3 位分别表示随后附有 float64 进度偏移量和倍率，顺序固定。第 8 至 15 位指定曲线。0 沿用动画默认值，1 至 7 依次表示线性、平滑、更平滑、缓入、缓出、缓入缓出和跳跃。8 表示随后写入 uint32 节点数，再逐对写入 float64 时间和进度。其余保留位须为零。`engine.unpackMotionLayers(data, namedLayers)` 可将记录展开为可编辑的场景条目。

运动层也可以用 `baseValues: [[x, y, sx, sy, skewX, skewY, rotation, opacity, border], fill, outline]` 提供数值位姿。填色和描边色是 24 位 RGB 整数，位置、缩放和旋转沿用 `base` 命名字段的脚本像素、倍率和角度约定。

需要反复跳转时，可以一次载入整首歌，再按歌曲绝对秒数导出左闭右开区间。准备阶段会保留展开后的轨道、遮罩和字形轮廓，随后即可释放输入缓冲区并关闭字体。修改源场景后，再准备一份新场景即可。

在浏览器中可用 `engine.prepareLyricTargets({id, parents, targets})` 为选中的歌词节点绑定效果。`parents` 将子节点 ID 映射到父节点 ID。每个目标包含 `id`、歌词角色 `role`，以及可选的 `nodeId`、`tags` 和绘制别名 `aliases`。调用 `query({roles: ["character", "ruby"], tags: ["lead"]})` 可按原顺序取得匹配的目标索引。选中祖先或其绘制别名后，子节点会从结果中移除。共用同一视觉节点的重复音节仍保留各自的时间身份。查询可通过 `targets` 指定目标及顺序。用完后调用 `close()`。

如果已经通过 `prepareSceneBranch` 为场景创建了带字符串 ID 的分支，可调用 `engine.prepareLyricTargets({id, targets}, branches)`。Rust 按顺序读取各分支的父子关系。可选的 `parents` 映射能补充独立绘制的提示节点，也能覆盖已有的父子关系。关闭分支后仍可查询已创建的目录。

将一行的目标表作为 `targets` 传给 `engine.planKaraokeTransitions({entry, exit, timing, display, targets, height, row})`，即可用实测字形安排入场和退场。`height` 为脚本的像素高度，`row` 为排版分配的行号。每条规则的 `motion` 给出着色器效果、缓动及数值参数。数字目标索引按目标表中正文和注音字形出现的顺序计数。正文和注音支点、整组注音的边界、散开动画的随机种子及不同行的滑动方向均与 Python 的 `KaraokeEffects` 共用实现。

用 `engine.lyricRuleClocks(targets, {anchor, stagger})` 计算各选中目标的触发时刻。每个目标的 `timing` 数组以绝对秒数记录起止时间；可选的 `delay` 指定视觉延迟。每次工厂调用都会得到目标索引、区间、音符时长和错开量。`timing` 保留重复音符，`after_timing` 使用最晚的结束时刻。`enter` 和 `exit` 返回相对显示区间的偏移。传入含有时间区间和延迟的 `source`，可以用同一组音符驱动多个目标。

使用 linear、smooth 或 smoother 缓动的命名高亮会在场景中保留各次扫动。局部矩形的 `highlight` 保存着着色层 `layers`、每次扫动的绝对时间 `time` 和水平区间 `region`，以及采样窗口 `window` 和帧率 `fps`。在一次扫动上设置 `reverse` 可以从右侧开始。在着色层上设置 `reset` 会在新一轮开始时清除前几轮的覆盖区，设置 `hide` 则在最后一次扫动结束时释放覆盖区。自定义 Python 缓动会保存为采样后的矩形关键帧。

调用 `engine.highlightRegions(layers, {mode})` 可检查某一时刻各层的覆盖范围。每层的 `regions` 由行内坐标区间组成，返回值给出各区间及其所属图层的索引。`union` 要求重叠部分的 `appearance` 一致。`priority` 选择优先级最高的一层，并检查同优先级的外观；`layer` 按优先级从低到高保留所有层，重叠处的优先级必须互不相同。传入 `project: {body, drawing, glyphLeft, scale, owner}` 可得到指定层在字形局部坐标中合并后的区间。省略 `owner` 并设置 `complement: true` 可得到待唱层的区间。

在 JavaScript 中多次使用同一份矢量图形时，可先调用 `engine.packPath(contours)`，将得到的 `Uint8Array` 作为 `paths` 中的具名条目。其余条目可以继续使用轮廓数组。Python 映射接受相同内容的 `bytes`。保存为 JSON 时使用轮廓数组。

```js
const song = engine.prepareSceneJson(source);
try {
  const clip = song.exportHook({start: 36, end: 44});
  const frameResources = song.resources({start: 18, end: 19});
} finally {
  song.close();
}
```

含有字体或像素遮罩的 JavaScript 对象可交给 `engine.prepareDraws(recipe)`。Python 中使用 `with PreparedPortableScene(recipe, fonts=fonts) as song:`，再调用 `song.export_hook(start=36, end=44)` 或 `song.export_resources(directory, start=18, end=19)`。每次导出默认继承源帧率，也可以单独指定。模板保存前已经采样的动作会保留当时的采样结果。

多个动画层可共用一张时间表。将 `callsFrom` 设为前面某一层的索引，并用 `base` 指定本层的初始状态。设置 `captureAtStart: true` 的动画会以本层初始状态为基础，在自己的开始时刻捕获前序内置动画留下的通道值。自定义 GLSL 动画可用 `captured` 提供在 CPU 上求得的状态。

可在动画层的 `timeline` 中声明可编辑动画。`origin` 是可选的绝对起始秒数，`clips` 中每一段都提供局部起始秒数 `at` 和正的时长 `duration`。编译器按起始时间排列需要捕获状态的片段，再按声明顺序应用 `compose: true` 的片段。每段默认保留末值，设置 `hold: false` 可在结束时释放通道。滑动、缩放脉冲、漂移退场和曲线入场默认使用平滑缓动，其余动画使用线性缓动。可在片段上设置 `curve` 来指定缓动名称或曲线节点。

片段可直接给出 `motion`，也可以用从零开始的 `motionRef` 引用 `definitions.animations`。下例从图层初始位置移向目标位置，350 毫秒后开始淡出。

```js
const layer = {
  timeline: {origin: 2, clips: [
    {at: 0, duration: 0.5, motion: {type: "tween", target: {position: [80, 24]}}},
    {at: 0.35, duration: 0.2, motion: {type: "fadeOut"}}
  ]}
};
```

内置类型包括 `tween`、`transform`、`fadeIn`、`fadeOut`、`slide`、`jump`、`scalePulse`、`driftOut`、`curveIn` 和预设字形动画 `glyph`。补间只需给出要写的通道，填充和描边使用 24 位 RGB 整数。变换可提供位移、缩放、旋转、透明度和轴心；`parentPivot: true` 表示轴心使用父级坐标。JS 的 `engine.motionProgram(motion)` 返回着色器名称、选项、标量参数和所写通道。绘制项内的动画层、嵌套组和共用动画层都支持这些声明。

前端自行上传 GPU 纹理时，可用 `engine.sceneResources(recipe)` 或 `engine.sceneResourcesJson(source)`。返回值包含 GLSL 片元源码 `shader` 和两个已按行对齐的 `Uint8Array`。将 `mask` 作为 R8、`data` 作为 RGBA32F 上传，宽高分别取自 `metadata.KARAMASK` 与 `metadata.KARADATA`。元数据还包含播放时间范围，以及可见材质的 uniform 名称、控件和默认值。

场景可以携带着色器动画、着色器绘制、WGSL 材质、渐变、立体侧面和矩形裁剪关键帧。材质参数 `{input: "strength", value: 0.6}` 生成名为 `kara_input_strength_0` 的 libplacebo 参数。Python 动画与矩形裁剪回调按指定的 `fps` 在导出时采样，采样结果与连续着色器动画一同保存。`Scene.to_portable` 会在错误信息中标明无法转换的对象 ID。

## 在 mpv 中播放与跳转

调校模板时，可以直接在 mpv 中挂载 Hook 实时预览：

```sh
mpv --vo=gpu-next --gpu-api=vulkan --sid=no --glsl-shader=song.hook video.mp4
```

mpv 会把当前视频帧的显示时间戳（`PTS`，单位秒）传给着色器。连续时间 Hook 直接在这个时刻求值，回跳也走同一路径。按帧导出的 Hook 则选取导出网格上的对应帧。实际呈现哪些时间点由播放器决定。

暂停时跳到两个视频帧之间，mpv 可能显示后一帧，报告的播放位置仍是请求的时间。逐帧比对时，可跳到源视频某一帧的 PTS，并在同一 PTS 核对字幕。

请打开与歌词时间轴一致的原始视频。如果导出的是 36–44 秒区间 Hook，它也只会在原视频的 36–44 秒之间显示。宿主未传 `PTS` 时，`export(fps=...)` 会把顺序帧号换算为秒。第一帧应对齐导出的 `start`。

## 导出指定时间段

你可以只导出歌曲中的某一段来快速审核副歌，或将超长场景拆成多个片段：

```python
scene.export("chorus.hook", fps=60, start=36, duration=8)
```

配合 FFmpeg 的顺序帧计数器渲染片段时，把输入视频定位到相同的 `start` 时刻，并保持滤镜帧率与导出的 `fps` 一致：

```sh
ffmpeg -init_hw_device vulkan=vk -ss 36 -i video.mp4 -t 8 \
  -vf 'fps=60,libplacebo=custom_shader_path=chorus.hook' \
  -c:v libx264 -pix_fmt yuv420p -c:a aac chorus.mp4
```

`start` 和 `duration` 以歌曲秒数指定半开窗口。省略时长时一直导出到场景结束。

## 连续时间导出

默认导出按宿主提供的显示时间戳求值，单位为从曲首算起的秒数。导出窗口可从显示帧之间开始，同一份资源可以在 60 Hz、120 Hz 或任意可表示的跳转时刻绘制。

```python
scene.export("chorus-timed.hook", start=36.003, duration=8)
scene.export_resources("chorus-resources", start=36.003, duration=8)
scene.preview("chorus.html", start=36.003, duration=8)
```

如果 FFmpeg 宿主只提供顺序帧计数，将 `fps` 设为输入到滤镜的固定视频帧率，并让第一帧对应导出的起始时间。这个参数用于把帧计数换算成秒。动画曲线和对象生效区间按得到的时间戳求值。

资源目录包含 WebGL 场景着色器、覆盖图集、绘制记录纹理以及 Vulkan GLSL 顶点和片元入口。清单记录半开时间区间和 Vulkan 布局版本。各入口使用同一套绘制记录和着色器逻辑。边界使用 float32 歌曲秒数。多个边界舍入到同一 GPU 时间戳时，在那个时刻按声明顺序生效。

支持的内置动作组合、GLSL 运动和 Naga 转译的 WGSL 材质可在 GPU 求值。默认导出会以 fps 局部采样无法翻译为 shader 的 Python 仿射、透明度和绘制对象矩形回调。需要执行 Python 时，使用 `scene.prepare_live_hook().export_frame(directory, time=seconds)` 在生产端查询指定时刻。多次查询复用同一个准备好的 Hook，共享栅格覆盖缓存，每份结果写入各自的新目录。路径形变以及绘制对象和父组的普通矩形裁剪使用原回调。宿主向着色器传入同一个时间。单次查询的交付耗时包括新遮罩生成和更新资源上传。

绘制对象或组可以跟随另一个对象的世界位置、缩放、错切、旋转或透明度。`Scene.export()` 和 `Scene.to_portable()` 按帧率和声明的动画变化时刻采样被引用对象影响的世界姿态。子对象的局部动作仍可连续播放。有延迟时，先减去延迟，再将查询时刻限制在目标自身的生命期内。Python 的 `ReferenceFunction` 在模板导出时求值。使用受支持动画层的 `FollowObject` 会把跟随关系保存在场景中，前端可直接修改。

可移植场景的 `motionLayers` 条目可设置 `world: {nodes, window: [start, end], fps}`，最后一个节点决定输出姿态。每个节点通过 `lifetime` 指定生命期，通过 `layer` 引用先前的动画层。`parent` 和 `follow.target` 指向本组节点列表中较早的节点。例如，`follow: {target: 0, delay: 0.2, offset: [10, 0]}` 会复制目标 200 毫秒前的世界位置，再沿屏幕 x 轴偏移 10 个脚本像素。在跟随关系上设置 `channels` 可以选择其他通道，`opacityFactor` 可调整复制的透明度。JavaScript 回调可用 `engine.sampleTimes(start, end, fps, breakpoints)` 获取相同的全曲采样时刻和声明的时间边界。导出器从最后一个节点沿依赖关系收集窗口内的边界，包括经延迟平移后进入窗口的边界。每个节点传播的边界时间和每帧求值的不同依赖采样各限 250,000 个，边界时间表另允许两个端点。

回调可以通过 `engine.worldBreakpoints(nodes, [start, end])` 查询最后一个节点的时间边界。结果按时间排序并去重，声明在窗口端点的边界也会保留。每个节点提供自己的 `breakpoints` 数组，并可填写 `parent` 和 `follow: {target, delay}`。Python 使用 `scene.evaluator().breakpoints(object_id, window=(start, end))` 做同样的查询。省略窗口可取得全部声明的边界。

## 支持的效果与资源上限

Hook 着色器按图层顺序绘制文字与静态路径，支持仿射变换、透明度、普通矩形裁剪、填充与描边 `LinearGradient` 渐变（最多 16 个色标）、羽化走字、柔和扫光、融合辉光、立体 `Extrusion`、自定义 `ShaderMotion` 以及 WGSL `MaterialEffect`。这些效果的编写方法请参阅[颜色与材质](../guides/materials.md)、[动画与时间轴](../guides/animation.md)和[形状、裁剪与遮罩](../guides/geometry.md)。

Hook 对常见卡拉 OK 特性的处理方式如下：

- **走字与色带合并**会让几何和动画相同的相邻图层复用字形遮罩。柔和扫描线的实心中心可能需要独立的描边遮罩，两侧的半透明色带仍可分别合并绘制。
- **内置动画与缓动**：静态绘制在状态变化前持续复用；线性矩形关键帧在 GPU 上实时插值。独立的 `FadeIn`、`FadeOut`、`ScalePulse`、`Slide`、`Jump`、单缓动 `DriftOut` 以及针对 `position`、`scale` 或 `opacity` 的 `Tween` 均可直接导出，支持 `linear_rate`、`smooth_rate`、`smoother_rate`、`ease_in`、`ease_out`、`ease_in_out` 以及分段线性 `ProgressCurve`（包括控制点在 0..1 范围内的 `ProgressCurve.cubic_bezier(0.17, 0.17, 0, 1).at`）。
- **描边与淡入淡出**：缩放时普通描边默认保持脚本像素宽度，设置 `scale_border=True` 则随图形一起缩放。带描边文字淡入淡出时会自动切换遮罩，防止描边穿透半透明字面。
- **分组裁剪**：`ObjectGroup` 上的普通屏幕空间 `RectangleClip`（静态矩形或按分组时钟运行的 `RectangleKeyframes`）会与每个子对象的裁剪求交，同时作用于歌词走字色层与立体挤出侧面。


Hook 导出器不支持 `AssDialogue` 记录、矢量裁剪、反向裁剪、分组局部裁剪、变形路径（`PathObject.deform`），以及未获支持的动画通道或组合。遇到不支持项时会抛出 `SceneCompileError`，并给出对象 ID 与时间戳。

为保证播放流畅，Hook 导出强制执行以下资源上限：

| 限制项 | 上限 | 超限时处理 |
| --- | --- | --- |
| 单个 Python 回调的采样量 | 每个窗口 250,000 次 | 缩短窗口或使用可移植动画。 |
| 连续导出的时间区间 | `0 ≤ start < end ≤ 10,000,000` 秒 | 选择转换为 float32 后仍然不同的两个端点。 |
| 渐变色标数 | 每条渐变 `16` 个 | 减少填充或描边渐变中的色标。 |
| 单张覆盖遮罩宽度 | `2,048` 像素 | 拆分对象或缩小尺寸。 |
| 覆盖图集（`KARAMASK`） | `2,048 × 8,192` 像素 | 缩短导出时间段。 |
| 数据纹理（`KARADATA`） | `2,048 × 8,192` `rgba32f`（最多 67,108,864 个浮点数，超过 2²⁴ 后按纹素对齐） | 缩短导出时间段。 |
| 单个 64 × 64 像素图块候选平面数 | `1,024` | 复用遮罩或收紧动画覆盖范围。 |
| 单帧像素检查总量 | `128 × min(场景面积, 1920 × 1080)` | 减少同时重叠的平面或拆分特效。 |
| 文件体积（`max_bytes`） | 可选正整数 | 在替换目标文件之前检查。 |

> [!TIP]
> 连续导出遇到无法确定运动范围的特效时，会把该绘制对象列入所有图块的候选。此类运动可能增加每个图块的候选数，适合在目标显卡上实测。

由于 `.hook` 文件以十六进制文本存储纹理，长曲或复杂特效生成的文件可能较大。传输时建议先压缩 `.hook` 文件，渲染前再解压。

## 重复导出预览窗口

在本地浏览器中查看场景，可调用 [`scene.preview()`](README.md#在浏览器里实时预览)。需要频繁拖拽时间轴的预览宿主可以先准备一次快照，再反复导出任意时间窗口，避免重复测量字形：

```python
prepared = scene.prepare_hook()
defaults = prepared.material_inputs()
prepared.export_resources("preview-window", start=36.003, duration=8)
```

`prepared.material_inputs()` 会汇总整个场景中所有命名 `PaintInput` 的默认值，即使某个输入直到歌曲后段才首次出现。`prepared.export_resources` 会将二进制 `.bin` 纹理、`textures.json` 和 `scene.frag` 写入新目录，并在连续请求（包括回退跳转）之间复用已解析的对象层级与字形缓存。预览宿主可直接更新 `textures.json` 中声明的 `PaintInput` uniform 参数，无需重新导出。

修改 `Scene` 后，请重新调用 `scene.prepare_hook()` 生成新的快照。

## 下一步

- [预览与导出](README.md)
- [颜色与材质](../guides/materials.md)
- [动画与时间轴](../guides/animation.md)
- [故障排查](troubleshooting.md)
