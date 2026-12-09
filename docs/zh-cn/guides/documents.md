# 导入带时间轴的歌词

从计时 ASS 导入歌词，或直接在 Python 中描述乐句。两种输入共用轨道布局和渲染流程。

## 载入或创建 Document

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#FFE09A")))
scene = Scene(width=song.width, height=song.height).add(lead)
scene.export("build/lyrics.hook")
```

`Document.load` 从文件读取，`Document.parse` 接受 ASS 字符串。可以从 `song.events` 查看原始样式名、演员、特效字段与起止时间。场景沿用文档宽高即可按脚本像素定位。

## 卡拉 OK 计时标签

ASS 的 `\k` 以厘秒为单位，从前一个边界累加。空单元只推进时钟。下面这行先休止 0.30 秒，「星」唱 0.50 秒，末尾的「声」持续 1.30 秒。

```text
{\k30}{\k50}星|ほし{\k20}の{\k130}声|こえ
```

## 注音与分段计时写法

```text
{\k40}影|か{\k20}{\k40}#|げ
```

续接符把第二段注音接在同一个「影」上。先听清「か」与「げ」之间的休止，再对照正文和注音的扫色。[注音与提示](text-and-cues.md)

## 在内存中编写歌词

```python
from kara_templater import Document, LyricSegment, LyricSource, LyricUnit

line = LyricSource("lead-1", 1, 3, "星の声", (
    LyricUnit(0, 1, (LyricSegment(1, 1.5, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(1.5, 1.7),)),
    LyricUnit(2, 3, (LyricSegment(1.7, 3, "こえ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)
```

`LyricUnit(start, end, ...)` 在正文中按 Unicode 码点取左闭右开的区间。片段起止使用歌曲绝对秒数，可以保留比 ASS 厘秒更细的时间，也可以给同一个字分配多段读音。将文档或歌词行序列传给 `Track(source=...)`。

排版和倒数使用打轴来源的章节标签。录音需要另设章节边界时，可用 `song.with_chapter_starts({"line-1": "verse", "line-20": "chorus"})`。每章从指定唱句开始，按来源顺序持续到下一处指定唱句。副本保留原词、音符时序和注音。

用 `Document.from_lyrics(..., channel_colors={...})` 附上以颜色通道 ID 为键的调色表。模板从 `song.channel_colors` 读取颜色，再通过 `ChannelStyle` 等接口显式应用。调色表是模板可读的元数据，单独提供它不会改变渲染颜色。

### 休止、续接与字符范围

`\k`、`\K`、`\kf`、`\ko` 均用厘秒提供时长。空的计时块用于休止，续接符 `#` 延展上一个正文单元。若使用结构化 `LyricUnit`，设 `repeat=True` 可以在各片段开始时从头扫过正文字形。

选区按解码后的正文计数。带两个假名读音的一个汉字只占一个正文码点。空格本身没有墨迹，仍有前进宽度。遇到组合记号或多字符字形簇时，在排版后检查边界，再做逐字装饰。

## 下一步

- [布置声部轨道](tracks.md)
- [编排注音与倒数提示](text-and-cues.md)
