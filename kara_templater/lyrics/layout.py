"""Document lyric binding: shared shaped body, scoped ruby and source anchors."""

from array import array
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Literal

from .. import _core
from .._scene_records import edit_record
from ..ass import Document, Line, Style
from ..characters import LayoutCapabilityError
from ..composition import Color
from ..document_lyrics import DocumentLyrics, LyricUnit, RubyText
from ..document_text import DocumentText, TimedTextSpan, _appearance
from ..geometry import Box, Vec2, VectorPath, finite
from ..scene import Lifetime, ObjectGroup, TextObject
from ..scene_animation import VisualState
from ..sources import EventOrigin, SourceRef
from ..text.layout import PositionedText, TextLayout, _layout_document_view, _union
from ..text_geometry import TextOutline, _VectorGuideText


@dataclass(frozen=True)
class VectorGuide:
    """A timed lyric glyph with a baseline-relative path and horizontal advance in units of size.

    Positive y points down. One unit defaults to the authored font size at the marker; size overrides it in script pixels.
    Track.guide_symbols maps individual body characters to guide glyphs.
    """

    path: VectorPath
    advance: float = 1
    size: float | None = None

    def __post_init__(self) -> None:
        finite(self.advance)
        if self.size is not None:
            finite(self.size)
        if self.size is not None and self.size <= 0:
            raise ValueError("guide size must be positive")
        if self.advance < 0:
            raise ValueError("guide advance must be nonnegative")

    def _place(self, item: PositionedText) -> PositionedText:
        node = item.object
        baseline = (item.baseline or 0) * node.state.scale.y
        size = node.font_size if self.size is None else self.size
        path, (left, top, width, height, advance) = _core.place_guide(self.path, size, baseline, self.advance)
        pos = Vec2(item.bounds.left, node.state.position.y)
        bounds = edit_record(item.bounds, width=advance)
        measured = TextOutline(path, Box(0, 0, advance, bounds.height), item.fonts)
        drawing = _VectorGuideText(**vars(node), outline=measured)
        return edit_record(
            item,
            object=edit_record(drawing, state=edit_record(node.state, position=pos, scale=Vec2(1, 1))),
            bounds=bounds,
            ink_bounds=Box(pos.x + left, pos.y + top, width, height),
        )


@dataclass(frozen=True, kw_only=True)
class StudioSpacing:
    """Studio lyric cell metrics for the body and its readings.

    space_width_percent sets an ASCII space's width as a percentage of the
    selected font em (10 to 100). allow_biting includes negative side bearings
    when measuring overhanging glyphs. Hard-outline clearance applies afterward.
    """

    space_width_percent: int = 20
    allow_biting: bool = False

    def __post_init__(self) -> None:
        if type(self.space_width_percent) is not int or not 10 <= self.space_width_percent <= 100:
            raise ValueError("space_width_percent must be an integer from 10 to 100")


@dataclass(frozen=True)
class PositionedRuby:
    """A reading layout associated with a source unit/segment and decoded body range.

    Its own text view retains source mappings and timing timing.
    """

    unit_index: int
    segment_index: int
    body_start: int
    body_end: int
    layout: TextLayout


