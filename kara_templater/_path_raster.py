"""Rasterize drawing coverage for Hook and the ASS preview."""

from . import _core
from ._native_types import RasterImage
from .geometry import Vec2, VectorPath
from .scene import SceneCompileError
from .scene_animation import VisualState

STROKE_FACE = 5


def cutout_border(state: VisualState, filled: bool) -> bool:
    # libass removes fill coverage from the border when either karaoke fill
    # color is translucent. Fully opaque text uses a solid backing instead.
    return filled and state.border > 0 and round((1 - state.opacity * state.face_opacity) * 255) != 0


def path_coverage(
    path: VectorPath, state: VisualState, filled: bool, pixel_budget: int, object_id: str, *,
    sweep: Vec2 | None = None, shaded: bool = False, keep_face: bool = False,
    solid_backing: bool = False,
) -> tuple[RasterImage, ...]:
    shadow = state.shadow
    flags = (int(filled) | int(cutout_border(state, filled)) << 1 | int(bool(shadow.x or shadow.y)) << 2
             | int(solid_backing) << 3 | int(keep_face) << 4 | int(sweep is not None) << 5 | int(shaded) << 6)
    try:
        planes = _core.path_paint(path.contours, state.border, state.blur, flags,
                                  sweep.x if sweep else 0, sweep.y if sweep else 0, pixel_budget)
    except ValueError as exc:
        if str(exc) == "glyph raster pixel budget exceeded":
            raise SceneCompileError("GPU glyph raster pixel budget exceeded", object_id=object_id) from exc
        raise
    return tuple((x + (round(shadow.x) if kind == 2 else 0), y + (round(shadow.y) if kind == 2 else 0),
                  w, h, kind, 0 if kind == 4 or (kind == STROKE_FACE and data == b"\0") else 0xffffff00, data)
                 for x, y, w, h, kind, data in planes)
