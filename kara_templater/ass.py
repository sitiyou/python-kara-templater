from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path
from typing import TYPE_CHECKING

from . import _core

if TYPE_CHECKING:
    from .document_lyrics import DocumentLyrics
    from .document_text import DocumentText
    from .lyrics.tracks import LyricSource


class Record(dict[str, object]):
    """Script metadata with attribute access to keys such as res_x and res_y."""

    res_x: int
    res_y: int

    def __getattr__(self, name: str) -> object:
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error

    def __setattr__(self, name: str, value: object) -> None:
        self[name] = value


STYLE_FORMAT, EVENT_FORMAT = _core.ass_formats()


def parse_time(value: str) -> int:
    return int(_core.ass_clock(value))


def format_time(value: float) -> str:
    return _core.ass_clock(str(int(value)), format_time=True)


@dataclass
class Style:
    """An ASS style with typed font/layout fields and preserved raw style columns.

    Font scales are percentages, alignment uses ASS 1 through 9, and sizes/margins
    use script pixels.
    """

    name: str = "Default"
    fontname: str = "Arial"
    fontsize: float = 20
    bold: bool = False
    italic: bool = False
    scale_x: float = 100
    scale_y: float = 100
    spacing: float = 0
    encoding: int = 1
    align: int = 2
    margin_l: int = 10
    margin_r: int = 10
    margin_v: int = 10
    outline: float = 2
    shadow: float = 2
    fields: dict[str, str] = field(default_factory=dict, repr=False)

    def serialize(self) -> str:
        """Serialize this ASS style while preserving extra fields and updating typed values."""
        return _core.serialize_ass([_record(self)])


@dataclass
class Line:
    """An ASS Dialogue or Comment event with millisecond start/end times and preserved extra fields.

    Actor, effect, margins, layer, and source style remain distinct event
    attributes.
    """

    text: str = ""
    start_time: float = 0
    end_time: float = 0
    style: str = "Default"
    actor: str = ""
    layer: int = 0
    margin_l: int = 0
    margin_r: int = 0
    margin_v: int = 0
    effect: str = ""
    comment: bool = False
    fields: dict[str, str] = field(default_factory=dict, repr=False)

    def serialize(self) -> str:
        """Serialize this Dialogue or Comment in its preserved event field order."""
        return _core.serialize_ass([_record(self)])


def _record(record: Style | Line) -> _core.AssRecord:
    # JSON has neither arbitrary precision integers nor nonfinite floats.
    # Keep their exact spellings before handing the fields to Rust.
    def scalar(value: object) -> object:
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            return str(value) if value.bit_length() > 63 else value
        if isinstance(value, float):
            return value if isfinite(value) else str(value)
        return str(value)

    fields = record.fields
    values = {k: scalar(v) for k, v in vars(record).items() if k != "fields"}
    # An application can bind an extra ASS column with a class attribute.
    for name in fields:
        key = name.lower()
        if key not in values and hasattr(record, key):
            values[key] = scalar(getattr(record, key))
    if isinstance(record, Style):
        kind = "style"
    else:
        kind = "comment" if record.comment else "dialogue"
    return kind, list(fields.items()), values


def _wire_record(record: str | Style | Line) -> _core.AssRecord:
    if isinstance(record, str):
        return record
    if type(record) in (Style, Line) and "serialize" not in vars(record):
        return _record(record)
    return record.serialize()


def number[T](value: T) -> T | int:
    return int(value) if isinstance(value, float) and value.is_integer() else value


@dataclass
class Document:
    """An ordered ASS record collection with optional structured lyric sources.

    Load/parse preserve source content without executing code; create builds a new
    script, and save/dumps serialize standard ASS.
    """

    records: list[str | Style | Line]
    meta: Record
    lyric_sources: tuple[LyricSource, ...] = ()
    bpm: float | None = None
    _imported: bool = field(default=False, init=False, repr=False, compare=False)

    @classmethod
    def create(
        cls,
        *,
        width: int = 1280,
        height: int = 720,
        styles: tuple[Style, ...] = (),
        lyric_sources: tuple[LyricSource, ...] = (),
        bpm: float | None = None,
    ) -> Document:
        """Create standard ASS with raw RGB colors for code-authored scenes.

        YCbCr Matrix: None prevents playback color-matrix reinterpretation of
        authored RGB values. Parsing existing ASS retains its original metadata.
        Lyric sources and BPM are in-memory inputs for build_lyric_scene.
        """
        if any(type(value) is not int or value <= 0 for value in (width, height)):
            raise ValueError("document dimensions must be positive integers")
        if len({style.name for style in styles}) != len(styles):
            raise ValueError("duplicate document style names")
        document = cls.parse(_core.create_ass(width, height, [_wire_record(style) for style in styles]))
        document._imported = False
        document.lyric_sources = lyric_sources
        document.bpm = bpm
        return document

    @classmethod
    def parse(cls, text: str) -> Document:
        """Parse ASS text into ordered records and script metadata."""
        parsed = _core.parse_ass(text)
        meta = Record(parsed["meta"])
        records: list[str | Style | Line] = []
        for record in parsed["records"]:
            if isinstance(record, str):
                records.append(record)
                continue
            kind, fields, values = record
            records.append(Style(fields=fields, **values) if kind == "style" else Line(fields=fields, **values))
        document = cls(records, meta)
        document._imported = True
        return document

    @classmethod
    def load(cls, path: str | Path) -> Document:
        """Read an ASS file and parse its records, preserving source fields and unknown sections."""
        return cls.parse(Path(path).read_text(encoding="utf-8-sig"))

    @property
    def styles(self) -> dict[str, Style]:
        """Return the current style-name mapping from ordered Style records."""
        return {x.name: x for x in self.records if isinstance(x, Style)}

    def _lyric_styles(self) -> dict[str, Style]:
        if not self._imported:
            return self.styles
        return {"Default": Style(fontname="sans-serif")}

    @property
    def lines(self) -> list[Line]:
        """Return Dialogue and Comment records in source order."""
        return [x for x in self.records if isinstance(x, Line)]

    def dumps(self) -> str:
        """Serialize the current records and preserved fields as standard ASS text."""
        return _core.serialize_ass([_wire_record(r) for r in self.records], newline=True)

    def save(self, path: str | Path) -> None:
        """Serialize ASS to the requested file using UTF-8 with a byte-order mark."""
        Path(path).write_text(self.dumps(), encoding="utf-8-sig")

    def lyrics_at(self, record_index: int) -> DocumentLyrics:
        """Read body, ruby and timing. Imported events use template-owned appearance."""
        from .document_lyrics import parse_document_lyrics
        from .document_text import _read_document_text

        source = (
            _read_document_text(self, record_index, self._lyric_styles(), " ", lyrics_only=True)
            if self._imported else self.text_at(record_index)
        )
        record = self.records[record_index]
        assert isinstance(record, Line)
        return parse_document_lyrics(source, start=record.start_time / 1000, ruby_layout=not self._imported)

    def text_at(self, record_index: int) -> DocumentText:
        """Read typed text semantics without changing records."""
        from .document_text import read_document_text

        return read_document_text(self, record_index)
