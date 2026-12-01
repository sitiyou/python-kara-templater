# Brushes, Gradients & WGSL Materials

## `Brush`

Appearance for standalone text and vector shapes.

```python
class Brush:
    color: Color
    outline_color: Color
    border: float
    blur: float
    shadow: Vec2
    shadow_color: Color
    opacity: float
    filled: bool
    scale_border: bool
    extrusion: Union
```

### Methods

- `Brush.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `Gradient`

Normalized [0, 1] multi-stop linear gradient for lyric Tracks.

```python
class Gradient:
    stops: tuple
    axis: Literal
    target: Literal
```

### Methods

- `Gradient.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust Track gradient wire format.

## `DrawGradient`

Script-pixel linear gradient for standalone TextDraw and PathDraw objects.

```python
class DrawGradient:
    fill: tuple
    outline: tuple
    axis: Literal
    space: Literal
```

### Methods

- `DrawGradient.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust Draw gradient wire format.

## `Glow`

Soft halo glow layered behind lyric glyphs.

```python
class Glow:
    color: Color
    border: float
    blur: float
    opacity: float
```

### Methods

- `Glow.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `SecondaryOutline`

Outer secondary rim stroke around the primary outline.

```python
class SecondaryOutline:
    width: float
    color: Color
```

### Methods

- `SecondaryOutline.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `Extrusion`

3D extruded side face for text and vector draws.

```python
class Extrusion:
    offset: Vec2
    color: Color
    back_color: Union
```

### Methods

- `Extrusion.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `ShaderPaint`

Custom WGSL fragment paint compiled natively by Naga inside libkara_core.

The WGSL function must have signature:
`fn <entry>(material: vec4<f32>, context: KaraPaintContext, ...args) -> vec4<f32>`
where each extra argument is `f32`, `vec2<f32>`, or `vec3<f32>`.

```python
class ShaderPaint:
    name: str
    wgsl: str
    entry: str
```

### Methods

- `ShaderPaint.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust material::Definition wire format.

## `PaintInput`

Live adjustable uniform input passed as a positional argument to a ShaderPaint.

```python
class PaintInput:
    name: str
    value: Union
    uniform: Union
```

### Methods

- `PaintInput.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust material::NamedInput wire format.

## `MaterialClip`

Time-bounded application of a registered ShaderPaint onto a draw.

```python
class MaterialClip:
    program: str
    start: float
    duration: Union
    end: Union
    arguments: tuple
    target: Literal
```

### Methods

- `MaterialClip.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust material::Clip wire format.
