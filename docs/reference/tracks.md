# Tracks & Karaoke Highlights

## `Track`

Vocal lyric track with an optional scene-unique ID.

The body em defaults to 72 canvas pixels and the ruby em to half the body size.
Pass all options after the lyric source by keyword.

Set `shadow` to an X/Y offset in canvas pixels. A zero offset hides the shadow.
The track's `blur` applies to the fill, outline and shadow. See
[Add a soft lyric shadow](../guides/karaoke-effects.md#add-a-soft-lyric-shadow)
for a separate shadow layer.

```python
Track(
    source: Document | Sequence[LyricSource] | str,
    *,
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
    rows: int = 2,
    anchor: Anchor = 'bottom',
    region: Rect | None = None,
    lane_gap: float = 0.3,
    preview: float = 5.0,
    tail: float | None = None,
    color: Color = Color(r=255, g=255, b=255, a=255),
    ruby_color: Color | None = None,
    outline_color: Color = Color(r=0, g=0, b=0, a=255),
    ruby_outline_color: Color | None = None,
    blur: float = 0.0,
    variable_blur: VariableBlur | None = None,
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
    cues: Mapping[str, kara_templater.CuePreset] | None = None,
    chapter_cue: kara_templater.ChapterCue | None = None,
    particles: ParticlePreset | None = None,
    effects: tuple[LyricEffect, ...] = (),
    bindings: tuple[kara_templater.GlyphBinding | kara_templater.SweepBinding, ...] = (),
    replacements: tuple[LyricReplacement, ...] = (),
    wipes: tuple[LyricWipe, ...] = (),
    channel_styles: Mapping[int, ChannelStyle] | None = None,
    align: Alignment | None = None,
    row_step: float | None = None,
    row_reference: Literal['baseline', 'top'] = 'baseline',
    row_offsets: Mapping[int, Vec2] | None = None,
    reset_on_chapter: bool = True,
    center_unpaired_last_line: bool = True,
    line_placements: Mapping[str, TrackRow | SoloLine] | None = None,
    row_continuity: RowContinuity | None = None,
    row_fit: RowFit | None = None,
    ruby_gap: float | None = None,
    reserved_border: float | None = None,
    space_width_percent: int | None = None,
    min_outline_gap: float | None = None,
    symbols: Mapping[str, LyricSymbol] | None = None,
    stroke_flash: bool = False,
    id: str | None = None,
    layout_role: Literal['vocal', 'overlay'] = 'vocal',
    line_cues: Mapping[str, tuple[LyricCue, ...]] | None = None,
)
```

### Methods

- `Track.to_portable(self, *, width: 'int' = 1920, height: 'int' = 1080) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.
- `Track.with_line_placement(self, lines: 'str | Sequence[str]', placement: 'TrackRow | SoloLine') -> 'Track'` — Replace the placement override for one or more source line IDs.

## `TrackRow`

Override a line's slot or alignment, or start a new row section.

```python
TrackRow(
    row: int | None = None,
    align: Alignment | None = None,
    offset: Vec2 = Vec2(x=0.0, y=0.0),
    start_section: bool = False,
)
```

### Methods

- `TrackRow.to_portable(self) -> 'dict[str, object]'` — Serialize a placement that stays in the track's rows.

## `SoloLine`

Place a single lyric independently, centered in its region by default.

```python
SoloLine(
    anchor: Anchor = 'center',
    align: Alignment = 'center',
    region: Rect | None = None,
)
```

### Methods

- `SoloLine.to_portable(self) -> 'dict[str, object]'` — Serialize a placement that leaves the track's row cycle untouched.

## `RowContinuity`

Join handoffs within a section and hold its remaining rows through the close.

```python
RowContinuity(
    chapters: tuple[str, ...] | None = None,
    hold_unpaired_rows: bool = True,
)
```

### Methods

- `RowContinuity.to_portable(self) -> 'dict[str, object]'` — Serialize the selected chapters and closing-row policy.

## `RowFit`

Balance alternating pairs horizontally and fit their clearance to visible neighbors.

```python
RowFit(
    balance: bool = True,
    clearance: float | LengthExpr | None = None,
)
```

### Methods

- `RowFit.to_portable(self) -> 'dict[str, object]'` — Request a fit based on the measured two-row layout.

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

## `LyricSymbol`

Draw a vector glyph in place of a timed lyric character.

```python
LyricSymbol(
    path: VectorPath,
    advance: float = 1.0,
    size: float | None = None,
)
```

### Methods

- `LyricSymbol.to_portable(self) -> 'dict[str, object]'` — Serialize the glyph, with its path and advance in em units.

## `LyricWipe`

Sweep a selected phrase with its own scene time and paint channel.

```python
LyricWipe(
    span: LyricSpan,
    start: float,
    end: float,
    color: Color,
    target: Literal['fill', 'outline'] = 'fill',
)
```

### Methods

- `LyricWipe.to_portable(self) -> 'dict[str, object]'` — Serialize an independent lyric sweep.

## `ChannelStyle`

Override the sung paint for a lyric color channel.

```python
ChannelStyle(
    sung_fill: Color | None = None,
    sung_outline: Color | None = None,
    ruby_sung_fill: Color | None = None,
    ruby_sung_outline: Color | None = None,
)
```

### Methods

- `ChannelStyle.to_portable(self) -> 'dict[str, int]'` — Serialize the paint fields explicitly set for this channel.

## `ParticlePreset`

Emit a particle effect on note attacks with optional lifetime reservation.

```python
ParticlePreset(
    kind: Literal['none', 'ripple', 'twinkle', 'twinkle_classic', 'note', 'petal', 'snow', 'snow_solid'] = 'none',
    size: float = 0.4,
    rate: float | None = None,
    seed: int | None = None,
    max_particles: int = 512,
    colors: tuple[kara_templater.types.Color, ...] | None = None,
    reserve_lifetime: bool = False,
)
```

### Methods

- `ParticlePreset.to_portable(self) -> dict[str, object]` — Serialize the effect and its occupancy request for the scene compiler.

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
    reflow_duration: float = 0.0,
    relative_to: LyricSpan | None = None,
    motion: Motion | None = None,
    brush: Brush | None = None,
    materials: tuple[MaterialClip, ...] = (),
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
    pacing: Literal['continuous', 'notes', 'readings'] = 'continuous',
    edge_duration: float = 0.02,
    pulse: Literal['utopia', 'zoom'] | ScalePulse | None = None,
    curve_level: int = 1,
    scanline: Scanline | None = None,
    front_color: Color | None = None,
    wake: StippleWake | None = None,
    dissolve: StippleDissolve | None = None,
)
```

### Methods

- `WipeHighlight.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wipe wire format.

## `ContourHighlight`

Color body and ruby glyphs progressively along their outlines.

The fill takes its timing from the nearest contour point. Sung color remains
visible after the sweep. Add a Scanline to light the moving front. Ruby uses
its own timing for the fill and the band.

```python
ContourHighlight(
    color: Color,
    scanline: Scanline | None = None,
)
```

### Methods

- `ContourHighlight.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust contour highlight wire format.

## `ScalePulse`

Scale a lyric glyph around its center within its sung interval.

```python
ScalePulse(
    peak: float = 1.1,
    peak_at: float = 0.5,
)
```

### Methods

- `ScalePulse.to_portable(self) -> 'dict[str, object]'` — Serialize the peak scale and its fractional position within the note.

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
Highlight = SwitchHighlight | WipeHighlight | ContourHighlight
```

## `Scanline`

Luminous band on a WipeHighlight or ContourHighlight.

Width and softness can use script pixels or relative lengths. The band's
width follows the sweep direction or the local contour. Reading-only
scanlines use the body on units without a complete reading.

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

## `StippleDissolve`

Peel swept glyphs into drifting particles after a delay in scene seconds.

```python
StippleDissolve(
    delay: float = 0.22,
    feather: float = 0.14,
    colors: tuple[Color, ...] = (),
    density: float = 1.0,
    drift: Vec2 = Vec2(x=52.0, y=-76.0),
    spread: float = 1.0,
    lifetime: float = 1.1,
    size: float = 1.0,
    seed: int = 0,
    include_ruby: bool = True,
    particle_shape: VectorPath | None = None,
)
```

### Methods

- `StippleDissolve.at(self, start: 'float', *, duration: 'float | None' = None) -> 'kara_templater.Animation'` — Peel the whole glyph at start, using duration or feather. Only a wipe uses delay.
- `StippleDissolve.during(self, interval: 'kara_templater.Interval') -> 'kara_templater.Animation'` — Peel the whole glyph over an interval. Particles keep their own lifetime.
- `StippleDissolve.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene stipple dissolve wire format.

## `StippleWake`

Particles emitted where the moving wipe front crosses each glyph.

```python
StippleWake(
    colors: tuple[Color, ...] = (),
    density: float = 1.0,
    spread: float = 1.0,
    lifetime: float = 0.55,
    size: float = 1.0,
    seed: int = 0,
    include_ruby: bool = True,
    particle_shape: VectorPath | None = None,
)
```

### Methods

- `StippleWake.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene stipple wake wire format.
