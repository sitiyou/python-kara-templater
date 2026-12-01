# Motion, Keyframes & Presets

## `Motion`

Declarative keyframe or shader-driven motion for a draw or group.

```python
class Motion:
    keyframes: tuple
    program: Union
    start: Union
    duration: Union
    parameters: tuple
```

### Methods

- `Motion.shader(program: 'str', *, start: 'float | None' = None, duration: 'float | None' = None, parameters: 'Sequence[float]' = ()) -> 'Motion'` — Bind a registered ShaderMotion program by name.
- `Motion.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene Motion wire format.

## `Keyframe`

Pose keyframe on a draw's local or scene clock (seconds).

```python
class Keyframe:
    time: float
    x: float
    y: float
    scale_x: float
    scale_y: float
    rotation: float
    opacity: float
    easing: Union
```

## `ShaderMotion`

Custom WGSL offset motion compiled natively by Naga inside libkara_core.

The WGSL function must have signature:
`fn <entry>(p: f32, ...arity f32 args) -> vec2<f32>`
returning a parent-space offset in script pixels for normalized progress `p` in [0, 1].

```python
class ShaderMotion:
    name: str
    wgsl: str
    entry: str
    arity: int
```

### Methods

- `ShaderMotion.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust MotionProgram::Wgsl wire format.

## `TransitionPreset`

Built-in enter/exit transition preset for a lyric Track.

```python
class TransitionPreset:
    enter: Literal
    exit: Literal
    enter_duration: float
    exit_duration: float
    stagger: float
    enter_unit: Literal
    exit_unit: Literal
    seed: int
```

### Methods

- `TransitionPreset.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust transitions::preset::Preset wire format.

## `TransitionKind`

```python
def TransitionKind(*args, **kwargs)
```

## `TransitionUnit`

```python
def TransitionUnit(*args, **kwargs)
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
