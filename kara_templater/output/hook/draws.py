"""Resolve the shared Scene into owner-specific GPU draws, without ASS banding.

This first adapter supports ordinary text/static paths, affine state, normal
rectangle clips and LinearGradient. Unsupported composition fails explicitly.
It does not serialize author callbacks or invent a second animation evaluator.
"""

from __future__ import annotations

from array import array
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from math import log, sqrt
from typing import TYPE_CHECKING

from ... import _metrics
from ..._contour_stroke import ContourStroke, contour_grid
from ..._core import LifetimeIndex, decoded_path
from ..._native_types import RasterImage
from ..._path_raster import STROKE_FACE, cutout_border, path_coverage
from ..._scene_branches import Branch, paint_order
from ..._scene_tree import SceneLeaf, branch_leaves
from ...composition import Color
from ...geometry import Affine2D, Vec2, VectorPath, finite
from ...lyrics.materials import _solid_glow
from ...paint_fields import LinearGradient, MaterialClip, ShaderPaint
from ...scene import (
    ObjectGroup,
    PathObject,
    RectangleClip,
    RectangleKeyframes,
    Scene,
    SceneCompileError,
    TextObject,
)
from ...scene_animation import VisualState, local_seconds
from ...text_geometry import _glyph_outline
from .leaf_table import PaintBranch, RowPasses, geometry_issue, side
from .leaf_table import _ExtrusionSide as _ExtrusionSide
from .planned import is_planned_eligible

if TYPE_CHECKING:
    from ...lyric_line import LyricLine
    from ...lyrics._planned_rows import _PlannedRow
    from .composed_motion import AuthoredMotion


@dataclass(frozen=True)
class GpuClip:
    bounds: tuple[float, float, float, float]
    local: bool = False

    def __post_init__(self) -> None:
        finite(*self.bounds)
        left, top, right, bottom = self.bounds
        if left > right or top > bottom:
            raise ValueError("GPU clip bounds cannot be inverted")


def _clip_at(rectangle: RectangleClip, time: float) -> GpuClip | None:
    bounds = (rectangle.left, rectangle.top, rectangle.right, rectangle.bottom)
    if rectangle.deform is not None:
        sampled = rectangle.deform.sample(time)
        if sampled is None:
            return None
        bounds = sampled
    return GpuClip(bounds, local=rectangle.space == "local")


@dataclass(frozen=True)
class DrawCommand:
    object_id: str
    mask_planes: tuple[RasterImage, ...]
    transform: Affine2D
    opacity: float
    gradient: LinearGradient | None
    clip: GpuClip | None
    shader_paint: ShaderPaint | None = None
    time_origin: float = 0
    border: float = 0
    side_shading: tuple[bytes, Color] | None = None
    inherited_clips: tuple[GpuClip, ...] = ()
    fixed_stroke: FixedStroke | None = None
    face_opacity: float = 1
    material_effects: tuple[MaterialClip, ...] = ()
    time_end: float = 0
    solid_backing: bool = False


@dataclass(frozen=True)
class FixedStroke:
    grid: tuple[float, ...]
    face: RasterImage
    sigma: float
    filled: bool
    shadow: Vec2
    solid_backing: bool = False


def _isometry(transform: Affine2D) -> bool:
    a, b, c, d = transform.a, transform.b, transform.c, transform.d
    return max(abs(a * a + b * b - 1), abs(c * c + d * d - 1), abs(a * c + b * d)) < 1e-9


@dataclass
class _GlyphOutline:
    data: bytes

    @cached_property
    def path(self) -> VectorPath | None:
        return decoded_path(self.data)


_DEFAULT_GLYPH_OUTLINE = _glyph_outline
_SHARED_OUTLINES: OrderedDict[tuple[object, ...], _GlyphOutline] = OrderedDict()
_SHARED_OUTLINE_BYTES = 0
_SHARED_OUTLINE_LIMIT = 8 * 1024 * 1024
_SHARED_OUTLINE_GEN = -1


