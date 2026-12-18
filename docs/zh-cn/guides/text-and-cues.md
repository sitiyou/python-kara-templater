# 编排注音与倒数提示

注音跟随计时片段；倒数使用独立标记，因此第一拍的演唱时间可以保持原样。

<!-- live-example id="sweep-ruby" -->

## 定位与分组注音读音

```python
from kara_templater import Document, LyricSegment, LyricSource, LyricUnit

line = LyricSource("lead-1", 1, 3, "星の声", (
    LyricUnit(0, 1, (LyricSegment(1, 1.5, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(1.5, 1.7),)),
    LyricUnit(2, 3, (LyricSegment(1.7, 3, "こえ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)
```

一个长音可以含多段计时与读音。用 `ruby_size` 和 `ruby_border` 保证小假名清晰。给高亮设置独立的 `ruby_color`，拖动长音查看扫色是否与发音同步。

用 `Track.symbols` 将一个有计时的歌词字符画成矢量字形。键是单个字符，
`LyricSymbol` 定义轮廓和字宽。轮廓以基线为原点，单位为 em，y 轴向下。
字符保留自己的计时和注音。

## 为 Track 添加倒数提示

```python
from kara_templater import CuePath, LyricCue, SignalCue, Track, WipeCue

lead = Track(
    source=song,
    cues={"lamps": SignalCue(step_duration_hint=1 / 3)},
    line_cues={line.id: (LyricCue("pickup", "lamps", placement="inline"),)},
)
```

`line_cues` 按轨道上的唱句 ID 绑定命名预设，保留原歌词来源。`offset=0` 绑定到正文开头，其他偏移按正文字符计数。行内排版会在歌词旁为倒数灯留位。灯列倒数一秒，离首个音节最近的那盏灯最后熄灭。

把标记设为 `independent`，再把预设的 `line_edge` 设为 `"above"`，就能把灯列放在横排歌词上方，与行首对齐。设置 `direction="right_to_left"` 后，行首上方的那盏灯最后熄灭。

```python
lead = Track(
    source=song,
    cues={"lamps": SignalCue(line_edge="above", direction="right_to_left", step_duration_hint=1 / 3)},
    line_cues={line.id: (LyricCue("pickup", "lamps", placement="independent"),)},
)
```

改成 `"below"` 即可放在行首下方。排版器测量灯列覆盖范围内的正文和注音，自动留出间距。用 `gap` 可调整这段距离。单独添加的 `PathDraw` 使用自己的坐标，歌词不会为它留位。

每盏指示灯、每个扫色图标和最高的音量柱默认都取正文字号（`size_ratio=1.0`）。调整 `size_ratio` 可让它们按比例跟随正文字号。要固定像素大小，指示灯和图标用 `size`，音量柱用 `height`。文字倒数默认继承正文字号，可用 `font_size` 调整。在[组件库示例](../examples/component-coverage.md)中用 `cue-placement` 对照三种摆位。

可见导唱符默认沿用正文着色。标准导唱符的描边和阴影随尺寸缩放，也可沿用整轨渐变。`StepWipeCue` 对指定的矢量路径直接使用轨道的笔宽。扫色两侧分别用待唱和已唱样式。要单独指定颜色，在导唱预设中设置 `before`、`after` 或 `outline_color`。

### 选择倒数形式

按所需的倒数效果选用预设。灯的 `size`、文字的 `font_size`、柱条的 `height` 都以脚本像素计。

| 预设 | 起唱前的表现 | 提示结束时 |
| --- | --- | --- |
| `WipeCue` | 一排图标（默认每步一个）从唱前色扫到唱后色，可连续或分步。默认圆形，从左向右扫色。 | 图标消失。 |
| `VolumeCue` | 递减音量柱在最后一步前每步闪烁一次，最后一步从左到右依次填满高亮色（默认 `count=4`）。 | 全部音量柱消失。 |
| `SignalCue` | 一排图标默认从左往右依次熄灭。与 `WipeCue` 共用同一组图标选项。 | 最后一盏灯消失。 |
| `StepWipeCue` | 每步独立扫过一个矢量图形，已扫色的图形继续留屏。 | 倒数结束后整排消失。 |
| `BarsCue` | 递减条状倒数按步依次减少一条。 | 最后一条消失。 |
| `TextCue` | 每步显示对应的文字标签（默认从 `steps` 倒数到 1）。 | 最后一个标签消失。 |

设置 `direction="right_to_left"` 可让灯从右往左熄灭。用 `spacing` 调整灯距，用 `slide` 控制灯淡出时的偏移。

