# WGSL 着色器与自定义扩展

<!-- live-example id="shader-paint" -->

## 用 WGSL 给绘制项着色

在场景中注册 `ShaderPaint`，用 `MaterialClip` 绑定到 `TextDraw` 或
`PathDraw`。WGSL 额外参数按位置传入，类型可为 `f32`、`vec2<f32>`
或 `vec3<f32>`。引擎提供 `KaraPaintContext`，其中包含局部坐标、屏幕
坐标、覆盖率、材质片段已运行的秒数以及归一化进度。

给 `vec3<f32>` 颜色参数传入不透明的 `Color`。着色器需要使用不透明度时，
再单独传入一个 `f32` 参数。

`ctx.screen` 以左上角为原点，单位是画布像素，x 向右、y 向下。`ctx.local`
使用定位、缩放和动效应用前的绘制坐标。轨道正文字形以字形排版框左上角为原点，
`TextDraw` 以对齐锚点为原点，`PathDraw` 沿用路径定义时的坐标。实际可见范围
会随字体度量、路径边界、描边和模糊变化。

给轨道字形做纵向渐变时，用 `MaterialClip.arguments` 传入缩放前的字号 `em`。
颜色从字形排版框顶边向下渐变一个 em。

```wgsl
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, em: f32) -> vec4<f32> {
    return vec4<f32>(mix(ink.rgb, vec3<f32>(0.2, 0.4, 1.0), clamp(ctx.local.y / em, 0.0, 1.0)), ink.a);
}
```

```python
from kara_templater import Color, MaterialClip, PaintInput, Scene, ShaderPaint, TextDraw, Vec2

wgsl = """
fn shade(material: vec4<f32>, ctx: KaraPaintContext, tint: vec3<f32>) -> vec4<f32> {
    return vec4<f32>(mix(material.rgb, tint, ctx.progress), material.a);
}
"""

scene = Scene(width=1280, height=720)
scene.register_material(ShaderPaint(name="tint", wgsl=wgsl))
scene.add(
    TextDraw(
        text="WGSL",
        start=1.0,
        end=3.0,
        position=Vec2(640.0, 360.0),
        materials=(
            MaterialClip("tint", arguments=(PaintInput("tint", Color.hex("#38bdf8")),)),
        ),
    )
)
scene.export("build/wgsl-tint.hook")
```

材质默认从绘制项开始时持续到其结束。`MaterialClip.start` 和 `end`
使用相对于绘制项起点的秒数，也可用 `duration` 指定持续时间。
`PaintInput` 在 Hook 或资源元数据中声明带默认值的可调参数。宿主界面
可以用 `scene.material_inputs()` 收集这些默认值。

## 给原轨道中的词组加特效

用歌词行 ID 和原文选中词组，在场景中注册着色器。例如，只给 “water” 和它的注音加上随演唱渐变的颜色：

```python
from kara_templater import LyricEffect, LyricSpan, MaterialClip, Scene, ShaderPaint, Track

wash = LyricEffect(LyricSpan.text("verse-1", "water"), material=MaterialClip("wash"))
scene = Scene().add(Track(source=song, effects=(wash,)))
scene.register_material(ShaderPaint("wash", """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {
    let amount = 0.3 * sin(3.14159 * ctx.progress);
    return vec4<f32>(mix(ink.rgb, vec3<f32>(0.2, 0.8, 0.9), amount), ink.a);
}
"""))
```

同一行有多个匹配时，用 `occurrence=2` 选择第二处。找不到词组、截断排好的字形簇，或只选中共用注音的一部分时，编译器会报错。用 `target="body"` 只处理正文；用 `"ruby"` 给关联的注音单独配效果。原轨道继续负责排版和扫色。

默认的 `clock="syllable"` 从各个演唱单元的起音开始，注音沿用各自字形的时间。设为 `clock="span"` 时，整个选区共用从首个单元起音到末个单元收音的时钟。材质偏移和运动关键帧都以这个起点为零，以秒为单位。省略材质时长时，进度在收音达到 1，此后保持到字形离场；显式指定时长则在结束时恢复原轨道着色。

用 `MaterialClip("wash", wipe_mix=0)` 让材质随轨道扫色显现。设为 `0.4` 时，待唱侧先应用 40% 的材质强度，再沿已有的羽化过渡到完全应用。覆在字形上的半透明扫线以待唱底色绘制，因此使用待唱侧的材质强度。效果仍按自己的时钟起动。绘制项没有扫色时，材质按完全强度应用。