def _cached_text_outline(node: TextObject) -> _GlyphOutline:
    global _SHARED_OUTLINE_BYTES, _SHARED_OUTLINE_GEN
    gen = _metrics._font_generation
    if gen != _SHARED_OUTLINE_GEN:
        _SHARED_OUTLINES.clear()
        _SHARED_OUTLINE_BYTES = 0
        _SHARED_OUTLINE_GEN = gen
    key = _text_key(node)
    cached = _SHARED_OUTLINES.get(key)
    if cached is not None:
        _SHARED_OUTLINES.move_to_end(key)
        return cached
    outline = _GlyphOutline(_glyph_outline(node, 200_000)[2])
    size = len(outline.data)
    if 0 < size <= _SHARED_OUTLINE_LIMIT:
        while _SHARED_OUTLINE_BYTES + size > _SHARED_OUTLINE_LIMIT:
            _, removed = _SHARED_OUTLINES.popitem(last=False)
            _SHARED_OUTLINE_BYTES -= len(removed.data)
        _SHARED_OUTLINES[key] = outline
        _SHARED_OUTLINE_BYTES += size
    return outline


def _text_key(node: TextObject) -> tuple[object, ...]:
    return (node.text, node.font, node.font_size, node.bold, node.italic,
            node.spacing, node.alignment, node.encoding)


def _shape_key(leaf: SceneLeaf, state: VisualState) -> tuple[object, ...]:
    node = leaf.node
    shape = _text_key(node) if isinstance(node, TextObject) else (node.path,)
    if isinstance(leaf, _ExtrusionSide):
        assert node.extrusion is not None
        return ("extrusion", *shape, node.filled, state.border, state.blur, node.extrusion.offset,
                node.extrusion.back_color is not None)
    if isinstance(node.shader_paint, ContourStroke):
        return ("stroke", node.shader_paint.bounds)
    if _solid_glow(node.material_effects):
        return ("solid glow", *shape, state.border, state.blur)
    return (*shape, node.filled, state.border, state.blur, state.shadow, cutout_border(state, node.filled))


type _CachedCoverage = tuple[tuple[RasterImage, ...], tuple[float, ...] | None]


def _coverage(
    leaf: SceneLeaf, state: VisualState, pixel_budget: int, screen_space_stroke: bool, path: VectorPath | None,
) -> _CachedCoverage:
    node = leaf.node
    if isinstance(node.shader_paint, ContourStroke):
        # Coverage is evaluated from geometry by the fragment shader.
        return ((*node.shader_paint.bounds, 1, 0, b""),), None
    if path is None:
        return (), None
    if screen_space_stroke and any(not contour.closed for contour in path.contours):
        # ASS and the raster mask close drawing contours before stroking.
        path = VectorPath(tuple(replace(contour, closed=True) for contour in path.contours))
    offset = node.extrusion.offset if isinstance(leaf, _ExtrusionSide) and node.extrusion else None
    images = path_coverage(
        path, state, node.filled, pixel_budget, node.id, sweep=offset,
        shaded=bool(node.extrusion and node.extrusion.back_color is not None),
        keep_face=screen_space_stroke,
        solid_backing=_solid_glow(node.material_effects),
    )
    return images, contour_grid(path, 1)[1] if screen_space_stroke else None


@dataclass(frozen=True)
class SampledLeaf:
    leaf: SceneLeaf
    state: VisualState
    clip: GpuClip | None
    inherited: tuple[GpuClip, ...]


