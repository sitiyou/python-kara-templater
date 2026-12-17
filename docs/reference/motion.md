# Motion, Keyframes & Presets

## `Motion`

Declarative keyframe or shader-driven motion for a draw or group.

```python
Motion(
    keyframes: tuple[Keyframe, ...] = (),
    program: str | None = None,
    start: float | None = None,
    duration: float | None = None,
    parameters: tuple[float, ...] = (),
)
```

### Methods

- `Motion.at(self, start: 'float', *, duration: 'float | None' = None) -> 'kara_templater.Animation'` — Place a lyric motion, optionally fitting its full timeline to duration.
- `Motion.during(self, interval: 'kara_templater.Interval') -> 'kara_templater.Animation'` — Fit the motion to a scene interval, preserving relative keyframe spacing.
- `Motion.from_relative_keyframes(start: 'float', *keyframes: 'Keyframe') -> 'Motion'` — Place pose keyframes at offsets in seconds from a scene start time.
- `Motion.shader(program: 'str', *, start: 'float | None' = None, duration: 'float | None' = None, parameters: 'Sequence[float]' = ()) -> 'Motion'` — Bind a registered ShaderMotion program by name.
- `Motion.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene Motion wire format.

## `Keyframe`

Pose keyframe at a time in scene seconds. The easing applies toward the next keyframe.

```python
Keyframe(
    time: float,
    x: float = 0.0,
    y: float = 0.0,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    rotation: float = 0.0,
    opacity: float = 1.0,
    easing: Curve = 'linear',
    skew_x: float = 0.0,
    skew_y: float = 0.0,
    border: float | None = None,
    fill: Color | None = None,
    outline: Color | None = None,
)
```

## `ShaderMotion`

Custom WGSL offset motion compiled natively by Naga inside libkara_core.

The WGSL function must have signature:
`fn <entry>(p: f32, ...arity f32 args) -> vec2<f32>`
returning a parent-space offset in script pixels for normalized progress `p` in [0, 1].

```python
ShaderMotion(
    name: str,
    wgsl: str,
    entry: str = 'offset',
    arity: int = 0,
)
```

### Methods

- `ShaderMotion.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust MotionProgram::Wgsl wire format.

## `TransitionPreset`

Lyric entrances and exits, with optional same-row morph duration in seconds.

Set `exit_timing=PostSweep(lag=1)` to start each exit when the next glyph
finishes its wipe. Then `exit_duration` is the duration per glyph in seconds.

With the default `exit_unit="preset"`, horizontal body glyphs using `exit="utopia"`
begin rotating and shrinking when their lyric unit finishes, even within a line.
The same timing applies to `exit_by_line` overrides. Use `exit="fade"` to fade out
the whole line during its exit window.

`enter="write"` traces each glyph's contours before revealing its paint.
`exit="unwrite"` reverses the animation, starting with the last glyph.

Set `morph_style="stipple"` with `morph` to dissolve the outgoing body and
ruby into particles that form the incoming line. The alpha of
`morph_accent` controls how strongly it tints some of the particles in flight.
Pass a closed `VectorPath` as `morph_particle_shape` to change their silhouette.
Set `morph_matching="shape"` with `morph` to move matching glyph outlines
to their new positions and fade unmatched glyphs.
Set `morph_transform_mismatches=True` to morph the remaining glyphs in reading order.

```python
TransitionPreset(
    enter: TransitionKind | PhaseMotion = 'fade',
    exit: TransitionKind | PhaseMotion = 'fade',
    enter_duration: float = 0.25,
    exit_duration: float = 0.25,
    stagger: float = 0.5833333333333334,
    enter_unit: TransitionUnit = 'preset',
    exit_unit: TransitionUnit = 'preset',
    seed: int = 0,
    morph: float | None = None,
    enter_by_line: Mapping[str, TransitionKind | PhaseMotion] | None = None,
    exit_by_line: Mapping[str, TransitionKind | PhaseMotion] | None = None,
    fit: Literal['shrink', 'exit_first', 'preserve'] = 'shrink',
    morph_matching: Literal['order', 'shape'] = 'order',
    morph_transform_mismatches: bool = False,
    morph_style: Literal['path', 'stipple'] = 'path',
    morph_accent: Color | None = None,
    morph_particle_shape: kara_templater.VectorPath | None = None,
    exit_timing: PostSweep | None = None,
)
```

