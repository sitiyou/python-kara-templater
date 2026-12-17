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

## 左下角的拼图双语字幕

安装 [Pinyon Script](https://fonts.google.com/specimen/Pinyon+Script)、Noto Serif CJK JP 和 Noto Sans CJK JP。从仓库根目录运行下例，将 800 × 240 的字幕组贴在 1080p 画面左下角。使用画廊下载的独立脚本时，改从 `puzzle_caption` 模块导入同名函数。

```python
from examples.component_previews import puzzle_caption
from kara_templater import Vec2

scene = puzzle_caption(
    ((0, 3, "Stars", "Stars above the sea", "海の上の星"),),
    canvas=(1920, 1080), origin=Vec2(0, 840),
)
scene.export("build/stars.hook")
```

每句依次填入开始秒、结束秒、花体标题、正文和译文。按时间排序，区间不能重叠。译文可填空字符串。标题适合短词，长行会等比缩小。各句之间的空档仍显示拼图和分段柱。相邻句交接时，下一句的虚影提前出现。标题的粗笔画从中间显色，笔尖和边缘先后变清晰，最后补齐细连笔。正文逐字回正并收拢，译文由上向下变清晰。

分段柱默认按程序节奏跳动，`meter_speed=0` 可隐藏。传入 `meter_levels` 可用实测高度替代程序节奏。每帧从左到右填 8 个整数（1 至 18），样本均匀分布在整段显示时间内。

用 `haze_color` 单独指定入场柔光的颜色，传入不透明的 RGB 色。文字对焦时，笔画由浅色逐渐恢复到设定的字色，译文下缘在过渡期间更亮。

用 `origin` 和 `scale` 移动和缩放整组。用 `fonts` 依次指定三行字体，`ink` 和 `accent` 调整深浅两色，`emblem` 接受以原点为中心的矢量路径。`transition` 是入场秒数，短句会压缩入退场时间。

## 下一步

- [图形、裁剪与遮罩](geometry.md)
- [动画与时间控制](animation.md)
- [布置声部轨道](tracks.md)