`SignalCue`、`WipeCue` 和单独绘制的 `Icon` 共用一组[图标名称](../../reference/documents.md#cueicon)。例如，`SignalCue(shape="petal")` 每拍熄灭一片斜向樱瓣。换成 `WipeCue(shape="petal")` 就能给整排花瓣连续扫色。

| 形状 | 名称 |
| --- | --- |
| 几何图形 | 圆形 `circle`、五角星 `star`、四角星芒 `sparkle`、菱形 `diamond`、爱心 `heart` |
| 自然 | 樱瓣 `petal`、新月 `crescent`、嫩叶 `leaf`、闪电 `bolt` |
| 音符 | 八分音符 `note8`、十六分音符 `note16`、双音符 `notepair` |

一排扫色图标默认在相邻描边之间留出至少八分之一图标尺寸的间隙，图标画布内已有的留白也计入。可用 `spacing` 按脚本像素指定画布之间的距离。`spacing=0` 表示画布边缘相接。

```python
stars = WipeCue(shape="star", progress="stepped", direction="right_to_left", step_duration_hint=1 / 3)
lead = replace(lead, cues={"lamps": stars})
```

## 计时、BPM 与提示放置方式

各预设都用 `steps` 指定步数（默认 3），用 `step_duration_hint` 指定期望的单步秒数（默认 1）。没有 BPM 时，每步恰好持续这么久。有 BPM 时，从 `(60 / BPM) × 2ⁿ`（n 为任意整数）中取最接近期望值的时长，距离相同取较短者。例如 120 BPM 下，期望 0.3 秒会得到 0.25 秒，也就是半拍。

倒数默认在第一个演唱音符开始时结束。用 `end_offset` 按秒指定相对于起唱点的提前或延后量。歌词行提前入场时，导唱符随行出现，保持初始状态直到倒数开始。从本轨上一句唱完或歌曲开头算起，若放不下完整倒数，排版器会跳过整组导唱符及其占位。

给轨道设置 `ChapterCue`，即可在每章开头自动添加导唱，默认放在行内。如果章首也有 `line_cues`，章节倒数结束时接上第一段逐句倒数。逐句倒数可以提前正文和入场动画，演唱及走字时点仍跟随歌词原轴。

```python
from kara_templater import ChapterCue, Color, Track

lead = Track(source=song, chapter_cue=ChapterCue(WipeCue(after=Color.hex("#D97070"))))
```

给章节导唱设 `placement="independent"`，再给预设设 `line_edge="above"`，即可让它在正文入场前先在上方倒数。要让正文随章节导唱一起入场，用 `start_with_cue=True`。两段倒数接力时，即使正文已在预读，逐句导唱也会等到自己的倒数开始才出现。

时间放不下两段时，保留逐句倒数，省略章节倒数。接力时，章节预设的 `end_offset` 相对于第一段逐句倒数的开始；负值会留下间隔，章节倒数不能延至逐句倒数开始之后。

ASS 和结构化歌词都在 `Track` 上配置倒数。「◆」等记号也可以直接放进歌词，给它自己的计时标签并选用包含该符号的字体。

## 使用自绘图标

在单位正方形内绘制图标，用 `scene.register_path("sun", path)` 注册。`SignalCue(shape=CuePath("sun"))` 会依次熄灭图标，`WipeCue(shape=CuePath("sun"))` 会在图标上扫色。导唱符尺寸控制图形缩放，扫色预设按图形的实际边界计算间距。

用 `StepWipeCue(shape=CuePath("sun"), size=36, advance=1.2, reserve=Vec2(130, 36))` 让每一步独立扫过一个图形。`advance` 是相对于图形尺寸的步距。`reserve` 用脚本像素指定行内预留框，`offset` 指定首个图形在框内的位置，`feather` 用脚本像素指定扫色边缘的羽化宽度。

## 为自绘倒数计时

用 `ChapterCue(CountInClock(...), chapters=("verse", "bridge"))` 在指定章节开头解析倒数步长。用 `Scene.measure` 测量章首唱句，再从 `measurement.line.count_ins` 读取各步的场景秒数。自绘图形可用同一句的 `origin`、`bounds`、`display` 独立摆放。

同一个测量入口也提供内置倒数预设的各步时间。
用 `ChapterCue(..., start_with_cue=True)` 让章首歌词随倒数一起入场。
倒数放不下时，这句沿用普通预读。

## 下一步

- [导入带时间轴的歌词](documents.md)
- [为高亮添加自定义动画](../tutorials/lyric-highlights.md)
