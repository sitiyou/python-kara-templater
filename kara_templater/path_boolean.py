"""Bounded nonzero-fill path booleans using the shared vector engine."""

from typing import Literal

from . import _core
from .geometry import VectorPath, finite
from .path_geometry import GeometryError

type PathBooleanOperation = Literal["intersection", "union", "difference", "xor"]


def path_boolean(
    first: VectorPath,
    second: VectorPath,
    operation: PathBooleanOperation = "intersection",
    *,
    tolerance: float = 0.25,
    max_points: int = 4096,
    max_work: int = 1_000_000,
) -> VectorPath | None:
    """Boolean closed filled paths under nonzero winding, including holes.

    Curves flatten with the declared local tolerance. Polygon crossings split
    the sweep into exact linear strips; shared vertices canonicalize at 1e-9
    path units and collinear cleanup uses 1e-8. Output is stitched into actual
    exterior/hole contours, so stroking does not reveal internal sweep strips.
    max_points bounds combined flattened input and final output; scratch edges
    are limited to 8*max_points. max_work bounds pair tests and sweep work.
    None denotes empty area. Open contours are rejected.
    """
    finite(tolerance)
    if operation not in ("intersection", "union", "difference", "xor"):
        raise ValueError("unknown path boolean operation")
    if (
        tolerance <= 0
        or type(max_points) is not int
        or max_points < 3
        or type(max_work) is not int
        or max_work < 1
    ):
        raise ValueError(
            "path booleans need positive tolerance/work and max_points >= 3"
        )
    kind = ("intersection", "union", "difference", "xor").index(operation)
    try:
        data = _core.path_edit(first, 4 + kind, second=_core._path_bytes(second.contours),
                               arg=tolerance, count=max_work, limit=max_points)
    except ValueError as error:
        raise GeometryError(str(error)) from error
    return _core.decoded_path(data)
