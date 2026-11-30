"""Original vector ornaments and deterministic trajectories for built-in karaoke."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from functools import lru_cache, partial
from math import ceil

from . import _core
from ._karaoke_motion import HALO_STROKES, _sample
from .composition import Color, Glow, Paint
from .easing import ease_out
from .geometry import Vec2, VectorPath
from .paint_fields import ColorRamp, ColorStop, LinearGradient
from .particles import ParticleContext
from .scene import Lifetime, PathObject
from .scene_animation import (
    Channel,
    ShaderMotion,
    StateFunction,
    Transform,
    VisualState,
)


def _ramp_parameters(ramp: ColorRamp) -> tuple[float, ...]:
    return (len(ramp.stops), *(v for stop in ramp.stops for v in (
        stop.position, stop.color.red / 255, stop.color.green / 255, stop.color.blue / 255,
    )))


@dataclass(frozen=True)
class _ParticleMotion(ShaderMotion):
    """Bound the local translation and uniform scale independently of rotation."""

    offset_bounds: tuple[Vec2, Vec2] = (Vec2(), Vec2())
    peak_scale: float = 1.0
    catalog: str = field(default="", compare=False, repr=False)


@dataclass(frozen=True)
class _ParticleTint:
    sample: Callable[[VisualState, float], VisualState]
    channels: frozenset[Channel]
    source: str
    parameters: tuple[float, ...]

    def apply(self, motion: ShaderMotion) -> ShaderMotion:
        def sample(base: VisualState, p: float) -> VisualState:
            return self.sample(motion.function(base, p), p)

        return replace(
            motion, function=sample, channels=motion.channels | self.channels,
            source=motion.source + f"\n{{ int tint=data+{len(motion.parameters)}; " + self.source + " }",
            parameters=(*motion.parameters, *self.parameters),
        )

    @classmethod
    def from_roles(cls, centers: tuple[tuple[float, Color], ...]) -> "_ParticleTint":
        def sample(state: VisualState, _p: float) -> VisualState:
            ink = centers[0][1]
            for x, color in centers:
                if state.position.x < x:
                    break
                ink = color
            return replace(state, fill=ink)

        return cls(sample, frozenset({"fill"}), """
            fill=rgbAt(tint+2);
            for(int i=0; i<refAt(tint); i++) {
                int stop=tint+1+4*i;
                if(pos.x<item(stop)) break;
                fill=rgbAt(stop+1);
            }
        """, (len(centers), *(v for x, color in centers for v in
                              (x, color.red/255, color.green/255, color.blue/255))))


def sprite(kind: str) -> VectorPath:
    return _core.cue_path(kind, 1, 1, sprite=True)


def _planned_motion(plan: _core.ParticlePlan) -> _ParticleMotion:
    effect = plan["effect"]
    parameters = tuple(plan["parameters"])
    channels: frozenset[Channel] = frozenset({"position", "scale", "opacity"})
    if effect in ("particle_fall", "particle_fragment", "particle_star"):
        channels = frozenset({"position", "scale", "opacity", "rotation"})
    low, high = plan["offsetBounds"]
    return _ParticleMotion(partial(_sample, effect.encode(), parameters), channels,
                             _core.motion_shader(effect), parameters,
                             offset_bounds=(Vec2(*low), Vec2(*high)), peak_scale=plan["peakScale"], catalog=effect)


def ornament(
    context: ParticleContext,
    kind: str,
    *,
    size: float,
    em: float,
    index: int,
    box: Vec2,
    duration: float,
    color: Color,
    radial: ColorRamp | None = None,
    entering: bool = False,
    exiting: bool = False,
    display: Lifetime | None = None,
) -> PathObject | None:
    plan = _core.particle_plan(kind, context.seed, index, size, em, box, duration, entering, exiting)
    if plan is None:
        return None
    motion = _planned_motion(plan)
    position = context.position + Vec2(*plan["offset"])
    delay = plan["delay"]
    animation: Transform | StateFunction = motion
    if radial is not None:
        def ring_color(state: VisualState, p: float) -> VisualState:
            return replace(state, fill=radial.at(round(32 * ease_out(p)) / 32))

        animation = _ParticleTint(
            ring_color, frozenset({"fill"}),
            "fill=rampColor(tint,roundEven(32.*(1.-(1.-p)*(1.-p)))/32.);",
            _ramp_parameters(radial),
        ).apply(motion)
    return _draw(
        replace(context, birth=context.birth + delay, position=position),
        kind,
        plan["duration"],
        color,
        animation,
        display,
        angle=plan["rotation"], raster_size=plan["rasterSize"],
    )


@lru_cache(maxsize=128)
def _sized_sprite(kind: str, pixels: int) -> VectorPath:
    return sprite(kind).map(lambda point: point * pixels)


def _draw(
    context: ParticleContext,
    kind: str,
    duration: float,
    color: Color,
    motion: Transform | StateFunction,
    display: Lifetime | None,
    *,
    raster_size: float,
    angle: float = 0,
) -> PathObject | None:
    start, end = context.birth, context.birth + duration
    animation: Transform | StateFunction = motion
    if display is not None:
        start, end = max(start, display.start), min(end, display.end)
        if end <= start:
            return None
        # The line can open mid-flight. Preserve the original phase at both boundaries.
        phase = (start - context.birth) / duration
        span = (end - start) / duration
        if isinstance(motion, ShaderMotion):
            animation = replace(motion, progress_offset=motion.progress_offset + phase*motion.progress_scale,
                                progress_scale=motion.progress_scale*span)
        else:
            animation = StateFunction(
                lambda base, p: motion.sample(base, min(1, phase + p * span)), motion.channels,
            )
    # GPU coverage is cached before motion. Store the contour at its display
    # size so a unit-wide petal or thin ring survives rasterization.
    pixels = max(1, ceil(raster_size))
    return PathObject(
        id=context.id,
        origin=context.origin,
        lifetime=Lifetime(start, end),
        path=_sized_sprite(kind, pixels),
        layer=-1 if kind == "ripple" else 2,
        state=VisualState(
            position=context.position,
            scale=Vec2(1 / pixels, 1 / pixels),
            fill=color,
            outline=color,
            blur=0,
            rotation=angle,
        ),
    ).animate(animation, duration=end - start)


@dataclass(frozen=True)
class _ParticlePaint(Paint):
    gradient: LinearGradient | None = None
    halo: Glow | None = None
    concentration: int = 0
    shadow_offset: Vec2 = Vec2()

    def across_line(
        self, left: float, width: float, *, stroke: bool,
    ) -> _ParticleTint | None:
        if self.gradient is None or self.gradient.axis != "x":
            return None
        fill = self.gradient.fill
        outline = self.gradient.outline if stroke and self.border else None
        if fill is None and outline is None:
            return None

        def tint(state: VisualState, _p: float) -> VisualState:
            # Studio snaps a particle's position to the nearest 1/32 of the line.
            u = round(32 * (state.position.x - left) / max(width, 1)) / 32
            return replace(state, fill=fill.at(u) if fill else state.fill,
                           outline=outline.at(u) if outline else state.outline)
        params: tuple[float, ...] = (left, max(width, 1))
        body = "float u=roundEven(32.*(pos.x-item(tint))/item(tint+1))/32.;"
        channels: set[Channel] = set()
        for channel, ramp in (("fill", fill), ("outline", outline)):
            if ramp is not None:
                body += f" {channel}=rampColor(tint+{len(params)},u);"
                params += _ramp_parameters(ramp)
        if fill is not None:
            channels.add("fill")
        if outline is not None:
            channels.add("outline")
        return _ParticleTint(tint, frozenset(channels), body, params)


def painted_particle(
    node: PathObject, pen: _ParticlePaint | None, tint: _ParticleTint | None,
) -> Iterator[PathObject]:
    """Paint the moving face and its independent rim in source order."""
    if pen is not None:
        unit = 1 / node.state.scale.x
        if pen.halo is not None:
            halo = pen.halo
            passes = pen.concentration + 1
            for level in range(passes):
                radius = halo.blur * (passes - level) / passes
                for width, strength in HALO_STROKES:
                    if radius * width < 0.0005:
                        continue
                    yield replace(node, id=f"{node.id}/halo:{level}:{width}", scale_border=True, filled=False,
                                  state=replace(node.state, outline=halo.color, border=unit * radius * width / 2,
                                                opacity=node.state.opacity * halo.opacity * strength))
        elif pen.shadow_offset != Vec2():
            black = Color(0, 0, 0)
            yield replace(node, id=node.id + "/shadow", scale_border=True, state=replace(
                node.state, position=node.state.position + pen.shadow_offset, fill=black, outline=black,
                border=(pen.glow.border if pen.glow else pen.border) * unit,
            ))
        if pen.glow is not None:
            rim = pen.glow
            yield replace(node, id=node.id + "/rim", scale_border=True, state=replace(
                node.state, fill=rim.color, outline=rim.color, border=rim.border * unit,
                opacity=node.state.opacity * rim.opacity,
            ))
        node = replace(node, scale_border=True, state=replace(node.state, outline=pen.outline, border=pen.border * unit))
        if pen.gradient and pen.gradient.axis == "y":
            def local_ramp(ramp: ColorRamp | None) -> ColorRamp | None:
                if ramp is None:
                    return None
                return ColorRamp(tuple(ColorStop((s.position - 0.5) * unit, s.color) for s in ramp.stops))

            fill = local_ramp(pen.gradient.fill)
            outline = local_ramp(pen.gradient.outline) if pen.border else None
            if fill or outline:
                if pen.border and outline is None:
                    yield replace(node, id=node.id + "/stroke", filled=False)
                    node = replace(node, state=replace(node.state, border=0))
                material = LinearGradient(axis="y", space="local", fill=fill, outline=outline)
                yield replace(node, material=material)
                return
    if tint is not None:
        clip, = node.animations
        motion = clip.animation
        assert isinstance(motion, ShaderMotion)
        node = replace(node, animations=(replace(clip, animation=tint.apply(motion)),))
    yield node


def star_burst(
    context: ParticleContext,
    kind: str,
    *,
    box: Vec2,
    size: float,
    duration: float,
    count: int,
    colors: tuple[Color, ...],
    pens: tuple[_ParticlePaint, ...] = (),
    exiting: bool,
    display: Lifetime | None,
    fields: tuple[_ParticleTint | None, ...] = (),
) -> Iterator[PathObject]:
    """Emit one deterministic star pattern per palette colour around the box centre."""
    plans = _core.star_burst(kind, context.seed, count, len(colors), size, box, duration, exiting)
    for plan in plans:
        variant = plan["variant"]
        star = _draw(
            replace(context, id=f"{context.id}:{plan['index']}", birth=context.birth + plan["delay"],
                    position=context.position + Vec2(*plan["offset"])),
            kind, plan["duration"], colors[variant], _planned_motion(plan), display,
            angle=plan["rotation"], raster_size=plan["rasterSize"],
        )
        if star is not None:
            yield from painted_particle(star, pens[variant] if pens else None, fields[variant] if fields else None)
