"""Serialize the scene shader and textures as preview resources or a libplacebo package."""

import hashlib
import json
from array import array
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain
from math import ceil, floor, hypot, isfinite
from pathlib import Path
from struct import Struct
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Protocol

from ... import _text_native
from ..._karaoke_motion import ZoomScale, _LyricShaderMotion
from ..._karaoke_sprites import _ParticleMotion
from ..._native_types import RasterImage
from ...easing import ProgressCurve
from ...geometry import Affine2D, Vec2
from ...lyrics.highlights import _FeatheredWipeClip
from ...paint_fields import LinearGradient
from ...scene import (
    RectangleClip,
    RectangleKeyframes,
    SceneCompileError,
    VisualNode,
    _SweepClip,
)
from ...scene_animation import VisualState
from .bands import ColorBand, band_key, match_band, same_band_span, visible_windows
from .clock import HookClock, next_shader_second, shader_seconds
from .composed_motion import CHANNELS
from .draws import DrawCommand, HookDrawResolver
from .materials import MaterialPrograms
from .motion import DrawSpan, GlyphMotionCache, ShaderInstance, continuous_draw_spans
from .wipes import Wipe, match_wipe

_WIDTH = 2048
_TILE = 64
_MAX_TILE_DRAWS = 1024
_MAX_FRAME_DRAWS_PER_PIXEL = 128
_FRAME_BUDGET_AREA = 1920 * 1080
_GEOMETRY_CHANNELS = frozenset({"position", "scale", "rotation", "skew"})


class _Writer(Protocol):
    def write(self, data: bytes, /) -> int: ...


class _BoundedWriter:
    def __init__(self, target: _Writer, limit: int) -> None:
        self.target = target
        self.limit = limit
        self.written = 0

    def write(self, data: bytes, /) -> int:
        if self.written + len(data) > self.limit:
            raise ValueError(f"Hook byte budget exceeded (limit {self.limit} bytes)")
        size = self.target.write(data)
        self.written += size
        return size


