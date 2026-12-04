# 编排注音与倒数提示

注音跟随计时片段；倒数使用独立标记，因此第一拍的演唱时间可以保持原样。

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

## 为 Track 添加倒数提示

```python
from dataclasses import replace
from kara_templater import LyricCue, Track

marked = replace(line, cues=(LyricCue("pickup", "lamps", placement="inline"),))
lead = Track(source=(marked,), cues={
    "lamps": {"type": "signal", "steps": 3, "step_duration_hint": 1 / 3},
})
```

标记按名称选择提示预设。行内排版会在歌词旁为倒数灯留位。灯列倒数一秒，离首个音节最近的那盏灯最后熄灭。

把标记设为 `independent`，再把预设的 `lineEdge` 设为 `"above"`，就能把灯列放在横排歌词上方，与行首对齐。设置 `direction="right_to_left"` 后，行首上方的那盏灯最后熄灭。

```python
marked = replace(line, cues=(LyricCue("pickup", "lamps", placement="independent"),))
lead = Track(source=(marked,), cues={
    "lamps": {"type": "signal", "lineEdge": "above", "direction": "right_to_left",
              "steps": 3, "step_duration_hint": 1 / 3},
})
```

改成 `"below"` 即可放在行首下方。排版器测量灯列覆盖范围内的正文和注音，自动留出间距。用 `gap` 可调整这段距离。单独添加的 `PathDraw` 使用自己的坐标，歌词不会为它留位。

每盏指示灯、每个扫色图标和最高的音量柱默认都取正文字号（`sizeRatio: 1.0`）。调整 `sizeRatio` 可让它们按比例跟随正文字号。要固定像素大小，指示灯和图标用 `size`，音量柱用 `height`。文字倒数默认继承正文字号，可用 `fontSize` 调整。在[组件库示例](../examples/component-coverage.md)中用 `cue-placement` 对照三种摆位。

五种内置导唱符默认沿用正文的填充、描边、二重描边、阴影、模糊、辉光和整轨渐变。描边和阴影随导唱符尺寸缩放。扫色导唱符的两侧分别使用正文的待唱和已唱样式。需要单独指定颜色时，在导唱预设中设置 `before`、`after` 或 `outlineColor`。

### 选择倒数形式

在预设的 `type` 中选用下列值。灯的 `size`、文字的 `fontSize`、柱条的 `height` 都以脚本像素计。

| 工厂 | 起唱前的表现 | 提示结束时 |
| --- | --- | --- |
| `wipe` | 一排图标（默认每步一个）从唱前色扫到唱后色，可连续或分步。默认圆形，从左向右扫色。 | 图标消失。 |
| `volume` | 递减音量柱在最后一步前每步闪烁一次，最后一步从左到右依次填满高亮色（默认 `count=4`）。 | 全部音量柱消失。 |
| `signal` | 一排图标默认从左往右依次熄灭。与 `wipe` 共用同一组图标选项。 | 最后一盏灯消失。 |
| `bars` | 递减条状倒数按步依次减少一条。 | 最后一条消失。 |
| `text` | 每步显示对应的文字标签（默认从 `steps` 倒数到 1）。 | 最后一个标签消失。 |

设置 `direction="right_to_left"` 可让灯从右往左熄灭。用 `spacing` 调整灯距，用 `slide` 控制灯淡出时的偏移。图标扫色可选圆形、星形或花瓣，也可连续推进或逐步切换。

一排扫色图标默认在相邻描边之间留出至少八分之一图标尺寸的间隙，图标画布内已有的留白也计入。可用 `spacing` 按脚本像素指定画布之间的距离。`spacing: 0` 表示画布边缘相接。

```python
stars = {"type": "wipe", "shape": "star", "progress": "stepped",
         "direction": "right_to_left", "steps": 3, "step_duration_hint": 1 / 3}
lead = replace(lead, cues={"lamps": stars})
```

## 计时、BPM 与提示放置方式

五种预设都用 `steps` 指定步数（默认 3），用 `step_duration_hint` 指定期望的单步秒数（默认 1）。没有 BPM 时，每步恰好持续这么久。有 BPM 时，从 `(60 / BPM) × 2ⁿ`（n 为任意整数）中取最接近期望值的时长，距离相同取较短者。例如 120 BPM 下，期望 0.3 秒会得到 0.25 秒，也就是半拍。

倒数在第一个演唱音符开始时结束。歌词行提前入场时，导唱符随行出现，保持初始状态直到倒数开始。从本轨上一句唱完或歌曲开头算起，若放不下完整倒数，排版器会跳过整组导唱符及其占位。

## 提示标记语法

```text
{kara:v1 cue id=pickup preset=lamps placement=inline}{\k50}星|ほし
```

ASS 标记中的预设名要与 `Track.cues` 的键一致。「◆」等记号也可以直接放进歌词，分配自己的计时标签，并选用包含该符号的字体。

## 下一步

- [导入带时间轴的歌词](documents.md)
- [为高亮添加自定义动画](../tutorials/lyric-highlights.md)

信号灯可以使用已注册的矢量图形。在单位正方形内绘制图形，通过 `scene.register_path("sun", path)` 注册，再在信号灯预设里设置 `"shape": "custom", "path": "sun"`。灯的尺寸控制图形大小，描边和发光沿用内置信号灯的画布单位。