@dataclass(frozen=True)
class LyricLayout:
    """Measured body and positioned readings for projected DocumentLyrics.

    unit_group builds editable body/ruby groups using the body center as pivot.
    """

    lyrics: DocumentLyrics
    body: TextLayout
    ruby: tuple[PositionedRuby, ...]
    bounds: Box
    script_height: int = 1080
    _vertical: bool = False

    @cached_property
    def _unit_cells(self) -> tuple[tuple[int, ...], tuple[tuple[bool, tuple[int, ...]], ...]]:
        return _core.text_units(self.body._measured_cells, ((u.start, u.end) for u in self.lyrics.units))

    def _target_plan(self) -> _core.TargetPlan:
        def cells(row: TextLayout) -> list[tuple[object, ...]]:
            result = []
            for glyph in row.characters:
                scale = glyph.layout_scale
                assert scale is not None
                box, ink = glyph.bounds, glyph.ink_bounds
                result.append((glyph.object.id, glyph.start, glyph.end, glyph.object.state.position.x,
                               (scale.x, scale.y), (box.left, box.top, box.width, box.height),
                               (ink.left, ink.right) if ink and ink.width else None,
                               glyph.source_style, bool(glyph.object.text.strip())))
            return result

        body = self.body
        box = body.bounds
        try:
            return _core.lyric_line({
                "id": body.id, "bounds": (box.left, box.top, box.width, box.height),
                "timing": [(t.start, t.end) for t in body.timing], "body": cells(body),
                "units": [((u.start, u.end), [(s.timing.start, s.timing.end) for s in u.segments])
                          for u in self.lyrics.units],
                "readings": [(r.unit_index, r.segment_index, r.body_start, cells(r.layout)) for r in self.ruby],
                "cueEdge": body._cue_gradient_edge, "vertical": self._vertical, "length": len(body.source.text),
            })
        except ValueError as exc:
            if "cluster" in str(exc):
                raise LayoutCapabilityError(str(exc)) from exc
            raise

    @cached_property
    def _timing_rows(self) -> dict[tuple[bool, bool, bool], list[_core.TimingUnit]]:
        return {}

    def _timing_highlights(
        self, *, wipe: bool, reading_units: bool, reverse: bool,
        colors: Mapping[tuple[int, int], Color] | None = None,
    ) -> tuple[list[_core.TimingUnit], dict[tuple[int, int], Color]]:
        key = wipe, reading_units, reverse
        if colors is None and (cached := self._timing_rows.get(key)) is not None:
            return cached, {}
        units = self.lyrics.units
        text = self.lyrics.body.text
        visible = [(i, u.start, u.end) for i, u in enumerate(units) if u.segments and text[u.start:u.end].strip()]
        if type(self.body).range_bounds is TextLayout.range_bounds:
            boxes = self.body._measure_ranges(tuple((a, b, 0., None) for _, a, b in visible))
        else:
            boxes = tuple(self.body.range_bounds(a, b) for _, a, b in visible)
        axes = {i: (b.top, b.top + b.height) if self._vertical else (b.left, b.right)
                for (i, _, _), b in zip(visible, boxes, strict=True) if b.width > 0}
        resolved = {}
        declarations = []
        for i, u in enumerate(units):
            declaration: dict[str, object] = {
                "range": (u.start, u.end), "repeat": u.repeat, "axis": axes.get(i),
                "notes": [(s.timing.start, s.timing.end, s.ruby.source.text if s.ruby else None) for s in u.segments],
            }
            if colors and i in axes:
                palette: list[int | None] = []
                identities: dict[Color, int] = {}
                for j in range(len(u.segments)):
                    color = colors.get((i, j))
                    if color is not None:
                        resolved[i, j] = color
                    palette.append(None if color is None else identities.setdefault(color, len(identities)))
                declaration["colors"] = palette
            declarations.append(declaration)
        result = _core.timing_highlights({
            "units": declarations, "length": len(self.body.source.text), "wipe": wipe, "readingUnits": reading_units,
            "reverse": reverse, "vertical": self._vertical, "studio": self.body._studio_spacing,
            "rightToLeft": self.body._right_to_left,
        }, self.body._measured_cells)
        if colors is None:
            self._timing_rows[key] = result
        return result, resolved

    def group(self, *, position: Vec2 | None = None) -> ObjectGroup:
        """Combine measured body and positioned ruby objects into an editable group."""
        return ObjectGroup(
            id=self.body.id,
            lifetime=self.body.lifetime,
            state=VisualState(position=Vec2() if position is None else position),
            children=(
                *tuple(item.object for item in self.body.characters),
                *tuple(
                    item.object for ruby in self.ruby for item in ruby.layout.characters
                ),
            ),
        )

    def unit_group(self, index: int) -> ObjectGroup:
        """Body and associated ruby around their shared body-center pivot."""
        unit = self.lyrics.units[index]
        box = self.body.range_bounds(unit.start, unit.end)
        pivot = Vec2(box.center, box.middle)
        objects = [self.body.characters[i].object for i in self._unit_cells[1][index][1]]
        objects.extend(
            item.object
            for ruby in self.ruby
            if ruby.unit_index == index
            for item in ruby.layout.characters
        )
        return self._place_unit(f"{self.body.id}/unit:{index}", pivot, objects)

    def _place_unit(self, name: str, pivot: Vec2, objects: list[TextObject]) -> ObjectGroup:
        offset = Vec2() - pivot
        return ObjectGroup(
            id=name, lifetime=self.body.lifetime, state=VisualState(position=pivot),
            children=tuple(obj.copy(id=obj.id, offset=offset) for obj in objects),
        )


def _shift(item: PositionedText, dx: float, dy: float = 0) -> PositionedText:
    if dx == 0 and dy == 0:
        return item
    return edit_record(
        item,
        object=item.object.copy(id=item.object.id, offset=Vec2(dx, dy)),
        bounds=edit_record(
            item.bounds, left=item.bounds.left + dx, top=item.bounds.top + dy
        ),
        ink_bounds=None
        if item.ink_bounds is None
        else edit_record(
            item.ink_bounds,
            left=item.ink_bounds.left + dx,
            top=item.ink_bounds.top + dy,
        ),
    )


