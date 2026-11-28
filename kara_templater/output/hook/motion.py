"""Partition each leaf at authored clock boundaries. Lower supported animations to seekable shader parameters."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import pairwise
from math import ceil
from typing import TypeGuard

from ..._contour_stroke import ContourStroke
from ..._karaoke_motion import RowSlide, ZoomScale, _LyricShaderMotion
from ..._native_types import RasterImage
from ..._path_raster import cutout_border
from ..._scene_tree import SceneLeaf
from ...easing import ProgressCurve, ease_in, ease_in_out, ease_out
from ...scene import (
    RectangleClip,
    RectangleFunction,
    RectangleKeyframes,
    SceneCompileError,
    VisualNode,
)
from ...scene_animation import (
    AnimationClip,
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
from ...scene_evaluation import compose_states
from .clock import shader_seconds
from .composed_motion import ComposedMotion, lower_composed_motion
from .draws import (
    DrawCommand,
    GpuClip,
    HookDrawResolver,
    _ExtrusionSide,
)

_IDENTITY = VisualState()


@dataclass(frozen=True)
class Motion:
    start: float
    duration: float
    peak_progress: float
    curve: int | ProgressCurve | ZoomScale
    end_state: VisualState
    fast_reveal: bool


@dataclass(frozen=True)
class ShaderInstance:
    program: ShaderMotion
    start: float
    duration: float
    outer: VisualState
    base: VisualState
    inner: VisualState
    local: bool

@dataclass(frozen=True)
class DrawSpan:
    first: float
    stop: float
    draw: DrawCommand
    motion: Motion | None = None
    clip_keys: RectangleKeyframes | None = None
    alternate_masks: tuple[RasterImage, ...] | None = None
    shader: ShaderInstance | None = None
    composed: ComposedMotion = ()


def _supported(
    a: StateAnimation,
) -> TypeGuard[ScalePulse | DriftOut | FadeIn | FadeOut | Tween | Slide]:
    return type(a) in (ScalePulse, DriftOut, FadeIn, FadeOut, Tween, Slide, RowSlide)


def _curve(
    clip: AnimationClip,
) -> int | ProgressCurve | ZoomScale | None:
    a = clip.animation
    if isinstance(a, Jump):
        return 6
    if (
        isinstance(a, Transform)
        and isinstance(a.scale, ZoomScale)
        and a.offset is None
        and a.opacity is None
        and a.rotation is None
    ):
        return a.scale
    if not _supported(a):
        return None
    if (
        isinstance(a, DriftOut)
        and a.travel_rate is not None
        and a.travel_rate is not a.rate
    ):
        return None
    if isinstance(a, Tween) and not a.channels <= {"position", "scale", "opacity"}:
        return None
    for index, rate in enumerate(
        (linear_rate, smooth_rate, smoother_rate, ease_in, ease_out, ease_in_out)
    ):
        if a.rate is rate:
            return index
    owner = getattr(a.rate, "__self__", None)
    if type(owner) is ProgressCurve and a.rate == owner.at:
        return owner
    return None


def _poses(
    leaf: SceneLeaf,
    owner: VisualNode,
    clip: AnimationClip,
    time: float,
    parent: VisualState | None,
) -> tuple[VisualState, VisualState]:
    """Use Scene's own capture, easing endpoints and hierarchy composition."""
    a = clip.animation
    before = tuple(c for c in owner.animations if c.start < clip.start)

    base = evaluate_clips(owner.state, before, clip.start)
    # Use normalized weight endpoints; the shader applies the curve once.
    if isinstance(a, Jump):
        poses = (base, a.sample(base, 0.5))
    elif isinstance(a, Transform):
        poses = (base, replace(a, scale=1.1).sample(base, 1))
    else:
        assert _supported(a)
        linear = replace(a, rate=linear_rate)
        if isinstance(linear, DriftOut):
            linear = replace(linear, travel_rate=None)
        poses = (
            linear.sample(base, 0),
            linear.sample(base, a.peak_at if isinstance(a, ScalePulse) else 1),
        )
    if parent is not None and owner is leaf.node:
        return compose_states(parent, poses[0]), compose_states(parent, poses[1])
    result = []
    nodes = (*leaf.parents, leaf.node)
    context = [None if node is owner else node.at(time) for node in nodes]
    for pose in poses:
        states = iter(pose if state is None else state for state in context)
        world = next(states)
        for state in states:
            world = compose_states(world, state)
        result.append(world)
    return result[0], result[1]


