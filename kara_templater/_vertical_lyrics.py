"""Studio vertical glyph geometry in script pixels."""

from dataclasses import replace

from . import _core, _metrics
from .geometry import Box, Vec2
from .lyrics.layout import LyricLayout, PositionedRuby
from .text.layout import PositionedText, _union
from .text_geometry import _VectorGuideText


def _advance(item: PositionedText, text: str) -> float:
    node = item.object
    state = node.state
    return _metrics.text_extents(
        node.font,
        node.font_size,
        int(node.bold),
        int(node.italic),
        state.scale.x * 100,
        state.scale.y * 100,
        node.spacing,
        node.encoding,
        text.replace("\\", "\\\u2060"),
    )[0]


def _measure(item: PositionedText) -> dict[str, object]:
    node = item.object
    origin, ink = node.state.position, item.ink_bounds
    guide = isinstance(node, _VectorGuideText) and ink is not None
    return {
        "text": node.text, "start": item.start, "end": item.end, "position": (origin.x, origin.y),
        "ink": (ink.left, ink.top, ink.width, ink.height) if ink is not None else None,
        "ascent": (item.baseline or 0.) * node.state.scale.y, "guide": guide,
        "advance": 0. if guide else _advance(item, node.text),
    }


def _place(item: PositionedText, cell: _core.VerticalCell) -> PositionedText:
    state = replace(item.object.state, position=Vec2(*cell["position"]), rotation=cell["rotation"])
    ink = cell["ink"]
    return replace(item, bounds=Box(*cell["bounds"]), ink_bounds=Box(*ink) if ink is not None else None,
                   object=replace(item.object, state=state))


def _vertical_from_font(layout: LyricLayout, ruby_gap: float) -> LyricLayout:
    if not layout.body.characters:
        return replace(layout, _vertical=True)
    host = layout.body.characters[0]
    ascent = (host.baseline or 0) * host.object.state.scale.y
    height = max(1, round(ascent) + round(host.bounds.height - ascent))
    width = round(_advance(host, "永")) or height
    reading = next((g for r in layout.ruby for g in r.layout.characters), None)
    ruby_width = (
        (round(_advance(reading, "永")) or round(reading.bounds.height))
        if reading
        else 0
    )
    return _vertical_line(
        layout,
        cell_width=width,
        cell_height=height,
        ruby_width=ruby_width,
        ruby_gap=ruby_gap,
    )


def _vertical_line(
    layout: LyricLayout,
    *,
    cell_width: int,
    cell_height: int,
    ruby_width: int,
    ruby_gap: float,
) -> LyricLayout:
    """Reflow a measured line around x=0, from y=0 downward, retaining source ranges and clocks."""
    plan = _core.vertical_layout({
        "body": [_measure(c) for c in layout.body.characters],
        "readings": [{"start": r.body_start, "end": r.body_end, "cells": [_measure(c) for c in r.layout.characters]}
                     for r in layout.ruby],
        "cellWidth": cell_width, "cellHeight": cell_height, "rubyWidth": ruby_width, "rubyGap": ruby_gap,
    })
    body = tuple(_place(c, p) for c, p in zip(layout.body.characters, plan["body"], strict=True))
    body_bounds = _union(tuple(c.bounds for c in body))
    readings: list[PositionedRuby] = []
    for ruby, row in zip(layout.ruby, plan["readings"], strict=True):
        if row is None:
            readings.append(ruby)
            continue
        items = tuple(_place(c, p) for c, p in zip(ruby.layout.characters, row, strict=True))
        readings.append(replace(ruby, layout=replace(ruby.layout, characters=items, bounds=_union(tuple(c.bounds for c in items)))))
    return replace(
        layout,
        body=replace(layout.body, characters=body, bounds=body_bounds, _vertical=True),
        ruby=tuple(readings),
        _vertical=True,
        bounds=_union((body_bounds, *(r.layout.bounds for r in readings))),
    )
