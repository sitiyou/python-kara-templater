"""Font registration, text extents and positioned glyph outlines for authoring."""

import json
from collections.abc import Iterable
from functools import lru_cache
from math import ceil, floor, inf, isfinite
from pathlib import Path
from struct import Struct
from typing import TypedDict, cast

from . import _core, _text_native
from ._native_types import GlyphInk, Outline
from .geometry import Box
from .path_geometry import GeometryError

_METRICS = Struct("=4d")
_font_generation = 0


def add_font(name: str, data: bytes, /) -> str:
    global _font_generation
    family = _text_native.add_font(name, data)
    _primary.cache_clear()
    _font_generation += 1
    return family


@lru_cache(maxsize=32)
def _face(source: str | bytes, index: int, family: str, style: str) -> _core.FontFace | None:
    try:
        data = source if isinstance(source, bytes) else Path(source).read_bytes()
        return _core.FontFace(data, index, family, style)
    except (OSError, ValueError):
        # FreeType also supports non-OpenType files and named variation instances.
        return None


@lru_cache(maxsize=128)
def _primary(family: str, bold: bool, italic: bool, codepoint: int = 0) -> _core.FontFace | None:
    return _face(*_text_native.primary_face(family, bold, italic, codepoint))


def _shape_run(font: str, bold: bool, italic: bool, text: str, options: tuple[float, ...],
               palt: bool, *, glyphs: bool = False, clusters: bool = False) -> tuple[bytes, tuple[_core.FontFace, ...]]:
    primary = _primary(font, bold, italic)
    if primary is None:
        return b"", ()
    data = primary.run(text, options, palt, glyphs=glyphs, clusters=clusters)
    if data:
        return data, (primary,)
    selected = _text_native.fallback_selectors(font, bold, italic, primary.missing(text))
    fallback_ids = tuple(dict.fromkeys(cp for cp in selected.values() if cp))
    faces: list[_core.FontFace] = []
    index = {cp: i for i, cp in enumerate(fallback_ids, 1)}
    index[0] = 0
    for cp in fallback_ids:
        face = _primary(font, bold, italic, cp)
        if face is None:
            return b"", ()
        faces.append(face)
    pairs = tuple(n for cp, choice in selected.items() for n in (cp, index[choice]))
    return primary.run(text, options, palt, glyphs=glyphs, clusters=clusters, fallbacks=tuple(faces),
                       selectors=pairs, resolved=True), (primary, *faces)


type ClusterPlacement = tuple[int, int, int, int, float, float, float, float, float, float, float]


class _ClusterRun(TypedDict):
    metrics: tuple[float, float, float, float]
    glyphs: list[tuple[int, int, float, float]]
    clusters: list[ClusterPlacement]


_GLYPH = Struct("=IIdd")
_INK = Struct("=II7d")
_OUTLINE = Struct("=II3dII")
_POINT = Struct("=dd")


def cluster_layout(font: str, bold: bool, italic: bool, text: str, options: tuple[float, ...], palt: bool) -> tuple[
    float, float, list[ClusterPlacement], list[GlyphInk],
] | None:
    data, faces = _shape_run(font, bold, italic, text, options, palt, clusters=True)
    if not data:
        return None
    plan = cast(_ClusterRun, json.loads(data))
    glyphs = b"".join(_GLYPH.pack(*g) for g in plan["glyphs"])
    try:
        packet = _core.font_outlines(faces, glyphs, options, bold, italic, bounds=True)
    except ValueError:
        return None
    inks: list[GlyphInk] = [
        ((l, t, r, b) if isfinite(l) else None, faces[face].family, faces[face].style, em)
        for face, _, _, _, em, l, t, r, b in _INK.iter_unpack(packet)
    ]
    return plan["metrics"][0], plan["metrics"][3], plan["clusters"], inks


def text_extents(
    font: str, size: float, bold: int, italic: int, scale_x: float, scale_y: float, spacing: float,
    encoding: int, text: str, placement_x: float = 0, palt: bool = False, outline: float = 0, /,
) -> tuple[float, float, float, float]:
    data, _ = _shape_run(font, bool(bold), bool(italic), text, (size, scale_x, scale_y, spacing, placement_x, outline), palt)
    if data:
        width, height, descent, _ = _METRICS.unpack(data)
        return float(width), float(height), float(descent), 0.
    # FreeType also supports non-OpenType faces.
    return _text_native.text_extents(font, size, bold, italic, scale_x, scale_y, spacing,
                                     encoding, text, placement_x, palt, outline)


