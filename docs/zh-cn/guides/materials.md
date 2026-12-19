# 颜色与材质

用 RGB 颜色、渐变、描边、辉光和自定义 WGSL 着色器修饰歌词与图形。在这个指南里学习如何使用材质逐像素控制颜色与不透明度。

<!-- live-example id="dry-ink" -->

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

## 给笔画加上枯墨纹理

`scene.dry_ink()` 在填充里留下断续的细痕和不规则缺口。假设 `song` 是带时间轴的歌词文档，下面用粗明朝体搭配粉白渐变。用 `clock="display"` 让纹理从歌词出现时就贴在字上。扫色经过时，缺口位置保持不变。

```python
from kara_templater import Color, Gradient, LyricEffect, LyricSpan, Scene, Track, WipeHighlight

scene = Scene(width=1280, height=720)
ink = scene.dry_ink(scale=1.2, strength=0.9, seed=3)
pink, ivory = Color.hex("#ffc4d4"), Color.hex("#fff3ed")
scene.add(Track(
    song, font="Noto Serif CJK JP", bold=True, size=110, border=0, blur=0.85,
    color=Color.hex("#928aa2"), highlight=WipeHighlight(color=pink, feather=5),
    after_gradient=Gradient(((0, pink), (1, ivory))),
    effects=(LyricEffect(LyricSpan(), material=ink, clock="display", target="body"),),
))
```

调大 `scale` 会放大纹理。用 `strength` 控制缺口的透明程度，0 保留原样，1 最明显。换一个整数 `seed` 可以改变缺口分布。小号注音容易断笔，示例用 `target="body"` 只给正文加纹理。独立文字和路径也可以用 `materials=(ink,)`。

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

## 用渐变模糊逐渐对焦

在同一个字内，让上方笔画先清晰，下方笔画继续模糊。播放到 0.75 秒时，分界线经过文字中心。

```python
from kara_templater import Brush, Scene, TextDraw, VariableBlur, Vec2

focus = VariableBlur(((0, -70), (1.5, 70)), max_blur=10, feather=44)
scene = Scene(width=640, height=240, end=2).add(
    TextDraw("揺らめく旋律", 0, 2, Vec2(320, 120), size=86,
             font="Noto Serif CJK JP", brush=Brush(variable_blur=focus))
)
```

`VariableBlur` 的每个关键帧写作 `(相对秒数, 分界位置)`。位置在绘制对象的局部坐标中以像素计，关键帧间线性插值，首尾保持。默认沿纵向移动。正的 `feather` 表示分界下方更模糊，负值反向，绝对值控制过渡区宽度。用 `axis="horizontal"` 沿横向移动，或用 `axis="radial"` 从 `center` 向外展开。`axis="uniform"` 下第二项直接指定模糊半径，取 0 到 `max_blur`。

`TextDraw` 和 `PathDraw` 通过 `Brush` 设置。`Track(variable_blur=focus)` 作用于正文和注音，每个字形使用自己的局部坐标和绘制时钟。要让分界穿过整行，可用单个 `TextDraw`。参见[组合字幕动效](objects.md#组合字幕动效)及[组件预览](../examples/component-coverage.md)中的 `variable-blur`。

基础遮罩包含固定的 `blur`。四档额外模糊的半径分别为 `max_blur` 的 1/8、1/4、1/2 和全值。播放时每个像素在相邻两档之间插值。较大的半径使用降采样遮罩。

使用 `axis="uniform"` 时，编译器只存储关键帧半径范围内及插值所需的档位。例如 `max_blur=8` 时，固定半径 4 只需要一档，固定半径 7 则需要半径 4 和 8 两档。空间焦点分界在同一帧内可能用到全部五档。额外遮罩会占用纹理空间。

同一轨道上的渐变模糊可搭配扫色亮带、点彩消散或轮廓高亮。着色器先采样模糊后的遮罩，再剥离笔画或沿轮廓着色。描边随对象缩放。同一绘制对象不能同时使用挤出、分带着色或自定义覆盖率。普通 `ShaderPaint` 可以读取模糊后的覆盖率。

## 下一步

- [图形、裁剪与遮罩](geometry.md)
- [特效配方](../tutorials/effect-recipes.md)
