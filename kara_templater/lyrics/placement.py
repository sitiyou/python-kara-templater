"""Batch lyric allocation in seconds, independent of animation evaluation.

An override receives the entire ordered sequence and returns placements. Local
variables are sufficient for custom rotation, lead resets and exceptional lines.
"""

from array import array
from dataclasses import dataclass, replace
from typing import Literal

from .. import _core
from ..document_text import CueMarker
from ..geometry import Box, Vec2, finite
from ..scene import Lifetime
from ..scene_animation import TimeSpan
from ..sources import SourceRef


@dataclass(frozen=True)
class _RowMetrics:
    baseline: float
    ascent: float
    descent: float
    ruby_headroom: float


@dataclass(frozen=True, kw_only=True)
class LineLayoutRequest:
    """Immutable measured input, with original timing and desired visibility.

    entrance/exit are requested animation durations in seconds, outside timing.
    requested_display includes optional preview/tail and any explicitly reserved cue time.
    tags and cue markers carry source data; their layout meaning is user-defined.
    bounds includes body, ruby and reserved decorations in local pixels.
    body_bounds gives the measured body alone for ASS style alignment.
    """

    id: str
    timing: TimeSpan
    requested_display: Lifetime
    bounds: Box
    body_bounds: Box | None = None
    entrance: float = 0
    exit: float = 0
    sources: tuple[SourceRef, ...] = ()
    tags: frozenset[str] = frozenset()
    cues: tuple[CueMarker, ...] = ()
    lead: bool = False
    reserved: Lifetime | None = None
    em_size: float | None = None
    _adaptive_handoff: bool = False
    _row_metrics: _RowMetrics | None = None
    _vertical: bool = False
    _lyric_width: float | None = None
    body_font_size: float | None = None

    def __post_init__(self) -> None:
        finite(
            self.entrance,
            self.exit,
            self.bounds.left,
            self.bounds.top,
            self.bounds.width,
            self.bounds.height,
        )
        if self.em_size is not None:
            finite(self.em_size)
            if self.em_size <= 0:
                raise ValueError("em_size must be positive")
        if self.body_font_size is not None:
            finite(self.body_font_size)
            if self.body_font_size <= 0:
                raise ValueError("body_font_size must be positive")
        if not self.id:
            raise ValueError("layout line needs a stable id")
        if self.entrance < 0 or self.exit < 0:
            raise ValueError(f"{self.id}: entrance/exit durations cannot be negative")
        if self.bounds.width < 0 or self.bounds.height < 0:
            raise ValueError(f"{self.id}: measured dimensions cannot be negative")
        if not self._adaptive_handoff and self.timing.start < self.entrance:
            raise ValueError(f"{self.id}: entrance animation would start before zero")
        if (
            self.requested_display.start > self.required_display.start
            or self.requested_display.end < self.required_display.end
        ):
            raise ValueError(
                f"{self.id}: requested display omits required animation/timing"
            )

    @property
    def required_display(self) -> TimeSpan:
        """Fixed occupancy, including cues, authored intervals and rigid transitions."""
        start = self.timing.start if self._adaptive_handoff else self.timing.start - self.entrance
        end = self.timing.end if self._adaptive_handoff else self.timing.end + self.exit
        return TimeSpan(
            min(start, self.reserved.start) if self.reserved else start,
            max(end, self.reserved.end) if self.reserved else end,
        )


def _line_fields(line: LineLayoutRequest) -> tuple[float, ...]:
    required = line.required_display
    return (
        line.timing.start, line.timing.end, required.start, required.end,
        line.requested_display.start, line.requested_display.end, line.entrance,
        line.exit, line.lead, line._adaptive_handoff,
    )


def _row_overlap(old: LineLayoutRequest, new: LineLayoutRequest) -> ValueError:
    message = f"{new.id}: required window overlaps {old.id} on the same row"
    if new._adaptive_handoff:
        cues = ", ".join(cue.id for line in (old, new) for cue in line.cues)
        detail = f"; cues: {cues}" if cues else ""
        message += f" ({old.required_display.end:.3f}s > {new.required_display.start:.3f}s{detail})"
    return ValueError(message)


