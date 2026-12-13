# 颜色与材质

用 RGB 颜色、渐变、描边、辉光和自定义 WGSL 着色器修饰歌词与图形。在这个指南里学习如何使用材质逐像素控制颜色与不透明度。

## 颜色与视觉属性

在 `Track.color` 设置唱前填充，在高亮对象上设置唱后填充。小字号注音的字腔容易被填满，可单独调节描边。独立文本和路径使用 `Brush`，不透明度范围是 0 到 1。

## 歌词与对象的渐变

```python
from kara_templater import Color, DrawGradient, Glow, Gradient, SecondaryOutline

blue, pink = Color.hex("#68d8ff"), Color.hex("#ed92ba")
ramp = Gradient(((0.18, blue), (0.63, pink)), target="fill")
pixels = DrawGradient(fill=((0, blue), (48, pink)), space="local")
```

歌词渐变按跨度的比例定位。本例前 18% 保持蓝色，在 63% 处达到粉色。用 `Track.gradient` 设置唱前渐变，`after_gradient` 设置唱后渐变。独立绘图的渐变用脚本像素定位，选择局部空间可让渐变随文字一起移动。

渐变色标的 Alpha 与填充或描边的不透明度相乘。用透明色标可以让相应通道沿渐变逐渐隐去。

## 歌词高亮扫描与辉光

```python
rim = SecondaryOutline(width=2, color=blue)
waiting = Glow(color=blue, border=3, blur=6)
sung = Glow(color=pink, border=3, blur=6)
```

将它们分别传给轨道的 `secondary_outline`、`glow` 和 `after_glow`。唱前唱后辉光采用相同的正模糊半径和边宽时，光晕颜色可以在走字前沿连续过渡。检查文字填充的同时，也要看字面外侧的光晕。

## 让金光从一点散开

白光先铺开，金色亮斑在笔画内流动，最后还原字色。假设 `song` 是带时间轴的歌词文档，用 `clock="display"` 在每行出现时启动动画，让正文、注音和光晕同步显现。

```python
from kara_templater import Color, Glow, LyricEffect, LyricSpan, Scene, Track, Vec2

scene = Scene(width=1280, height=720)
flare = scene.radial_flare(center=Vec2(640, 360), radius=400, duration=1.2)
ink = Color.hex("#4b210a")
scene.add(Track(
    song, rows=1, anchor="center", preview=1.2,
    color=ink, outline_color=ink, border=1,
    glow=Glow(Color.hex("#ffffff"), border=7, blur=5, opacity=1),
    effects=(LyricEffect(LyricSpan(), clock="display", material=flare),),
))
```

用画布像素指定光源位置 `center`，把 `radius` 设为光源到最远笔画的距离。超出半径后，显现延迟不再增加。默认从画布中心开始，半径为画布宽度的三分之一，持续 1.5 秒。用不透明的 `flash` 和 `color` 分别设置起始闪光和流动亮斑的颜色。

要在开唱前收光，把 `duration` 设在实际可用的预显时间内。制作标题或图形时，把 `materials=(flare,)` 传给 `TextDraw` 或 `PathDraw`。让多个绘制项同时开始，就能让同一束光穿过整组文字和图形。

## 编写 WGSL 材质

```python
from kara_templater import Color, MaterialClip, PaintInput, Scene, ShaderPaint, TextDraw, Vec2

scene = Scene(width=640, height=360, end=3)
scene.register_material(ShaderPaint("band", """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, tint: vec3<f32>) -> vec4<f32> {
    let k = 0.5 + 0.5 * sin(ctx.local.x * 0.08 - ctx.time * 6.0);
    return vec4<f32>(mix(ink.rgb, tint, k), ink.a);
}
"""))
scene.add(TextDraw("揺らめく旋律", 0, 3, font="Noto Sans CJK JP",
                   position=Vec2(320, 180), materials=(MaterialClip("band",
                   arguments=(PaintInput("tint", Color.hex("#68d8ff")),)),)))
```

## 使用 PaintInput 暴露可调参数

`ink.a` 表示材质的不透明度。渲染器会把着色器返回的 Alpha 与字形覆盖率和绘制项的动画不透明度相乘。`PaintInput` 命名可交给预览宿主调节的参数。读取 `scene.material_inputs()` 即可生成对应的颜色控件。画廊的色带用同样方式调节宽度、柔度和强度。[WGSL 与扩展](wgsl-and-extensions.md)

## 下一步

- [图形、裁剪与遮罩](geometry.md)
- [特效配方](../tutorials/effect-recipes.md)
