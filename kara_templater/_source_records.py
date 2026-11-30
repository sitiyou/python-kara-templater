"""Read source records and recognize this project's generated ASS events."""

from dataclasses import replace
from urllib.parse import quote

from . import _core
from .ass import Line, Style
from .scene import SceneCompileError


def strip_generated_records(
    records: list[str | Style | Line],
    prefix: str,
    replace_records: set[int],
) -> list[str | Style | Line]:
    """Strip owned output pairs before any importer removes their Dialogue."""
    kinds = bytearray(len(records))
    generated = False
    for i, record in enumerate(records):
        if isinstance(record, Line):
            if record.effect.startswith(prefix):
                generated = True
                kinds[i] = (3 if not record.comment else
                            4 if record.text == "kara native event follows" else 2)
            elif not record.comment:
                kinds[i] = 1
    try:
        retained = _core.retained_records(bytes(kinds)) if generated else None
    except ValueError as exc:
        raise SceneCompileError(str(exc)) from exc
    return [
        replace(record, comment=True) if i in replace_records and isinstance(record, Line) else record
        for i, record in enumerate(records) if retained is None or retained[i]
    ]


SOURCE_PREFIX = "karaoke:source:v1:"
GENERATED_PREFIX = "kara:scene:v1:"


def generated_prefix(owner: str) -> str:
    return GENERATED_PREFIX + quote(owner, safe="") + ":"


def source_prefix(owner: str) -> str:
    return SOURCE_PREFIX + quote(owner, safe="") + ":"


def write_source_marker(owner: str, source_id: str, effect: str) -> str:
    return source_prefix(owner) + quote(source_id, safe="") + ":" + quote(effect, safe="")

