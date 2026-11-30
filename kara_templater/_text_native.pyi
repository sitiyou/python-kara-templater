"""Types for the native text metrics extension (native/metrics.cpp)."""

from ._native_types import Outline as Outline
from ._native_types import Point as Point

def text_extents(
    font: str,
    size: float,
    bold: int,
    italic: int,
    scale_x: float,
    scale_y: float,
    spacing: float,
    encoding: int,
    text: str,
    placement_x: float = 0,
    palt: bool = False,
    outline: float = 0,
    /,
) -> tuple[float, float, float, float]: ...
def text_shape(
    font: str,
    size: float,
    bold: int,
    italic: int,
    scale_x: float,
    scale_y: float,
    spacing: float,
    encoding: int,
    text: str,
    placement_x: float = 0,
    palt: bool = False,
    /,
) -> tuple[float, float, float, float, list[Outline]]: ...
def add_font(name: str, data: bytes, /) -> str: ...
def fallback_selectors(family: str, bold: bool, italic: bool, codepoints: list[int], /) -> dict[int, int]: ...
def primary_face(family: str, bold: bool, italic: bool, codepoint: int, /) -> tuple[str | bytes, int, str, str]: ...

def copy_scene_fields(source: object, names: tuple[str, ...], changes: dict[str, object], /) -> dict[str, object]: ...
