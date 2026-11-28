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
def round_stroke(
    width: int, height: int, radius: float, contours: list[list[tuple[float, ...]]], /
) -> bytes: ...

def hook_tile_index(
    groups: list[tuple[int, bytes]],
    width: int, height: int, tile_size: int, offset: int, max_tile: int,
    frame_budget: int, start: float, stop: float, /,
) -> tuple[bytes, int, tuple[float, int, int, int] | None]: ...
