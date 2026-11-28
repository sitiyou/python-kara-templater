"""Studio-style motion expressed through the existing StateAnimation protocol."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import lru_cache, partial
from math import cos, pi, pow, radians, sin, sqrt, tan

from .easing import ease_out
from .geometry import Affine2D, Vec2
from .lyric_line import LyricAnimationContext, LyricTarget, _line_x
from .scene_animation import (
    Channel,
    FadeIn,
    FadeOut,
    ShaderMotion,
    Slide,
    StateAnimation,
    Transform,
    VisualState,
    _affine,
    smooth_rate,
)
from .scene_evaluation import compose_states

HALO_STROKES = (
    (0.10, 0.42),
    (0.22, 0.24),
    (0.38, 0.14),
    (0.58, 0.08),
    (0.82, 0.045),
)


class RowSlide(Slide):
    """First-row lyrics slide to the left, subsequent rows to the right."""

    def for_row(self, row: int | None) -> Slide:
        return replace(self, offset=Vec2(-self.offset.x, 0)) if row else self


@dataclass(frozen=True)
class _LyricShaderMotion(ShaderMotion):
    """Geometry ignores paint; the shader multiplies the incoming opacity once."""



    coverage: Callable[[VisualState], tuple[Affine2D, ...]] | None = field(
        default=None, compare=False, repr=False,
    )


def _pivot_basis(base: VisualState, basis: Affine2D, pivot: Vec2, offset: Vec2 | None = None) -> Affine2D:
    point = base.transform.apply(pivot) - basis.apply(pivot) + (offset or Vec2())
    return replace(basis, tx=point.x, ty=point.y)


def _stretch_coverage(
    base: VisualState, pivot: Vec2, stretch: float, offset: tuple[float, ...] = (0,),
) -> tuple[Affine2D, ...]:
    return tuple(
        _pivot_basis(
            base, _affine(Vec2(), Vec2(base.scale.x * scale, base.scale.y), base.skew, base.rotation),
            pivot, Vec2(dx, 0),
        )
        for scale in (1, stretch) for dx in offset
    )


def _spin_flip_coverage(base: VisualState, pivot: Vec2, entering: bool) -> tuple[Affine2D, ...]:
    # v*tan((1-v)*pi/2) = v*cot(v*pi/2) <= 2/pi. The shader's
    # angle cap reduces that bound further. Both coefficients enter linearly.
    limit = (-1 if entering else 1) * 2 / pi
    angle = radians(base.rotation)
    plane = base.transform
    return tuple(
        _pivot_basis(base, Affine2D(
            plane.a*scale - sin(angle)*base.scale.y*skew,
            plane.b*scale + cos(angle)*base.scale.y*skew,
            plane.c*scale, plane.d*scale,
        ), pivot)
        for scale in (0, 1) for skew in (0, limit)
    )


def _tilt_pop_coverage(base: VisualState, pivot: Vec2, center: Vec2) -> tuple[Affine2D, ...]:
    # The growth factor is [0, 1.3] and the added angle is [-19, 4].
    # Independent intervals for sine and cosine enclose all intermediate
    # matrices. A zero scale plus the extreme nonzero matrices form a hull.
    matrix = replace(base.transform, tx=0, ty=0)
    anchor = base.transform.apply(pivot)
    arm = matrix.apply(center - pivot) * 1.3
    result = [Affine2D(0, 0, 0, 0, anchor.x, anchor.y)]
    for c in (cos(radians(19)), 1.0):
        for s in (sin(radians(-19)), sin(radians(4))):
            basis = Affine2D(1.3*c, 1.3*s, -1.3*s, 1.3*c) @ matrix
            point = anchor + arm - basis.apply(center)
            result.append(replace(basis, tx=point.x, ty=point.y))
    return tuple(result)


def unit_hash(index: int, channel: int) -> float:
    """Studio's deterministic 24-bit sample, using unsigned 32-bit arithmetic."""
    value = (index * 0x85EBCA77 + channel * 0xC2B2AE3D) & 0xFFFFFFFF
    value = ((value ^ (value >> 15)) * 0x2545F491) & 0xFFFFFFFF
    return ((value ^ (value >> 13)) & 0xFFFFFF) / 0x1000000


def _scatter(index: int, seed: int, em: float) -> tuple[Vec2, float]:
    seed += index
    angle = 2 * pi * unit_hash(seed, 1)
    travel = em * 2.2 * (0.55 + 0.45 * unit_hash(seed, 2))
    return Vec2(cos(angle), sin(angle)) * travel, (unit_hash(seed, 3) - 0.5) * 720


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


