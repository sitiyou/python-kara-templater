# 卡拉 OK 特效

## 高亮与着色

`SwitchHighlight` 在音节起点切换填充色，`WipeHighlight` 沿整形后的文字
扫色。添加 `Scanline` 可在扫色前沿绘制色带。用 `feather` 柔化色彩边界，用 `pulse`
设置起音动效。具体参数见[高亮参考](../../reference/tracks.md)。

轨道的 `Gradient` 用 0–1 的归一化轴放置色标。`Glow` 和
`SecondaryOutline` 分别添加柔和光晕与第二层描边。若唱后需要另一套着色，
设置轨道的 `after_*` 参数。参见[扫色示例](../../../examples/basic_wipe.py)
与[着色参考](../../reference/paint.md)。

用 `LyricSpan.text` 选中词组，在轨道的 `effects` 中加一个 `LyricEffect`。默认同时选中正文和归属注音。只指定 `sung_outline` 就只改已唱描边，填充渐变和走字继续沿用轨道设置。

```python
word = LyricSpan.text("verse", "茜色")
effects = (
    LyricEffect(word.slice(0, 1), target="body", sung_outline=Color.hex("#FF91A4")),
    LyricEffect(word.with_reading("あかね"), target="ruby", sung_fill=Color.hex("#FF91A4")),
)
```

词组重复时，用 `occurrence=2` 选择第二处。共享注音时，从完整正文词组选取读音。可以在同一选区上叠加材质和动作。`LyricSpan()` 选整轨，`LyricSpan(chapter="coda")` 选指定章节。给默认效果设置 `binding="halo"`，后续规则可用同名绑定及 `mode="replace"` 或 `mode="remove"` 替换或停用选区上的效果。各规则按声明顺序生效。

动作的默认时钟 `syllable` 从各自音节起音开始。`span` 从词组起音开始，`release` 从词组收音开始，`display` 从歌词行实际出现时开始。用 `scene.measure(track, {"word": word})["word"]` 读取选区的画布边界、正文、注音与各自时钟。字形的 `local_center` 可直接用于局部遮罩。

用 `occurrence="all"` 选中所有互不重叠的匹配项。默认会检查选区是否切开字簇或共享注音。希望扩大到完整字簇和注音归属范围时，传入 `boundary="expand"`。用 `hit.readings_for(cell)` 可以取得一个正文字形对应的注音，包括和相邻字共用的注音。

把 `anchor=LyricAnchor(word)` 传给与歌词轨同层的 `Group`，该组就会跟随词组首字。组内坐标以字形中心为原点。要跟随注音或另一个字形，可以指定 `target="ruby"` 或从 0 起算的 `cell`。同一个装饰加上 `detach_at`，便会在指定的场景秒数取位，随后独立运动。出生时的姿态须能在编译时求值，遇到只能在 GPU 上运行的自定义动作会报错。[可运行示例](../../../examples/phrase_overrides.py)

**从 2.1 迁移。** 原先写在 `SungAccent` 里的颜色现由 `Track.effects` 中的 `LyricEffect` 提供。选好词组与注音后，按需给出 `sung_fill` 和 `sung_outline`。原先的转场字符串 `"four_way_in"` 改为调用公开配方 `four_way_in()`。

要在一个词收音前 40 ms 开始切片或移动，给规则设置 `relative_to=word, clock="release", clock_offset=-0.04`。在这个时点之前，仍由原轨道正常绘制该字。

### 临时换字和后缀重排

在从左向右的横排歌词轨上，把 `LyricReplacement` 加入 `Track.replacements`。换入的文字采用原字的已唱样式，其余歌词沿用各自的音符时间。

```python
from kara_templater import LyricReplacement, LyricSpan

title = LyricSpan.text("chorus", "Rewriter")
rewrite = LyricReplacement(title, "リライター", at="release", duration=0.6, layout="reflow")
```

词组收音后，片假名显示 0.6 秒。这段时间内，后面的正文、注音和标点一起按实测宽差移动。到时恢复原词和原位。默认的 `layout="slot"` 把新词放进原字宽，后文留在原位。替换为空字符串就能暂时隐藏文字。例如选中 `title.slice(7, 8)`，设 `relative_to=title, offset=-0.3, duration=0.2`，就能在整词开唱前短暂删去末字。同一时段对同一字位重复换字会报错。

