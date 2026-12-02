# 粒子、副本与残影

装饰既可以按演唱起音触发，也可以作为独立绘图使用自己的时钟。固定随机种子后，来回拖动仍可以对照同一条运动轨迹。

## 沿歌词发射粒子

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight
song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#68d8ff")),
             particles={"kind": "twinkle", "size": 0.4, "seed": 4, "maxParticles": 512})
scene = Scene(width=song.width, height=song.height).add(lead)
```

将 `kind` 设为 `ripple` 可看光环，`petal` 为花瓣，`snow` 为雪花。默认大小是字形 em 的 0.4 倍。可选参数 `rate` 按演唱秒数指定发射密度。先听默认的起音触发，再比较短音和长音上的密度。

## 绘制独立粒子

```python
from kara_templater import Keyframe, Motion, PathDraw, Vec2, VectorPath
scene.add(PathDraw(VectorPath.star(4, 8, 3), 0, 0.6, position=Vec2(160, 90),
                   motion=Motion((Keyframe(0), Keyframe(0.6, y=-24, opacity=0)))))
```

这颗星显示 0.6 秒。需要它从某个词飞出时，把位置和出生时间设为该词的实际排版与计时。底下的词消失或换色后，星星仍按自己的轨迹运动。

## 为歌词添加起音残影

在起音处叠加一份短时 `TextDraw`，设置偏移与渐隐即可得到残影。希望原字保持清晰时，把残影绘制在正文后方。复制动态文字时，副本的动作时钟也要相应推迟。停在同一时刻检查静态层与运动层。

```sh
python -m examples.component_previews sweep-particles build/stars.hook
```

## 跟随对象与历史残影

制作延迟残影时，让副本沿同一条曲线运行，取比主图形稍早的位置。需要固定间距时，将两个图形放入同一移动组。经过弯道时，前者沿轨迹依次转弯，后者与主图形保持固定位移。下面的跟随和拖尾示例共用一条三次曲线。

```sh
python -m examples.component_previews follow-object build/follower.hook
python -m examples.component_previews trail-path build/trail.hook
python -m examples.component_previews lyric-echo build/echo.hook
```

## 下一步

- [场景对象与分组](objects.md)
- [动效对比研究](../tutorials/lyric-studies.md)
