# WGSL shaders and custom extensions

## Shade a draw with WGSL

Register a `ShaderPaint` on the scene and bind it to a `TextDraw` or `PathDraw`
with a `MaterialClip`. Extra WGSL arguments are positional and accept
`f32`, `vec2<f32>`, or `vec3<f32>`. The engine supplies `KaraPaintContext`,
including local and screen coordinates, coverage, elapsed clip time in seconds,
and normalized progress.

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

A material starts at the draw's start by default and runs until its end. Use
draw-relative seconds for `MaterialClip.start` and `end`, or supply a
`duration`. `PaintInput` declares an adjustable parameter with a default
value in the Hook or resource metadata. Use `scene.material_inputs()` to
collect those defaults for a host UI.

## Animate or place a draw

Register a [`ShaderMotion`](../reference/motion.md#shadermotion) with
`scene.register_motion()` and bind it with `Motion.shader()`.
The WGSL entry receives normalized progress and scalar arguments, and
returns a two-dimensional offset in script pixels. For a Python-defined
curve, use `sample_keyframes(fn, start, end)` to produce declarative motion.

Use `scene.layout()` to position decorations from measured lyric lines.
The [WGSL example](../../examples/wgsl_material.py) uses each line's
`position` and `display` interval to place and time a vector ornament.

## Compile the same scene in WebAssembly

Call `scene.export_portable()` to get the JSON-ready scene and the ordered
list of `FontSource` objects. Send each font's bytes and collection index
to the WebAssembly host along with the scene. Use the bundle located by
[`wasm_assets_dir()`](../reference/scenes.md#wasm_assets_dir) or
[build it from the checkout](../contributing/setup.md#build-the-webassembly-bundle).

In JavaScript, load the bundle and pass the received scene and the fonts
(`data` is a `Uint8Array` or `ArrayBuffer`) to the binding:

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

`exportDraws` returns Hook bytes. For repeated window exports, create
`new core.PreparedScene(scene, faces)`, call `compile({start, end})`
for each window, and close it before releasing the font faces.
