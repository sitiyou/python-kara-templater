# Brushes, Gradients & WGSL Materials

## `Brush`

Appearance for standalone text and vector shapes.

```python
Brush(
    color: Color = Color(r=255, g=255, b=255, a=255),
    outline_color: Color = Color(r=0, g=0, b=0, a=255),
    border: float = 0.0,
    blur: float = 0.0,
    shadow: Vec2 = Vec2(x=0.0, y=0.0),
    shadow_color: Color = Color(r=0, g=0, b=0, a=128),
    opacity: float = 1.0,
    filled: bool = True,
    scale_border: bool = False,
    extrusion: Extrusion | None = None,
    variable_blur: VariableBlur | None = None,
)
```

### Methods

- `Brush.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `VariableBlur`

Vary mask softness by local position and elapsed draw time.

Keyframes pair seconds with the position of the focus boundary in local pixels.
Positive feather blurs the side with larger coordinates. A negative feather
reverses it. Radial distance is measured from the centre. For uniform blur
keyframe values give the radius directly, from zero to max_blur.
Angle projects onto a clockwise direction in degrees from the positive X axis.
Path measures distance to the nearest segment of a local polyline.

```python
VariableBlur(
    keyframes: tuple[tuple[float, float], ...],
    max_blur: float = 8.0,
    feather: float = 16.0,
    axis: Literal['vertical', 'horizontal', 'radial', 'uniform', 'angle', 'path'] = 'vertical',
    center: Vec2 = Vec2(x=0.0, y=0.0),
    angle: float = 0,
    path: tuple[Vec2, ...] = (),
)
```

### Methods

- `VariableBlur.to_portable(self) -> 'dict[str, object]'` — Serialize focus geometry and relative keyframes.

## `Gradient`

Normalized [0, 1] multi-stop linear gradient for lyric Tracks.

```python
Gradient(
    stops: tuple[tuple[float, Color], ...],
    axis: Literal['vertical', 'horizontal'] = 'vertical',
    target: Literal['fill', 'outline', 'both'] = 'fill',
)
```

### Methods

- `Gradient.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust Track gradient wire format.

## `DrawGradient`

Script-pixel linear gradient for standalone TextDraw and PathDraw objects.

```python
DrawGradient(
    fill: tuple[tuple[float, Color], ...] = (),
    outline: tuple[tuple[float, Color], ...] = (),
    axis: Literal['vertical', 'horizontal'] = 'vertical',
    space: Literal['screen', 'local'] = 'local',
)
```

### Methods

- `DrawGradient.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust Draw gradient wire format.

## `Glow`

Soft halo glow layered behind lyric glyphs.

```python
Glow(
    color: Color,
    border: float = 4.0,
    blur: float = 8.0,
    opacity: float = 0.8,
)
```

### Methods

- `Glow.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `SecondaryOutline`

Outer secondary rim stroke around the primary outline.

```python
SecondaryOutline(
    width: float,
    color: Color,
)
```

### Methods

- `SecondaryOutline.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `Extrusion`

3D extruded side face for text and vector draws.

```python
Extrusion(
    offset: Vec2,
    color: Color,
    back_color: Color | None = None,
)
```

### Methods

- `Extrusion.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `ShaderPaint`

Custom WGSL fragment paint compiled natively by Naga inside libkara_core.

The WGSL function must have signature:
`fn <entry>(material: vec4<f32>, context: KaraPaintContext, ...args) -> vec4<f32>`
where each extra argument is `f32`, `vec2<f32>`, or `vec3<f32>`.

`context.screen` uses scene pixels from the top-left canvas corner, with x right
and y down. `context.local` uses object pixels before placement and motion.
A track glyph uses the top-left of its glyph layout box, and a `TextDraw` uses
its alignment anchor. A `PathDraw` uses the path's authored coordinates.
The bounds depend on the glyph metrics or path geometry, including any outline or blur.

```python
ShaderPaint(
    name: str,
    wgsl: str,
    entry: str = 'shade',
)
```

### Methods

- `ShaderPaint.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust material::Definition wire format.

## `PaintInput`

Live adjustable uniform input passed as a positional argument to a ShaderPaint.

```python
PaintInput(
    name: str,
    value: float | Color | tuple[float, float] | tuple[float, float, float],
    uniform: str | None = None,
)
```

### Methods

- `PaintInput.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust material::NamedInput wire format.

## `MaterialClip`

Apply registered ShaderPaint using seconds relative to the draw's start.

If both `duration` and `end` are omitted, the clip runs to the draw's end.
On a lyric wipe, `wipe_mix` sets the waiting-side strength; it increases
through the feather to full strength on the sung side. `None` applies the
material at full strength throughout its time window.

```python
MaterialClip(
    program: str,
    start: float = 0.0,
    duration: float | None = None,
    end: float | None = None,
    arguments: tuple[MaterialArg, ...] = (),
    target: Literal['fill', 'outline', 'shadow', 'all'] = 'fill',
    wipe_mix: float | None = None,
)
```

### Methods

- `MaterialClip.at(self, start: 'float', *, duration: 'float | None' = None) -> 'kara_templater.Animation'` — Place a lyric clip. Explicit duration replaces its local start and end.
- `MaterialClip.during(self, interval: 'kara_templater.Interval') -> 'kara_templater.Animation'` — Run the clip from the start to the end of a scene interval.
- `MaterialClip.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust material::Clip wire format.
