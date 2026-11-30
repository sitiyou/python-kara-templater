"""Serialize the scene shader and textures as preview resources or a libplacebo package."""

from array import array
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from itertools import chain
from math import ceil, floor, isfinite
from pathlib import Path
from struct import Struct
from tempfile import NamedTemporaryFile
from typing import Protocol

from ... import _core
from ..._karaoke_motion import ZoomScale, _LyricShaderMotion
from ..._karaoke_sprites import _ParticleMotion
from ...composition import Color
from ...easing import ProgressCurve
from ...geometry import Affine2D
from ...lyrics.highlights import _FeatheredWipeClip
from ...paint_fields import ColorRamp, LinearGradient
from ...scene import (
    RectangleClip,
    RectangleKeyframes,
    SceneCompileError,
    _SweepClip,
)
from ...scene_animation import VisualState, _pose_channels
from .bands import ColorBand, band_key, match_band, same_band_span, visible_windows
from .clock import HookClock, shader_seconds
from .composed_motion import CHANNELS
from .draws import FixedStroke, HookDrawResolver, SampledLeaf
from .materials import MaterialPrograms
from .motion import DrawSpan, GlyphMotionCache, continuous_draw_spans
from .wipes import Wipe, match_wipe

_TILE = 64
_GEOMETRY_CHANNELS = frozenset({"position", "scale", "rotation", "skew"})


class _CoverageAtlas(Protocol):
    def add(self, width: int, height: int, pixels: bytes) -> tuple[int, int]: ...


class _HookRecordTable:
    """Intern repeated timeline, tile, material and draw records in one float texture."""

    def __init__(self, clock: HookClock, header: tuple[float, ...] = (), *, relocatable: bool = False) -> None:
        self.relocatable = relocatable
        self.clock = clock
        self.functions: dict[str, None] = {}
        self.paints: dict[str, int] = {}
        self.programs: dict[str, int] = {}
        self.materials = MaterialPrograms()
        self.has_materials = False
        self.has_feather = False
        self.has_gradient = False
        self._strokes: dict[tuple[FixedStroke, float], int] = {}
        self.has_fixed_stroke = False
        self.has_group_clip = False
        self.animated_colors = False
        self.has_motion = False
        self.has_composed = False
        self.has_bands = False
        self.has_batches = False
        self.values = array("f", header)
        self.pool = _core.RecordTable(len(header))

    def fixed_stroke(self, atlas: _CoverageAtlas, stroke: FixedStroke, radius: float) -> int:
        key = stroke, radius
        if (idx := self._strokes.get(key)) is None:
            x, y, w, h, _, _, pixels = stroke.face
            mode = 2 if stroke.solid_backing else int(stroke.filled)
            idx = self.pool.register_stroke(stroke.grid, (
                x, y, w, h, *atlas.add(w, h, pixels), radius, stroke.sigma, mode, stroke.shadow.x, stroke.shadow.y,
            ))
            self._strokes[key] = idx
        self.has_fixed_stroke = True
        return idx


_COLOR_STOP = Struct("<dBBBx")


@lru_cache(maxsize=512)
def _gradient_stops(ramp: ColorRamp) -> bytes:
    return b"".join(_COLOR_STOP.pack(s.position, s.color.red, s.color.green, s.color.blue) for s in ramp.stops)


def _rgb(c: Color) -> int:
    return c.red << 24 | c.green << 16 | c.blue << 8


def _plane_ramp(mat: LinearGradient | None, kind: int) -> ColorRamp | None:
    if mat is None:
        return None
    return mat.fill if kind == 0 else mat.outline if kind == 1 else None


@lru_cache(maxsize=1024)
def _gradient_plane(mat: LinearGradient, kind: int) -> tuple[bytes, bool]:
    ramp = _plane_ramp(mat, kind)
    flags = int(mat.space == "screen") | int(mat.axis == "y") << 1
    header = _PAIR.pack(flags, len(ramp.stops) if ramp else 0)
    return (header + _gradient_stops(ramp), True) if ramp else (header, False)


@dataclass(frozen=True)
class _BandedSpan:
    layout: ColorBand
    strips: tuple[DrawSpan, ...]

type _SpanPaint = tuple[DrawSpan, _BandedSpan | None]


