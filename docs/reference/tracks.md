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
    sung_accents: tuple[SungAccent, ...] = (),
    effects: tuple[LyricEffect, ...] = (),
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

## `SungAccent`

Override the sung fill and outline on a line. Ranges are half-open Unicode character offsets in the body and concatenated displayed ruby.

```python
SungAccent(
    line: str,
    color: Color,
    outline_color: Color,
    body: tuple[int, int] | None = None,
    ruby: tuple[int, int] | None = None,
)
```

### Methods

- `SungAccent.to_portable(self) -> 'dict[str, object]'` — Serialize the selected spans and their sung paint.

## `LyricSpan`

A literal phrase on one lyric line. Occurrences are numbered from one.

```python
LyricSpan(
    line: str,
    phrase: str,
    occurrence: int | None = None,
)
```

### Methods

- `LyricSpan.text(line: 'str', phrase: 'str', *, occurrence: 'int | None' = None) -> 'LyricSpan'` — Select a unique phrase, or a numbered match when the phrase repeats.

## `LyricEffect`

Style measured glyphs, including their readings. Motion times are onset-relative seconds.

```python
LyricEffect(
    span: LyricSpan,
    material: MaterialClip | None = None,
    motion: Motion | None = None,
    clock: Literal['syllable', 'span'] = 'syllable',
    target: Literal['both', 'body', 'ruby'] = 'both',
    fragments: tuple[LyricFragment, ...] = (),
)
```

### Methods

- `LyricEffect.to_portable(self) -> 'dict[str, object]'` — Encode the selection and its effects for native or browser compilation.

## `LyricFragment`

A copy of the selected ink with an all-plane shader mask and local motion.

```python
LyricFragment(
    mask: MaterialClip,
    motion: Motion,
)
```

### Methods

- `LyricFragment.to_portable(self) -> 'dict[str, object]'` — Encode the mask and motion relative to the selected singing onset.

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
