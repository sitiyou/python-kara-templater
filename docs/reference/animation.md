# Animation and timing

Pure state and property animation, easing curves, and typed composition on second-based clocks.

Related guides: [Animation and timing](../guides/animation.md) · [Core concepts](../concepts.md) · [All public symbols](README.md#symbol-index)

## Contents

**Classes:** [`Animation`](#animation) · [`AnimationClip`](#animationclip) · [`AnimationSequence`](#animationsequence) · [`BackRate`](#backrate) · [`Canvas`](#canvas) · [`Crossing`](#crossing) · [`CrossingFront`](#crossingfront) · [`CurveIn`](#curvein) · [`DriftOut`](#driftout) · [`FadeIn`](#fadein) · [`FadeOut`](#fadeout) · [`FrontTarget`](#fronttarget) · [`Glyph`](#glyph) · [`Jump`](#jump) · [`KeyframeFront`](#keyframefront) · [`LengthExpr`](#lengthexpr) · [`LyricFront`](#lyricfront) · [`Note`](#note) · [`OnCrossing`](#oncrossing) · [`ProgressCurve`](#progresscurve) · [`ScalePulse`](#scalepulse) · [`ShaderMotion`](#shadermotion) · [`Slide`](#slide) · [`StateAnimation`](#stateanimation) · [`StateFunction`](#statefunction) · [`StateKeyframe`](#statekeyframe) · [`StatePatch`](#statepatch) · [`SweepFront`](#sweepfront) · [`TimeExpr`](#timeexpr) · [`TimeSpan`](#timespan) · [`Timeline`](#timeline) · [`Transform`](#transform) · [`Tween`](#tween) · [`VisualState`](#visualstate)

**Functions:** [`ease_in`](#ease_in) · [`ease_in_out`](#ease_in_out) · [`ease_out`](#ease_out) · [`linear_rate`](#linear_rate) · [`smooth_rate`](#smooth_rate) · [`smoother_rate`](#smoother_rate) · [`there_and_back`](#there_and_back) · [`wgsl_offset`](#wgsl_offset)

**Types & constants:** [`Channel`](#channel)

## Animation

*class* · [Source](../../kara_templater/parameters.py#L120)

Animation.duration reads the requested animation duration or its bound interval.

```python
Animation()
```

## AnimationClip

*dataclass* · [Source](../../kara_templater/scene_animation.py#L721)

A positive-duration state animation starting at local clock seconds.

compose applies the animation to the current state in declaration order,
after evaluating captured channel writes. Each composed clip retains its
own clock. hold retains final written channels; breakpoints are offsets from the clip
start. Negative starts support visibility extended before a preserved clock
origin. The owning node validates that the absolute start is nonnegative;
nested sequences and Timeline still start at zero or later.

```python
AnimationClip(
    start: float,
    duration: float,
    animation: StateAnimation,
    hold: bool = True,
    breakpoints: tuple[float, ...] = (),
    compose: bool = False,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `start` | `float` | `required` |
| `duration` | `float` | `required` |
| `animation` | `StateAnimation` | `required` |
| `hold` | `bool` | `True` |
| `breakpoints` | `tuple[float, ...]` | `()` |
| `compose` | `bool` | `False` |

### AnimationClip.end

The local clip start plus duration, in seconds.

Type: `float`.

## AnimationSequence

*dataclass* · [Source](../../kara_templater/scene_animation.py#L1075)

A nested schedule evaluated by the same clip evaluator as a visual node.

Build through Timeline.animation. Duration is the schedule's local length;
normalized outer progress maps onto that length. There is no secondary
evaluator or incremental playback state.

```python
AnimationSequence(
    clips: tuple[AnimationClip, ...],
    duration: float,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `clips` | `tuple[AnimationClip, ...]` | `required` |
| `duration` | `float` | `required` |

### AnimationSequence.breakpoints

Normalized internal boundaries, including nested child boundaries.

Type: `tuple[float, ...]`.

### AnimationSequence.channels

All channels written by the schedule.

Type: `frozenset[Channel]`.

### AnimationSequence.sample

Evaluate the immutable schedule at normalized outer progress.

```python
AnimationSequence.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## BackRate

*dataclass* · [Source](../../kara_templater/easing.py#L72)

Piecewise rise, hold and fall on normalized progress, independent of clocks.

```python
BackRate(
    peak_at: float,
    return_at: float,
    rise: Callable[[float], float],
    fall: Callable[[float], float],
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `peak_at` | `float` | `required` |
| `return_at` | `float` | `required` |
| `rise` | `Callable[[float], float]` | `required` |
| `fall` | `Callable[[float], float]` | `required` |

### BackRate.__call__

Evaluate the configured rise, hold or fall without advancing state.

```python
BackRate.__call__(
    progress: float,
) -> float
```

## Canvas

*class* · [Source](../../kara_templater/parameters.py#L108)

Canvas.height reads the document's vertical script resolution.

```python
Canvas()
```

## Channel

*type alias*

```python
type Channel = Literal['position', 'scale', 'rotation', 'skew', 'opacity', 'face_opacity', 'fill', 'outline', 'border', 'blur', 'shadow']
```

## Crossing

*dataclass* · [Source](../../kara_templater/fronts.py#L23)

Arrival at a layout coordinate in local seconds, with signed travel direction.

```python
Crossing(
    seconds: float,
    direction: Literal[-1, 1],
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `seconds` | `float` | `required` |
| `direction` | `Literal[-1, 1]` | `required` |

## CrossingFront

*protocol* · [Source](../../kara_templater/fronts.py#L31)

A front that also reports arrivals in time order, once per traversal.

### CrossingFront.at

Return the position on the layout axis at local seconds.

```python
CrossingFront.at(
    seconds: float,
    /,
) -> float
```

### CrossingFront.crossings

Return each traversal of this position in chronological order.

```python
CrossingFront.crossings(
    position: float,
    /,
) -> tuple[Crossing, ...]
```

## CurveIn

*dataclass* · [Source](../../kara_templater/scene_animation.py#L616)

Reveal text along a quadratic local-offset trajectory to its base pose.

offset is the initial parent-space displacement and bend is the quadratic
control offset; the final offset is zero. scale and rotation are the initial
relative scale factor and added degrees. rate eases trajectory, pose and
opacity together. Omitted pivot follows LyricRule's measured-center policy.

```python
CurveIn(
    offset: Vec2 = Vec2(x=-40, y=24),
    bend: Vec2 = Vec2(x=20, y=-36),
    scale: float = 0.85,
    rotation: float = -12,
    pivot: Vec2 | None = None,
    rate: Callable[[float], float] = smooth_rate,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `offset` | `Vec2` | `Vec2(x=-40, y=24)` |
| `bend` | `Vec2` | `Vec2(x=20, y=-36)` |
| `scale` | `float` | `0.85` |
| `rotation` | `float` | `-12` |
| `pivot` | `Vec2 \| None` | `None` |
| `rate` | `Callable[[float], float]` | `smooth_rate` |

### CurveIn.channels

Relative position, scale, rotation and opacity.

Type: `frozenset[Channel]`.

### CurveIn.sample

Use the common relative transform to follow the authored curve.

```python
CurveIn.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## DriftOut

*dataclass* · [Source](../../kara_templater/scene_animation.py#L575)

Drift away while shrinking and fading, using the common relative transform.

offset is the total displacement in parent-space script pixels. scale is the
final factor on captured scale; pivot is local. rate controls travel, shrink
and fade over normalized progress. travel_rate overrides only displacement
easing (None follows rate); linear_rate gives constant-speed travel. Duration and any pause belong to binding.
An omitted pivot uses the local origin on direct objects and the measured
target center when bound with LyricRule. Vec2() explicitly selects the origin.

```python
DriftOut(
    offset: Vec2 = Vec2(x=0, y=-36),
    scale: float = 0.96,
    pivot: Vec2 | None = None,
    rate: Callable[[float], float] = smooth_rate,
    travel_rate: Callable[[float], float] | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `offset` | `Vec2` | `Vec2(x=0, y=-36)` |
| `scale` | `float` | `0.96` |
| `pivot` | `Vec2 \| None` | `None` |
| `rate` | `Callable[[float], float]` | `smooth_rate` |
| `travel_rate` | `Callable[[float], float] \| None` | `None` |

### DriftOut.channels

Travel/pivot, relative scale and captured opacity.

Type: `frozenset[Channel]`.

### DriftOut.sample

Apply the same transform an author can express with custom callbacks.

```python
DriftOut.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## FadeIn

*dataclass* · [Source](../../kara_templater/scene_animation.py#L457)

Reveal the incoming opacity from zero, using normalized progress.

The final opacity is the captured base opacity, including any prior held
animation. This works identically on a drawing or a visual parent.

```python
FadeIn(
    rate: Callable[[float], float] = linear_rate,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `rate` | `Callable[[float], float]` | `linear_rate` |

### FadeIn.channels

Only opacity is written.

Type: `frozenset[Channel]`.

### FadeIn.sample

Reveal the captured opacity without changing other channels.

```python
FadeIn.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## FadeOut

*dataclass* · [Source](../../kara_templater/scene_animation.py#L477)

Reduce the incoming opacity to zero, using normalized progress.

```python
FadeOut(
    rate: Callable[[float], float] = linear_rate,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `rate` | `Callable[[float], float]` | `linear_rate` |

### FadeOut.channels

Only opacity is written.

Type: `frozenset[Channel]`.

### FadeOut.sample

Fade the captured opacity without changing other channels.

```python
FadeOut.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## FrontTarget

*dataclass* · [Source](../../kara_templater/fronts.py#L70)

A layout center projected onto a front, with an absolute clock origin.

center is a point in the layout parent's pixels. position uses the provider's
axis units. Arrivals are in local seconds, independent of visual transforms.

```python
FrontTarget(
    id: str,
    center: Vec2,
    position: float,
    front: SweepFront,
    time_origin: float,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `id` | `str` | `required` |
| `center` | `Vec2` | `required` |
| `position` | `float` | `required` |
| `front` | `SweepFront` | `required` |
| `time_origin` | `float` | `required` |

### FrontTarget.arrivals

Select visits to the layout point for an animation or an emission schedule.

```python
FrontTarget.arrivals(
    *,
    action: str,
    occurrence: Literal['first', 'each'] = 'each',
    direction: Literal[-1, 1] | None = None,
) -> tuple[Crossing, ...]
```

## Glyph

*class* · [Source](../../kara_templater/parameters.py#L102)

Glyph.font_size reads the current body or reading's authored font size.

```python
Glyph()
```

## Jump

*dataclass* · [Source](../../kara_templater/scene_animation.py#L493)

Move up and return to the captured position over normalized progress.

Height is in script pixels; a negative height moves downward. Durations and
lyric timing anchors belong to clip binding, not to this animation.

```python
Jump(
    height: float = 12,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `height` | `float` | `12` |

### Jump.channels

Only position is written.

Type: `frozenset[Channel]`.

### Jump.sample

Return the captured position exactly at both endpoints.

```python
Jump.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## KeyframeFront

*dataclass* · [Source](../../kara_templater/fronts.py#L40)

Piecewise-linear (local seconds, axis position) keys with held endpoints.

Two consecutive keys at the same time describe a jump. A moving segment
owns its arrival endpoint. Leaving a hold or reversing at that endpoint
does not emit a second arrival there.

```python
KeyframeFront(
    keys: tuple[tuple[float, float], ...],
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `keys` | `tuple[tuple[float, float], ...]` | `required` |

### KeyframeFront.at

Sample the position, taking the new value exactly at a jump.

```python
KeyframeFront.at(
    seconds: float,
    /,
) -> float
```

### KeyframeFront.crossings

Find every arrival, including all positions passed by an instantaneous jump.

```python
KeyframeFront.crossings(
    position: float,
    /,
) -> tuple[Crossing, ...]
```

## LengthExpr

*dataclass* · [Source](../../kara_templater/parameters.py#L80)

A script-pixel length measured from a glyph or canvas at preparation.

```python
LengthExpr()
```

### LengthExpr.clamp

Limit the resolved value to inclusive bounds in the parameter's units.

```python
LengthExpr.clamp(
    minimum: float,
    maximum: float,
) -> Self
```

### LengthExpr.to_portable

Return the relative field and ordered arithmetic steps for a portable template.

```python
LengthExpr.to_portable() -> dict[str, object]
```

## LyricFront

*dataclass* · [Source](../../kara_templater/fronts.py#L122)

A painted body sweep for one lyric unit. Sample at original song seconds.

The point is in the line's layout space. A copied line's target delay
shifts its clock while leaving these source measurements reusable.

```python
LyricFront(
    unit: int,
    time: TimeSpan,
    point: Callable[[float], Vec2],
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `unit` | `int` | `required` |
| `time` | `TimeSpan` | `required` |
| `point` | `Callable[[float], Vec2]` | `required` |

## Note

*class* · [Source](../../kara_templater/parameters.py#L114)

Note.duration reads the source timing interval, including each repeat.

```python
Note()
```

## OnCrossing

*dataclass* · [Source](../../kara_templater/fronts.py#L96)

Start an animation on first or every arrival at a fixed layout coordinate.

The front and returned animation clips use the same local clock in seconds.
Optional direction filtering happens before selecting the first arrival.

```python
OnCrossing(
    animation: StateAnimation,
    duration: float,
    occurrence: Literal['first', 'each'] = 'first',
    direction: Literal[-1, 1] | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `animation` | `StateAnimation` | `required` |
| `duration` | `float` | `required` |
| `occurrence` | `Literal['first', 'each']` | `'first'` |
| `direction` | `Literal[-1, 1] \| None` | `None` |

### OnCrossing.bind

Bind on the target's layout clock and include its ID in capability errors.

```python
OnCrossing.bind(
    target: FrontTarget,
) -> tuple[AnimationClip, ...]
```

## ProgressCurve

*dataclass* · [Source](../../kara_templater/easing.py#L97)

Monotone piecewise linear (normalized time, progress) knots.

Repeated progress values represent pauses. Repeated times are forbidden;
instantaneous timing is represented by a zero-duration HighlightPass.

```python
ProgressCurve(
    knots: tuple[tuple[float, float], ...] = ((0, 0), (1, 1)),
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `knots` | `tuple[tuple[float, float], ...]` | `((0, 0), (1, 1))` |

### ProgressCurve.arrival

Earliest normalized time reaching progress, including plateau starts.

```python
ProgressCurve.arrival(
    progress: float,
) -> float
```

### ProgressCurve.at

Evaluate normalized sweep progress from this piecewise-linear curve.

```python
ProgressCurve.at(
    time_fraction: float,
) -> float
```

### ProgressCurve.cubic_bezier

Approximate a normalized cubic Bézier with shared CPU and hook knots.

The endpoints are (0, 0) and (1, 1). The x controls specify normalized
time, and the y controls specify normalized progress. All controls
must be finite and within 0..1. The piecewise-linear result differs from
the Bézier by at most 0.0001 in progress at the same normalized time.

```python
ProgressCurve.cubic_bezier(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
) -> Self
```

### ProgressCurve.two_stage

Construct a piecewise-linear progress curve through one explicit time/progress breakpoint.

```python
ProgressCurve.two_stage(
    *,
    time_fraction: float,
    progress_fraction: float,
) -> Self
```

## ScalePulse

*dataclass* · [Source](../../kara_templater/scene_animation.py#L517)

Scale up and back around a fixed local pivot over normalized progress.

peak multiplies the captured scale; values between zero and one shrink.
peak_at locates the peak within normalized progress (strictly between 0 and 1).
rate eases each attack/release phase; the default has zero endpoint velocity.
Position is adjusted to preserve
the pivot under existing scale, rotation and skew. Binding chooses duration
and lyric anchors; this animation works on ordinary objects and groups too.
An omitted pivot uses the local origin on direct objects and the measured
target center when bound with LyricRule. Vec2() explicitly selects the origin.

```python
ScalePulse(
    pivot: Vec2 | None = None,
    peak: float = 1.1,
    peak_at: float = 0.5,
    rate: Callable[[float], float] = smooth_rate,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `pivot` | `Vec2 \| None` | `None` |
| `peak` | `float` | `1.1` |
| `peak_at` | `float` | `0.5` |
| `rate` | `Callable[[float], float]` | `smooth_rate` |

### ScalePulse.channels

Scale and pivot compensation both participate in conflict detection.

Type: `frozenset[Channel]`.

### ScalePulse.sample

Return the captured state at endpoints and preserve all other channels.

```python
ScalePulse.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## ShaderMotion

*dataclass* · [Source](../../kara_templater/scene_animation.py#L692)

Affine GPU animation with a seekable Python evaluator for state capture.

The GLSL body receives normalized progress p, parameters at data via item(),
and mutable local channels pos, scale, skew, angle (degrees), alpha, pen
(outline radius), fill and outline (RGB in 0..1).
basisOf(scale, skew, angle) returns the local linear transform.
Supply the same motion in function throughout the clip for CPU state capture.

```python
ShaderMotion(
    function: Callable[[VisualState, float], VisualState],
    channels: frozenset[Channel] = frozenset({'blur', 'border', 'face_opacity', 'fill', 'opacity', 'outline', 'position', 'rotation', 'scale', 'shadow', 'skew'}),
    source: str = '',
    parameters: tuple[float, ...] = (),
    progress_scale: float = 1.0,
    progress_offset: float = 0.0,
    functions: str = '',
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `function` | `Callable[[VisualState, float], VisualState]` | `required` |
| `channels` | `frozenset[Channel]` | `frozenset({'blur', 'border', 'face_opacity', 'fill', 'opacity', 'outline', 'position', 'rotation', 'scale', 'shadow', 'skew'})` |
| `source` | `str` | `''` |
| `parameters` | `tuple[float, ...]` | `()` |
| `progress_scale` | `float` | `1.0` |
| `progress_offset` | `float` | `0.0` |
| `functions` | `str` | `''` |

### ShaderMotion.sample

Evaluate the same local motion at a scene clock boundary.

```python
ShaderMotion.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## Slide

*dataclass* · [Source](../../kara_templater/scene_animation.py#L421)

Translate by a relative offset in script pixels and fade over the bound interval.

An entrance moves from offset to rest. By default it reaches full opacity
in the first quarter. Set fast_reveal=False to fade along the travel curve.
An exit moves from rest to offset and fades throughout. Hook playback
interpolates eligible intervals directly from the offset and easing.

```python
Slide(
    offset: Vec2,
    entering: bool,
    fast_reveal: bool = True,
    rate: Callable[[float], float] = smooth_rate,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `offset` | `Vec2` | `required` |
| `entering` | `bool` | `required` |
| `fast_reveal` | `bool` | `True` |
| `rate` | `Callable[[float], float]` | `smooth_rate` |

### Slide.channels

Move and fade relative to the captured state.

Type: `frozenset[Channel]`.

### Slide.sample

Evaluate the pose at normalized progress.

```python
Slide.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## StateAnimation

*protocol* · [Source](../../kara_templater/scene_animation.py#L284)

Protocol for a pure normalized-progress state animation with explicitly declared written channels.

Implement sample without depending on prior frame evaluation.

### StateAnimation.channels

The explicit set of VisualState channels this animation may write.

Type: `frozenset[Channel]`.

### StateAnimation.sample

Evaluate normalized clip progress from the incoming state without prior-frame state.

```python
StateAnimation.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## StateFunction

*dataclass* · [Source](../../kara_templater/scene_animation.py#L673)

Custom pure evaluator. Declare written channels for conflict detection.

Randomness must be tied to object identity, not callback invocation order.
Standalone outputs require a compilable animation declaration.

```python
StateFunction(
    function: Callable[[VisualState, float], VisualState],
    channels: frozenset[Channel] = frozenset({'blur', 'border', 'face_opacity', 'fill', 'opacity', 'outline', 'position', 'rotation', 'scale', 'shadow', 'skew'}),
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `function` | `Callable[[VisualState, float], VisualState]` | `required` |
| `channels` | `frozenset[Channel]` | `frozenset({'blur', 'border', 'face_opacity', 'fill', 'opacity', 'outline', 'position', 'rotation', 'scale', 'shadow', 'skew'})` |

### StateFunction.sample

Call the custom normalized-progress evaluator with the incoming visual state.

```python
StateFunction.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## StateKeyframe

*dataclass* · [Source](../../kara_templater/scene_animation.py#L654)

A target reached at a positive local time, with an incoming easing curve.

```python
StateKeyframe(
    time: float,
    target: StatePatch,
    rate: Callable[[float], float] = linear_rate,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `time` | `float` | `required` |
| `target` | `StatePatch` | `required` |
| `rate` | `Callable[[float], float]` | `linear_rate` |

## StatePatch

*dataclass* · [Source](../../kara_templater/scene_animation.py#L185)

A sparse set of VisualState targets for interpolation.

Omitted channels retain the incoming state.

```python
StatePatch(
    *,
    position: Vec2 | None = None,
    scale: Vec2 | None = None,
    rotation: float | None = None,
    skew: Vec2 | None = None,
    opacity: float | None = None,
    face_opacity: float | None = None,
    fill: Color | None = None,
    outline: Color | None = None,
    border: float | None = None,
    blur: float | None = None,
    shadow: Vec2 | None = None,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `position` | `Vec2 \| None` | `None` |
| `scale` | `Vec2 \| None` | `None` |
| `rotation` | `float \| None` | `None` |
| `skew` | `Vec2 \| None` | `None` |
| `opacity` | `float \| None` | `None` |
| `face_opacity` | `float \| None` | `None` |
| `fill` | `Color \| None` | `None` |
| `outline` | `Color \| None` | `None` |
| `border` | `float \| None` | `None` |
| `blur` | `float \| None` | `None` |
| `shadow` | `Vec2 \| None` | `None` |

### StatePatch.channels

The channels explicitly supplied by this sparse patch.

Type: `frozenset[Channel]`.

### StatePatch.interpolate

Interpolate supplied targets from the base state, preserving omitted channels.

```python
StatePatch.interpolate(
    base: VisualState,
    progress: float,
) -> VisualState
```

## SweepFront

*protocol* · [Source](../../kara_templater/fronts.py#L15)

A position on a layout axis at local seconds, independent of prior queries.

### SweepFront.at

Return the position on the layout axis at local seconds.

```python
SweepFront.at(
    seconds: float,
    /,
) -> float
```

## TimeExpr

*dataclass* · [Source](../../kara_templater/parameters.py#L91)

Seconds measured from a timing interval or its bound animation.

```python
TimeExpr()
```

### TimeExpr.clamp

Limit the resolved value to inclusive bounds in the parameter's units.

```python
TimeExpr.clamp(
    minimum: float,
    maximum: float,
) -> Self
```

### TimeExpr.to_portable

Return the relative field and ordered arithmetic steps for a portable template.

```python
TimeExpr.to_portable() -> dict[str, object]
```

## TimeSpan

*dataclass* · [Source](../../kara_templater/scene_animation.py#L81)

A finite seconds interval, including zero-length timing spans.

The binding context determines whether its endpoints are absolute or local.

```python
TimeSpan(
    start: float,
    end: float,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `start` | `float` | `required` |
| `end` | `float` | `required` |

### TimeSpan.duration

The seconds difference between end and start.

Type: `float`.

### TimeSpan.interval

This seconds interval, suitable for Timeline.play(during=...).

Type: `TimeSpan`.

## Timeline

*class* · [Source](../../kara_templater/scene_animation.py#L974)

Author sequential/parallel plays. Times are local to the object's birth.

```python
Timeline()
```

### Timeline.animation

Freeze this schedule as an animation reusable on any visual target.

The containing clip's duration scales the entire schedule, including
waits and repeats. Interior boundaries propagate into ordinary sampling.

Type: `AnimationSequence`.

### Timeline.clips

The validated immutable AnimationClip schedule for assignment to an object.

Type: `tuple[AnimationClip, ...]`.

### Timeline.keyframes

Reach successive targets at local seconds, retaining completed values.

Times must increase strictly from zero. Each frame interpolates its
declared channels from the state at the preceding frame's time; omitted
channels retain their existing animations/state. The entire insertion
is validated before changing the timeline.

```python
Timeline.keyframes(
    *frames: StateKeyframe,
    at: float | None = None,
) -> Timeline
```

### Timeline.play

Schedule animations; breakpoints are seconds from this play's start.

All parallel animations receive these sampling boundaries. Repeating the
timeline preserves them relative to each copied clip.

```python
Timeline.play(
    *animations: StateAnimation,
    duration: float,
    at: float | None = None,
    hold: bool = True,
    breakpoints: tuple[float, ...] = (),
) -> Timeline
```

### Timeline.repeat

Repeat a complete schedule while preserving clip-local clocks and breakpoints.

```python
Timeline.repeat(
    count: int,
) -> Timeline
```

### Timeline.wait

Advance the local seconds cursor without scheduling an animation.

```python
Timeline.wait(
    duration: float,
) -> Timeline
```

## Transform

*dataclass* · [Source](../../kara_templater/scene_animation.py#L301)

Custom relative motion from normalized progress, with inferred channels.

Each supplied value is constant or a pure function of progress in 0..1.
offset adds parent-space script pixels; scale multiplies captured scale
(a scalar applies to both axes); rotation adds degrees; opacity multiplies
captured opacity. Omitted fields do not write their channels. Constant values
apply throughout the clip, rather than interpolating toward that value.

Scaling/rotation preserve the local pivot's transformed position before
applying offset. Both therefore also write position. StateFunction remains
available for custom behavior needing the complete incoming VisualState.
An omitted pivot uses the local origin on direct objects; LyricRule resolves
it to the measured target center. With pivot_space="parent", scaling and
rotation act along parent axes about a fixed parent-space point. Pass Vec2() to explicitly keep the origin.

```python
Transform(
    *,
    offset: Vec2 | Callable[[float], Vec2] | None = None,
    scale: float | Vec2 | Callable[[float], float | Vec2] | None = None,
    rotation: float | Callable[[float], float] | None = None,
    opacity: float | Callable[[float], float] | None = None,
    pivot: Vec2 | None = None,
    pivot_space: Literal['local', 'parent'] = 'local',
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `offset` | `Vec2 \| Callable[[float], Vec2] \| None` | `None` |
| `scale` | `float \| Vec2 \| Callable[[float], float \| Vec2] \| None` | `None` |
| `rotation` | `float \| Callable[[float], float] \| None` | `None` |
| `opacity` | `float \| Callable[[float], float] \| None` | `None` |
| `pivot` | `Vec2 \| None` | `None` |
| `pivot_space` | `Literal['local', 'parent']` | `'local'` |

### Transform.channels

Infer writes from supplied fields, including pivot compensation.

Type: `frozenset[Channel]`.

### Transform.sample

Apply relative values to the captured state, independently of seek order.

```python
Transform.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## Tween

*dataclass* · [Source](../../kara_templater/scene_animation.py#L399)

Interpolate a StatePatch from the incoming VisualState using normalized progress and an easing rate.

The patch determines the written channels.

```python
Tween(
    target: StatePatch,
    rate: Callable[[float], float] = linear_rate,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `target` | `StatePatch` | `required` |
| `rate` | `Callable[[float], float]` | `linear_rate` |

### Tween.channels

The channels written by the target StatePatch.

Type: `frozenset[Channel]`.

### Tween.sample

Interpolate the target patch using eased normalized progress.

```python
Tween.sample(
    base: VisualState,
    progress: float,
) -> VisualState
```

## VisualState

*dataclass* · [Source](../../kara_templater/scene_animation.py#L115)

Finite drawing state in script pixels, degrees, RGB colors, and opacity 0 through 1.

Transforms and opacity compose through the scene hierarchy. Each drawing's
face_opacity multiplies opacity for its fill and outline. Its shadow_opacity
multiplies opacity for its drop shadow.

```python
VisualState(
    position: Vec2 = Vec2(x=0, y=0),
    scale: Vec2 = Vec2(x=1, y=1),
    rotation: float = 0,
    skew: Vec2 = Vec2(x=0, y=0),
    opacity: float = 1,
    fill: Color = Color(red=255, green=255, blue=255),
    outline: Color = Color(red=0, green=0, blue=0),
    border: float = 0,
    blur: float = 0,
    shadow: Vec2 = Vec2(x=0, y=0),
    shadow_opacity: float = 1,
    face_opacity: float = 1,
)
```

### Fields

| Name | Type | Default |
| --- | --- | --- |
| `position` | `Vec2` | `Vec2(x=0, y=0)` |
| `scale` | `Vec2` | `Vec2(x=1, y=1)` |
| `rotation` | `float` | `0` |
| `skew` | `Vec2` | `Vec2(x=0, y=0)` |
| `opacity` | `float` | `1` |
| `fill` | `Color` | `Color(red=255, green=255, blue=255)` |
| `outline` | `Color` | `Color(red=0, green=0, blue=0)` |
| `border` | `float` | `0` |
| `blur` | `float` | `0` |
| `shadow` | `Vec2` | `Vec2(x=0, y=0)` |
| `shadow_opacity` | `float` | `1` |
| `face_opacity` | `float` | `1` |

### VisualState.singular

Whether this linear map collapses filled geometry to zero area.

Type: `bool`.

### VisualState.transform

Local shear, axis scale, clockwise rotation, then translation.

Type: `Affine2D`.

## ease_in

*function* · [Source](../../kara_templater/easing.py#L14)

An accelerating scalar easing curve for normalized progress.

```python
ease_in(
    p: float,
) -> float
```

## ease_in_out

*function* · [Source](../../kara_templater/easing.py#L24)

A scalar easing curve that accelerates then decelerates across normalized progress.

```python
ease_in_out(
    p: float,
) -> float
```

## ease_out

*function* · [Source](../../kara_templater/easing.py#L19)

A decelerating scalar easing curve for normalized progress.

```python
ease_out(
    p: float,
) -> float
```

## linear_rate

*function* · [Source](../../kara_templater/scene_animation.py#L62)

Return normalized Scene animation progress unchanged.

```python
linear_rate(
    progress: float,
) -> float
```

## smooth_rate

*function* · [Source](../../kara_templater/scene_animation.py#L67)

Ease Scene animation progress smoothly between endpoints.

```python
smooth_rate(
    progress: float,
) -> float
```

## smoother_rate

*function* · [Source](../../kara_templater/scene_animation.py#L72)

Quintic easing with zero velocity and acceleration at both endpoints.

Input is normalized progress in [0, 1]; outside that interval the polynomial
extrapolates. Use as a rate for shared animations or inside custom curves.

```python
smoother_rate(
    progress: float,
) -> float
```

## there_and_back

*function* · [Source](../../kara_templater/easing.py#L51)

Use as a rate directly, or configure a peak, hold, rise and fall.

```python
there_and_back(
    p: float,
    *,
    peak_at: float = 0.5,
    return_at: float | None = None,
    rise: Callable[[float], float] = linear_rate,
    fall: Callable[[float], float] = linear_rate,
) -> float
```

```python
there_and_back(
    p: None = None,
    *,
    peak_at: float = 0.5,
    return_at: float | None = None,
    rise: Callable[[float], float] = linear_rate,
    fall: Callable[[float], float] = linear_rate,
) -> BackRate
```

## wgsl_offset

*function* · [Source](../../kara_templater/wgsl_motion.py#L72)

Bind one WGSL function returning a parent-space offset in script pixels.

The first f32 argument is normalized clip progress. Remaining f32 arguments
receive positional parameters. Return vec2<f32> built from scalar expressions.
The portable subset supports let bindings, arithmetic, sin, cos, abs, min,
max, clamp, floor, ceil, sqrt and pow. Scene evaluation and tile coverage
use the same source. Pass the result to animate, OnCrossing or LyricRule.

```python
wgsl_offset(
    source: str,
    *parameters: float,
    entry: str = 'offset',
) -> ShaderMotion
```
