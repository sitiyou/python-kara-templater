# 图形、裁剪与遮罩

为文字、标记和转场建立闭合轮廓。把形状放在局部坐标中，可以在多个位置复用。

<!-- live-example id="morph-path" -->

## 绘制图形与文字转路径

```python
from kara_templater import Brush, Color, Extrusion, PathDraw, Scene, PathMorph, Vec2, VectorPath

a = VectorPath.circle(54)
b = VectorPath.star(5, 64, 30)
center = Vec2(160, 120)
scene = Scene(width=320, height=240, end=2)
scene.add(PathDraw(a, 0, 0.8, position=center),
          PathMorph(a, b, 0.8, 1.2, position=center),
          PathDraw(b, 1.2, 2, position=center))
```

矩形、星形、圆形和多边形都可以直接生成 `VectorPath`。手绘路径可用 `Contour` 编排直线或三次贝塞尔曲线。`VectorPath.from_text("星", "Noto Sans CJK JP", size=72)` 用指定字体提取轮廓，应先确认该字体覆盖全部文字。

## 立体挤出文字与图形

```python
side = Extrusion(offset=Vec2(4, 6), color=Color.hex("#784531"),
                 back_color=Color.hex("#382b34"))
letter = VectorPath.from_text("声", "Noto Sans CJK JP", size=56)
scene.add(PathDraw(letter, 0, 2, position=Vec2(60, 65), brush=Brush(extrusion=side)))
```

偏移用局部像素表示，从字面指向背面。除了外边缘，也要检查字腔里的侧面。[竖排标题示例](../../../examples/vertical_and_extrusion.py)

## 裁剪与遮罩

需要固定切口时，在材质中按 `ctx.screen` 或 `ctx.local` 控制不透明度。屏幕坐标的切口会留在原位；局部坐标的切口则随文字移动。参见[特效配方](../tutorials/effect-recipes.md)中的狭缝显现。

## 路径拖尾、书写与变形

要让运动跟随绘制对象的入场时间，可用
`Motion.from_relative_keyframes(draw_start, *frames)`。每个 `Keyframe.time`
是相对 `draw_start` 的秒数；姿态与缓动保持原样。

形变时，起始和目标子路径应按对应顺序声明，并检查绕向与起始锚点。编译器对齐曲线段数，GPU 在对应点之间插值。需要保留首尾画面时，在形变区间外绘制端点。文字逐字配对能控制每个字的落点。

整条轨道的同行换句可以[设置变形时长](effects.md)自动完成。手动指定一对歌词时，先把轨道加入场景，再用 `scene.morph_lines("verse-1", "verse-3")` 指定前后两句的 ID。同一句在多条轨道上显示时，用 `LineRef("harmony", "verse-3")` 指定其中一个实例。两句的显示区间之间要留有空档。正文和注音会在各自的排版位置上变形，填色、渐变、描边、阴影和辉光随字形从上一句的已唱样式过渡到下一句的待唱样式。

默认按阅读顺序配对。字数增加时，一个旧字可以分成多个新字。字数减少时，多个旧字会汇入同一个新字。正文和注音分别配对。

给 `scene.morph_lines()` 加上 `style="stipple"`，上一句就会散成粒子，
再聚成下一句。用 `accent` 设置部分飞行粒子的强调色。
用 `particle_shape` 接收闭合的 `VectorPath`，可以替换单颗粒子的轮廓。

## 配对相同字形

按字形配对可以让同一个字移到新位置。例如从「星の声」换到「夜空に光る星」时，「星」会从句首移到句尾。先加入轨道，再传入前后两句的源行 ID。

```python
scene.morph_lines("verse-1", "verse-3", matching="shape")
```

配对时会消除轮廓的位置和等比缩放差异。换字体或使用异体字形时，同一个字符可能呈现不同轮廓。重复的轮廓按阅读顺序一对一配对，正文和注音分别处理。未配对的字在原位淡入或淡出。自动换句可用 `TransitionPreset(morph=0.35, morph_matching="shape")`。

要让未配对的字也按阅读顺序形变，给 `scene.morph_lines()` 加上
`transform_mismatches=True`，或给预设加上 `morph_transform_mismatches=True`。
两句的未配对字数不同时，这些字会分裂或合并。只有一句剩下未配对字形时，这些字在原位淡入或淡出。

## 下一步

- [场景对象与分组](objects.md)
- [颜色与材质](materials.md)
- [快速上手](../getting-started.md)