def _outline_packet(font: str, bold: bool, italic: bool, text: str, options: tuple[float, ...],
                    palt: bool) -> tuple[bytes, bytes, tuple[_core.FontFace, ...]] | None:
    data, faces = _shape_run(font, bold, italic, text, options, palt, glyphs=True)
    if data:
        try:
            packet = _core.font_outlines(faces, data[_METRICS.size:], options, bold, italic)
        except ValueError:
            return None
        return data[:_METRICS.size], packet, faces
    return None


def text_shape(
    font: str, size: float, bold: int, italic: int, scale_x: float, scale_y: float, spacing: float,
    encoding: int, text: str, placement_x: float = 0, palt: bool = False, /,
) -> tuple[float, float, float, float, list[Outline]]:
    options = (size, scale_x, scale_y, spacing, placement_x, 0.)
    if result := _outline_packet(font, bool(bold), bool(italic), text, options, palt):
        data, packet, faces = result
        outlines: list[Outline] = []
        offset = 0
        while offset < len(packet):
            face, glyph, x, y, em, orders_size, count = _OUTLINE.unpack_from(packet, offset)
            offset += _OUTLINE.size
            stop = offset + orders_size
            orders = packet[offset:stop]
            offset = stop + count * _POINT.size
            points = tuple(_POINT.iter_unpack(memoryview(packet)[stop:offset]))
            outlines.append((points, orders, (x, y), (faces[face].family, faces[face].style, glyph, em)))
        return *cast(tuple[float, float, float, float], _METRICS.unpack_from(data)), outlines
    return _text_native.text_shape(font, size, bold, italic, scale_x, scale_y, spacing, encoding, text, placement_x, palt)


_BOX = Struct("<4dI")
_FACE = Struct("<Id")


def scene_outline(font: str, size: float, bold: bool, italic: bool, spacing: float, encoding: int,
                 text: str, alignment: int, limit: int) -> tuple[Box, list[tuple[str, str, float]], bytes]:
    options = (size, 100., 100., spacing, 0., 0.)
    if result := _outline_packet(font, bold, italic, text, options, False):
        metrics, glyphs, faces = result
        names = [(face.family, face.style) for face in faces]
    else:
        # FreeType can supply design points for formats outside OpenType.
        w, h, descent, base, raw = _text_native.text_shape(font, size, int(bold), int(italic), 100., 100.,
                                                          spacing, encoding, text, 0.)
        metrics = _METRICS.pack(w, h, descent, base)
        indices: dict[tuple[str, str], int] = {}
        records = bytearray()
        for points, orders, (gx, gy), (family, style, glyph, em) in raw:
            idx = indices.setdefault((family, style), len(indices))
            records.extend(_OUTLINE.pack(idx, glyph, gx, gy, em, len(orders), len(points)))
            records.extend(orders)
            for x, y in points:
                records.extend(_POINT.pack(x, y))
        glyphs = bytes(records)
        names = list(indices)
    try:
        packet = _core.positioned_path(metrics + glyphs, alignment, limit)
    except ValueError as error:
        raise GeometryError(str(error)) from error
    x, y, w, h, count = _BOX.unpack_from(packet)
    end = _BOX.size + count * _FACE.size
    selected = [(names[int(index)][0], names[int(index)][1], float(em))
                for index, em in _FACE.iter_unpack(memoryview(packet)[_BOX.size:end])]
    return Box(x, y, w, h), selected, packet[end:]


def stroke_bounds(outlines: Iterable[Outline], *, outer_radius: float) -> Box | None:
    """Bound round-stroke coverage in local script pixels relative to the first baseline.

    Pass the positioned outlines from text_shape and the largest outward radius
    over the desired interval and layers. The box includes the Bézier control
    hull and one pixel for shader antialiasing, rounded out to pixel boundaries.
    Empty ink (including whitespace) has no paint box. Layout advances, blur,
    shadows and subsequent scene transforms are measured separately.
    """
    if not isfinite(outer_radius) or outer_radius < 0:
        raise ValueError("outer_radius must be finite and nonnegative")
    left = top = inf
    right = bottom = -inf
    for points, _, _, _ in outlines:
        for x, y in points:
            left = min(left, x)
            right = max(right, x)
            top = min(top, y)
            bottom = max(bottom, y)
    if left == inf:
        return None
    padding = outer_radius + 1
    x_min, y_min = floor(left - padding), floor(top - padding)
    return Box(x_min, y_min, ceil(right + padding) - x_min, ceil(bottom + padding) - y_min)
