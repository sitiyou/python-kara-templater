# 播放与渲染 Hook

独立 Hook 包含着色器、计时数据和字形覆盖率。编译后可直接交给播放端，播放机无需安装制作时使用的字体。

场景中的正文、注音和独立文字均以每 em 的画布像素数指定字号。

## 导出并用 FFmpeg 渲染

```sh
python -m kara_templater examples/karaoke.ass build/song.hook --fps 60
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk -i video.mp4 \
  -vf 'fps=60,format=rgba,hwupload,libplacebo=custom_shader_path=build/song.hook:format=rgba,hwdownload,format=rgba' \
  -c:v libx264 -pix_fmt yuv420p -c:a aac build/karaoke.mp4
```

这个例子输出恒定 60 fps，让按帧号换算的时钟与视频一致。保留其他恒定帧率时，同时调整 `--fps` 和滤镜帧率。FFmpeg 需要可用的 libplacebo 滤镜和 Vulkan 设备。

估算渲染开销较高时，导出会提示开销峰值的时间点，并继续生成 Hook。用目标分辨率和播放设备检查该片段的实际速度。

`Scene(overlay=True)` 让支持透明叠加的合成端以原分辨率只渲染画布上有内容的区域。存在局部占用区域时，Hook 提供 `OVERLAY_*` 参数。使用该区域的合成端需要传入完整画布尺寸。用 `PreparedScene.export_hook(overlay=...)` 可单独设置一个导出窗口。这个导出选项与控制排版的[叠放轨道角色](../guides/tracks.md)相互独立。

## 在浏览器中编译

先在桌面端保存场景和已解析的字体；字体集合中的字面索引也要保存。以下代码沿用[快速上手](../getting-started.md)中的场景。

```python
import json
from pathlib import Path
from shutil import copyfile
from kara_templater import wasm_assets_dir

out = Path("build/player")
out.mkdir(parents=True, exist_ok=True)
payload, faces = scene.export_portable()
fonts = []
for i, face in enumerate(faces):
    name = f"face-{i}.bin"
    (out / name).write_bytes(face.data)
    fonts.append({"url": name, "index": face.index})
(out / "song.json").write_text(json.dumps({"scene": payload, "fonts": fonts}), encoding="utf-8")
for name in ("wrapper.mjs", "kara_core.wasm"):
    copyfile(wasm_assets_dir() / name, out / name)
```

