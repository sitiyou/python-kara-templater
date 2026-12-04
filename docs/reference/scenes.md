# Scenes & Compilation

## `Scene`

Single-path declarative scene compiled directly by Rust portable_scene.

```python
Scene(
    *,
    width: int = 1920,
    height: int = 1080,
    start: float = 0.0,
    end: float | None = None,
    fps: float = 60.0,
    overlay: bool = False,
    reconcile_tracks: bool = True,
)
```

### Methods

- `Scene.add(self, *items: 'SceneItem') -> 'Self'` — Append tracks, text draws, path draws, transforms, or groups in painter order.
- `Scene.compile_hook(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'bytes'` — Compile this Scene into standalone libplacebo Hook bytes.
- `Scene.export(self, path: 'str | Path', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'Path'` — Compile and write this Scene to a `.hook` file.
- `Scene.export_portable(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'tuple[dict[str, object], list[FontSource]]'` — Serialize this Scene and resolve all desktop fonts into portable `FontSource`s.
- `Scene.export_resources(self, directory: 'str | Path', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'Path'` — Export shader, textures, and metadata to a new directory for preview/debugging.
- `Scene.layout(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'dict[str, object]'` — Measure the top-level Track objects in this scene.
- `Scene.material_inputs(self) -> 'dict[str, float | Color | tuple[float, float] | tuple[float, float, float]]'` — Collect all declared live `PaintInput` defaults referenced in this Scene.
- `Scene.measure(self, track: 'Track', spans: 'Mapping[str, LyricSpan]', *, target: "Literal['both', 'body', 'ruby']" = 'both', fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'dict[str, MeasuredSpan]'` — Measure named selections in one layout pass across the scene's top-level tracks.
- `Scene.morph_lines(self, outgoing: 'str', incoming: 'str') -> 'Self'` — Morph between two lyric line IDs in their measured display gap.
- `Scene.prepare(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'PreparedScene'` — Snapshot and prepare this Scene for fast multi-window compilation.
- `Scene.register_material(self, paint: 'ShaderPaint') -> 'Self'` — Register a custom WGSL ShaderPaint program by name.
- `Scene.register_motion(self, motion: 'ShaderMotion') -> 'Self'` — Register a custom WGSL ShaderMotion program by name.
- `Scene.register_path(self, name: 'str', path: 'VectorPath') -> 'Self'` — Register a named VectorPath for reuse across PathDraw entries.
- `Scene.to_portable(self, *, max_bytes: 'int | None' = None) -> 'dict[str, object]'` — Serialize the entire Scene into a single portable_scene dictionary.

## `PreparedScene`

Retained native scene for fast multi-window Hook or resource exports.

Create one with `Scene.prepare()` and close it or use it as a context manager.

### Methods

- `PreparedScene.close(self) -> 'None'` — Release retained native resources.
- `PreparedScene.export_hook(self, *, start: 'float | None' = None, end: 'float | None' = None, fps: 'float | None' = None, max_bytes: 'int | None' = None, overlay: 'bool | None' = None) -> 'bytes'` — Compile an independently playable standalone Hook for the given time window.
- `PreparedScene.export_resources(self, directory: 'str | Path', *, start: 'float | None' = None, end: 'float | None' = None, fps: 'float | None' = None) -> 'Path'` — Write shader, textures, and metadata for this window to a new directory.

## `LyricAnchor`

Place a group at a selected glyph center in a sibling track.

The group follows the glyph's placement, transitions and bound motion.
Set detach_at to capture its pose at that scene time and move independently.
Cell and optional track indices start at zero within the selection and group.

```python
LyricAnchor(
    span: LyricSpan,
    target: Literal['body', 'ruby'] = 'body',
    cell: int = 0,
    track: int | None = None,
    detach_at: float | None = None,
)
```

### Methods

- `LyricAnchor.to_portable(self) -> 'dict[str, object]'`

## `MeasuredGlyph`

One shaped cell, with its canvas geometry and singing interval in seconds.

```python
MeasuredGlyph(
    text: str,
    role: Literal['body', 'ruby'],
    bounds: Rect,
    ink: Rect | None,
    baseline: float,
    local_center: Vec2,
    timing: tuple[float, float],
    body_range: tuple[int, int],
    line: str,
)
```

## `MeasuredSpan`

Geometry and clocks of the selected body and reading cells after row placement.

```python
MeasuredSpan(
    bounds: Rect,
    timing: tuple[float, float],
    display: tuple[float, float],
    glyphs: tuple[MeasuredGlyph, ...],
)
```

