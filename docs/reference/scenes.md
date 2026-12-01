# Scenes & Compilation

## `Scene`

Single-path declarative scene compiled directly by Rust portable_scene.

### Methods

- `Scene.add(self, *items: 'SceneItem') -> 'Self'` — Append tracks, text draws, path draws, or groups in painter order.
- `Scene.compile_hook(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'bytes'` — Compile this Scene into standalone libplacebo Hook bytes.
- `Scene.export(self, path: 'str | Path', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'Path'` — Compile and write this Scene to a `.hook` file.
- `Scene.export_portable(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'tuple[dict[str, object], list[FontSource]]'` — Serialize this Scene and resolve all desktop fonts into portable `FontSource`s.
- `Scene.export_resources(self, directory: 'str | Path', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'Path'` — Export shader, textures, and metadata to a new directory for preview/debugging.
- `Scene.layout(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'dict[str, object]'` — Run Rust layout_tracks on all Track entries in this Scene.
- `Scene.material_inputs(self) -> 'dict[str, float | Color | tuple[float, float] | tuple[float, float, float]]'` — Collect all declared live `PaintInput` defaults referenced in this Scene.
- `Scene.prepare(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'PreparedScene'` — Snapshot and prepare this Scene for fast multi-window compilation.
- `Scene.register_material(self, paint: 'ShaderPaint') -> 'Self'` — Register a custom WGSL ShaderPaint program by name.
- `Scene.register_motion(self, motion: 'ShaderMotion') -> 'Self'` — Register a custom WGSL ShaderMotion program by name.
- `Scene.register_path(self, name: 'str', path: 'VectorPath') -> 'Self'` — Register a named VectorPath for reuse across PathDraw entries.
- `Scene.to_portable(self, *, max_bytes: 'int | None' = None) -> 'dict[str, object]'` — Serialize the entire Scene into a single portable_scene dictionary.

## `PreparedScene`

Retained native scene for fast multi-window Hook or resource exports.

### Methods

- `PreparedScene.close(self) -> 'None'` — Release retained native resources.
- `PreparedScene.export_hook(self, *, start: 'float | None' = None, end: 'float | None' = None, fps: 'float | None' = None, max_bytes: 'int | None' = None, overlay: 'bool | None' = None) -> 'bytes'` — Compile an independently playable standalone Hook for the given time window.
- `PreparedScene.export_resources(self, directory: 'str | Path', *, start: 'float | None' = None, end: 'float | None' = None, fps: 'float | None' = None) -> 'Path'` — Write shader, textures, and metadata for this window to a new directory.

## `TextDraw`

Standalone declarative text draw compiled on the single Rust pipeline.

```python
class TextDraw:
    text: str
    start: float
    end: float
    position: Vec2
    size: float
    font: Union
    fonts: Union
    bold: bool
    italic: bool
    palt: bool
    alignment: int
    spacing: float
    scale: Vec2
    rotation: float
    brush: Brush
    gradient: Union
    motion: Union
    materials: tuple
```

### Methods

- `TextDraw.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `PathDraw`

Standalone declarative vector path draw (referencing a named VectorPath or inline one).

```python
class PathDraw:
    shape: Union
    start: float
    end: float
    position: Vec2
    scale: Vec2
    rotation: float
    brush: Brush
    gradient: Union
    motion: Union
    materials: tuple
```

### Methods

- `PathDraw.to_portable(self, path_name: 'str') -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `Group`

Painter-order group applying a shared transform, opacity, or motion to child draws.

```python
class Group:
    draws: tuple
    position: Vec2
    scale: Vec2
    rotation: float
    opacity: float
    start: Union
    end: Union
    motion: Union
```

## `compile_hook`

Compile a Scene or raw portable_scene mapping directly into Hook bytes.

```python
def compile_hook(scene: 'Scene | Mapping[str, object]', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'bytes'
```

## `layout_tracks`

Measure and lay out one or more lyric tracks together in Rust.

```python
def layout_tracks(tracks: 'Sequence[Track | Mapping[str, object]]', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'dict[str, object]'
```

## `wasm_assets_dir`

Return the directory containing the bundled `kara_core.wasm` and `wrapper.mjs`.

Prefers the packaged `kara_templater/wasm/` directory installed with the wheel,
falling back to `build/wasm/` in a source checkout built with `tools.build_wasm`.

```python
def wasm_assets_dir() -> 'Path'
```
