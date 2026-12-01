# Tracks & Karaoke Highlights

## `Track`

Declarative vocal lyric track compiled natively by Rust portable_scene.

```python
class Track:
    source: Union
    size: float
    font: Union
    ruby_font: Union
    ruby_size: Union
    ruby_border: Union
    ruby_bold: Union
    ruby_italic: Union
    bold: bool
    italic: bool
    border: float
    spacing: float
    vertical: bool
    right_to_left: bool
    palt: bool
    rows: Union
    anchor: Literal
    region: Union
    lane_gap: float
    preview: float
    tail: Union
    color: Color
    ruby_color: Union
    outline_color: Color
    ruby_outline_color: Union
    blur: float
    shadow: Vec2
    ruby_shadow: Union
    shadow_color: Color
    highlight: Union
    gradient: Union
    after_gradient: Union
    glow: Union
    after_glow: Union
    blend_glow: bool
    secondary_outline: Union
    after_secondary_outline: Union
    transitions: Union
    select: Union
    bpm: Union
    fonts: Union
    ruby_fonts: tuple
    include_targets: bool
    cues: Union
    particles: Union
```

### Methods

- `Track.to_portable(self, *, width: 'int' = 1920, height: 'int' = 1080) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `WipeHighlight`

Continuous karaoke wipe highlight with optional feather, tilt, scanline, and pulse.

```python
class WipeHighlight:
    color: Color
    ruby_color: Union
    outline_color: Union
    ruby_outline_color: Union
    feather: Union
    ruby_feather: Union
    angle: Union
    reverse: Union
    reading_units: bool
    edge_duration: float
    pulse: Union
    curve_level: int
    scanline: Union
```

### Methods

- `WipeHighlight.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wipe wire format.

## `SwitchHighlight`

Instant color-switch karaoke highlight on syllable onset.

```python
class SwitchHighlight:
    color: Color
    ruby_color: Union
    outline_color: Union
    ruby_outline_color: Union
```

### Methods

- `SwitchHighlight.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `Highlight`

Represent a union type

E.g. for int | str

```python
Highlight = kara_templater.track.SwitchHighlight | kara_templater.track.WipeHighlight
```

## `Scanline`

Glowing scanline sweep attached to a WipeHighlight.

```python
class Scanline:
    color: Color
    width: Union
    softness: Union
    strength: float
    reading_only: bool
```

### Methods

- `Scanline.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene scanline wire format.
