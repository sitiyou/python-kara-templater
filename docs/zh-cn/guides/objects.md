# 场景对象与分组

标题、词组底框和装饰都可以独立绘制，并指定各自的显示区间。计时歌词单独放在轨道中，方便调整装饰。

<!-- live-example id="azure-sweep" -->

## 创建对象并加入场景

```python
from kara_templater import Brush, Color, Group, PathDraw, Scene, TextDraw, Vec2, VectorPath

plate = PathDraw(VectorPath.rectangle(220, 64), 0, 3,
                 brush=Brush(color=Color.hex("#362a42")))
label = TextDraw("星の声", 0, 3, size=38, font="Noto Sans CJK JP")
badge = Group(draws=(plate, label), position=Vec2(320, 180))
scene = Scene(width=640, height=360, end=3).add(badge)
```

底板居中放在组的原点，第二个添加的文字绘制在底板上。两者共享三秒显示区间。更长的标题需要加宽底板；底板跟随某个计时词时，先测量歌词。

## 分组层级与变换支点

子项使用组内坐标。移动组即可放置整个标牌。需要偏心旋转时，把子项偏离组原点，再旋转父组。子项的缩放、旋转与不透明度会和父组叠加。用 `Group.motion` 可以让整个标牌绕共同原点运动。缩放组时，子项之间的距离也会按比例变化。关键帧时间使用场景秒数。

## 在另一个位置复用分组

```python
from dataclasses import replace
from kara_templater import Keyframe, Motion

pulse = Motion((Keyframe(0), Keyframe(1, scale_x=1.2, scale_y=1.2), Keyframe(2)))
echo = replace(badge, position=Vec2(320, 250), opacity=0.4, motion=pulse)
scene.add(echo)
```

两处排版复用同一组不可变绘图定义。可以给分组副本设置独立显示区间，也可以为其中的绘图添加漂移动作。需要同时显示对白时，可在带有独立对白字幕的视频上叠加 Hook。

## 用音节计时驱动晴蓝走字

「晴蓝走字」把两层字形叠在同一行。底层虚影先出现，正文由左向右逐字回正，细笔画稍后变清晰。开唱后底层完全透明，`WipeHighlight` 和 `Scanline` 按音节计时扫过正文。尾音结束后，句首先向左上方移出，字迹逐渐散成柔光。

安装 Noto Serif CJK JP，从画廊下载 `azure_sweep.py`，在脚本目录运行下面的命令。第一条渲染示例，第二条使用带 `\k` 计时的 ASS 歌词。

```sh
python azure_sweep.py
python -m kara_templater lyrics.ass build/lyrics.hook --effect azure_sweep.py
```

在 0.5 秒查看入场，2.32 秒查看长音「響」的中段，3.96 秒查看退场。模板用 `lead` 和 `tail` 设置入退场的最长秒数，默认分别为 0.94 和 0.76。`PhaseMotion` 控制位移和倾斜，材质按每句实际可用的时间控制显影。两句紧接时，交接处没有空隙就跳过过渡。

## 组合字幕动效

字幕动效实验室的六个案例里，只有「笔画显影」使用专门的预设 `InkDevelop` 控制笔芯、笔尖和细连笔的出现顺序。渐进对焦移动可变模糊的边界，字形回正用 `ClusterMotion` 和 `Stagger` 错开字形簇的关键帧，色彩显影用 `MaterialClip` 逐渐减弱染色。

下面的柔光只改变模糊副本的透明度。退场时，`erase` 控制柔边擦除，`move` 控制整行左移。试着从 `compose` 中单独移除其中一项，观察另一项的效果。

```python
from kara_templater import (
    BackingLayer, Brush, Color, Keyframe, LinearField, Motion,
    OpacityMask, Scene, Vec2, compose,
)

scene = Scene(width=800, height=240, end=3)
glow = BackingLayer(
    Brush(Color.hex("#48a4ff"), blur=11),
    Motion((Keyframe(0, opacity=0), Keyframe(0.4, opacity=0.7), Keyframe(1.2, opacity=0))),
)
erase = OpacityMask(LinearField(), start=2.4, duration=0.6, feather=45)
move = Motion((Keyframe(2.4), Keyframe(3, x=-30)))
line = compose(glow, erase, move)
scene.add(*line.draws(
    scene, "夜空に響く声", "Noto Serif CJK JP", 82, 0, 3,
    Vec2(160, 150), brush=Brush(Color.hex("#162457")),
))
scene.export("build/caption.hook")
```

遮罩的 `start` 从本行开始计时，`Motion` 的关键帧使用场景时间。每个绘图对象只有一个可变模糊场。叠加渐进对焦时，用 `InkDevelop(blur=(0, 0))` 关闭预设自带的模糊。

## 下一步

- [图形、裁剪与遮罩](geometry.md)
- [动画与时间控制](animation.md)
- [布置声部轨道](tracks.md)
