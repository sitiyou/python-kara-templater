"""Read-only ASS document parser and structured lyric source models."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from . import _core
from .types import DEFAULT_LYRIC_SIZE


@dataclass(frozen=True, slots=True)
class AssStyle:
    """Read-only ASS `[V4+ Styles]` entry."""

    name: str
    fontname: str
    fontsize: float
    bold: bool = False
    italic: bool = False
    outline: float = 0.0
    shadow: float = 0.0
    alignment: int = 2
    margin_l: int = 0
    margin_r: int = 0
    margin_v: int = 0


@dataclass(frozen=True, slots=True)
class AssEvent:
    """Read-only ASS `[Events]` line."""

    index: int
    kind: str
    layer: int
    start: float
    end: float
    style: str
    actor: str
    effect: str
    text: str
    record_index: int | None = None


@dataclass(frozen=True, slots=True)
class LyricSegment:
    """One timed segment inside a structured lyric unit, with optional ruby reading."""

    start: float
    end: float
    reading: str | None = None
    mode: str = "join"

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        out: dict[str, object] = {"time": [self.start, self.end]}
        if self.reading is not None:
            out["reading"] = self.reading
            out["mode"] = self.mode
        return out


@dataclass(frozen=True, slots=True)
class LyricUnit:
    """Character slice `[start, end)` of a structured lyric line with timed segments."""

    start: int
    end: int
    segments: tuple[LyricSegment, ...]
    repeat: bool = False

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        return {
            "range": [self.start, self.end],
            "repeat": self.repeat,
            "segments": [seg.to_portable() for seg in self.segments],
        }


@dataclass(frozen=True, slots=True)
class LyricCue:
    """Cue marker on a structured lyric line with independent placement by default."""

    id: str
    preset: str
    offset: int = 0
    placement: str = "independent"

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        return {
            "id": self.id,
            "preset": self.preset,
            "offset": self.offset,
            "placement": self.placement,
        }


@dataclass(frozen=True, slots=True)
class LyricSource:
    """Programmatic full-precision timed lyric line (no ASS quantization)."""

    id: str
    start: float
    end: float
    text: str
    units: tuple[LyricUnit, ...]
    style: str = "Default"
    actor: str = ""
    effect: str = ""
    chapter: str | None = None
    cues: tuple[LyricCue, ...] = ()

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        return {
            "id": self.id,
            "chapter": self.chapter,
            "display": [self.start, self.end],
            "style": self.style,
            "actor": self.actor,
            "effect": self.effect,
            "text": self.text,
            "units": [u.to_portable() for u in self.units],
            "cues": [c.to_portable() for c in self.cues],
        }


@dataclass(frozen=True, slots=True)
class SourceFilter:
    """Select a subset of events/lines for a Track."""

    styles: tuple[str, ...] = ()
    actors: tuple[str, ...] = ()
    effects: tuple[str, ...] = ()
    chapters: tuple[str, ...] = ()

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        out: dict[str, object] = {}
        if self.styles:
            out["style"] = list(self.styles)
        if self.actors:
            out["actor"] = list(self.actors)
        if self.effects:
            out["effect"] = list(self.effects)
        if self.chapters:
            out["chapter"] = list(self.chapters)
        return out


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, Mapping):
        raw = value.get("float") or value.get("integer")
        if isinstance(raw, str):
            return float(raw)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _as_int(value: object, default: int = 0) -> int:
    return int(round(_as_float(value, float(default))))


def _as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return _as_int(value, 0) != 0


class Document:
    """Read-only ASS document and/or structured lyric source collection."""

    def __init__(
        self,
        *,
        raw_ass: str = "",
        width: int = 1920,
        height: int = 1080,
        styles: Sequence[AssStyle] = (),
        events: Sequence[AssEvent] = (),
        lyric_sources: Sequence[LyricSource] = (),
        bpm: float | None = None,
    ) -> None:
        self.raw_ass = raw_ass
        self.width = width
        self.height = height
        self.styles = tuple(styles)
        self.events = tuple(events)
        self.lyric_sources = tuple(lyric_sources)
        self.bpm = bpm

    @classmethod
    def parse(cls, text: str, *, bpm: float | None = None) -> Document:
        """Parse an ASS document string using the Rust parser."""
        parsed = _core.parse_ass_document(text)
        meta = cast(dict[str, object], parsed.get("meta", {}))
        width = _as_int(meta.get("res_x") or meta.get("playresx"), 1920)
        height = _as_int(meta.get("res_y") or meta.get("playresy"), 1080)

        styles: list[AssStyle] = []
        events: list[AssEvent] = []
        for record_index, entry in enumerate(cast(list[object], parsed.get("records", []))):
            if not isinstance(entry, list) or len(entry) < 3:
                continue
            kind = str(entry[0])
            vals = cast(dict[str, object], entry[2])
            if kind == "style":
                styles.append(
                    AssStyle(
                        name=str(vals.get("name", "Default")),
                        fontname=str(vals.get("fontname", "sans-serif")),
                        fontsize=_as_float(vals.get("fontsize"), DEFAULT_LYRIC_SIZE),
                        bold=_as_bool(vals.get("bold")),
                        italic=_as_bool(vals.get("italic")),
                        outline=_as_float(vals.get("outline"), 0.0),
                        shadow=_as_float(vals.get("shadow"), 0.0),
                        alignment=_as_int(vals.get("alignment"), 2),
                        margin_l=_as_int(vals.get("margin_l"), 0),
                        margin_r=_as_int(vals.get("margin_r"), 0),
                        margin_v=_as_int(vals.get("margin_v"), 0),
                    )
                )
            elif kind in ("dialogue", "comment"):
                events.append(
                    AssEvent(
                        index=len(events),
                        record_index=record_index,
                        kind=kind,
                        layer=_as_int(vals.get("layer"), 0),
                        start=_as_float(vals.get("start_time"), 0.0) / 1000.0,
                        end=_as_float(vals.get("end_time"), 0.0) / 1000.0,
                        style=str(vals.get("style", "Default")),
                        actor=str(vals.get("actor", "")),
                        effect=str(vals.get("effect", "")),
                        text=str(vals.get("text", "")),
                    )
                )

        return cls(
            raw_ass=text,
            width=width,
            height=height,
            styles=styles,
            events=events,
            bpm=bpm,
        )

    @classmethod
    def load(cls, path: str | Path, *, bpm: float | None = None) -> Document:
        """Load and parse an ASS file from disk."""
        return cls.parse(Path(path).read_text(encoding="utf-8-sig"), bpm=bpm)

    @classmethod
    def from_lyrics(
        cls,
        lines: Sequence[LyricSource],
        *,
        width: int = 1920,
        height: int = 1080,
        bpm: float | None = None,
    ) -> Document:
        """Create a document purely from structured in-memory lyric lines."""
        return cls(width=width, height=height, lyric_sources=lines, bpm=bpm)

    def to_portable(self) -> object:
        """Encode the document into the portable_scene track source format."""
        if self.raw_ass and not self.lyric_sources and self.bpm is None:
            return self.raw_ass
        if self.raw_ass:
            out: dict[str, object] = {
                "ass": self.raw_ass,
                "lines": [line.to_portable() for line in self.lyric_sources],
            }
            if self.bpm is not None:
                out["bpm"] = self.bpm
            return out
        out = {
            "width": self.width,
            "height": self.height,
            "lines": [line.to_portable() for line in self.lyric_sources],
        }
        if self.bpm is not None:
            out["bpm"] = self.bpm
        return out