def _place_guides(layout: TextLayout, guides: Mapping[str, VectorGuide]) -> TextLayout:
    """Replace the measured cells before clearance, ruby placement and RTL ordering."""
    delta = 0.0
    items = []
    for original in layout.characters:
        item = _shift(original, delta) if delta else original
        guide = guides.get(item.object.text)
        if guide is not None:
            item = guide._place(item)
            delta += item.bounds.width - original.bounds.width
        items.append(item)
    return replace(layout, characters=tuple(items), bounds=_union(tuple(item.bounds for item in items)))


def _position_cells(
    items: tuple[PositionedText, ...], start: float, studio: StudioSpacing | None,
    gap: float | None = None, reserved: float = 0., rtl: bool = False, secondary: float = 0.,
) -> tuple[PositionedText, ...]:
    if studio is None and gap is None:
        return items
    batch = array("d")
    for item in items:
        ink = item.ink_bounds
        obj = item.object
        batch.extend((item.bounds.left, item.bounds.width, ink.left if ink else 0.,
                      ink.width if ink else 0., ink is not None, item.em_size * obj.state.scale.x,
                      obj.spacing * obj.state.scale.x, obj.state.border,
                      0 if obj.text == " " else 1 if len(obj.text) == 1 else 2))
    positions = _core.glyph_cells(batch, start, studio.space_width_percent if studio else 0,
                                  bool(studio and studio.allow_biting), gap if gap is not None else -1.,
                                  reserved, secondary, rtl)
    characters = []
    for i, item in enumerate(items):
        left, width, dx, clearance, advance = positions[i * 5:i * 5 + 5]
        placed = _shift(_shift(item, dx), clearance)
        if studio is not None:
            placed = edit_record(placed, bounds=edit_record(item.bounds, left=left, width=width),
                             _font_advance=advance, _gap_shift=clearance or item._gap_shift)
        elif clearance:
            placed = edit_record(placed, _gap_shift=clearance)
        characters.append(placed)
    return tuple(characters)


def _cell_layout(layout: TextLayout, studio: StudioSpacing | None, gap: float | None = None,
                 reserved: float = 0., rtl: bool = False, secondary: float = 0.) -> TextLayout:
    items = _position_cells(layout.characters, layout.bounds.left, studio, gap, reserved, rtl, secondary)
    return replace(layout, characters=items, _studio_spacing=layout._studio_spacing or studio is not None,
                   bounds=_union(tuple(c.bounds for c in items)))


def _move(layout: TextLayout, dx: float, dy: float) -> TextLayout:
    return replace(
        layout,
        characters=tuple(_shift(item, dx, dy) for item in layout.characters),
        bounds=edit_record(
            layout.bounds, left=layout.bounds.left + dx, top=layout.bounds.top + dy
        ),
    )


