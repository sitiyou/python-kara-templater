"""Declarative brush, gradient, glow, extrusion, and WGSL material definitions."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import kara_templater

from .types import Color, Vec2


@dataclass(frozen=True, slots=True)
class Extrusion:
    """3D extruded side face for text and vector draws."""

    offset: Vec2
    color: Color
    back_color: Color | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        out: dict[str, object] = {
            "offset": self.offset.to_list(),
            "color": self.color.to_u32(),
        }
        if self.back_color is not None:
            out["backColor"] = self.back_color.to_u32()
        return out


@dataclass(frozen=True, slots=True)
class VariableBlur:
    """Vary mask softness by local position and elapsed draw time.

    Keyframes pair seconds with the position of the focus boundary in local pixels.
    Positive feather blurs the side with larger coordinates. A negative feather
    reverses it. Radial distance is measured from the centre. For uniform blur
    keyframe values give the radius directly, from zero to max_blur.
    Angle projects onto a clockwise direction in degrees from the positive X axis.
    Path measures distance to the nearest segment of a local polyline.
    """

    keyframes: tuple[tuple[float, float], ...]
    max_blur: float = 8.0
    feather: float = 16.0
    axis: Literal["vertical", "horizontal", "radial", "uniform", "angle", "path"] = "vertical"
    center: Vec2 = Vec2()
    angle: float = 0
    path: tuple[Vec2, ...] = ()

    def __post_init__(self) -> None:
        if self.axis not in ("vertical", "horizontal", "radial", "uniform", "angle", "path"):
            raise ValueError("invalid variable blur axis")
        if not all(map(math.isfinite, (self.max_blur, self.feather, self.center.x, self.center.y))):
            raise ValueError("variable blur parameters must be finite")
        if self.max_blur <= 0 or self.feather == 0 or not self.keyframes:
            raise ValueError("variable blur needs a positive radius, nonzero feather and keyframes")
        if not math.isfinite(self.angle) or (self.angle and self.axis != "angle"):
            raise ValueError("use a finite angle with the angle axis")
        if self.axis == "path":
            if len(self.path) < 2 or any(a == b for a, b in zip(self.path, self.path[1:], strict=False)):
                raise ValueError("use a polyline with distinct adjacent points")
        elif self.path:
            raise ValueError("a polyline requires the path axis")
        previous = -1.0
        for time, value in self.keyframes:
            if not math.isfinite(time) or time < 0 or time <= previous or not math.isfinite(value):
                raise ValueError("use finite blur keys with increasing nonnegative times")
            if self.axis == "uniform" and not 0 <= value <= self.max_blur:
                raise ValueError("uniform blur radius must be between zero and max_blur")
            previous = time

    def to_portable(self) -> dict[str, object]:
        """Serialize focus geometry and relative keyframes."""
        return {
            "axis": self.axis,
            "center": self.center.to_list(),
            **({"angle": self.angle} if self.axis == "angle" else {}),
            **({"path": [p.to_list() for p in self.path]} if self.path else {}),
            "maxBlur": self.max_blur,
            "feather": self.feather,
            "keyframes": [list(frame) for frame in self.keyframes],
        }


@dataclass(frozen=True, slots=True)
class Brush:
    """Appearance for standalone text and vector shapes."""

    color: Color = Color(255, 255, 255)
    outline_color: Color = Color(0, 0, 0)
    border: float = 0.0
    blur: float = 0.0
    shadow: Vec2 = Vec2()
    shadow_color: Color = Color(0, 0, 0, 128)
    opacity: float = 1.0
    filled: bool = True
    scale_border: bool = False
    extrusion: Extrusion | None = None
    variable_blur: VariableBlur | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        out: dict[str, object] = {
            "color": self.color.to_u32(),
            "outlineColor": self.outline_color.to_u32(),
            "border": self.border,
            "blur": self.blur,
            "shadow": self.shadow.to_list(),
            "shadowColor": self.shadow_color.to_u32(),
            "filled": self.filled,
            "scaleBorder": self.scale_border,
        }
        if self.variable_blur is not None:
            if self.extrusion is not None:
                raise ValueError("variable blur cannot combine with extrusion")
            out["variableBlur"] = self.variable_blur.to_portable()
        if self.extrusion is not None:
            out["side"] = self.extrusion.to_portable()
        return out


def _gradient_color(color: Color) -> list[int]:
    rgb = [color.r, color.g, color.b]
    return rgb if color.a == 255 else [*rgb, color.a]


@dataclass(frozen=True, slots=True)
class Gradient:
    """Normalized [0, 1] multi-stop linear gradient for lyric Tracks."""

    stops: tuple[tuple[float, Color], ...]
    axis: Literal["vertical", "horizontal"] = "vertical"
    target: Literal["fill", "outline", "both"] = "fill"

    def __post_init__(self) -> None:
        if len(self.stops) < 2:
            raise ValueError("gradient requires at least 2 color stops")
        positions = [pos for pos, _ in self.stops]
        if any(not (0.0 <= p <= 1.0) for p in positions) or any(
            a >= b for a, b in zip(positions, positions[1:], strict=False)
        ):
            raise ValueError("track gradient stops must be strictly increasing within [0, 1]")

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust Track gradient wire format."""
        return {
            "colors": [_gradient_color(c) for _, c in self.stops],
            "positions": [pos for pos, _ in self.stops],
            "axis": "x" if self.axis == "horizontal" else "y",
            "channel": self.target,
        }


