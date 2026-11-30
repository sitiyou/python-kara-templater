"""A complete, configurable karaoke animation recipe using ordinary Scene objects."""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from itertools import groupby
from math import pow
from typing import Literal, get_args

from . import _core
from ._contour_stroke import contour_stroke
from ._karaoke_motion import (
    ZoomScale,
    _animation,
    glow_transition,
    stretch_halo,
    stroke_flash,
    zoom_pulse,
)
from ._karaoke_sprites import (
    _ParticlePaint,
    _ParticleTint,
    ornament,
    painted_particle,
    star_burst,
)
from ._scene_records import edit_record
from .appearance import (
    _DEFAULT_AFTER_FILL,
    _DEFAULT_BEFORE_FILL,
    _EMPTY_THEME,
    KaraokeTheme,
)
from .composition import Color, Glow, SecondaryOutline
from .geometry import Box, Vec2, finite
from .lyric_line import (
    LyricLine,
    LyricTarget,
    _line_x,
    _LyricBinding,
)
from .lyrics._glyph_paint import GlyphPaintEdits
from .lyrics.highlights import (
    HighlightArrival,
    LyricGlow,
    LyricGradient,
    LyricHighlights,
    LyricMaterial,
    _check_sweep_angle,
    _GlyphPaint,
    _hard_glow_border,
    _PaintLayers,
    _PreparedHighlights,
    _resolve_material,
    _style_material,
    _tilted_sweep_bounds,
)
from .lyrics.materials import _ScanlineTint
from .lyrics.sweep import LyricSweep, _sweep_points
from .paint_fields import (
    ColorRamp,
    ColorStop,
    LinearGradient,
    MaterialClip,
    PaintInput,
    _mix,
    _PaintTrack,
)
from .parameters import Glyph, LengthExpr, _width
from .particles import ParticleContext
from .scene import (
    Lifetime,
    ObjectGroup,
    PathObject,
    RectangleClip,
    RectangleKeyframes,
    SceneObject,
    TextObject,
    _ColorStripClip,
    _map_tree,
    _SweepClip,
)
from .scene_animation import (
    AnimationClip,
    ScalePulse,
    ShaderMotion,
    StatePatch,
    TimeSpan,
    Transform,
    _resolve_pivot,
    linear_rate,
    local_seconds,
)
from .text.layout import PositionedText
from .text_geometry import outline_text


def _outline_for(fill: Color) -> Color:
    # Relative sRGB luminance at the black/white contrast crossover.
    def linear(channel: int) -> float:
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else pow((value + 0.055) / 1.055, 2.4)

    luminance = 0.2126 * linear(fill.red) + 0.7152 * linear(fill.green) + 0.0722 * linear(fill.blue)
    neutral = Color(20, 17, 24) if luminance >= 0.179 else Color(255, 248, 236)
    return _mix(fill, neutral, 0.82)



type KaraokeEntry = Literal[
    "none",
    "fade",
    "slide_in",
    "rise",
    "char_fade",
    "char_drip",
    "spin_flip",
    "utopia",
    "tilt_pop",
    "tracking_in",
    "wave_in",
    "stretch_in",
    "glow_in",
    "assemble_in",
    "sparkle",
    "ripple",
    "note",
    "petal",
    "snow",
    "snow_solid",
]
type KaraokeExit = Literal[
    "none",
    "fade",
    "slide_out",
    "rise",
    "char_fade",
    "char_drip",
    "spin_flip",
    "utopia",
    "scatter_out",
    "converge_out",
    "stretch_out",
    "glow_out",
    "dissolve_out",
    "sparkle",
    "ripple",
    "note",
    "petal",
    "snow",
    "snow_solid",
]
type KaraokeHighlight = Literal[
    "none",
    "no_wipe",
    "utopia",
    "scanline",
    "utopia_scanline",
    "zoom_pulse",
    "zoom_pulse_scanline",
]
type KaraokeDecoration = Literal[
    "none",
    "twinkle",
    "twinkle_classic",
    "note",
    "ripple",
    "petal",
    "snow",
    "snow_solid",
]
_PARTICLE_TRANSITIONS = frozenset({
    "sparkle", "assemble_in", "dissolve_out", "ripple", "note", "petal", "snow", "snow_solid",
})


def _walk(node: SceneObject) -> Iterator[SceneObject]:
    yield node
    if isinstance(node, ObjectGroup):
        for child in node.children:
            yield from _walk(child)


def _optional_ornaments(line: LyricLine, nodes: tuple[SceneObject, ...]) -> LyricLine:
    windows = tuple(
        TimeSpan(node.lifetime.start, node.lifetime.end)
        for node in nodes
        if node.lifetime != line.lifetime
    )
    return replace(
        line, _optional_display=(*line._optional_display, *windows),
        _optional_objects=line._optional_objects.union(node.id for node in nodes),
    )


def _insert(
    line: LyricLine, additions: dict[str, list[SceneObject]], *, reserve: bool = True,
    replacements: dict[str, TextObject] | None = None,
) -> LyricLine:
    if not additions and not replacements:
        return line
    ornaments = tuple(node for children in additions.values() for node in children)
    windows = tuple(
        TimeSpan(node.lifetime.start, node.lifetime.end)
        for node in ornaments
        if reserve and node.lifetime != line.lifetime
    )

    def insert(node: SceneObject, children: tuple[SceneObject, ...]) -> SceneObject:
        if not isinstance(node, ObjectGroup):
            return replacements.get(node.id, node) if replacements else node
        return edit_record(node, children=tuple(
            item for original, child in zip(node.children, children, strict=True)
            for item in (child, *additions.get(original.id, ()))
        ))

    result = _map_tree(line, insert)
    assert isinstance(result, LyricLine)
    if reserve and line._fit_display:
        result = _optional_ornaments(result, ornaments)
    if not windows:
        return result
    result = result.with_display(
        Lifetime(
            min(result.lifetime.start, *(s.start for s in windows)),
            max(result.lifetime.end, *(s.end for s in windows)),
        )
    )
    return result if line._fit_display else replace(result, required_display=(*result.required_display, *windows))


def _stretch_halo(
    node: TextObject,
    em: float,
    pivot: Vec2,
    prefix: str,
    entering: bool,
    birth: float,
    duration: float,
    shine: Color,
    copies: list[tuple[float, float]],
) -> Iterator[TextObject]:
    path = outline_text(node).path
    if path is None:
        return
    paint = contour_stroke(path, 0.75 * em * max(width for width, _ in copies))
    for width, strength in copies:
        motion = stretch_halo(entering, pivot, em * width / 2)
        copy = edit_record(
            node,
            id=f"{prefix}:{width}",
            shader_paint=paint,
            scale_border=True,
            filled=False,
            layer=node.layer - 1,
            lifetime=Lifetime(birth, birth + duration),
            clock_start=birth,
            animations=(AnimationClip(0, duration, motion),) if type(node) is TextObject else (),
            material=None,
            reference=None,
            clip=None,
            state=edit_record(
                node.state,
                fill=shine,
                outline=shine,
                border=0,
                blur=0,
                shadow=Vec2(),
                opacity=node.state.opacity * strength,
            ),
        )
        yield copy if type(node) is TextObject else copy.animate(motion, duration=duration)


@dataclass(frozen=True)
class _Burst:
    target: LyricTarget
    glyph_index: int
    node: TextObject
    kind: str
    start: float
    duration: float
    count: int
    phase: Literal["entry", "exit", "timing"]
    seed_offset: int


def _character_hosts(line: LyricLine) -> dict[str, LyricTarget]:
    """Map each displayed glyph to the main character that leads its transition."""
    targets = line.query("character")
    by_offset = {g.start: t for g, t in zip(line.layout.body.characters, targets, strict=True)}
    hosts = {t.node_id: t for t in targets}
    readings = (r for r in line.layout.ruby for _ in r.layout.characters)
    hosts.update((t.node_id, by_offset[r.body_start])
                 for t, r in zip(line.query("ruby"), readings, strict=True))
    return hosts


def _reading_edges(line: LyricLine) -> dict[str, tuple[float, float]]:
    """Express the whole annotation's horizontal bounds in each kana's local coordinates."""
    bounds: dict[int, tuple[float, float]] = {}
    for r in line.layout.ruby:
        if r.unit_index not in bounds:
            body = line.layout.body.range_bounds(r.body_start, r.body_end)
            bounds[r.unit_index] = body.left, body.right
        left, right = bounds[r.unit_index]
        bounds[r.unit_index] = min(left, r.layout.bounds.left), max(right, r.layout.bounds.right)

    result = {}
    readings = ((r, g) for r in line.layout.ruby for g in r.layout.characters)
    for target, (reading, glyph) in zip(line.query("ruby"), readings, strict=True):
        result[target.node_id] = _line_x(glyph, *bounds[reading.unit_index])
    return result


