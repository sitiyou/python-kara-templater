"""Typed measurements from the scene compiler's fitted lyric layout."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import Any, Literal, NamedTuple

from .track import LyricSpan
from .types import Color, Rect, Vec2


class Interval(NamedTuple):
    """Two absolute scene times in seconds, also accessible as a pair."""

    start: float
    end: float

    @property
    def duration(self) -> float:
        """Elapsed seconds, including any rests between the endpoints."""
        return self.end - self.start

    def at(self, progress: float) -> float:
        """Return the scene time at a fraction of the interval, without clamping."""
        return self.start + self.duration * progress

    def shifted(self, seconds: float) -> Interval:
        """Move both endpoints by the same number of seconds."""
        return Interval(self.start + seconds, self.end + seconds)


@dataclass(frozen=True, slots=True)
class SweepTiming:
    """Absolute seconds when the front enters, crosses the center of, and clears a cell.

    body_range identifies the swept source range within the line. The zero-based
    round and its full time window distinguish repeated passes over that range.
    """

    enter: float
    center: float
    complete: float
    body_range: tuple[int, int]
    round: int
    window: Interval

    @property
    def interval(self) -> Interval:
        """Time from entering this glyph to clearing it, in scene seconds."""
        return Interval(self.enter, self.complete)

    @property
    def duration(self) -> float:
        """Elapsed seconds from entry to completion of this glyph crossing."""
        return self.complete - self.enter


@dataclass(frozen=True, slots=True)
class MeasuredGlyph:
    """One shaped cell in track layout coordinates, with its singing interval in seconds."""

    text: str
    role: Literal["body", "ruby"]
    origin: Vec2
    bounds: Rect
    ink: Rect | None
    baseline: float
    local_center: Vec2
    timing: Interval
    body_range: tuple[int, int]
    line: str
    sweeps: tuple[SweepTiming, ...] = ()

    @property
    def body_span(self) -> LyricSpan:
        """Select this shaped body cell, or the complete body unit owning this reading."""
        return LyricSpan(self.line).slice(*self.body_range)


@dataclass(frozen=True, slots=True)
class MeasuredCountIn:
    """Step boundaries in scene seconds for a measured count-in."""

    id: str
    boundaries: tuple[float, ...]

    @property
    def steps(self) -> tuple[Interval, ...]:
        """Return the start and end time of each step."""
        return tuple(Interval(a, b) for a, b in pairwise(self.boundaries))


@dataclass(frozen=True, slots=True)
class MeasuredSyllable:
    """A body unit's bounds and note windows, in track pixels and scene seconds."""

    index: int
    body_range: tuple[int, int]
    bounds: Rect
    segments: tuple[Interval, ...]

    @property
    def timing(self) -> Interval:
        """The envelope of the note windows, including any rests between them."""
        return Interval(min(start for start, _ in self.segments), max(end for _, end in self.segments))


@dataclass(frozen=True, slots=True)
class MeasuredCueClip:
    """A clip key in the cue part's coordinates and elapsed seconds.

    A negative extent lets a swept edge start beyond the element.
    """

    time: float
    origin: Vec2
    extent: Vec2


@dataclass(frozen=True, slots=True)
class MeasuredCuePart:
    """One cue element with bounds relative to the cue and its lifetime in scene seconds."""

    bounds: Rect
    lifetime: Interval
    after: bool
    kind: Literal["bar", "icon", "path", "label", "shine"]
    name: str | None
    clip: tuple[MeasuredCueClip, ...]

    @classmethod
    def _from_wire(cls, data: dict[str, Any]) -> MeasuredCuePart:
        symbol = data["symbol"]
        if isinstance(symbol, str):
            kind, name = symbol, None
        else:
            (kind, value), = symbol.items()
            name = value[0] if kind == "label" else value if kind in ("icon", "path") else None
        return cls(
            Rect(*data["rect"]), Interval(*data["lifetime"]), data["after"], kind, name,
            tuple(MeasuredCueClip(time, Vec2(x, y), Vec2(w, h))
                  for time, (x, y, w, h) in data.get("clip", ())),
        )