### 按注音分段调整正文扫色

每段注音在自己的计时区间内扫色。多段注音共用一次正文扫色时，默认的 `reading_units=False` 会让正文从第一段开始到最后一段结束匀速扫完，段间休止也会继续推进。设为 `reading_units=True` 时，按每段的注音字数分配正文扫色距离，并在休止时停住。注音计时保持相同。

```text
{\k30}世|せ{\k40}界|か{\k20}#|い
```

「か」唱完时，「界」的 60 厘秒已经过了 40 厘秒，默认扫过三分之二。设为 `True` 时，「か」和「い」各一个假名，所以正文扫到一半。横排中，多个正文字共用一段注音时，`True` 也可以调整扫色经过字形交界处的位置。

## 排版与入退场

用 `ruby_font`、`ruby_size`、`ruby_border`、`ruby_bold` 和
`ruby_italic` 单独设置注音样式。用 `vertical=True` 竖排歌词，或用
`right_to_left=True` 从右向左排布。

为轨道添加 `TransitionPreset`，即可设置歌词行的入场和退场动效。例如
`TransitionPreset(enter="char_fade")` 让字符依次淡入，并沿用默认退场。
可用预设见[动作参考](../../reference/motion.md)。

多声部可为每个声部添加一条 `Track`，用 `SourceFilter` 按样式、说话人、
特效字段或章节筛选歌词。需要分区时，为各轨道指定 `region`。编译 Hook 时
默认协调轨道交接。用 `scene.layout()["conflicts"]` 检查无法通过调整显示时间
消解的重叠。参见[双轨示例](../../../examples/bilingual_tracks.py)。

## 让每排歌词依次变形

用 `morph` 指定换句的变形时长，单位为秒。每段里，各排第一句用 `enter` 入场，同排相邻的歌词通过变形交接，最后一句用 `exit` 退场。如果某排只有一句，这句同时使用入场和退场效果。省略 `morph` 时，每句各自入场和退场。

```python
track = Track(
    source=lyrics,
    rows=2,
    section_gap=5.0,
    transitions=TransitionPreset(enter="wave_in", exit="char_drip", morph=0.35),
)
scene.add(track)
```

轨道按实际排好的行号，在每段内配对。章节切换或演唱间隔超过 `section_gap` 时开始新段；设为零可关闭按间隔分段。旧句会保持到变形开始，新句通常在预览起点定形。如果上一句还在唱，排版器会先推迟新句预览；剩余时间不足时缩短变形，两句演唱首尾相接时直接切换。同排两句的必需演唱时间重叠时会报告排版错误。

用 `scene.layout()["tracks"][0].get("morphs", [])` 查看每次交接的前后两句 ID 和实际起止秒数。起止相同表示直接切换。手动指定字形或路径的用法见[形状与变形](geometry.md)。

## 在指定时间变形矢量路径

```python
from kara_templater import PathDraw, Scene, Transform, Vec2, VectorPath

scene = Scene(width=640, height=360, end=2.0, fps=60)
midpoint, duration = 1.0, 0.35
start, end = midpoint - duration / 2, midpoint + duration / 2

for x, before, after in [(280, "山", "星"), (360, "河", "海")]:
    position = Vec2(x, 270)
    source = VectorPath.from_text(before, "Noto Serif CJK SC", size=72)
    target = VectorPath.from_text(after, "Noto Serif CJK SC", size=72)
    scene.add(
        PathDraw(source, 0, start, position=position),
        Transform(source, target, start, end, position=position, easing="smooth"),
        PathDraw(target, end, 2.0, position=position),
    )

scene.export("build/fast-text-morph.hook")
```

想用自己惯用的播放器观看，
可以用带 `libplacebo` 滤镜的 FFmpeg 和 Vulkan 将这两秒转场导出为 MP4。

```sh
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk \
  -f lavfi -i color=s=640x360:r=60:d=2 \
  -vf 'format=rgba,hwupload,libplacebo=custom_shader_path=build/fast-text-morph.hook:format=rgba,hwdownload,format=rgba' \
  -c:v libx264 -pix_fmt yuv420p build/fast-text-morph.mp4
```

如果你使用 mpv，也可以直接预览 Hook。

```sh
mpv --vo=gpu-next --glsl-shader=build/fast-text-morph.hook 'av://lavfi:color=s=640x360:r=60:d=2'
```
