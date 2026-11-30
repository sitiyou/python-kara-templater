"""Lower disjoint color strips to one GPU paint lookup per coverage plane."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace

from ..._core import clip_windows, merge_color_strips
from ..._karaoke_motion import _LyricShaderMotion
from ..._native_types import RasterImage
from ..._scene_tree import SceneLeaf
from ...scene import RectangleKeyframes, _ColorStripClip
from .clock import HookClock
from .leaf_table import band_key as band_key
from .motion import DrawSpan


@dataclass(frozen=True)
class ColorBand:
    # Each row contains top, bottom and the ordered x boundaries.
    keys: tuple[tuple[float, tuple[float, ...]], ...]
    orders: tuple[int, ...]


def match_band(leaves: Sequence[SceneLeaf], orders: tuple[int, ...]) -> ColorBand | None:
    """Check that all animated clips partition the same band in local space."""
    if len(orders) < 2:
        return None
    first = leaves[orders[0]]
    clip = first.node.clip
    assert isinstance(clip, _ColorStripClip)
    tracks = []
    for order in orders:
        leaf = leaves[order]
        other = leaf.node.clip
        assert isinstance(other, _ColorStripClip)
        if (not isinstance(other.deform, RectangleKeyframes) or other.space != "local"
                or leaf.parents != first.parents or leaf.start != first.start or leaf.end != first.end
                or leaf.node.time_origin != first.node.time_origin
                or (other.slope, other.pivot_y) != (clip.slope, clip.pivot_y)):
            return None
        tracks.append(other.deform._packed_keys)
    result = merge_color_strips(tracks)
    if result is None:
        return None
    order_indices, rows = result
    return ColorBand(rows, tuple(orders[i] for i in order_indices))


def visible_windows(
    keys: RectangleKeyframes, origin: float, clock: HookClock,
) -> Iterator[tuple[float, float]]:
    """Conservatively retain time ranges where a shader rectangle can have area."""
    return clip_windows(keys._packed_keys, origin, clock.start, clock.end)


def _same_masks(a: tuple[RasterImage, ...] | None, b: tuple[RasterImage, ...] | None) -> bool:
    if a is None or b is None:
        return a is b
    return len(a) == len(b) and all(
        i[:5] == j[:5] and i[6] == j[6] for i, j in zip(a, b, strict=True)
    )


def same_band_span(first: DrawSpan, other: DrawSpan) -> bool:
    """Prove common geometry and motion; RGB and layer opacity may differ."""
    if first.composed or other.composed:
        return False
    a, b = first.draw, other.draw
    if (first.first != other.first or first.stop != other.stop
            or a.shader_paint is not None or b.shader_paint is not None
            or a.material_effects or b.material_effects
            or a.side_shading is not None or b.side_shading is not None
            or a.fixed_stroke != b.fixed_stroke or a.transform != b.transform
            or not _same_masks(a.mask_planes, b.mask_planes)
            or not _same_masks(first.alternate_masks, other.alternate_masks)):
        return False
    shader, other_shader = first.shader, other.shader
    if shader is not None and other_shader is not None and isinstance(shader.program, _LyricShaderMotion):
        base = replace(shader.base, opacity=other_shader.base.opacity,
                       fill=other_shader.base.fill, outline=other_shader.base.outline)
        if replace(shader, base=base) != other_shader:
            return False
        if first.alternate_masks is not None:
            return (round((1 - a.opacity * a.face_opacity) * 255) == 0) == (
                round((1 - b.opacity * b.face_opacity) * 255) == 0
            )
        return True
    if shader != other_shader:
        return False
    if (shader is not None or first.alternate_masks is not None) and (
        a.opacity != b.opacity or a.face_opacity != b.face_opacity
    ):
        return False
    x, y = first.motion, other.motion
    if x is None or y is None:
        return x is y
    if first.alternate_masks is not None and x.end_state.opacity != y.end_state.opacity:
        return False
    end = replace(
        x.end_state, opacity=y.end_state.opacity, fill=y.end_state.fill, outline=y.end_state.outline,
    )
    return replace(x, end_state=end) == y
