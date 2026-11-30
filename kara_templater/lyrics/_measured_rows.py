"""Adapt shaped body and reading objects to the shared horizontal row placer."""

from array import array
from dataclasses import replace
from struct import Struct
from typing import TYPE_CHECKING

from .. import _core
from .._scene_records import edit_record
from ..characters import LayoutCapabilityError
from ..document_lyrics import DocumentLyrics
from ..geometry import Box, Vec2
from ..sources import EventOrigin, SourceRef
from ..text.layout import TextLayout

if TYPE_CHECKING:
    from .layout import PositionedRuby, StudioSpacing

_RECT = Struct("<4d")
_CELL = Struct("<14d")


def _write_row(data: array[float], row: TextLayout) -> None:
    b = row.bounds
    data.extend((len(row.characters), b.left, b.top, b.width, b.height))
    for c in row.characters:
        node = c.object
        ink, box = c.ink_bounds, c.bounds
        state = node.state
        scale = c.layout_scale
        assert scale is not None
        flags = int(ink is not None) | int(c._italic) << 1
        kind = 0 if node.text == " " else 1 if len(node.text) == 1 else 2
        data.extend((c.start, c.end, flags, kind, scale.x, scale.y, box.top + (c.baseline or 0.) * state.scale.y,
                     state.border, c.em_size * state.scale.x, node.spacing * state.scale.x,
                     state.position.x, state.position.y, c._gap_shift, -1. if c._font_advance is None else c._font_advance,
                     box.left, box.top, box.width, box.height))
        data.extend((ink.left, ink.top, ink.width, ink.height) if ink is not None else (0., 0., 0., 0.))


def place_rows(lyrics: DocumentLyrics, body: TextLayout, rubies: list[PositionedRuby], *,
               studio: StudioSpacing | None, body_spaced: bool, gap: float | None, reserved: float, secondary: float,
               ruby_gap: float, group_baseline: bool, rtl: bool) -> tuple[TextLayout, tuple[PositionedRuby, ...], Box]:
    flags = int(rtl) | int(group_baseline) << 1 | int(bool(studio and studio.allow_biting)) << 2 | int(body_spaced) << 3
    data = array("d", (flags, studio.space_width_percent if studio else 0, -1. if gap is None else gap,
                       reserved, secondary, ruby_gap, len(lyrics.units)))
    for u in lyrics.units:
        modes = [s.ruby.mode for s in u.segments if s.ruby and s.ruby.source.text]
        data.extend((u.start, u.end, int(bool(modes and modes[0] == "join")) |
                     int(any(s.ruby and s.ruby.mode == "spill" for s in u.segments)) << 1))
    _write_row(data, body)
    for r in rubies:
        data.append(r.unit_index)
        _write_row(data, r.layout)
    try:
        placed = _core.measured_rows(data)
    except ValueError as exc:
        raise LayoutCapabilityError(str(exc)) from exc
    bounds = Box(*_RECT.unpack_from(placed))
    offset = _RECT.size
    sources = tuple(SourceRef(body.id, ui) for ui in range(len(lyrics.units)))

    def read_row(row: TextLayout, origin: EventOrigin | None = None) -> TextLayout:
        nonlocal offset
        bounds = Box(*_RECT.unpack_from(placed, offset))
        offset += _RECT.size
        cells = []
        for c in row.characters:
            first, stop, x, y, gap_shift, advance, l, t, w, h, il, it, iw, ih = _CELL.unpack_from(placed, offset)
            offset += _CELL.size
            source = origin or EventOrigin(sources[int(first):int(stop)], "document lyric body")
            state = c.object.state
            if (x, y) != (state.position.x, state.position.y):
                state = edit_record(state, position=Vec2(x, y))
            node = edit_record(c.object, state=state, origin=source)
            cells.append(edit_record(c, object=node, bounds=Box(l, t, w, h), ink_bounds=Box(il, it, iw, ih) if c.ink_bounds is not None else None,
                                 _font_advance=None if advance == -1 else advance, _gap_shift=gap_shift))
        return replace(row, characters=tuple(cells), bounds=bounds, _right_to_left=rtl,
                       _studio_spacing=row._studio_spacing or studio is not None)

    result = read_row(body)
    readings = tuple(replace(r, layout=read_row(r.layout, EventOrigin((SourceRef(body.id, r.unit_index, r.segment_index),),
                                                                      "document ruby"))) for r in rubies)
    return result, readings, bounds
