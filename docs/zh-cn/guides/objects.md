# 场景对象与分组

标题、词组底框和装饰都可以独立绘制，并指定各自的显示区间。计时歌词单独放在轨道中，方便调整装饰。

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

子项使用组内坐标。移动组即可放置整个标牌。需要偏心旋转时，把子项偏离组原点，再旋转父组。子项的缩放、旋转与透明度会和父组叠加。

## 复制对象与查询世界状态

```python
from dataclasses import replace
echo = replace(badge, position=Vec2(320, 250), opacity=0.4)
scene.add(echo)
```

两处排版复用同一组不可变绘图定义。副本可以使用独立动作或显示窗口，形成漂移的残影。需要同时显示对白时，可在带有独立对白字幕的视频上叠加 Hook。

## 下一步

- [图形、裁剪与遮罩](geometry.md)
- [动画与时间控制](animation.md)
- [布置声部轨道](tracks.md)