def _varies(clip: AnimationClip) -> bool:
    animation = clip.animation
    if type(animation) is Transform:
        return any(
            callable(value)
            for value in (
                animation.offset,
                animation.scale,
                animation.rotation,
                animation.opacity,
            )
        )
    return True


def _callback_times(start: float, end: float, rate: float) -> Iterator[float]:
    """Sample just this Python callback on the song clock, including window boundaries."""
    first, stop = ceil(start * rate), ceil(end * rate)
    if stop - first > 250000:
        raise SceneCompileError("Python callback exceeds 250000 samples in this window")
    yield start
    for index in range(first, stop):
        time = index / rate
        if start < time < end:
            yield time
    yield end


@lru_cache(maxsize=2048)
def _motion_intervals(
    first: float, stop: float, schedule: tuple[tuple[float, float, float, bool, bool, bool], ...],
) -> tuple[tuple[float, float, tuple[int, ...], bool], ...]:
    """Compile an object's clock once for every paint layer using the same clip schedule."""
    bounds = {first, stop}
    for origin, start, end, *_ in schedule:
        bounds.add(local_seconds(origin + start, 0))
        bounds.add(local_seconds(origin + end, 0))
    intervals = []
    for lo, hi in pairwise(sorted(t for t in bounds if first <= t <= stop)):
        active = []
        composed = False
        for index, (origin, start, end, varies, compose, hold) in enumerate(schedule):
            now = local_seconds(lo, origin)
            if now >= local_seconds(start, 0):
                running = now < local_seconds(end, 0)
                if varies and running:
                    active.append(index)
                if compose and (hold or running):
                    composed = True
        intervals.append((lo, hi, tuple(active), composed))
    return tuple(intervals)


@dataclass(frozen=True, slots=True)
class _Pose:
    start: float
    end: float
    state: VisualState
    motion: Motion | None
    shader: ShaderInstance | None
    composed: ComposedMotion
    varying_basis: bool


def _windows(lo: float, hi: float, visible: tuple[tuple[float, float], ...] | None) -> Iterator[tuple[float, float]]:
    if visible is None:
        if shader_seconds(lo) < shader_seconds(hi):
            yield lo, hi
        return
    for left, right in visible:
        start, stop = max(lo, left), min(hi, right)
        if start < stop and shader_seconds(start) < shader_seconds(stop):
            yield start, stop