检查提前染色时，在视频编码前对照同一帧开启和关闭材质的结果，分开核对正文和注音。扫色权重为零的像素应完全保持待唱色。羽化区刚开始扫过的像素仍可能接近白色，单靠亮度阈值容易误报。

直线或带状切片可用 `FragmentClip`，法向量使用字形局部坐标。渲染器保留投影落在 `[minimum, maximum)` 内的像素，其余像素在计算字形覆盖率前跳过。任一端留空表示该侧不限。仅用几何裁剪时传 `mask=None`。也可叠加已注册的 `MaterialClip` 做自定义光影，或者用它定义完整切片。该材质须设 `target="all"`，从零开始并省略时长和 `wipe_mix`。碎片从效果起点接替所选字形，带上描边与阴影，运动与已有动画叠加。同一字形只接受一组碎片。

下面在局部坐标 `x = 16` 处切成两片，将结果传给 `Track.effects`。

```python
from kara_templater import FragmentClip, Keyframe, LyricFragment, Motion, Vec2

left = LyricFragment(
    mask=None,
    clip=FragmentClip(Vec2(1, 0), maximum=16),
    motion=Motion((Keyframe(0), Keyframe(0.4, x=-12, opacity=0))),
)
right = LyricFragment(
    mask=None,
    clip=FragmentClip(Vec2(1, 0), minimum=16),
    motion=Motion((Keyframe(0), Keyframe(0.4, x=12, opacity=0))),
)
shatter = LyricEffect(LyricSpan.text("verse-1", "water"), fragments=(left, right))
```

## 移动或定位绘制项

用 `scene.register_motion()` 注册 [`ShaderMotion`](../../reference/motion.md#shadermotion)，
再用 `Motion.shader()` 绑定。WGSL 入口接收归一化进度和标量参数，
返回以脚本像素为单位的二维偏移。若曲线定义在 Python 中，可用
`sample_keyframes(fn, start, end)` 生成声明式动画。

可用 `scene.layout()` 基于实测的歌词排版摆放装饰。[WGSL 示例](../../../examples/wgsl_material.py)
使用每行的 `origin` 和 `display` 区间，确定矢量装饰的位置和显示时段。

## 在 WebAssembly 中编译同一场景

调用 `scene.export_portable()` 获得可序列化为 JSON 的场景及有序的
`FontSource` 列表。将场景连同每个字体的字节和字面索引传给 WebAssembly
宿主。已安装的软件包内置 `kara_core.wasm` 和 `wrapper.mjs`，可通过
[`wasm_assets_dir()`](../../reference/scenes.md#wasm_assets_dir) 定位。

在 JavaScript 中载入模块，将收到的场景和字体传给绑定接口。
`data` 为 `Uint8Array` 或 `ArrayBuffer`。

```js
import {loadCore} from "./wrapper.mjs";

const core = await loadCore(await (await fetch("./kara_core.wasm")).arrayBuffer());

export function compileHook(scene, fonts) {
    const faces = [];
    try {
        for (const {data, index} of fonts) {
            faces.push(new core.FontFace(data, index));
        }
        return core.exportDraws(scene, faces);
    } finally {
        for (const face of faces) face.close();
    }
}
```

`exportDraws` 返回 Hook 字节。反复导出不同时间窗时，可创建
`new core.PreparedScene(scene, faces)`，对每个窗口调用
`compile({start, end})`，并在释放字体前关闭预处理场景。

## 在浏览器直接加载字体

按上文加载编译器后，先读取用户选择的 OpenType 文件，再按字体名编译场景。
字体集合中的每个字面都有独立的索引、家族名列表、样式、字重和 PostScript 名。

```js
const data = await file.arrayBuffer();
const [info] = core.registerFont(data);
const face = new core.FontFace(data, info.index);
try {
    console.log(info.families, face.missing("Hello"));
    console.log(face.shapedOutlines("Hello", 64));
} finally {
    face.close();
}
```

把已注册的名称填到轨道的 `font`，在同一实例上调用
`core.layoutScene(scene)` 和 `core.exportDraws(scene)`。需要补字时先注册
额外的字体文件，再按查找顺序调用 `core.setFallbacks(["第二字体"])`。
用 `core.clearFonts()` 释放字体库并清空补字列表。

若打包的字体子集改了名字，可以用下列调用将模板中的名称和字形样式绑定到已注册的 PostScript 名。每次调用都替换全部别名。用 `core.clearFonts()` 同时清除别名、字体和补字列表。

```js
core.setFontAliases([{
    family: "Example Sans", bold: false, italic: false,
    postScriptName: info.postScriptName,
}]);
```
