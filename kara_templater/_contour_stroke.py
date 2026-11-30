"""Round shader strokes on the shaped glyph's contour in local coordinates."""

from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files

from . import _core
from .geometry import VectorPath
from .paint_fields import ShaderPaint
from .path_geometry import GeometryError

_SOURCE = files("kara_templater.lyrics").joinpath("contour_stroke.glsl").read_text(encoding="utf-8")


@dataclass(frozen=True)
class ContourStroke(ShaderPaint):
    bounds: tuple[int, int, int, int] = (0, 0, 0, 0)


@lru_cache(maxsize=512)
def contour_stroke(path: VectorPath, radius: float) -> ContourStroke:
    bounds, data = contour_grid(path, radius + 1)
    return ContourStroke(_SOURCE, data, bounds=bounds)


def contour_grid(
    path: VectorPath, pad: float
) -> tuple[tuple[int, int, int, int], tuple[float, ...]]:
    """Index flattened contour segments by local pixel cells."""
    try:
        data = _core.vector_path(path.contours, 2, pad)
    except ValueError as error:
        raise GeometryError(str(error)) from error
    x, y, width, height = data[:4]
    return (int(x), int(y), int(width), int(height)), tuple(data[4:])
