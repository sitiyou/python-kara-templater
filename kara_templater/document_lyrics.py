"""Non-executable lyric projections retaining colors, source ranges and timing."""

from dataclasses import dataclass, replace
from functools import cached_property
from typing import Literal

from . import _core
from .document_text import DocumentText, TextRun, TimedTextSpan


@dataclass(frozen=True)
class LyricMapping:
    """One unchanged text slice from the original decoded text into a component."""

    source_start: int
    source_end: int
    start: int
    end: int


@dataclass(frozen=True)
class RubyText:
    """A reading text view with mappings back to source text and join/break/spill mode.

    Its source indices are local to the reading view.
    """

    source: DocumentText
    mapping: tuple[LyricMapping, ...]
    mode: Literal["join", "break", "spill"] = "join"


@dataclass(frozen=True)
class LyricSegment:
    """One absolute-seconds timing interval and its optional RubyText, retaining source text bounds.

    Repeated timing adds segments without duplicating the body.
    """

    timing: TimedTextSpan
    source_start: int
    source_end: int
    ruby: RubyText | None = None


@dataclass(frozen=True)
class LyricUnit:
    """A decoded body range and its ordered timing segments.

    Ranges count Unicode code points and must later respect shaped cluster
    boundaries. Timed ruby segments describe successive parts of one reading.
    Set repeat=True when each segment times the entire body again.
    """

    start: int
    end: int
    segments: tuple[LyricSegment, ...] = ()
    repeat: bool = False

    @cached_property
    def _checkpoints(self) -> _core._UnitPlan:
        return _core.unit_timing(tuple((s.timing.start, s.timing.end, s.ruby.source.text if s.ruby else None)
                                       for s in self.segments), self.repeat)

    def _span(self, index: int, end: float) -> TimedTextSpan:
        source = self.segments[index].timing
        return source if source.end == end else replace(source, end=end)

    def _body_timing(self) -> tuple[TimedTextSpan, ...]:
        """Successive timed ruby shares one body sweep, including intervening rests."""
        if len(self.segments) < 2:
            return tuple(s.timing for s in self.segments)
        return tuple(self._span(i, end) for i, end in self._checkpoints["spans"])

    def _body_parts(self, *, reading_units: bool = False) -> tuple[tuple[TimedTextSpan, float, float], ...]:
        """Split a merged body sweep by checkpoints or by visible reading characters."""
        if len(self.segments) < 2:
            return tuple((s.timing, 0., 1.) for s in self.segments)
        parts = self._checkpoints["readings" if reading_units else "checkpoints"]
        return tuple((self._span(i, end), a, b) for i, end, a, b in parts)


@dataclass(frozen=True)
class DocumentLyrics:
    """A decoded body/ruby projection with source mappings and ordered lyric units.

    Original DocumentText remains available for diagnostics and round trips.
    """

    source: DocumentText
    body: DocumentText
    mapping: tuple[LyricMapping, ...]
    units: tuple[LyricUnit, ...]

    def _reverse_timing(self) -> "DocumentLyrics":
        """Assign authored time windows to body units in reverse spatial order."""
        clocks = _core.reverse_units(tuple((unit.end > unit.start, unit.repeat, tuple(
            (s.timing.start, s.timing.end, s.ruby.source.text if s.ruby else None) for s in unit.segments
        )) for unit in self.units))
        units = []
        for unit, windows in zip(self.units, clocks, strict=True):
            segments = unit.segments
            if len(windows) != len(segments):
                segments = (replace(segments[0], source_end=segments[-1].source_end),)
            units.append(replace(unit, segments=tuple(
                replace(s, timing=replace(s.timing, start=start, end=end), ruby=None)
                for s, (start, end) in zip(segments, windows, strict=True)
            )))
        return replace(self, units=tuple(units))


def _slice(
    source: DocumentText, start: int, end: int, offset: int = 0
) -> tuple[TextRun, ...]:
    return tuple(
        TextRun(
            run.text[max(start, run.start) - run.start : min(end, run.end) - run.start],
            max(start, run.start) - start + offset,
            min(end, run.end) - start + offset,
            run.appearance,
        )
        for run in source.runs
        if run.start < end and run.end > start
    )


def parse_document_lyrics(source: DocumentText, *, start: float, ruby_layout: bool = True) -> DocumentLyrics:
    """Project text|ruby and # continuations; all timing times remain absolute.

    Syntax is recognized within each explicit karaoke interval. Untimed text is
    preserved, but ruby/continuation syntax requires a karaoke time tag. Body
    and ruby views retain the original tokens for provenance, not serialization.
    """
    source.require_supported()
    plan = _core.lyric_projection(source, start, ruby_layout)
    mapping = tuple(LyricMapping(*piece) for piece in plan["slices"] if piece[0] < piece[1])
    runs = tuple(run for a, b, offset, _ in plan["slices"] for run in _slice(source, a, b, offset))
    cues = tuple(replace(cue, offset=offset) for cue, offset in zip(source.cues, plan["cues"], strict=True))
    body = replace(source, runs=runs, timing=(), cues=cues)
    units = []
    for first, last, parts in plan["units"]:
        segments = []
        for (index, a, b, begin, end), reading in parts:
            ruby = None
            if reading is not None:
                lo, hi, mode = reading
                ruby = RubyText(
                    replace(source, runs=_slice(source, lo, hi), timing=(), cues=()),
                    (LyricMapping(lo, hi, 0, hi - lo),), mode,
                )
            span = TimedTextSpan(first, last, begin, end, source.timing[index].kind)
            segments.append(LyricSegment(span, a, b, ruby))
        units.append(LyricUnit(first, last, tuple(segments)))
    return DocumentLyrics(source, body, mapping, tuple(units))
