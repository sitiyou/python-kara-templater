"""Desktop font registration and explicit portable font sources."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import _core


@dataclass(frozen=True, slots=True)
class FontSource:
    """Explicit OpenType font bytes (plus optional TTC collection index)."""

    data: bytes
    index: int = 0

    @classmethod
    def load(cls, path: str | Path, *, index: int = 0) -> FontSource:
        """Read an OpenType font file from disk."""
        return cls(Path(path).read_bytes(), index=index)


def load_font(source: str | Path | bytes) -> str:
    """Register a custom TTF/OTF/TTC/WOFF1 font in the desktop font registry.

    Registered fonts take priority over system fonts whenever a Track or TextDraw
    resolves a font by family name. Returns the registered family name.
    """
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    return _core.system_add_font(data)


def resolve_font(
    family: str, *, bold: bool = False, italic: bool = False, codepoint: int = 0
) -> dict[str, object]:
    """Inspect the selected desktop face. `match` identifies a family, alias, generic or fallback."""
    return _core.system_primary_face(family, bold=bold, italic=italic, codepoint=codepoint)
