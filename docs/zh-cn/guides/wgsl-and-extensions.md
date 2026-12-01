# WGSL 着色器与自定义扩展

## 用 WGSL 给绘制项着色

在场景中注册 `ShaderPaint`，用 `MaterialClip` 绑定到 `TextDraw` 或
`PathDraw`。WGSL 额外参数按位置传入，类型可为 `f32`、`vec2<f32>`
或 `vec3<f32>`。引擎提供 `KaraPaintContext`，其中包含局部坐标、屏幕
坐标、覆盖率、材质片段已运行的秒数以及归一化进度。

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

## 移动或定位绘制项

用 `scene.register_motion()` 注册 [`ShaderMotion`](../../reference/motion.md#shadermotion)，
再用 `Motion.shader()` 绑定。WGSL 入口接收归一化进度和标量参数，
返回以脚本像素为单位的二维偏移。若曲线定义在 Python 中，可用
`sample_keyframes(fn, start, end)` 生成声明式动画。

可用 `scene.layout()` 基于实测的歌词排版摆放装饰。[WGSL 示例](../../../examples/wgsl_material.py)
使用每行的 `position` 和 `display` 区间，确定矢量装饰的位置和显示时段。

## 在 WebAssembly 中编译同一场景

调用 `scene.export_portable()` 获得可序列化为 JSON 的场景及有序的
`FontSource` 列表。将场景连同每个字体的字节和字面索引传给 WebAssembly
宿主。可通过 [`wasm_assets_dir()`](../../reference/scenes.md#wasm_assets_dir)
定位产物，或[从仓库构建](../contributing/setup.md#构建-webassembly-产物)。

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
