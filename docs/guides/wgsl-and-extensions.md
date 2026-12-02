# WGSL shaders and custom extensions

Custom effects are first-class citizens on the same Rust pipeline as built-in tracks, working identically on desktop and WebAssembly.

## Custom WGSL fragment paint (`ShaderPaint`)

Register a WGSL function with signature `fn shade(material: vec4<f32>, ctx: KaraPaintContext, ...args) -> vec4<f32>`, then bind it with `MaterialClip`:

```python
from kara_templater import Brush, Color, MaterialClip, PaintInput, Scene, ShaderPaint, TextDraw, Vec2

wgsl = """
fn shade(material: vec4<f32>, ctx: KaraPaintContext, tint: vec3<f32>, mix_amt: f32) -> vec4<f32> {
    return vec4<f32>(mix(material.rgb, tint, ctx.progress * mix_amt), material.a);
}
"""

scene = Scene(width=1280, height=720, start=0.0, end=2.0)
scene.register_material(ShaderPaint(name="tint", wgsl=wgsl))
scene.add(
    TextDraw(
        text="WGSL",
        start=0.0,
        end=2.0,
        position=Vec2(640.0, 360.0),
        font="sans-serif",
        brush=Brush(color=Color.hex("#ffffff"), border=2.0),
        materials=(
            MaterialClip(
                program="tint",
                start=0.0,
                end=2.0,
                arguments=(PaintInput("tint", Color.hex("#38bdf8")), 0.8),
            ),
        ),
    )
)
```

`PaintInput` exposes live uniform slots in generated Hook/Vulkan metadata while literal scalars/vectors are packed directly into the shader data table.

## Custom WGSL motion (`ShaderMotion`)

Register a portable WGSL offset function `fn offset(p: f32, ...args) -> vec2<f32>` with `scene.register_motion(ShaderMotion(name=..., wgsl=..., arity=...))` and attach it via `Motion.shader(name, parameters=(...))`. Rust compiles the WGSL to GLSL with Naga and evaluates its offset IR to compute exact 64×64 tile coverage bounds automatically.

## Layout-driven Python decorations & sampled curves

- Call `scene.layout()` (or `layout_tracks([...])`) to get exact placed line, syllable, and glyph positions and display intervals from Rust.
- Append custom `VectorPath` (`PathDraw`), `TextDraw`, `DrawGradient`, `Extrusion`, or `Group` entries onto the same `Scene`.
- Use `sample_keyframes(fn, start, end, fps=60.0)` to convert any Python curve function into declarative keyframes without runtime callbacks.
