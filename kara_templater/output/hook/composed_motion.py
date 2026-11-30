"""Compile ordered Scene channel writes into seekable shader invocations."""

from dataclasses import dataclass
from functools import partial

from ..._core import authored_motion, motion_shader
from ..._karaoke_motion import RowSlide, ZoomScale, _LyricShaderMotion, _sample
from ..._karaoke_sprites import _ParticleMotion
from ..._scene_tree import SceneLeaf
from ...composition import Color
from ...easing import ProgressCurve, ease_in, ease_in_out, ease_out
from ...geometry import Vec2
from ...scene_animation import (
    AnimationClip,
    Channel,
    CurveIn,
    DriftOut,
    FadeIn,
    FadeOut,
    Jump,
    ScalePulse,
    ShaderMotion,
    Slide,
    StateAnimation,
    Transform,
    Tween,
    VisualState,
    evaluate_clips,
    linear_rate,
    local_seconds,
    smooth_rate,
    smoother_rate,
)

CHANNELS: tuple[Channel, ...] = ("position", "scale", "skew", "rotation", "opacity", "border", "fill", "outline")


@dataclass(frozen=True)
class Invocation:
    program: ShaderMotion
    start: float
    duration: float
    captured: VisualState | None
    rate: int | ProgressCurve = 0


@dataclass(frozen=True)
class MotionLayer:
    base: VisualState
    invocations: tuple[Invocation, ...] = ()


type ComposedMotion = tuple[MotionLayer, ...]


def _rate(rate: object) -> int | ProgressCurve | None:
    rates = (linear_rate, smooth_rate, smoother_rate, ease_in, ease_out, ease_in_out)
    for index, function in enumerate(rates):
        if rate is function:
            return index
    owner = getattr(rate, "__self__", None)
    if type(owner) is ProgressCurve and rate == owner.at:
        return owner
    return None


type MotionProgram = tuple[ShaderMotion, int | ProgressCurve, str | None, int]


type AuthoredMotion = tuple[dict[str, object], int | ProgressCurve]


def _xy(point: Vec2) -> tuple[float, float]:
    return point.x, point.y


def _catalog(animation: ShaderMotion) -> str | None:
    if (isinstance(animation, (_LyricShaderMotion, _ParticleMotion)) and animation.catalog and not animation.functions
            and animation.source == motion_shader(animation.catalog)):
        return animation.catalog
    return None


def native_capture(animation: ShaderMotion, catalog: str | None) -> bool:
    return (catalog is not None and isinstance(animation.function, partial) and animation.function.func is _sample
            and animation.function.args == (catalog.encode(), animation.parameters))


def motion_declaration(animation: StateAnimation) -> AuthoredMotion | None:
    if isinstance(animation, ShaderMotion):
        name = _catalog(animation)
        if not native_capture(animation, name):
            return None
        return {"type": "glyph", "effect": name, "parameters": animation.parameters,
                "channels": [ch for ch in CHANNELS if ch in animation.channels]}, 0
    if type(animation) not in (Tween, Transform, Slide, RowSlide, FadeIn, FadeOut, Jump, ScalePulse, DriftOut, CurveIn):
        return None
    rate = _rate(getattr(animation, "rate", linear_rate))
    if rate is None:
        return None
    motion: dict[str, object]
    match animation:
        case Jump(height=height):
            motion = {"type": "jump", "height": height}
        case FadeIn() | FadeOut():
            motion = {"type": "fadeIn" if isinstance(animation, FadeIn) else "fadeOut"}
        case Slide():
            motion = {"type": "slide", "offset": _xy(animation.offset), "entering": animation.entering,
                      "fastReveal": animation.fast_reveal}
        case ScalePulse():
            motion = {"type": "scalePulse", "peak": animation.peak, "peakAt": animation.peak_at}
        case DriftOut():
            travel = animation.travel_rate
            if travel is not None and travel not in (animation.rate, linear_rate):
                return None
            motion = {"type": "driftOut", "offset": _xy(animation.offset), "scale": animation.scale,
                      "linearTravel": travel is linear_rate}
        case CurveIn():
            motion = {"type": "curveIn", "offset": _xy(animation.offset), "bend": _xy(animation.bend),
                      "scale": animation.scale, "rotation": animation.rotation}
        case Transform(offset=offset, scale=scale, rotation=rotation, opacity=opacity):
            if callable(offset) or callable(rotation) or callable(opacity) or (callable(scale) and not isinstance(scale, ZoomScale)):
                return None
            motion = {"type": "transform"}
            if offset is not None:
                motion["offset"] = _xy(offset)
            if rotation is not None:
                motion["rotation"] = rotation or 0.
            if opacity is not None:
                motion["opacity"] = opacity
            if scale is not None:
                motion["scale"] = ({"note": scale.note, "duration": scale.duration, "exponent": scale.exponent}
                                   if isinstance(scale, ZoomScale) else _xy(scale) if isinstance(scale, Vec2) else scale)
            if animation.pivot_space == "parent":
                motion["parentPivot"] = True
        case Tween(target=target):
            if not animation.channels.issubset(CHANNELS):
                return None
            patch: dict[str, object] = {}
            for name in CHANNELS:
                if name not in animation.channels:
                    continue
                value = getattr(target, name)
                if isinstance(value, Vec2):
                    patch[name] = _xy(value)
                elif isinstance(value, Color):
                    patch[name] = value.red << 16 | value.green << 8 | value.blue
                else:
                    patch[name] = value
            motion = {"type": "tween", "target": patch}
        case _:
            return None
    if isinstance(animation, (ScalePulse, DriftOut, CurveIn, Transform)) and animation.pivot is not None:
        motion["pivot"] = _xy(animation.pivot)
    return motion, rate


def _program(animation: StateAnimation) -> MotionProgram | None:
    if isinstance(animation, ShaderMotion):
        return animation, 0, _catalog(animation), 0
    description = motion_declaration(animation)
    if description is None:
        return None
    motion, rate = description
    p = authored_motion(motion)
    shader = ShaderMotion(animation.sample, animation.channels, motion_shader(p["effect"], p["options"]), tuple(p["parameters"]))
    return shader, rate, p["effect"], p["options"]


def _eligible(clip: AnimationClip, time: float) -> bool:
    return local_seconds(clip.start, 0) <= time and (clip.hold or time < local_seconds(clip.end, 0))


def lower_composed_motion(leaf: SceneLeaf, time: float) -> ComposedMotion | None:
    layers: list[MotionLayer] = []
    for node in (*leaf.parents, leaf.node):
        now = local_seconds(time, node.time_origin)
        if not any(_eligible(c, now) and now < local_seconds(c.end, 0) for c in node.animations):
            layers.append(MotionLayer(node.at(time)))
            continue
        base = node.state
        captured_clips = tuple(sorted((c for c in node.animations if not c.compose), key=lambda c: c.start))
        ordered = (*captured_clips, *(c for c in node.animations if c.compose))
        applies: list[Invocation] = []
        for index, clip in enumerate(ordered):
            if not _eligible(clip, now):
                continue
            lowered = _program(clip.animation)
            if lowered is None or (node is not leaf.node and "border" in clip.animation.channels):
                return None
            program, rate, _, _ = lowered
            captured = None if clip.compose else evaluate_clips(base, captured_clips[:index], clip.start)
            applies.append(Invocation(program, node.time_origin + clip.start, clip.duration, captured, rate))
        layers.append(MotionLayer(base, tuple(applies)))
    return tuple(layers)