def _resolve_poses(
    leaf: SceneLeaf, first: float, stop: float, callback_fps: float | None,
    visible: tuple[tuple[float, float], ...] | None,
) -> Iterator[_Pose]:
    nodes = (*leaf.parents, leaf.node)
    clips = [(n, c) for n in nodes for c in n.animations]
    schedule = tuple(
        (node.time_origin, clip.start, clip.end, _varies(clip), clip.compose, clip.hold)
        for node, clip in clips
    )
    unsupported_dependencies = leaf.evaluator.referenced(leaf.node.id)
    parent = None
    if not any(node.animations for node in leaf.parents):
        parent = _IDENTITY
        for node in leaf.parents:
            parent = compose_states(parent, node.state)
    for lo, hi, indices, composed in _motion_intervals(first, stop, schedule):
        windows = tuple(_windows(lo, hi, visible))
        if not windows:
            continue
        t = lo
        active = [clips[index] for index in indices]
        curve = _curve(active[0][1]) if len(active) == 1 else None
        # A disjoint-channel clip can capture an active channel. Keep the evaluator
        # for those combinations instead of reconstructing their capture order.
        if curve is not None:
            n, c = active[0]
            if any(
                other is not c
                and local_seconds(other.start, c.end) < 0
                and local_seconds(c.start, other.end) < 0
                for other in n.animations
            ):
                curve = None
        shader = None
        if len(active) == 1:
            owner, clip = active[0]
            program = clip.animation
            if isinstance(program, ShaderMotion) and "border" in program.channels and not (
                owner is leaf.node and isinstance(leaf.node.shader_paint, ContourStroke)
            ):
                raise SceneCompileError("animated border requires a local contour stroke",
                                        object_id=leaf.node.id, origin=leaf.node.origin)
            if isinstance(program, ShaderMotion) and not any(
                other is not clip
                and local_seconds(other.start, clip.end) < 0
                and local_seconds(clip.start, other.end) < 0
                for other in owner.animations
            ):
                index = nodes.index(owner)
                outer = inner = _IDENTITY
                if parent is not None and owner is leaf.node:
                    outer = parent
                else:
                    for node in nodes[:index]:
                        outer = compose_states(outer, node.at(t))
                for node in nodes[index + 1 :]:
                    inner = compose_states(inner, node.at(t))
                before = tuple(c for c in owner.animations if c.start < clip.start)
                base = evaluate_clips(owner.state, before, clip.start)
                shader = ShaderInstance(
                    program,
                    owner.time_origin + clip.start,
                    clip.duration,
                    outer,
                    base,
                    inner,
                    owner is leaf.node,
                )
        if composed and active and not (len(active) == 1 and len(active[0][0].animations) == 1):
            curve = shader = None
        # Opaque affine and opacity callbacks can be sampled on this leaf when
        # their composition has no portable shader representation.
        sampled = bool(active and curve is None and shader is None and all(
            c.animation.channels <= {"position", "scale", "rotation", "skew", "opacity"}
            for _, c in active
        ))
        portable: ComposedMotion | None = None
        if active and curve is None and shader is None and not unsupported_dependencies:
            portable = lower_composed_motion(leaf, t)
        if unsupported_dependencies or (active and curve is None and shader is None and not sampled and not portable):
            if unsupported_dependencies:
                reason = "reference-dependent transform"
            elif len(active) > 1:
                reason = "overlapping " + ", ".join(
                    type(c.animation).__name__ for _, c in active
                )
            else:
                owner, unsupported = active[0]
                reason = f"{type(unsupported.animation).__name__} on {owner.id!r} (channels, easing or overlap)"
            raise SceneCompileError(
                f"hook cannot compile at {t:g}s: {reason}",
                object_id=leaf.node.id,
                origin=leaf.node.origin,
            )
        if sampled and not portable:
            if callback_fps is None:
                raise SceneCompileError(
                    "continuous Hook needs a portable motion or a live Python resolver",
                    object_id=leaf.node.id, origin=leaf.node.origin,
                )
            for start, end in windows:
                for a, b in pairwise(_callback_times(start, end, callback_fps)):
                    state = leaf.at(a)
                    if state.opacity and not state.singular and shader_seconds(a) < shader_seconds(b):
                        yield _Pose(a, b, state, None, None, (), True)
            continue
        motion = None
        if shader is not None:
            state = compose_states(shader.outer, shader.base)
            if active[0][0] is not leaf.node:
                state = compose_states(state, shader.inner)
        elif curve is not None:
            n, c = active[0]
            state, end = _poses(leaf, n, c, t, parent)
            motion = Motion(
                n.time_origin + c.start,
                c.duration,
                c.animation.peak_at if isinstance(c.animation, ScalePulse) else 0,
                curve,
                end,
                isinstance(c.animation, Slide)
                and c.animation.entering
                and c.animation.fast_reveal,
            )
        else:
            state = leaf.at(t) if parent is None else compose_states(parent, leaf.node.at(t))
            if not portable and (state.opacity == 0 or state.singular):
                continue
        varying_basis = (
            motion is not None and replace(state.transform, tx=0, ty=0)
            != replace(motion.end_state.transform, tx=0, ty=0)
            or shader is not None and bool(shader.program.channels & {"scale", "skew", "rotation"})
            or portable is not None and any(
                invocation.program.channels & {"scale", "skew", "rotation"}
                for layer in portable for invocation in layer.invocations
            )
        )
        for start, end in windows:
            yield _Pose(start, end, state, motion, shader, portable or (), bool(varying_basis))