_GLOW_STRETCH = 0.6
_DRIP_ANGLE_LIMIT = 89
_CHAR_DRIP = """
    bool entering=item(data+2)>0.;
    float v=entering?p:1.-p;
    mat2 before=basisOf(scale,skew,angle);
    skew.y += v>0. ? (entering?1.:-1.)*tan(min(radians(89.),(1.-v)*1.57079633)) : 0.;
    pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
    alpha*=float(v>0.);
"""
_GLOW = """
    bool enter=item(data+2)>0.;
    float q=smoothstep(0.,1.,p);
    mat2 before=basisOf(scale,skew,angle);
    scale.x*=1.+0.6*(enter?1.-q:q);
    pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
    alpha*=enter?min(1.,3.*p):1.-q;
"""
_GLOW_ECHO = """
    bool enter=item(data+2)>0.;
    float q=smoothstep(0.,1.,p), sx=1.+0.6*(enter?1.-q:q);
    mat2 before=basisOf(scale,skew,angle);
    scale.x*=sx;
    pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
    pos.x+=item(data+3)*(enter?1.-0.25*q:1.+0.9*q)*sx;
    alpha*=enter?(1.-q)*sqrt(max(0.,1.-q)):sin(3.14159265*q);
"""


def glow_transition(entering: bool, pivot: Vec2, *, echo: float | None = None) -> ShaderMotion:
    def stretch_at(p: float) -> Vec2:
        q = smooth_rate(p)
        return Vec2(1 + _GLOW_STRETCH * (1 - q if entering else q), 1)

    def opacity_at(p: float) -> float:
        q = smooth_rate(p)
        if echo is None:
            return min(1, 3 * p) if entering else 1 - q
        return (1 - q) * sqrt(max(0, 1 - q)) if entering else sin(pi * q)

    def travel_at(p: float) -> Vec2:
        assert echo is not None
        pitch = 1 + (-0.25 if entering else 0.9) * smooth_rate(p)
        return Vec2(echo * pitch * stretch_at(p).x, 0)

    motion = Transform(
        scale=stretch_at, opacity=opacity_at, pivot=pivot,
        offset=None if echo is None else travel_at,
    )
    params = (pivot.x, pivot.y, float(entering))
    offsets = (0,) if echo is None else tuple(sorted((0.0, echo * (1 if entering else 1.9) * 1.6)))
    return _LyricShaderMotion(
        motion.sample, motion.channels, _GLOW if echo is None else _GLOW_ECHO,
        params if echo is None else (*params, echo),
        coverage=lambda base: _stretch_coverage(base, pivot, 1.6, offsets),
    )


def stretch(entering: bool, pivot: Vec2) -> ShaderMotion:
    motion = Transform(
        scale=lambda p: Vec2(
            1 + 2.2 * (1 - smooth_rate(p) if entering else smooth_rate(p)), 1
        ),
        opacity=lambda p: min(1, 4 * p) if entering else 1 - smooth_rate(p),
        pivot=pivot,
    )
    return _LyricShaderMotion(
        motion.sample,
        motion.channels,
        """
        bool entering=item(data+2)>0.;
        float q=smoothstep(0.,1.,p);
        mat2 before=basisOf(scale,skew,angle);
        scale.x*=1.+2.2*(entering?1.-q:q);
        pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
        alpha*=entering?min(1.,4.*p):1.-q;
    """,
        (pivot.x, pivot.y, float(entering)),
        coverage=lambda base: _stretch_coverage(base, pivot, 3.2),
    )


def _scale_and_rotate(
    base: VisualState, factor: float, opacity: float, pivot: Vec2, center: Vec2, rotation: float,
) -> VisualState:
    if type(base) is not VisualState:
        scaled_state = Transform(scale=factor, opacity=opacity, pivot=pivot).sample(base, 0)
        return Transform(rotation=rotation, pivot=center).sample(scaled_state, 0)
    # The horizontal layout may scale about the baseline and rotate about the
    # glyph center. Apply those two pivot corrections in the authored order.
    scale = base.scale * factor
    angle = base.rotation + 0.0
    scaled = _affine(base.position, scale, base.skew, angle)
    position = base.position + (base.transform.apply(pivot) - scaled.apply(pivot)) + Vec2()
    scaled = replace(scaled, tx=position.x, ty=position.y)
    angle += rotation
    rotated = _affine(position, scale, base.skew, angle)
    position += scaled.apply(center) - rotated.apply(center)
    return replace(base, position=position + Vec2(), scale=scale, rotation=angle, opacity=base.opacity * opacity)