def _band_spans(
    band: ColorBand, spans: dict[int, list[DrawSpan]],
) -> dict[int, list[_SpanPaint]]:
    phases: dict[tuple[float, float], dict[int, DrawSpan]] = defaultdict(dict)
    for order, stream in spans.items():
        for span in stream:
            phases[span.first, span.stop][order] = span
    streams: dict[int, list[_SpanPaint]] = defaultdict(list)
    positions = {order: i for i, order in enumerate(band.orders)}
    layouts = {(0, len(band.orders)): band}
    for _, active in sorted(phases.items()):
        pending = sorted(active)
        # Drawing order must survive a strip with a different silhouette.
        # Fuse only adjacent commands covering adjacent slots of the band.
        i = 0
        while i < len(pending):
            representative = pending[i]
            first = active[representative]
            stop = i + 1
            low = high = positions[representative]
            while stop < len(pending) and pending[stop] == pending[stop - 1] + 1:
                other = pending[stop]
                index = positions[other]
                if index not in (low - 1, high + 1) or not same_band_span(first, active[other]):
                    break
                low, high = min(low, index), max(high, index)
                stop += 1
            paint = None
            if stop > i + 1:
                key = (low, high + 1)
                if key not in layouts:
                    layouts[key] = ColorBand(tuple(
                        (time, (*edges[:2], *edges[low + 2:high + 4])) for time, edges in band.keys
                    ), band.orders[low:high + 1])
                layout = layouts[key]
                paint = _BandedSpan(layout, tuple(active[order] for order in layout.orders))
            streams[representative].append((first, paint))
            i = stop
    return streams


_LOCAL_POSE = Struct("<15f")
_CALL = Struct("<4I4d")


def _curve_bytes(curve: int | ProgressCurve | ZoomScale) -> bytes:
    if isinstance(curve, ZoomScale):
        return _ZOOM_CURVE.pack(8, curve.note, curve.duration, curve.exponent)
    if isinstance(curve, ProgressCurve):
        return _PAIR.pack(7, len(curve.knots)) + array("f", (v for knot in curve.knots for v in knot)).tobytes()
    return _WORD.pack(curve)


def _local_pose(pose: VisualState) -> bytes:
    return _LOCAL_POSE.pack(*_pose_channels(pose), pose.border,
                            pose.fill.red / 255, pose.fill.green / 255, pose.fill.blue / 255,
                            pose.outline.red / 255, pose.outline.green / 255, pose.outline.blue / 255)


def _composition_bytes(table: _HookRecordTable, span: DrawSpan) -> bytes:
    data = bytearray(_PAIR.pack(3, len(span.composed)))
    for layer in span.composed:
        data.extend(_local_pose(layer.base))
        data.extend(_WORD.pack(len(layer.invocations)))
        for call in layer.invocations:
            program = call.program
            table.functions[program.functions] = None
            kind = table.programs.setdefault(program.source, len(table.programs))
            writes = sum(1 << i for i, name in enumerate(CHANNELS) if name in program.channels)
            data.extend(_CALL.pack(kind, writes, call.captured is not None, len(program.parameters),
                                   call.start, call.duration, program.progress_scale, program.progress_offset))
            data.extend(array("f", program.parameters).tobytes())
            if call.captured is not None:
                data.extend(_local_pose(call.captured))
            data.extend(_curve_bytes(call.rate))
    table.has_composed = True
    return bytes(data)


_TWEEN = Struct("<IdddI7d")
_SHADER = Struct("<IddIII")
_BINDING = Struct("<24f")
_INKS = Struct("<6f")


def _motion_bytes(span: DrawSpan) -> bytes:
    motion = span.motion
    if motion is None:
        return b""
    m = motion.end_state.transform
    return _TWEEN.pack(1, motion.start, motion.duration, motion.peak_progress, motion.fast_reveal,
                       m.a, m.b, m.c, m.d, m.tx, m.ty, motion.end_state.opacity) + _curve_bytes(motion.curve)