@dataclass(frozen=True, slots=True)
class DrawGradient:
    """Script-pixel linear gradient for standalone TextDraw and PathDraw objects."""

    fill: tuple[tuple[float, Color], ...] = ()
    outline: tuple[tuple[float, Color], ...] = ()
    axis: Literal["vertical", "horizontal"] = "vertical"
    space: Literal["screen", "local"] = "local"

    def __post_init__(self) -> None:
        if not self.fill and not self.outline:
            raise ValueError("draw gradient requires at least one fill or outline ramp")
        for ramp in (self.fill, self.outline):
            if ramp and (
                len(ramp) < 2
                or any(a[0] >= b[0] for a, b in zip(ramp, ramp[1:], strict=False))
            ):
                raise ValueError("draw gradient ramp needs at least 2 strictly increasing stops")

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust Draw gradient wire format."""
        out: dict[str, object] = {
            "axis": "x" if self.axis == "horizontal" else "y",
            "space": self.space,
        }
        if self.fill:
            out["fill"] = [[pos, _gradient_color(c)] for pos, c in self.fill]
        if self.outline:
            out["outline"] = [[pos, _gradient_color(c)] for pos, c in self.outline]
        return out


@dataclass(frozen=True, slots=True)
class Glow:
    """Soft halo glow layered behind lyric glyphs."""

    color: Color
    border: float = 4.0
    blur: float = 8.0
    opacity: float = 0.8

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        return {
            "color": self.color.to_u32(),
            "border": self.border,
            "blur": self.blur,
            "opacity": self.opacity,
        }


@dataclass(frozen=True, slots=True)
class SecondaryOutline:
    """Outer secondary rim stroke around the primary outline."""

    width: float
    color: Color

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        return {
            "width": self.width,
            "color": self.color.to_u32(),
        }


@dataclass(frozen=True, slots=True)
class PaintInput:
    """Live adjustable uniform input passed as a positional argument to a ShaderPaint."""

    name: str
    value: float | Color | tuple[float, float] | tuple[float, float, float]
    uniform: str | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust material::NamedInput wire format."""
        encoded: float | list[float]
        if isinstance(self.value, Color):
            encoded = _material_rgb(self.value)
        elif isinstance(self.value, tuple):
            encoded = [float(x) for x in self.value]
        else:
            encoded = float(self.value)
        out: dict[str, object] = {"input": self.name, "value": encoded}
        if self.uniform is not None:
            out["uniform"] = self.uniform
        return out


MaterialArg = float | Color | Sequence[float] | PaintInput


