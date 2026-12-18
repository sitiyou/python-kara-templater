"""Composable lettering, focus and layout for timed captions."""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal

from . import _core
from .fonts import FontSource, resolve_font
from .motion import Motion
from .paint import Brush, DrawGradient, MaterialClip, ShaderPaint, VariableBlur
from .path import Contour, VectorPath
from .scene import PathDraw, Scene
from .types import Color, Vec2

_ORIGIN = Vec2()
_BRUSH = Brush()
CaptionDirection = Literal[
    "left_to_right", "right_to_left", "top_to_bottom", "bottom_to_top"
]
_DIRECTIONS = {
    "left_to_right": Vec2(1, 0),
    "right_to_left": Vec2(-1, 0),
    "top_to_bottom": Vec2(0, 1),
    "bottom_to_top": Vec2(0, -1),
}


def _unit(direction: CaptionDirection | float) -> Vec2:
    if isinstance(direction, str):
        if direction not in _DIRECTIONS:
            raise ValueError(f"unknown direction {direction}")
        return _DIRECTIONS[direction]
    angle = math.radians(direction)
    return Vec2(math.cos(angle), math.sin(angle))


def _positive(*values: float) -> None:
    if any(not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("expected positive finite caption dimensions and durations")


def _clip(
    scene: Scene, shader: ShaderPaint, *args: float | Color | tuple[float, float]
) -> MaterialClip:
    scene.register_material(shader)
    return MaterialClip(shader.name, arguments=args, target="all")


# Both the standalone filter and ink development use the same soft threshold.
_LEVELS = """
fn alphaLevels(value: f32, low: f32, high: f32) -> f32 {
    return smoothstep(low, high, value);
}
"""
_LEVELS_SHADER = ShaderPaint(
    "alpha_levels",
    _LEVELS
    + """
fn shade(c: vec4<f32>, ctx: KaraPaintContext, low: f32, high: f32) -> vec4<f32> {
    return vec4<f32>(c.rgb, c.a*alphaLevels(ctx.coverage, low, high));
}
""",
)


@dataclass(frozen=True, slots=True)
class AlphaLevels:
    """Gate mask opacity between two coverage thresholds without changing the ink colour."""

    low: float = 0.25
    high: float = 0.75

    def __post_init__(self) -> None:
        if not 0 <= self.low < self.high <= 1:
            raise ValueError("require 0 <= low < high <= 1")

    def clip(self, scene: Scene) -> MaterialClip:
        """Apply to a text draw, path or lyric material."""
        return _clip(scene, _LEVELS_SHADER, self.low, self.high)


@dataclass(frozen=True, slots=True)
class LinearField:
    """Project local coordinates onto a direction in clockwise degrees or a named axis."""

    direction: CaptionDirection | float = "left_to_right"

    @property
    def axis(self) -> Vec2:
        return _unit(self.direction)

    def sample(self, point: Vec2) -> float:
        """Return signed distance along the axis, in local pixels."""
        axis = self.axis
        return point.x * axis.x + point.y * axis.y

    def bounds(
        self, width: float, height: float, origin: Vec2 = _ORIGIN
    ) -> tuple[float, float]:
        """Project a box with its bottom left at zero."""
        _positive(width, height)
        dots = [
            self.sample(Vec2(x, y) - origin) for x in (0, width) for y in (-height, 0)
        ]
        return min(dots), max(dots)


_INK_SHADER = ShaderPaint(
    "ink_develop",
    _LEVELS
    + """
fn shade(c: vec4<f32>, ctx: KaraPaintContext, duration: f32, levels: vec2<f32>,
         softness: f32, erosion: f32, variation: f32, grain: f32, seed: f32,
         scale: f32, trim: f32) -> vec4<f32> {
    let p = ctx.local * scale;
    let face = c.a*(1.0-trim*smoothstep(0.0, 11.0, p.y));
    let t = 30.0*ctx.time/duration;
    if t >= 30.0 { return vec4<f32>(c.rgb, face); }
    let q = p/grain + vec2<f32>(seed*3.7, seed*9.1);
    let wash = 0.135*cos(q.x*0.035 + q.y*0.012 - 0.9) + 0.035*sin(q.x*0.17 - q.y*0.086);
    let tips = 0.27*smoothstep(-15.0, 2.0, p.y) + 0.17*smoothstep(44.0, 66.0, -p.y);
    let rough = 0.024*sin(q.x*0.81 + q.y*0.53)*sin(q.y*1.27);
    let drift = variation*(wash + rough) - erosion*(tips + 0.04*smoothstep(155.0, 286.0, p.x));
    let density = ctx.coverage + drift*(1.0-smoothstep(14.0, 21.0, t));
    let edge = mix(levels.x, levels.y, smoothstep(13.0, 23.0, t));
    let core = alphaLevels(density, edge-1.3*softness, edge+0.7*softness);
    let joins = smoothstep(23.5, 29.0, t - clamp(0.003*p.x, 0.0, 1.0));
    return vec4<f32>(c.rgb, face*smoothstep(4.5, 16.5, t)*mix(core, 1.0, joins));
}
""",
)

_MASK_SHADER = ShaderPaint(
    "opacity_mask",
    """
fn shade(c: vec4<f32>, ctx: KaraPaintContext, axis: vec2<f32>, range: vec2<f32>,
         start: f32, duration: f32, feather: f32) -> vec4<f32> {
    let t = clamp((ctx.time-start)/duration, 0.0, 1.0);
    let d = dot(ctx.local,axis) - mix(range.x-feather, range.y+feather,t);
    return vec4<f32>(c.rgb, c.a*smoothstep(-feather,feather,d));
}
""",
)


@dataclass(frozen=True, slots=True)
class InkDevelop:
    """Develop dense strokes first, then admit fine joins through a soft coverage threshold."""

    duration: float = 1
    blur: tuple[float, float] = (4.6, 0)
    threshold: tuple[float, float] = (0.70, 0.64)
    softness: float = 0.245
    erosion: float = 1
    irregularity: float = 1
    grain_scale: float = 1
    seed: int = 0
    trim_baseline: bool = False

    def __post_init__(self) -> None:
        _positive(self.duration, self.softness, self.grain_scale)
        if not all(0 <= x <= 1 for x in self.threshold) or not all(
            0 <= x < math.inf for x in (*self.blur, self.erosion, self.irregularity)
        ):
            raise ValueError("invalid ink thresholds, blur or edge variation")


@dataclass(frozen=True, slots=True)
class FocusSweep:
    """Sweep focus along an axis, clockwise angle, radius or distance from a polyline.

    Optional keys give elapsed seconds and local boundary coordinates for art-directed timing.
    """

    direction: (
        LinearField | CaptionDirection | Literal["radial", "inward", "path"] | float
    ) = "left_to_right"
    duration: float = 1
    blur: float = 6
    feather: float = 60
    reverse: bool = False
    center: Vec2 | None = None
    path: tuple[Vec2, ...] = ()
    easing: Literal["linear", "smooth", "ease_out"] = "linear"
    keys: tuple[tuple[float, float], ...] = ()
    relative: bool = False

    def mask(self, width: float, height: float) -> VariableBlur:
        """Build a focus field for a baseline-aligned local box from (0, -height) to (width, 0)."""
        return self._mask(width, height, 0)

    def _mask(self, width: float, height: float, bottom: float) -> VariableBlur:
        _positive(width, height, self.duration, self.blur, self.feather)
        origin = Vec2(0, bottom)
        if self.easing not in ("linear", "smooth", "ease_out"):
            raise ValueError("invalid focus easing")
        if self.direction in ("radial", "inward", "path"):
            center = self.center or (
                Vec2()
                if self.direction == "path"
                else Vec2(width / 2, bottom - height / 2)
            )
            axis = "path" if self.direction == "path" else "radial"
            lo = 0.0
            if self.path:
                hi = _path_radius(width, height, center - origin, self.path)
            else:
                hi = max(
                    math.hypot(x - center.x, y - center.y)
                    for x in (0, width)
                    for y in (bottom - height, bottom)
                )
            angle = 0.0
        else:
            center = self.center or Vec2()
            field = (
                self.direction
                if isinstance(self.direction, LinearField)
                else LinearField(self.direction)
            )
            unit = field.axis
            lo, hi = field.bounds(width, height, center - origin)
            axis = "angle"
            angle = math.degrees(math.atan2(unit.y, unit.x))
        if self.relative and not self.keys:
            raise ValueError("relative focus requires keys")
        keys = self.keys
        feather = self.feather
        if self.relative:
            feather *= hi - lo
            keys = tuple((time, lo + v * (hi - lo)) for time, v in keys)
        lo -= feather / 2
        hi += feather / 2
        if self.direction == "inward":
            lo, hi, feather = hi, lo, -feather
        if self.reverse:
            lo, hi = hi, lo
        if not keys:
            steps = 1 if self.easing == "linear" else 12
            samples = []
            for i in range(steps + 1):
                t = i / steps
                k = (
                    t * t * (3 - 2 * t)
                    if self.easing == "smooth"
                    else 1 - (1 - t) ** 2
                    if self.easing == "ease_out"
                    else t
                )
                samples.append((self.duration * t, lo + (hi - lo) * k))
            keys = tuple(samples)
        elif self.reverse or self.easing != "linear":
            raise ValueError("custom focus keys specify their own direction and easing")
        return VariableBlur(keys, self.blur, feather, axis, center, angle, self.path)


def _path_radius(
    width: float, height: float, center: Vec2, path: tuple[Vec2, ...]
) -> float:
    """Bound distance to the whole path so a long polyline uses the full animation."""
    segments = []
    for a, b in zip(path, path[1:], strict=False):
        v = b - a
        if a == b:
            raise ValueError("use a polyline with distinct adjacent points")
        segments.append((a + center, v, v.x**2 + v.y**2))
    if not segments:
        raise ValueError("a polyline requires at least two points")
    # Distance to a set changes by at most the distance travelled. Sampling cell
    # centres and adding a half diagonal bounds every point, including corners.
    cols, rows = 24, 12
    dx, dy = width / cols, height / rows
    radius = 0.0
    for i in range(cols):
        for j in range(rows):
            nearest = math.inf
            for a, v, squared in segments:
                x, y = (i + 0.5) * dx - a.x, -(j + 0.5) * dy - a.y
                t = min(1.0, max(0.0, (x * v.x + y * v.y) / squared))
                nearest = min(nearest, math.hypot(x - v.x * t, y - v.y * t))
            radius = max(radius, nearest)
    return radius + math.hypot(dx, dy) / 2


@dataclass(frozen=True, slots=True)
class Stagger:
    """Schedule arbitrary items by index or by supplied distances, in seconds."""

    interval: float = 0.025
    order: Literal["forward", "reverse", "random"] = "forward"
    seed: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.interval < math.inf or self.order not in (
            "forward",
            "reverse",
            "random",
        ):
            raise ValueError("invalid stagger timing or order")

    def offsets(
        self, count: int, *, distances: tuple[float, ...] | None = None
    ) -> tuple[float, ...]:
        """Return one delay per item, retaining the input order."""
        if count < 0:
            raise ValueError("negative item count")
        if distances is not None:
            if (
                self.order != "forward"
                or len(distances) != count
                or not all(0 <= d < math.inf for d in distances)
            ):
                raise ValueError(
                    "distance staggering requires one nonnegative distance per item in forward order"
                )
            return tuple(d * self.interval for d in distances)
        indices = list(range(count))
        if self.order == "random":
            random.Random(self.seed).shuffle(indices)
        elif self.order == "reverse":
            indices.reverse()
        return tuple(i * self.interval for i in indices)


@dataclass(frozen=True, slots=True)
class ClusterMotion:
    """Schedule a local motion for each shaped cluster.

    The callback receives its index and returns keyframes starting at zero.
    Stagger offsets are seconds per cluster or per pixel for distance scheduling.
    The combined timeline shrinks uniformly if it would overlap the next motion.
    """

    build: Callable[[int], Motion]
    stagger: Stagger = Stagger()
    by_distance: bool = False

    def schedule(
        self,
        positions: tuple[float, ...],
        start: float,
        end: float,
        following: Motion | None = None,
    ) -> tuple[Motion, ...]:
        """Return independent scene-time motions in the original cluster order."""
        stop = end
        if following:
            if not following.keyframes or not start < following.keyframes[0].time < end:
                raise ValueError("the following motion must start inside the line")
            stop = following.keyframes[0].time
        delays = self.stagger.offsets(
            len(positions), distances=positions if self.by_distance else None
        )
        runs = [self.build(i).keyframes for i in range(len(positions))]
        if not runs or any(
            not keys
            or keys[0].time != 0
            or any(not a.time < b.time for a, b in zip(keys, keys[1:], strict=False))
            for keys in runs
        ):
            raise ValueError(
                "cluster motion needs increasing keyframes starting at zero"
            )
        total = max(
            delay + keys[-1].time for delay, keys in zip(delays, runs, strict=True)
        )
        _positive(total, stop - start)
        fit = min(1.0, (stop - start) / total)
        motions = []
        for keys, delay in zip(runs, delays, strict=True):
            frames = [
                replace(k, time=min(stop, start + (delay + k.time) * fit)) for k in keys
            ]
            if following:
                if frames[-1].time == stop:
                    if (
                        replace(frames[-1], easing=following.keyframes[0].easing)
                        != following.keyframes[0]
                    ):
                        raise ValueError("overlapping motion poses disagree")
                    frames.pop()
                frames.extend(following.keyframes)
            motions.append(Motion(tuple(frames)))
        return tuple(motions)


@dataclass(frozen=True, slots=True)
class BackingLayer:
    """Draw a second copy of the shaped line behind the face using its own brush and motion."""

    brush: Brush
    motion: Motion | None = None
    offset: Vec2 = Vec2()


@dataclass(frozen=True, slots=True)
class OpacityMask:
    """Move a feathered alpha boundary without translating, tinting or blurring the draw."""

    field: LinearField = LinearField()
    start: float = 0
    duration: float = 1
    feather: float = 1

    def __post_init__(self) -> None:
        _positive(self.duration, self.feather)
        if not 0 <= self.start < math.inf:
            raise ValueError("mask start must be finite and nonnegative")

    def clip(self, scene: Scene, bounds: tuple[float, float]) -> MaterialClip:
        """Use projected local bounds and elapsed draw seconds."""
        if not bounds[0] < bounds[1]:
            raise ValueError("mask needs increasing projected bounds")
        axis = self.field.axis
        return _clip(
            scene,
            _MASK_SHADER,
            (axis.x, axis.y),
            bounds,
            self.start,
            self.duration,
            self.feather,
        )


_CAPTION_SHADERS = (_LEVELS_SHADER, _INK_SHADER, _MASK_SHADER)


CaptionEffect = (
    InkDevelop
    | FocusSweep
    | ClusterMotion
    | MaterialClip
    | BackingLayer
    | OpacityMask
    | AlphaLevels
    | Motion
    | VariableBlur
)


def _shape(
    text: str, font: str | FontSource, size: float, baseline: bool
) -> tuple[list[VectorPath], float, float, float]:
    _positive(size)
    if not text.strip() or "\n" in text:
        raise ValueError("expected a nonempty single line")
    if isinstance(font, str):
        if resolve_font(font)["match"] == "fallback":
            raise ValueError(f"missing caption font {font}")
        data, index, _ = _core.system_face_bytes(font)
    else:
        data, index = font.data, font.index
    face = _core.FontFace(data, index)
    try:
        run = _core.shaped_outlines(face, text, size)
    finally:
        face.close()
    clusters: dict[int, list[Contour]] = {}
    for glyph in run["glyphs"]:
        for c in glyph["contours"]:
            clusters.setdefault(glyph["cluster"], []).append(
                Contour(Vec2(*c["start"]), tuple(tuple(s) for s in c["segments"]))
            )
    # Include contour starts and Bézier controls so curved tips stay inside the mask.
    points = [
        (x, y)
        for parts in clusters.values()
        for c in parts
        for segment in ((c.start.x, c.start.y), *c.segments)
        for x, y in zip(segment[::2], segment[1::2], strict=True)
    ]
    if not points:
        raise ValueError("no visible outlines in caption")
    xs, ys = zip(*points, strict=True)
    left, top, bottom = min(xs), min(ys), max(ys)
    anchor = 0 if baseline else bottom
    paths = [
        VectorPath(tuple(cs)).translate(-left, -anchor) for cs in clusters.values()
    ]
    return (
        paths,
        float(max(xs) - left),
        float(bottom - top),
        float(bottom - anchor),
    )


@dataclass(frozen=True, slots=True)
class CaptionStyle:
    """A reusable set of effects for a shaped line. Use compose to combine them."""

    effects: tuple[CaptionEffect, ...]

    def __post_init__(self) -> None:
        singletons = (InkDevelop, FocusSweep, ClusterMotion, Motion, VariableBlur)
        for kind in singletons:
            if sum(isinstance(e, kind) for e in self.effects) > 1:
                raise ValueError(f"duplicate {kind.__name__}")
        for e in self.effects:
            if not isinstance(
                e, (*singletons, BackingLayer, MaterialClip, AlphaLevels, OpacityMask)
            ):
                raise TypeError(f"unsupported caption effect {type(e)}")

    def draws(
        self,
        scene: Scene,
        text: str,
        font: str | FontSource,
        size: float,
        start: float,
        end: float,
        position: Vec2,
        *,
        brush: Brush = _BRUSH,
        gradient: DrawGradient | None = None,
        box: Vec2 | None = None,
        colors: tuple[Color, Color] | None = None,
        stretch: float = 1,
        baseline: bool = False,
    ) -> tuple[PathDraw, ...]:
        """Register shaders and return draws anchored by the lower left of the ink box.

        Use baseline=True to keep script descenders below the anchor. A box fits the
        line into its width and height. Add the returned draws to the scene or a group.
        """
        _positive(end - start, stretch)
        paths, width, height, bottom = _shape(text, font, size, baseline)
        _positive(width, height)
        sx, sy = stretch, 1.0
        if box:
            _positive(box.x, box.y)
            sy = min(box.x / width, box.y / height)
            sx = min(box.x / width, sy * stretch)
        if colors:
            if gradient:
                raise ValueError("choose colors or an explicit gradient")
            gradient = DrawGradient(
                (
                    (bottom - height, colors[0]),
                    (bottom - height * 0.52, colors[0]),
                    (bottom, colors[1]),
                )
            )
        shape = VectorPath(tuple(c for path in paths for c in path.contours))
        draw = PathDraw(
            shape,
            start,
            end,
            position,
            scale=Vec2(sx, sy),
            brush=brush,
            gradient=gradient,
        )
        mask = brush.variable_blur
        clusters = None
        motion = None
        extra_blur = None
        clips = []
        layers = []
        for e in self.effects:
            if isinstance(e, InkDevelop):
                if max(e.blur):
                    if mask:
                        raise ValueError(
                            "use InkDevelop(blur=(0, 0)) with another focus field"
                        )
                    a, b = e.blur
                    mask = VariableBlur(
                        tuple(
                            (e.duration * t / 30, a + (b - a) * f)
                            for t, f in (
                                (8, 0),
                                (17, 1 - 3.6 / 4.6),
                                (24, 1 - 1.8 / 4.6),
                                (30, 1),
                            )
                        ),
                        max_blur=max(e.blur),
                        axis="uniform",
                    )
                clips.append(
                    _clip(
                        scene,
                        _INK_SHADER,
                        e.duration,
                        e.threshold,
                        e.softness,
                        e.erosion,
                        e.irregularity,
                        e.grain_scale,
                        float(e.seed),
                        sx,
                        float(e.trim_baseline),
                    )
                )
            elif isinstance(e, FocusSweep):
                if mask:
                    raise ValueError("use one focus field per draw")
                mask = e._mask(width, height, bottom)
            elif isinstance(e, MaterialClip):
                clips.append(e)
            elif isinstance(e, BackingLayer):
                layers.append(
                    replace(
                        draw,
                        position=position + e.offset,
                        brush=e.brush,
                        gradient=None,
                        motion=e.motion,
                    )
                )
            elif isinstance(e, ClusterMotion):
                clusters = e
            elif isinstance(e, AlphaLevels):
                clips.append(e.clip(scene))
            elif isinstance(e, OpacityMask):
                clips.append(
                    e.clip(scene, e.field.bounds(width, height, Vec2(0, -bottom)))
                )
            elif isinstance(e, Motion):
                motion = e
            elif isinstance(e, VariableBlur):
                extra_blur = e
        if extra_blur:
            if mask:
                if (
                    mask.axis != "uniform"
                    or extra_blur.axis != "uniform"
                    or mask.keyframes[-1][0] >= extra_blur.keyframes[0][0]
                ):
                    raise ValueError(
                        "only consecutive uniform blur timelines can share a mask"
                    )
                mask = VariableBlur(
                    mask.keyframes + extra_blur.keyframes,
                    max(mask.max_blur, extra_blur.max_blur),
                    axis="uniform",
                )
            else:
                mask = extra_blur
        if clusters:
            positions = tuple(
                min(s[-2] for c in path.contours for s in c.segments) * sx
                for path in paths
            )
            motions = clusters.schedule(positions, start, end, motion)
        else:
            paths = [shape]
            motions = (motion,)
        for path, poses in zip(paths, motions, strict=True):
            layers.append(
                replace(
                    draw,
                    shape=path,
                    motion=poses,
                    materials=tuple(clips),
                    brush=replace(brush, variable_blur=mask),
                )
            )
        return tuple(layers)


def compose(*effects: CaptionEffect) -> CaptionStyle:
    """Combine caption effects. Colour materials run in order and glows sit behind the line."""
    return CaptionStyle(effects)