def _bound_motion(table: _HookRecordTable, span: DrawSpan) -> bytes:
    if span.composed:
        return _composition_bytes(table, span)
    instance = span.shader
    if instance is None:
        return _motion_bytes(span)
    program = instance.program
    table.functions[program.functions] = None
    kind = table.programs.setdefault(program.source, len(table.programs))
    colors = (int("fill" in program.channels) | 2 * int("outline" in program.channels)) if instance.local else 0
    table.animated_colors |= bool(colors)
    base = instance.base
    outer, inner = instance.outer.transform, instance.inner.transform
    data = (_SHADER.pack(2, instance.start, instance.duration, kind, colors, len(program.parameters))
            + array("f", program.parameters).tobytes()
            + _BINDING.pack(*_pose_channels(base), instance.outer.opacity * instance.inner.opacity,
                            outer.a, outer.b, outer.c, outer.d, outer.tx, outer.ty,
                            inner.a, inner.b, inner.c, inner.d, inner.tx, inner.ty,
                            program.progress_scale, program.progress_offset, base.border))
    if colors:
        data += _INKS.pack(base.fill.red/255, base.fill.green/255, base.fill.blue/255,
                           base.outline.red/255, base.outline.green/255, base.outline.blue/255)
    return data


_POSE = Struct("<6d")
_GRID = Struct("<3I")


def _pose_bytes(m: Affine2D) -> bytes:
    return _POSE.pack(m.a, m.b, m.c, m.d, m.tx, m.ty)


def _coverage_motion(span: DrawSpan, poses: bytes) -> bytes:
    if span.shader is None and not span.composed:
        return b""
    if poses:
        return poses
    instance = span.shader
    if instance and isinstance(instance.program, _ParticleMotion):
        program = instance.program
        lo, hi = program.offset_bounds
        return (_WORD.pack(2) + _pose_bytes(instance.outer.transform) + _pose_bytes(instance.base.transform)
                + _pose_bytes(instance.inner.transform) + _PARTICLE.pack(program.peak_scale, lo.x, lo.y, hi.x, hi.y))
    if (instance and instance.program.channels & _GEOMETRY_CHANNELS) or any(
        call.program.channels & _GEOMETRY_CHANNELS for layer in span.composed for call in layer.invocations
    ):
        # An opaque geometry shader can move between every pair of samples.
        return _WORD.pack(0)
    first = _pose_bytes(span.draw.transform)
    if span.motion is None:
        return _PAIR.pack(1, 1) + first + _REAL.pack(0.)
    return _PAIR.pack(1, 2) + first + _pose_bytes(span.motion.end_state.transform) + _REAL.pack(0.)


# Process-local transport to the native timeline linker. Each span header
# precedes its tile/record/plane triples; no Python draw objects cross the pipe.
_WORD = Struct("<I")
_PAIR = Struct("<II")
_REAL = Struct("<d")
_PARTICLE = Struct("<5d")


_ZOOM_CURVE = Struct("<I3f")
_RESOLVED = Struct("<ddi")
_RESOLVED_CLIP = Struct("<I5dI")
_PROJECTION = Struct("<2d")
_GROUP_CLIP = Struct("<5dI")
_WIPE_PAINT = Struct("<IIdI")
_STRIP_INK = Struct("<Id")
_ALPHAS = Struct("<2f")
_RESOLVED_STATE = Struct("<8diI")
_RESOLVED_PLANE = Struct("<I6d5I")


type _SpanGroups = list[tuple[int, bytes]]


