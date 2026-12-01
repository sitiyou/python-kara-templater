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
