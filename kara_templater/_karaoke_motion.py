"""Studio-style motion expressed through the existing StateAnimation protocol."""

from dataclasses import dataclass, field, replace
from functools import lru_cache, partial
from math import pow

from ._core import (
    TransitionMotion,
    flash_ink,
    glyph_sample,
    motion_shader,
    stretch_pen,
    transition_copies,
    transition_motions,
)
from .easing import ease_out
from .geometry import Vec2
from .lyric_line import LyricAnimationContext, LyricLine, LyricTarget, _line_x
from .scene_animation import (
    Channel,
    FadeIn,
    FadeOut,
    ShaderMotion,
    Slide,
    StateAnimation,
    Transform,
    VisualState,
    _pose_channels,
    linear_rate,
    smooth_rate,
)
from .scene_evaluation import compose_states

HALO_STROKES = transition_copies("stretch")


class RowSlide(Slide):
    """First-row lyrics slide to the left, subsequent rows to the right."""

    def for_row(self, row: int | None) -> Slide:
        return replace(self, offset=Vec2(-self.offset.x, 0)) if row else self


@dataclass(frozen=True)
class _LyricShaderMotion(ShaderMotion):
    """Geometry ignores paint; the shader multiplies the incoming opacity once."""


    catalog: str = field(default="", compare=False, repr=False)
    # Operation and pivot parameters for the portable conservative pose hull.
    coverage: tuple[int, tuple[float, ...]] | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class ZoomScale:
    """Note attack followed by Studio's fixed 0.30 second release."""

    note: float
    duration: float
    exponent: int

    def __call__(self, progress: float) -> float:
        elapsed = progress * self.duration
        distance = (
            1 - min(1, elapsed / self.note)
            if elapsed <= self.note
            else min(1, (elapsed - self.note) / 0.30)
        )
        return 1 + 0.10 * (1 - pow(distance, self.exponent))


def zoom_pulse(note: float, duration: float, level: int, pivot: Vec2) -> Transform:
    """Grow during the highlight step and release over 0.30 seconds if still visible."""
    return Transform(scale=ZoomScale(note, duration, max(1, level)), pivot=pivot)


_AFFINE_OPACITY: frozenset[Channel] = frozenset({"position", "scale", "rotation", "skew", "opacity"})
_STRETCH_CHANNELS: frozenset[Channel] = frozenset({"position", "scale", "opacity"})


def _sample(program: bytes, parameters: tuple[float, ...], base: VisualState, progress: float) -> VisualState:
    if program == b"stroke_flash":
        alpha, pen = flash_ink(parameters[0], parameters[1], progress)
        return replace(base, opacity=alpha, border=pen)
    if progress == 1 and program in (b"utopia_in", b"tilt_pop"):
        return base
    custom = type(base) is not VisualState
    result = glyph_sample(program, _pose_channels(base), progress, parameters, custom=custom)
    if not custom:
        x, y, sx, sy, kx, ky, rotation, opacity = result
        base = replace(base, position=Vec2(x, y), scale=Vec2(sx, sy), skew=Vec2(kx, ky),
                       rotation=rotation, opacity=opacity)
    else:
        # A subclass can supply its own local basis or normalize the updated state.
        for op, a, b, c, d, angle, alpha, x, y in (result[:9], result[9:]):
            if op == 1:
                base = Transform(offset=Vec2(a, b), scale=Vec2(c, d), rotation=angle,
                                 opacity=alpha, pivot=Vec2(x, y)).sample(base, progress)
            elif op == 2:
                pivot = Vec2(b, c)
                fixed = base.transform.apply(pivot)
                base = replace(base, skew=base.skew + Vec2(0, a))
                base = replace(base, position=base.position + fixed - base.transform.apply(pivot))
            elif op == 3:
                inner = Transform(rotation=a, pivot=Vec2(b, c)).sample(VisualState(), progress)
                world = compose_states(base, inner)
                base = replace(base, position=world.position, scale=world.scale, rotation=world.rotation, skew=world.skew)
    if program == b"stretch_halo":
        base = replace(base, border=stretch_pen(bool(parameters[2]), progress, parameters[3]))
    return base


@lru_cache(maxsize=1024)
def _glyph_motion(
    name: str, parameters: tuple[float, ...], channels: frozenset[Channel],
    coverage: tuple[int, tuple[float, ...]] | None = None,
) -> _LyricShaderMotion:
    return _LyricShaderMotion(partial(_sample, name.encode(), parameters), channels, motion_shader(name),
                              parameters, coverage=coverage, catalog=name)


def glow_transition(entering: bool, pivot: Vec2, *, echo: float | None = None) -> ShaderMotion:
    params = (pivot.x, pivot.y, float(entering))
    offsets = (0,) if echo is None else tuple(sorted((0.0, echo * (1 if entering else 1.9) * 1.6)))
    return _glyph_motion("glow" if echo is None else "glow_echo", params if echo is None else (*params, echo),
                         _STRETCH_CHANNELS, (0, (pivot.x, pivot.y, 1.6, *offsets)))


