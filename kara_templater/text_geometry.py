"""Native shaped text to source-preserving cubic paths, including fallback faces."""

from dataclasses import dataclass

from . import _core, _metrics
from .characters import FontFace
from .geometry import Box, VectorPath
from .path_geometry import GeometryError
from .scene import PathObject, TextObject


@dataclass(frozen=True)
class TextOutline:
    """Measured text geometry with layout bounds and actual font faces.

    path can be None for whitespace or empty ink; layout advance remains meaningful.
    """

    path: VectorPath | None
    layout_bounds: Box
    fonts: tuple[FontFace, ...]


@dataclass(frozen=True, kw_only=True)
class _VectorGuideText(TextObject):
    """Timed glyph kept as a lyric target until Scene lowers its drawing."""

    outline: TextOutline


def _glyph_outline(node: TextObject, limit: int) -> tuple[Box, list[tuple[str, str, float]], bytes]:
    # Protect literal backslashes at the ASS metrics boundary.
    return _metrics.scene_outline(
        node.font, node.font_size, node.bold, node.italic, node.spacing, node.encoding,
        node.text.replace("\\", "\\\u2060"), node.alignment, limit,
    )


def outline_text(node: TextObject, *, max_points: int = 4096) -> TextOutline:
    """Shape at the source font's nominal scale; object transforms stay independent."""
    if type(max_points) is not int or max_points < 1:
        raise ValueError("outline point budget must be a positive integer")
    if isinstance(node, _VectorGuideText):
        if node.outline.path is not None and node.outline.path.point_count > max_points:
            raise GeometryError("guide outline point budget exceeded")
        return node.outline
    bounds, faces, path = _glyph_outline(node, max_points)
    return TextOutline(_core.decoded_path(path), bounds, tuple(dict.fromkeys(FontFace(*f) for f in faces)))


def text_to_path(
    node: TextObject, *, id: str | None = None, path: VectorPath | None = None, max_points: int = 4096
) -> PathObject:
    """Use the shaped outline or a supplied path in the text object's local coordinates.

    Preserve visibility, animation and clip clocks, fill mode, and source identity.
    max_points limits native glyph extraction when path is omitted.
    """
    if path is None:
        path = outline_text(node, max_points=max_points).path
    if path is None:
        raise GeometryError(
            "text has no visible outline; preserve its layout space instead"
        )
    return PathObject(
        id=node.id if id is None else id,
        lifetime=node.lifetime,
        clock_start=node.clock_start,
        path=path,
        filled=node.filled,
        extrusion=node.extrusion,
        scale_border=node.scale_border,
        state=node.state,
        animations=node.animations,
        layer=node.layer,
        origin=node.origin,
        clip=node.clip,
        material=node.material,
        shader_paint=node.shader_paint,
        material_effects=node.material_effects,
        reference=node.reference,
    )
