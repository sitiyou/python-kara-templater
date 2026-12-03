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
)
```

### Methods

- `Document.from_lyrics(lines: 'Sequence[LyricSource]', *, width: 'int' = 1920, height: 'int' = 1080, bpm: 'float | None' = None) -> 'Document'` — Create a document purely from structured in-memory lyric lines.
- `Document.load(path: 'str | Path', *, bpm: 'float | None' = None) -> 'Document'` — Load and parse an ASS file from disk.
- `Document.parse(text: 'str', *, bpm: 'float | None' = None) -> 'Document'` — Parse an ASS document string using the Rust parser.
- `Document.to_portable(self) -> 'object'` — Encode the document into the portable_scene track source format.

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
    cues: tuple[LyricCue, ...] = (),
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
)
```

### Methods

- `LyricSegment.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `LyricCue`

Cue marker on a structured lyric line with independent placement by default.

```python
LyricCue(
    id: str,
    preset: str,
    offset: int = 0,
    placement: str = 'independent',
)
```

### Methods

- `LyricCue.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `SourceFilter`

Select a subset of events/lines for a Track.

```python
SourceFilter(
    styles: tuple[str, ...] = (),
    actors: tuple[str, ...] = (),
    effects: tuple[str, ...] = (),
    chapters: tuple[str, ...] = (),
)
```

### Methods

- `SourceFilter.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.