@dataclass(frozen=True)
class LayoutContext:
    """Read-only placement region and explicitly supplied cross-track references.

    Other tracks are information for overrides, never implicitly allocated by the
    built-in algorithm. Coordinates and measurements use script pixels.
    """

    region: Box
    other_lines: tuple[LineLayoutRequest, ...] = ()
    script_height: float | None = None

    def __post_init__(self) -> None:
        if self.script_height is not None:
            finite(self.script_height)
            if self.script_height <= 0:
                raise ValueError("script height must be positive")
        finite(self.region.left, self.region.top, self.region.width, self.region.height)
        if self.region.width <= 0 or self.region.height <= 0:
            raise ValueError("layout region must have positive dimensions")


@dataclass(frozen=True)
class Placement:
    """A visual origin and absolute display interval for one stable line id.

    row is optional metadata; free-form layouts do not need numbered slots.
    adjustments explains deliberate changes to desired visibility.
    """

    id: str
    position: Vec2
    display: Lifetime
    row: int | None = None
    adjustments: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("placement needs a stable id")
        if self.row is not None and (type(self.row) is not int or self.row < 0):
            raise ValueError(f"{self.id}: row must be a nonnegative integer or None")


def validate_placements(
    lines: tuple[LineLayoutRequest, ...], placements: tuple[Placement, ...]
) -> None:
    """Check complete source association and required time, allowing overlap.

    Custom allocators may use arbitrary positions, rows, and overlapping windows.
    No row capacity or collision policy is imposed here.
    """
    sources = {line.id: line for line in lines}
    if len(sources) != len(lines):
        raise ValueError("duplicate layout input ids")
    seen: set[str] = set()
    for placement in placements:
        if placement.id in seen:
            raise ValueError(f"{placement.id}: duplicate placement")
        seen.add(placement.id)
        if placement.id not in sources:
            raise ValueError(f"{placement.id}: placement has no source line")
        required = sources[placement.id].required_display
        if (
            placement.display.start > required.start + 1e-9
            or placement.display.end < required.end - 1e-9
        ):
            raise ValueError(
                f"{placement.id}: placement truncates required animation/timing"
            )
    missing = sources.keys() - seen
    if missing:
        raise ValueError(f"missing placements: {', '.join(sorted(missing))}")


def _lane_distances(
    placements: tuple[Placement, ...], extents: dict[str, float], rows: int,
    body: float, clearance: float, *, from_bottom: bool = False,
) -> dict[str, float]:
    """Pack co-visible measured boxes outward from one edge, across page handoffs."""
    batch = array("d")
    ids: list[str] = []
    for placement in placements:
        row = placement.row
        if row is None:
            continue
        slot = rows - 1 - row if from_bottom and row < rows else row
        batch.extend((slot, placement.display.start, placement.display.end, extents[placement.id]))
        ids.append(placement.id)
    return dict(zip(ids, _core.lane_distances(batch, body, clearance), strict=True))


type _Alignment = Literal["left", "center", "right"]