def _with_ink(pose: VisualState, ink: VisualState) -> VisualState:
    return VisualState(
        pose.position, pose.scale, pose.rotation, pose.skew, pose.opacity, ink.fill, ink.outline,
        ink.border, ink.blur, ink.shadow, ink.shadow_opacity, ink.face_opacity,
    )


def _glyph_poses(leaf: SceneLeaf, ordered: list[AnimationClip], first: float, stop: float) -> Iterator[_Pose]:
    """Walk disjoint builtin clips once, carrying the captured state into each phase."""
    node = leaf.node
    origin = node.time_origin
    parent = _IDENTITY
    for ancestor in leaf.parents:
        parent = compose_states(parent, ancestor.state)
    base = node.state
    world = compose_states(parent, base)
    cursor = first
    for clip in ordered:
        begin, end = local_seconds(origin + clip.start, 0), local_seconds(origin + clip.end, 0)
        if cursor < begin:
            if world.opacity and not world.singular:
                yield _Pose(cursor, min(stop, begin), world, None, None, (), False)
            if begin >= stop:
                return
        lo, hi = max(first, begin), min(stop, end)
        animation = clip.animation
        if lo < hi:
            if isinstance(animation, ShaderMotion):
                shader = ShaderInstance(animation, origin + clip.start, clip.duration, parent, base, _IDENTITY, True)
                yield _Pose(lo, hi, world, None, shader, (), bool(animation.channels & {"scale", "skew", "rotation"}))
            elif isinstance(animation, ScalePulse):
                peak = compose_states(parent, animation.sample(base, animation.peak_at))
                motion = Motion(origin + clip.start, clip.duration, animation.peak_at,
                                0 if animation.rate is linear_rate else 1, peak, False)
                varying = replace(world.transform, tx=0, ty=0) != replace(peak.transform, tx=0, ty=0)
                yield _Pose(lo, hi, world, motion, None, (), varying)
            else:
                active = compose_states(parent, animation.sample(base, 0))
                if active.opacity and not active.singular:
                    yield _Pose(lo, hi, active, None, None, (), False)
        if end >= stop:
            return
        if clip.hold:
            base = animation.sample(base, 1)
            world = compose_states(parent, base)
        cursor = max(cursor, end)
    if cursor < stop and world.opacity and not world.singular:
        yield _Pose(cursor, stop, world, None, None, (), False)


