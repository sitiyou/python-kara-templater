# ASS Input & Structured Lyrics

## `Document`

Read-only ASS document and/or structured lyric source collection.

### Methods

- `Document.from_lyrics(lines: 'Sequence[LyricSource]', *, width: 'int' = 1920, height: 'int' = 1080, bpm: 'float | None' = None) -> 'Document'` — Create a document purely from structured in-memory lyric lines.
- `Document.load(path: 'str | Path', *, bpm: 'float | None' = None) -> 'Document'` — Load and parse an ASS file from disk.
- `Document.parse(text: 'str', *, bpm: 'float | None' = None) -> 'Document'` — Parse an ASS document string using the Rust parser.
- `Document.to_portable(self) -> 'object'` — Encode the document into the portable_scene track source format.

## `AssStyle`

Read-only ASS `[V4+ Styles]` entry.

```python
class AssStyle:
    name: str
    fontname: str
    fontsize: float
    bold: bool
    italic: bool
    outline: float
    shadow: float
    alignment: int
    margin_l: int
    margin_r: int
    margin_v: int
```

## `AssEvent`

Read-only ASS `[Events]` line.

```python
class AssEvent:
    index: int
    kind: str
    layer: int
    start: float
    end: float
    style: str
    actor: str
    effect: str
    text: str
```

## `LyricSource`

Programmatic full-precision timed lyric line (no ASS quantization).

```python
class LyricSource:
    id: str
    start: float
    end: float
    text: str
    units: tuple
    style: str
    actor: str
    effect: str
    chapter: Union
    cues: tuple
```

### Methods

- `LyricSource.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `LyricUnit`

Character slice `[start, end)` of a structured lyric line with timed segments.

```python
class LyricUnit:
    start: int
    end: int
    segments: tuple
    repeat: bool
```

### Methods

- `LyricUnit.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `LyricSegment`

One timed segment inside a structured lyric unit, with optional ruby reading.

```python
class LyricSegment:
    start: float
    end: float
    reading: Union
    mode: str
```

### Methods

- `LyricSegment.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `LyricCue`

Inline cue marker attached to a structured lyric line.

```python
class LyricCue:
    id: str
    preset: str
    offset: int
    placement: str
```

### Methods

- `LyricCue.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `SourceFilter`

Select a subset of events/lines for a Track.

```python
class SourceFilter:
    styles: tuple
    actors: tuple
    effects: tuple
    chapters: tuple
```

### Methods

- `SourceFilter.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.
