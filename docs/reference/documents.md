# ASS Input & Structured Lyrics

## `Document`

Read-only ASS document and/or structured lyric source collection.

```python
Document(
    *,
    raw_ass: str = '',
    width: int = 1920,
    height: int = 1080,
    styles: Sequence[AssStyle] = (),
    events: Sequence[AssEvent] = (),
    lyric_sources: Sequence[LyricSource] = (),
    bpm: float | None = None,
    channel_colors: Mapping[int, Color] | None = None,
)
```

### Methods

- `Document.from_lyrics(lines: 'Sequence[LyricSource]', *, width: 'int' = 1920, height: 'int' = 1080, bpm: 'float | None' = None, channel_colors: 'Mapping[int, Color] | None' = None) -> 'Document'` — Create a document purely from structured in-memory lyric lines.
- `Document.load(path: 'str | Path', *, bpm: 'float | None' = None) -> 'Document'` — Load and parse an ASS file from disk.
- `Document.parse(text: 'str', *, bpm: 'float | None' = None) -> 'Document'` — Parse an ASS document string using the Rust parser.
- `Document.to_portable(self) -> 'object'` — Encode the document into the portable_scene track source format.
- `Document.with_chapter_starts(self, starts: 'Mapping[str, str]') -> 'Document'` — Copy with chapters assigned from the given line IDs in lyric source order.

## `AssStyle`

Read-only ASS `[V4+ Styles]` entry.

```python
AssStyle(
    name: str,
    fontname: str,
    fontsize: float,
    bold: bool = False,
    italic: bool = False,
    outline: float = 0.0,
    shadow: float = 0.0,
    alignment: int = 2,
    margin_l: int = 0,
    margin_r: int = 0,
    margin_v: int = 0,
)
```

## `AssEvent`

Read-only ASS `[Events]` line.

```python
AssEvent(
    index: int,
    kind: str,
    layer: int,
    start: float,
    end: float,
    style: str,
    actor: str,
    effect: str,
    text: str,
    record_index: int | None = None,
)
```

## `LyricSource`

Programmatic full-precision timed lyric line (no ASS quantization).

```python
LyricSource(
    id: str,
    start: float,
    end: float,
    text: str,
    units: tuple[LyricUnit, ...],
    style: str = 'Default',
    actor: str = '',
    effect: str = '',
    chapter: str | None = None,
    midi_channel: int | None = None,
)
```

### Methods

- `LyricSource.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `LyricUnit`

Character slice `[start, end)` of a structured lyric line with timed segments.

```python
LyricUnit(
    start: int,
    end: int,
    segments: tuple[LyricSegment, ...],
    repeat: bool = False,
)
```

### Methods

- `LyricUnit.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `LyricSegment`

One timed segment inside a structured lyric unit, with optional ruby reading.

```python
LyricSegment(
    start: float,
    end: float,
    reading: str | None = None,
    mode: str = 'join',
    color_channel: int | None = None,
    midi_channel: int | None = None,
)
```

### Methods