class _Atlas:
    """Shelf-pack coverage. Clamp sampling inside each rectangle in the shader."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.locations: dict[tuple[int, int, bytes], tuple[int, int]] = {}
        self.x = self.y = self.row = 0

    def add(self, width: int, height: int, pixels: bytes) -> tuple[int, int]:
        key = width, height, pixels
        if key in self.locations:
            return self.locations[key]
        if width > _WIDTH:
            raise ValueError("hook mask exceeds 2048 pixels in width")
        if self.x + width > _WIDTH:
            self.x, self.y, self.row = 0, self.y + self.row, 0
        if self.y + height > 8192:
            raise ValueError("hook mask atlas is full; export a shorter interval")
        size = (self.y + height) * _WIDTH
        if size > len(self.data):
            self.data.extend(bytes(size - len(self.data)))
        for row in range(height):
            dest = (self.y + row) * _WIDTH + self.x
            self.data[dest : dest + width] = pixels[row * width : (row + 1) * width]
        point = self.locations[key] = self.x, self.y
        self.x += width
        self.row = max(self.row, height)
        return point


class _HookRecordTable:
    """Intern repeated timeline, tile, material and draw records in one float texture."""

    def __init__(self, clock: HookClock) -> None:
        self.clock = clock
        self.functions: dict[str, None] = {}
        self.paints: dict[str, int] = {}
        self.programs: dict[str, int] = {}
        self.materials = MaterialPrograms()
        self.has_materials = False
        self.has_feather = False
        self.has_gradient = False
        self.has_fixed_stroke = False
        self.has_group_clip = False
        self.animated_colors = False
        self.has_motion = False
        self.has_composed = False
        self.has_bands = False
        self.has_batches = False
        self.values = array("f")
        self.records: dict[bytes, int] = {}
        # Material case numbers are finalized after all draws have been visited.
        # Their records must never alias identical bytes used for geometry or paint.
        self.material_invocations: dict[bytes, int] = {}

    def add(self, *record: float, material_invocation: bool = False) -> int:
        pool = self.material_invocations if material_invocation else self.records
        packed = array("f", record).tobytes()
        existing = pool.get(packed)
        if existing is not None:
            return existing
        offset = len(self.values)
        # Above 2**24, float32 cannot encode every scalar address. Texel-aligned
        # record starts and curve tags (+/-4) stay exact up to the texture limit.
        padding = (-offset) % 4 if offset >= 2**24 - 4 else 0
        offset += padding
        if offset + len(record) > _WIDTH * 8192 * 4:
            raise ValueError("hook data texture is full; export a shorter interval")
        if padding:
            self.values.extend([0.0] * padding)
        self.values.frombytes(packed)
        pool[packed] = offset
        return offset


def _ramp_record(table: _HookRecordTable, mat: LinearGradient | None, kind: int) -> int:
    ramp = (
        None
        if mat is None
        else mat.fill
        if kind == 0
        else mat.outline
        if kind == 1
        else None
    )
    if ramp is None:
        return -1
    table.has_gradient = True
    return table.add(
        len(ramp.stops),
        *(
            n
            for s in ramp.stops
            for n in (
                s.position,
                s.color.red / 255,
                s.color.green / 255,
                s.color.blue / 255,
            )
        ),
    )


def _plane_record(
    table: _HookRecordTable,
    atlas: _Atlas,
    draw: DrawCommand,
    image: RasterImage,
    sweep: _SweepClip | None,
    wipe: Wipe | None,
    band: int,
) -> tuple[int, int, int]:
    x, y, w, h, kind, color, pixels = image
    u, v = atlas.add(w, h, pixels) if pixels else (-1, -1)
    mat = draw.gradient
    stops = _ramp_record(table, mat, kind)
    if kind == 3 and draw.side_shading is not None:
        depth_pixels, back = draw.side_shading
        stops = table.add(*atlas.add(w, h, depth_pixels), back.red / 255, back.green / 255, back.blue / 255)
    feather = -1
    edge = sweep if isinstance(sweep, _FeatheredWipeClip) else None
    table.has_feather |= edge is not None
    if (edge is not None or wipe is not None) and kind in (0, 1):
        if edge is not None:
            before = edge.before_fill if kind == 0 else edge.before_outline
            base = edge.before_gradient
        else:
            assert wipe is not None
            before = wipe.before.fill if kind == 0 else wipe.before.outline
            base = wipe.gradient
        core = edge.front_color if edge else None
        core_id = (
            -1
            if core is None
            else table.add(core.red / 255, core.green / 255, core.blue / 255)
        )
        feather = table.add(
            before.red / 255,
            before.green / 255,
            before.blue / 255,
            edge.width if edge else 0,
            core_id,
            _ramp_record(table, base, kind),
            int(base is not None and base.space == "screen"),
            int(base is not None and base.axis == "y"),
        )
    fixed = -1
    if draw.fixed_stroke is not None and kind in (1, 2):
        table.has_fixed_stroke = True
        stroke = draw.fixed_stroke
        fx, fy, fw, fh, _, _, face = stroke.face
        mask = table.add(fx, fy, fw, fh, *atlas.add(fw, fh, face))
        fixed = table.add(
            table.add(*stroke.grid), mask, draw.border, stroke.sigma,
            2 if stroke.solid_backing else int(stroke.filled),
            stroke.shadow.x, stroke.shadow.y,
        )
    geom = table.add(x, y, w, h, u, v, fixed)
    custom = -1
    if draw.shader_paint is not None:
        shader = draw.shader_paint
        table.functions[shader.functions] = None
        program = table.paints.setdefault(shader.source, len(table.paints))
        data = table.add(*shader.parameters) if shader.parameters else -1
        custom = table.add(program, data, draw.time_origin, kind, draw.border)
    materials = -1
    if draw.material_effects:
        try:
            materials = table.materials.record(draw, kind, table.add, table.clock)
        except (ValueError, OverflowError) as error:
            raise SceneCompileError(str(error), object_id=draw.object_id) from error
    paint = _paint_record(table, draw, kind, color, stops, feather, custom, materials)
    return geom, paint, band


def _draw_state_record(
    table: _HookRecordTable,
    draw: DrawCommand,
    motion: int,
    clip_motion: int,
    inherited: int,
    sweep: _SweepClip | None,
    wipe: Wipe | None,
    banded: bool,
    mode: int,
) -> tuple[float, ...]:
    table.has_group_clip |= inherited >= 0
    table.has_motion |= motion >= 0
    table.has_bands |= banded
    m = draw.transform
    transform = table.add(m.a, m.b, m.c, m.d, m.tx, m.ty)
    clip = -1
    if banded:
        clip = -6
    elif wipe is not None:
        # Tags -2 through -5 select which rectangle side supplies the shader wipe.
        clip = -2 - wipe.edge
    elif draw.clip is not None:
        clip = table.add(*draw.clip.bounds, int(draw.clip.local))
    projection = table.add(sweep.slope, sweep.pivot_y) if sweep is not None and sweep.slope else -1
    return transform, clip, draw.opacity, motion, clip_motion, inherited, projection, mode, draw.face_opacity


def _paint_record(
    table: _HookRecordTable, draw: DrawCommand, kind: int, color: int, stops: int,
    feather: int = -1, custom: int = -1, materials: int = -1,
) -> int:
    mat = draw.gradient
    return table.add(
        *(float(color >> s & 255) / 255 for s in (24, 16, 8)),
        1 - (color & 255) / 255,
        stops,
        int(mat is not None and mat.space == "screen"),
        int(mat is not None and mat.axis == "y"),
        feather,
        custom,
        kind,
        draw.face_opacity,
        *((materials,) if table.has_materials else ()),
    )


@dataclass(frozen=True)
class _BandedSpan:
    layout: ColorBand
    strips: tuple[DrawSpan, ...]

    def paint(self, table: _HookRecordTable, track: int, index: int, alternate: bool) -> int:
        shader = self.strips[0].shader
        relative_alpha = shader is not None and isinstance(shader.program, _LyricShaderMotion)
        entries = []
        for span in self.strips:
            draw = span.draw
            masks = span.alternate_masks if alternate else draw.mask_planes
            assert masks is not None
            _, _, _, _, kind, color, _ = masks[index]
            paint = _paint_record(table, draw, kind, color, _ramp_record(table, draw.gradient, kind))
            if relative_alpha:
                assert span.shader is not None
                entries.extend((paint, span.shader.base.opacity, span.shader.outer.opacity * span.shader.inner.opacity))
            else:
                end_alpha = span.motion.end_state.opacity if span.motion is not None else draw.opacity
                entries.extend((paint, draw.opacity, end_alpha))
        return table.add(track, len(self.strips), int(relative_alpha), *entries)


type _SpanPaint = tuple[DrawSpan, _BandedSpan | None]
type _Plane = tuple[int, int, int]
type _IndexedPlane = tuple[int, _Plane, RasterImage, float]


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


def _texture(
    out: _Writer, name: str, fmt: str, data: bytes | bytearray, stride: int
) -> None:
    rows = max(1, ceil(len(data) / stride))
    out.write(f"//!TEXTURE {name}\n//!SIZE {_WIDTH} {rows}\n//!FORMAT {fmt}\n".encode())
    out.write(b"//!FILTER LINEAR\n" if fmt == "r8" else b"//!FILTER NEAREST\n")
    for start in range(0, len(data), 32768):
        out.write(data[start : start + 32768].hex().encode())
    out.write(b"00" * (rows * stride - len(data)) + b"\n\n")


def _curve_record(table: _HookRecordTable, curve: int | ProgressCurve | ZoomScale) -> int:
    if isinstance(curve, ZoomScale):
        return 8 + table.add(curve.note, curve.duration, curve.exponent)
    if isinstance(curve, ProgressCurve):
        return -4 - table.add(len(curve.knots), *(v for knot in curve.knots for v in knot))
    return curve


def _local_pose(table: _HookRecordTable, pose: VisualState) -> int:
    return table.add(
        pose.position.x, pose.position.y, pose.scale.x, pose.scale.y,
        pose.skew.x, pose.skew.y, pose.rotation, pose.opacity, pose.border,
        pose.fill.red / 255, pose.fill.green / 255, pose.fill.blue / 255,
        pose.outline.red / 255, pose.outline.green / 255, pose.outline.blue / 255,
    )


def _composition_record(table: _HookRecordTable, span: DrawSpan) -> int:
    layers = []
    colors = 0
    for layer in span.composed:
        invocations = []
        for call in layer.invocations:
            program = call.program
            table.functions[program.functions] = None
            kind = table.programs.setdefault(program.source, len(table.programs))
            args = table.add(*program.parameters) if program.parameters else -1
            writes = sum(1 << i for i, name in enumerate(CHANNELS) if name in program.channels)
            invocations.append(table.add(
                kind, args, _local_pose(table, call.captured) if call.captured is not None else -1,
                writes, call.start, call.duration,
                program.progress_scale, program.progress_offset, _curve_record(table, call.rate),
                table.clock.boundary(call.start + call.duration),
            ))
        captures = tuple(invocations)
        layers.append(table.add(_local_pose(table, layer.base), len(captures), *captures))
    for call in span.composed[-1].invocations:
        colors |= int("fill" in call.program.channels) | 2 * int("outline" in call.program.channels)
    table.has_composed = True
    return table.add(0, 0, 0, -3, table.add(len(layers), colors, *layers))


def _motion_record(table: _HookRecordTable, span: DrawSpan) -> int:
    if span.composed:
        return _composition_record(table, span)
    instance = span.shader
    if instance is not None:
        program = instance.program
        table.functions[program.functions] = None
        kind = table.programs.setdefault(program.source, len(table.programs))
        base = instance.base
        matrices = []
        for state in (instance.outer, instance.inner):
            m = state.transform
            matrices.extend((m.a, m.b, m.c, m.d, m.tx, m.ty))
        args = table.add(*program.parameters) if program.parameters else -1
        colors = 0
        if instance.local:
            colors = int("fill" in program.channels) + 2 * int("outline" in program.channels)
        if colors:
            table.animated_colors = True
        binding = table.add(
            kind,
            args,
            base.position.x,
            base.position.y,
            base.scale.x,
            base.scale.y,
            base.skew.x,
            base.skew.y,
            base.rotation,
            base.opacity,
            instance.outer.opacity * instance.inner.opacity,
            *matrices,
            program.progress_scale,
            program.progress_offset,
            base.border,
            colors,
            *((base.fill.red/255, base.fill.green/255, base.fill.blue/255,
               base.outline.red/255, base.outline.green/255, base.outline.blue/255) if colors else ()),
        )
        return table.add(
            instance.start,
            instance.duration,
            0,
            -1,
            binding,
        )
    motion = span.motion
    if motion is None:
        return -1
    curve = _curve_record(table, motion.curve)
    m = motion.end_state.transform
    end = table.add(m.a, m.b, m.c, m.d, m.tx, m.ty, motion.end_state.opacity)
    return table.add(
        motion.start,
        motion.duration,
        motion.peak_progress,
        curve,
        end,
        int(motion.fast_reveal),
    )


def _tiles_in_bounds(
    left: float, top: float, right: float, bottom: float,
    cols: int, rows: int, padding: float,
) -> Iterator[int]:
    x0, x1 = max(0, floor((left - padding) / _TILE)), min(cols, ceil((right + padding) / _TILE))
    y0, y1 = max(0, floor((top - padding) / _TILE)), min(rows, ceil((bottom + padding) / _TILE))
    for row in range(y0, y1):
        for col in range(x0, x1):
            yield row * cols + col


def _tiles(
    image: RasterImage, transforms: tuple[Affine2D, ...], cols: int, rows: int,
    padding: float = 0,
) -> Iterator[int]:
    x, y, w, h, *_ = image
    right, bottom = x + w, y + h
    left_min = top_min = float("inf")
    right_max = bottom_max = -float("inf")
    for m in transforms:
        # Each screen axis is linear in the two local coordinates. Its
        # coefficients pick the opposite corners that bound that axis.
        ax, bx = (x, right) if m.a >= 0 else (right, x)
        ay, by = (y, bottom) if m.c >= 0 else (bottom, y)
        cx, dx = (x, right) if m.b >= 0 else (right, x)
        cy, dy = (y, bottom) if m.d >= 0 else (bottom, y)
        left_min = min(left_min, m.a * ax + m.c * ay + m.tx)
        right_max = max(right_max, m.a * bx + m.c * by + m.tx)
        top_min = min(top_min, m.b * cx + m.d * cy + m.ty)
        bottom_max = max(bottom_max, m.b * dx + m.d * dy + m.ty)
    yield from _tiles_in_bounds(left_min, top_min, right_max, bottom_max, cols, rows, padding)


def _particle_tiles(
    instance: ShaderInstance, program: _ParticleMotion, image: RasterImage,
    cols: int, rows: int, padding: float,
) -> Iterator[int]:
    outer = instance.outer.transform
    base = instance.base.transform
    inner = instance.inner.transform
    x, y, w, h, *_ = image
    radius = 0.0
    shape = base @ inner
    for dx in (x, x + w):
        for dy in (y, y + h):
            px = shape.a * dx + shape.c * dy + shape.tx - base.tx
            py = shape.b * dx + shape.d * dy + shape.ty - base.ty
            radius = max(radius, hypot(px, py))
    # Uniform scale and rotation cannot move a point beyond this radius.
    # The local centre translates independently across this rectangle.
    radius *= program.peak_scale
    width, height = radius * hypot(outer.a, outer.c), radius * hypot(outer.b, outer.d)
    lo, hi = program.offset_bounds
    centres = [outer.apply(instance.base.position + Vec2(dx, dy))
               for dx in (lo.x, hi.x) for dy in (lo.y, hi.y)]
    yield from _tiles_in_bounds(
        min(p.x for p in centres) - width, min(p.y for p in centres) - height,
        max(p.x for p in centres) + width, max(p.y for p in centres) + height,
        cols, rows, padding + 1,
    )


# Process-local transport to the native timeline linker. Each span header
# precedes its tile/record/plane triples; no Python draw objects cross the pipe.
_SPAN_HEADER = Struct("=ddiI")
_TILE_COMMAND = Struct("=iii")


type _SpanGroups = list[tuple[int, bytes]]


def _lower_draws(
    frames: HookDrawResolver,
    atlas: _Atlas,
    table: _HookRecordTable,
    cols: int,
    rows: int,
    sample: float | None, callback_fps: float | None, intervals: list[tuple[int, int]],
) -> bytes:
    clock = table.clock
    glyph_motion = GlyphMotionCache()
    coverage_poses: dict[tuple[object, ...], tuple[Affine2D, ...]] = {}
    def events(
        order: int, stream: Iterator[_SpanPaint],
    ) -> Iterator[tuple[int, DrawSpan, tuple[Affine2D, ...], _BandedSpan | None]]:
        for span, band in stream:
            instance = span.shader
            bounds = ()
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
                        cached = coverage_poses[key] = tuple(outer @ pose @ inner for pose in coverage(base))
                    bounds = cached
            yield order, span, bounds, band

    def draw_spans(
        order: int, *, fused_wipe: bool = False,
        band_window: tuple[tuple[float, float], ...] | None = None,
    ) -> Iterator[DrawSpan]:
        leaf = frames.leaves[order]
        if sample is not None:
            draw = frames.draw_at(leaf, sample)
            return iter((DrawSpan(clock.start, clock.end, draw),)) if draw is not None else iter(())
        clip = leaf.node.clip
        visible = band_window if band_window is not None else (
            tuple(visible_windows(clip.deform, leaf.node.time_origin, clock))
            if not fused_wipe and isinstance(clip, RectangleClip) and isinstance(clip.deform, RectangleKeyframes)
            else None
        )
        return continuous_draw_spans(frames, leaf, clock.start, clock.end, cache=glyph_motion,
                                     visible=visible, callback_fps=callback_fps)

    def clip_track(
        keys: RectangleKeyframes, node: VisualNode, edge: int | None = None,
    ) -> int:
        times = tuple(node.time_origin + time for time, _ in keys.keyframes)
        return table.add(
            len(times),
            *(value for time, (_, bounds) in zip(times, keys.keyframes, strict=True)
              for value in (time, table.add(*bounds) if edge is None else bounds[edge])),
        )

    start, end = clock.start, clock.end
    streams = []
    wipes: dict[int, Wipe] = {}
    band_tracks: dict[tuple[int, ...], int] = {}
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
            top = min(bounds[1] for _, bounds in clip.deform.keyframes)
            bottom = max(bounds[3] for _, bounds in clip.deform.keyframes)
        # The shader stores rectangle coordinates as float32.
        top, bottom = array("f", (top, bottom))
        if isfinite(top) and isfinite(bottom):
            clip_rows[order] = floor(top), ceil(bottom)

    if sample is not None:
        for order in frames.active_orders(sample):
            streams.append(events(order, ((span, None) for span in draw_spans(order))))
    for first_order, stop_order in intervals:
        i = first_order
        while sample is None and i < stop_order:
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
    clip_records: dict[int, int] = {}
    inherited_records: dict[str, int] = {}
    group_masks: dict[str, int] = {}

    last_order = -1
    paint_planes: dict[tuple[object, ...], list[_IndexedPlane]] = {}

    def index_planes(
        order: int, span: DrawSpan, band: _BandedSpan | None,
    ) -> tuple[tuple[float, ...], list[_IndexedPlane]]:
        draw = span.draw
        rows = clip_rows.get(order)
        wipe = wipes.get(order)
        node = frames.leaves[order].node
        clip_motion = clip_records.get(order, -1)
        band_track = -1
        if band is not None:
            band_track = band_tracks.get(band.layout.orders, -1)
            if band_track < 0:
                keys = band.layout.keys
                times = tuple(node.time_origin + time for time, _ in keys)
                band_track = band_tracks[band.layout.orders] = table.add(
                    len(keys),
                    *(value for time, (_, bounds) in zip(times, keys, strict=True)
                      for value in (time, table.add(*bounds))),
                )
        elif span.clip_keys and clip_motion < 0:
            clip_motion = clip_track(
                span.clip_keys, node, wipe.edge if wipe else None
            )
            clip_records[order] = clip_motion
        inherited = inherited_records.get(node.id, -1)
        inherited_clips = frames.group_clips.get(node.id, ())
        if sample is not None and draw.inherited_clips:
            masks = [table.add(table.add(*rect.bounds), -1) for rect in draw.inherited_clips]
            inherited = table.add(len(masks), *masks)
        elif inherited < 0 and inherited_clips:
            masks = []
            for group, rect in inherited_clips:
                if group.id not in group_masks:
                    base = table.add(rect.left, rect.top, rect.right, rect.bottom)
                    track = (
                        clip_track(rect.deform, group)
                        if isinstance(rect.deform, RectangleKeyframes)
                        else -1
                    )
                    group_masks[group.id] = table.add(base, track)
                masks.append(group_masks[group.id])
            inherited = inherited_records[node.id] = table.add(len(masks), *masks)
        clip = node.clip
        sweep = clip if isinstance(clip, _SweepClip) else None
        mode = 0
        variants = [draw.mask_planes]
        if span.alternate_masks is not None:
            # Select the native border bitmap at playback opacity without
            # sampling an entire fade or exporting a per-frame command list.
            mode = 1 if round((1 - draw.opacity * draw.face_opacity) * 255) == 0 else -1
            variants.append(span.alternate_masks)
        state = _draw_state_record(
            table, draw, _motion_record(table, span), clip_motion,
            inherited, sweep, wipe, band is not None, mode,
        )
        nonlocal last_order
        if last_order != order:
            paint_planes.clear()
            last_order = order
        # The pose record changes independently of the tinted bitmap and pen.
        # Include band paint only when its animation has been resolved per strip.
        paint = (draw.mask_planes, span.alternate_masks, draw.face_opacity, draw.border, draw.fixed_stroke)
        if band is None and (reused := paint_planes.get(paint)) is not None:
            return state, reused
        planes = []
        for variant, images in enumerate(variants):
            for index, image in enumerate(images):
                stroke = draw.fixed_stroke
                indexed_image = image
                # A projected sweep changes x only. Its local y bounds
                # still cut the coverage, including the scanline caps.
                # A fixed screen-space pen can extend beyond its bitmap.
                if rows is not None and not (stroke and image[4] in (1, 2)):
                    x, y, w, h, kind, color, pixels = image
                    top, bottom = rows
                    low, high = max(y, top), min(y + h, bottom)
                    if low >= high:
                        continue
                    indexed_image = x, low, w, high - low, kind, color, pixels
                band_paint = -1 if band is None else band.paint(table, band_track, index, variant > 0)
                record = _plane_record(table, atlas, draw, image, sweep, wipe, band_paint)
                padding = draw.border + 4 * stroke.sigma + 1 if stroke and image[4] in (1, 2) else 0
                planes.append((variant, record, indexed_image, padding))
        if band is None:
            paint_planes[paint] = planes
        return state, planes

    spans = bytearray()
    for order, span, poses, band in chain.from_iterable(streams):
        draw = span.draw
        composed_geometry = any(
            invocation.program.channels & _GEOMETRY_CHANNELS
            for layer in span.composed for invocation in layer.invocations
        )
        transforms = (
            (draw.transform,)
            if span.motion is None
            else (draw.transform, span.motion.end_state.transform)
        )
        state, planes = index_planes(order, span, band)
        batch: dict[int, tuple[list[_Plane], list[_Plane]]] = defaultdict(lambda: ([], []))
        for variant, record, indexed_image, padding in planes:
            if poses:
                tiles = _tiles(indexed_image, poses, cols, rows, padding + 1)
            elif span.shader and isinstance(span.shader.program, _ParticleMotion):
                tiles = _particle_tiles(span.shader, span.shader.program, indexed_image, cols, rows, padding)
            elif span.shader and span.shader.program.channels & _GEOMETRY_CHANNELS:
                # An opaque shader program can change a pose between any
                # two times. Use full conservative coverage until it has bounds.
                tiles = range(cols * rows)
            elif composed_geometry:
                tiles = range(cols * rows)
            else:
                tiles = _tiles(indexed_image, transforms, cols, rows, padding)
            for tile in tiles:
                batch[tile][variant].append(record)
        # Adjacent tiles usually contain the very same paint planes. Encode
        # one command for each distinct batch and share its address.
        commands_by_planes: dict[tuple[tuple[_Plane, ...], tuple[_Plane, ...]], int] = {}
        spans.extend(_SPAN_HEADER.pack(span.first, span.stop, order, len(batch)))
        for tile, (primary, alternate) in batch.items():
            key = tuple(primary), tuple(alternate)
            record = commands_by_planes.get(key)
            if record is None:
                if span.alternate_masks is None and len(primary) == 1:
                    record = table.add(*primary[0], *state)
                else:
                    table.has_batches = True
                    record = table.add(
                        -4 - table.add(*state), len(primary), len(alternate),
                        *(table.add(*plane) for plane in (*primary, *alternate)),
                    )
                commands_by_planes[key] = record
            spans.extend(_TILE_COMMAND.pack(tile, record, len(primary) + len(alternate)))
    return bytes(spans)


def _finish_index(frames: HookDrawResolver, table: _HookRecordTable, groups: _SpanGroups) -> int:
    width, height = frames.resolution
    cols = ceil(width / _TILE)
    start, end = table.clock.start, table.clock.end
    frame_budget = min(width * height, _FRAME_BUDGET_AREA) * _MAX_FRAME_DRAWS_PER_PIXEL
    encoded, directory, error = _text_native.hook_tile_index(
        groups, width, height, _TILE, len(table.values), _MAX_TILE_DRAWS, frame_budget, start, end,
    )
    if error is not None:
        time, tile, owner, count = error
        if tile >= 0:
            node = frames.leaves[owner].node
            raise SceneCompileError(
                f"Hook GPU work budget exceeded at {time:g}s: "
                f"tile ({tile % cols}, {tile // cols}) has {count} draw candidates (limit {_MAX_TILE_DRAWS}). "
                "Reuse masks or bound motion coverage.", object_id=node.id, origin=node.origin,
            )
        raise SceneCompileError(
            f"Hook GPU work budget exceeded at {time:g}s: {count:,} per-pixel draw candidates "
            f"(limit {frame_budget:,}). Reuse masks or bound motion coverage."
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


def export_live_frame(frames: HookDrawResolver, path: Path, time: float) -> None:
    if not isfinite(time) or not 0 <= time < 10_000_000:
        raise ValueError("live frame time must be within 0..10000000 seconds")
    start = shader_seconds(time)
    if start >= 10_000_000:
        raise ValueError("live frame rounds outside the shader clock")
    clock = HookClock(start, max(1.175494351e-38, next_shader_second(start)))
    _write_hook(frames, path, clock, resources=True, max_bytes=None, sample=time)


def _overlay_source(source: str, tiles: array[float], width: int, height: int) -> str:
    """Advertise conservative drawing bounds; ordinary players retain full-canvas UVs."""
    cols = ceil(width / _TILE)
    occupied = [i for i, track in enumerate(tiles) if track >= 0]
    if not occupied:
        return source
    left = min(i % cols for i in occupied) * _TILE / width
    top = (occupied[0] // cols) * _TILE / height
    right = min(1., (max(i % cols for i in occupied) + 1) * _TILE / width)
    bottom = min(1., (occupied[-1] // cols + 1) * _TILE / height)
    if (left, top, right, bottom) == (0., 0., 1., 1.):
        return source
    params = "".join(
        f"//!PARAM OVERLAY_{name}\n//!TYPE DYNAMIC float\n{value:.12f}\n\n"
        for name, value in (("LEFT", left), ("TOP", top), ("RIGHT", right), ("BOTTOM", bottom),
                            ("CANVAS_W", 0.), ("CANVAS_H", 0.))
    )
    return params + source.replace(
        "return karaSceneAt(HOOKED_tex(HOOKED_pos), HOOKED_pos, time);",
        """vec2 uv = HOOKED_pos;
    vec2 canvas = vec2(OVERLAY_CANVAS_W, OVERLAY_CANVAS_H);
    if (canvas.x > 0. && canvas.y > 0.) {
        vec2 origin = round(vec2(OVERLAY_LEFT, OVERLAY_TOP) * canvas);
        uv = (origin + floor(uv * HOOKED_size) + 0.5) / canvas;
    }
    return karaSceneAt(HOOKED_tex(HOOKED_pos), uv, time);""",
    )


def _write_hook(
    frames: HookDrawResolver, path: Path, clock: HookClock, *, resources: bool,
    max_bytes: int | None, source_fps: float | None = None, sample: float | None = None, callback_fps: float | None = None,
    overlay: bool = False,
) -> None:
    atlas, table = _Atlas(), _HookRecordTable(clock)
    table.has_materials = frames.has_materials
    w, h = frames.resolution
    cols, rows = ceil(w / _TILE), ceil(h / _TILE)
    # The header is uniform across fragments. Per-song constants in this
    # texture let preview sessions reuse a linked program across edits.
    table.values.extend([1, clock.start, clock.end, w, h, cols, 0])
    from .parallel import lower_song
    merged = lower_song(frames, clock, sample, callback_fps)
    if merged is None:
        spans = _lower_draws(frames, atlas, table, cols, rows, sample, callback_fps, [(0, len(frames.leaves))])
        groups = [(0, spans)]
        invocations = table.material_invocations.values()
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
    source = (
        _SHADER.replace("HAS_ANIMATED_COLORS", str(int(table.animated_colors)))
        .replace("HAS_GRADIENT", str(int(table.has_gradient)))
        .replace("HAS_FIXED_STROKE", str(int(table.has_fixed_stroke)))
        .replace("HAS_GROUP_CLIP", str(int(table.has_group_clip)))
        .replace("HAS_MOTION", str(int(table.has_motion)))
        .replace("HAS_COMPOSED", str(int(table.has_composed)))
        .replace("HAS_BANDS", str(int(table.has_bands)))
        .replace("HAS_BATCHES", str(int(table.has_batches)))
        .replace("MOTION_FUNCTIONS", "\n".join(table.functions))
        .replace("MATERIAL_FUNCTIONS", material_source + sweep)
        .replace("SWEEP_COLOR", "ink=paintSweep(ink,before,phase,refAt(feather+4));" if sweep else "")
        .replace("MOTION_CASES", cases)
        .replace("PAINT_CASES", "\n".join(f"case {index}: {{ {body} }} break;"
                                        for body,index in table.paints.items()))
        .replace("APPLY_PAINT", """
            int paint=refAt(p+8);
            if(paint>=0) {
                float opacity=alpha*item(p+3);
                applyPaint(paint,screen,local,coverage,time,ink,opacity,pen);
                a=coverage*clamp(opacity,0.,1.);
            }
        """ if table.paints else "")
        .replace("APPLY_MATERIALS", """
            int materialList=refAt(p+11);
            if(materialList>=0 && coverage>0.) {
                float opacity=a/coverage;
                applyMaterials(materialList,local,screen,coverage,time,kind,ink,opacity);
                a=coverage*clamp(opacity,0.,1.);
            }