def _scale_and_shear(
    base: VisualState, factor: float, opacity: float, pivot: Vec2, shear: float,
) -> VisualState:
    if type(base) is not VisualState:
        scaled_state = Transform(scale=factor, opacity=opacity, pivot=pivot).sample(base, 0)
        if not shear:
            return scaled_state
        old = scaled_state.transform.apply(pivot)
        sheared_state = replace(scaled_state, skew=scaled_state.skew + Vec2(0, shear))
        return replace(sheared_state, position=sheared_state.position + old - sheared_state.transform.apply(pivot))
    scale = base.scale * factor
    angle = base.rotation + 0.0
    scaled = _affine(base.position, scale, base.skew, angle)
    position = base.position + (base.transform.apply(pivot) - scaled.apply(pivot)) + Vec2()
    skew = base.skew
    if shear:
        scaled = replace(scaled, tx=position.x, ty=position.y)
        skew += Vec2(0, shear)
        sheared = _affine(position, scale, skew, angle)
        position = position + scaled.apply(pivot) - sheared.apply(pivot)
    return replace(base, position=position, scale=scale, rotation=angle, skew=skew, opacity=base.opacity * opacity)


def _tilt_entry(pivot: Vec2, center: Vec2, base: VisualState, p: float) -> VisualState:
    if p == 1:
        return base
    factor = 1.3 * p / 0.8 if p < 0.8 else 1 + 0.3 * (1 - p) / 0.2
    angle = -19 * (1 - p) ** 2 + 4 * sin(pi * p)
    return _scale_and_rotate(base, factor, min(1, p / 0.8), pivot, center, angle)


def _spin_flip(center: Vec2, entering: bool, base: VisualState, p: float) -> VisualState:
    visible = p if entering else 1 - p
    slope = tan(min(radians(_DRIP_ANGLE_LIMIT), (1 - visible) * pi / 2)) if visible else 0.0
    return _scale_and_shear(base, visible, visible, center, -slope if entering else slope)


_AFFINE_OPACITY: frozenset[Channel] = frozenset({"position", "scale", "rotation", "skew", "opacity"})


@lru_cache(maxsize=512)
def _tilt_entry_program(center: Vec2, pivot: Vec2) -> _LyricShaderMotion:
    return _LyricShaderMotion(
        partial(_tilt_entry, pivot, center), _AFFINE_OPACITY, _TILT_POP,
        (center.x, center.y, pivot.x, pivot.y), coverage=partial(_tilt_pop_coverage, pivot=pivot, center=center),
    )


@lru_cache(maxsize=512)
def _spin_flip_program(center: Vec2, entering: bool) -> _LyricShaderMotion:
    return _LyricShaderMotion(
        partial(_spin_flip, center, entering), _AFFINE_OPACITY, _SPIN_FLIP,
        (center.x, center.y, float(entering)), coverage=partial(_spin_flip_coverage, pivot=center, entering=entering),
    )


