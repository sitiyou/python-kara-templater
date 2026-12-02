# 卡拉 OK 特效

## 高亮与着色

`SwitchHighlight` 在音节起点切换填充色，`WipeHighlight` 沿整形后的文字
扫色。用 `reading_units=True` 让正文扫色跟随注音片段的时间，或添加
`Scanline` 在扫色前沿绘制色带。用 `feather` 柔化色彩边界，用 `pulse`
设置起音动效。具体参数见[高亮参考](../../reference/tracks.md)。

轨道的 `Gradient` 用 0–1 的归一化轴放置色标。`Glow` 和
`SecondaryOutline` 分别添加柔和光晕与第二层描边。若唱后需要另一套着色，
设置轨道的 `after_*` 参数。参见[扫色示例](../../../examples/basic_wipe.py)
与[着色参考](../../reference/paint.md)。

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

## 同一行歌词的快速字形转场

《Rewriter》的上行歌词会变成下一句排在上行的歌词，下行轮到换句时再变形。每次变形持续
**0.35 秒（60 fps 下为 21 帧）**，以原来的换句时刻为中心。旧句保持到换句前
0.175 秒，新句在换句后 0.175 秒定形。要加快切换，固定中心时刻，缩短变形时长即可。

可以用公开 API 在同一行的位置配对字形轮廓，先试这个速度。下面的两秒示例使用
Noto Serif CJK SC 字体，在第 1 秒把「山河」变成「星海」。前后两段 `PathDraw`
分别保持旧词和新词，中间的 `Transform` 负责变形。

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

导出的 Hook 可以在支持 libplacebo 用户着色器的渲染器中运行。想用自己惯用的播放器观看，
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

整曲版使用定制 Hook，按实际排版位置分别配对正文和注音。交接期间只接管该行旧句和新句的文字，
另一行歌词、跟唱扫色和节拍装饰仍由原模板控制。自动为同一行的歌词配对是这个 Hook 的专用逻辑。
参见[逐字变形示例](../../../examples/text_transform.py)和 [`Transform` 参考](../../reference/scenes.md#transform)。