""" if material_source else "")
        .replace("TILESIZE", str(_TILE))
        .replace("TEXWIDTH", str(_WIDTH))
    )
    fallback = "-1." if source_fps is None else f"item(1) + float(frame-1)/{source_fps:.12e}"
    source = source.replace("KARA_CLOCK", f"PTS >= 0. ? PTS : {fallback}")
    if resources:
        textures = (
            ("KARAMASK", atlas.data, _WIDTH),
            ("KARADATA", table.values.tobytes(), _WIDTH * 16),
        )
        with TemporaryDirectory(dir=path.parent) as tmp:
            staging = Path(tmp) / "resources"
            staging.mkdir()
            sizes = {}
            hashes = {}
            for name, raw, stride in textures:
                rows = max(1, ceil(len(raw) / stride))
                sizes[name] = [_WIDTH, rows]
                padding = bytes(rows * stride - len(raw))
                with (staging / (name + ".bin")).open("wb") as out:
                    out.write(raw)
                    out.write(padding)
                digest = hashlib.sha256(raw)
                digest.update(padding)
                hashes[name] = digest.hexdigest()
            metadata: dict[str, object] = dict(sizes)
            metadata["time"] = {"version": 1, "start": clock.start, "end": clock.end}
            metadata["hashes"] = hashes
            parameters = table.materials.parameters()
            if parameters:
                metadata["parameters"] = parameters
            shader = source.split("//!BIND KARADATA\n", 1)[1]
            from .vulkan import write_vulkan_sources

            metadata["vulkan"] = write_vulkan_sources(staging, shader, table.materials.symbols())
            if sample is not None:
                metadata["sample"] = sample
            (staging / "textures.json").write_text(
                json.dumps(metadata), encoding="ascii"
            )
            (staging / "scene.frag").write_text(shader, encoding="utf-8")
            staging.rename(path)
        return
    if overlay and not any(name.startswith("OVERLAY_") for name in table.materials.symbols()):
        source = _overlay_source(source, table.values[timeline:timeline + cols * rows], w, h)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            writer = out if max_bytes is None else _BoundedWriter(out, max_bytes)
            _texture(writer, "KARAMASK", "r8", atlas.data, _WIDTH)
            _texture(writer, "KARADATA", "rgba32f", table.values.tobytes(), _WIDTH * 16)
            writer.write((table.materials.hook_parameters() + source).encode())
            out.close()
            temp.replace(path)
        finally:
            out.close()
            temp.unlink(missing_ok=True)


_SHADER = """//!PARAM PTS
//!TYPE DYNAMIC float
//!MINIMUM -1
//!MAXIMUM 10000000
-1

