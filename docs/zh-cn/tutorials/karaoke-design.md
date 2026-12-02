# 设计整曲歌词布局

先用一个短乐句把主唱、注音、独立和声和一秒倒数放在一起，确认排版后再换成整曲歌词。

## 从主唱轨道开始

```python
from kara_templater import Document, LyricSegment, LyricSource, LyricUnit

line = LyricSource("lead-1", 1, 3, "星の声", (
    LyricUnit(0, 1, (LyricSegment(1, 1.5, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(1.5, 1.7),)),
    LyricUnit(2, 3, (LyricSegment(1.7, 3, "こえ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)
```

## 添加注音读音

```python
from dataclasses import replace
from kara_templater import Color, LyricCue, Rect, Scene, Track, TransitionPreset, WipeHighlight
lead_line = replace(line, cues=(LyricCue("pickup", "lamps", placement="inline"),))
lead = Track(source=(lead_line,), font="Noto Sans CJK JP", size=52, ruby_size=22, rows=1,
             region=Rect(32, 160, 576, 180),
             highlight=WipeHighlight(color=Color.hex("#ffe09a"), reading_units=True),
             transitions=TransitionPreset(enter="fade", exit="fade"),
             cues={"lamps": {"type": "signal", "duration": 1.0, "lead": 1.0}})
```

## 将和声独立到另一条轨道

```python
answer = LyricSource("answer", 1.7, 3, "こえ", (
    LyricUnit(0, 2, (LyricSegment(1.7, 3),)),
))
harmony = Track(source=(answer,), font="Noto Sans CJK JP", anchor="top", rows=1,
                region=Rect(32, 32, 576, 100), size=32,
                highlight=WipeHighlight(color=Color.hex("#cbacff")))
scene = Scene(width=song.width, height=song.height).add(lead, harmony)
print(scene.layout()["conflicts"])
scene.export("build/song-layout.hook")
```

## 添加节拍倒数提示

主唱从 1.0 秒开始，提示从零秒起，在首个音节起唱时结束。整曲 ASS 中只需在需要提示的歌词行放入标记，模板里沿用同名预设。[提示标记语法](../guides/text-and-cues.md)

## 组装整曲脚本

ASS 包含两个声部时，两轨共用同一 `Document`，再用 `SourceFilter` 根据样式或演员分开。[轨道指南](../guides/tracks.md) 介绍筛选方法，[双轨模板](../../../examples/bilingual_tracks.py) 可以用来在同一输入上对比排版区域。

## 微调位置与可读性检查

在亮、暗画面上分别检查一个短音和一个长音。连唱时要看清上一行的末字，下一行也应在起唱前就位。最后听一遍倒数末拍与首个音节是否接上。

## 下一步

- [选择与注册字体](../guides/fonts.md)
- [布置声部轨道](../guides/tracks.md)
- [特效配方](effect-recipes.md)
