"""Bounded curve subdivision, length queries, strokes and explicit morphing."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from struct import Struct, iter_unpack, unpack, unpack_from

from . import _core
from .geometry import (
    Box,
    Contour,
    Vec2,
    VectorPath,
    finite,
)


class GeometryError(ValueError):
    """A geometric operation cannot satisfy its declared topology or budget."""


def _point_budget(value: int) -> None:
    if type(value) is not int or value < 2:
        raise ValueError("geometry point budget must be an integer >= 2")


_POINT = Struct("<dd")


def _points(data: bytes) -> tuple[Vec2, ...]:
    return tuple(Vec2(x, y) for x, y in iter_unpack("<dd", data))


def _coordinates(points: tuple[Vec2, ...]) -> bytes:
    return b"".join(_POINT.pack(p.x, p.y) for p in points)


@dataclass(frozen=True)
class Polyline:
    """A finite sequence of points supporting cumulative distance, interpolation, prefixes, and resampling.

    It is the explicit flattened representation used by path algorithms.
    """

    points: tuple[Vec2, ...]

    def __post_init__(self) -> None:
        if not self.points:
            raise ValueError("polyline requires a point")

    @cached_property
    def _coordinates(self) -> bytes:
        return _coordinates(self.points)

    @cached_property
    def _measured(self) -> bytes:
        return _core.polyline(self._coordinates, 0)

    @cached_property
    def distances(self) -> tuple[float, ...]:
        """Cumulative flattened distance at every point, starting from zero."""
        return tuple(float(d) for _, _, d in iter_unpack("<3d", self._measured))

    @property
    def length(self) -> float:
        """The total cumulative length of the flattened point sequence."""
        return float(unpack_from("<d", self._measured, -8)[0])

    def point(self, progress: float) -> Vec2:
        """Return the point at normalized distance along the polyline."""
        finite(progress)
        return Vec2(*_POINT.unpack(_core.polyline(self._measured, 1, progress)))

    def prefix(self, progress: float) -> Polyline:
        """Return the polyline prefix through a normalized distance, including its interpolated final point."""
        finite(progress)
        progress = min(1, max(0, progress))
        if progress == 1:
            return self
        return Polyline(_points(_core.polyline(self._measured, 2, 0., progress)))

    def slice(self, start: float, end: float) -> Polyline:
        """Return a normalized arc-length interval, clamped to the path ends.

        Reversed intervals raise ValueError; an empty interval contains one point.
        Interpolated endpoints retain interior vertices without resampling.
        """
        finite(start, end)
        return Polyline(_points(_core.polyline(self._measured, 3, start, end)))

    def resample(self, count: int) -> Polyline:
        """Return evenly spaced samples along the flattened path distance."""
        _point_budget(count)
        return Polyline(_points(_core.polyline(self._measured, 4, count=count)))

    @property
    def signed_area(self) -> float:
        """Compute the signed polygon area of this point sequence."""
        return float(unpack("<d", _core.polyline(self._coordinates, 5))[0])


def flatten(
    contour: Contour, *, tolerance: float = 0.25, max_points: int = 4096
) -> Polyline:
    """Adaptive de Casteljau subdivision; tolerance is in local path units.

    Flatness bounds the control polygon's distance to its chord. This is not
    an arc-length error bound, and later object scaling magnifies the distance.
    """
    finite(tolerance)
    _point_budget(max_points)
    if tolerance <= 0:
        raise ValueError("curve tolerance must be positive")
    try:
        coords = _core.vector_path((contour,), 1, tolerance, max_points)
    except ValueError as error:
        raise GeometryError(str(error)) from error
    return Polyline(tuple(Vec2(x, y) for x, y in zip(coords[::2], coords[1::2], strict=True)))


def stroke(
    line: Polyline, width: float, *, max_points: int = 4096
) -> VectorPath | None:
    """Fill an open polyline with bevel joins and butt caps; empty length is invisible."""
    finite(width)
    _point_budget(max_points)
    if width <= 0:
        raise ValueError("stroke width must be positive")
    try:
        outline = _points(_core.polyline(line._coordinates, 6, width, count=max_points))
    except ValueError as error:
        raise GeometryError(str(error)) from error
    return VectorPath.polygon(*outline) if outline else None


def resample_path(
    path: VectorPath,
    points_per_contour: int,
    *,
    tolerance: float = 0.25,
    max_points: int = 4096,
) -> VectorPath:
    """Explicit correspondence preparation; contour order and winding are retained."""
    _point_budget(points_per_contour)
    if points_per_contour < 3 and any(c.closed for c in path.contours):
        raise ValueError("closed contours need at least three samples")
    _point_budget(max_points)
    if len(path.contours) * points_per_contour > max_points:
        raise GeometryError("resampling point budget exceeded")
    finite(tolerance)
    if tolerance <= 0:
        raise ValueError("curve tolerance must be positive")
    try:
        result = _core.decoded_path(_core.path_edit(path, 1, arg=tolerance, count=points_per_contour, limit=max_points))
    except ValueError as error:
        raise GeometryError(str(error)) from error
    assert result is not None
    return result


def morph(source: VectorPath, target: VectorPath, progress: float) -> VectorPath:
    """Interpolate explicitly paired contours and vertices, including hole winding.

    This is not automatic glyph matching. Even valid endpoint correspondence can
    self-intersect between endpoints; authors must preview their chosen mapping.
    """
    finite(progress)
    try:
        result = _core.decoded_path(_core.path_edit(source, 2, second=_core._path_bytes(target.contours), arg=progress))
    except ValueError as error:
        raise GeometryError(str(error)) from error
    assert result is not None
    return result


def intersect_convex(
    path: VectorPath,
    boundary: tuple[Vec2, ...],
    *,
    tolerance: float = 0.25,
    max_points: int = 4096,
) -> VectorPath | None:
    """Intersect filled contours with a convex polygon, retaining hole winding.

    Curves are flattened explicitly. This is a bounded intersection operation,
    not a general union/difference engine for arbitrary self-intersecting paths.
    """
    _point_budget(max_points)
    if len(boundary) < 3 or len(boundary) > max_points:
        raise GeometryError("clip polygon needs 3..max_points vertices")

    finite(tolerance)
    if tolerance <= 0:
        raise ValueError("curve tolerance must be positive")
    try:
        return _core.decoded_path(_core.path_edit(path, 3, second=_coordinates(boundary), arg=tolerance, limit=max_points))
    except ValueError as error:
        raise GeometryError(str(error)) from error


def path_bounds(path: VectorPath) -> Box:
    """Conservative control-point bounds, before appearance and transforms."""
    x, y, width, height = _core.vector_path(path.contours, 0)
    return Box(x, y, width, height)