@dataclass(frozen=True, kw_only=True)
class Layout:
    """Allocate any positive number of rows, or override allocate entirely.

    Strict rotation is the default. 'available' searches from the next row for
    capacity. Optional preview/tail is shortened before required timing or
    animation could overlap. reset_after resets rotation after a timing gap;
    None preserves rotation across pauses. A lead starts a new rotation by default.
    Set reset_on_lead to False to continue the sequence across leads.

    position is the first row's top-left, defaulting to the context region.
    Alignment and offsets can be supplied per row.
    Alternating alignment places even rows on the left and odd rows on the right. Bounds already
    include ruby and inline cue reservations. Omit gap for measured row heights plus
    20% of the largest body font size. Set gap for a fixed distance between row origins.
    """

    rows: int = 1
    position: Vec2 | None = None
    gap: float | None = None
    alignment: _Alignment | Literal["alternating"] | tuple[_Alignment, ...] = "left"
    offsets: tuple[Vec2, ...] = ()
    policy: Literal["strict", "available"] = "strict"
    reset_after: float | None = None
    reset_on_lead: bool = True

    def __post_init__(self) -> None:
        if self.gap is not None:
            finite(self.gap)
        if type(self.rows) is not int or self.rows < 1 or (self.gap is not None and self.gap <= 0):
            raise ValueError("layout needs positive rows and gap")
        if isinstance(self.alignment, tuple):
            if len(self.alignment) != self.rows or any(
                a not in ("left", "center", "right") for a in self.alignment
            ):
                raise ValueError("provide one horizontal alignment per row")
        elif self.alignment not in ("left", "center", "right", "alternating"):
            raise ValueError("unknown layout alignment")
        if self.offsets and len(self.offsets) != self.rows:
            raise ValueError("provide one offset per row")
        if self.policy not in ("strict", "available"):
            raise ValueError("unknown row allocation policy")
        if self.reset_after is not None:
            finite(self.reset_after)
            if self.reset_after <= 0:
                raise ValueError("reset interval must be positive")

    def row_offsets(
        self,
        lines: tuple[LineLayoutRequest, ...],
        placements: tuple[Placement, ...],
        *,
        from_bottom: bool = False,
    ) -> dict[str, float]:
        """Distance of each numbered row from the anchor edge, in script pixels.

        Supply placements with final display intervals and non-overlapping occupants
        per row. Automatic spacing fits the measured boxes visible together and adds
        20% of the track's body font size between boxes. An empty lane reserves body
        height only. Each line stays at one position throughout its display.
        """
        if self.gap is not None:
            return {p.id: self.gap * (self.rows - 1 - p.row if from_bottom and p.row < self.rows else p.row)
                    for p in placements if p.row is not None}
        sizes = (line.body_font_size for line in lines if line.body_font_size is not None)
        body = max(sizes, default=max(
            ((line.body_bounds or line.bounds).height for line in lines), default=0
        ))
        return _lane_distances(placements, {line.id: line.bounds.height for line in lines},
                               self.rows, body, body * 0.2, from_bottom=from_bottom)

    def allocate(
        self, lines: tuple[LineLayoutRequest, ...], context: LayoutContext
    ) -> tuple[Placement, ...]:
        """Plan the complete batch once, without modifying timing or input order.

        Chronological input is required; equal starts retain input order. For a
        handoff with automatic timing, trim extra preview, hold, then transitions.
        Overlapping fixed windows raise with both line identities.
        """
        if len({line.id for line in lines}) != len(lines):
            raise ValueError("duplicate layout input ids")
        if any(
            a.timing.start > b.timing.start
            for a, b in zip(lines, lines[1:], strict=False)
        ):
            raise ValueError("layout lines must be in timing order")
        result: list[Placement] = []
        batch = array("d")
        for line in lines:
            batch.extend(_line_fields(line))
        assigned, failed = _core.schedule(batch, self.rows, self.policy == "available",
                                          self.reset_on_lead, self.reset_after or float("inf"))
        if failed:
            index = failed - 1
            line = lines[index]
            prior = lines[int(assigned[index * 5 + 3])]
            if line._adaptive_handoff:
                raise _row_overlap(prior, line)
            row = int(assigned[index * 5])
            raise ValueError(f"{line.id}: row {row} occupied by {prior.id}; "
                             "required timing/animation intervals overlap")
        origin = self.position or Vec2(context.region.left, context.region.top)
        geometry = array("d")
        for i, line in enumerate(lines):
            row = int(assigned[i * 5])
            align = (
                self.alignment[row]
                if isinstance(self.alignment, tuple)
                else self.alignment
            )
            fraction = {"left": 0, "center": 0.5, "right": 1, "alternating": row % 2}[
                align
            ]
            offset = self.offsets[row] if self.offsets else Vec2()
            geometry.extend((line.bounds.left, line.bounds.top, line.bounds.width, fraction, offset.x, offset.y))
        origins = _core.line_origins(geometry, origin, context.region.width)
        for index, (line, (x, y)) in enumerate(zip(lines, origins, strict=True)):
            lane, start, end, prior_index, following_index = assigned[index * 5:index * 5 + 5]
            row = int(lane)
            display = Lifetime(start, end)
            reasons = tuple(
                message for message in (
                    f"preview shortened after {lines[int(prior_index)].id}" if prior_index >= 0 else "",
                    f"tail shortened for {lines[int(following_index)].id}" if following_index >= 0 else "",
                ) if message
            )
            position = Vec2(x, y)
            result.append(Placement(line.id, position, display, row, reasons))
        offsets = self.row_offsets(lines, tuple(result))
        placements = tuple(replace(p, position=p.position + Vec2(0, offsets[p.id])) for p in result)
        validate_placements(lines, placements)
        return placements


