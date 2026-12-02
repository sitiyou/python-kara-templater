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
    "lamps": {"type": "signal", "duration": 1.0, "lead": 1.0},
})
```

标记按名称选择提示预设。这个例子在首个音节之前的一秒显示指示灯。行内提示排在正文旁，独立提示则可以放在另外的位置。用同一起唱时间对比灯、柱条和数字倒数。

### 选择倒数形式

在预设的 `type` 中选用下列值。灯的 `size`、文字的 `fontSize`、柱条的 `height` 都以脚本像素计。

| 工厂 | 起唱前的表现 | 提示结束时 |
| --- | --- | --- |
| `wipe` | 单个图标从唱前色扫到唱后色，可连续或分步。默认圆形，从左向右扫色。 | 图标消失。 |
| `volume` | 递减音量柱整体闪烁脉冲（默认 `flashes=3`），随后从左到右依次填满高亮色（默认 `count=4`）。 | 全部音量柱消失。 |
| `signal` | 一排图标依次熄灭。与 `wipe` 共用同一组图标选项。 | 最后一盏灯消失。 |
| `bars` | 递减条状倒数按步依次减少一条。 | 最后一条消失。 |
| `text` | 每步显示对应的文字标签（默认 `("3", "2", "1")`）。 | 最后一个标签消失。 |

指示灯逐个熄灭。`direction="left_to_right"` 可颠倒默认方向，`spacing` 控制灯距，`slide` 决定熄灭时的偏移。图标扫色可选圆形、星形或花瓣，也可连续推进或逐步切换。

```python
stars = {"type": "wipe", "shape": "star", "progress": "stepped",
         "direction": "right_to_left", "count": 3, "lead": 1, "duration": 1}
lead = replace(lead, cues={"lamps": stars})
```

## 计时、BPM 与提示放置方式

已量好起唱前的时长时，显式指定提前量和持续秒数。需要按节拍推算默认倒数时设置 `Track.bpm`。分别停在最后一盏灯和第一拍，检查两者是否接上。

## 提示标记语法

```text
{kara:v1 cue id=pickup preset=lamps placement=inline}{\k50}星|ほし
```

ASS 标记中的预设名要与 `Track.cues` 的键一致。「◆」等记号也可以直接放进歌词，分配自己的计时标签，并选用包含该符号的字体。

## 下一步

- [导入带时间轴的歌词](documents.md)
- [为高亮添加自定义动画](../tutorials/lyric-highlights.md)