def transition(
    context: LyricAnimationContext,
    kind: str,
    entering: bool,
    seed: int,
    zoom_pivot: bool = False,
    glyph_pivot: bool = False,
    host: LyricTarget | None = None,
    reading_edges: tuple[float, float] | None = None,
) -> StateAnimation:
    target = host or context.target
    center = context.target.center
    if reading_edges is not None and kind not in {"utopia", "tilt_pop"}:
        center = Vec2(sum(reading_edges) / 2, center.y)
    if kind == "tilt_pop" and entering:
        return _tilt_entry_program(center, center if zoom_pivot or glyph_pivot else target._baseline_pivot)
    if kind == "spin_flip":
        return _spin_flip_program(center, entering)
    if kind in {"glow_in", "glow_out"}:
        return glow_transition(entering, center)
    em = target.em_size or max(1, center.y * 2)
    targets = context.line.query(target.role)
    index = targets.index(target)
    spread = 0 if len(targets) < 2 else 2 * index / (len(targets) - 1) - 1
    if kind in {"stretch_in", "stretch_out"}:
        return stretch(entering, center)
    if kind == "char_fade":
        return FadeIn() if entering else FadeOut()
    if kind == "fade":
        return FadeIn(rate=ease_out) if entering else FadeOut(rate=ease_out)
    if kind in {"slide_in", "slide_out"}:
        return RowSlide(
            Vec2(-max(36, 0.9 * em), 0), entering, fast_reveal=False, rate=ease_out
        )
    if kind == "wave_in":
        return Slide(Vec2(0, max(24, em * 0.5)), entering)
    if kind == "rise":
        distance = max(18, em * 0.35)
        return Slide(
            Vec2(0, distance if entering else -distance),
            entering,
            fast_reveal=False,
            rate=ease_out,
        )
    if kind == "tracking_in":
        return Slide(Vec2(spread * em * 1.6, 0), entering)
    travel, spin = _scatter(index, seed, em) if kind == "scatter_out" else (Vec2(), 0.0)

    drip_edge = center.x
    if kind == "char_drip":
        if reading_edges is not None:
            drip_edge = reading_edges[1]
        else:
            glyph = (
                tuple(g for r in context.line.layout.ruby for g in r.layout.characters)[
                    index
                ]
                if target.role == "ruby"
                else context.line.layout.body.characters[index]
            )
            _, drip_edge = _line_x(glyph, glyph.bounds.left, glyph.bounds.right)

    utopia_pivot = center if zoom_pivot or glyph_pivot else target._baseline_pivot
    converge_distance = 0.0
    if kind == "converge_out":
        body = context.line.layout.body
        converge_distance = (
            -spread * em * len(targets) / 2
            if context.target.role == "ruby"
            else body.bounds.center - body.characters[index].bounds.center
        )

    exit_travel = context.line.layout.script_height / 15

    def sample(base: VisualState, p: float) -> VisualState:
        if p == 1 and entering and kind in {"tilt_pop", "utopia"}:
            return base
        q = smooth_rate(p)
        opacity = min(1, p * 4) if entering else 1 - q
        offset, scale, rotation = Vec2(), Vec2(1, 1), 0.0
        pivot = center
        match kind:
            case "scatter_out":
                offset = travel * (1 - (1 - p) ** 2)
                rotation, scale = spin * p, Vec2(1, 1) * (1 - 0.4 * p)
                opacity = (1 - p) ** 2
            case "converge_out":
                offset = Vec2(converge_distance * q, 0)
                scale = Vec2(1, 1) * (1 - 0.2 * q)
            case "char_drip":
                visible = p if entering else 1 - p
                slope = (
                    tan(min(radians(_DRIP_ANGLE_LIMIT), (1 - visible) * pi / 2)) if visible else 0.0
                )
                shear = slope if entering else -slope
                # Vertical shear fixes the entire right edge regardless of pivot y.
                return _scale_and_shear(base, 1, float(visible > 0), Vec2(drip_edge, 0), shear)
            case "utopia" | "tilt_pop":
                pivot = utopia_pivot
                if entering:
                    factor = 1.3 * p / 0.8 if p < 0.8 else 1 + 0.3 * (1 - p) / 0.2
                    opacity = min(1, p / 0.8)
                    scale = Vec2(1, 1) * factor
                else:
                    horizontal = sin(pi * p) if p <= 0.5 else 1 + sin(pi * (p - 0.5))
                    offset = Vec2(-horizontal, sin(pi * p / 2)) * exit_travel
                    opacity = 1 - p
                    scale = Vec2((1 - p) * cos(pi * p), 1 - p)
                    rotation = -180 * p
                    if not (zoom_pivot or glyph_pivot):
                        # Studio turns around the character centre first, then flips
                        # and shrinks the rotated shape about its left baseline.
                        outer = Transform(
                            offset=offset, scale=scale, opacity=opacity, pivot=pivot
                        ).sample(base, p)
                        inner = Transform(rotation=rotation, pivot=center).sample(
                            VisualState(), p
                        )
                        combined = compose_states(outer, inner)
                        return replace(
                            outer,
                            position=combined.position,
                            rotation=combined.rotation,
                            scale=combined.scale,
                            skew=combined.skew,
                        )
            case "assemble_in":
                opacity = max(0, (q - 0.45) / 0.55)
            case "dissolve_out":
                opacity = 1 - smooth_rate(min(1, p / 0.55))
        transformed = Transform(
            offset=offset, scale=scale, rotation=rotation, opacity=opacity, pivot=pivot
        ).sample(base, p)
        if kind == "tilt_pop":
            angle = -19 * (1 - p) ** 2 + 4 * sin(pi * p)
            transformed = Transform(rotation=angle, pivot=center).sample(transformed, p)
        return transformed

    channels: frozenset[Channel] = _AFFINE_OPACITY
    if kind == "char_drip":
        return _LyricShaderMotion(sample, frozenset({"position", "skew", "opacity"}),
                            _CHAR_DRIP, (drip_edge, 0, float(entering)))
    if kind in {"assemble_in", "dissolve_out"}:
        channels = frozenset({"opacity"})
    parameters: tuple[float, ...] = (center.x, center.y)
    if kind == "scatter_out":
        body = """
            offset=pairAt(data+3)*(1.-(1.-p)*(1.-p));
            angle+=item(data+5)*p; scale*=1.-0.4*p; alpha*=(1.-p)*(1.-p);
        """
        parameters += (float(entering), travel.x, travel.y, spin)
    elif kind == "converge_out":
        body = "offset.x=item(data+3)*q; scale*=1.-0.2*q; alpha*=opacity;"
        parameters += (float(entering), converge_distance)
    elif kind in {"utopia", "tilt_pop"} and not entering:
        body = """
            float h=p<=0.5 ? sin(3.14159265*p) : 1.+sin(3.14159265*(p-0.5));
            offset=vec2(-h,sin(1.57079633*p))*item(data+3);
            scale*=vec2((1.-p)*cos(3.14159265*p),1.-p);
            alpha*=1.-p;
            if(item(data+4)>0.) angle-=180.*p;
            else {
                mat2 outer=basisOf(scale,skew,angle);
                pos+=(before-outer)*pivot+offset;
                vec2 center=pairAt(data+5);
                mat2 rot=basisOf(vec2(1.),vec2(0.),-180.*p);
                pos+=outer*(center-rot*center);
                mat2 m=outer*rot;
                float sx=length(m[0]);
                vec2 axis=sx>0. ? m[0]/sx : vec2(1.,0.);
                scale=vec2(sx,dot(vec2(-axis.y,axis.x),m[1]));
                skew=vec2(sx>0. ? dot(axis,m[1])/sx : 0.,0.);
                angle=degrees(atan(axis.y,axis.x));
                before=basisOf(scale,skew,angle);
                offset=vec2(0.);
            }
        """
        parameters = (
            utopia_pivot.x,
            utopia_pivot.y,
            0.0,
            exit_travel,
            float(zoom_pivot or glyph_pivot),
            center.x,
            center.y,
        )
    elif kind == "utopia":
        parameters = (utopia_pivot.x, utopia_pivot.y)
        body = "scale*=p<0.8 ? 1.3*p/0.8 : 1.+0.3*(1.-p)/0.2; alpha*=min(1.,p/0.8);"
    elif kind == "assemble_in":
        body = "alpha*=max(0.,(q-0.45)/0.55);"
    elif kind == "dissolve_out":
        body = "alpha*=1.-smoothstep(0.,0.55,p);"
    else:
        body = "alpha*=opacity;"
    if len(parameters) == 2:
        parameters += (float(entering),)
    return _LyricShaderMotion(
        sample,
        channels,
        """
        vec2 pivot=pairAt(data), offset=vec2(0.);
        bool entering=item(data+2)>0.;
        float q=smoothstep(0.,1.,p), opacity=entering ? min(1.,4.*p) : 1.-q;
        mat2 before=basisOf(scale,skew,angle);
    """
        + body
        + "pos+=(before-basisOf(scale,skew,angle))*pivot+offset;",
        parameters,
    )


_TILT_POP = """
    vec2 center=pairAt(data), pivot=pairAt(data+2);
    mat2 before=basisOf(scale,skew,angle);
    scale *= p<0.8 ? 1.3*p/0.8 : 1.+0.3*(1.-p)/0.2;
    mat2 scaled=basisOf(scale,skew,angle);
    pos += (before-scaled)*pivot;
    angle += -19.*(1.-p)*(1.-p)+4.*sin(3.14159265*p);
    pos += (scaled-basisOf(scale,skew,angle))*center;
    alpha *= min(1.,p/0.8);
"""

_SPIN_FLIP = """
    vec2 pivot=pairAt(data);
    mat2 before=basisOf(scale,skew,angle);
    bool entering=item(data+2)>0.;
    float v=entering ? p : 1.-p;
    scale *= v;
    if(v>0.) skew.y += (entering ? -1. : 1.)*tan(min(radians(89.),(1.-v)*1.57079633));
    pos += (before-basisOf(scale,skew,angle))*pivot;
    alpha *= v;
"""