def stroke_flash(width: float, duration: float) -> ShaderMotion:
    return _glyph_motion("stroke_flash", (width, duration), frozenset({"opacity", "border"}))


def stretch_halo(entering: bool, pivot: Vec2, width: float) -> ShaderMotion:
    return _glyph_motion("stretch_halo", (pivot.x, pivot.y, float(entering), width),
                         _STRETCH_CHANNELS | {"border"}, (0, (pivot.x, pivot.y, 3.2, 0)))


def _spin_flip_program(center: Vec2, entering: bool) -> _LyricShaderMotion:
    params = (center.x, center.y, float(entering))
    return _glyph_motion("spin_flip", params, _AFFINE_OPACITY, (1, params))


def _motion_inputs(
    line: LyricLine, target: LyricTarget, *, kind: str, entering: bool, hide: bool, seed: int,
    centered: bool, host: LyricTarget | None, reading_edges: tuple[float, float] | None,
    ordinal: int, count: int, reading_right: float | None = None,
) -> dict[str, object]:
    pivot = (host or target)._baseline_pivot
    center = target.center
    right = center.x
    if kind == "char_drip":
        if reading_edges is not None:
            right = reading_edges[1]
        elif reading_right is not None:
            right = reading_right
        else:
            glyph = line.layout.body.characters[ordinal]
            right = _line_x(glyph, glyph.bounds.left, glyph.bounds.right)[1]
    body = line.layout.body
    delta = (body.bounds.center - body.characters[ordinal].bounds.center
             if kind == "converge_out" and target.role != "ruby" else None)
    return {"kind": kind, "entering": entering, "hide": hide, "seed": seed & 0xffffffff,
            "center": (center.x, center.y), "baseline": (pivot.x, pivot.y), "centered": centered,
            "right": right, "sharedCenter": sum(reading_edges) / 2 if reading_edges is not None else None,
            "bodyDelta": delta, "em": (host or target).em_size or max(1, center.y * 2),
            "ordinal": ordinal, "count": count, "height": line.layout.script_height}


def _animation(kind: str, motion: TransitionMotion) -> StateAnimation:
    effect, params = motion["effect"], tuple(motion["parameters"])
    if effect == "hide":
        return Transform(opacity=0)
    if effect in ("FadeIn", "FadeOut"):
        return (FadeIn if effect == "FadeIn" else FadeOut)(rate=ease_out if motion["rate"] == "easeOut" else linear_rate)
    if effect == "Slide":
        x, y, entering, fast = params
        slide = RowSlide if kind in ("slide_in", "slide_out") else Slide
        return slide(Vec2(x, y), bool(entering), fast_reveal=bool(fast),
                     rate=ease_out if motion["rate"] == "easeOut" else smooth_rate)
    coverage = None
    channels = _AFFINE_OPACITY
    if effect == "tilt_pop":
        x, y, px, py = params
        coverage = (2, (px, py, x, y))
    elif effect == "spin_flip":
        return _spin_flip_program(Vec2(*params[:2]), bool(params[2]))
    elif effect == "utopia_in":
        coverage = (4, (*params[:2], 1.3))
    elif effect == "char_drip":
        coverage = (5, params)
        channels = frozenset({"position", "skew", "opacity"})
    elif effect in ("glow", "stretch"):
        coverage = (0, (*params[:2], 1.6 if effect == "glow" else 3.2, 0))
        channels = _STRETCH_CHANNELS
    elif effect in ("assemble_in", "dissolve_out"):
        channels = frozenset({"opacity"})
    return _glyph_motion(effect, params, channels, coverage)


def transition(
    context: LyricAnimationContext, kind: str, entering: bool, seed: int, zoom_pivot: bool = False,
    glyph_pivot: bool = False, host: LyricTarget | None = None, reading_edges: tuple[float, float] | None = None,
) -> StateAnimation:
    leader = host or context.target
    targets = context.line.query(leader.role)
    ordinal = targets.index(leader)
    right = None
    if kind == "char_drip" and leader.role == "ruby" and reading_edges is None:
        glyph = tuple(g for row in context.line.layout.ruby for g in row.layout.characters)[ordinal]
        right = _line_x(glyph, glyph.bounds.left, glyph.bounds.right)[1]
    facts = _motion_inputs(context.line, context.target, kind=kind, entering=entering, hide=False, seed=seed,
                          centered=zoom_pivot or glyph_pivot, host=host, reading_edges=reading_edges,
                          ordinal=ordinal, count=len(targets), reading_right=right)
    return _animation(kind, transition_motions([facts])[0])