分发模块和绑定时，可使用附带许可声明的[独立 Wasm 构建产物](../contributing/setup.md#构建-webassembly-产物)。用 HTTP 提供播放器目录。在同目录的 JavaScript 模块中加载 Wasm 引擎并编译 Hook。浏览器预览可调用 `core.sceneResources(scene, faces)` 取得着色器与纹理数据，参见[画廊工作线程](../../../site/src/lib/compiler.worker.js)。

```js
import {loadCore} from "./wrapper.mjs";

const bytes = async url => (await fetch(url)).arrayBuffer();
const core = await loadCore(await bytes("./kara_core.wasm"));
const {scene, fonts} = await (await fetch("./song.json")).json();
const faces = [];
try {
  for (const {url, index} of fonts) faces.push(new core.FontFace(await bytes(url), index));
  const hook = core.exportDraws(scene, faces);
  console.log(hook.byteLength);
} finally {
  for (const face of faces) face.close();
}
```

Wasm 绑定会在控制台输出渲染开销警告。将 `{onWarning: displayMessage}` 作为 `loadCore` 的第二个参数，即可在播放器界面显示提示。

### 在 JavaScript 中调整轨道

便携场景 JSON 使用 `schemaVersion: 1`，字段名采用小驼峰写法。用
`Scene.export_portable()` 保存场景，并用配套的 Wasm 编译。如果在 JavaScript
中直接构造场景对象，请在顶层写上 `schemaVersion: 1`。

在调用 `exportDraws` 前，可以修改便携轨道的 `layout.track` 排版选项或 `output` 样式。下面用已加载的字面重新导出 Hook。

```js
// Inside the try block above, while the font faces are open.
const track = scene.draws.find(draw => draw.track).track;
track.layout.track.rows = 2;
track.output.highlight = {type: "wipe", color: 0x68D8FF00, feather: 5};
const revised = core.exportDraws(scene, faces);
```

打包颜色采用 `0xRRGGBBAA`，最低字节使用 ASS 透明度。Python 的 `Color.to_u32()` 会完成这个转换。

#### 行位与换行

轨道默认双行交错。用 `layout.track.rows`、`anchor`、`align` 或 `rowStep` 调整行位。设 `resetOnChapter: false` 可跨章节继续交错，设 `centerUnpairedLastLine: false` 可让章尾落单的一句沿用普通对齐。在 `linePlacements` 中，以源唱句 ID 为键，用 `{kind: "row", row, align}` 指定轨内行位，或用 `{kind: "solo", anchor, align, region}` 独立摆放。独立摆放的唱句跳过轨道行位计数。

用 `{kind: "row", startSection: true}` 在指定唱句重启行位交错。`rowContinuity` 仅在段内生效；设 `rowContinuity: {holdUnpairedRows: false}` 可让上一组没有被替换的行在段尾按原定时间退场。

要设置独立扫色，给 `output.wipes` 添加歌词选区 `span`、场景秒起止 `time`、打包颜色 `color` 和 `target`，后者可选 `"fill"` 或 `"outline"`。 [独立扫色](../guides/effects.md#在同一行设置独立扫色)

#### 入场、退场与起音装饰

用 `layout.track.transitions` 在每行的显示时段内安排入退场。入场与退场均支持 `none`、`fade`、`rise`、`char_fade`、`char_drip` 和 `spin_flip`。`slide_in` 和 `slide_out` 可沿水平方向滑动，第一行与后续各行的滑动方向相反。入场还支持 `tilt_pop`、`wave_in` 和 `tracking_in`。入场和退场都可选择 `utopia`，默认绕基线运动，退场跟随各歌词单元的时值。`scatter_out` 让字形向外散开，`converge_out` 让字形聚拢。`glow_in` 和 `glow_out` 在每个正文字形两侧展开残影。`stretch_in` 和 `stretch_out` 横向拉伸字形及其五层描边。用 `output.shine` 指定这些装饰的颜色。散开的方向由整数 `seed` 控制，默认值为零。逐字特效适用于横排。默认情况下，注音跟随所属正文。设置 `entryUnit: "character"` 或 `exitUnit: "character"` 可让注音逐字独立运动。整行淡入淡出的时长由 `entryDuration` 和 `exitDuration` 指定，单位为秒。例如可以用 `{size: 100, track: {transitions: {entry: "tilt_pop", exit: "spin_flip"}}}` 作为排版选项。

用 `entry: "write"` 逐字描线再填色，用 `exit: "unwrite"` 从末字开始收回。横排和竖排均可使用。用 `entryDuration` 和 `exitDuration` 设置时长，单位为秒。

给横排扫色轨的退场设置 `exitTiming: {lag: 1, at: "complete", delay: 0, tailStep: 0.18}`，可在后一字填充扫完时触发当前字的退场。`exitDuration` 是每个字的秒数。见[扫后退场](../guides/effects.md#扫完一个字就让它退场)。

在 `entry.cycle` 中逐项提供动作。例中四个滑动偏移按正文 em 计，依次应用到歌词单元及其注音。

```json
{"entry": {"cycle": [
  {"type": "slide", "offset": [-0.6, 0], "curve": "smooth"},
  {"type": "slide", "offset": [0, -0.85], "curve": "smooth"},
  {"type": "slide", "offset": [0, 0.85], "curve": "smooth"},
  {"type": "slide", "offset": [0.6, 0], "curve": "smooth"}
]}, "entryDuration": 0.48}
```

用 `entryByLine` 或 `exitByLine` 按歌词行 ID 覆盖进出场。阶段可声明 `target`（`both`、`body`、`ruby`）及错峰比例 `stagger`。动作 `{"type":"motion","motion":…}` 使用 0 到 1 的阶段时间。

`output.effects` 的每条规则都有一个 `span`。可按行 `line`、章节 `chapter`、词组 `phrase`、从 1 开始的出现序号 `occurrence` 或 `"all"` 选择，`bounds` 是相对于词组的左闭右开区间。用 `reading` 和 `readingOccurrence` 缩小归属注音的范围。规则可以给出 `sungFill`、`sungOutline`、`motion`、`material` 或 `fragments`。用 `binding` 命名后，后续规则可用 `mode: "replace"` 或 `"remove"` 在自己的选区内替换或移除它。可用 `relativeTo` 指定另一个选区作为演唱时钟。

在 `output.replacements` 中声明临时换字，每项包含 `span`、`text`、`at`、`offset` 和 `layout`，还可传入 `duration`、`relativeTo`、`motion` 或 `brush`。组的 `anchor` 引用同层歌词轨上的选区。用 `target` 及从 0 开始的 `cell` 选择字形，传入场景秒数 `detachAt` 可让装饰出生后独立运动。[模板写法与时钟](../guides/effects.md)

用 `layout.track.particles` 在音符开始时生成粒子。例如，`{particles: {kind: "twinkle", size: 0.3, colors: [0xFFCC5500]}}` 在正文字形处绘制星星。`kind` 支持 `ripple`、`note`、`petal`、`snow`、`snow_solid`、`twinkle` 和 `twinkle_classic`。`size` 以字形 em 为单位，默认 0.4。省略 `colors` 使用扫过后的文字颜色。`rate` 可按每秒粒子数覆盖各音符的默认发射数量，涟漪保持固定间隔。入退场也支持 `sparkle`、`ripple`、`note`、`petal`、`snow` 和 `snow_solid`。碎片入场使用 `assemble_in`，退场使用 `dissolve_out`。`layout.track.particles.maxParticles` 限制一行歌词的粒子总数，默认 512。

设 `layout.track.transitions.fit: "preserve"` 可要求完整进退场时长，默认允许缩短。`layout.track.tail` 指定希望延长的留屏时间。`layout.track.particles.reserveLifetime` 会保留音头触发的完整粒子动画时段。

#### 提示图形与计时

在 `layout.track.cues` 中定义预设，再在 `layout.track.lineCues` 中按唱句 ID 绑定。例如 `cues: {bars: {type: "bars"}}` 和 `lineCues: {"verse-1": [{id: "intro", preset: "bars", placement: "inline"}]}`。用 `layout.track.chapterCue: {preset: {type: "wipe"}, placement: "inline"}` 添加章节倒数。章首两种提示并用时，章节倒数接到逐句倒数；只放得下一段时，省略章节倒数。步长、速度、摆位与 `endOffset` 见[导唱计时](../guides/text-and-cues.md)。在预设设置 `keepSpace: false` 可在提示结束时收回行内占位。`signal` 与 `wipe` 都可用 `shape: "custom"` 指定自绘图形，在 `path` 中填写已注册的路径名。可通过 `before`、`after` 和 `outlineColor` 指定 0xRRGGBBAA 颜色，其中 AA 为 ASS 透明度。设置 `reverseTiming: true` 可按逆序把时间分配给正文，并隐藏该行注音。

`type: "text"` 会测量每步的文字，在同一个占位框内居中显示。默认按顺序显示 3、2、1，可通过 `labels` 为每步设置文字。`fontSize` 使用脚本像素，`fonts` 使用轨道正文字体栈的索引。`type: "wipe"` 可对一个或多个图标连续扫色。设置 `progress: "stepped"` 可在每一步的起点切换，或用 `front: [[0, 0], [0.5, 1], [1, 0]]` 指定局部秒数和进度。在相同时间写入两个关键帧可产生跳变。

用 `stepDurationHint` 指定期望的单步时长，单位是秒。用 `type: "stepWipe"` 让已注册的
`path` 每步画出一笔。

#### 自定义节奏符号

在 `guideSymbols` 中为一个正文字符设置 `{path: contours, advance: 0.8}`，即可用矢量路径显示该字符，并保留它的歌词时值与注音。路径坐标相对基线，y 轴向下。路径的一个单位默认等于正文字号，也可以用 `size` 指定脚本像素大小。字体无需包含标记字符。

#### 扫色、辉光与渐变

扫色方向跟随横排阅读方向，反向时序会将其翻转。也可以用 `output.highlight.reverse` 显式指定最终方向。在高亮选项中设置 `feather` 可按脚本像素指定横向扫色前沿的羽化宽度。注音默认继承该值，也可用 `rubyFeather` 单独指定。`frontColor` 指定羽化前沿的颜色。切色和扫色均可用 `outlineColor` 和 `rubyOutlineColor` 指定已唱文字的描边色。

在 `highlight` 的 `wipe` 中加入 `pulse: "utopia"`，横排正文和注音就会在各自的音符内围绕基线放大、回落。加入 `scanline: {color: 0xFFDCF000, width: 10, softness: 5}` 可让光带沿扫色边缘移动。`width` 和 `softness` 使用脚本像素，默认根据画布高度缩放。`softness: 0` 产生硬边光带。`strength` 接受 0 到 1 的强度。设置 `readingOnly: true` 后，带有完整注音的音节只在注音上显示光带。 使用 `pulse: "zoom"` 可让字形绕中心缩放，回落最多持续 0.30 秒。若同一字形的下一音符提前开始，回落会随之截短。可选的 `curveLevel` 取值为 0 至 5。

输出选项 `secondaryOutline: {color, width}` 可添加第二层硬描边，`glow: {color, border, blur, opacity}` 可添加独立光晕。宽度、边框与模糊量均使用脚本像素。`afterSecondaryOutline` 和 `afterGlow` 指定唱到音符后的效果。两种光晕的边框相同且模糊量相同并大于零时，光晕颜色随扫色边缘平滑过渡。设置 `blendGlow: false` 可保留清晰的分界。

用 `gradient` 设置待唱字面的渐变，用 `afterGradient` 设置已唱字面的渐变。例如 `{colors: [[164, 241, 255], [88, 200, 244]]}` 以 RGB 三元组指定颜色。默认的纵向渐变覆盖单个字形；`axis: "x"` 让正文和注音共用整行正文的横向范围。`positions` 可按比例指定各颜色的位置。`channel` 可选 `fill`、`outline` 或 `both`。设置 `units: [{text: "論理", reading: "いみ"}]` 后，只有对应词和注音使用渐变。省略 `reading` 可仅按正文匹配。

## 在 mpv 中播放与跳转

```sh
mpv --vo=gpu-next --sid=no --glsl-shader=build/song.hook video.mp4
```

使用和歌词对齐的原始视频时间轴。宿主提供 PTS 时，着色器按实际显示帧的时间计算。暂停拖动落在两帧之间时，请对照实际显示帧的时间戳。关闭内嵌字幕可避免重复显示歌词。

## 导出指定时间段

```python
from pathlib import Path
with scene.prepare() as prepared:
    for index, (start, end) in enumerate([(0, 2), (2, 4)]):
        Path(f"build/window-{index}.hook").write_bytes(prepared.export_hook(start=start, end=end))
```

`end` 是绝对结束时间。副歌窗口沿用原曲时钟，传入副歌的起止时间，并在原视频对应位置检查。

## 连续时间导出

编译器保存几何和动作计时。0.35 秒的轮廓形变在 30 和 60 fps 下共享首尾轮廓；中间姿态由渲染器按显示帧计算。仅提供帧号的宿主会使用 `Scene(fps=...)` 的回退帧率。

## 支持的效果与资源上限

导出 Hook 时用 `max_bytes` 限制文件大小。整曲较大时，选同一个短窗口，分别开启和关闭最重的装饰做对比。字形覆盖范围和同时叠加的绘图数量，都可能比单个长音的持续时间更重要。

## 重复导出预览窗口

导出多个窗口时只准备一次场景，上下文结束时会释放原生资源。浏览器端可复用 `new core.PreparedScene(scene, faces)`，每个窗口调用 `compile({start, end})`，最后调用 `close()`，然后释放字体句柄。[分段预览示例](../../../examples/prepared_preview.py)

## 下一步

- [预览与导出](README.md)
- [故障排查](troubleshooting.md)