//!HOOK MAIN
//!BIND HOOKED
//!BIND KARAMASK
//!BIND KARADATA
float item(int i) {
    // Record addresses are nonnegative scalar offsets in an RGBA texture.
    uint n=uint(i)>>2;
    return texelFetch(KARADATA,ivec2(n%TEXWIDTHu,n/TEXWIDTHu),0)[i&3];
}
int refAt(int i) { return int(item(i)); }
vec2 pairAt(int i) { return vec2(item(i),item(i+1)); }
vec3 rgbAt(int i) { return vec3(item(i),item(i+1),item(i+2)); }
// Both the scene directory and user curves are sorted pairs (time, value).
int preceding(int table, float t) {
    int lo=0, hi=refAt(table);
    while (lo+1<hi) {
        int mid=(lo+hi)/2;
        if(item(table+1+2*mid)<=t) lo=mid; else hi=mid;
    }
    return table+1+2*lo;
}
vec4 rectangleAt(int base,int track,float t) {
    if(track<0) return vec4(pairAt(base),pairAt(base+2));
    int k=preceding(track,t);
    int first=refAt(k+1);
    vec4 rect=vec4(pairAt(first),pairAt(first+2));
    if(k+2>=track+1+2*refAt(track) || t<=item(k)) return rect;
    int nextRect=refAt(k+3);
    return mix(rect,vec4(pairAt(nextRect),pairAt(nextRect+2)),(t-item(k))/(item(k+2)-item(k)));
}
float bandEdge(int first,int next,int column,float w) {
    return first==next ? item(first+column) : mix(item(first+column),item(next+column),w);
}
int bandIndex(int band,vec2 p,float t) {
    int track=refAt(band), k=preceding(track,t);
    int first=refAt(k+1), next=first, last=refAt(band+1);
    float w=0.;
    if(k+2<track+1+2*refAt(track) && t>item(k)) {
        next=refAt(k+3);
        w=(t-item(k))/(item(k+2)-item(k));
    }
    if(p.y<bandEdge(first,next,0,w) || p.y>=bandEdge(first,next,1,w) ||
       p.x<bandEdge(first,next,2,w) || p.x>=bandEdge(first,next,last+2,w)) return -1;
    int lo=0, hi=last;
    while(lo+1<hi) {
        int mid=(lo+hi)/2;
        if(p.x>=bandEdge(first,next,mid+2,w)) lo=mid; else hi=mid;
    }
    return lo;
}
bool insideRect(vec2 p,vec4 rect) {
    return all(greaterThanEqual(p,rect.xy)) && all(lessThan(p,rect.zw));
}
bool insideGroups(vec2 screen,int masks,float t) {
    if(masks<0) return true;
    int end=masks+1+refAt(masks);
    for(int i=masks+1;i<end;i++) {
        int mask=refAt(i);
        if(!insideRect(screen,rectangleAt(refAt(mask),refAt(mask+1),t))) return false;
    }
    return true;
}
float curveWeight(int curve,float p);
float weight(int motion, float time) {
    float p=clamp((time-item(motion))/item(motion+1),0.,1.);
    float peak=item(motion+2);
    if(peak>0.) p=clamp(min(p/peak,(1.-p)/(1.-peak)),0.,1.);
    return curveWeight(refAt(motion+3),p);
}
float curveWeight(int curve,float p) {
    if(curve==0) return p;
    if(curve==1) return p*p*(3.-2.*p);
    if(curve==2) return p*p*p*(p*(6.*p-15.)+10.);
    if(curve==3) return p*p;
    if(curve==4) return 1.-(1.-p)*(1.-p);
    if(curve==5) return p<0.5 ? 2.*p*p : 1.-2.*(1.-p)*(1.-p);
    if(curve==6) return sin(3.14159265*p);
    if(curve>=8) {
        int k=curve-8;
        float t=p*item(k+1), note=item(k);
        float d=t<=note ? 1.-t/note : min(1.,(t-note)/0.30);
        return 1.-pow(clamp(d,0.,1.),item(k+2));
    }
    int knots=-4-curve;
    int k=preceding(knots,p);
    if(k+2>=knots+1+2*refAt(knots)) return item(k+1);
    return mix(item(k+1),item(k+3),(p-item(k))/(item(k+2)-item(k)));
}
vec3 rampColor(int stops,float t) {
    int end=stops+1+4*refAt(stops);
    for(int k=stops+5;k<end;k+=4) {
        if(t<=item(k)) return mix(rgbAt(k-3),rgbAt(k+1),clamp((t-item(k-4))/(item(k)-item(k-4)),0.,1.));
    }
    return rgbAt(end-3);
}
vec3 paintColor(vec3 solid,int ramp,vec2 screen,vec2 local) {
    if(HAS_GRADIENT==0) return solid;
    int stops=refAt(ramp);
    if(stops<0) return solid;
    vec2 pos=item(ramp+1)>0.?screen:local;
    float t=item(ramp+2)>0.?pos.y:pos.x;
    return rampColor(stops,t);
}
mat2 basisOf(vec2 scale,vec2 skew,float angle) {
    float a=radians(angle), c=cos(a), s=sin(a);
    return mat2(c,s,-s,c)*mat2(scale.x,skew.y*scale.y,skew.x*scale.x,scale.y);
}
mat2 matrixAt(int i) { return mat2(pairAt(i),pairAt(i+2)); }
MOTION_FUNCTIONS
MATERIAL_FUNCTIONSvoid applyPaint(int paint,vec2 screen,vec2 local,inout float coverage,float time,inout vec3 ink,inout float alpha,float pen){
    int data=refAt(paint+1),component=refAt(paint+3);
    if(pen<0.) pen=item(paint+4);
    time-=item(paint+2);
    switch(refAt(paint)){PAINT_CASES}
}
void decomposeBasis(mat2 basis,out vec2 scale,out vec2 skew,out float angle) {
    float sx=length(basis[0]);
    if(sx==0.) {
        scale=vec2(0.,length(basis[1]));
        angle=scale.y==0. ? 0. : degrees(atan(-basis[1].x,basis[1].y));
        skew=vec2(0.);
        return;
    }
    vec2 axis=basis[0]/sx;
    scale=vec2(sx,dot(vec2(-axis.y,axis.x),basis[1]));
    skew=vec2(dot(axis,basis[1])/sx,0.);
    angle=degrees(atan(axis.y,axis.x));
}
void runMotion(int kind,int data,int rate,float p,inout vec2 pos,inout vec2 scale,inout vec2 skew,
               inout float angle,inout float alpha,inout float pen,inout vec3 fill,inout vec3 outline) {
    float q=curveWeight(rate,p);
    switch(kind) { MOTION_CASES }
}
void applyProgram(int b,float p,out mat2 basis,out vec2 position,out float alpha,out float pen,
                  out vec3 animatedFill,out vec3 animatedOutline,bool relativeAlpha) {
    int data=refAt(b+1);
    vec2 pos=pairAt(b+2), scale=pairAt(b+4), skew=pairAt(b+6);
    float angle=item(b+8);
    alpha=relativeAlpha ? 1. : item(b+9);
    pen=item(b+25);
    p=p*item(b+23)+item(b+24);
    #if HAS_ANIMATED_COLORS
    int colors=refAt(b+26);
    vec3 fill=vec3(0.), outline=vec3(0.);
    if(colors!=0) { fill=rgbAt(b+27); outline=rgbAt(b+30); }
    #else
    vec3 fill=vec3(0.), outline=vec3(0.);
    #endif
    runMotion(refAt(b),data,0,p,pos,scale,skew,angle,alpha,pen,fill,outline);
    #if HAS_ANIMATED_COLORS
    animatedFill=(colors & 1)!=0 ? fill : vec3(-1.);
    animatedOutline=(colors & 2)!=0 ? outline : vec3(-1.);
    #else
    animatedFill=vec3(-1.);
    animatedOutline=vec3(-1.);
    #endif
    mat2 outerBasis=matrixAt(b+11), localBasis=basisOf(scale,skew,angle);
    basis=outerBasis*localBasis*matrixAt(b+17);
    position=pairAt(b+15)+outerBasis*(pos+localBasis*pairAt(b+21));
    if(!relativeAlpha) alpha*=item(b+10);
}
bool isometry(mat2 basis) {
    return abs(dot(basis[0],basis[0])-1.)<1e-6
        && abs(dot(basis[1],basis[1])-1.)<1e-6 && abs(dot(basis[0],basis[1]))<1e-6;
}
float sampleMask(int geom,vec2 local) {
    vec2 uv=local-pairAt(geom), size=pairAt(geom+2);
    if(any(lessThan(uv,vec2(0))) || any(greaterThanEqual(uv,size))) return 0.;
    if(item(geom+4)<0.) return 1.;
    vec2 texel=pairAt(geom+4)+clamp(uv,vec2(0.5),size-0.5);
    return textureLod(KARAMASK,texel/vec2(textureSize(KARAMASK,0)),0.).r;
}
float gaussianEdge(float distance,float sigma) {
    float z=clamp(distance/(1.41421356*sigma),-5.,5.), z2=z*z;
    return 0.5+0.5*sign(z)*sqrt(max(0.,1.-exp(-z2*(1.27323954+0.147*z2)/(1.+0.147*z2))));
}
float blurredStroke(float distance,float pen,float sigma,bool cutout) {
    float backing=gaussianEdge(pen-distance,sigma);
    return cutout ? max(backing-gaussianEdge(-distance,sigma),0.) : backing;
}
float segmentDistanceSquared(vec2 delta,vec2 direction) {
    float t=clamp(dot(delta,direction)/max(dot(direction,direction),1e-20),0.,1.);
    vec2 residual=delta-t*direction;
    return dot(residual,residual);
}
#if HAS_COMPOSED
struct KaraPose {
    vec2 pos,scale,skew;
    float angle,alpha,pen;
    vec3 fill,outline;
};
KaraPose readPose(int data) {
    return KaraPose(pairAt(data),pairAt(data+2),pairAt(data+4),item(data+6),
                    item(data+7),item(data+8),rgbAt(data+9),rgbAt(data+12));
}
void applyComposed(int list,float time,out mat2 basis,out vec2 pos,out float alpha,out float pen,
                   out vec3 fill,out vec3 outline) {
    basis=mat2(1.);
    pos=vec2(0.);
    alpha=1.;
    pen=-1.;
    fill=vec3(-1.);
    outline=vec3(-1.);
    int count=refAt(list), colors=refAt(list+1);
    for(int i=0;i<count;i++) {
        int layer=refAt(list+2+i);
        KaraPose pose=readPose(refAt(layer));
        int calls=refAt(layer+1);
        for(int j=0;j<calls;j++) {
            int call=refAt(layer+2+j), captured=refAt(call+2), writes=refAt(call+3);
            KaraPose result=pose;
            if(captured>=0) result=readPose(captured);
            float p=time>=item(call+9) ? 1. : clamp((time-item(call+4))/item(call+5),0.,1.);
            p=p*item(call+6)+item(call+7);
            runMotion(refAt(call),refAt(call+1),refAt(call+8),p,result.pos,result.scale,result.skew,
                      result.angle,result.alpha,result.pen,result.fill,result.outline);
            if((writes&1)!=0) pose.pos=result.pos;
            if((writes&2)!=0) pose.scale=result.scale;
            if((writes&4)!=0) pose.skew=result.skew;
            if((writes&8)!=0) pose.angle=result.angle;
            if((writes&16)!=0) pose.alpha=result.alpha;
            if((writes&32)!=0) pose.pen=result.pen;
            if((writes&64)!=0) pose.fill=result.fill;
            if((writes&128)!=0) pose.outline=result.outline;
        }
        pos+=basis*pose.pos;
        basis*=basisOf(pose.scale,pose.skew,pose.angle);
        alpha*=pose.alpha;
        if(i==count-1) {
            pen=pose.pen;
            if((colors&1)!=0) fill=pose.fill;
            if((colors&2)!=0) outline=pose.outline;
        }
    }
}
#endif
float fixedCoverage(int stroke,int geom,vec2 local,mat2 basis,mat2 toLocal,int role,float faceAlpha) {
    float pen=item(stroke+2), sigma=item(stroke+3), pad=pen+1.+4.*sigma;
    float raster=sigma>0. ? sampleMask(geom,local) : 0.;
    if(role==2) local-=pairAt(stroke+5);
    int grid=refAt(stroke), cols=refAt(grid+2), rows=refAt(grid+3);
    vec2 center=(local-pairAt(grid))/16.;
    mat2 axes=transpose(toLocal);
    // Pull a screen-space pen back to a conservative local rectangle for the cell lookup.
    vec2 reach=pad*vec2(length(axes[0]),length(axes[1]))/16.;
    if(sigma>0.) reach=max(reach,vec2(pad/16.));
    vec2 lo=center-reach, hi=center+reach, last=vec2(cols-1,rows-1);
    if(any(lessThan(hi,vec2(0))) || any(greaterThanEqual(lo,last+1.))) return raster;
    ivec2 firstCell=ivec2(floor(clamp(lo,vec2(0),last)));
    ivec2 lastCell=ivec2(floor(clamp(hi,vec2(0),last)));
    float nearest=pad*pad, localNearest=pad*pad;
    for(int row=firstCell.y;row<=lastCell.y;row++) {
        for(int col=firstCell.x;col<=lastCell.x;col++) {
            int bucket=grid+refAt(grid+4+row*cols+col);
            int count=refAt(bucket);
            for(int i=0;i<count;i++) {
                int line=grid+refAt(bucket+1+i);
                vec2 delta=local-pairAt(line), direction=pairAt(line+2);
                nearest=min(nearest,segmentDistanceSquared(basis*delta,basis*direction));
                if(sigma>0.) localNearest=min(localNearest,segmentDistanceSquared(delta,direction));
            }
        }
    }
    float face=sampleMask(refAt(stroke+1),local), distance=sqrt(nearest);
    int backing=refAt(stroke+4);
    bool cutout=backing==0 || (backing==1 && role==1 && faceAlpha<1.-0.5/255.);
    if(sigma==0.) {
        float edge=clamp(0.5+pen-distance,0.,1.);
        return cutout ? max(edge-face,0.) : max(edge,face);
    }
    // Keep the convolved silhouette and correct only for the pen's change of metric.
    // The two corrections cancel for an isometry, even on corners and thin strokes.
    float side=face>=0.5 ? -1. : 1.;
    float screenStroke=blurredStroke(side*distance,pen,sigma,cutout);
    float localStroke=blurredStroke(side*sqrt(localNearest),pen,sigma,cutout);
    return clamp(raster+screenStroke-localStroke,0.,1.);
}
vec4 karaSceneAt(vec4 bg, vec2 uv, float time) {
    if(time<item(1) || time>=item(2)) return bg;
    vec2 screen=uv*pairAt(3);
    ivec2 tile=ivec2(screen)/TILESIZE;
    int track=refAt(refAt(6)+tile.y*refAt(5)+tile.x);
    if(track<0) return bg;
    int list=refAt(preceding(track,time)+1);
    if(list<0) return bg;
    int count=refAt(list);
    for(int j=0;j<count;j++) {
        int cmd=refAt(list+1+j);
        #if HAS_BATCHES
        int tag=refAt(cmd);
        bool single=tag>=0;
        int state=single ? cmd+3 : -4-tag;
        int mode=single ? 0 : refAt(state+7);
        #else
        const bool single=true;
        int state=cmd+3;
        const int mode=0;
        #endif
        int m=refAt(state);
        if(HAS_GROUP_CLIP==1 && !insideGroups(screen,refAt(state+5),time)) continue;
        mat2 basis=mat2(pairAt(m),pairAt(m+2));
        vec2 pos=pairAt(m+4);
        float alpha=item(state+2), pen=-1., reveal=0.;
        vec3 animatedFill=vec3(-1.), animatedOutline=vec3(-1.);
        int clip=refAt(state+1);
        int colorBand=HAS_BANDS==1 && clip==-6 ? refAt((single ? cmd : refAt(cmd+3))+2) : -1;
        bool relativeAlpha=colorBand>=0 && refAt(colorBand+2)>0;
        int motion=HAS_MOTION==1 ? refAt(state+3) : -1;
        if(motion>=0) {
            #if HAS_COMPOSED
            if(refAt(motion+3)==-3) {
                applyComposed(refAt(motion+4),time,basis,pos,alpha,pen,animatedFill,animatedOutline);
            } else
            #endif
            if(refAt(motion+3)==-1) {
                float phase=clamp((time-item(motion))/item(motion+1),0.,1.);
                applyProgram(refAt(motion+4),phase,basis,pos,alpha,pen,animatedFill,animatedOutline,relativeAlpha);
            } else {
                float w=weight(motion,time);
                int end=refAt(motion+4);
                basis=mat2(mix(basis[0],pairAt(end),w),mix(basis[1],pairAt(end+2),w));
                pos=mix(pos,pairAt(end+4),w);
                reveal=item(motion+5)>0. ? clamp(4.*(time-item(motion))/item(motion+1),0.,1.) : w;
                alpha=mix(alpha,item(end+6),reveal);
            }
        }
        bool alternate=mode!=0 && !relativeAlpha && (mode>0)!=(alpha*item(state+8)>=1.-0.5/255.);
        if((clip!=-6 && alpha<=0.) || determinant(basis)==0.) continue;
        mat2 toLocal=inverse(basis);
        vec2 local=toLocal*(screen-pos);
        float edgeDistance=0.;
        bool waiting=false;
        // Roundoff in the inverse transform can put a pixel on either side of
        // an exact clip edge. Use the same tie break for wipes, bands and rectangles.
        vec2 clipLocal=local+vec2(0.00001);
        if(clip!=-1) {
            int projection=refAt(state+6);
            if(projection>=0) clipLocal.x+=item(projection)*(local.y-item(projection+1));
        }
        int bandSlot=-1;
        if(colorBand>=0) {
            bandSlot=bandIndex(colorBand,clipLocal,time);
            if(bandSlot<0) continue;
            int band=colorBand+3+3*bandSlot;
            if(relativeAlpha) {
                alpha=item(band+1)*alpha*item(band+2);
                alternate=mode!=0 && (mode>0)!=(alpha*item(refAt(band)+10)>=1.-0.5/255.);
            } else if(motion<0 || refAt(motion+3)!=-1) {
                alpha=mix(item(band+1),item(band+2),reveal);
            }
            if(alpha<=0.) continue;
        } else if(clip < -1) {
            if(any(lessThan(clipLocal,vec2(-65536.))) || any(greaterThanEqual(clipLocal,vec2(65536.)))) continue;
            int side=-2-clip, sweep=refAt(state+4), k=preceding(sweep,time);
            float edge=item(k+1);
            if(k+2<sweep+1+2*refAt(sweep) && time>item(k))
                edge=mix(edge,item(k+3),(time-item(k))/(item(k+2)-item(k)));
            float coord=(side%2==0)?clipLocal.x:clipLocal.y;
            waiting=side<2 ? coord<edge : coord>=edge;
            edgeDistance=side<2 ? coord-edge : edge-coord;
        } else if(clip>=0) {
            vec2 pos=item(clip+4)>0.?clipLocal:screen;
            vec4 rect=rectangleAt(clip,refAt(state+4),time);
            edgeDistance=min(pos.x-rect.x,rect.z-pos.x);
            if(!insideRect(pos,rect)) continue;
        }
        int first=single ? -1 : cmd+3, stop=single ? 0 : first+refAt(cmd+1);
        if(alternate) {
            first=stop;
            stop+=refAt(cmd+2);
        }
        #if HAS_BATCHES
        for(int i=first;i<stop;i++) {
            int plane=i<0 ? cmd : refAt(i), g=refAt(plane), p=refAt(plane+1);
        #else
            int plane=cmd, g=refAt(plane), p=refAt(plane+1);
        #endif
            if(bandSlot>=0) p=refAt(refAt(plane+2)+3+3*bandSlot);
            int fixedStroke=refAt(g+6);
            bool useFixed=HAS_FIXED_STROKE==1 && fixedStroke>=0 && !isometry(basis);
            vec2 uv=local-pairAt(g), size=pairAt(g+2);
            if(!useFixed && (any(lessThan(uv,vec2(0))) || any(greaterThanEqual(uv,size)))) continue;
            int kind=refAt(p+9);
            float coverage=useFixed
                ? fixedCoverage(fixedStroke,g,local,basis,toLocal,kind,alpha*item(p+10))
                : sampleMask(g,local);
            float a=coverage*item(p+3)*alpha;
            int feather=refAt(p+7);
            vec3 ink;
            if(kind==3 && refAt(p+4)>=0) {
                int shading=refAt(p+4);
                vec2 depthUV=pairAt(shading)+clamp(uv,vec2(0.5),size-0.5);
                float moment=textureLod(KARAMASK,depthUV/vec2(textureSize(KARAMASK,0)),0.).r;
                ink=mix(rgbAt(p),rgbAt(shading+2),clamp(moment/max(coverage,0.00001),0.,1.));
            } else if(waiting && feather>=0) {
                ink=paintColor(rgbAt(feather),feather+5,screen,local);
            } else {
                vec3 animatedInk=kind==0 ? animatedFill : kind==1 ? animatedOutline : vec3(-1.);
                ink=paintColor(animatedInk.r>=0. ? animatedInk : rgbAt(p),p+4,screen,local);
                if(feather>=0 && edgeDistance<item(feather+3)) {
                    float phase=edgeDistance/item(feather+3);
                    vec3 before=paintColor(rgbAt(feather),feather+5,screen,local);
                    SWEEP_COLOR
                }
            }
            APPLY_PAINT
APPLY_MATERIALS            bg.rgb=mix(bg.rgb,ink,a);
            bg.a=a+bg.a*(1.-a);
        #if HAS_BATCHES
        }
        #endif
    }
    return bg;
}
vec4 hook() {
    float time = KARA_CLOCK;
    return karaSceneAt(HOOKED_tex(HOOKED_pos), HOOKED_pos, time);
}
"""