class GlyphMotionCache:
    """Share immutable pose tracks among paint layers of a glyph within one export."""

    def __init__(self) -> None:
        self.tracks: dict[tuple[object, ...], tuple[VisualState, tuple[_Pose, ...]]] = {}

    def resolve(
        self, leaf: SceneLeaf, first: float, stop: float, callback_fps: float | None,
        visible: tuple[tuple[float, float], ...] | None,
    ) -> Iterator[_Pose]:
        node = leaf.node
        if (not node.animations or type(node.state) is not VisualState
                or any(p.animations or p.reference for p in leaf.parents) or node.reference
                or not all(
                    not c.compose and (type(c.animation) is _LyricShaderMotion
                    and c.animation.channels <= {"position", "scale", "skew", "rotation", "opacity"}
                    or type(c.animation) is ScalePulse and c.animation.rate in (linear_rate, smooth_rate)
                    or type(c.animation) is Transform and not _varies(c) and c.animation.pivot_space == "local")
                    for c in node.animations
                )):
            yield from _resolve_poses(leaf, first, stop, callback_fps, visible)
            return
        ordered = sorted(node.animations, key=lambda c: c.start)
        if any(a.start == b.start or local_seconds(a.end, 0) > local_seconds(b.start, 0)
               for a, b in pairwise(ordered)):
            yield from _resolve_poses(leaf, first, stop, callback_fps, visible)
            return
        ink = node.state
        key = (first, stop, node.time_origin, tuple(id(p) for p in leaf.parents),
               tuple(id(c) for c in node.animations), ink.position, ink.scale, ink.skew, ink.rotation, ink.opacity)
        entry = self.tracks.get(key)
        if entry is None:
            origin = node.time_origin
            if all(local_seconds(local_seconds(origin + t, 0), origin) == local_seconds(t, 0)
                   for c in ordered for t in (c.start, c.end)):
                poses = tuple(_glyph_poses(leaf, ordered, first, stop))
            else:
                poses = tuple(_resolve_poses(leaf, first, stop, callback_fps, None))
            entry = self.tracks[key] = ink, poses
        original, poses = entry
        for pose in poses:
            for start, end in _windows(pose.start, pose.end, visible):
                if ink is original:
                    yield pose if (start, end) == (pose.start, pose.end) else replace(pose, start=start, end=end)
                else:
                    motion, shader = pose.motion, pose.shader
                    if motion:
                        motion = replace(motion, end_state=_with_ink(motion.end_state, ink))
                    if shader:
                        shader = replace(shader, base=_with_ink(shader.base, ink))
                    yield _Pose(start, end, _with_ink(pose.state, ink), motion, shader, (), pose.varying_basis)


def continuous_draw_spans(
    frames: HookDrawResolver, leaf: SceneLeaf, first: float, stop: float,
    *, cache: GlyphMotionCache | None = None, callback_fps: float | None = None, visible: tuple[tuple[float, float], ...] | None = None,
) -> Iterator[DrawSpan]:
    def boundary(seconds: float) -> float:
        return local_seconds(seconds, 0)

    first, stop = max(first, boundary(leaf.start)), min(stop, boundary(leaf.end))
    if first >= stop:
        return
    rect = leaf.node.clip
    assert rect is None or isinstance(rect, RectangleClip)
    keys = rect.deform if rect else None
    if isinstance(keys, RectangleFunction):
        if callback_fps is None:
            raise SceneCompileError(
                "continuous Hook requires rectangle keyframes or a live Python resolver",
                object_id=leaf.node.id, origin=leaf.node.origin,
            )
        keys = RectangleKeyframes(tuple(
            (time, keys.sample(time) or (0.0, 0.0, 0.0, 0.0))
            for second in _callback_times(first, stop, callback_fps) if second < stop
            for time in (local_seconds(second, leaf.node.time_origin),)
        ))
    clip = None if rect is None else GpuClip((rect.left, rect.top, rect.right, rect.bottom), local=rect.space == "local")
    resolve = cache.resolve if cache is not None else _resolve_poses
    for pose in resolve(leaf, first, stop, callback_fps, visible):
        state, motion, shader, portable = pose.state, pose.motion, pose.shader, pose.composed
        varying_basis = pose.varying_basis
        draw = frames.draw_state(leaf, state, clip, varying_basis=varying_basis)
        alternate = None
        filled = leaf.node.filled
        cutout = cutout_border(state, filled)
        if (not isinstance(leaf, _ExtrusionSide) and not draw.solid_backing and motion
                and cutout != cutout_border(motion.end_state, filled)):
            other = replace(state, opacity=motion.end_state.opacity)
            alternate = frames.draw_state(leaf, other, clip, varying_basis=varying_basis).mask_planes
        if (not isinstance(leaf, _ExtrusionSide) and not draw.solid_backing and (shader is not None or portable) and filled
                and state.border > 0 and round((1 - state.face_opacity) * 255) == 0):
            other = replace(state, opacity=1 if cutout else 0.5)
            alternate = frames.draw_state(leaf, other, clip, varying_basis=varying_basis).mask_planes
        yield DrawSpan(pose.start, pose.end, draw, motion, keys, alternate, shader, composed=portable)
