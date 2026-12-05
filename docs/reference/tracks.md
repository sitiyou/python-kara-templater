# Tracks & Karaoke Highlights

## `Track`

Vocal lyric track. The body em defaults to 72 canvas pixels and the ruby em to half the body size.

```python
Track(
    source: Document | Sequence[LyricSource] | str | Mapping[str, object],
    size: float = 72.0,
    font: str | FontSpec | None = None,
    ruby_font: str | FontSpec | None = None,
    ruby_size: float | None = None,
    ruby_border: float | None = None,
    ruby_bold: bool | None = None,
    ruby_italic: bool | None = None,
    bold: bool = False,
    italic: bool = False,
    border: float = 2.0,
    spacing: float = 0.0,
    vertical: bool = False,
    right_to_left: bool = False,
    palt: bool = False,
    rows: int | None = None,
    anchor: Literal['top', 'center', 'bottom'] = 'bottom',
    region: Rect | None = None,
    lane_gap: float = 0.3,
    preview: float = 5.0,
    tail: float | None = None,
    color: Color = Color(r=255, g=255, b=255, a=255),
    ruby_color: Color | None = None,
    outline_color: Color = Color(r=0, g=0, b=0, a=255),
    ruby_outline_color: Color | None = None,
    blur: float = 0.0,
    shadow: Vec2 = Vec2(x=0.0, y=0.0),
    ruby_shadow: Vec2 | None = None,
    shadow_color: Color = Color(r=0, g=0, b=0, a=128),
    highlight: Highlight | None = None,
    gradient: Gradient | None = None,
    after_gradient: Gradient | None = None,
    glow: Glow | None = None,
    after_glow: Glow | None = None,
    blend_glow: bool = True,
    secondary_outline: SecondaryOutline | None = None,
    after_secondary_outline: SecondaryOutline | None = None,
    transitions: TransitionPreset | None = None,
    select: SourceFilter | None = None,
    bpm: float | None = None,
    fonts: tuple[int, ...] | None = None,
    ruby_fonts: tuple[int, ...] = (),
    include_targets: bool = False,
    cues: Mapping[str, Mapping[str, object]] | None = None,
    particles: Mapping[str, object] | None = None,
    section_gap: float = 4.0,
    effects: tuple[LyricEffect, ...] = (),
    replacements: tuple[LyricReplacement, ...] = (),
    row_policy: Literal['pages', 'strict', 'available'] = 'pages',
    row_alignment: Literal['left', 'center', 'right', 'alternating'] | None = None,
    row_gap: float | None = None,
    ruby_gap: float | None = None,
    reserved_border: float | None = None,
    row_offsets: tuple[Vec2, ...] = (),
    bottom_align_rows: bool = False,
)
```

### Methods