class HookDrawResolver:
    """Seekable draws using SceneEvaluator and bounded, reusable native coverage."""

    def __init__(self, scene: Scene, *, cache_bytes: int = 64 * 1024 * 1024, live: bool = False) -> None:
        if type(cache_bytes) is not int or cache_bytes < 1:
            raise ValueError("GPU scene cache budget must be a positive integer")
        self._live = live
        self._evaluator = scene.evaluator()
        self._root_indices: dict[int, int] = {id(obj): i for i, obj in enumerate(scene.objects)}
        # Hook export traverses simultaneous leaves from the same group.
        # Reuse their world poses within this immutable snapshot only.
        self._states: dict[tuple[str, float], VisualState] = {}
        self._motion_decls: dict[int, AuthoredMotion] = {}
        if live or any(b.wide_layers for b in self._evaluator._branches):
            self._evaluator._materialize_all_planned()
        elif self._evaluator._planned_indices:
            ineligible = {
                idx for idx in self._evaluator._planned_indices
                if (pr := self._evaluator._branches[idx].planned_row) is not None
                and not is_planned_eligible(pr, self._motion_decls)
            }
            if ineligible:
                self._evaluator._materialize_planned(ineligible)
        self._planned_rows: tuple[tuple[int, LyricLine, _PlannedRow], ...] = ()
        self._build_leaves()
        self._cache: OrderedDict[tuple[object, ...], _CachedCoverage] = (
            OrderedDict()
        )
        self._paint_leaf: SceneLeaf | None = None
        self._paint_variants: dict[tuple[object, ...], DrawCommand] = {}
        self._bytes = 0
        self._outlines: OrderedDict[tuple[object, ...], _GlyphOutline] = OrderedDict()
        self._outline_bytes = 0
        self._limit = cache_bytes
        self.resolution = (scene.document.meta.res_x, scene.document.meta.res_y)

    def _build_leaves(self) -> None:
        live = self._live
        all_branches = self._evaluator._branches
        planned_rows: list[tuple[int, LyricLine, _PlannedRow]] = []
        branches: list[Branch] = []
        end = 0.0
        has_materials = False
        for branch in all_branches:
            if branch.planned_row is not None:
                assert branch.root is not None
                root = branch.root
                planned_rows.append((self._root_indices[id(root)], root, branch.planned_row))
                end = max(end, root.lifetime.end)
                effect = branch.planned_row.paint.effect
                has_materials |= (
                    "scanline" in effect.highlight
                    or (
                        branch.planned_row.paint.highlighter.blend_glow
                        and (effect.glow is not None or effect.base_glow is not None)
                    )
                )
            else:
                branches.append(branch)
        self._planned_rows = tuple(planned_rows)
        blocks: list[PaintBranch] = []
        deferred = any(b.paint is not None for b in branches)
        if deferred:
            eager_leaves: list[SceneLeaf] = []
            events = []
            for branch in branches:
                if branch.paint is not None:
                    has_materials |= branch.paint.materials
                    end = max(end, branch.paint.end)
                    blocks.append(branch)
                else:
                    visible, dialogues, _ = branch_leaves((branch,), self._evaluator)
                    events.extend(dialogues)
                    blocks.append(visible)
                    eager_leaves.extend(visible)
            leaves, native = tuple(eager_leaves), tuple(events)
        else:
            leaves, native, _ = branch_leaves(branches, self._evaluator)
        if native:
            event = native[0]
            raise SceneCompileError(
                f"hook cannot compile native events at {event.event.start_time / 1000:g}s",
                object_id=event.id, origin=event.origin,
            )
        group_clips: dict[str, tuple[tuple[ObjectGroup, RectangleClip], ...]] = {}
        for leaf in leaves:
            node = leaf.node
            reason = geometry_issue(node, live)
            if reason:
                raise SceneCompileError(
                    f"hook cannot compile {reason} at {leaf.start:g}s",
                    object_id=node.id, origin=node.origin,
                )
            inherited: list[tuple[ObjectGroup, RectangleClip]] = []
            for parent in leaf.parents:
                clip = parent.clip
                if clip is None:
                    continue
                if (
                    not isinstance(clip, RectangleClip)
                    or clip.inverse
                    or clip.space != "screen"
                    or (
                        not live and clip.deform is not None
                        and not isinstance(clip.deform, RectangleKeyframes)
                    )
                ):
                    raise SceneCompileError(
                        "hook requires a normal screen rectangle with optional "
                        f"keyframes for inherited clips at {leaf.start:g}s",
                        object_id=parent.id,
                        origin=parent.origin,
                    )
                inherited.append((parent, clip))
            if inherited:
                group_clips[node.id] = tuple(inherited)
        self.group_clips = group_clips
        order = paint_order(branches, local=deferred) if branches else array("I")
        self.leaves: Sequence[SceneLeaf] = (
            RowPasses(blocks, order, self._evaluator) if deferred else
            tuple(side(leaves[i >> 1]) if i & 1 else leaves[i >> 1] for i in order)
        )
        self.has_materials = has_materials or any(leaf.node.material_effects for leaf in leaves)
        self.end = max(end, max((leaf.end for leaf in leaves), default=0.0))
        vars(self).pop("_lifetime_index", None)

    def _ensure_materialized(self) -> None:
        if self._planned_rows:
            self._evaluator._materialize_all_planned()
            self._build_leaves()

    @property
    def cached_bytes(self) -> int:
        return self._bytes

    @cached_property
    def _lifetime_index(self) -> LifetimeIndex:
        if isinstance(self.leaves, RowPasses):
            return LifetimeIndex(self.leaves.windows())
        return LifetimeIndex((leaf.start, leaf.end) for leaf in self.leaves)

    def active_orders(self, time: float) -> list[int]:
        self._ensure_materialized()
        return self._lifetime_index.query(time)

    def window_orders(self, start: float, end: float) -> range | list[int]:
        if start == 0 and self.end <= end:
            return range(len(self.leaves))
        return self._lifetime_index.query(start, end)

    def at(self, time: float) -> tuple[DrawCommand, ...]:
        finite(time)
        result = []
        for order in self.active_orders(time):
            draw = self.draw_at(self.leaves[order], time)
            if draw is not None:
                result.append(draw)
        return tuple(result)

    def draw_at(self, leaf: SceneLeaf, time: float) -> DrawCommand | None:
        sampled = self.sample_leaf(leaf, time)
        if sampled is None:
            return None
        return self.draw_sample(sampled)

    def draw_sample(self, sampled: SampledLeaf) -> DrawCommand:
        draw = self.draw_state(sampled.leaf, sampled.state, sampled.clip)
        return replace(draw, inherited_clips=sampled.inherited) if sampled.inherited else draw

    def sample_leaf(self, leaf: SceneLeaf, time: float) -> SampledLeaf | None:
        if len(self._states) >= 4096:
            self._states.clear()
        state = self._evaluator._at(leaf.node.id, time, self._states)
        if state.opacity == 0 or state.singular:
            return None
        node = leaf.node
        clip = None
        if isinstance(node.clip, RectangleClip):
            clip = _clip_at(node.clip, local_seconds(time, node.time_origin))
            if clip is None:
                return None
        inherited = []
        for owner, rectangle in self.group_clips.get(node.id, ()):
            screen_clip = _clip_at(rectangle, local_seconds(time, owner.time_origin))
            if screen_clip is None:
                return None
            inherited.append(screen_clip)
        if isinstance(node, PathObject) and node.deform is not None:
            path = node.path_at(time)
            if path is None:
                return None
            leaf = replace(leaf, node=replace(node, path=path, deform=None))
        return SampledLeaf(leaf, state, clip, tuple(inherited))

    def _coverage_path(self, node: TextObject | PathObject) -> VectorPath | None:
        if isinstance(node.shader_paint, ContourStroke):
            return None
        if isinstance(node, PathObject):
            return node.path
        return self._text_outline(node).path

    def _text_outline(self, node: TextObject) -> _GlyphOutline:
        if _glyph_outline is _DEFAULT_GLYPH_OUTLINE:
            return _cached_text_outline(node)
        key = _text_key(node)
        cached = self._outlines.get(key)
        if cached is not None:
            self._outlines.move_to_end(key)
            return cached
        outline = _GlyphOutline(_glyph_outline(node, 200_000)[2])
        budget = min(512 * 1024, self._limit // 16)
        if 0 < (size := len(outline.data)) <= budget:
            while self._outline_bytes + size > budget:
                _, removed = self._outlines.popitem(last=False)
                self._outline_bytes -= len(removed.data)
            self._outlines[key] = outline
            self._outline_bytes += size
        return outline

    def draw_state(
        self, leaf: SceneLeaf, state: VisualState, clip: GpuClip | None, *,
        varying_basis: bool = False,
    ) -> DrawCommand:
        node = leaf.node
        solid_backing = _solid_glow(node.material_effects)
        screen_space_stroke = (
            state.border > 0
            and not node.scale_border
            and not isinstance(leaf, _ExtrusionSide)
            and not isinstance(node.shader_paint, ContourStroke)
            and (varying_basis or not _isometry(state.transform))
        )
        # Each interval of one leaf reuses its paint until a color, pen or
        # cutout changes. Position and motion opacity stay on the draw command.
        if leaf is not self._paint_leaf or len(self._paint_variants) >= 8:
            self._paint_leaf = leaf
            self._paint_variants.clear()
        paint = (state.fill, state.outline, state.border, state.blur, state.shadow,
                 state.face_opacity, state.shadow_opacity, cutout_border(state, node.filled), screen_space_stroke)
        previous = self._paint_variants.get(paint)
        if previous is not None:
            return DrawCommand(
                node.id, previous.mask_planes, state.transform, state.opacity, node.material, clip,
                node.shader_paint, node.time_origin, state.border, previous.side_shading,
                fixed_stroke=previous.fixed_stroke, face_opacity=state.face_opacity,
                material_effects=node.material_effects, time_end=node.lifetime.end, solid_backing=solid_backing,
            )
        key = (*_shape_key(leaf, state), screen_space_stroke)
        cached = self._cache.get(key)
        if cached is None:
            cached = _coverage(leaf, state, self._limit, screen_space_stroke, self._coverage_path(node))
            images, grid = cached
            size = sum(len(image[6]) for image in images) + (8 * len(grid) if grid else 0)
            if size > self._limit:
                raise SceneCompileError(
                    "GPU glyph coverage exceeds cache budget", object_id=node.id
                )
            while self._bytes + size > self._limit:
                _, (old, old_grid) = self._cache.popitem(last=False)
                self._bytes -= sum(len(image[6]) for image in old) + (8 * len(old_grid) if old_grid else 0)
            self._cache[key] = cached
            self._bytes += size
        self._cache.move_to_end(key)
        images, grid = cached
        tinted = []
        shading = None
        stroke = None
        for x, y, w, h, kind, color, data in images:
            if kind == STROKE_FACE:
                assert grid is not None
                stroke = FixedStroke(
                    grid, (x, y, w, h, kind, color, data), state.blur * 2 / sqrt(log(256)),
                    node.filled,
                    Vec2(round(state.shadow.x), round(state.shadow.y)),
                    solid_backing,
                )
                continue
            if kind == 4:
                assert node.extrusion is not None and node.extrusion.back_color is not None
                shading = (data, node.extrusion.back_color)
                continue
            if kind == 2:
                if not state.shadow_opacity:
                    continue
                color = round((1 - state.shadow_opacity) * 255)
            elif kind in (0, 1):
                color = round((1 - state.face_opacity) * 255)
            rgb = (
                state.fill
                if kind == 0
                else state.outline
                if kind == 1
                else node.extrusion.color if kind == 3 and node.extrusion is not None
                else Color(0, 0, 0)
            )
            color = rgb.red << 24 | rgb.green << 16 | rgb.blue << 8 | (color & 255)
            tinted.append((x, y, w, h, kind, color, data))
        material = node.material
        result = self._paint_variants[paint] = DrawCommand(
            node.id, tuple(tinted), state.transform, state.opacity, material, clip,
            node.shader_paint, node.time_origin, state.border, shading, fixed_stroke=stroke,
            face_opacity=state.face_opacity, material_effects=node.material_effects,
            time_end=node.lifetime.end, solid_backing=solid_backing,
        )
        return result