@dataclass(frozen=True)
class _HighlightPulse:
    note: TimeSpan
    duration: float
    animation: ScalePulse | Transform

    def binding(self, target: LyricTarget, resume: float | None, flexible: bool) -> _LyricBinding | None:
        skip = max(0.0, (resume or 0.0) - self.note.start)
        if skip >= self.duration:
            return None

        animation = self.animation
        remaining: ShaderMotion | Transform | ScalePulse = animation
        if skip:
            pivot = animation.pivot or Vec2()
            if isinstance(animation, ScalePulse):
                # Utopia's attack/release is linear on either side of peak_at.
                body = "float k=min(p/item(data+2),(1.-p)/(1.-item(data+2))); float factor=mix(1.,item(data+3),k);"
                parameters = (pivot.x, pivot.y, animation.peak_at, animation.peak)
            else:
                zoom = animation.scale
                assert isinstance(zoom, ZoomScale)
                body = """
                    float t=p*item(data+3), note=item(data+2);
                    float d=t<=note?1.-t/note:min(1.,(t-note)/0.30);
                    float factor=1.+0.10*(1.-pow(clamp(d,0.,1.),item(data+4)));
                """
                parameters = (pivot.x, pivot.y, zoom.note, zoom.duration, zoom.exponent)
            remaining = ShaderMotion(
                animation.sample, animation.channels,
                body + """
                    mat2 before=basisOf(scale,skew,angle);
                    scale*=factor;
                    pos+=(before-basisOf(scale,skew,angle))*pairAt(data);
                """, parameters, progress_offset=skip/self.duration,
                progress_scale=1-skip/self.duration,
            )
        return _LyricBinding(
            target, _resolve_pivot(remaining, target.center), self.note.start, self.duration - skip, skip,
            isinstance(self.animation, ScalePulse), flexible=flexible, fit_end="before_exit",
        )

    def band_parameters(self) -> tuple[int, float, float, float, float, float]:
        if isinstance(self.animation, ScalePulse):
            return (0, self.note.start, self.duration, self.duration * self.animation.peak_at,
                    self.animation.peak_at, self.animation.peak)
        zoom = self.animation.scale
        assert isinstance(zoom, ZoomScale)
        return 1, self.note.start, self.duration, self.note.duration, zoom.note, zoom.exponent


@dataclass(frozen=True)
class _PlannedPaint:
    """Retain resolved highlight and ornament inputs for lazy or native lowering."""

    effect: "KaraokeEffects"
    ornaments: "KaraokeEffects"
    highlighter: LyricHighlights
    prepared: _PreparedHighlights
    widths: dict[float, float]
    pulses: dict[str, tuple[_HighlightPulse, ...]]
    timing_resume: float | None
    original: dict[str, SceneObject]

    def __call__(self, planned: LyricLine) -> LyricLine:
        colored, layers = self.prepared.render()
        colored = replace(planned, children=colored.children, targets=colored.targets, fronts=colored.fronts)
        return self.ornaments._ornaments(colored, self.original, self.pulses, self.timing_resume, self.widths, layers)


def _highlight_pulses(
    intervals: tuple[TimeSpan, ...], target: LyricTarget, *, zoom: bool, level: int,
) -> tuple[_HighlightPulse, ...]:
    pulses = []
    clocks = _core.note_pulses(tuple((s.start, s.end) for s in intervals), zoom)
    for note, (_, duration, parameter) in zip(intervals, clocks, strict=True):
        if zoom:
            motion = zoom_pulse(parameter, duration, level, target.center)
        else:
            motion = ScalePulse(peak=1.15 if parameter else 1, peak_at=parameter or 0.5,
                                rate=linear_rate, pivot=target._baseline_pivot)
        pulses.append(_HighlightPulse(note, duration, motion))
    return tuple(pulses)