- `Track.to_portable(self, *, width: 'int' = 1920, height: 'int' = 1080) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `LyricSpan`

Select shaped text on a track, chapter, or line. Phrase occurrences start at one.

```python
LyricSpan(
    line: str | None = None,
    phrase: str | None = None,
    occurrence: int | Literal['all'] | None = None,
    bounds: tuple[int, int] | None = None,
    reading: str | None = None,
    reading_occurrence: int | Literal['all'] | None = None,
    chapter: str | None = None,
    boundary: Literal['strict', 'expand'] = 'strict',
)
```

### Methods

- `LyricSpan.slice(self, start: 'int', end: 'int') -> 'LyricSpan'` — Select a half-open Unicode range relative to this body phrase or line.
- `LyricSpan.text(line: 'str', phrase: 'str', *, occurrence: "int | Literal['all'] | None" = None, boundary: "Literal['strict', 'expand']" = 'strict') -> 'LyricSpan'` — Select a unique phrase, a numbered occurrence or all non-overlapping matches.
- `LyricSpan.to_portable(self) -> 'dict[str, object]'`
- `LyricSpan.with_reading(self, phrase: 'str', *, occurrence: "int | Literal['all'] | None" = None) -> 'LyricSpan'` — Restrict the reading selection to a phrase within the selected units.

## `LyricEffect`

Apply paint, motion or fragments to selected cells. Times are seconds from the chosen clock.

```python
LyricEffect(
    span: LyricSpan,
    material: MaterialClip | None = None,
    motion: Motion | None = None,
    clock: Literal['syllable', 'span', 'release', 'display'] = 'syllable',
    target: Literal['both', 'body', 'ruby'] = 'both',
    fragments: tuple[LyricFragment, ...] = (),
    sung_fill: Color | None = None,
    sung_outline: Color | None = None,
    relative_to: LyricSpan | None = None,
    clock_offset: float = 0.0,
    binding: str | None = None,
    mode: Literal['add', 'replace', 'remove'] = 'add',
)
```

### Methods

- `LyricEffect.to_portable(self) -> 'dict[str, object]'` — Encode the selection and its effects for native or browser compilation.

## `FragmentClip`

Keep the half-open interval of a glyph's local projection onto a normal.

```python
FragmentClip(
    normal: Vec2,
    minimum: float | None = None,
    maximum: float | None = None,
    origin: Vec2 = Vec2(x=0.0, y=0.0),
)
```

### Methods

- `FragmentClip.to_portable(self) -> 'dict[str, object]'` — Encode the local dot-product clip for a lyric fragment.

## `LyricFragment`

Move a piece of the selected ink with a geometric clip or all-plane shader mask.

```python
LyricFragment(
    mask: MaterialClip | None,
    motion: Motion,
    clip: FragmentClip | None = None,
)
```

### Methods

- `LyricFragment.to_portable(self) -> 'dict[str, object]'` — Encode the clipping and motion relative to the selected singing onset.

## `LyricReplacement`

Show a new word in a measured lyric slot for part of the line's display interval.

The offset and duration use seconds. A slot fits the replacement to the source
width. Reflow keeps its natural width and shifts subsequent text and readings.
An empty string hides the selection. The replacement inherits the host's sung paint, or accepts its own Brush.

```python
LyricReplacement(
    span: LyricSpan,
    text: str,
    at: Literal['onset', 'release', 'display'] = 'onset',
    offset: float = 0.0,
    duration: float | None = None,
    layout: Literal['slot', 'reflow'] = 'slot',
    relative_to: LyricSpan | None = None,
    motion: Motion | None = None,
    brush: Brush | None = None,
)
```

### Methods

- `LyricReplacement.to_portable(self) -> 'dict[str, object]'`

## `WipeHighlight`

Continuous karaoke wipe highlight with optional feather, tilt, scanline, and pulse.

```python
WipeHighlight(
    color: Color,
    ruby_color: Color | None = None,
    outline_color: Color | None = None,
    ruby_outline_color: Color | None = None,
    feather: float | LengthExpr = 0.0,
    ruby_feather: float | LengthExpr | None = None,
    angle: float | None = None,
    reverse: bool | None = None,
    reading_units: bool = False,
    edge_duration: float = 0.02,
    pulse: Literal['utopia', 'zoom'] | None = None,
    curve_level: int = 1,
    scanline: Scanline | None = None,
)
```

### Methods

- `WipeHighlight.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wipe wire format.

## `SwitchHighlight`

Instant color-switch karaoke highlight on syllable onset.

```python
SwitchHighlight(
    color: Color,
    ruby_color: Color | None = None,
    outline_color: Color | None = None,
    ruby_outline_color: Color | None = None,
)
```

### Methods

- `SwitchHighlight.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `Highlight`

```python
Highlight = SwitchHighlight | WipeHighlight
```

## `Scanline`

Glowing scanline sweep attached to a WipeHighlight.

```python
Scanline(
    color: Color = Color(r=255, g=255, b=255, a=255),
    width: float | LengthExpr | None = None,
    softness: float | LengthExpr | None = None,
    strength: float = 1.0,
    reading_only: bool = False,
)
```

### Methods

- `Scanline.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene scanline wire format.