### Methods

- `MeasuredSpan.readings_for(self, cell: 'MeasuredGlyph') -> 'tuple[MeasuredGlyph, ...]'` — Return selected readings whose source unit overlaps this measured body cell.

## `TextDraw`

Standalone declarative text draw compiled on the single Rust pipeline.

```python
TextDraw(
    text: str,
    start: float,
    end: float,
    position: Vec2 = Vec2(x=0.0, y=0.0),
    size: float = 48.0,
    font: str | None = None,
    fonts: tuple[int, ...] | None = None,
    bold: bool = False,
    italic: bool = False,
    palt: bool = False,
    alignment: int = 5,
    spacing: float = 0.0,
    scale: Vec2 = Vec2(x=1.0, y=1.0),
    rotation: float = 0.0,
    brush: Brush = Brush(color=Color(r=255, g=255, b=255, a=255), outline_color=Color(r=0, g=0, b=0, a=255), border=0.0, blur=0.0, shadow=Vec2(x=0.0, y=0.0), shadow_color=Color(r=0, g=0, b=0, a=128), opacity=1.0, filled=True, scale_border=False, extrusion=None),
    gradient: DrawGradient | None = None,
    motion: Motion | None = None,
    materials: tuple[MaterialClip, ...] = (),
)
```

### Methods

- `TextDraw.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `PathDraw`

Standalone declarative vector path draw (referencing a named VectorPath or inline one).

```python
PathDraw(
    shape: str | VectorPath,
    start: float,
    end: float,
    position: Vec2 = Vec2(x=0.0, y=0.0),
    scale: Vec2 = Vec2(x=1.0, y=1.0),
    rotation: float = 0.0,
    brush: Brush = Brush(color=Color(r=255, g=255, b=255, a=255), outline_color=Color(r=0, g=0, b=0, a=255), border=0.0, blur=0.0, shadow=Vec2(x=0.0, y=0.0), shadow_color=Color(r=0, g=0, b=0, a=128), opacity=1.0, filled=True, scale_border=False, extrusion=None),
    gradient: DrawGradient | None = None,
    motion: Motion | None = None,
    materials: tuple[MaterialClip, ...] = (),
)
```

### Methods

- `PathDraw.to_portable(self, path_name: 'str') -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `Transform`

Morph two filled vector paths over the draw interval on the Hook clock.

Pair closed contours in declaration order. Lines and cubic curves may have
different segment counts. Missing contours grow from or shrink to the last
anchor. The default easing is Manim’s normalized sigmoid.

```python
Transform(
    source: str | VectorPath,
    target: str | VectorPath,
    start: float,
    end: float,
    position: Vec2 = Vec2(x=0.0, y=0.0),
    color: Color = Color(r=255, g=255, b=255, a=255),
    easing: EasingName | None = None,
    gradient: DrawGradient | None = None,
)
```

### Methods

- `Transform.to_portable(self, source_name: 'str', target_name: 'str') -> 'dict[str, object]'` — Serialize the morph using its registered endpoint paths.

## `Group`

Place and animate child draws together around the group origin.

The group applies its motion in local coordinates before its placement.
Keyframes use scene seconds. Children retain their own motions and lifetimes.

```python
Group(
    draws: tuple[SceneItem, ...],
    position: Vec2 = Vec2(x=0.0, y=0.0),
    scale: Vec2 = Vec2(x=1.0, y=1.0),
    rotation: float = 0.0,
    opacity: float = 1.0,
    start: float | None = None,
    end: float | None = None,
    motion: Motion | None = None,
    anchor: LyricAnchor | None = None,
)
```

## `compile_hook`

Compile a Scene or raw portable_scene mapping directly into Hook bytes.

```python
def compile_hook(scene: 'Scene | Mapping[str, object]', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'bytes'
```

## `layout_tracks`

Measure and lay out one or more lyric tracks together in Rust.

```python
def layout_tracks(tracks: 'Sequence[Track | Mapping[str, object]]', *, reconcile: 'bool' = True, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'dict[str, object]'
```

## `wasm_assets_dir`

Return the directory containing the bundled `kara_core.wasm` and `wrapper.mjs`.

Prefers the packaged `kara_templater/wasm/` directory installed with the wheel,
falling back to `build/wasm/` in a source checkout built with `tools.build_wasm`.

```python
def wasm_assets_dir() -> 'Path'
```