def _lower_draws(
    frames: HookDrawResolver,
    atlas: _CoverageAtlas,
    table: _HookRecordTable,
    cols: int,
    rows: int,
    samples: dict[int, SampledLeaf] | None, callback_fps: float | None, intervals: list[tuple[int, int]],
) -> bytes:
    clock = table.clock
    glyph_motion = GlyphMotionCache()
    coverage_poses: dict[tuple[object, ...], bytes] = {}
    def events(
        order: int, stream: Iterator[_SpanPaint],
    ) -> Iterator[tuple[int, DrawSpan, bytes, _BandedSpan | None]]:
        for span, band in stream:
            instance = span.shader
            bounds = b""
            if (instance is not None and isinstance(instance.program, _LyricShaderMotion)
                    and (coverage := instance.program.coverage) is not None):
                program = instance.program
                if min(program.progress_offset, program.progress_offset + program.progress_scale) >= 0 and max(
                    program.progress_offset, program.progress_offset + program.progress_scale,
                ) <= 1:
                    outer, inner = instance.outer.transform, instance.inner.transform
                    # Catalog motion bounds depend on geometry alone. Paint aliases of
                    # a glyph share its motion and affine basis but carry different inks.
                    base = instance.base
                    key = (coverage, outer, inner, base.position, base.scale, base.skew, base.rotation)
                    cached = coverage_poses.get(key)
                    if cached is None:
                        cached = coverage_poses[key] = _core.glyph_envelope(
                            coverage[0], _pose_channels(base), base.transform, outer, inner, coverage[1],
                        )
                    bounds = cached
            yield order, span, bounds, band

    def draw_spans(
        order: int, *, fused_wipe: bool = False,
        band_window: tuple[tuple[float, float], ...] | None = None,
    ) -> Iterator[DrawSpan]:
        leaf = frames.leaves[order]
        if samples is not None:
            return iter((DrawSpan(clock.start, clock.end, frames.draw_sample(samples[order])),))
        clip = leaf.node.clip
        visible = band_window if band_window is not None else (
            tuple(visible_windows(clip.deform, leaf.node.time_origin, clock))
            if not fused_wipe and isinstance(clip, RectangleClip) and isinstance(clip.deform, RectangleKeyframes)
            else None
        )
        return continuous_draw_spans(frames, leaf, clock.start, clock.end, cache=glyph_motion,
                                     visible=visible, callback_fps=callback_fps)

    start, end = clock.start, clock.end
    streams = []
    wipes: dict[int, Wipe] = {}
    clip_rows: dict[int, tuple[int, int]] = {}

    def track_rows(order: int) -> None:
        clip = frames.leaves[order].node.clip
        if not isinstance(clip, RectangleClip) or clip.space != "local":
            return
        if clip.deform is not None and not isinstance(clip.deform, RectangleKeyframes):
            # Callable bounds may move anywhere in the mask. The constructor
            # rectangle is only a placeholder until the output clock is known.
            return
        top, bottom = clip.top, clip.bottom
        if isinstance(clip.deform, RectangleKeyframes):
            top, bottom = _core.rectangle_rows(clip.deform._packed_keys)
        # The shader stores rectangle coordinates as float32.
        top, bottom = array("f", (top, bottom))
        if isfinite(top) and isfinite(bottom):
            clip_rows[order] = floor(top), ceil(bottom)

    if samples is not None:
        for order in samples:
            streams.append(events(order, ((span, None) for span in draw_spans(order))))
    for first_order, stop_order in intervals:
        i = first_order
        while samples is None and i < stop_order:
            leaf = frames.leaves[i]
            if leaf.end > start - 1e-9 and leaf.start < end + 1e-9:
                key = band_key(leaf)
                if key:
                    j = i + 1
                    while j < stop_order and band_key(frames.leaves[j]) == key:
                        j += 1
                    orders = tuple(range(i, j))
                    band = match_band(frames.leaves, orders)
                    if band is not None:
                        envelope = RectangleKeyframes(tuple(
                            (time, (edges[2], edges[0], edges[-1], edges[1]))
                            for time, edges in band.keys
                        ))
                        window = tuple(visible_windows(envelope, leaf.node.time_origin, clock))
                        per_order = _band_spans(band, {
                            order: list(draw_spans(order, band_window=window)) for order in orders
                        })
                        streams.extend(events(order, iter(spans)) for order, spans in per_order.items())
                        for order in per_order:
                            track_rows(order)
                        i = j
                        continue
                if i + 1 < stop_order:
                    wipe = match_wipe(leaf, frames.leaves[i + 1])
                    if wipe is not None:
                        i += 1
                        wipes[i] = wipe
                if i not in wipes:
                    track_rows(i)
                streams.append(events(i, ((span, None) for span in draw_spans(i, fused_wipe=i in wipes))))
            i += 1
    @lru_cache(maxsize=256)
    def inherited_track(order: int) -> bytes:
        groups = frames.group_clips.get(frames.leaves[order].node.id, ())
        data = bytearray(_WORD.pack(len(groups)))
        for group, rect in groups:
            keys = rect.deform._packed_keys if isinstance(rect.deform, RectangleKeyframes) else b""
            data.extend(_GROUP_CLIP.pack(rect.left, rect.top, rect.right, rect.bottom, group.time_origin, len(keys) // 40))
            data.extend(keys)
        return bytes(data)

    @lru_cache(maxsize=256)
    def wipe_paint(order: int, kind: int) -> bytes:
        edge = frames.leaves[order].node.clip
        if isinstance(edge, _FeatheredWipeClip):
            before = edge.before_fill if kind == 0 else edge.before_outline
            width, core, base = edge.width, edge.front_color, edge.before_gradient
        elif wipe := wipes.get(order):
            before = wipe.before.fill if kind == 0 else wipe.before.outline
            width, core, base = 0., None, wipe.gradient
        else:
            return bytes(4)
        data = _WIPE_PAINT.pack(1, _rgb(before), width, core is not None)
        if core is not None:
            data += _WORD.pack(_rgb(core))
        if base is None:
            return data + bytes(8)
        gradient, has_stops = _gradient_plane(base, kind)
        table.has_gradient |= has_stops
        return data + gradient

    band_keys: dict[tuple[int, ...], bytes] = {}
    def band_geometry(band: ColorBand, origin: float) -> bytes:
        if (data := band_keys.get(band.orders)) is None:
            keys = band.keys
            fields = array("f", (v for time, bounds in keys for v in (origin + time, *bounds)))
            data = band_keys[band.orders] = _PAIR.pack(len(keys), len(keys[0][1])) + fields.tobytes()
        return data

    grid = _GRID.pack(cols, rows, _TILE)
    spans = bytearray()
    pending = bytearray(grid)
    resolved_flags = int(table.relocatable) | int(table.has_materials) * 12 | 16 | 32 | 64 | 128 | 256 | 512 | 1024

    def flush() -> None:
        if len(pending) > len(grid):
            batched, body = table.pool.resolved(bytes(pending), resolved_flags)
            table.has_batches |= batched
            spans.extend(body)
            del pending[len(grid):]

    for order, span, poses, band in chain.from_iterable(streams):
        draw = span.draw
        clip = frames.leaves[order].node.clip
        projection = (clip.slope, clip.pivot_y) if isinstance(clip, _SweepClip) and clip.slope else None
        m = draw.transform
        motion = _bound_motion(table, span)
        envelope = _coverage_motion(span, poses)
        table.has_motion |= bool(motion)
        pending.extend(_RESOLVED.pack(span.first, span.stop, order))
        if band is not None:
            table.has_bands = True
            pending.extend(_WORD.pack(12 + int(projection is not None)))
            pending.extend(band_geometry(band.layout, frames.leaves[order].node.time_origin))
            if projection:
                pending.extend(_PROJECTION.pack(*projection))
        elif draw.clip is None and not span.clip_keys and not projection:
            pending.extend(bytes(4))
        else:
            keys = span.clip_keys._packed_keys if span.clip_keys else b""
            bounds = draw.clip.bounds if draw.clip else (0., 0., 0., 0.)
            if wipe := wipes.get(order):
                space = 4 + 2 * wipe.edge + int(projection is not None)
            elif draw.clip is None:
                space = 14 + int(projection is not None)
            elif projection:
                space = 3 if draw.clip.local else 16
            else:
                space = 1 + int(draw.clip.local)
            pending.extend(_RESOLVED_CLIP.pack(space, *bounds, frames.leaves[order].node.time_origin, len(keys) // 40))
            pending.extend(keys)
            if projection:
                pending.extend(_PROJECTION.pack(*projection))
        if samples is not None and draw.inherited_clips:
            pending.extend(_WORD.pack(len(draw.inherited_clips)))
            for group_clip in draw.inherited_clips:
                pending.extend(_GROUP_CLIP.pack(*group_clip.bounds, 0., 0))
            table.has_group_clip = True
        else:
            inherited = inherited_track(order)
            pending.extend(inherited)
            table.has_group_clip |= len(inherited) > 4
        pending.extend(_WORD.pack(len(motion)))
        pending.extend(motion)
        pending.extend(_WORD.pack(len(envelope)))
        pending.extend(envelope)
        mode = 0
        variants = (draw.mask_planes,)
        if span.alternate_masks is not None:
            mode = 1 if round((1 - draw.opacity * draw.face_opacity) * 255) == 0 else -1
            variants = (draw.mask_planes, span.alternate_masks)
        pending.extend(_RESOLVED_STATE.pack(m.a, m.b, m.c, m.d, m.tx, m.ty,
                                            draw.opacity, draw.face_opacity, mode, 0))
        table.has_feather |= isinstance(clip, _FeatheredWipeClip)
        count_at = len(pending) - _WORD.size
        count = 0
        mask_rows = clip_rows.get(order)
        for variant, planes in enumerate(variants):
            for index, (x, y, w, h, kind, color, pixels) in enumerate(planes):
                stroke = draw.fixed_stroke if kind in (1, 2) else None
                top, bottom = y, y + h
                if mask_rows is not None and stroke is None:
                    top, bottom = max(y, mask_rows[0]), min(y + h, mask_rows[1])
                if top >= bottom:
                    continue
                count += 1
                uv = atlas.add(w, h, pixels) if pixels else (0xffffffff, 0xffffffff)
                fixed = table.fixed_stroke(atlas, stroke, draw.border) if stroke else 0xffffffff
                pending.extend(_RESOLVED_PLANE.pack(variant, x, y, w, h, top, bottom - top, *uv, color, kind, fixed))
                if band is not None:
                    shader = band.strips[0].shader
                    relative = shader is not None and isinstance(shader.program, _LyricShaderMotion)
                    pending.extend(_PAIR.pack(len(band.strips), relative))
                    for strip in band.strips:
                        ink = strip.draw
                        images = strip.alternate_masks if variant else ink.mask_planes
                        assert images is not None
                        pending.extend(_STRIP_INK.pack(images[index][5], ink.face_opacity))
                        if ink.gradient is None:
                            pending.extend(bytes(8))
                        else:
                            gradient, has_stops = _gradient_plane(ink.gradient, kind)
                            pending.extend(gradient)
                            table.has_gradient |= has_stops
                        if relative:
                            assert strip.shader is not None
                            pending.extend(_ALPHAS.pack(strip.shader.base.opacity, strip.shader.outer.opacity * strip.shader.inner.opacity))
                        else:
                            pending.extend(_ALPHAS.pack(ink.opacity, strip.motion.end_state.opacity if strip.motion else ink.opacity))
                if draw.gradient is None:
                    pending.extend(bytes(8))
                else:
                    gradient, has_stops = _gradient_plane(draw.gradient, kind)
                    pending.extend(gradient)
                    table.has_gradient |= has_stops
                side = draw.side_shading if kind == 3 else None
                shader = draw.shader_paint
                pending.extend(_WORD.pack(int(side is not None) | int(shader is not None) << 1))
                if side:
                    depth_pixels, back = side
                    pending.extend(_GRID.pack(*atlas.add(w, h, depth_pixels), _rgb(back)))
                pending.extend(wipe_paint(order, kind) if kind in (0, 1) else bytes(4))
                if shader:
                    table.functions[shader.functions] = None
                    program = table.paints.setdefault(shader.source, len(table.paints))
                    pending.extend(_PAIR.pack(program, len(shader.parameters)))
                    pending.extend(array("f", shader.parameters).tobytes())
                    pending.extend(_ALPHAS.pack(draw.time_origin, draw.border))
                if table.has_materials:
                    try:
                        calls = table.materials.calls(draw, kind, table.clock) if draw.material_effects else ()
                    except (ValueError, OverflowError) as error:
                        raise SceneCompileError(str(error), object_id=draw.object_id) from error
                    pending.extend(_WORD.pack(len(calls)))
                    for call in calls:
                        pending.extend(call)
        _WORD.pack_into(pending, count_at, count)
        if len(pending) >= 1024 * 1024:
            flush()
    flush()
    return bytes(spans)


def _finish_index(frames: HookDrawResolver, table: _HookRecordTable, groups: _SpanGroups) -> int:
    width, height = frames.resolution
    cols = ceil(width / _TILE)
    start, end = table.clock.start, table.clock.end
    encoded, directory, error = _core.hook_tile_index(
        groups, width, height, len(table.values), start, end,
    )
    if error is not None:
        time, tile, owner, count, limit = error
        if tile >= 0:
            node = frames.leaves[owner].node
            raise SceneCompileError(
                f"Hook GPU work budget exceeded at {time:g}s: "
                f"tile ({tile % cols}, {tile // cols}) has {count} draw candidates (limit {limit}). "
                "Reuse masks or bound motion coverage.", object_id=node.id, origin=node.origin,
            )
        raise SceneCompileError(
            f"Hook GPU work budget exceeded at {time:g}s: {count:,} per-pixel draw candidates "
            f"(limit {limit:,}). Reuse masks or bound motion coverage."
        )
    table.values.frombytes(encoded)
    return directory


def export_continuous_hook(
    frames: HookDrawResolver,
    path: Path,
    start: float,
    duration: float | None,
    *,
    resources: bool,
    source_fps: float | None = None,
    callback_fps: float | None = None,
    max_bytes: int | None = None, overlay: bool = False,
) -> None:
    frames._ensure_materialized()
    if max_bytes is not None and (type(max_bytes) is not int or max_bytes < 1):
        raise ValueError("Hook byte budget must be a positive integer")
    if callback_fps is not None and (isinstance(callback_fps, bool) or not 1 <= callback_fps <= 240):
        raise ValueError("hook fps must be in 1..240")
    if source_fps is not None and (not isfinite(source_fps) or not 0 < source_fps <= 1e6):
        raise ValueError("source_fps must be a positive finite video rate")
    end = frames.end if duration is None else start + duration
    if not (isfinite(start) and isfinite(end) and 0 <= start < end <= 10_000_000):
        raise ValueError("continuous Hook needs a nonempty interval within 0..10000000 seconds")
    if shader_seconds(start) >= shader_seconds(end):
        raise ValueError("continuous Hook interval is too short for the shader clock")
    _write_hook(
        frames, path, HookClock(start, end), resources=resources,
        max_bytes=max_bytes, source_fps=source_fps, callback_fps=callback_fps, overlay=overlay,
    )


def export_sampled_resources(
    frames: HookDrawResolver, path: Path, clock: HookClock, time: float, samples: dict[int, SampledLeaf],
) -> None:
    _write_hook(frames, path, clock, resources=True, max_bytes=None, sample=time, samples=samples)


def _write_hook(
    frames: HookDrawResolver, path: Path, clock: HookClock, *, resources: bool,
    max_bytes: int | None, source_fps: float | None = None, sample: float | None = None, callback_fps: float | None = None,
    overlay: bool = False, samples: dict[int, SampledLeaf] | None = None,
) -> None:
    w, h = frames.resolution
    cols, rows = ceil(w / _TILE), ceil(h / _TILE)
    from .parallel import lower_song
    merged = lower_song(frames, clock, sample, callback_fps)
    if merged is None:
        atlas = _core.MaskAtlas()
        table = _HookRecordTable(clock, (1, clock.start, clock.end, w, h, cols, 0))
        table.has_materials = frames.has_materials
        spans = _lower_draws(frames, atlas, table, cols, rows, samples, callback_fps, [(0, len(frames.leaves))])
        groups = [(0, spans)]
        table.values.frombytes(table.pool.records())
        invocations = table.pool.sites(6)
    else:
        atlas, table, groups, joined_invocations = merged
        invocations = joined_invocations
    timeline = _finish_index(frames, table, groups)
    table.values[6] = timeline
    cases = "\n".join(
        f"case {kind}: {{ {body} }} break;" for body, kind in table.programs.items()
    )
    material_source = table.materials.finalize(table.values, invocations)
    sweep = table.materials.sweep() if table.has_feather else ""
    features = sum(1 << bit for bit, enabled in enumerate((
        table.animated_colors, table.has_gradient, table.has_fixed_stroke, table.has_group_clip,
        table.has_motion, table.has_composed, table.has_bands, table.has_batches,
    )) if enabled)
    paints = "\n".join(f"case {index}: {{ {body} }} break;" for body, index in table.paints.items())
    source = _core.assemble_shader(
        features, source_fps, ("\n".join(table.functions), material_source, sweep, cases, paints),
    )
    if resources:
        from .resources import write_resources

        metadata: dict[str, object] = {"time": {"version": 1, "start": clock.start, "end": clock.end}}
        if parameters := table.materials.parameters():
            metadata["parameters"] = parameters
        if sample is not None:
            metadata["sample"] = sample
        shader = source.split("//!BIND KARADATA\n", 1)[1]
        write_resources(path, atlas.data, table.values.tobytes(), shader, metadata, table.materials.symbols())
        return
    if overlay and not any(name.startswith("OVERLAY_") for name in table.materials.symbols()):
        source = _core.overlay_shader(source, table.values[timeline:timeline + cols * rows], w, h)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            _core.write_hook(out.fileno(), atlas.data, table.values,
                             table.materials.hook_parameters() + source, max_bytes)
            out.close()
            temp.replace(path)
        finally:
            out.close()
            temp.unlink(missing_ok=True)
