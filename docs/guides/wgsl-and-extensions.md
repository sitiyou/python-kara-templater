# WGSL shaders and custom extensions

<!-- live-example id="shader-paint" -->

## Shade a draw with WGSL

Register a `ShaderPaint` on the scene and bind it to a `TextDraw` or `PathDraw`
with a `MaterialClip`. Extra WGSL arguments are positional and accept
`f32`, `vec2<f32>`, or `vec3<f32>`. The engine supplies `KaraPaintContext`,
including local and screen coordinates, coverage, elapsed clip time in seconds,
and normalized progress.

Pass an opaque `Color` for a `vec3<f32>` tint. Pass the opacity separately as
an `f32` when the shader needs to use it.

`ctx.screen` measures scene pixels from the top-left of the canvas, with x right
and y down. `ctx.local` uses draw coordinates before placement, scaling, or motion.
For a lyric track glyph, local (0, 0) is the top-left of its glyph layout box.
For `TextDraw` it is the draw's alignment anchor, and for `PathDraw` it is the
authored path origin. Font metrics, path bounds, outline and blur determine
the visible area.

For a vertical tint on a lyric track, pass the glyph's unscaled font size as
`em` through `MaterialClip.arguments`. The tint progresses from the top of the
layout box to one em below it.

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

A material starts at the draw's start by default and runs until its end. Use
draw-relative seconds for `MaterialClip.start` and `end`, or supply a
`duration`. `PaintInput` declares an adjustable parameter with a default
value in the Hook or resource metadata. Use `scene.material_inputs()` to
collect those defaults for a host UI.

## Style a phrase on its original track

Select a phrase by its lyric line ID and literal text. Register the shader on the scene as usual. For example, give only “water” and its readings a moving tint:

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

When a phrase repeats on the same line, pass `occurrence=2` for the second match. The compiler reports missing matches, split shaped clusters and selections that cut through a shared reading. Use `target="body"` for body only or `"ruby"` to treat the attached readings separately. The track keeps its measured positions and native highlight.

The default `clock="syllable"` starts the effect at each selected unit’s onset. Readings use their own glyph intervals. Use `clock="span"` to run one clock from the first selected unit’s onset to the last unit’s release. Material offsets and motion keyframes are relative to that origin in seconds. With no explicit duration, shader progress reaches one at release and stays there until the draw clears. An explicit material duration ends the effect and restores the underlying paint.

Set `MaterialClip("wash", wipe_mix=0)` to reveal the material with the track's wipe. A value such as `0.4` applies 40% of the material on the waiting side, then blends to full strength through the existing feather. A translucent scanline drawn over the glyph uses the waiting-side strength because the overlay starts from the waiting paint. The effect still starts on its own clock. Without a wipe on the draw, the material applies at full strength.

When testing for colour leaks, compare the same frame with and without the material before video encoding. Check body and ruby separately. Only pixels with zero sung weight should retain the waiting colour exactly. A feathered edge can still look almost white after the wipe reaches it, so a brightness threshold can give false alarms.

For a straight cut or a band, pass a `FragmentClip` with a normal in glyph-local coordinates. The renderer keeps projections in `[minimum, maximum)` and rejects other pixels before computing glyph coverage. Omit either bound for an open side. Use `mask=None` when geometry alone defines the piece. A registered `MaterialClip` with `target="all"`, zero start, no duration and no `wipe_mix` can add custom shading or define the entire cut when the shape needs a shader. The fragments take over the selected ink at onset, including outline and shadow, and compose with existing motion. Only one set of fragments may select the same glyph.

This example splits glyphs at `x = 16` in their local coordinates. Pass the result in `Track.effects`.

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

## Animate or place a draw

Register a [`ShaderMotion`](../reference/motion.md#shadermotion) with
`scene.register_motion()` and bind it with `Motion.shader()`.
The WGSL entry receives normalized progress and scalar arguments, and
returns a two-dimensional offset in script pixels. For a Python-defined
curve, use `sample_keyframes(fn, start, end)` to produce declarative motion.

Use `scene.layout()` to position decorations from measured lyric lines.
The [WGSL example](../../examples/wgsl_material.py) uses each line's
`origin` and `display` interval to place and time a vector ornament.

## Compile the same scene in WebAssembly

Call `scene.export_portable()` to get the JSON-ready scene and the ordered
list of `FontSource` objects. Send each font's bytes and collection index
to the WebAssembly host along with the scene. Installed packages bundle
`kara_core.wasm` and `wrapper.mjs`; locate them with
[`wasm_assets_dir()`](../reference/scenes.md#wasm_assets_dir).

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

## Load fonts directly in the browser

With a core loaded as above, read a user-selected OpenType file before
compiling a scene that names its font family. Each collection entry includes
its own index, family names, style, weight and PostScript name.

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

Use a registered name for the track's `font`. Then call
`core.layoutScene(scene)` and `core.exportDraws(scene)` on the same instance.
To supply additional glyphs, register the extra files and call
`core.setFallbacks(["Second Family"])` in the desired search order.
Use `core.clearFonts()` to release the registry and its fallback list.

If a subset has a new name, bind the name and style in the template to its registered PostScript name. Each call replaces all aliases. `core.clearFonts()` clears aliases, fonts and the fallback list together.

```js
core.setFontAliases([{
    family: "Example Sans", bold: false, italic: false,
    postScriptName: info.postScriptName,
}]);
```