def _particle_ink(
    source: LyricMaterial, target: LyricTarget, painted: SceneObject | None, fallback: Color,
) -> _ParticlePaint:
    """Retain the source ramp and Studio's unweighted mean for solid silhouettes."""
    declared = _style_material(source, target.source_style)
    if isinstance(declared, LyricGradient):
        gradient = declared._between(0, 1)
        colors = declared.colors if gradient.fill else (fallback,)
    else:
        field = painted.material if painted is not None else None
        if not isinstance(field, LinearGradient):
            return _ParticlePaint(fill=fallback)
        start, end = field.bounds

        def normalized(source: ColorRamp | None) -> ColorRamp | None:
            if source is None:
                return None
            return ColorRamp(tuple(ColorStop((s.position - start) / (end - start), s.color) for s in source.stops))

        gradient = replace(field, fill=normalized(field.fill), outline=normalized(field.outline))
        colors = tuple(s.color for s in field.fill.stops) if field.fill else (fallback,)
    mean = Color(sum(c.red for c in colors) // len(colors),
                 sum(c.green for c in colors) // len(colors),
                 sum(c.blue for c in colors) // len(colors))
    return _ParticlePaint(fill=mean, gradient=gradient)


def _brighten(color: Color, strength: float) -> Color:
    """Raise HSV value toward white while retaining hue and saturation."""
    channels = (color.red, color.green, color.blue)
    value = max(channels)
    raised = value + (255 - value) * strength
    if value == 0:
        return Color(*(round(raised) for _ in channels))
    return Color(*(round(c * raised / value) for c in channels))


def _scanline_run_spans(line: LyricLine) -> dict[str, tuple[float, float]]:
    """Studio repaints the band with the brush box of each contiguous glyph run."""
    spans = {}
    for layout in (line.layout.body, *(r.layout for r in line.layout.ruby)):
        for _, items in groupby(layout.characters, key=lambda g: g.source_style):
            run = tuple(items)
            left = min(g.bounds.left for g in run)
            right = max(g.bounds.right for g in run)
            for glyph in run:
                spans[glyph.object.id] = _line_x(glyph, left, right)
    return spans


def _scanline_brush(
    source: LyricMaterial, target: LyricTarget, span: tuple[float, float] | None,
    fallback: LinearGradient | None,
) -> LinearGradient | None:
    selected = _style_material(source, target.source_style)
    if isinstance(selected, LyricGradient) and selected.axis == "x" and span is not None:
        return selected._between(*span)
    return fallback


def _brighten_gradient(material: LinearGradient, strength: float) -> LinearGradient:
    def ramp(colors: ColorRamp | None) -> ColorRamp | None:
        return (
            None
            if colors is None
            else ColorRamp(
                tuple(
                    replace(stop, color=_brighten(stop.color, strength))
                    for stop in colors.stops
                )
            )
        )

    return replace(material, fill=ramp(material.fill), outline=ramp(material.outline))


def _compatible_brushes(*fields: LinearGradient | None) -> bool:
    if all(field is None for field in fields):
        return True
    axes = set()
    fill_stops: set[float] = set()
    outline_stops: set[float] = set()
    for field in fields:
        if field is None:
            continue
        if not isinstance(field, LinearGradient):
            return False
        axes.add((field.axis, field.space))
        if field.fill:
            fill_stops.update(s.position for s in field.fill.stops)
        if field.outline:
            outline_stops.update(s.position for s in field.outline.stops)
    # A composed brush must also fit the standalone GPU hook's ramp table.
    return len(axes) <= 1 and max(len(fill_stops), len(outline_stops)) <= 16


def _mix_brush(
    base: TextObject,
    fill: Color,
    outline: Color,
    field: LinearGradient | None,
    strength: float,
) -> LinearGradient | None:
    """Interpolate aligned linear brushes at every slope change of either ramp."""
    if strength == 1:
        return field
    original = base.material
    settings = original or field
    if settings is None:
        return None
    assert isinstance(settings, LinearGradient)
    assert original is None or isinstance(original, LinearGradient)
    assert field is None or isinstance(field, LinearGradient)

    def ramp(
        first: ColorRamp | None,
        last: ColorRamp | None,
        a: Color,
        b: Color,
    ) -> ColorRamp | None:
        positions = sorted({s.position for r in (first, last) if r for s in r.stops})
        if not positions:
            return None
        return ColorRamp(
            tuple(
                ColorStop(
                    p,
                    _mix(
                        first.at(p) if first else a, last.at(p) if last else b, strength
                    ),
                )
                for p in positions
            )
        )

    return replace(
        settings,
        fill=ramp(
            original.fill if original else None,
            field.fill if field else None,
            base.state.fill,
            fill,
        ),
        outline=ramp(
            original.outline if original else None,
            field.outline if field else None,
            base.state.outline,
            outline,
        ),
    )


@dataclass(frozen=True)
class _ScanlineLayer:
    drawing: TextObject
    highlight_brush: LinearGradient | None
    waiting_brush: LinearGradient | None
    sides: tuple[TextObject, TextObject] | None


def _hard_rim(node: SceneObject | None, primary_border: float) -> TextObject | None:
    if (
        isinstance(node, TextObject)
        and node.state.blur == 0
        and node.state.border > primary_border
    ):
        return node
    return None


def _hard_rims(
    glyph: _GlyphPaint | None, border: float, nodes: Mapping[str, SceneObject],
) -> tuple[TextObject | None, TextObject | None]:
    if glyph is None:
        return None, None

    def rim(layers: _PaintLayers) -> TextObject | None:
        backing = layers.secondary or layers.glow
        return _hard_rim(nodes[backing.id], border) if backing is not None else None

    return rim(glyph.highlights[0]) if glyph.highlights else None, rim(glyph.base)


def _outside_fronts(left: TextObject, right: TextObject, paths: tuple[_core.BandPath, ...], width: float,
                    rows: tuple[float, float] | None) -> Iterator[tuple[TextObject, tuple[TextObject, ...]]]:
    left_clip, right_clip = left.clip, right.clip
    assert isinstance(left_clip, RectangleClip) and isinstance(left_clip.deform, RectangleKeyframes)
    assert isinstance(right_clip, RectangleClip) and isinstance(right_clip.deform, RectangleKeyframes)
    cuts = _core.cut_scanline_masks(left_clip.deform._packed_keys, right_clip.deform._packed_keys, paths, width, rows)
    for piece, clip, (outside, *caps) in zip((left, right), (left_clip, right_clip), cuts, strict=True):
        covers = []
        if rows is not None:
            for label, data, bounds in zip(("above", "below"), caps, ((-65536., rows[0]), (rows[1], 65536.)), strict=True):
                cover = piece.copy(id=f"{piece.id}/scanline:{label}")
                cap_clip = cover.clip
                assert isinstance(cap_clip, RectangleClip) and isinstance(cap_clip.deform, RectangleKeyframes)
                if cap_clip.deform is not clip.deform:
                    # A custom copy may supply its own source mask.
                    data = _core.edit_rectangles(cap_clip.deform._packed_keys, 0, bounds)
                covers.append(edit_record(cover, clip=edit_record(cap_clip, deform=RectangleKeyframes._from_records(data))))
        yield edit_record(piece, clip=edit_record(clip, deform=RectangleKeyframes._from_records(outside))), tuple(covers)


@dataclass(frozen=True, kw_only=True)
class KaraokeEffects:
    """Compose entry, timing, exit and ornaments as one Track.effects callable.

    All durations are seconds, widths are script pixels; particle_size is a
    fraction of the shaped font’s em size. Entry/exit duration includes the
    full stagger span. Zero disables that transition. `none` timing retains
    ordinary wipe; `no_wipe` recolors the whole timed unit at its onset. Utopia pulses
    within each note; zoom_pulse grows throughout the note and releases over .30 s.
    Ornament tails request display time and follow the host on a dense automatic track.
    material/glow/base_glow use the same factories as LyricHighlights.
    Display-anchored transitions share the time available at a dense row handoff.
    A zoom release can finish early to make room for the exit.
    Overlapping repeats truncate the preceding zoom release and restart its pulse.

    Includes the Studio animation-menu families, independently implemented on
    this engine. It is a visual recipe, not an importer or pixel-identical renderer.
    Use ordinary LyricRule/custom effects alongside it. Apply once per line, before
    another highlight factory; this recipe supplies both paints and masks for the color transition.
    secondary_outline adds a solid outer stroke to both states, independently of glow.
    after_secondary_outline overrides its color and width after the transition.
    dual_outline derives contrasting outlines for unspecified roles.
    Decorations use seeded glyph-local trajectories; ruby receives text transitions
    and sweeps but not particles or outline flash. max_particles bounds the number
    of particles planned per line, including entry and exit. With particle_layers="stroke",
    following particles inherit the glyph's hard outline radii relative to its em;
    a second hard rim is a separate drawing of the same moving particle.

    ASS supports native clips and eligible transforms. Complex motion, gradients
    and soft fronts raise SceneCompileError on ASS export. Hook export uses
    the same Scene; dynamic blur can require additional cached native coverage.
    Solid scanlines accept named paint inputs for color, strength, width and
    softness in Hook. Named geometry uses bounded script-pixel values so the
    full declared width can be covered during live preview.
    Strength is a fraction in [0,1] and changes tint without changing coverage.
    No dependency on Manim, Qt, or the reference application is introduced.
    """

    entry: KaraokeEntry = "fade"
    exit: KaraokeExit = "fade"
    highlight: KaraokeHighlight = "utopia"
    entry_unit: Literal["preset", "character"] = "preset"
    exit_unit: Literal["preset", "character"] = "preset"
    reverse_wipe: bool = False
    sweep_angle: float | None = None
    decoration: KaraokeDecoration = "none"
    entry_duration: float = 0.3
    exit_duration: float = 0.3
    stagger: float = 7 / 12
    after_fill: Color | None = None
    before_fill: Color | None = None
    material: LyricMaterial = None
    base_material: LyricMaterial = None
    glow: LyricGlow = None
    base_glow: LyricGlow = None
    secondary_outline: SecondaryOutline | None = None
    after_secondary_outline: SecondaryOutline | None = None
    particle_color: Color | tuple[Color, Color] | Literal["follow_before", "follow_after", "follow_mix", "illustrated"] | None = None
    particle_layers: Literal["solid", "stroke", "decor", "all"] = "solid"
    particle_glow_concentration: int = 0
    particle_size: float = 0.40
    particle_rate: float | None = None
    max_particles: int = 512
    seed: int = 0
    zoom_pulse_curve_level: int = 1
    scanline_width: float | LengthExpr | PaintInput | None = None
    scanline_softness: float | LengthExpr | PaintInput | None = None
    scanline_mode: Literal[
        "color", "brighten", "follow_before", "follow_after"
    ] = "color"
    ruby_reading_units: bool = False
    ruby_scanline: Literal["reading", "both"] = "both"
    scanline_material: LyricMaterial = None
    scanline_brightness: float = 0.60
    shine: Color | None = None
    scanline_color: Color | PaintInput | None = None
    scanline_strength: float | PaintInput = 1
    hook_feather: float | LengthExpr = 0
    front_color: Color | None = None
    before_outline: Color | None = None
    after_outline: Color | None = None
    dual_outline: bool = False
    stroke_flash: bool = False
    id: str = "karaoke"

    @property
    def _independent_paint(self) -> bool:
        # The highlighter has already resolved author material and glow factories.
        # Solid scanlines and non-particle transitions need only those values.
        return (self.decoration == "none" and not self.stroke_flash and self.scanline_mode == "color"
                and self.scanline_material is None and self.entry not in _PARTICLE_TRANSITIONS
                and self.exit not in _PARTICLE_TRANSITIONS)

    @property
    def _secondary_width(self) -> float:
        return max((rim.width for rim in (self.secondary_outline, self.after_secondary_outline) if rim), default=0)

    @property
    def _hard_border(self) -> float:
        return max(_hard_glow_border(self.base_glow), _hard_glow_border(self.glow))

    @property
    def _adjustable_scanline_geometry(self) -> bool:
        return isinstance(self.scanline_width, PaintInput) or isinstance(self.scanline_softness, PaintInput)

    @property
    def _shader_scanline(self) -> bool:
        return self._adjustable_scanline_geometry or isinstance(self.scanline_color, PaintInput) or self.scanline_strength != 1

    @classmethod
    def duotone(
        cls,
        *,
        before_fill: Color | None = None,
        before_outline: Color | None = None,
        after_fill: Color | None = None,
        after_outline: Color | None = None,
        feather: float | LengthExpr = Glyph.font_size / 6,
    ) -> "KaraokeEffects":
        """Wipe between two fill/outline pairs. The moving boundary carries no separate ink."""
        return cls(
            highlight="none",
            after_fill=after_fill,
            before_fill=before_fill,
            after_outline=after_outline,
            before_outline=before_outline,
            hook_feather=feather, dual_outline=True,
        )

    def __post_init__(self) -> None:
        for value, choices in (
            (self.entry, KaraokeEntry),
            (self.exit, KaraokeExit),
            (self.highlight, KaraokeHighlight),
            (self.decoration, KaraokeDecoration),
        ):
            if value not in get_args(choices.__value__):
                raise ValueError(f"unknown karaoke effect: {value}")
        if (
            type(self.zoom_pulse_curve_level) is not int
            or not 0 <= self.zoom_pulse_curve_level <= 5
        ):
            raise ValueError("zoom pulse curve level must be an integer in [0,5]")
        for name, value in (("width", self.scanline_width), ("softness", self.scanline_softness)):
            if isinstance(value, PaintInput):
                bounds = value.control.bounds if value.control else None
                if (
                    not isinstance(value.value, (float, int))
                    or isinstance(value.value, bool)
                    or bounds is None
                    or bounds[0] < 0
                    or (name == "width" and bounds[0] == 0)
                ):
                    raise ValueError(f"named scanline {name} requires bounded scalar script pixels")
        width = self.scanline_width if isinstance(self.scanline_width, (float, int)) else 16
        if any(unit not in {"preset", "character"} for unit in (self.entry_unit, self.exit_unit)):
            raise ValueError("transition unit must be preset or character")
        if self.ruby_scanline not in {"reading", "both"}:
            raise ValueError("ruby_scanline must be reading or both")
        _check_sweep_angle(self.sweep_angle)
        if self.scanline_mode not in {
            "color",
            "brighten",
            "follow_before",
            "follow_after",
        }:
            raise ValueError("unknown scanline mode")
        if not 0 <= self.scanline_brightness <= 1:
            raise ValueError("scanline brightness must be in [0,1]")
        if isinstance(self.scanline_softness, (float, int)):
            finite(self.scanline_softness)
            if self.scanline_softness < 0:
                raise ValueError("scanline softness must be nonnegative")
        color = self.scanline_color
        if isinstance(color, PaintInput):
            color = color.value
        if color is not None and not isinstance(color, Color):
            raise TypeError("scanline_color must be a Color or a named Color input")
        strength = self.scanline_strength
        if isinstance(strength, PaintInput):
            bounds = strength.control.bounds if strength.control else None
            if bounds and (bounds[0] < 0 or bounds[1] > 1):
                raise ValueError("scanline strength control must stay in [0,1]")
            strength = strength.value
        if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not 0 <= strength <= 1:
            raise ValueError("scanline strength must be in [0,1]")
        if self._shader_scanline and (self.scanline_mode != "color" or self.scanline_material is not None):
            raise ValueError("named scanline inputs and adjustable strength require a solid color scanline")
        rate = 1 if self.particle_rate is None else self.particle_rate
        finite(
            self.entry_duration,
            self.exit_duration,
            self.stagger,
            self.particle_size,
            rate,
            width,
        )
        if (
            min(self.entry_duration, self.exit_duration) < 0
            or not 0 <= self.stagger < 1
        ):
            raise ValueError("durations must be nonnegative and stagger in [0,1)")
        if not isinstance(self.hook_feather, LengthExpr):
            _width(self.hook_feather, 0, 0, "hook_feather")
        if min(self.particle_size, rate, width) <= 0:
            raise ValueError("particle size/rate and scanline width must be positive")
        if (
            type(self.max_particles) is not int
            or self.max_particles < 1
            or type(self.seed) is not int
        ):
            raise ValueError("particle budget must be positive and seed an integer")
        if (
            not self.id
            or (self.after_fill is not None and not isinstance(self.after_fill, Color))
            or (self.before_fill is not None and not isinstance(self.before_fill, Color))
        ):
            raise ValueError("effects need an id and Color paints")
        if type(self.particle_glow_concentration) is not int or not -1 <= self.particle_glow_concentration <= 2:
            raise ValueError("particle glow concentration must be an integer in [-1,2]")
        if self.particle_layers not in ("solid", "stroke", "decor", "all"):
            raise ValueError("unknown particle paint layers")
        palette = self.particle_color
        if palette is not None and palette not in ("follow_before", "follow_after", "follow_mix", "illustrated") and not isinstance(palette, Color) and not (
            isinstance(palette, tuple) and len(palette) == 2 and all(isinstance(c, Color) for c in palette)
        ):
            raise TypeError("particle_color must be a Color, a pair of colors, a follow mode, or None")

    def with_theme(self, theme: KaraokeTheme = _EMPTY_THEME) -> "KaraokeEffects":
        """Resolve effective color roles, leaving explicit materials and colors in place."""
        after_fill = self.after_fill or theme.after_fill or _DEFAULT_AFTER_FILL
        before_fill = self.before_fill or theme.before_fill or _DEFAULT_BEFORE_FILL
        shine = self.shine or theme.shine or _mix(after_fill, Color(255, 255, 255), 0.80)
        return replace(
            self, after_fill=after_fill, before_fill=before_fill,
            after_outline=self.after_outline or theme.after_outline or (
                _outline_for(after_fill) if self.dual_outline else None
            ),
            before_outline=self.before_outline or theme.before_outline or (
                _outline_for(before_fill) if self.dual_outline else None
            ),
            shine=shine, scanline_color=self.scanline_color or shine,
            particle_color=self.particle_color or "follow_after",
        )

    def _transition_times(self, timing: tuple[float, float] | None = None) -> tuple[float, float, float]:
        return _core.transition_clock(self.entry, self.exit, self.entry_duration, self.exit_duration,
                                      self.highlight.startswith("zoom_pulse"), timing)

    def _preview_padding(self) -> tuple[float, float, float] | None:
        """Bounds for finding relevant rows without shaping the whole song."""
        if (self.entry not in {"none", "fade", "tilt_pop"}
                or self.exit not in {"none", "fade", "spin_flip"}
                or self.highlight not in {"none", "zoom_pulse"}
                or self.decoration != "none" or self.stroke_flash or self.glow or self.base_glow
                or self._secondary_width or any(
                    m is not None and type(m) is not LyricGradient
                    for m in (self.material, self.base_material)
                )):
            return None
        return self._transition_times()

    def __call__(self, line: LyricLine) -> LyricLine:
        """Prepare appearance and defer text motion through the common lyric rules."""
        return self.with_theme()._decorate(line)

    def sweep(self, line: LyricLine, start: int, end: int) -> LyricSweep:
        """Bind the body sweep of a shaped text range to replacement glyphs.

        Use decoded body offsets within one timed horizontal lyric unit. The
        sweep follows the same timing passes as the built-in highlighter,
        including direction, checkpoints, gaps and repeats. The returned paint
        uses solid fill roles and, when selected, the solid-color scanline.
        For themed tracks use the resolved effect from the scene's track settings.
        A scanline that uses a gradient or follows another brush is unsupported.
        """
        effect = self.with_theme()
        assert effect.before_fill is not None and effect.after_fill is not None
        points, reverse = _sweep_points(effect._highlighter(), line, start, end)
        scanline = "scanline" in effect.highlight
        if scanline and (effect.scanline_mode != "color" or effect.scanline_material is not None):
            raise ValueError("replacement sweep requires a solid-color scanline")
        height = line.layout.script_height
        width, softness = effect._scanline_dimensions(height)
        return LyricSweep(
            _points=points, _reverse=reverse, _angle=effect.sweep_angle,
            _script_height=height, _before=effect.before_fill, _after=effect.after_fill,
            _feather=effect.hook_feather,
            _scanline_color=effect.scanline_color if scanline else None,
            _scanline_width=width, _scanline_softness=softness,
            _scanline_strength=effect.scanline_strength,
        )

    def _highlighter(self) -> LyricHighlights:
        return LyricHighlights.from_timing(
            StatePatch(fill=self.after_fill, outline=self.after_outline),
            wipe=self.highlight != "no_wipe",
            reverse=self.reverse_wipe,
            sweep_angle=self.sweep_angle,
            ruby_reading_units=self.ruby_reading_units,
            base_paint=StatePatch(fill=self.before_fill, outline=self.before_outline),
            material=self.material,
            base_material=self.base_material,
            glow=self.glow,
            base_glow=self.base_glow,
            secondary_outline=self.secondary_outline, after_secondary_outline=self.after_secondary_outline,
            hook_feather=self.hook_feather,
            front_color=self.front_color,
        )

    def _scanline_dimensions(
        self, height: int,
    ) -> tuple[float | LengthExpr | PaintInput, float | LengthExpr | PaintInput]:
        ratio = height / 1080
        width = max(1, round(16 * ratio)) if self.scanline_width is None else self.scanline_width
        softness = round(8 * ratio) if self.scanline_softness is None else self.scanline_softness
        return width, softness

    def _decorate(
        self, line: LyricLine, *, preview_paint: dict[str, Callable[[LyricLine], LyricLine]] | None = None,
    ) -> LyricLine:
        if line.layout._vertical:
            # Studio draws the entire column through its line animator. Glyph
            # transitions, scanlines and particles belong to its horizontal painter.
            return replace(
                self,
                entry=self.entry if self.entry in ("fade", "slide_in", "rise") else "none",
                exit=self.exit if self.exit in ("fade", "slide_out", "rise") else "none",
                highlight="no_wipe" if self.highlight == "no_wipe" else "none",
                decoration="none", stroke_flash=False,
            )._apply(line)
        return self._apply(line, preview_paint=preview_paint)

    def _apply(
        self, line: LyricLine, *, preview_paint: dict[str, Callable[[LyricLine], LyricLine]] | None = None,
    ) -> LyricLine:
        marker = f"/{self.id}:"
        if any(marker in node.id for node in _walk(line)):
            raise ValueError("duplicate karaoke effect id")
        before = line
        spans = [span for target in line.query("character") for span in target.timing]
        first = min((s.start for s in spans), default=line.lifetime.start)
        last = max((s.end for s in spans), default=line.lifetime.end)
        delay = line.query("line")[0].delay
        first, last = first + delay, last + delay
        entry_total, exit_total, release = self._transition_times((first, last))
        line = line.with_display(
            Lifetime(
                min(line.lifetime.start, max(0, first - entry_total)),
                max(line.lifetime.end, last + release + exit_total),
            )
        )
        original = {node.id: node for node in _walk(line)}
        if any(
            node.clip is not None or node.material is not None
            for target in line.query("character", "ruby")
            for node in (original[target.node_id],)
        ):
            raise ValueError(
                "KaraokeEffects must precede other highlight/material factories"
            )
        highlighter = self._highlighter()
        widths = highlighter._widths(line)
        prepared = highlighter._prepare_paint(line, widths)
        line = prepared.line
        defer_paint = (preview_paint is not None and line._fit_display and self.decoration == "none"
                       and not self.stroke_flash and self.scanline_material is None
                       and all(n.lifetime == line.lifetime for n in original.values() if isinstance(n, TextObject)))
        paint = None
        if not defer_paint:
            line, paint = prepared.render()
        if line._fit_display:
            line = line._keep_target_catalog(replace(
                line, required_display=before.required_display,
                _optional_display=(
                    *before._optional_display,
                    *line.required_display[len(before.required_display):],
                ),
            ))
        pulses_by_target: dict[str, tuple[_HighlightPulse, ...]] = {}
        if self.highlight.startswith(("utopia", "zoom_pulse")):
            arrival = HighlightArrival(highlights=highlighter.highlights)
            for target, _, index, _ in prepared.drawings:
                unit = line.layout.lyrics.units[index]
                if target.role == "character" and any(s.ruby for s in unit.segments):
                    intervals = arrival._intervals(line, target, prepared.highlights)
                else:
                    intervals = tuple(TimeSpan(s.start + target.delay, s.end + target.delay)
                                      for s in target._visual_timing() if s.end > s.start)
                pulses_by_target[target.node_id] = _highlight_pulses(
                    intervals, target, zoom=self.highlight.startswith("zoom_pulse"), level=self.zoom_pulse_curve_level,
                )
        # The character-transition painter keeps the ordinary wipe and resumes
        # the luminous band on the frame after its inclusive entry window.
        timing_resume = line.lifetime.start + entry_total + 0.01 if first < entry_total else None
        ornaments = replace(self, entry_duration=entry_total, exit_duration=exit_total)
        if paint is None:
            assert preview_paint is not None
            if "scanline" in self.highlight:
                band_width, band_softness = self._scanline_dimensions(line.layout.script_height)
                for target, _, _, _ in prepared.drawings:
                    node = original[target.node_id]
                    if not isinstance(node, TextObject) or not node.text.strip():
                        continue
                    if not isinstance(band_width, PaintInput):
                        width = _width(band_width, node.font_size, line.layout.script_height, f"{node.id}: scanline_width")
                        if width == 0:
                            raise ValueError(f"{node.id}: scanline_width must be positive")
                    if not isinstance(band_softness, PaintInput):
                        _width(band_softness, node.font_size, line.layout.script_height, f"{node.id}: scanline_softness")
            preview_paint[line.id] = _PlannedPaint(
                self, ornaments, highlighter, prepared, widths, pulses_by_target, timing_resume, original,
            )
        else:
            line = ornaments._ornaments(line, original, pulses_by_target, timing_resume, widths, paint)
        targets = line.query("character", "ruby")
        bindings = list(self._transition_bindings(line, targets, first, entry_total, exit_total, release))
        if pulses_by_target:
            for target in targets:
                for pulse in pulses_by_target[target.node_id]:
                    binding = pulse.binding(target, timing_resume, line._fit_display)
                    if binding is not None:
                        bindings.append(binding)
        return line._keep_target_catalog(replace(
            line, _scheduled=(*line._scheduled, *bindings),
            _flexible_end=max(before._flexible_end, line.lifetime.end)
            if line._fit_display and line.lifetime.end > before.lifetime.end else line._flexible_end,
        ))

    def _transition_bindings(
        self, line: LyricLine, targets: tuple[LyricTarget, ...], first: float,
        entry: float, exit: float, release: float,
    ) -> Iterator[_LyricBinding]:
        if not (entry or exit):
            return
        body_targets = line.query("character")
        positions = {g.start: i for i, g in enumerate(line.layout.body.characters)}
        body_indices = {t.node_id: i for i, t in enumerate(body_targets)}
        readings = {t.node_id: r for t, r in zip(line.query("ruby"),
                    (r for r in line.layout.ruby for _ in r.layout.characters), strict=True)}
        needs_departures = self.exit == "utopia" and self.exit_unit != "character" and exit > 0
        glyphs: list[_core.TransitionGlyph] = []
        for t in targets:
            reading = readings.get(t.node_id)
            host = positions[reading.body_start] if reading else body_indices[t.node_id]
            unit = done = None
            visible = False
            if needs_departures:
                unit = reading.unit_index if reading else line.layout._unit_cells[0][host]
                if not reading:
                    done = max(s.end for s in t.timing) + t.delay if t.timing else None
                    visible = bool(line.layout.body.characters[host].object.text.strip())
            glyphs.append((reading is not None, host, unit, done, visible))
        root = line.query("line")[0]
        needs_edges = any(duration and unit != "character" and kind not in
                          ("none", "fade", "rise", "slide_in", "slide_out", "tilt_pop", "utopia")
                          for kind, duration, unit in ((self.entry, entry, self.entry_unit), (self.exit, exit, self.exit_unit)))
        edges = _reading_edges(line) if readings and needs_edges else {}
        measured = {g.object.id: g for layout in (line.layout.body, *(r.layout for r in line.layout.ruby))
                    for g in layout.characters}

        def geometry(t: LyricTarget) -> tuple[object, ...]:
            glyph = measured.get(t.node_id)
            pivot = t._baseline_pivot
            right = (_line_x(glyph, glyph.bounds.left, glyph.bounds.right)[1]
                     if glyph is not None and (self.entry == "char_drip" or self.exit == "char_drip") else t.center.x)
            delta = (line.layout.body.bounds.center - glyph.bounds.center if glyph is not None and t.role == "character"
                     and self.exit == "converge_out" else None)
            return (t.center.x, t.center.y), (pivot.x, pivot.y), t.em_size, right, delta, edges.get(t.node_id)

        plan = _core.transition_bindings(
            (self.entry, entry, self.entry_unit == "character"), (self.exit, exit, self.exit_unit == "character"),
            first, (line.lifetime.start, line.lifetime.end), self.stagger, release, line._fit_display, glyphs,
            {"root": geometry(root), "cells": [geometry(t) for t in targets], "seed": self.seed & 0xffffffff,
             "height": line.layout.script_height, "zoom": self.highlight.startswith("zoom_pulse")},
        )
        for rule, spec in plan:
            index, entering, hide, anchor, duration, offset, _, _, _, fit_end = rule
            target = root if index == -1 else targets[index]
            motion = _animation(self.entry if entering else self.exit, spec)
            yield _LyricBinding(target, _resolve_pivot(motion, target.center), anchor, duration, offset, not hide,
                                flexible=line._fit_display, fit_end=fit_end)

    def _scanline(
        self, layer: _ScanlineLayer, index: int, path: _core.BandPath,
        band: float, softness: float, top: float, bottom: float,
        *, slope: float, pivot_y: float,
    ) -> Iterator[TextObject]:
        node, sides = layer.drawing, layer.sides
        material, before_material = layer.highlight_brush, layer.waiting_brush
        assert isinstance(self.scanline_color, Color) and self.after_fill is not None and self.before_fill is not None
        before = after = (self.scanline_color, self.scanline_color, material)
        if self.scanline_mode != "color":

            def lifted(
                fill: Color, outline: Color, field: LinearGradient | None
            ) -> tuple[Color, Color, LinearGradient | None]:
                return (
                    _brighten(fill, self.scanline_brightness),
                    _brighten(outline, self.scanline_brightness),
                    field,
                )

            if sides:
                highlight, waiting = sides
                before = lifted(
                    waiting.state.fill, waiting.state.outline, before_material
                )
                after = lifted(highlight.state.fill, highlight.state.outline, material)
            else:
                before = lifted(
                    self.before_fill,
                    self.before_outline or node.state.outline,
                    before_material,
                )
                after = lifted(
                    self.after_fill, self.after_outline or node.state.outline, material
                )
            if self.scanline_mode == "follow_before":
                after = before
            elif self.scanline_mode == "follow_after":
                before = after

        same_coverage = sides is None or (
            sides[0].state.border == sides[1].state.border
            and sides[0].state.opacity == sides[1].state.opacity
        )

        strips = _core.scanline_strips(path.records, band, softness, top, bottom, sides=sides is not None,
                                      same_coverage=same_coverage, same_paint=after == before, reverse=self.reverse_wipe)
        for strip, (strength, sung_paint, sung_host, records) in enumerate(strips):
            mask = RectangleKeyframes._from_records(records)
            paint = after if sung_paint else before
            field = paint[2]
            if sides:
                base = sides[0] if sung_host else sides[1]
                field = _mix_brush(base, paint[0], paint[1], field, strength)
                state = StatePatch(fill=paint[0], outline=paint[1]).interpolate(
                    base.state, strength
                )
            else:
                state = edit_record(
                    node.state,
                    fill=paint[0],
                    outline=paint[1],
                    blur=0,
                    shadow=Vec2(),
                    opacity=node.state.opacity * strength,
                )
            clip = (
                _ColorStripClip(0, 0, 1, 1, space="local", deform=mask, slope=slope, pivot_y=pivot_y,
                                band=f"{node.id}/{self.id}:front:{index}")
                if softness else
                _SweepClip(0, 0, 1, 1, space="local", deform=mask, slope=slope, pivot_y=pivot_y)
            )
            copy = edit_record(
                node,
                id=f"{node.id}/{self.id}:front:{index}:{strip}",
                lifetime=node.lifetime,
                clock_start=node.time_origin,
                animations=node.animations if sides else (),
                material=field,
                reference=None,
                layer=node.layer if sides else node.layer + 2,
                state=state,
                clip=clip,
            )
            yield copy

    def _burst_plans(
        self, line: LyricLine, nodes: dict[str, SceneObject]
    ) -> Iterator[_Burst]:
        if self.decoration == "none" and self.entry not in _PARTICLE_TRANSITIONS and self.exit not in _PARTICLE_TRANSITIONS:
            return
        targets = line.query("character")
        glyphs: list[_core.ParticleGlyph] = []
        for target in targets:
            node = nodes[target.node_id]
            glyphs.append((bool(node.text.strip()) if isinstance(node, TextObject) else None, target.delay,
                           tuple((s.start, s.end) for s in target.timing)))
        for i, kind, start, duration, count, phase, seed in _core.particle_bursts(
            (self.entry, self.entry_duration), (self.exit, self.exit_duration),
            (line.lifetime.start, line.lifetime.end), self.stagger, self.decoration, self.particle_rate,
            self.max_particles, glyphs,
        ):
            target = targets[i]
            node = nodes[target.node_id]
            assert isinstance(node, TextObject)
            yield _Burst(target, i, node, kind, start, duration, count, phase, seed)

    def _follow_particle_ink(
        self, line: LyricLine, glyph_layers: Mapping[str, _GlyphPaint],
    ) -> tuple[dict[str, tuple[_ParticlePaint, ...]], _ParticleTint | None]:
        """Resolve solid character palettes and the line sparkle's position-dependent color."""
        followed: dict[str, tuple[_ParticlePaint, ...]] = {}
        role_tint = None
        if not isinstance(self.particle_color, str) or self.particle_color == "illustrated":
            return followed, role_tint
        assert self.after_fill is not None and self.before_fill is not None
        painted = {n.id: n for n in _walk(line)}
        centers: list[tuple[float, Color]] = []
        for target, glyph, _, _ in line._glyph_regions(automatic=False):
            if target.role != "character":
                continue
            inks: list[_ParticlePaint] = []
            glyph_paint = glyph_layers.get(target.node_id)
            waiting = glyph_paint.base if glyph_paint else None
            highlight_layers = glyph_paint.highlights[0] if glyph_paint and glyph_paint.highlights else None
            for mode, source, layers, fallback in (
                ("follow_before", self.base_material, waiting, self.before_fill),
                ("follow_after", self.material, highlight_layers, self.after_fill),
            ):
                if self.particle_color not in (mode, "follow_mix"):
                    continue
                piece = painted[layers.face.id] if layers else (
                    painted.get(target.node_id) if mode == "follow_before" else None
                )
                ink = _particle_ink(source, target, piece, fallback)
                if self.particle_layers == "solid" or piece is None:
                    inks.append(ink)
                    continue
                em = target.em_size or max(1, target.center.y * 2)
                strokes = self.particle_layers in ("stroke", "all")
                decor = self.particle_layers in ("decor", "all")
                border = min(0.25, piece.state.border / em) if strokes else 0
                halo = painted[layers.glow.id] if layers and layers.glow else None
                rim = None
                outer = _hard_rim(
                    painted[layers.secondary.id] if layers and layers.secondary else halo,
                    piece.state.border,
                )
                if strokes and outer:
                    extra = min(0.25, (outer.state.border - piece.state.border) / em)
                    rim = Glow(outer.state.outline, border=border + extra, opacity=outer.state.opacity)
                soft = None
                offset = Vec2()
                if decor:
                    if halo and halo.state.blur:
                        if self.particle_glow_concentration >= 0 and halo.state.opacity:
                            soft = Glow(halo.state.outline, blur=halo.state.blur / em, opacity=halo.state.opacity)
                    else:
                        offset = piece.state.shadow * self.particle_size
                inks.append(replace(ink, outline=piece.state.outline, border=border, glow=rim,
                                    halo=soft, shadow_offset=offset, concentration=self.particle_glow_concentration))
            followed[target.node_id] = tuple(inks)
            centers.append((glyph.bounds.center, inks[0].fill))
        if self.particle_color != "follow_mix" and len({ink for _, ink in centers}) > 1:
            role_tint = _ParticleTint.from_roles(tuple(centers))
        return followed, role_tint

    def _particles(
        self,
        line: LyricLine,
        nodes: dict[str, SceneObject],
        additions: dict[str, list[SceneObject]],
        glyph_layers: Mapping[str, _GlyphPaint],
        *,
        transitions: bool,
    ) -> LyricLine:
        plans = tuple(self._burst_plans(line, nodes))
        active = [(i, p) for i, p in enumerate(plans) if (p.phase != "timing") == transitions]
        if not active:
            return line
        followed, role_tint = self._follow_particle_ink(line, glyph_layers)
        line_particles: list[SceneObject] = []
        for plan_index, plan in active:
            target, node, kind = plan.target, plan.node, plan.kind
            entering, exiting = plan.phase == "entry", plan.phase == "exit"
            em = target.em_size or max(1, target.center.y * 2)
            seed = self.seed + (line.track_index & 0xFFFF) * 0x9E37 + plan.seed_offset
            display = line.lifetime if entering or exiting else None
            palette = self.particle_color
            pens: tuple[_ParticlePaint, ...] = ()
            if palette == "illustrated":
                if display is None:
                    colors = (Color(255, 255, 255),)
                elif kind.startswith("snow"):
                    colors = (Color(242, 248, 255), Color(191, 223, 255))
                else:
                    colors = (Color(255, 183, 197), Color(255, 215, 224))
            elif isinstance(palette, str):
                paints = followed[target.node_id]
                colors = tuple(paint.fill for paint in paints)
                if (self.particle_layers != "solid" and kind != "ripple"
                        and (kind != "sparkle" or palette == "follow_mix")):
                    pens = paints
            elif isinstance(palette, tuple):
                colors = (palette[0],) if palette[0] == palette[1] else palette
            else:
                assert isinstance(palette, Color)
                colors = (palette,)
            if kind == "sparkle":
                bounds = line.layout.body.bounds
                center, box = (
                    Vec2(bounds.center, bounds.middle),
                    Vec2(bounds.width, bounds.height),
                )
                destination = line_particles
            else:
                # The pen origin can sit inside the lyric cell. Particle spread
                # uses the entire measured cell, independent of that offset.
                cell = line.layout.body.characters[plan.glyph_index].bounds
                center = node.state.transform.apply(target.center)
                box = Vec2(cell.width, cell.height)
                destination = additions.setdefault(node.id, [])
            context = ParticleContext(
                f"{node.id}/{self.id}:particle:{plan_index}",
                plan.start,
                seed,
                center,
                line.origin,
            )
            fields: tuple[_ParticleTint | None, ...] = ()
            if kind == "sparkle" and palette in ("follow_before", "follow_after"):
                fields = (role_tint,)
            elif palette in ("follow_before", "follow_after", "follow_mix") and self.particle_layers != "solid":
                bounds = line.layout.body.bounds
                # Character ornaments move in their parent's local coordinates;
                # sparkle already uses the whole line's coordinate system.
                left = bounds.left
                if kind != "sparkle":
                    left += center.x - line.layout.body.characters[plan.glyph_index].bounds.center
                fields = tuple(
                    paint.across_line(left, bounds.width, stroke=bool(pens))
                    for paint in followed[target.node_id]
                )
            if kind in {"sparkle", "twinkle", "twinkle_classic"}:
                destination.extend(
                    star_burst(
                        context,
                        kind,
                        box=box,
                        size=em * self.particle_size,
                        duration=plan.duration,
                        count=plan.count,
                        colors=colors, pens=pens,
                        fields=fields,
                        exiting=exiting,
                        display=display,
                    )
                )
                continue
            # Studio draws the entire first colour burst before the second.
            for stream, color in enumerate(colors):
                radial = None
                if kind == "ripple" and self.particle_layers != "solid" and isinstance(palette, str):
                    gradient = followed[target.node_id][stream].gradient
                    if gradient is not None and gradient.axis == "y":
                        radial = gradient.fill
                for sample, index in enumerate(range(stream, plan.count, len(colors))):
                    particle = ornament(
                        replace(
                            context,
                            id=f"{context.id}:{index}",
                            seed=seed + sample + stream * 0x9E37,
                        ),
                        kind,
                        box=box,
                        em=em,
                        size=em * self.particle_size,
                        index=sample,
                        radial=radial,
                        duration=plan.duration,
                        color=color,
                        entering=entering,
                        exiting=exiting,
                        display=display,
                    )
                    if particle is not None:
                        destination.extend(painted_particle(
                            particle, pens[stream] if pens else None, fields[stream] if fields else None,
                        ))
        if not transitions and line._fit_display:
            line = _optional_ornaments(line, tuple(line_particles))
        return replace(line, children=(*line.children, *line_particles))

    def _display_ornaments(
        self, line: LyricLine, glyph_layers: Mapping[str, _GlyphPaint],
    ) -> LyricLine:
        """Place transition decorations on the same allocated clock as their text."""
        nodes = {node.id: node for node in _walk(line)}
        additions: dict[str, list[SceneObject]] = {}
        line = self._particles(line, nodes, additions, glyph_layers, transitions=True)
        paint_edits = GlyphPaintEdits()
        body = line.query("character")
        readings = line.query("ruby")
        ranks = {t.node_id: i for i, t in enumerate((*body, *readings))}
        glyphs = [(False, i) for i in range(len(body))]
        if readings and self.exit_duration > 0 and self.exit in {"char_fade", "spin_flip"} and self.exit_unit != "character":
            positions = {glyph.start: i for i, glyph in enumerate(line.layout.body.characters)}
            hosts = (positions[r.body_start] for r in line.layout.ruby for _ in r.layout.characters)
            glyphs.extend((True, host) for _, host in zip(readings, hosts, strict=True))
        else:
            glyphs.extend((True, 0) for _ in readings)
        plan = _core.ornament_row((line.lifetime.start, line.lifetime.end), (self.entry, self.entry_duration),
                                  (self.exit, self.exit_duration), self.stagger, self.exit_unit == "character", glyphs)
        for target in line.query("character", "ruby"):
            node = nodes[target.node_id]
            if not isinstance(node, TextObject) or not node.text.strip():
                continue
            rank = ranks[target.node_id]
            if plan["scaleBorder"]:
                inks = (nodes[name] for name in (target.node_id, *target.aliases))
                paint_edits.scale(ink for ink in inks if isinstance(ink, TextObject))
            if (releases := plan["releases"]) is not None:
                glyph = glyph_layers.get(node.id)
                backing = ((nodes[layer.id] for layer in (glyph.base.secondary, glyph.base.glow) if layer)
                           if glyph else ())
                paint_edits.release(releases[rank], (ink for ink in (node, *backing) if isinstance(ink, TextObject)))
            if target.role == "ruby":
                continue
            for phase in plan["passes"]:
                entering = phase["entering"]
                kind = self.entry if entering else self.exit
                birth, travel_duration = phase["clocks"][rank]
                if phase["kind"] == "stretch":
                    additions.setdefault(node.id, []).extend(_stretch_halo(
                        node, target.em_size or node.font_size, target.center, f"{node.id}/{self.id}:halo:{kind}",
                        entering, birth, travel_duration, self.shine or node.state.fill, phase["copies"],
                    ))
                    continue
                for copy_index, opacity in phase["copies"]:
                    echo_index = int(copy_index)
                    distance = (target.em_size or node.font_size) * 0.12 * echo_index
                    motion = glow_transition(entering, target.center, echo=distance)
                    echo = edit_record(
                        node,
                        id=f"{node.id}/{self.id}:echo:{kind}:{echo_index}",
                        lifetime=Lifetime(birth, birth + travel_duration),
                        clock_start=birth,
                        animations=(AnimationClip(0, travel_duration, motion),) if type(node) is TextObject else (),
                        clip=None,
                        material=None,
                        reference=None,
                        layer=node.layer - 1,
                        state=edit_record(
                            node.state,
                            fill=self.shine or node.state.fill,
                            blur=0,
                            border=0,
                            shadow=Vec2(),
                            opacity=opacity,
                        ),
                    )
                    if type(node) is not TextObject:
                        echo = echo.animate(motion, duration=travel_duration)
                    additions.setdefault(node.id, []).append(echo)
        return _insert(line, additions, reserve=False, replacements=paint_edits.apply())

    def _scanline_row(
        self, line: LyricLine, glyphs: tuple[tuple[LyricTarget, PositionedText, int, Box], ...],
        painted: dict[str, SceneObject], transformed: bool,
    ) -> _core.ScanlineRow:
        row, _ = line.layout._timing_highlights(wipe=True, reading_units=self.ruby_reading_units, reverse=self.reverse_wipe)
        units: list[dict[str, object]] = []
        for unit, clock in zip(line.layout.lyrics.units, row, strict=True):
            text = line.layout.body.source.text[unit.start:unit.end]
            units.append({
                "active": bool(text.strip()) or any(b > a for a, b, _, _ in clock["parts"]),
                "reading_only": self.ruby_scanline == "reading" and all(s.ruby for s in unit.segments)
                                and any(s.ruby and s.ruby.source.text.strip() for s in unit.segments),
                "end": unit.segments[-1].timing.end if unit.segments else 0.,
            })
        cells: list[dict[str, object]] = []
        for target, glyph, unit_index, box in glyphs:
            reading = target.role == "ruby"
            parts = row[unit_index]["parts"]
            if reading:
                note = target._reading_span or target.timing[0]
                parts = [(note.start, note.end, 0., 1.)]
            if reading and transformed:
                advance = glyph._font_advance
                box = edit_record(box, left=glyph.object.state.position.x, width=glyph.bounds.width if advance is None else advance)
            clip = painted[target.node_id].clip
            if isinstance(clip, _SweepClip) and clip.slope:
                unit = line.layout.lyrics.units[unit_index]
                box = _tilted_sweep_bounds(box, glyph, clip.slope, clip.pivot_y,
                                           single=not reading and unit.start == glyph.start and unit.end == glyph.end)
            cells.append({
                "unit": unit_index, "reading": reading, "axis": (box.left, box.width), "delay": target.delay,
                "parts": parts,
                "notes": [(s.start, s.end) for s in target._visual_timing()],
            })
        return _core.ScanlineRow(units, cells, reverse=self.reverse_wipe, transformed=transformed)

    def _ornaments(self, line: LyricLine, nodes: dict[str, SceneObject],
                   pulses_by_target: dict[str, tuple[_HighlightPulse, ...]], band_start: float | None,
                   widths: dict[float, float], glyph_layers: dict[str, _GlyphPaint]) -> LyricLine:
        additions: dict[str, list[SceneObject]] = {}
        line = self._particles(line, nodes, additions, glyph_layers, transitions=False)
        transition_kinds = {
            "char_drip", "spin_flip",
            "glow_in",
            "glow_out",
            "stretch_in",
            "stretch_out",
            *_PARTICLE_TRANSITIONS,
        }
        if self.entry in transition_kinds or self.exit in transition_kinds | {"char_fade"}:
            if line._at_placement is None:
                line = self._display_ornaments(line, glyph_layers)
            else:
                def decorate(placed: LyricLine, entry_scale: float, exit_scale: float) -> LyricLine:
                    return replace(
                        self, entry_duration=self.entry_duration * entry_scale,
                        exit_duration=self.exit_duration * exit_scale,
                    )._display_ornaments(placed, glyph_layers)
                line = replace(line, _at_placement=(*line._at_placement, decorate))
        if "scanline" not in self.highlight and not self.stroke_flash:
            return _insert(line, additions)
        # The front follows glyph motion. Studio flashes the original measured outline.
        aliases: dict[str, list[str]] = {}
        painted_nodes = {n.id: n for n in _walk(line)} if "scanline" in self.highlight else {}
        paint_edits = GlyphPaintEdits()
        glyphs = tuple(line._glyph_regions(automatic=True))
        # At unit boundaries the moving band can still intersect ink on either side.
        # Use the nearest edge glyph's measured sweep when tracking across added spacing.
        # Body notes share one front. Each annotated unit has its own reading front.
        transformed_band = self.highlight in {"utopia_scanline", "zoom_pulse_scanline"}
        scanline = self._scanline_row(line, glyphs, painted_nodes, transformed_band) if painted_nodes else None
        band_width, band_softness = self._scanline_dimensions(line.layout.script_height)
        reading_hosts = _character_hosts(line) if scanline and line.layout.ruby else {}
        run_spans = _scanline_run_spans(line) if "scanline" in self.highlight else {}
        for slot, (target, glyph, unit, _) in enumerate(glyphs):
            node = nodes[target.node_id]
            if not isinstance(node, TextObject) or not node.text.strip():
                continue
            material: LinearGradient | None = None
            span = run_spans.get(glyph.object.id)
            if span is not None and self.highlight == "zoom_pulse_scanline":
                span = _line_x(glyph, glyph.bounds.left, glyph.bounds.right)
            before_material = None
            glyph_paint = glyph_layers.get(node.id)
            if self.scanline_mode == "color":
                source = _style_material(self.scanline_material, target.source_style)
                material = _scanline_brush(source, target, span, None)
                if material is None:
                    material = _resolve_material(source, line, target)
                if isinstance(material, LinearGradient) and material.fill is not None:
                    material = replace(material, outline=material.fill)
            elif self.scanline_mode in {"brighten", "follow_before", "follow_after"} and painted_nodes:
                if self.scanline_mode != "follow_after":
                    field = _scanline_brush(self.base_material, target, span, painted_nodes[target.node_id].material)
                    if isinstance(field, LinearGradient):
                        before_material = _brighten_gradient(field, self.scanline_brightness)
                if self.scanline_mode != "follow_before":
                    highlight_material = next(
                        (layers.face.material for layers in glyph_paint.highlights if layers.face.material),
                        None,
                    ) if glyph_paint else None
                    field = _scanline_brush(self.material, target, span, highlight_material)
                    if isinstance(field, LinearGradient):
                        material = _brighten_gradient(field, self.scanline_brightness)
            if scanline is not None:
                if isinstance(band_width, PaintInput):
                    assert band_width.control is not None and band_width.control.bounds is not None
                    width = band_width.control.bounds[1]
                else:
                    width = _width(band_width, node.font_size, line.layout.script_height, f"{node.id}: scanline_width")
                if isinstance(band_softness, PaintInput):
                    assert band_softness.control is not None and band_softness.control.bounds is not None
                    softness = band_softness.control.bounds[1]
                else:
                    softness = _width(band_softness, node.font_size, line.layout.script_height, f"{node.id}: scanline_softness")
                if width == 0:
                    raise ValueError(f"{node.id}: scanline_width must be positive")
                assert glyph.layout_scale is not None
                scale = glyph.layout_scale
                ink = glyph.ink_bounds or glyph.bounds
                base = painted_nodes[target.node_id]
                highlight_piece = (
                    painted_nodes[glyph_paint.highlights[0].face.id]
                    if glyph_paint and glyph_paint.highlights else None
                )
                rims = _hard_rims(glyph_paint, node.state.border, painted_nodes)
                host_pens = None
                if target.role == "ruby":
                    host = nodes[reading_hosts[target.node_id].node_id]
                    border = host.state.border
                    host_rims = (_hard_rims(glyph_layers.get(host.id), border, painted_nodes)
                                 if self.scanline_mode == "color" else (None, None))
                    host_pens = (border, host_rims[0].state.border if host_rims[0] else border,
                                 host_rims[1].state.border if host_rims[1] else border)
                sides = ((highlight_piece, base) if isinstance(highlight_piece, TextObject)
                         and isinstance(base, TextObject) else None)
                keyed_pair = sides is not None and all(isinstance(piece.clip, RectangleClip)
                    and isinstance(piece.clip.deform, RectangleKeyframes) for piece in sides)
                rim_brush = material if self.scanline_mode == "color" else None
                style = _core.scanline_paint(
                    mode=self.scanline_mode, brightness=self.scanline_brightness, border=node.state.border,
                    opacity=node.state.opacity, rims=tuple((r.state.border, r.state.opacity) if r else None for r in rims),
                    host=host_pens, feather=widths[glyph.object.font_size], softness=softness, keyed_pair=keyed_pair,
                    face_compatible=keyed_pair and sides is not None and _compatible_brushes(
                        sides[0].material, sides[1].material, material, before_material,
                    ),
                    rim_compatible=rim_brush is None or _compatible_brushes(rim_brush), solid_rim=rim_brush is None,
                    solid_face=material is None and before_material is None, adjustable=self._adjustable_scanline_geometry,
                    shader=self._shader_scanline, transformed=transformed_band,
                )
                slope, pivot_y = (base.clip.slope, base.clip.pivot_y) if isinstance(base.clip, _SweepClip) else (0.0, 0.0)
                top, bottom, plans, band_paths = scanline.paint(
                    slot, (ink.left, ink.top, ink.width, ink.height), glyph.bounds.top, glyph.object.state.position,
                    scale, slope, pivot_y, node.time_origin, width, style, band_start,
                    (p.band_parameters() for p in pulses_by_target.get(target.node_id, ())),
                )
                # A paired rim and face can paint the same path on the same rows.
                # Their editable nodes can then refer to one immutable material.
                shared_tints: dict[tuple[int, float, float], MaterialClip] = {}
                for plan in plans if band_paths else ():
                    if plan["rim"]:
                        after_rim, waiting_rim = rims
                        assert after_rim is not None and waiting_rim is not None
                        layer = _ScanlineLayer(after_rim, rim_brush, None, (after_rim, waiting_rim))
                    else:
                        border = style["pen"]
                        band_node = edit_record(node, state=edit_record(node.state, border=border)) if border is not None else node
                        layer = _ScanlineLayer(band_node, material, before_material, sides if plan["paired"] else None)
                    strip_top, strip_bottom = (-65536, 65536) if plan["fullHeight"] else (top, bottom)
                    action = plan["action"]
                    if action in ("tint", "overlay"):
                        tint_sides = action == "tint"
                        assert self.scanline_color is not None
                        for index, path in enumerate(band_paths):
                            start, stop = path.records[0], path.records[-3]
                            if stop <= start:
                                continue
                            drawing = layer.drawing
                            if not tint_sides and (drawing.lifetime.start >= drawing.time_origin + stop
                                    or drawing.lifetime.end <= drawing.time_origin + start or strip_bottom <= strip_top):
                                continue
                            tint_key = (index, strip_top, strip_bottom)
                            effect = shared_tints.get(tint_key) if tint_sides else None
                            if effect is None:
                                tint = _ScanlineTint(
                                    _PaintTrack._from_data(path.front),
                                    _PaintTrack._from_data(path.inverse_scale),
                                    Vec2(1, slope), slope * pivot_y, self.scanline_color,
                                    band_width if isinstance(band_width, PaintInput) else width,
                                    band_softness if isinstance(band_softness, PaintInput) else softness,
                                    Vec2(strip_top, strip_bottom),
                                    self.scanline_strength, float(not tint_sides),
                                )
                                effect = MaterialClip(
                                    effect=tint, target="all",
                                    start=start if tint_sides else min(0, local_seconds(drawing.lifetime.start, drawing.time_origin)),
                                    duration=stop - start if tint_sides else None,
                                )
                                if tint_sides:
                                    shared_tints[tint_key] = effect
                            if tint_sides:
                                assert layer.sides is not None
                                paint_edits.tint(effect, layer.sides)
                                continue
                            # Keep the host lifetime so later lyric bindings can
                            # animate this alias with the same clock as the glyph.
                            # The mask gates both draw indexing and visibility.
                            bounds = (-65536, strip_top, 65536, strip_bottom)
                            empty = (0, strip_top, 0, strip_bottom)
                            gate = RectangleKeyframes((
                                (start, empty), (start, bounds), (stop, bounds), (stop, empty),
                            ))
                            overlay = edit_record(
                                drawing, id=f"{drawing.id}/{self.id}:front:{index}",
                                animations=(), material=None, reference=None,
                                clip=RectangleClip(*bounds, space="local", deform=gate),
                                layer=drawing.layer + 2,
                                material_effects=(effect,),
                                state=edit_record(drawing.state, blur=0, shadow=Vec2()),
                            )
                            additions.setdefault(drawing.id, []).append(overlay)
                            aliases.setdefault(target.id, []).append(overlay.id)
                        continue
                    if action in ("outsideStrips", "cappedStrips"):
                        assert layer.sides is not None
                        highlight, waiting = layer.sides
                        left_piece, right_piece = (waiting, highlight) if self.reverse_wipe else (highlight, waiting)
                        cap_rows = (top, bottom) if action == "cappedStrips" else None
                        for outside, caps in _outside_fronts(left_piece, right_piece, band_paths, width, cap_rows):
                            if caps:
                                additions.setdefault(outside.id, []).extend(caps)
                                aliases.setdefault(target.id, []).extend(cap.id for cap in caps)
                            paint_edits.substitute(outside)
                    for index, band_path in enumerate(band_paths):
                        for front in self._scanline(
                            layer, index, band_path, width, softness, strip_top, strip_bottom,
                            slope=slope, pivot_y=pivot_y,
                        ):
                            additions.setdefault(layer.drawing.id, []).append(front)
                            aliases.setdefault(target.id, []).append(front.id)
            if not self.stroke_flash or target.role != "character":
                continue
            outline = outline_text(node)
            if outline.path is None:
                continue
            pen = max(2 * node.state.border, (target.em_size or node.font_size) * 0.03)
            path = outline.path
            paint = contour_stroke(path, 0.8 * pen)

            for index, span in enumerate(line.layout.lyrics.units[unit]._body_timing()):
                onset = span.start + target.delay
                end = min(node.lifetime.end, onset + 0.24)
                if end <= onset:
                    continue
                duration = end - onset

                copy = PathObject(
                    id=f"{node.id}/{self.id}:flash:{index}",
                    shader_paint=paint,
                    filled=False,
                    lifetime=Lifetime(onset, end),
                    origin=node.origin,
                    # Draw after this glyph's hard scanline and before foreground ornaments.
                    layer=node.layer + 2,
                    state=edit_record(node.state, opacity=0, fill=self.shine or node.state.fill,
                                  outline=self.shine or node.state.outline, border=0, blur=0, shadow=Vec2()),
                    path=path,
                ).animate(
                    stroke_flash(pen, duration),
                    duration=duration,
                )
                additions.setdefault(node.id, []).append(copy)
        result = _insert(line, additions, replacements=paint_edits.apply())
        return replace(
            result,
            targets=tuple(
                edit_record(t, aliases=(*t.aliases, *aliases.get(t.id, ()))) if t.id in aliases or type(t) is not LyricTarget else t
                for t in result.targets
            ),
        )
