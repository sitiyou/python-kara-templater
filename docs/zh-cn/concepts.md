# 核心概念

从计时歌词中的一个音节出发，看看它如何变成视频上的像素。同一个场景可以用于浏览器预览和独立 Hook。

## Document → Track → Scene

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#FFE09A")))
scene = Scene(width=song.width, height=song.height).add(lead)
```

文档保存脚本分辨率和计时歌词。轨道选择声部、安排每行的位置，再决定颜色和动作。把各轨加入同一场景，编译器才能协调换行。在轨道后添加标题或装饰，它们就会绘制在歌词上方。

## 时间单位

| 输入 | 单位 | 示例 |
| --- | --- | --- |
| ASS 音节标签 | 厘秒 | `{\k50}` 持续半秒 |
| 歌词片段、绘制区间、预读与留屏 | 秒 | `LyricSegment(2, 2.5)` |
| CLI 淡入淡出参数 | 毫秒 | `--fade-in-ms 250` |

## 演唱时间与显示时间

唱当前行时，歌手已经可以预读下一行。`Track.preview` 决定提前显示的时间，`tail` 控制唱完后的留屏。连续换行时可用时间变短，使用实际排出的显示区间安排装饰。

```python
print(scene.layout()["tracks"][0]["lines"][0]["display"])
```

## 坐标与字体

原点在左上，横坐标向右、纵坐标向下，距离以脚本像素计算。组的变换作用于全部子项，轨道区域则决定歌词可以排在哪里。装饰需要贴着歌词时，先用实际字体、描边和注音做布局。

## 下一步

- [导入带时间轴的歌词](guides/documents.md)
- [布置声部轨道](guides/tracks.md)
- [预览与导出](output/README.md)
