# 卡拉 OK 特效

## 高亮与着色

`SwitchHighlight` 在音节起点切换填充色，`WipeHighlight` 沿整形后的文字
扫色。添加 `Scanline` 可在扫色前沿绘制色带。用 `feather` 柔化色彩边界，用 `pulse`
设置起音动效。具体参数见[高亮参考](../../reference/tracks.md)。

轨道的 `Gradient` 用 0–1 的归一化轴放置色标。`Glow` 和
`SecondaryOutline` 分别添加柔和光晕与第二层描边。若唱后需要另一套着色，
设置轨道的 `after_*` 参数。参见[扫色示例](../../../examples/basic_wipe.py)
与[着色参考](../../reference/paint.md)。

要在唱到名字时为它换色，可在轨道的 `sung_accents` 中添加 `SungAccent`。分别指定正文和注音的字符范围，包含起点，不含终点。注音按该行所有注音拼接后的顺序计数。选中字形随扫色切换到指定的填充色和描边色，换行变形也从这套颜色开始。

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
