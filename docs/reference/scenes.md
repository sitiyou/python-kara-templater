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
)
```

### Methods

- `Scene.add(self, *items: 'SceneItem') -> 'Self'` — Append tracks, text draws, path draws, path morphs, and groups in painter order.
- `Scene.compile_hook(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'bytes'` — Compile this Scene into standalone libplacebo Hook bytes.
- `Scene.dry_ink(self, *, scale: 'float' = 1.0, strength: 'float' = 1.0, seed: 'int' = 0) -> 'MaterialClip'` — Cut fine streaks and irregular flecks out of the fill, preserving its colour.
- `Scene.export(self, path: 'str | Path', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'Path'` — Compile and write this Scene to a `.hook` file.
- `Scene.export_portable(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'tuple[dict[str, object], list[FontSource]]'` — Serialize this Scene and resolve all desktop fonts into portable `FontSource`s.
- `Scene.export_resources(self, directory: 'str | Path', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'Path'` — Export shader, textures, and metadata to a new directory for preview/debugging.
- `Scene.layout(self, *, include_syllables: 'bool' = False, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'kara_templater.LayoutReport'` — Inspect all lyric tracks in painter order, including tracks inside groups.
- `Scene.material_inputs(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'dict[str, float | Color | tuple[float, float] | tuple[float, float, float]]'` — Collect live `PaintInput` defaults, evaluating any lyric bindings with these faces.
- `Scene.measure(self, track: 'Track | str', spans: 'Mapping[str, LyricSpan]', *, target: "Literal['both', 'body', 'ruby']" = 'both', include_spacing: 'bool' = False, sweep: "Literal['fill', 'outline'] | None" = None, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'dict[str, kara_templater.MeasuredSpan]'` — Measure selections on a track object or a scene-unique track ID.
- `Scene.morph_lines(self, outgoing: 'str | kara_templater.LineRef', incoming: 'str | kara_templater.LineRef', *, style: "Literal['path', 'stipple']" = 'path', matching: "Literal['order', 'shape']" = 'order', transform_mismatches: 'bool' = False, accent: 'Color | None' = None, particle_shape: 'VectorPath | None' = None) -> 'Self'` — Morph between two displayed lyric lines in their measured display gap.
- `Scene.prepare(self, *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'PreparedScene'` — Snapshot and prepare this Scene for fast multi-window compilation.
- `Scene.radial_flare(self, *, center: 'Vec2 | None' = None, radius: 'float | None' = None, duration: 'float' = 1.5, color: 'Color' = Color(r=255, g=181, b=18, a=255), flash: 'Color' = Color(r=255, g=255, b=255, a=255)) -> 'MaterialClip'` — Return a radial flash and shifting highlights that settle back to the original paint.
- `Scene.register_material(self, paint: 'ShaderPaint') -> 'Self'` — Register a custom WGSL ShaderPaint program by name.
- `Scene.register_motion(self, motion: 'ShaderMotion') -> 'Self'` — Register a custom WGSL ShaderMotion program by name.
- `Scene.register_path(self, name: 'str', path: 'VectorPath') -> 'Self'` — Register a named VectorPath for reuse in path draws and count-in cues.
- `Scene.to_portable(self, *, max_bytes: 'int | None' = None, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = ()) -> 'dict[str, object]'` — Serialize the scene, evaluating lyric bindings with the supplied font faces.

## `PreparedScene`

Retained native scene for fast multi-window Hook or resource exports.

Create one with `Scene.prepare()` and close it or use it as a context manager.

### Methods

- `PreparedScene.close(self) -> 'None'` — Release retained native resources.
- `PreparedScene.export_hook(self, *, start: 'float | None' = None, end: 'float | None' = None, fps: 'float | None' = None, max_bytes: 'int | None' = None, overlay: 'bool | None' = None) -> 'bytes'` — Compile an independently playable standalone Hook for the given time window.
- `PreparedScene.export_resources(self, directory: 'str | Path', *, start: 'float | None' = None, end: 'float | None' = None, fps: 'float | None' = None) -> 'Path'` — Write shader, textures, and metadata for this window to a new directory.

## `LineRef`

A displayed instance of a source line on a named track.

```python
LineRef(
    track: str,
    line: str,
)
```

## `LyricAnchor`

Place a group at a selected glyph center in a sibling track.

The group follows the glyph's placement, transitions and bound motion.
Set detach_at to capture its pose at that scene time and move independently.
Cell indices start at zero within the selection. Specify the track ID to
disambiguate a selection that matches in multiple sibling tracks.

```python
LyricAnchor(
    span: LyricSpan,
    target: Literal['body', 'ruby'] = 'body',
    cell: int = 0,
    track: str | None = None,
    detach_at: float | None = None,
)
```

### Methods

- `LyricAnchor.to_portable(self) -> 'dict[str, object]'`

## `LayoutReport`

Fitted lyric tracks and unresolved cross-track conflicts for a scene.

```python
LayoutReport(
    tracks: tuple[LayoutTrack, ...],
    conflicts: tuple[LayoutConflict, ...],
)
```

## `LayoutTrack`

A track in painter order with local measurements and canvas placement.

`transform` maps to the canvas when the enclosing groups have a fixed
placement. It is None for spatially animated or glyph-anchored groups.

`body_size_hint` estimates a nominal em in local track pixels from the
selected lines' text bounds and allocated regions, including row spacing and
margins. It is None if no selected line has a measurable fit.

```python
LayoutTrack(
    path: tuple[int, ...],
    id: str | None,
    width: int,
    height: int,
    transform: LayoutTransform | None,
    visible: tuple[float, float | None],
    lines: tuple[MeasuredLine, ...],
    morphs: tuple[LayoutHandoff, ...],
    body_size_hint: float | None,
)
```

## `LayoutTransform`

An affine transform from a track's base layout to the canvas.

```python
LayoutTransform(
    x_axis: Vec2,
    y_axis: Vec2,
    translation: Vec2,
)
```

### Methods

- `LayoutTransform.point(self, position: 'Vec2') -> 'Vec2'` — Project a point in track layout coordinates to the canvas.

## `LayoutHandoff`

The time window for an automatic morph between two source lines.

```python
LayoutHandoff(
    source: str,
    target: str,
    window: Interval,
)
```

## `LayoutConflict`

Two lyric instances that require the same space at the same time.

```python
LayoutConflict(
    previous: LayoutLineLocation,
    next: LayoutLineLocation,
    window: Interval,
)
```

## `LayoutLineLocation`

A line instance identified by its source ID and track in the scene tree.

```python
LayoutLineLocation(
    track_path: tuple[int, ...],
    track: str | None,
    line: str,
)
```

### Properties

- `LayoutLineLocation.ref: LineRef | None` — Return a stable reference when the track has an ID.

## `MeasuredCountIn`

Step boundaries in scene seconds for a measured count-in.

```python
MeasuredCountIn(
    id: str,
    boundaries: tuple[float, ...],
)
```

### Properties

- `MeasuredCountIn.steps: tuple[Interval, ...]` — Return the start and end time of each step.

## `MeasuredCue`

A count-in with measured timing and visual elements.

Position is relative to the lyric origin when attached and in track
layout coordinates for an independent cue.

```python
MeasuredCue(
    id: str,
    position: Vec2,
    size: Vec2,
    lifetime: Interval,
    countdown_start: float,
    inline: bool,
    attached: bool,
    border: float,
    after: Color | None,
    flash_count: int,
    parts: tuple[MeasuredCuePart, ...],
)
```

## `MeasuredCuePart`

One cue element with bounds relative to the cue and its lifetime in scene seconds.

```python
MeasuredCuePart(
    bounds: Rect,
    lifetime: Interval,
    after: bool,
    kind: Literal['bar', 'icon', 'path', 'label', 'shine'],
    name: str | None,
    clip: tuple[MeasuredCueClip, ...],
)
```

## `MeasuredCueClip`

A clip key in the cue part's coordinates and elapsed seconds.

A negative extent lets a swept edge start beyond the element.

```python
MeasuredCueClip(
    time: float,
    origin: Vec2,
    extent: Vec2,
)
```

## `MeasuredGlyph`

One shaped cell in track layout coordinates, with its singing interval in seconds.

```python
MeasuredGlyph(
    text: str,
    role: Literal['body', 'ruby'],
    origin: Vec2,
    bounds: Rect,
    ink: Rect | None,
    baseline: float,
    local_center: Vec2,
    timing: Interval,
    body_range: tuple[int, int],
    line: str,
    sweeps: tuple[SweepTiming, ...] = (),
)
```

### Properties

- `MeasuredGlyph.body_span: LyricSpan` — Select this shaped body cell, or the complete body unit owning this reading.

## `Interval`

Two absolute scene times in seconds, also accessible as a pair.

```python
Interval(
    start: float,
    end: float,
)
```

### Properties

- `Interval.duration: float` — Elapsed seconds, including any rests between the endpoints.

### Methods

- `Interval.at(self, progress: 'float') -> 'float'` — Return the scene time at a fraction of the interval, without clamping.
- `Interval.shifted(self, seconds: 'float') -> 'Interval'` — Move both endpoints by the same number of seconds.

## `SweepTiming`

Absolute seconds when the front enters, crosses the center of, and clears a cell.

body_range identifies the swept source range within the line. The zero-based
round and its full time window distinguish repeated passes over that range.

```python
SweepTiming(
    enter: float,
    center: float,
    complete: float,
    body_range: tuple[int, int],
    round: int,
    window: Interval,
)
```

### Properties

- `SweepTiming.duration: float` — Elapsed seconds from entry to completion of this glyph crossing.
- `SweepTiming.interval: Interval` — Time from entering this glyph to clearing it, in scene seconds.

## `Animation`

Place a local motion, material or whole-glyph dissolve at an absolute scene time in seconds.

A supplied duration fits all effects to the same interval. Otherwise, local timing
applies and an omitted shader or material duration uses the target's singing duration.
A whole-glyph dissolve ignores the wipe delay and defaults to its feather time.

```python
Animation(
    at: float,
    motion: Motion | None = None,
    material: MaterialClip | None = None,
    dissolve: StippleDissolve | None = None,
    duration: float | None = None,
)
```

### Properties

- `Animation.end: float` — Latest explicit end of the animation, excluding drifting particles.
- `Animation.interval: Interval` — Scene interval from placement through the last explicit finish.

## `GlyphBinding`

Build animations for each visible body glyph of a lyric selection.

```python
GlyphBinding(
    span: LyricSpan,
    build: Callable[[GlyphContext], Animation | Iterable[Animation]],
    references: Mapping[str, LyricSpan] | None = None,
)
```

## `GlyphContext`

One visible body cell in the selected part of a fitted line, in logical order.

```python
GlyphContext(
    selection: MeasuredSpan,
    glyphs: tuple[MeasuredGlyph, ...],
    index: int,
    *,
    lines: tuple[MeasuredSpan, ...] = (),
    line_index: int = 0,
    references: Mapping[str, MeasuredSpan] = <factory>,
)
```

### Properties

- `GlyphContext.line: Interval` — Singing interval of the full line.
- `GlyphContext.target: MeasuredGlyph` — Return the current shaped glyph.

### Methods

- `GlyphContext.relative(self, offset: 'int') -> 'MeasuredGlyph | None'` — Look up a selected neighbour in reading order, or None at the boundary.
- `GlyphContext.relative_line(self, offset: 'int') -> 'MeasuredSpan | None'` — Return the selection on a neighbouring matched line, or None at the boundary.
- `GlyphContext.tail_index(self, count: 'int') -> 'int'` — Zero-based position among the last count glyphs. Raise outside that tail.

## `SweepBinding`

Build animations for each complete horizontal body sweep crossing.

The default round scope keeps repeated notes and independent sweeps separate.
Use scope="line" to visit all selected crossings by entry time across syllables
and repeats. Ties retain logical order.

```python
SweepBinding(
    span: LyricSpan,
    build: Callable[[SweepHit], Animation | Iterable[Animation]],
    channel: Literal['fill', 'outline'] = 'fill',
    scope: Literal['round', 'line'] = 'round',
    references: Mapping[str, LyricSpan] | None = None,
)
```

## `SweepHit`

One complete crossing of a selected body glyph in traversal order.

```python
SweepHit(
    selection: MeasuredSpan,
    crossings: tuple[tuple[MeasuredGlyph, SweepTiming], ...],
    index: int,
    *,
    lines: tuple[MeasuredSpan, ...] = (),
    line_index: int = 0,
    references: Mapping[str, MeasuredSpan] = <factory>,
)
```

### Properties

- `SweepHit.line: Interval` — Singing interval of the full line.
- `SweepHit.target: MeasuredGlyph` — Return the glyph reached by this crossing.
- `SweepHit.timing: SweepTiming` — Return absolute crossing times and the source sweep window.

### Methods

- `SweepHit.relative(self, offset: 'int') -> 'SweepHit | None'` — Move in traversal order within the binding scope, or return None.
- `SweepHit.relative_line(self, offset: 'int') -> 'MeasuredSpan | None'` — Return the selection on a neighbouring matched line, or None at the boundary.
- `SweepHit.tail_index(self, count: 'int') -> 'int'` — Zero-based position among the last count crossings. Raise outside that tail.

## `MeasuredLine`

The full lyric's geometry, singing interval, and fitted display window.

```python
MeasuredLine(
    id: str,
    chapter: str | None,
    row: int | None,
    origin: Vec2,
    bounds: Rect,
    em_size: float,
    timing: Interval,
    display: Interval,
    count_ins: tuple[MeasuredCountIn, ...],
    track: str | None,
    source_timing: Interval,
    source_record: int,
    cues: tuple[MeasuredCue, ...],
    syllables: tuple[MeasuredSyllable, ...],
)
```

### Properties

- `MeasuredLine.ref: LineRef | None` — Return a stable cross-track reference when this line's track has an ID.

## `MeasuredSpan`

Geometry and clocks of the selected body and reading cells after row placement.

```python
MeasuredSpan(
    bounds: Rect,
    timing: Interval,
    glyphs: tuple[MeasuredGlyph, ...],
    line: MeasuredLine,
)
```

### Properties

- `MeasuredSpan.body: tuple[MeasuredGlyph, ...]` — Selected body cells in logical order.
- `MeasuredSpan.display: Interval` — Return the selected line's fitted display window in scene seconds.
- `MeasuredSpan.ruby: tuple[MeasuredGlyph, ...]` — Selected reading cells in lyric unit and segment order.

### Methods

- `MeasuredSpan.body_ink_bounds(self) -> 'Rect'` — Enclose the selected body ink, excluding readings and cells with no ink.
- `MeasuredSpan.readings_for(self, cell: 'MeasuredGlyph') -> 'tuple[MeasuredGlyph, ...]'` — Return selected readings whose source unit overlaps this measured body cell.

## `MeasuredSyllable`

A body unit's bounds and note windows, in track pixels and scene seconds.

```python
MeasuredSyllable(
    index: int,
    body_range: tuple[int, int],
    bounds: Rect,
    segments: tuple[Interval, ...],
)
```

### Properties

- `MeasuredSyllable.timing: Interval` — The envelope of the note windows, including any rests between them.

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
    brush: Brush = Brush(color=Color(r=255, g=255, b=255, a=255), outline_color=Color(r=0, g=0, b=0, a=255), border=0.0, blur=0.0, shadow=Vec2(x=0.0, y=0.0), shadow_color=Color(r=0, g=0, b=0, a=128), opacity=1.0, filled=True, scale_border=False, extrusion=None, variable_blur=None),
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
    shape: str | VectorPath | Icon,
    start: float,
    end: float,
    position: Vec2 = Vec2(x=0.0, y=0.0),
    scale: Vec2 = Vec2(x=1.0, y=1.0),
    rotation: float = 0.0,
    brush: Brush = Brush(color=Color(r=255, g=255, b=255, a=255), outline_color=Color(r=0, g=0, b=0, a=255), border=0.0, blur=0.0, shadow=Vec2(x=0.0, y=0.0), shadow_color=Color(r=0, g=0, b=0, a=128), opacity=1.0, filled=True, scale_border=False, extrusion=None, variable_blur=None),
    gradient: DrawGradient | None = None,
    motion: Motion | None = None,
    materials: tuple[MaterialClip, ...] = (),
)
```

### Methods

- `PathDraw.to_portable(self, path_name: 'str | Icon') -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `AlphaLevels`

Gate mask opacity between two coverage thresholds without changing the ink colour.

```python
AlphaLevels(
    low: float = 0.25,
    high: float = 0.75,
)
```

### Methods

- `AlphaLevels.clip(self, scene: 'Scene') -> 'MaterialClip'` — Apply to a text draw, path or lyric material.

## `LinearField`

Project local coordinates onto a direction in clockwise degrees or a named axis.

```python
LinearField(
    direction: CaptionDirection | float = 'left_to_right',
)
```

### Properties

- `LinearField.axis: Vec2`

### Methods

- `LinearField.bounds(self, width: 'float', height: 'float', origin: 'Vec2' = Vec2(x=0.0, y=0.0)) -> 'tuple[float, float]'` — Project a box with its bottom left at zero.
- `LinearField.sample(self, point: 'Vec2') -> 'float'` — Return signed distance along the axis, in local pixels.

## `BackingLayer`

Draw a second copy of the shaped line behind the face using its own brush and motion.

```python
BackingLayer(
    brush: Brush,
    motion: Motion | None = None,
    offset: Vec2 = Vec2(x=0.0, y=0.0),
)
```

## `CaptionDirection`

```python
CaptionDirection = Literal['left_to_right', 'right_to_left', 'top_to_bottom', 'bottom_to_top']
```

## `CaptionEffect`

```python
CaptionEffect = InkDevelop | FocusSweep | ClusterMotion | MaterialClip | BackingLayer | OpacityMask | AlphaLevels | Motion | VariableBlur
```

## `CaptionStyle`

A reusable set of effects for a shaped line. Use compose to combine them.

```python
CaptionStyle(
    effects: tuple[CaptionEffect, ...],
)
```

### Methods

- `CaptionStyle.draws(self, scene: 'Scene', text: 'str', font: 'str | FontSource', size: 'float', start: 'float', end: 'float', position: 'Vec2', *, brush: 'Brush' = Brush(color=Color(r=255, g=255, b=255, a=255), outline_color=Color(r=0, g=0, b=0, a=255), border=0.0, blur=0.0, shadow=Vec2(x=0.0, y=0.0), shadow_color=Color(r=0, g=0, b=0, a=128), opacity=1.0, filled=True, scale_border=False, extrusion=None, variable_blur=None), gradient: 'DrawGradient | None' = None, box: 'Vec2 | None' = None, colors: 'tuple[Color, Color] | None' = None, stretch: 'float' = 1, baseline: 'bool' = False) -> 'tuple[PathDraw, ...]'` — Register shaders and return draws anchored by the lower left of the ink box.

## `FocusSweep`

Sweep focus along an axis, clockwise angle, radius or distance from a polyline.

Optional keys give elapsed seconds and local boundary coordinates for art-directed timing.

```python
FocusSweep(
    direction: LinearField | CaptionDirection | Literal['radial', 'inward', 'path'] | float = 'left_to_right',
    duration: float = 1,
    blur: float = 6,
    feather: float = 60,
    reverse: bool = False,
    center: Vec2 | None = None,
    path: tuple[Vec2, ...] = (),
    easing: Literal['linear', 'smooth', 'ease_out'] = 'linear',
    keys: tuple[tuple[float, float], ...] = (),
    relative: bool = False,
)
```

### Methods

- `FocusSweep.mask(self, width: 'float', height: 'float') -> 'VariableBlur'` — Build a focus field for a baseline-aligned local box from (0, -height) to (width, 0).

## `InkDevelop`

Develop dense strokes first, then admit fine joins through a soft coverage threshold.

```python
InkDevelop(
    duration: float = 1,
    blur: tuple[float, float] = (4.6, 0),
    threshold: tuple[float, float] = (0.7, 0.64),
    softness: float = 0.245,
    erosion: float = 1,
    irregularity: float = 1,
    grain_scale: float = 1,
    seed: int = 0,
    trim_baseline: bool = False,
)
```

## `OpacityMask`

Move a feathered alpha boundary without translating, tinting or blurring the draw.

```python
OpacityMask(
    field: LinearField = LinearField(direction='left_to_right'),
    start: float = 0,
    duration: float = 1,
    feather: float = 1,
)
```

### Methods

- `OpacityMask.clip(self, scene: 'Scene', bounds: 'tuple[float, float]') -> 'MaterialClip'` — Use projected local bounds and elapsed draw seconds.

## `Stagger`

Schedule arbitrary items by index or by supplied distances, in seconds.

```python
Stagger(
    interval: float = 0.025,
    order: Literal['forward', 'reverse', 'random'] = 'forward',
    seed: int = 0,
)
```

### Methods

- `Stagger.offsets(self, count: 'int', *, distances: 'tuple[float, ...] | None' = None) -> 'tuple[float, ...]'` — Return one delay per item, retaining the input order.

## `ClusterMotion`

Schedule a local motion for each shaped cluster.

The callback receives its index and returns keyframes starting at zero.
Stagger offsets are seconds per cluster or per pixel for distance scheduling.
The combined timeline shrinks uniformly if it would overlap the next motion.

```python
ClusterMotion(
    build: Callable[[int], Motion],
    stagger: Stagger = Stagger(interval=0.025, order='forward', seed=0),
    by_distance: bool = False,
)
```

### Methods

- `ClusterMotion.schedule(self, positions: 'tuple[float, ...]', start: 'float', end: 'float', following: 'Motion | None' = None) -> 'tuple[Motion, ...]'` — Return independent scene-time motions in the original cluster order.

## `compose`

Combine caption effects. Colour materials run in order and glows sit behind the line.

```python
def compose(*effects: 'CaptionEffect') -> 'CaptionStyle'
```

## `Icon`

Built-in count-in artwork drawn independently of a lyric.

```python
Icon(
    kind: CueIcon,
    size: float,
)
```

## `PathMorph`

Morph two filled vector paths over the draw interval on the Hook clock.

Pair closed contours in declaration order. Lines and cubic curves may have
different segment counts. Missing contours grow from or shrink to the last
anchor. The default easing is Manim’s normalized sigmoid.

```python
PathMorph(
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

- `PathMorph.to_portable(self, source_name: 'str', target_name: 'str') -> 'dict[str, object]'` — Serialize the morph using its registered endpoint paths.

## `StippleMotif`

A silhouette and the duration of its outgoing transition.

```python
StippleMotif(
    shape: str | VectorPath | Icon,
    start: float,
    end: float,
    color: Color = Color(r=236, g=231, b=221, a=255),
    accent: Color | None = None,
    accent_shape: str | VectorPath | Icon | None = None,
    transition: float = 0.85,
    position: Vec2 = Vec2(x=0.0, y=0.0),
    scale: Vec2 = Vec2(x=1.0, y=1.0),
    rotation: float = 0.0,
)
```

## `StippleVignette`

A continuous particle field that morphs between ordered, non-overlapping silhouettes.

```python
StippleVignette(
    motifs: tuple[StippleMotif, ...],
    position: Vec2 = Vec2(x=0.0, y=0.0),
    scale: Vec2 = Vec2(x=1.0, y=1.0),
    rotation: float = 0.0,
    dots: int = 420,
    ambient_dots: int = 72,
    ambient_region: Rect | None = None,
    ambient_color: Color | None = None,
    dot_size: float = 1.0,
    breath_bpm: float | None = 120.0,
    breath_amplitude: float = 0.018,
    seed: int = 0,
    fade_in: float = 0.35,
    fade_out: float = 0.35,
    particle_shape: VectorPath | None = None,
)
```

### Methods

- `StippleVignette.to_portable(self, resolve_shape: 'Callable[[str | VectorPath], str]') -> 'dict[str, object]'` — Serialize the vignette stage using a caller-supplied path registrar.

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
def compile_hook(scene: 'kara_templater.Scene | Mapping[str, object]', *, fonts: 'Sequence[FontSource | bytes | tuple[bytes, int]]' = (), max_bytes: 'int | None' = None) -> 'bytes'
```

## `wasm_assets_dir`

Return the directory containing the bundled `kara_core.wasm` and `wrapper.mjs`.

Prefers the packaged `kara_templater/wasm/` directory installed with the wheel,
falling back to `build/wasm/` in a source checkout built with `tools.build_wasm`.

```python
def wasm_assets_dir() -> 'Path'
```