@dataclass(frozen=True, kw_only=True)
class KaraokeRows:
    """Studio row and vertical-column presets, scaled from 1080p to the script height.

    On a vertical track, rows sets the column count; anchor aligns each column
    along its height. Columns rotate right to left on every page.
    One horizontal row is centered, three use left/center/right, other counts alternate.
    Use anchor to place a stream at the top, center or bottom of its region. Row height
    follows measured body, reading and cue bounds for co-visible lines. Inline cues retain their horizontal reservation.
    smart_horizontal defaults to equal_margins, moving the left and right rows
    inward by half the page's spare width. An inline cue contributes its width
    when positioning its host row. Peers measure that row by its lyrics and ruby.
    center_position treats each row
    independently. none keeps the preset alignments against the region margins.
    A lead starts a section on the first lane by default, including on partial pages.
    Set reset_on_lead to False to keep ordinary paging across leads.
    section_gap starts a new rotation after a longer timing silence (0 disables
    splitting). lane_gap reserves seconds between occupants when available.
    sync_entry and sync_ending align the first and last pages respectively;
    sync_each_page applies enabled synchronization to every page. fill_section
    holds each row toward the next same-row preview and aligns final page tails.
    """

    rows: int = 2
    anchor: Literal["top", "center", "bottom"] = "bottom"
    smart_horizontal: Literal["equal_margins", "center_position", "none"] = (
        "equal_margins"
    )

    section_gap: float = 4.0
    lane_gap: float = 0.30
    sync_entry: bool = True
    sync_ending: bool = False
    sync_each_page: bool = False
    fill_section: bool = True
    reset_on_lead: bool = True

    def __post_init__(self) -> None:
        finite(self.section_gap, self.lane_gap)
        if min(self.section_gap, self.lane_gap) < 0:
            raise ValueError("section and lane gaps must be nonnegative seconds")
        if type(self.rows) is not int or not 1 <= self.rows <= 8:
            raise ValueError("Studio presets support one to eight rows")
        if self.smart_horizontal not in ("equal_margins", "center_position", "none"):
            raise ValueError("unknown smart horizontal placement")
        if self.anchor not in ("top", "center", "bottom"):
            raise ValueError("unknown karaoke row anchor")

    def break_before(
        self, previous: LineLayoutRequest, line: LineLayoutRequest
    ) -> Literal["none", "page", "section"]:
        """Choose a boundary before line. Override to use tags, lead or source data.

        A page restarts the row sequence. A section also restarts first/last-page
        timing. Returning "none" retains automatic paging at row capacity.
        """
        if (self.reset_on_lead and line.lead) or (
            self.section_gap
            and line.timing.start - previous.timing.end > self.section_gap
        ):
            return "section"
        return "none"

    def allocate(
        self, lines: tuple[LineLayoutRequest, ...], context: LayoutContext
    ) -> tuple[Placement, ...]:
        """Paginate the track, resolve handoffs, and align each measured row."""
        region = context.region
        canvas = array("d", (region.left, region.top, region.width, region.height,
                             context.script_height or region.height))
        vertical = bool(lines and lines[0]._vertical)
        if vertical and not all(line._vertical for line in lines):
            raise ValueError("a column layout requires vertical measurements for every line")
        boxes = array("d")
        batch = array("d")
        for i, line in enumerate(lines):
            boundary = "none"
            if i:
                if line.timing.start < lines[i - 1].timing.start:
                    raise ValueError("layout lines must be in timing order")
                boundary = self.break_before(lines[i - 1], line)
            batch.extend(_line_fields(line))
            batch.append({"none": 0, "page": 1, "section": 2}[boundary])
            bounds = line.bounds
            metrics = line._row_metrics or _RowMetrics(bounds.top, 0, bounds.height, 0)
            boxes.extend((bounds.left, bounds.top, bounds.width, bounds.height,
                          (line.body_bounds or bounds).width, line.em_size or bounds.height,
                          bounds.width if line._lyric_width is None else line._lyric_width,
                          metrics.baseline, metrics.ascent, metrics.descent, metrics.ruby_headroom))
        flags = sum((1 << bit) for bit, enabled in enumerate((
            vertical, self.reset_on_lead, self.sync_entry, self.sync_ending,
            self.sync_each_page, self.fill_section,
        )) if enabled)
        assigned, failed = _core.layout_rows(
            batch, boxes, canvas, self.rows, {"top": 0, "center": 1, "bottom": 2}[self.anchor],
            {"none": 0, "equal_margins": 1, "center_position": 2}[self.smart_horizontal], flags, self.lane_gap,
        )
        if failed:
            i = failed - 1
            raise _row_overlap(lines[int(assigned[i * 6 + 1])], lines[i])
        result: list[Placement] = []
        for i, line in enumerate(lines):
            _, row, start, end, x, y = assigned[i * 6:i * 6 + 6]
            result.append(Placement(line.id, Vec2(x, y), Lifetime(start, end), int(row)))
        placements = tuple(result)
        validate_placements(lines, placements)
        return placements