@dataclass(frozen=True, slots=True)
class MeasuredCue:
    """A count-in with measured timing and visual elements.

    Position is relative to the lyric origin when attached and in track
    layout coordinates for an independent cue.
    """

    id: str
    position: Vec2
    size: Vec2
    lifetime: Interval
    countdown_start: float
    inline: bool
    attached: bool
    border: float
    after: Color | None
    flash_count: int
    parts: tuple[MeasuredCuePart, ...]

    @classmethod
    def _from_wire(cls, data: dict[str, Any]) -> MeasuredCue:
        rgba = data["after"]
        after = None if rgba is None else Color(rgba >> 24, (rgba >> 16) & 255, (rgba >> 8) & 255, 255 - (rgba & 255))
        return cls(
            data["id"], Vec2(*data["position"]), Vec2(*data["size"]), Interval(*data["lifetime"]),
            data["countdownStart"], data["inline"], data["attached"], data["border"],
            after, len(data["flashes"]), tuple(MeasuredCuePart._from_wire(part) for part in data["parts"]),
        )


@dataclass(frozen=True, slots=True)
class LineRef:
    """A displayed instance of a source line on a named track."""

    track: str
    line: str

    def __post_init__(self) -> None:
        if not isinstance(self.track, str) or not self.track.strip():
            raise ValueError("line reference needs a nonblank track ID")
        if not isinstance(self.line, str) or not self.line:
            raise ValueError("line reference needs a source line ID")


@dataclass(frozen=True, slots=True)
class MeasuredLine:
    """The full lyric's geometry, singing interval, and fitted display window."""

    id: str
    chapter: str | None
    row: int | None
    origin: Vec2
    bounds: Rect
    em_size: float
    timing: Interval
    display: Interval
    count_ins: tuple[MeasuredCountIn, ...]
    track: str | None
    source_timing: Interval
    source_record: int
    cues: tuple[MeasuredCue, ...]
    syllables: tuple[MeasuredSyllable, ...]

    @property
    def ref(self) -> LineRef | None:
        """Return a stable cross-track reference when this line's track has an ID."""
        return LineRef(self.track, self.id) if self.track is not None else None

    @classmethod
    def _from_wire(cls, data: dict[str, Any]) -> MeasuredLine:
        return cls(
            id=data["id"], chapter=data["chapter"], row=data["row"], origin=Vec2(*data["origin"]),
            bounds=Rect(*data["bounds"]), em_size=data["emSize"], timing=Interval(*data["timing"]),
            display=Interval(*data["display"]), track=data["track"],
            source_timing=Interval(*data["sourceTiming"]), source_record=data["sourceRecord"],
            count_ins=tuple(MeasuredCountIn(cue["id"], tuple(cue["boundaries"])) for cue in data["countIns"]),
            cues=tuple(MeasuredCue._from_wire(cue) for cue in data.get("cues", ())),
            syllables=tuple(
                MeasuredSyllable(unit["index"], tuple(unit["bodyRange"]), Rect(*unit["bounds"]),
                                 tuple(Interval(start, end) for start, end in unit["segments"]))
                for unit in data.get("syllables", ())
            ),
        )


@dataclass(frozen=True, slots=True)
class MeasuredSpan:
    """Geometry and clocks of the selected body and reading cells after row placement."""

    bounds: Rect
    timing: Interval
    glyphs: tuple[MeasuredGlyph, ...]
    line: MeasuredLine

    @property
    def display(self) -> Interval:
        """Return the selected line's fitted display window in scene seconds."""
        return self.line.display

    @property
    def body(self) -> tuple[MeasuredGlyph, ...]:
        """Selected body cells in logical order."""
        return tuple(glyph for glyph in self.glyphs if glyph.role == "body")

    @property
    def ruby(self) -> tuple[MeasuredGlyph, ...]:
        """Selected reading cells in lyric unit and segment order."""
        return tuple(glyph for glyph in self.glyphs if glyph.role == "ruby")

    def body_ink_bounds(self) -> Rect:
        """Enclose the selected body ink, excluding readings and cells with no ink.

        Raise ValueError if the selection contains no visible body ink.
        """
        boxes = [cell.ink for cell in self.glyphs if cell.role == "body" and cell.ink is not None]
        if not boxes:
            raise ValueError("measurement has no visible body ink")
        left = min(box.left for box in boxes)
        top = min(box.top for box in boxes)
        return Rect(
            left, top,
            max(box.right for box in boxes) - left,
            max(box.bottom for box in boxes) - top,
        )

    def readings_for(self, cell: MeasuredGlyph) -> tuple[MeasuredGlyph, ...]:
        """Return selected readings whose source unit overlaps this measured body cell."""
        if cell.role != "body" or cell not in self.body:
            raise ValueError("readings_for needs a body cell from this selection")
        start, end = cell.body_range
        return tuple(
            g for g in self.ruby if g.body_range[0] < end and start < g.body_range[1]
        )

    @classmethod
    def _from_wire(cls, data: dict[str, Any]) -> MeasuredSpan:
        line = MeasuredLine._from_wire(data["line"])
        cells = tuple(
            MeasuredGlyph(
                cell["text"],
                cell["role"],
                Vec2(*cell["origin"]),
                Rect(*cell["bounds"]),
                Rect(*cell["ink"]) if cell["ink"] is not None else None,
                cell["baseline"],
                Vec2(*cell["localCenter"]),
                Interval(*cell["timing"]),
                (cell["bodyRange"][0], cell["bodyRange"][1]),
                line.id,
                tuple(
                    SweepTiming(
                        *hit["times"], body_range=tuple(hit["range"]),
                        round=hit["round"], window=Interval(*hit["window"]),
                    )
                    for hit in (cell["sweeps"] or ())
                ),
            )
            for cell in data["glyphs"]
        )
        return cls(
            Rect(*data["bounds"]),
            Interval(*data["timing"]),
            cells,
            line,
        )