def _after_onset(start: float, display_end: float) -> float:
    """First ASS tick after Studio's inclusive waiting frame."""
    return min(display_end, (round(start * 1000) // 10 + 1) / 100)


def _reading_intervals(
    reading: PositionedRuby, unit: LyricUnit, *, wipe: bool = True,
) -> tuple[TimedTextSpan, ...]:
    """Divide one reading checkpoint among shaped clusters on the source millisecond clock."""
    layout = reading.layout
    source = unit.segments[reading.segment_index].timing
    if not wipe:
        spans = unit._body_timing()
        end = spans[0].end if len(spans) == 1 else source.end
        return (replace(source, start=end, end=end, start_offset=0, end_offset=len(layout.source.text)),)
    clusters = layout.characters
    onset = next((s.timing.start for s in unit.segments if s.ruby and s.ruby.source.text.strip()), None)
    clock = _core.reading_clock(source.start, source.end, len(clusters), onset, layout.lifetime.end)
    return tuple(replace(source, start_offset=glyph.start, end_offset=glyph.end, start=start, end=end)
                 for glyph, (start, end) in zip(clusters, clock, strict=True))


def _ruby_style(styles: Mapping[str, Style], parent_name: str) -> Style:
    name = parent_name + "-furigana"
    if name in styles:
        return styles[name]
    parent = styles[parent_name]
    return replace(parent, name=name, fontsize=parent.fontsize / 2,
                   outline=parent.outline / 2, shadow=parent.shadow / 2)


def _ruby_view(document: Document, ruby: RubyText) -> tuple[Document, RubyText]:
    styles = document.styles
    replacements: dict[str, Style] = {}
    runs = []
    for run in ruby.source.runs:
        style = _ruby_style(styles, run.appearance.style)
        replacements[style.name] = style
        baseline = _appearance(style)
        appearance = replace(
            baseline,
            primary=run.appearance.primary
            if "primary" in run.appearance.inline_colors
            else baseline.primary,
            secondary=run.appearance.secondary
            if "secondary" in run.appearance.inline_colors
            else baseline.secondary,
            outline=run.appearance.outline
            if "outline" in run.appearance.inline_colors
            else baseline.outline,
            shadow=run.appearance.shadow
            if "shadow" in run.appearance.inline_colors
            else baseline.shadow,
            inline_colors=run.appearance.inline_colors,
        )
        runs.append(replace(run, appearance=appearance))
    # This temporary view is for measurement only; the source Document stays intact.
    view = Document([*document.records, *replacements.values()], document.meta)
    return view, replace(ruby, source=replace(ruby.source, runs=tuple(runs)))


def layout_document_lyrics(
    document: Document,
    record_index: int,
    *,
    id: str | None = None,
    display: Lifetime | None = None,
    ruby_gap: float = 6,
    ruby_alignment: Literal["line", "group"] = "line",
    studio_spacing: bool | StudioSpacing = False,
    palt: bool = False,
    guide_symbols: Mapping[str, VectorGuide] | None = None,
    right_to_left: bool = False,
    vertical: bool = False,
    min_outline_gap: float | None = None,
    reserved_border: float = 0,
) -> LyricLayout:
    """Bind body/ruby without changing original timing or decoded source ranges.

    Body text is shaped together before ruby spacing is applied. Unit boundaries
    crossing a shaping cluster are rejected when independent placement is needed.
    vertical stacks cells downward around x=0, with readings on the right.
    Joined ruby runs share a row; explicit break/spill markers start a new group.
    """
    record = document.records[record_index]
    if not isinstance(record, Line):
        raise TypeError("lyric binding requires an event record")
    return layout_lyrics(
        Document(list(document._lyric_styles().values()), document.meta) if document._imported else document,
        document.lyrics_at(record_index),
        id=f"record:{record_index}" if id is None else id,
        display=Lifetime(record.start_time / 1000, record.end_time / 1000)
        if display is None
        else display,
        ruby_gap=ruby_gap,
        ruby_alignment=ruby_alignment,
        studio_spacing=studio_spacing,
        palt=palt,
        guide_symbols=guide_symbols,
        right_to_left=right_to_left, vertical=vertical,
        min_outline_gap=min_outline_gap,
        reserved_border=reserved_border,
    )


def _body_origins(body: TextLayout, lyrics: DocumentLyrics, ranges: Iterable[tuple[int, int]]) -> TextLayout:
    sources = tuple(SourceRef(body.id, ui) for ui in range(len(lyrics.units)))
    return replace(body, characters=tuple(
        edit_record(item, object=edit_record(item.object, origin=EventOrigin(sources[start:stop], "document lyric body")))
        for item, (start, stop) in zip(body.characters, ranges, strict=True)
    ))


def layout_lyrics(
    document: Document,
    lyrics: DocumentLyrics,
    *,
    id: str,
    display: Lifetime,
    ruby_gap: float = 6,
    ruby_alignment: Literal["line", "group"] = "line",
    studio_spacing: bool | StudioSpacing = False,
    palt: bool = False,
    guide_symbols: Mapping[str, VectorGuide] | None = None,
    right_to_left: bool = False,
    vertical: bool = False,
    min_outline_gap: float | None = None,
    reserved_border: float = 0,
    secondary_width: float = 0,
) -> LyricLayout:
    """Measure structured or parsed lyrics using Document styles and resolution.

    studio_spacing measures character cells from ink width, bearings and the primary
    outline before applying minimum outline clearance. The default uses shaped advances.
    secondary_width reserves additional hard outline outside each primary stroke.
    palt applies the horizontal proportional metrics in each selected body or ruby font.
    Horizontal readings share one baseline by default. ruby_alignment="group"
    uses the local body-to-reading gap for each group. ruby_gap measures the
    clearance between hard outlines before animation. Negative values allow overlap.
    Short horizontal italic readings follow the slanted ink center.
    vertical stacks glyphs in measured font cells. ruby_gap then separates the body
    and reading cells horizontally, in script pixels.
    No ASS event is required or synthesized. Timing intervals retain their full
    seconds precision; record indices, if present, are provenance only.
    """
    finite(ruby_gap, reserved_border, secondary_width, min_outline_gap or 0)
    if ruby_alignment not in ("line", "group"):
        raise ValueError("ruby_alignment must be line or group")
    if secondary_width < 0 or reserved_border < 0 or (min_outline_gap is not None and min_outline_gap < 0):
        raise ValueError("outline clearance must be nonnegative")

    def validate_text(source: DocumentText) -> None:
        source.require_supported()
        offset = 0
        for run in source.runs:
            if run.start != offset or run.end != run.start + len(run.text):
                raise ValueError(
                    f"{id}: text runs must cover contiguous decoded ranges"
                )
            offset = run.end
        if "\n" in source.text or "\r" in source.text:
            raise ValueError(f"{id}: multiline lyric layout is not yet supported")
        if any(cue.offset > offset for cue in source.cues):
            raise ValueError(f"{id}: cue lies outside decoded text")

    validate_text(lyrics.source)
    validate_text(lyrics.body)
    source_length = len(lyrics.source.text)
    end = 0
    for unit in lyrics.units:
        if unit.start != end or unit.end < unit.start:
            raise ValueError(f"{id}: lyric units must cover contiguous body ranges")
        end = unit.end
        for segment in unit.segments:
            if (segment.timing.start_offset, segment.timing.end_offset) != (
                unit.start,
                unit.end,
            ):
                raise ValueError(f"{id}: timing offsets do not match their lyric unit")
            if (
                not 0
                <= segment.source_start
                <= segment.source_end
                <= source_length
            ):
                raise ValueError(f"{id}: timing source range lies outside source text")
            if segment.ruby is not None:
                validate_text(segment.ruby.source)
    if end != len(lyrics.body.text):
        raise ValueError(f"{id}: lyric units must cover the complete body")
    record_index = lyrics.source.record_index
    timing = tuple(
        segment.timing for unit in lyrics.units for segment in unit.segments
    )
    if guide_symbols and any(len(key) != 1 or key.isspace() for key in guide_symbols):
        raise ValueError("each vector guide marker must be one nonblank character")
    body = _layout_document_view(
        document, lyrics.body, record_index, id=id, display=display, timing=timing,
        guide_markers=guide_symbols or (), palt=palt and not vertical, text_origins=bool(guide_symbols),
    )
    cells = StudioSpacing() if studio_spacing is True else studio_spacing or None
    if guide_symbols and not vertical and cells:
        body = _cell_layout(body, cells)
    if guide_symbols and body.characters:
        body = _place_guides(body, guide_symbols)
        if min_outline_gap is not None and not vertical:
            body = _cell_layout(body, None, min_outline_gap, reserved_border, right_to_left, secondary_width)
    rubies: list[PositionedRuby] = []
    for ui, unit in enumerate(lyrics.units):
        for si, segment in enumerate(unit.segments):
            if segment.ruby is None or not segment.ruby.source.text:
                continue
            view, ruby = _ruby_view(document, segment.ruby)
            layout = _layout_document_view(
                view,
                ruby.source,
                record_index,
                id=f"{body.id}/ruby:{ui}:{si}",
                palt=palt and not vertical, text_origins=False,
                display=body.lifetime,
                timing=(
                    replace(
                        segment.timing,
                        start_offset=0,
                        end_offset=len(ruby.source.text),
                    ),
                ),
            )
            if vertical:
                origin = EventOrigin((SourceRef(body.id, ui, si),), "document ruby")
                layout = replace(
                    layout,
                    characters=tuple(
                        edit_record(item, object=edit_record(item.object, origin=origin))
                        for item in layout.characters
                    ),
                )
            rubies.append(PositionedRuby(ui, si, unit.start, unit.end, layout))

    if vertical:
        from .._vertical_lyrics import _vertical_from_font

        body = _body_origins(body, lyrics, _core.glyph_unit_ranges(
            ((unit.start, unit.end) for unit in lyrics.units),
            ((glyph.start, glyph.end) for glyph in body.characters),
        ))
        measured = LyricLayout(lyrics, body, tuple(rubies), body.bounds, document.meta.res_y)
        return _vertical_from_font(measured, ruby_gap)

    from ._measured_rows import place_rows

    body, readings, bounds = place_rows(lyrics, body, rubies, studio=cells, body_spaced=bool(guide_symbols),
                                        gap=min_outline_gap, reserved=reserved_border, secondary=secondary_width,
                                        ruby_gap=ruby_gap, group_baseline=ruby_alignment == "group", rtl=right_to_left)
    return LyricLayout(lyrics, body, readings, bounds, document.meta.res_y)