def _material_rgb(color: Color) -> list[float]:
    if color.a != 255:
        raise ValueError("WGSL Color arguments require opaque RGB. Pass opacity as a separate float.")
    return color.to_rgb_f32()


def _encode_material_arg(arg: MaterialArg) -> object:
    if isinstance(arg, PaintInput):
        return arg.to_portable()
    if isinstance(arg, Color):
        return _material_rgb(arg)
    if isinstance(arg, Sequence) and not isinstance(arg, (str, bytes)):
        return [float(x) for x in arg]
    return float(arg)


@dataclass(frozen=True, slots=True)
class ShaderPaint:
    """Custom WGSL fragment paint compiled natively by Naga inside libkara_core.

    The WGSL function must have signature:
    `fn <entry>(material: vec4<f32>, context: KaraPaintContext, ...args) -> vec4<f32>`
    where each extra argument is `f32`, `vec2<f32>`, or `vec3<f32>`.

    `context.screen` uses scene pixels from the top-left canvas corner, with x right
    and y down. `context.local` uses object pixels before placement and motion.
    A track glyph uses the top-left of its glyph layout box, and a `TextDraw` uses
    its alignment anchor. A `PathDraw` uses the path's authored coordinates.
    The bounds depend on the glyph metrics or path geometry, including any outline or blur.
    """

    name: str
    wgsl: str
    entry: str = "shade"

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust material::Definition wire format."""
        return {
            "wgsl": self.wgsl,
            "entry": self.entry,
        }


@dataclass(frozen=True, slots=True)
class MaterialClip:
    """Apply registered ShaderPaint using seconds relative to the draw's start.

    If both `duration` and `end` are omitted, the clip runs to the draw's end.
    On a lyric wipe, `wipe_mix` sets the waiting-side strength; it increases
    through the feather to full strength on the sung side. `None` applies the
    material at full strength throughout its time window.
    """

    program: str
    start: float = 0.0
    duration: float | None = None
    end: float | None = None
    arguments: tuple[MaterialArg, ...] = ()
    target: Literal["fill", "outline", "shadow", "all"] = "fill"
    wipe_mix: float | None = None

    def __post_init__(self) -> None:
        if self.duration is not None and self.end is not None:
            raise ValueError("specify either duration or end on MaterialClip, not both")
        if self.end is not None and self.end <= self.start:
            raise ValueError("MaterialClip end must be greater than start")
        if self.duration is not None and self.duration <= 0.0:
            raise ValueError("MaterialClip duration must be positive")
        if self.wipe_mix is not None and not 0.0 <= self.wipe_mix <= 1.0:
            raise ValueError("MaterialClip wipe_mix must be between 0 and 1")

    def at(self, start: float, *, duration: float | None = None) -> kara_templater.Animation:
        """Place a lyric clip. Explicit duration replaces its local start and end."""
        return kara_templater.Animation(start, material=self, duration=duration)

    def during(self, interval: kara_templater.Interval) -> kara_templater.Animation:
        """Run the clip from the start to the end of a scene interval."""
        return self.at(interval.start, duration=interval.duration)

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust material::Clip wire format."""
        out: dict[str, object] = {
            "program": self.program,
            "start": self.start,
            "target": self.target,
        }
        dur = self.duration if self.duration is not None else (
            self.end - self.start if self.end is not None else None
        )
        if dur is not None:
            out["duration"] = dur
        if self.arguments:
            out["arguments"] = [_encode_material_arg(arg) for arg in self.arguments]
        if self.wipe_mix is not None:
            out["wipeMix"] = self.wipe_mix
        return out