@dataclass(frozen=True, slots=True)
class LayoutTransform:
    """An affine transform from a track's base layout to the canvas."""

    x_axis: Vec2
    y_axis: Vec2
    translation: Vec2

    def point(self, position: Vec2) -> Vec2:
        """Project a point in track layout coordinates to the canvas."""
        return self.x_axis * position.x + self.y_axis * position.y + self.translation


@dataclass(frozen=True, slots=True)
class LayoutHandoff:
    """The time window for an automatic morph between two source lines."""

    source: str
    target: str
    window: Interval


@dataclass(frozen=True, slots=True)
class LayoutLineLocation:
    """A line instance identified by its source ID and track in the scene tree."""

    track_path: tuple[int, ...]
    track: str | None
    line: str

    @property
    def ref(self) -> LineRef | None:
        """Return a stable reference when the track has an ID."""
        return LineRef(self.track, self.line) if self.track is not None else None

    @classmethod
    def _from_wire(cls, data: dict[str, Any]) -> LayoutLineLocation:
        return cls(tuple(data["trackPath"]), data.get("track"), data["line"])


@dataclass(frozen=True, slots=True)
class LayoutConflict:
    """Two lyric instances that require the same space at the same time."""

    previous: LayoutLineLocation
    next: LayoutLineLocation
    window: Interval


@dataclass(frozen=True, slots=True)
class LayoutTrack:
    """A track in painter order with local measurements and canvas placement.

    `transform` maps to the canvas when the enclosing groups have a fixed
    placement. It is None for spatially animated or glyph-anchored groups.

    `body_size_hint` estimates a nominal em in local track pixels from the
    selected lines' text bounds and allocated regions, including row spacing and
    margins. It is None if no selected line has a measurable fit.
    """

    path: tuple[int, ...]
    id: str | None
    width: int
    height: int
    transform: LayoutTransform | None
    visible: tuple[float, float | None]
    lines: tuple[MeasuredLine, ...]
    morphs: tuple[LayoutHandoff, ...]
    body_size_hint: float | None

    @classmethod
    def _from_wire(cls, data: dict[str, Any]) -> LayoutTrack:
        transform = None
        if data["transform"] is not None:
            a, b, c, d, x, y = data["transform"]
            transform = LayoutTransform(Vec2(a, b), Vec2(c, d), Vec2(x, y))
        return cls(
            tuple(data["path"]), data.get("id"), data["width"], data["height"], transform,
            tuple(data["visible"]), tuple(MeasuredLine._from_wire(line) for line in data["lines"]),
            tuple(LayoutHandoff(m["source"], m["target"], Interval(*m["window"])) for m in data.get("morphs", ())),
            data["bodySizeHint"],
        )


@dataclass(frozen=True, slots=True)
class LayoutReport:
    """Fitted lyric tracks and unresolved cross-track conflicts for a scene."""

    tracks: tuple[LayoutTrack, ...]
    conflicts: tuple[LayoutConflict, ...]

    @classmethod
    def _from_wire(cls, data: dict[str, Any]) -> LayoutReport:
        return cls(
            tuple(LayoutTrack._from_wire(track) for track in data["tracks"]),
            tuple(
                LayoutConflict(LayoutLineLocation._from_wire(item["previous"]),
                               LayoutLineLocation._from_wire(item["next"]), Interval(*item["window"]))
                for item in data["conflicts"]
            ),
        )
