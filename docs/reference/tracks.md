# Track authoring

Independent vocal streams, row layout, and built-in karaoke effects assembled into a Scene. Timing, display, and animation clocks use seconds.

Related guides: [Lay out vocal tracks](../guides/tracks.md) · [Built-in karaoke effects](../guides/karaoke-effects.md) · [All public symbols](README.md#symbol-index)

## Contents

**Classes:** [`ComponentCardData`](#componentcarddata) · [`ComponentCatalog`](#componentcatalog) · [`ComponentParameter`](#componentparameter) · [`ComponentParameterData`](#componentparameterdata) · [`ComponentSelection`](#componentselection) · [`EffectComponent`](#effectcomponent) · [`EffectComponentData`](#effectcomponentdata) · [`KaraokeEffects`](#karaokeeffects) · [`KaraokeRows`](#karaokerows) · [`Layout`](#layout) · [`LayoutContext`](#layoutcontext) · [`LineLayoutRequest`](#linelayoutrequest) · [`LyricAnimationContext`](#lyricanimationcontext) · [`LyricEcho`](#lyricecho) · [`LyricLine`](#lyricline) · [`LyricLinePlan`](#lyriclineplan) · [`LyricRule`](#lyricrule) · [`LyricScene`](#lyricscene) · [`LyricSource`](#lyricsource) · [`LyricTarget`](#lyrictarget) · [`Placement`](#placement) · [`ScatterOut`](#scatterout) · [`SourceFilter`](#sourcefilter) · [`TemplateComponent`](#templatecomponent) · [`Track`](#track)

**Functions:** [`build_lyric_scene`](#build_lyric_scene) · [`component_catalog`](#component_catalog) · [`component_preview_resource`](#component_preview_resource) · [`compose_track`](#compose_track) · [`effect_components`](#effect_components) · [`lyric_effects`](#lyric_effects)

**Types & constants:** [`ComponentTarget`](#componenttarget) · [`ComponentValue`](#componentvalue) · [`KaraokeDecoration`](#karaokedecoration) · [`KaraokeEntry`](#karaokeentry) · [`KaraokeExit`](#karaokeexit) · [`KaraokeHighlight`](#karaokehighlight) · [`LyricAnchor`](#lyricanchor) · [`LyricEffect`](#lyriceffect) · [`LyricRole`](#lyricrole)

## ComponentCardData

*TypedDict* · [Source](../../kara_templater/_component_catalog.py#L43)

Preview card metadata with portable media names and a time in seconds.

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required key` |
| `group` | `str` | `required key` |
| `api` | `str` | `required key` |
| `reference` | `str` | `required key` |
| `title` | `str` | `required key` |
| `zh` | `str` | `required key` |
| `details` | `str` | `optional key` |
| `zh_details` | `str` | `optional key` |
| `gallery` | `str` | `optional key` |
| `sampled` | `bool` | `optional key` |
| `ass` | `bool` | `optional key` |
| `start` | `float` | `optional key` |
| `end` | `float` | `optional key` |
| `still` | `float` | `optional key` |
| `live` | `Mapping[str, float]` | `optional key` |
| `poster` | `str` | `optional key` |
| `video` | `str` | `optional key` |
| `start_at` | `float` | `optional key` |

## ComponentCatalog

*TypedDict* · [Source](../../kara_templater/_component_catalog.py#L66)

Versioned JSON catalog of components and preview cards.

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `schema_version` | `int` | `required key` |
| `script_height` | `int` | `required key` |
| `components` | `dict[str, EffectComponentData]` | `required key` |
| `cards` | `dict[str, ComponentCardData]` | `required key` |
| `preferred_cards` | `dict[str, str]` | `required key` |

## ComponentParameter

*dataclass* · [Source](../../kara_templater/components.py#L52)

Control declaration with an optional scalar range and GPU update support.

Colors are six hexadecimal digits. Numeric limits are inclusive.
Real-time controls are opt-in bindings on component instances.

```python
ComponentParameter(
    label: str,
    kind: Literal['number', 'integer', 'color', 'boolean', 'text', 'choice'],
    default: ComponentValue,
    bounds: tuple[float, float] | None = None,
    step: float | None = None,
    unit: str = '',
    choices: tuple[str, ...] = (),
    live: bool = False,
    advanced: bool = False,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `label` | `str` | `required` |
| `kind` | `Literal['number', 'integer', 'color', 'boolean', 'text', 'choice']` | `required` |
| `default` | `ComponentValue` | `required` |
| `bounds` | `tuple[float, float] \| None` | `None` |
| `step` | `float \| None` | `None` |
| `unit` | `str` | `''` |
| `choices` | `tuple[str, ...]` | `()` |
| `live` | `bool` | `False` |
| `advanced` | `bool` | `False` |

### ComponentParameter.resolve

Validate and normalize a submitted value against the declaration.

```python
ComponentParameter.resolve(
    value: ComponentValue,
) -> ComponentValue
```

## ComponentParameterData

*TypedDict* · [Source](../../kara_templater/_component_catalog.py#L18)

JSON representation of an editable parameter declaration.

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `label` | `str` | `required key` |
| `kind` | `str` | `required key` |
| `default` | `ComponentValue` | `required key` |
| `bounds` | `list[float] \| None` | `required key` |
| `step` | `float \| None` | `required key` |
| `unit` | `str` | `required key` |
| `choices` | `list[str]` | `required key` |
| `live` | `bool` | `required key` |
| `advanced` | `bool` | `required key` |

## ComponentSelection

*dataclass* · [Source](../../kara_templater/components.py#L119)

A component configured on one track, with explicit optional input names.

Parameters omitted by the caller use the component defaults. Controls can
narrow and label named inputs. Reusing a name links inputs that have the
same type, value and declaration.

```python
ComponentSelection(
    id: str,
    component: str,
    target: ComponentTarget = 'track',
    values: Mapping[str, ComponentValue] = _HAS_DEFAULT_FACTORY_CLASS(),
    bindings: Mapping[str, str] = _HAS_DEFAULT_FACTORY_CLASS(),
    controls: Mapping[str, PaintControl] = _HAS_DEFAULT_FACTORY_CLASS(),
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required` |
| `component` | `str` | `required` |
| `target` | `ComponentTarget` | `'track'` |
| `values` | `Mapping[str, ComponentValue]` | `dict()` |
| `bindings` | `Mapping[str, str]` | `dict()` |
| `controls` | `Mapping[str, PaintControl]` | `dict()` |

## ComponentTarget

*type alias*

```python
type ComponentTarget = Literal['track', 'body', 'ruby', 'cue_icon']
```

## ComponentValue

*type alias*

```python
type ComponentValue = str | bool | float
```

## EffectComponent

*dataclass* · [Source](../../kara_templater/components.py#L96)

An editable component's slot, permitted targets and parameter controls.

A non-repeatable selection occupies one slot per target. A track-wide
selection overlaps every target. Set slot_parameter to a non-live choice
to allocate a separate slot for each value, such as waiting and sung.

```python
EffectComponent(
    label: str,
    slot: str,
    targets: tuple[ComponentTarget, ...] = ('track',),
    repeatable: bool = False,
    parameters: Mapping[str, ComponentParameter] = _HAS_DEFAULT_FACTORY_CLASS(),
    slot_parameter: str | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `label` | `str` | `required` |
| `slot` | `str` | `required` |
| `targets` | `tuple[ComponentTarget, ...]` | `('track',)` |
| `repeatable` | `bool` | `False` |
| `parameters` | `Mapping[str, ComponentParameter]` | `dict()` |
| `slot_parameter` | `str \| None` | `None` |

## EffectComponentData

*TypedDict* · [Source](../../kara_templater/_component_catalog.py#L32)

JSON representation of one editable effect component.

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `label` | `str` | `required key` |
| `slot` | `str` | `required key` |
| `targets` | `list[ComponentTarget]` | `required key` |
| `slot_parameter` | `str \| None` | `required key` |
| `repeatable` | `bool` | `required key` |
| `parameters` | `dict[str, ComponentParameterData]` | `required key` |

## KaraokeDecoration

*type alias*

```python
type KaraokeDecoration = Literal['none', 'twinkle', 'twinkle_classic', 'note', 'ripple', 'petal', 'snow', 'snow_solid']
```

## KaraokeEffects

*dataclass* · [Source](../../kara_templater/karaoke_effects.py#L603)

Compose entry, timing, exit and ornaments as one Track.effects callable.

All durations are seconds, widths are script pixels; particle_size is a
fraction of the shaped font’s em size. Entry/exit duration includes the
full stagger span. Zero disables that transition. `none` timing retains
ordinary wipe; `no_wipe` recolors the whole timed unit at its onset. Utopia pulses
within each note; zoom_pulse grows throughout the note and releases over .30 s.
Ornament tails request display time and follow the host on a dense automatic track.
material/glow/base_glow use the same factories as LyricHighlights.
Display-anchored transitions share the time available at a dense row handoff.
A zoom release can finish early to make room for the exit.
Overlapping repeats truncate the preceding zoom release and restart its pulse.

Includes the Studio animation-menu families, independently implemented on
this engine. It is a visual recipe, not an importer or pixel-identical renderer.
Use ordinary LyricRule/custom effects alongside it. Apply once per line, before
another highlight factory; this recipe supplies both paints and masks for the color transition.
secondary_outline adds a solid outer stroke to both states, independently of glow.
after_secondary_outline overrides its color and width after the transition.
dual_outline derives contrasting outlines for unspecified roles.
Decorations use seeded glyph-local trajectories; ruby receives text transitions
and sweeps but not particles or outline flash. max_particles bounds the number
of particles planned per line, including entry and exit. With particle_layers="stroke",
following particles inherit the glyph's hard outline radii relative to its em;
a second hard rim is a separate drawing of the same moving particle.

ASS supports native clips and eligible transforms. Complex motion, gradients
and soft fronts raise SceneCompileError on ASS export. Hook export uses
the same Scene; dynamic blur can require additional cached native coverage.
Solid scanlines accept named paint inputs for color, strength, width and
softness in Hook. Named geometry uses bounded script-pixel values so the
full declared width can be covered during live preview.
Strength is a fraction in [0,1] and changes tint without changing coverage.
No dependency on Manim, Qt, or the reference application is introduced.

```python
KaraokeEffects(
    *,
    entry: KaraokeEntry = 'fade',
    exit: KaraokeExit = 'fade',
    highlight: KaraokeHighlight = 'utopia',
    entry_unit: Literal['preset', 'character'] = 'preset',
    exit_unit: Literal['preset', 'character'] = 'preset',
    reverse_wipe: bool = False,
    sweep_angle: float | None = None,
    decoration: KaraokeDecoration = 'none',
    entry_duration: float = 0.3,
    exit_duration: float = 0.3,
    stagger: float = 0.5833333333333334,
    after_fill: Color | None = None,
    before_fill: Color | None = None,
    material: LinearGradient | Callable[[LyricLine, LyricTarget], LinearGradient | None] | None | Mapping[str, highlights.LyricGradient] = None,
    base_material: LinearGradient | Callable[[LyricLine, LyricTarget], LinearGradient | None] | None | Mapping[str, highlights.LyricGradient] = None,
    glow: LyricGlow = None,
    base_glow: LyricGlow = None,
    secondary_outline: SecondaryOutline | None = None,
    after_secondary_outline: SecondaryOutline | None = None,
    particle_color: Color | tuple[Color, Color] | Literal['follow_before', 'follow_after', 'follow_mix', 'illustrated'] | None = None,
    particle_layers: Literal['solid', 'stroke', 'decor', 'all'] = 'solid',
    particle_glow_concentration: int = 0,
    particle_size: float = 0.4,
    particle_rate: float | None = None,
    max_particles: int = 512,
    seed: int = 0,
    zoom_pulse_curve_level: int = 1,
    scanline_width: float | LengthExpr | PaintInput | None = None,
    scanline_softness: float | LengthExpr | PaintInput | None = None,
    scanline_mode: Literal['color', 'brighten', 'follow_before', 'follow_after'] = 'color',
    ruby_reading_units: bool = False,
    ruby_scanline: Literal['reading', 'both'] = 'both',
    scanline_material: LinearGradient | Callable[[LyricLine, LyricTarget], LinearGradient | None] | None | Mapping[str, highlights.LyricGradient] = None,
    scanline_brightness: float = 0.6,
    shine: Color | None = None,
    scanline_color: Color | PaintInput | None = None,
    scanline_strength: float | PaintInput = 1,
    hook_feather: float | LengthExpr = 0,
    front_color: Color | None = None,
    before_outline: Color | None = None,
    after_outline: Color | None = None,
    dual_outline: bool = False,
    stroke_flash: bool = False,
    id: str = 'karaoke',
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `entry` | `KaraokeEntry` | `'fade'` |
| `exit` | `KaraokeExit` | `'fade'` |
| `highlight` | `KaraokeHighlight` | `'utopia'` |
| `entry_unit` | `Literal['preset', 'character']` | `'preset'` |
| `exit_unit` | `Literal['preset', 'character']` | `'preset'` |
| `reverse_wipe` | `bool` | `False` |
| `sweep_angle` | `float \| None` | `None` |
| `decoration` | `KaraokeDecoration` | `'none'` |
| `entry_duration` | `float` | `0.3` |
| `exit_duration` | `float` | `0.3` |
| `stagger` | `float` | `0.5833333333333334` |
| `after_fill` | `Color \| None` | `None` |
| `before_fill` | `Color \| None` | `None` |
| `material` | `LinearGradient \| Callable[[LyricLine, LyricTarget], LinearGradient \| None] \| None \| Mapping[str, highlights.LyricGradient]` | `None` |
| `base_material` | `LinearGradient \| Callable[[LyricLine, LyricTarget], LinearGradient \| None] \| None \| Mapping[str, highlights.LyricGradient]` | `None` |
| `glow` | `LyricGlow` | `None` |
| `base_glow` | `LyricGlow` | `None` |
| `secondary_outline` | `SecondaryOutline \| None` | `None` |
| `after_secondary_outline` | `SecondaryOutline \| None` | `None` |
| `particle_color` | `Color \| tuple[Color, Color] \| Literal['follow_before', 'follow_after', 'follow_mix', 'illustrated'] \| None` | `None` |
| `particle_layers` | `Literal['solid', 'stroke', 'decor', 'all']` | `'solid'` |
| `particle_glow_concentration` | `int` | `0` |
| `particle_size` | `float` | `0.4` |
| `particle_rate` | `float \| None` | `None` |
| `max_particles` | `int` | `512` |
| `seed` | `int` | `0` |
| `zoom_pulse_curve_level` | `int` | `1` |
| `scanline_width` | `float \| LengthExpr \| PaintInput \| None` | `None` |
| `scanline_softness` | `float \| LengthExpr \| PaintInput \| None` | `None` |
| `scanline_mode` | `Literal['color', 'brighten', 'follow_before', 'follow_after']` | `'color'` |
| `ruby_reading_units` | `bool` | `False` |
| `ruby_scanline` | `Literal['reading', 'both']` | `'both'` |
| `scanline_material` | `LinearGradient \| Callable[[LyricLine, LyricTarget], LinearGradient \| None] \| None \| Mapping[str, highlights.LyricGradient]` | `None` |
| `scanline_brightness` | `float` | `0.6` |
| `shine` | `Color \| None` | `None` |
| `scanline_color` | `Color \| PaintInput \| None` | `None` |
| `scanline_strength` | `float \| PaintInput` | `1` |
| `hook_feather` | `float \| LengthExpr` | `0` |
| `front_color` | `Color \| None` | `None` |
| `before_outline` | `Color \| None` | `None` |
| `after_outline` | `Color \| None` | `None` |
| `dual_outline` | `bool` | `False` |
| `stroke_flash` | `bool` | `False` |
| `id` | `str` | `'karaoke'` |

### KaraokeEffects.__call__

Prepare appearance and defer text motion through the common lyric rules.

```python
KaraokeEffects.__call__(
    line: LyricLine,
) -> LyricLine
```

### KaraokeEffects.duotone

Wipe between two fill/outline pairs. The moving boundary carries no separate ink.

```python
KaraokeEffects.duotone(
    *,
    before_fill: Color | None = None,
    before_outline: Color | None = None,
    after_fill: Color | None = None,
    after_outline: Color | None = None,
    feather: float | LengthExpr = Glyph.font_size / 6,
) -> KaraokeEffects
```

### KaraokeEffects.sweep

Bind the body sweep of a shaped text range to replacement glyphs.

Use decoded body offsets within one timed horizontal lyric unit. The
sweep follows the same timing passes as the built-in highlighter,
including direction, checkpoints, gaps and repeats. The returned paint
uses solid fill roles and, when selected, the solid-color scanline.
For themed tracks use the resolved effect from the scene's track settings.
A scanline that uses a gradient or follows another brush is unsupported.

```python
KaraokeEffects.sweep(
    line: LyricLine,
    start: int,
    end: int,
) -> sweep.LyricSweep
```

### KaraokeEffects.with_theme

Resolve effective color roles, leaving explicit materials and colors in place.

```python
KaraokeEffects.with_theme(
    theme: KaraokeTheme = KaraokeTheme(after_fill=None, before_fill=None, after_outline=None, before_outline=None, shine=None),
) -> KaraokeEffects
```

## KaraokeEntry

*type alias*

```python
type KaraokeEntry = Literal['none', 'fade', 'slide_in', 'rise', 'char_fade', 'char_drip', 'spin_flip', 'utopia', 'tilt_pop', 'tracking_in', 'wave_in', 'stretch_in', 'glow_in', 'assemble_in', 'sparkle', 'ripple', 'note', 'petal', 'snow', 'snow_solid']
```

## KaraokeExit

*type alias*

```python
type KaraokeExit = Literal['none', 'fade', 'slide_out', 'rise', 'char_fade', 'char_drip', 'spin_flip', 'utopia', 'scatter_out', 'converge_out', 'stretch_out', 'glow_out', 'dissolve_out', 'sparkle', 'ripple', 'note', 'petal', 'snow', 'snow_solid']
```

## KaraokeHighlight

*type alias*

```python
type KaraokeHighlight = Literal['none', 'no_wipe', 'utopia', 'scanline', 'utopia_scanline', 'zoom_pulse', 'zoom_pulse_scanline']
```

## KaraokeRows

*dataclass* · [Source](../../kara_templater/lyrics/placement.py#L348)

Studio row and vertical-column presets, scaled from 1080p to the script height.

On a vertical track, rows sets the column count; anchor aligns each column
along its height. Columns rotate right to left on every page.
One horizontal row is centered, three use left/center/right, other counts alternate.
Use anchor to place a stream at the top, center or bottom of its region. Row height
follows measured body, reading and cue bounds for co-visible lines. Inline cues retain their horizontal reservation.
smart_horizontal defaults to equal_margins, moving the left and right rows
inward by half the page's spare width. An inline cue contributes its width
when positioning its host row. Peers measure that row by its lyrics and ruby.
center_position treats each row
independently. none keeps the preset alignments against the region margins.
A lead starts a section on the first lane by default, including on partial pages.
Set reset_on_lead to False to keep ordinary paging across leads.
section_gap starts a new rotation after a longer timing silence (0 disables
splitting). lane_gap reserves seconds between occupants when available.
sync_entry and sync_ending align the first and last pages respectively;
sync_each_page applies enabled synchronization to every page. fill_section
holds each row toward the next same-row preview and aligns final page tails.

```python
KaraokeRows(
    *,
    rows: int = 2,
    anchor: Literal['top', 'center', 'bottom'] = 'bottom',
    smart_horizontal: Literal['equal_margins', 'center_position', 'none'] = 'equal_margins',
    section_gap: float = 4.0,
    lane_gap: float = 0.3,
    sync_entry: bool = True,
    sync_ending: bool = False,
    sync_each_page: bool = False,
    fill_section: bool = True,
    reset_on_lead: bool = True,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `rows` | `int` | `2` |
| `anchor` | `Literal['top', 'center', 'bottom']` | `'bottom'` |
| `smart_horizontal` | `Literal['equal_margins', 'center_position', 'none']` | `'equal_margins'` |
| `section_gap` | `float` | `4.0` |
| `lane_gap` | `float` | `0.3` |
| `sync_entry` | `bool` | `True` |
| `sync_ending` | `bool` | `False` |
| `sync_each_page` | `bool` | `False` |
| `fill_section` | `bool` | `True` |
| `reset_on_lead` | `bool` | `True` |

### KaraokeRows.allocate

Paginate the track, resolve handoffs, and align each measured row.

```python
KaraokeRows.allocate(
    lines: tuple[placement.LineLayoutRequest, ...],
    context: placement.LayoutContext,
) -> tuple[placement.Placement, ...]
```

### KaraokeRows.break_before

Choose a boundary before line. Override to use tags, lead or source data.

A page restarts the row sequence. A section also restarts first/last-page
timing. Returning "none" retains automatic paging at row capacity.

```python
KaraokeRows.break_before(
    previous: placement.LineLayoutRequest,
    line: placement.LineLayoutRequest,
) -> Literal['none', 'page', 'section']
```

## Layout

*dataclass* · [Source](../../kara_templater/lyrics/placement.py#L213)

Allocate any positive number of rows, or override allocate entirely.

Strict rotation is the default. 'available' searches from the next row for
capacity. Optional preview/tail is shortened before required timing or
animation could overlap. reset_after resets rotation after a timing gap;
None preserves rotation across pauses. A lead starts a new rotation by default.
Set reset_on_lead to False to continue the sequence across leads.

position is the first row's top-left, defaulting to the context region.
Alignment and offsets can be supplied per row.
Alternating alignment places even rows on the left and odd rows on the right. Bounds already
include ruby and inline cue reservations. Omit gap for measured row heights plus
20% of the largest body font size. Set gap for a fixed distance between row origins.

```python
Layout(
    *,
    rows: int = 1,
    position: Vec2 | None = None,
    gap: float | None = None,
    alignment: Literal['left', 'center', 'right'] | Literal['alternating'] | tuple[Literal['left', 'center', 'right'], ...] = 'left',
    offsets: tuple[Vec2, ...] = (),
    policy: Literal['strict', 'available'] = 'strict',
    reset_after: float | None = None,
    reset_on_lead: bool = True,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `rows` | `int` | `1` |
| `position` | `Vec2 \| None` | `None` |
| `gap` | `float \| None` | `None` |
| `alignment` | `Literal['left', 'center', 'right'] \| Literal['alternating'] \| tuple[Literal['left', 'center', 'right'], ...]` | `'left'` |
| `offsets` | `tuple[Vec2, ...]` | `()` |
| `policy` | `Literal['strict', 'available']` | `'strict'` |
| `reset_after` | `float \| None` | `None` |
| `reset_on_lead` | `bool` | `True` |

### Layout.allocate

Plan the complete batch once, without modifying timing or input order.

Chronological input is required; equal starts retain input order. For a
handoff with automatic timing, trim extra preview, hold, then transitions.
Overlapping fixed windows raise with both line identities.

```python
Layout.allocate(
    lines: tuple[placement.LineLayoutRequest, ...],
    context: placement.LayoutContext,
) -> tuple[placement.Placement, ...]
```

### Layout.row_offsets

Distance of each numbered row from the anchor edge, in script pixels.

Supply placements with final display intervals and non-overlapping occupants
per row. Automatic spacing fits the measured boxes visible together and adds
20% of the track's body font size between boxes. An empty lane reserves body
height only. Each line stays at one position throughout its display.

```python
Layout.row_offsets(
    lines: tuple[placement.LineLayoutRequest, ...],
    placements: tuple[placement.Placement, ...],
    *,
    from_bottom: bool = False,
) -> dict[str, float]
```

## LayoutContext

*dataclass* · [Source](../../kara_templater/lyrics/placement.py#L119)

Read-only placement region and explicitly supplied cross-track references.

Other tracks are information for overrides, never implicitly allocated by the
built-in algorithm. Coordinates and measurements use script pixels.

```python
LayoutContext(
    region: Box,
    other_lines: tuple[placement.LineLayoutRequest, ...] = (),
    script_height: float | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `region` | `Box` | `required` |
| `other_lines` | `tuple[placement.LineLayoutRequest, ...]` | `()` |
| `script_height` | `float \| None` | `None` |

## LineLayoutRequest

*dataclass* · [Source](../../kara_templater/lyrics/placement.py#L27)

Immutable measured input, with original timing and desired visibility.

entrance/exit are requested animation durations in seconds, outside timing.
requested_display includes optional preview/tail and any explicitly reserved cue time.
tags and cue markers carry source data; their layout meaning is user-defined.
bounds includes body, ruby and reserved decorations in local pixels.
body_bounds gives the measured body alone for ASS style alignment.

```python
LineLayoutRequest(
    *,
    id: str,
    timing: TimeSpan,
    requested_display: Lifetime,
    bounds: Box,
    body_bounds: Box | None = None,
    entrance: float = 0,
    exit: float = 0,
    sources: tuple[SourceRef, ...] = (),
    tags: frozenset[str] = frozenset({}),
    cues: tuple[CueMarker, ...] = (),
    lead: bool = False,
    reserved: Lifetime | None = None,
    em_size: float | None = None,
    body_font_size: float | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required` |
| `timing` | `TimeSpan` | `required` |
| `requested_display` | `Lifetime` | `required` |
| `bounds` | `Box` | `required` |
| `body_bounds` | `Box \| None` | `None` |
| `entrance` | `float` | `0` |
| `exit` | `float` | `0` |
| `sources` | `tuple[SourceRef, ...]` | `()` |
| `tags` | `frozenset[str]` | `frozenset({})` |
| `cues` | `tuple[CueMarker, ...]` | `()` |
| `lead` | `bool` | `False` |
| `reserved` | `Lifetime \| None` | `None` |
| `em_size` | `float \| None` | `None` |
| `body_font_size` | `float \| None` | `None` |

### LineLayoutRequest.required_display

Fixed occupancy, including cues, authored intervals and rigid transitions.

Type: `TimeSpan`.

## LyricAnchor

*type alias*

```python
type LyricAnchor = Literal['enter', 'exit', 'timing', 'after_timing']
```

## LyricAnimationContext

*dataclass* · [Source](../../kara_templater/lyric_line.py#L112)

Measured target and current timing request for an animation factory.

interval contains absolute seconds, including a visual copy's delay, before
rule offset/stagger. It is None for display-relative enter/exit, whose final
times depend on allocation. target retains all original timing spans.
requested_duration is the rule's optional explicit override. Factories run
once per resolved interval (once per target for display anchors), never per
rendered frame. Return an ordinary StateAnimation or AnimationSequence.

```python
LyricAnimationContext(
    line: LyricLine,
    target: LyricTarget,
    interval: TimeSpan | None,
    requested_duration: float | None = None,
    note_duration: float | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `line` | `LyricLine` | `required` |
| `target` | `LyricTarget` | `required` |
| `interval` | `TimeSpan \| None` | `required` |
| `requested_duration` | `float \| None` | `None` |
| `note_duration` | `float \| None` | `None` |

### LyricAnimationContext.duration

Requested seconds, or the current interval's length including zero.

Raises ValueError for a display anchor without an explicit duration.
Such a factory can return an authored sequence without reading duration.
This value excludes gaps between repeated timing intervals.

Type: `float`.

### LyricAnimationContext.resolve

Read a relative parameter from the same facts used for declarative binding.

```python
LyricAnimationContext.resolve(
    expression: LengthExpr | TimeExpr,
) -> float
```

## LyricEcho

*dataclass* · [Source](../../kara_templater/lyric_effects.py#L77)

Emit offset, fading copies at each character/ruby timing onset.

Copies use the selected glyph's prepared static appearance, optionally
overridden by paint. They deliberately show the full glyph, without its
sweep mask, material, reference or existing animation; this is an onset echo,
not a historical motion trail. Parent line/syllable transforms still apply.
Ordinary lyric rules continue to target the original glyph, not its echoes.

spacing/duration are seconds; offset is the parent-space distance between
successive copies. opacity multiplies original opacity, then decay reduces
each later copy. animation uses the common animation protocol, with the
measured target center as default pivot, and is stretched to duration.
The default is a linear fade, using native ASS where available. delay shifts
all copy births relative to the onset; negative values allow approaching
copies before timing, but no copy may precede Scene zero. Required display
is extended without changing timing times.

```python
LyricEcho(
    *,
    id: str = 'echo',
    target: Literal['character', 'ruby'] = 'character',
    count: int = 3,
    spacing: float = 0.06,
    duration: float = 0.45,
    offset: Vec2 = Vec2(x=0, y=-8),
    opacity: float = 0.35,
    decay: float = 0.65,
    paint: StatePatch = StatePatch(position=None, scale=None, rotation=None, skew=None, opacity=None, face_opacity=None, fill=None, outline=None, border=None, blur=None, shadow=None),
    max_copies: int = 256,
    animation: StateAnimation = FadeOut(rate=linear_rate),
    delay: float = 0,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `'echo'` |
| `target` | `Literal['character', 'ruby']` | `'character'` |
| `count` | `int` | `3` |
| `spacing` | `float` | `0.06` |
| `duration` | `float` | `0.45` |
| `offset` | `Vec2` | `Vec2(x=0, y=-8)` |
| `opacity` | `float` | `0.35` |
| `decay` | `float` | `0.65` |
| `paint` | `StatePatch` | `StatePatch(position=None, scale=None, rotation=None, skew=None, opacity=None, face_opacity=None, fill=None, outline=None, border=None, blur=None, shadow=None)` |
| `max_copies` | `int` | `256` |
| `animation` | `StateAnimation` | `FadeOut(rate=linear_rate)` |
| `delay` | `float` | `0` |

### LyricEcho.__call__

Expand a bounded onset schedule into copies under the glyph's parent.

```python
LyricEcho.__call__(
    line: LyricLine,
) -> LyricLine
```

## LyricEffect

*type alias*

```python
type LyricEffect = LyricRule | Callable[[LyricLine], LyricLine]
```

## LyricLine

*dataclass* · [Source](../../kara_templater/lyric_line.py#L332)

An editable lyric line, with the same animate method as any visual node.

Body and ruby belong to syllable groups, so whole-line and syllable animation
compose through the ordinary Scene hierarchy. track_index counts lines in
timing order within the selected track, starting at zero. query is a logical selection;
it never reparents objects. The original measured layout remains available.
required_display declares absolute-seconds visual intervals for allocation;
it does not move the original timing clocks or create animation events.

```python
LyricLine(
    *,
    id: str,
    lifetime: Lifetime,
    state: VisualState = VisualState(position=Vec2(x=0, y=0), scale=Vec2(x=1, y=1), rotation=0, skew=Vec2(x=0, y=0), opacity=1, fill=Color(red=255, green=255, blue=255), outline=Color(red=0, green=0, blue=0), border=0, blur=0, shadow=Vec2(x=0, y=0), shadow_opacity=1, face_opacity=1),
    clock_start: float | None = None,
    animations: tuple[AnimationClip, ...] = (),
    layer: int = 0,
    origin: EventOrigin | None = None,
    clip: RectangleClip | VectorClip | None = None,
    material: LinearGradient | None = None,
    reference: StateReference | None = None,
    children: tuple[SceneObject, ...],
    layout: layout.LyricLayout,
    targets: tuple[LyricTarget, ...],
    fronts: tuple[LyricFront, ...] | None = None,
    independent: tuple[ObjectGroup, ...] = (),
    track_index: int = 0,
    required_display: tuple[TimeSpan, ...] = (),
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required` |
| `lifetime` | `Lifetime` | `required` |
| `state` | `VisualState` | `VisualState(position=Vec2(x=0, y=0), scale=Vec2(x=1, y=1), rotation=0, skew=Vec2(x=0, y=0), opacity=1, fill=Color(red=255, green=255, blue=255), outline=Color(red=0, green=0, blue=0), border=0, blur=0, shadow=Vec2(x=0, y=0), shadow_opacity=1, face_opacity=1)` |
| `clock_start` | `float \| None` | `None` |
| `animations` | `tuple[AnimationClip, ...]` | `()` |
| `layer` | `int` | `0` |
| `origin` | `EventOrigin \| None` | `None` |
| `clip` | `RectangleClip \| VectorClip \| None` | `None` |
| `material` | `LinearGradient \| None` | `None` |
| `reference` | `StateReference \| None` | `None` |
| `children` | `tuple[SceneObject, ...]` | `required` |
| `layout` | `layout.LyricLayout` | `required` |
| `targets` | `tuple[LyricTarget, ...]` | `required` |
| `fronts` | `tuple[LyricFront, ...] \| None` | `None` |
| `independent` | `tuple[ObjectGroup, ...]` | `()` |
| `track_index` | `int` | `0` |
| `required_display` | `tuple[TimeSpan, ...]` | `()` |

### LyricLine.animate

Return a new node with an animation bound at local seconds from birth.

The same operation works on text, paths and groups. Existing clips are
preserved. Set compose to apply this action to the current state in
declaration order. Conflicting captured channels or a clip beyond the lifetime raise
before changing anything. Use a timeline for longer schedules.

```python
LyricLine.animate(
    animation: StateAnimation,
    *,
    duration: float,
    at: float = 0,
    hold: bool = True,
    compose: bool = False,
    breakpoints: tuple[float, ...] = (),
) -> Self
```

### LyricLine.at

Evaluate this object at absolute seconds using its local animation clock.

Use SceneEvaluator for parent transforms and references.

```python
LyricLine.at(
    time: float,
) -> VisualState
```

### LyricLine.bind

Resolve factories and semantic clocks into ordinary immutable clips.

Sequences retain their authored seconds length unless duration overrides
it. Unspecified pure animations use the timing interval length. Missing
targets and zero-duration intervals do not invent animation time.

```python
LyricLine.bind(
    *rules: LyricRule,
) -> LyricLine
```

### LyricLine.copy

Copy visuals and retarget semantic identities, retaining original source.

delay shifts visual anchors and lifetimes, never edits the source timing
spans. offset moves the lyric group; independently positioned cues retain
their own positions. Already-bound animations retain their local clocks.

```python
LyricLine.copy(
    *,
    id: str,
    offset: Vec2 | None = None,
    delay: float = 0,
) -> Self
```

### LyricLine.from_layout

Build a line from shaped text, retaining repeat and ruby associations.

Independent syllable animation requires boundaries that do not split a
shaping cluster. Such boundaries fail explicitly, never split codepoints.

```python
LyricLine.from_layout(
    layout: layout.LyricLayout,
    *,
    tags: frozenset[str] = frozenset({}),
    inline: tuple[ObjectGroup, ...] = (),
    independent: tuple[ObjectGroup, ...] = (),
    track_index: int = 0,
) -> LyricLine
```

### LyricLine.objects

The line and its independently positioned cues for Scene.add.

Type: `tuple[ObjectGroup, ...]`.

### LyricLine.query

Select roles/tags without changing hierarchy; ancestors win over children.

Multiple segment identities sharing one node are retained for their
separate clocks. An explicitly selected ancestor suppresses descendants
so a bulk transform cannot be applied twice through parent inheritance.

```python
LyricLine.query(
    *roles: LyricRole,
    tags: frozenset[str] = frozenset({}),
) -> tuple[LyricTarget, ...]
```

### LyricLine.schedule

Declare animations inside a Track effect, returning a new line.

Factories resolve once per interval against this measured line. Track preparation
reserves their time before layout and attaches clips after decoration
and allocation, including any subsequently added material aliases.
Display-relative enter/exit anchors use the final allocated lifetime.
This method does not attach clips immediately; use bind for an already
allocated line used directly in a Scene.

```python
LyricLine.schedule(
    *rules: LyricRule,
) -> LyricLine
```

### LyricLine.time_origin

Absolute seconds origin for local animation, geometry and paint clocks.

Type: `float`.

### LyricLine.with_display

Change shared lyric visibility while preserving all existing local clocks.

Nodes with this line's original window follow the change. Independently
timed decorations and independent cues retain their own windows.

```python
LyricLine.with_display(
    display: Lifetime,
) -> LyricLine
```

## LyricLinePlan

*dataclass* · [Source](../../kara_templater/lyrics/tracks.py#L257)

Inspectable source/view association and final layout/animation binding.

```python
LyricLinePlan(
    track_id: str,
    source: tracks.LyricSource,
    layout_request: placement.LineLayoutRequest,
    placement: placement.Placement,
    line: LyricLine,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `track_id` | `str` | `required` |
| `source` | `tracks.LyricSource` | `required` |
| `layout_request` | `placement.LineLayoutRequest` | `required` |
| `placement` | `placement.Placement` | `required` |
| `line` | `LyricLine` | `required` |

## LyricRole

*type alias*

```python
type LyricRole = Literal['line', 'syllable', 'segment', 'character', 'ruby', 'cue', 'cue_icon']
```

## LyricRule

*dataclass* · [Source](../../kara_templater/lyric_line.py#L154)

Bind a common animation to selected lyric nodes at a semantic anchor.

enter/exit use the node's display start/end; exit ends at the anchor.
timing binds each selected timing interval. An omitted duration uses a
sequence's authored length, or otherwise the timing interval's length.
after_timing starts at the selected target's final timing interval's end and requires
a duration or sequence length. Select segment to trigger after each repeat,
character to trigger only after that character's final timing interval.
A factory receives a LyricAnimationContext once per resolved interval,
before layout, and returns the same animation protocol as direct authoring.
Repeated timing intervals can therefore choose different amplitudes/curves.
duration and offset accept relative time expressions. Note.duration uses the
selected note (the final note for after_timing); Animation.duration can
supply an offset once the animation length is bound.
offset is relative seconds; display-anchor factories must return a sequence
when duration is omitted.
stagger adds nonnegative seconds between targets in selection order. For
exit, the last target ends at the display end (plus offset); earlier targets
finish earlier. Other anchors shift later targets forward from their own
anchor, so timing with stagger deliberately offsets original timing clocks.
A callable anchor receives the measured line and target and returns absolute
second intervals, before layout occupancy is allocated. This permits custom
arrival clocks without adding another animation evaluator. Returned intervals
already include any visual copy delay.
No state interpolation or ASS encoding occurs in this declaration.
target accepts a role, a queried semantic target, or a tuple of targets.
Explicit targets must belong to the receiving line; current aliases are
resolved at binding. Duplicate selections and selected descendants are
suppressed. Role/tag queries and empty tuples may select nothing.

```python
LyricRule(
    target: LyricRole | LyricTarget | tuple[LyricTarget, ...],
    anchor: LyricAnchor | LyricTarget | Callable[[LyricLine, LyricTarget], tuple[TimeSpan, ...]],
    animation: StateAnimation | Callable[[LyricAnimationContext], StateAnimation],
    duration: float | TimeExpr | None = None,
    offset: float | TimeExpr = 0,
    hold: bool = True,
    tags: frozenset[str] = frozenset({}),
    stagger: float = 0,
    compose: bool = False,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `target` | `LyricRole \| LyricTarget \| tuple[LyricTarget, ...]` | `required` |
| `anchor` | `LyricAnchor \| LyricTarget \| Callable[[LyricLine, LyricTarget], tuple[TimeSpan, ...]]` | `required` |
| `animation` | `StateAnimation \| Callable[[LyricAnimationContext], StateAnimation]` | `required` |
| `duration` | `float \| TimeExpr \| None` | `None` |
| `offset` | `float \| TimeExpr` | `0` |
| `hold` | `bool` | `True` |
| `tags` | `frozenset[str]` | `frozenset({})` |
| `stagger` | `float` | `0` |
| `compose` | `bool` | `False` |

### LyricRule.timing_intervals

Resolve source clocks, optionally from an explicit other-track target.

A referenced target is an immutable snapshot of its source timing and
visual delay, independent of input ordering or runtime evaluation order.
Display anchors are resolved separately from the actual target lifetime.

```python
LyricRule.timing_intervals(
    target: LyricTarget,
) -> tuple[TimeSpan, ...]
```

## LyricScene

*dataclass* · [Source](../../kara_templater/lyrics/tracks.py#L268)

A Scene with lyric arrangement snapshots and resolved track settings.

Track settings include the effective theme on built-in effects. Plans describe
the visible source lines when the scene was built for an interval.

```python
LyricScene(
    document: Document,
    objects: list[SceneObject | AssDialogue] = _HAS_DEFAULT_FACTORY_CLASS(),
    replace_records: set[int] = _HAS_DEFAULT_FACTORY_CLASS(),
    owner: str = 'scene',
    plans: tuple[tracks.LyricLinePlan, ...] = (),
    track_settings: tuple[tracks.Track, ...] = (),
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `document` | `Document` | `required` |
| `objects` | `list[SceneObject \| AssDialogue]` | `list()` |
| `replace_records` | `set[int]` | `set()` |
| `owner` | `str` | `'scene'` |
| `plans` | `tuple[tracks.LyricLinePlan, ...]` | `()` |
| `track_settings` | `tuple[tracks.Track, ...]` | `()` |

### LyricScene.add

Append typed visual/native objects and return this Scene for composition.

```python
LyricScene.add(
    *objects: SceneObject | AssDialogue,
) -> Self
```

### LyricScene.ass

Access native ASS export for this scene.

Type: `AssOutput`.

### LyricScene.evaluator

Construct a seekable world-space evaluator for this scene hierarchy and its references.

```python
LyricScene.evaluator() -> SceneEvaluator
```

### LyricScene.export

Package the scene shader and resources in a standalone libplacebo .hook.

WGSL material functions are translated to GLSL by Naga at export time.
Unsupported animations raise a compile error.
The half-open window uses absolute media seconds. Hosts with only a frame
counter use fps starting at start. Portable animation runs at media PTS.
Opaque Python motion, rectangle callbacks and referenced world transforms are sampled at fps.
Render on opaque SDR video with matching aspect ratio.
overlay advertises the occupied region to transparent overlay hosts.
max_bytes limits the complete file before replacing the destination.

```python
LyricScene.export(
    path: str | pathlib.Path,
    *,
    fps: float = 60,
    start: float = 0,
    duration: float | None = None,
    max_bytes: int | None = None,
    overlay: bool = False,
) -> None
```

### LyricScene.export_continuous

Export a continuous-time standalone libplacebo Hook.

start and duration are seconds and can fall between video frames.
The shader uses media PTS. Set source_fps for constant-rate players
that supply only a frame count, starting at start. Animation time
remains continuous. max_bytes limits the full file before replacement.

```python
LyricScene.export_continuous(
    path: str | pathlib.Path,
    *,
    start: float = 0,
    duration: float | None = None,
    source_fps: float | None = None,
    max_bytes: int | None = None,
) -> None
```

### LyricScene.export_continuous_resources

Write continuous-time GLSL and textures to a new directory.

Supply absolute song time in seconds to the PTS uniform. The manifest's
time object gives the half-open export interval. Portable Scene rules
are evaluated at playback time. Unsupported Python callbacks raise
SceneCompileError. Use export_resources() to sample opaque callbacks.

```python
LyricScene.export_continuous_resources(
    directory: str | pathlib.Path,
    *,
    start: float = 0,
    duration: float | None = None,
) -> None
```

### LyricScene.export_resources

Write the GLSL scene shader and binary textures to a new directory.

Use preview() to open a player directly, or load these resources from
your own host. The clock matches export(). Each .bin contains a
row-aligned texture with dimensions given by textures.json.

```python
LyricScene.export_resources(
    directory: str | pathlib.Path,
    *,
    fps: float = 60,
    start: float = 0,
    duration: float | None = None,
) -> None
```

### LyricScene.lines

The bound lyric lines in track/source order.

Type: `tuple[LyricLine, ...]`.

### LyricScene.prepare_hook

Snapshot the scene for repeated window exports with a shared glyph cache.

```python
LyricScene.prepare_hook() -> PreparedHook
```

### LyricScene.prepare_live_hook

Prepare seekable frame queries that can execute original Python effects.

```python
LyricScene.prepare_live_hook() -> PreparedLiveHook
```

### LyricScene.preview

Write and open a self-contained HTML scene preview with WebGL 2.

The player loops on demand and supports seeking and editing named material inputs.
Render at actual elapsed seconds. The
fps parameter sets the seek step and callback rate. Both values of the
legacy continuous argument use the media clock.
If path is omitted,
write a temporary HTML file. Return the file path so it can be reopened or
removed. Pass open_browser=False to save without launching a browser.
If no browser can be opened, warn and return the saved path.

```python
LyricScene.preview(
    path: str | pathlib.Path | None = None,
    *,
    fps: int = 60,
    start: float = 0,
    duration: float | None = None,
    open_browser: bool = True,
    continuous: bool = True,
) -> pathlib.Path
```

### LyricScene.replace_source

Mark a valid source event record for retention as a Comment during compilation.

```python
LyricScene.replace_source(
    record_index: int,
) -> None
```

### LyricScene.to_portable

Return a JSON-compatible scene for compile_scene_hook or the Wasm engine's exportDraws.

Outlined glyphs and vector geometry travel with their paint, motion and clocks.
The export window uses absolute seconds. An omitted duration extends to the last
visible object. fps supplies the fallback rate for players without media timestamps.
Python motion, rectangle callbacks and referenced world transforms are sampled at fps.
Child layers retain their local motion clocks. SceneCompileError identifies unsupported geometry and channels.

```python
LyricScene.to_portable(
    *,
    fps: float = 60,
    start: float = 0,
    duration: float | None = None,
) -> dict[str, object]
```

## LyricSource

*dataclass* · [Source](../../kara_templater/lyrics/tracks.py#L70)

An immutable source view used by Track predicates and metadata functions.

id identifies source content independently of its track/view. Original
timing intervals remain in lyrics; display is the original ASS visibility.
An optional chapter groups consecutive sources. The first selected line of a
chapter starts a fresh row rotation by default, even without a visible cue.

```python
LyricSource(
    id: str,
    record_index: int | None,
    style: str,
    actor: str,
    effect: str,
    display: Lifetime,
    text_data: DocumentText,
    projection: DocumentLyrics | None = None,
    chapter: str | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required` |
| `record_index` | `int \| None` | `required` |
| `style` | `str` | `required` |
| `actor` | `str` | `required` |
| `effect` | `str` | `required` |
| `display` | `Lifetime` | `required` |
| `text_data` | `DocumentText` | `required` |
| `projection` | `DocumentLyrics \| None` | `None` |
| `chapter` | `str \| None` | `None` |

### LyricSource.from_lyrics

Create a structured source without synthesizing or replacing ASS records.

The projection retains full-precision timing, appearance runs, ruby and
cues. Regeneration requires supplying this source again; ASS output does
not embed Python data or private serialization.

```python
LyricSource.from_lyrics(
    id: str,
    lyrics: DocumentLyrics,
    *,
    display: Lifetime,
    style: str = 'Default',
    actor: str = '',
    effect: str = '',
    chapter: str | None = None,
) -> tracks.LyricSource
```

### LyricSource.lyrics

Project selected lyrics lazily; unselected raw events need no support.

Type: `DocumentLyrics`.

### LyricSource.text

Decoded body text, excluding ruby and custom markup.

Type: `str`.

## LyricTarget

*dataclass* · [Source](../../kara_templater/lyric_line.py#L68)

Stable semantic identity referring to an existing visual node.

Several repeated timing segments may refer to the same body node. Selecting
them never creates copies or changes visual parentage. timing retains the
original absolute seconds and decoded text offsets.
center is the undecorated measured center in the node's local coordinates.
Line/syllable centers use body text, so ruby/glow do not shift the pivot.
source_style is the body cluster's active ASS style, inherited by its readings.
A factory changing a target's local coordinate origin must update center too.

```python
LyricTarget(
    id: str,
    node_id: str,
    role: LyricRole,
    timing: tuple[TimedTextSpan, ...] = (),
    tags: frozenset[str] = frozenset({}),
    delay: float = 0,
    aliases: tuple[str, ...] = (),
    center: Vec2 = Vec2(x=0, y=0),
    baseline: float | None = None,
    em_size: float | None = None,
    source_style: str | None = None,
    front: FrontTarget | None = None,
    font_size: float | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required` |
| `node_id` | `str` | `required` |
| `role` | `LyricRole` | `required` |
| `timing` | `tuple[TimedTextSpan, ...]` | `()` |
| `tags` | `frozenset[str]` | `frozenset({})` |
| `delay` | `float` | `0` |
| `aliases` | `tuple[str, ...]` | `()` |
| `center` | `Vec2` | `Vec2(x=0, y=0)` |
| `baseline` | `float \| None` | `None` |
| `em_size` | `float \| None` | `None` |
| `source_style` | `str \| None` | `None` |
| `front` | `FrontTarget \| None` | `None` |
| `font_size` | `float \| None` | `None` |

## Placement

*dataclass* · [Source](../../kara_templater/lyrics/placement.py#L141)

A visual origin and absolute display interval for one stable line id.

row is optional metadata; free-form layouts do not need numbered slots.
adjustments explains deliberate changes to desired visibility.

```python
Placement(
    id: str,
    position: Vec2,
    display: Lifetime,
    row: int | None = None,
    adjustments: tuple[str, ...] = (),
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required` |
| `position` | `Vec2` | `required` |
| `display` | `Lifetime` | `required` |
| `row` | `int \| None` | `None` |
| `adjustments` | `tuple[str, ...]` | `()` |

## ScatterOut

*dataclass* · [Source](../../kara_templater/lyric_effects.py#L42)

A seeded lyric animation factory for rotating, drifting glyph exits.

Pass to LyricRule.animation with an exit/after_timing anchor. spread is the
horizontal displacement range, rise the upward displacement, rotation the
maximum added angle; units are script pixels/degrees. No timing is hidden in
this factory: duration, pause and stagger belong to the rule.

```python
ScatterOut(
    *,
    spread: float = 24,
    rise: float = 36,
    rotation: float = 30,
    scale: float = 0.85,
    seed: int = 0,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `spread` | `float` | `24` |
| `rise` | `float` | `36` |
| `rotation` | `float` | `30` |
| `scale` | `float` | `0.85` |
| `seed` | `int` | `0` |

### ScatterOut.__call__

Resolve deterministic per-target variation into a common animation.

```python
ScatterOut.__call__(
    timing: LyricAnimationContext,
) -> Transform
```

## SourceFilter

*dataclass* · [Source](../../kara_templater/lyrics/tracks.py#L128)

Select lyric sources by exact identity or authored metadata before layout.

A tuple matches any of its values. All supplied fields must match the same
source. An empty tuple selects no sources. Matching is case-sensitive.
Marked ASS lyrics use the restored source effect. Chapters belong to
structured sources. Use to_portable() as the source track's select option.

```python
SourceFilter(
    *,
    id: str | tuple[str, ...] | None = None,
    style: str | tuple[str, ...] | None = None,
    actor: str | tuple[str, ...] | None = None,
    effect: str | tuple[str, ...] | None = None,
    chapter: str | tuple[str, ...] | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str \| tuple[str, ...] \| None` | `None` |
| `style` | `str \| tuple[str, ...] \| None` | `None` |
| `actor` | `str \| tuple[str, ...] \| None` | `None` |
| `effect` | `str \| tuple[str, ...] \| None` | `None` |
| `chapter` | `str \| tuple[str, ...] \| None` | `None` |

### SourceFilter.__call__

Return whether this source matches all selected fields.

```python
SourceFilter.__call__(
    source: tracks.LyricSource,
) -> bool
```

### SourceFilter.to_portable

Return the select fields consumed by the native and Wasm track compilers.

```python
SourceFilter.to_portable() -> dict[str, object]
```

## TemplateComponent

*dataclass* · [Source](../../kara_templater/components.py#L136)

A template-owned control declaration and a builder for one lyric effect.

The builder receives the selection identity, target and resolved values
(including defaults, colors and live inputs). Register the same definition
with the editor and pass it to compose_track to reproduce saved selections.

```python
TemplateComponent(
    spec: EffectComponent,
    build: Callable[[ComponentSelection, Mapping[str, ComponentValue | Color | PaintInput]], LyricEffect],
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `spec` | `EffectComponent` | `required` |
| `build` | `Callable[[ComponentSelection, Mapping[str, ComponentValue \| Color \| PaintInput]], LyricEffect]` | `required` |

## Track

*dataclass* · [Source](../../kara_templater/lyrics/tracks.py#L177)

An independent lyric stream with selection, placement and composable effects.

With layout omitted, two bottom rows alternate left and right in the region.
All times use seconds. preview/tail are desired, reducible display padding;
automatic tail (None) targets one second after timing, including the exit,
and prefers at least 0.2 seconds of hold. On a shared row, trim excess preview,
then hold, then scale display-anchored transitions to fit. An explicit tail
retains rigid animation durations. Timing and authored cue times stay fixed. The visual
effects receive the measured, unpositioned line once before allocation.
extrusion gives body and ruby a common solid side in local script pixels.
LyricRule entries declare timing; callable entries decorate the line in order.
Rule factories resolve once before decoration and bind to final target aliases.
Authored visual intervals join occupancy; rule binding follows allocation.
min_outline_gap is the minimum script-pixel clearance between hard strokes;
zero allows touching outlines (the default) and None disables clearance. studio_spacing selects Studio ink-based cells
for both body and readings. By default KaraokeRows uses Studio cells and
Layout uses native advances. Horizontal palt selects the font’s proportional
alternate widths for body and ruby and uses native advances by default. reserved_border declares the outer hard radius
of custom or shared visual layers. Glow and motion do not reserve space.
ruby_alignment shares a horizontal baseline across the line by default.
chapter_cue names a Track.cues preset to show before the first line of
each chapter if that line has no authored cues. An unchaptered track
gets one cue at its first line. chapter_cue_placement controls where
this automatic cue appears.
Use "group" to apply ruby_gap separately to each reading group. ruby_gap
sets hard-outline clearance in script pixels. Negative values allow overlap.
vertical stacks cells downward with right-side readings. With no layout override,
two columns rotate from right to left. Explicit layout allocators place the prepared blocks.
right_to_left places shaped lyric cells from right to left, including readings.
reverse_timing assigns the first authored window to the last timed lyric unit
and reverses the built-in wipe. A predicate selects individual source lines.
All animation evaluation and output belong to Scene.

```python
Track(
    *,
    id: str,
    source: Callable[[tracks.LyricSource], bool] = _all_sources,
    layout: placement.Layout | placement.KaraokeRows | None = None,
    region: Box | None = None,
    preview: float = 5.0,
    tail: float | None = None,
    effects: tuple[LyricEffect, ...] = (),
    theme: KaraokeTheme = _HAS_DEFAULT_FACTORY_CLASS(),
    cues: Mapping[str, CuePreset] = _HAS_DEFAULT_FACTORY_CLASS(),
    guide_symbols: Mapping[str, layout.VectorGuide] = _HAS_DEFAULT_FACTORY_CLASS(),
    tags: frozenset[str] | Callable[[tracks.LyricSource], frozenset[str]] = frozenset({}),
    styles: tuple[Style, ...] = (),
    references: tuple[placement.LineLayoutRequest, ...] = (),
    min_outline_gap: float | None = 0,
    reserved_border: float = 0,
    ruby_gap: float = 6,
    ruby_alignment: Literal['line', 'group'] = 'line',
    studio_spacing: bool | layout.StudioSpacing | None = None,
    vertical: bool = False,
    right_to_left: bool = False,
    reverse_timing: bool | Callable[[tracks.LyricSource], bool] = False,
    palt: bool = False,
    extrusion: Extrusion | None = None,
    chapter_cue: str | None = None,
    chapter_cue_placement: Literal['inline', 'independent'] = 'independent',
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required` |
| `source` | `Callable[[tracks.LyricSource], bool]` | `_all_sources` |
| `layout` | `placement.Layout \| placement.KaraokeRows \| None` | `None` |
| `region` | `Box \| None` | `None` |
| `preview` | `float` | `5.0` |
| `tail` | `float \| None` | `None` |
| `effects` | `tuple[LyricEffect, ...]` | `()` |
| `theme` | `KaraokeTheme` | `KaraokeTheme()` |
| `cues` | `Mapping[str, CuePreset]` | `dict()` |
| `guide_symbols` | `Mapping[str, layout.VectorGuide]` | `dict()` |
| `tags` | `frozenset[str] \| Callable[[tracks.LyricSource], frozenset[str]]` | `frozenset({})` |
| `styles` | `tuple[Style, ...]` | `()` |
| `references` | `tuple[placement.LineLayoutRequest, ...]` | `()` |
| `min_outline_gap` | `float \| None` | `0` |
| `reserved_border` | `float` | `0` |
| `ruby_gap` | `float` | `6` |
| `ruby_alignment` | `Literal['line', 'group']` | `'line'` |
| `studio_spacing` | `bool \| layout.StudioSpacing \| None` | `None` |
| `vertical` | `bool` | `False` |
| `right_to_left` | `bool` | `False` |
| `reverse_timing` | `bool \| Callable[[tracks.LyricSource], bool]` | `False` |
| `palt` | `bool` | `False` |
| `extrusion` | `Extrusion \| None` | `None` |
| `chapter_cue` | `str \| None` | `None` |
| `chapter_cue_placement` | `Literal['inline', 'independent']` | `'independent'` |

## build_lyric_scene

*function* · [Source](../../kara_templater/lyrics/tracks.py#L596)

Measure, allocate and bind independent tracks into one ordinary Scene.

Same-source views are allowed and have distinct visual identities. Original
records are retained once as owner-marked comments. Re-preparing owned output
removes only that owner's generated events and regenerates from its sources.
When distinct tracks place different sources into overlapping screen boxes at
overlapping times, optional preview/tail padding is shortened across tracks
(scaling adaptive transitions when allowed), and a UserWarning is emitted if
required timing or animation windows still collide.
theme supplies shared catalog and cue colors. Track roles override only their
declared channels, and explicit effect colors take precedence.
bpm overrides the document tempo for automatic cue timing.
inputs adds structured LyricSource values alongside the document's lyrics.
Structured sources have no ASS record ownership. The caller's Document and
reusable declarations are not mutated.
preview_interval limits the returned plans and objects to lines or independent
cues visible in this half-open interval of absolute seconds. Strict rows with bounded catalog effects retain neighboring handoffs
and overlapping rows. Other allocators use the full batch. Omit it when later template code needs off-window objects
or references them from visible objects.

```python
build_lyric_scene(
    document: Document,
    *,
    tracks: tuple[tracks.Track, ...],
    owner: str = 'karaoke',
    inputs: tuple[tracks.LyricSource, ...] = (),
    theme: KaraokeTheme = KaraokeTheme(after_fill=None, before_fill=None, after_outline=None, before_outline=None, shine=None),
    bpm: float | None = None,
    preview_interval: tuple[float, float] | None = None,
) -> tracks.LyricScene
```

## component_catalog

*function* · [Source](../../kara_templater/_component_catalog.py#L113)

Return JSON-ready effect declarations and available preview cards.

Parameter defaults and ranges use script pixels at the given height.
Card examples use their own fixed script resolution. Card IDs are separate
from editable component IDs, with preferred_cards linking the two.
A source checkout without generated media still returns component declarations.
The explicit preview directory accepts a generated components.json and its
media. An incompatible manifest version raises ValueError. This call only
reads metadata and never renders media.

```python
component_catalog(
    *,
    script_height: int = 1080,
    preview_directory: str | pathlib.Path | None = None,
) -> ComponentCatalog
```

## component_preview_resource

*function* · [Source](../../kara_templater/_component_catalog.py#L80)

Locate a JPG or MP4 named in the component catalog.

Names are relative POSIX paths. Use the returned resource's
`open("rb")` or `read_bytes()` to access the packaged file. An explicit
preview directory selects a locally generated catalog and its media.
Invalid names raise ValueError. Opening missing media raises FileNotFoundError.

```python
component_preview_resource(
    name: str,
    *,
    preview_directory: str | pathlib.Path | None = None,
) -> importlib.resources.abc.Traversable
```

## compose_track

*function* · [Source](../../kara_templater/components.py#L420)

Apply editable components to a Track using normal lyric and scene builders.

An existing KaraokeEffects provides defaults for its slots. Otherwise the
track starts with a steady wipe. Additional lyric rules are applied after
the built-in recipe in declared order and follow its animation constraints.
Track styles, including explicitly defined reading styles, remain the basis
of typography customization.

```python
compose_track(
    track: tracks.Track,
    selections: tuple[ComponentSelection, ...],
    *,
    script_height: int = 1080,
    components: Mapping[str, TemplateComponent] | None = None,
) -> tracks.Track
```

## effect_components

*function* · [Source](../../kara_templater/components.py#L162)

Return the built-in effect catalog with defaults for the script resolution.

```python
effect_components(
    *,
    script_height: int = 1080,
) -> dict[str, EffectComponent]
```

## lyric_effects

*function* · [Source](../../kara_templater/lyric_effects.py#L23)

Compose built-in or custom lyric factories in the supplied order.

Pass the result as an entry in Track.effects. Each factory runs once on the prepared
line; it must retain its identity. Timing/animation evaluation stays in Scene.

```python
lyric_effects(
    *effects: Callable[[LyricLine], LyricLine],
) -> Callable[[LyricLine], LyricLine]
```
