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