### Methods

- `TransitionPreset.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust transitions::preset::Preset wire format.

## `PostSweep`

Trigger an exit on the last fill sweep of each horizontal body glyph.

Count lag in visible glyphs in sweep order. Pick the reference crossing's
enter, center or complete time, then add delay in seconds. At the end of
the line, space missing crossings by tail_step seconds. Shared readings
leave with the last departing glyph of their unit.

```python
PostSweep(
    lag: int = 0,
    at: Literal['enter', 'center', 'complete'] = 'complete',
    delay: float = 0.0,
    tail_step: float = 0.18,
)
```

### Methods

- `PostSweep.to_portable(self) -> 'dict[str, object]'`

## `PhaseMotion`

Cycle operations over lyric units. Keyframe and shader times use 0..1 of the fitted phase.

```python
PhaseMotion(
    cycle: tuple[Slide | Motion, ...],
    target: Literal['both', 'body', 'ruby'] = 'both',
    stagger: float = 0.0,
)
```

### Methods

- `PhaseMotion.to_portable(self) -> 'dict[str, object]'`

## `Slide`

Fade and translate by a body-em offset. The phase determines the direction of playback.

```python
Slide(
    offset: Vec2 = Vec2(x=0.0, y=0.0),
    easing: EasingName = 'smooth',
)
```

### Methods

- `Slide.to_portable(self) -> 'dict[str, object]'`

## `four_way_in`

Move successive lyric units and their readings from left, top, bottom and right.

```python
def four_way_in() -> 'PhaseMotion'
```

## `TransitionKind`

```python
TransitionKind = Literal['none', 'fade', 'rise', 'slide_in', 'slide_out', 'wave_in', 'tracking_in', 'stretch_in', 'stretch_out', 'glow_in', 'glow_out', 'write', 'unwrite', 'utopia', 'char_fade', 'char_drip', 'tilt_pop', 'spin_flip', 'scatter_out', 'converge_out', 'sparkle', 'assemble_in', 'dissolve_out', 'ripple', 'note', 'petal', 'snow', 'snow_solid']
```

## `TransitionUnit`

```python
TransitionUnit = Literal['preset', 'character']
```

## `sample_keyframes`

Sample a pure Python curve function into declarative keyframes.

```python
def sample_keyframes(fn: 'Callable[[float], Keyframe]', start: 'float', end: 'float', *, fps: 'float' = 60.0) -> 'Motion'
```

## `lerp_motion`

Convenience helper for a two-keyframe interpolation.

```python
def lerp_motion(start: 'float', end: 'float', *, from_pos: 'tuple[float, float]' = (0.0, 0.0), to_pos: 'tuple[float, float]' = (0.0, 0.0), from_scale: 'tuple[float, float]' = (1.0, 1.0), to_scale: 'tuple[float, float]' = (1.0, 1.0), from_rotation: 'float' = 0.0, to_rotation: 'float' = 0.0, from_opacity: 'float' = 1.0, to_opacity: 'float' = 1.0, easing: 'Curve' = 'smooth') -> 'Motion'
```

## `fade_in_out`

Convenience opacity fade-in / hold / fade-out motion.

```python
def fade_in_out(start: 'float', end: 'float', *, fade_in: 'float' = 0.25, fade_out: 'float' = 0.25, easing: 'Curve' = 'smooth') -> 'Motion'
```

## `keyframes_from_points`

Build a positional motion from `(time, x, y)` tuples.

```python
def keyframes_from_points(points: 'Sequence[tuple[float, float, float]]') -> 'Motion'
```