_RADIAL_FLARE = ShaderPaint(
    "kara_radial_flare",
    """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, center: vec2<f32>, radius: f32,
         tint: vec3<f32>, flash: vec3<f32>) -> vec4<f32> {
    // One moving field spans the entire block, including gaps between glyphs.
    let t = ctx.progress;
    let q = (ctx.screen - center) / radius;
    let p = q * 12.0;
    let waves = sin(p.x + sin(1.4*p.y + 5.0*t) + 5.0*t) * cos(1.4*p.y - 9.0*t)
              + 0.42 * sin(2.3*p.x - 2.0*p.y - 14.0*t);
    let grain = sin(dot(p, vec2<f32>(4.7, 3.2)) + 9.0*t);
    let radial = length(q);
    let arrival = 0.039 * clamp(radial + 0.035*waves, 0.0, 1.0);
    let reveal = smoothstep(arrival, arrival + 0.008, t);
    let r = clamp(radial + 0.095*waves + 0.042*grain, 0.0, 1.0);
    let burst = 1.0 - smoothstep(0.009 + 0.143*r, 0.029 + 0.174*r, t);

    // The flash covers every layer. Keep a dark rim while the fill catches light.
    var rgb = ink.rgb;
    if ctx.component == 0 {
        let rise = 0.12 + 0.21*r + 0.048*waves;
        let fall = min(0.92, 0.84 + 0.035*r + 0.067*waves);
        let pulse = smoothstep(rise - 0.06, rise + 0.09, t)
                  * (1.0 - smoothstep(fall - 0.105, fall + 0.08, t));
        let peak = 0.94 + 0.23 * smoothstep(0.31, 0.57, t);
        let light = (peak + 0.55*waves + 0.31*grain) * pulse
                  * smoothstep(0.34, 0.99, ctx.coverage);
        let warmth = 0.24 * (1.0 - smoothstep(0.58, 0.91, t));
        rgb = min(vec3<f32>(1.0), rgb + warmth*tint*tint);
        rgb = mix(rgb, tint, smoothstep(0.0, 0.80, light));
        rgb = mix(rgb, flash, smoothstep(0.74, 1.12, light));
    }
    return vec4<f32>(mix(rgb, flash, burst), ink.a * reveal);
}
""",
)


_DRY_INK = ShaderPaint(
    "kara_dry_ink",
    """
fn grain(cell: vec2<f32>) -> f32 {
    let key = bitcast<vec2<u32>>(vec2<i32>(cell));
    var h = key.x * 0x9e3779b9u + key.y * 0x85ebca6bu;
    h = (h ^ (h >> 16u)) * 0x7feb352du;
    h = (h ^ (h >> 15u)) * 0x846ca68bu;
    return f32(h ^ (h >> 16u)) * (1.0 / 4294967296.0);
}

fn paper(p: vec2<f32>) -> f32 {
    let cell = floor(p);
    let f = smoothstep(vec2<f32>(0.0), vec2<f32>(1.0), fract(p));
    let a = mix(grain(cell), grain(cell + vec2<f32>(1.0, 0.0)), f.x);
    let b = mix(grain(cell + vec2<f32>(0.0, 1.0)), grain(cell + vec2<f32>(1.0)), f.x);
    return mix(a, b, f.y);
}

fn shade(ink: vec4<f32>, ctx: KaraPaintContext, scale: f32, strength: f32,
         offset: vec2<f32>) -> vec4<f32> {
    let p = ctx.local / scale + offset;
    let tooth = paper(p * 0.48);
    let flecks = paper(p * 0.28 + vec2<f32>(4.1, 9.7));
    // Long gaps follow a slightly wandering fibre. Fine grain breaks them into dashes.
    let fibre = vec2<f32>(p.x, p.y - p.x * 0.21 + 1.2 * flecks);
    let streak = paper(fibre / vec2<f32>(9.3, 2.1));
    let gaps = smoothstep(0.802, 1.043, streak + 0.245 * (tooth - 0.5));
    let chips = smoothstep(0.914, 1.068, flecks + 0.215 * (tooth - 0.5));
    let edge = (1.0 - smoothstep(0.55, 1.0, ctx.coverage))
             * smoothstep(0.27, 0.77, tooth * 0.60 + flecks * 0.40);
    let wear = max(edge, max(gaps, chips));
    return vec4<f32>(ink.rgb, ink.a * (1.0 - strength * wear));
}
""",
)