- `LyricSegment.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `LyricCue`

Bind a named count-in preset to a line through `Track.line_cues`.

```python
LyricCue(
    id: str,
    preset: str,
    offset: int = 0,
    placement: Literal['inline', 'independent'] = 'independent',
)
```

### Methods

- `LyricCue.to_portable(self) -> dict[str, object]` — Serialize the track's count-in assignment.

## `CueIcon`

```python
CueIcon = Literal['circle', 'star', 'sparkle', 'diamond', 'heart', 'petal', 'crescent', 'leaf', 'bolt', 'note8', 'note16', 'notepair']
```

## `CuePath`

A unit-scale count-in symbol registered with Scene.register_path.

```python
CuePath(
    name: str,
)
```

## `CuePlacement`

```python
CuePlacement = Literal['inline', 'independent']
```

## `CuePreset`

```python
CuePreset = CountInClock | SignalCue | WipeCue | StepWipeCue | TextCue | BarsCue | VolumeCue
```

## `SignalCue`

Extinguish one lamp at each countdown step.

```python
SignalCue(
    *,
    steps: int = 3,
    step_duration_hint: float = 1.0,
    end_offset: float = 0.0,
    gap: float | None = None,
    position: kara_templater.types.Vec2 | None = None,
    line_edge: Literal['above', 'below'] | None = None,
    keep_space: bool = True,
    before: kara_templater.types.Color | None = None,
    after: kara_templater.types.Color | None = None,
    outline_color: kara_templater.types.Color | None = None,
    shape: Literal['circle', 'star', 'sparkle', 'diamond', 'heart', 'petal', 'crescent', 'leaf', 'bolt', 'note8', 'note16', 'notepair'] | kara_templater.cues.CuePath = 'circle',
    size: float | None = None,
    size_ratio: float = 1.0,
    spacing: float | None = None,
    direction: Literal['left_to_right', 'right_to_left'] = 'left_to_right',
    border: float | None = None,
    role_size: float | None = None,
    transition: float = 0.67,
    edge_brightness: float = 0.6,
    slide: kara_templater.types.Vec2 | None = None,
)
```

### Methods

- `SignalCue.to_portable(self) -> dict[str, object]` — Serialize the preset for desktop or browser compilation.

## `WipeCue`

Fill a row of count-in icons over successive steps.

```python
WipeCue(
    *,
    steps: int = 3,
    step_duration_hint: float = 1.0,
    end_offset: float = 0.0,
    gap: float | None = None,
    position: kara_templater.types.Vec2 | None = None,
    line_edge: Literal['above', 'below'] | None = None,
    keep_space: bool = True,
    before: kara_templater.types.Color | None = None,
    after: kara_templater.types.Color | None = None,
    outline_color: kara_templater.types.Color | None = None,
    shape: Literal['circle', 'star', 'sparkle', 'diamond', 'heart', 'petal', 'crescent', 'leaf', 'bolt', 'note8', 'note16', 'notepair'] | kara_templater.cues.CuePath = 'circle',
    size: float | None = None,
    size_ratio: float = 1.0,
    spacing: float | None = None,
    direction: Literal['left_to_right', 'right_to_left', 'top_to_bottom', 'bottom_to_top'] = 'left_to_right',
    progress: Literal['continuous', 'stepped'] = 'continuous',
    count: int | None = None,
    borders: kara_templater.types.Vec2 | None = None,
    ink: kara_templater.types.Rect | None = None,
)
```

### Methods

- `WipeCue.to_portable(self) -> dict[str, object]` — Serialize the preset for desktop or browser compilation.

## `StepWipeCue`

Wipe one vector symbol per step, retaining completed symbols until the countdown ends.

```python
StepWipeCue(
    *,
    steps: int = 3,
    step_duration_hint: float = 1.0,
    end_offset: float = 0.0,
    gap: float | None = None,
    position: kara_templater.types.Vec2 | None = None,
    line_edge: Literal['above', 'below'] | None = None,
    keep_space: bool = True,
    before: kara_templater.types.Color | None = None,
    after: kara_templater.types.Color | None = None,
    outline_color: kara_templater.types.Color | None = None,
    shape: kara_templater.cues.CuePath,
    size: float,
    advance: float,
    reserve: kara_templater.types.Vec2,
    offset: kara_templater.types.Vec2 = Vec2(x=0.0, y=0.0),
    feather: float = 0.0,
)
```

### Methods

- `StepWipeCue.to_portable(self) -> dict[str, object]` — Serialize the slot, symbol and brush geometry for the step wipes.

## `TextCue`

Show one text label per step, counting down from the step count by default.

```python
TextCue(
    *,
    steps: int = 3,
    step_duration_hint: float = 1.0,
    end_offset: float = 0.0,
    gap: float | None = None,
    position: kara_templater.types.Vec2 | None = None,
    line_edge: Literal['above', 'below'] | None = None,
    keep_space: bool = True,
    before: kara_templater.types.Color | None = None,
    after: kara_templater.types.Color | None = None,
    outline_color: kara_templater.types.Color | None = None,
    labels: tuple[str, ...] | None = None,
    font_size: float | None = None,
    fonts: tuple[int, ...] | None = None,
)
```

### Methods

- `TextCue.to_portable(self) -> dict[str, object]` — Serialize the preset for desktop or browser compilation.

## `BarsCue`

Remove one bar at each step from a descending row of bars.

```python
BarsCue(
    *,
    steps: int = 3,
    step_duration_hint: float = 1.0,
    end_offset: float = 0.0,
    gap: float | None = None,
    position: kara_templater.types.Vec2 | None = None,
    line_edge: Literal['above', 'below'] | None = None,
    keep_space: bool = True,
    before: kara_templater.types.Color | None = None,
    after: kara_templater.types.Color | None = None,
    outline_color: kara_templater.types.Color | None = None,
    width: float | None = None,
    height: float | None = None,
    border: float | None = None,
    right_to_left: bool = False,
)
```

### Methods

- `BarsCue.to_portable(self) -> dict[str, object]` — Serialize the preset for desktop or browser compilation.

## `VolumeCue`

Pulse a row of columns as they fill with the sung color.

```python
VolumeCue(
    *,
    steps: int = 3,
    step_duration_hint: float = 1.0,
    end_offset: float = 0.0,
    gap: float | None = None,
    position: kara_templater.types.Vec2 | None = None,
    line_edge: Literal['above', 'below'] | None = None,
    keep_space: bool = True,
    before: kara_templater.types.Color | None = None,
    after: kara_templater.types.Color | None = None,
    outline_color: kara_templater.types.Color | None = None,
    height: float | None = None,
    border: float | None = None,
    size_ratio: float = 1.0,
    column_width_ratio: float = 0.25,
    ratio: float = 3.0,
    spacing: float = 0.0,
    align: Literal['top', 'center', 'bottom'] = 'center',
    count: int = 4,
    transition: float = 0.67,
)
```

### Methods

- `VolumeCue.to_portable(self) -> dict[str, object]` — Serialize the preset for desktop or browser compilation.

## `ChapterCue`

Place a count-in before each chapter's first line or its line count-in.

```python
ChapterCue(
    preset: kara_templater.cues.CountInClock | kara_templater.cues.SignalCue | kara_templater.cues.WipeCue | kara_templater.cues.StepWipeCue | kara_templater.cues.TextCue | kara_templater.cues.BarsCue | kara_templater.cues.VolumeCue,
    placement: Literal['inline', 'independent'] | None = None,
    chapters: tuple[str, ...] | None = None,
    start_with_cue: bool = False,
)
```

### Methods

- `ChapterCue.to_portable(self) -> dict[str, object]` — Serialize the chapter's preset, placement, and entrance policy.

## `CountInClock`

Resolve step times for independently placed custom count-in artwork.

```python
CountInClock(
    *,
    steps: int = 3,
    step_duration_hint: float = 1.0,
    end_offset: float = 0.0,
)
```

### Methods

- `CountInClock.to_portable(self) -> dict[str, object]` — Serialize a count-in that only supplies timing.

## `SourceFilter`

Select a subset of events/lines for a Track.

```python
SourceFilter(
    styles: tuple[str, ...] = (),
    actors: tuple[str, ...] = (),
    effects: tuple[str, ...] = (),
    chapters: tuple[str, ...] = (),
    midi_channels: tuple[int, ...] = (),
    exclude_midi_channels: tuple[int, ...] = (),
)
```

### Methods

- `SourceFilter.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.
