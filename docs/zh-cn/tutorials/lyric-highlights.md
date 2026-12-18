# 为高亮添加自定义动画

先建立唱后颜色，再叠加移动光带、脉冲和注音。在长音上分别观察每一层，最后组合。

点击「编辑 Python」，在 2.35 秒拖动扫描线宽度。左侧显示你的修改，右侧用同一个时钟播放点彩版本。

<!-- live-example id="lesson-scanline" compare="highlight-dust" -->

## 将动画绑定到走字前沿

```python
from kara_templater import Document, LyricSegment, LyricSource, LyricUnit

line = LyricSource("lead-1", 1, 3, "星の声", (
    LyricUnit(0, 1, (LyricSegment(1, 1.5, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(1.5, 1.7),)),
    LyricUnit(2, 3, (LyricSegment(1.7, 3, "こえ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)
```

```python
from kara_templater import Color, Scanline, Scene, Track, TransitionPreset, WipeHighlight, em

sung_color = "#68d8ff"
reading_color = "#ffe09a"
band_width = 0.12
band_softness = 0.05
highlight = WipeHighlight(color=Color.hex(sung_color), ruby_color=Color.hex(reading_color),
                          pulse="utopia",
                          scanline=Scanline(width=em(band_width), softness=em(band_softness)))
lead = Track(source=song, font="Noto Sans CJK JP", highlight=highlight,
             transitions=TransitionPreset(enter="fade", exit="fade"))
scene = Scene(width=song.width, height=song.height).add(lead)
scene.export("build/highlight.hook")
```

## 抵达时间是如何计算的

先停在 1.5 秒，再停在「声」的长音中间。脉冲标记起音，光带指示进度，金色读音与青色正文容易区分。额外的节奏标记可以读取排版后的音节位置和时间。

```python
row = scene.layout(include_syllables=True).tracks[0].lines[0]
for syllable in row.syllables:
    print(syllable.bounds.center, syllable.timing)
```

## 在同一句上把扫描线换成前沿点彩

沿用上面的「星の声」、配色与起音脉冲，只把光带换成正文扬粉。停在 2.35 秒，对比「声」的笔画前沿，确认「こえ」只换色、不扬粉。两种粒子的触发时机见[粒子指南](../guides/particles.md)。

```python
from dataclasses import replace
from kara_templater import StippleWake

dust = replace(highlight, scanline=None, wake=StippleWake(seed=7, include_ruby=False))
alternate = Scene(width=song.width, height=song.height).add(replace(lead, highlight=dust))
alternate.export("build/wake.hook")
```

## 为斜体歌词倾斜走字前沿

`angle=0` 是竖直边界，`angle=12` 让前沿倾斜。用斜体字的笔画对照角度。`reverse=True` 改变方向，`feather` 调整羽化。

## 与整行动画及自定义动画组合

入场时要保证歌词可读。整行的短淡入可以安排在第一次脉冲之前结束。长音要分别调节脉冲和带宽，检查字形在扫色中段是否依然清晰。

## 在两段演唱之间安排字形转场

字形转场在换行区间绘制配对轮廓。把它安排在前后两行的演唱区间之间，保留轨道原有时钟。[快速字形转场](../guides/effects.md) 给出了两端定格的写法，并说明整曲示例如何分别配对正文与注音。

## 下一步

- [内置卡拉 OK 特效](../guides/karaoke-effects.md)
- [编排注音与倒数提示](../guides/text-and-cues.md)
