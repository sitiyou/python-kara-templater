"""Named highlight ownership projected into common masks."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from functools import partial
from itertools import pairwise
from math import hypot, radians, tan
from struct import Struct
from typing import Literal

from .._core import (
    HighlightCoverage,
    HighlightStack,
    arrival_clocks,
    arrival_region,
    guide_projection,
    highlight_paint,
    highlight_regions,
    highlight_windows,
    lyric_wipe_layers,
    project_front,
)
from .._scene_records import edit_record, scene_record
from ..composition import _ASS_BLUR_TO_SIGMA, Color, Glow, SecondaryOutline
from ..document_text import TimedTextSpan
from ..fronts import Crossing, FrontTarget, LyricFront
from ..geometry import Box, Region, Vec2, finite, union_regions
from ..lyric_line import LyricLine, LyricTarget, _line_x
from ..paint_fields import (
    ColorRamp,
    ColorStop,
    LinearGradient,
    MaterialClip,
    _PaintTrack,
)
from ..parameters import LengthExpr, _width
from ..scene import (
    ObjectGroup,
    PathObject,
    RectangleFunction,
    RectangleKeyframes,
    SceneObject,
    TextObject,
    _CellWipeClip,
    _LyricPaintClip,
    _map_tree,
    _painted_ink,
    _SweepClip,
)
from ..scene_animation import (
    StatePatch,
    TimeSpan,
    VisualState,
    linear_rate,
    smooth_rate,
    smoother_rate,
)
from ..text.layout import PositionedText
from ..text_geometry import _VectorGuideText
from .layout import _after_onset
from .materials import _GlowMix

type LyricGlow = Glow | Callable[[LyricLine, LyricTarget], Glow | None] | None

type _ResolvedStyleMaterial = LinearGradient | Callable[[LyricLine, LyricTarget], LinearGradient | None] | None
type LyricMaterial = _ResolvedStyleMaterial | Mapping[str, LyricGradient]


def _style_material(source: LyricMaterial, style: str | None) -> _ResolvedStyleMaterial:
    if isinstance(source, Mapping):
        gradient = source.get(style) if style is not None else None
        if gradient is not None and not isinstance(gradient, LyricGradient):
            raise TypeError("style material must be a LyricGradient")
        return gradient
    return source


def _resolve_material(
    source: LyricMaterial, line: LyricLine, target: LyricTarget,
    character: PositionedText | None = None,
) -> LinearGradient | None:
    source = _style_material(source, target.source_style)
    value = source(line, target) if callable(source) else source
    if (character is not None and isinstance(source, LyricGradient)
            and source.axis == "x" and isinstance(value, LinearGradient) and value.fill is not None):
        # A body-wide brush only needs its stops under this glyph's fill.
        # Include overhangs and an antialiasing pixel on either edge.
        assert character.layout_scale is not None
        ink = character.ink_bounds or character.bounds
        left, right = _line_x(character, ink.left, ink.right)
        left -= 1
        right += 1
        value = replace(value, fill=ColorRamp((
            ColorStop(left, value.fill.at(left)),
            *(s for s in value.fill.stops if left < s.position < right),
            ColorStop(right, value.fill.at(right)),
        )))
    if value is not None and not isinstance(value, LinearGradient):
        raise TypeError("lyric material factory must return a LinearGradient or None")
    return value


@dataclass(frozen=True)
class LyricGradient:
    """A fill or outline gradient on measured lyrics. Vertical colors span each glyph.
    Horizontal colors span all body glyphs sharing an ASS style and their readings.

    positions are fractions of the measured span in strictly increasing order.
    Colors are evenly spaced by default and held outside the first and last stops.
    channel selects the fill, primary outline or both.

    Pass as material to LyricHighlights.from_timing. Coordinates are derived
    from undecorated glyph bounds. This factory produces an
    ordinary LinearGradient and inherits its renderer restrictions.
    """

    colors: tuple[Color, ...]
    axis: Literal["x", "y"] = "y"
    positions: tuple[float, ...] | None = None
    channel: Literal["fill", "outline", "both"] = "fill"

    def __post_init__(self) -> None:
        if self.channel not in ("fill", "outline", "both"):
            raise ValueError("lyric gradient channel must be fill, outline or both")
        positions = self.positions
        if positions is not None and (
            len(positions) != len(self.colors)
            or any(not 0 <= p <= 1 for p in positions)
            or any(a >= b for a, b in pairwise(positions))
        ):
            raise ValueError("lyric gradient needs one increasing position in [0, 1] per color")
        if self.axis not in ("x", "y"):
            raise ValueError("lyric gradient axis must be x or y")
        if len(self.colors) < 2 or not all(isinstance(c, Color) for c in self.colors):
            raise ValueError("lyric gradient needs at least two Color values")

    def __call__(self, line: LyricLine, target: LyricTarget) -> LinearGradient:
        """Resolve a local gradient once during lyric preparation."""
        left, right = 0.0, 2 * target.center.y
        if self.axis == "x":
            if target._line_x is None:
                raise ValueError("horizontal lyric gradient needs a measured lyric target")
            left, right = target._line_x
        return self._between(left, right)

    def _between(self, left: float, right: float) -> LinearGradient:
        extent = right - left
        if extent <= 0:
            raise ValueError("lyric gradient needs a positive measured glyph extent")
        positions = self.positions
        ramp = ColorRamp(tuple(
            ColorStop(left + (extent * positions[i] if positions is not None
                              else extent * i / (len(self.colors) - 1)), color)
            for i, color in enumerate(self.colors)
        ))
        return LinearGradient(
            fill=ramp if self.channel in ("fill", "both") else None,
            outline=ramp if self.channel in ("outline", "both") else None,
            axis=self.axis, space="local",
        )


def _hard_glow_border(glow: LyricGlow) -> float:
    return glow.border if isinstance(glow, Glow) and not glow.blur and glow.opacity else 0


def _resolve_glow(
    glow: LyricGlow, line: LyricLine, target: LyricTarget
) -> Glow | None:
    if glow is None or isinstance(glow, Glow):
        return glow
    value = glow(line, target)
    if value is not None and not isinstance(value, Glow):
        raise TypeError("lyric glow factory must return Glow or None")
    return value


@dataclass(frozen=True)
class HighlightPass:
    """One horizontal pass, with absolute seconds and measured line-local x.

    reverse starts the front at the right edge and grows ownership to the left.

    round identifies repeat groups; reset discards previous rounds. rate receives
    normalized progress. Declared breakpoints are seconds from the pass start.
    A zero-duration pass reveals its entire region at its start, as ASS k0 does.
    """

    time: TimeSpan
    region: Region
    round: int = 0
    rate: Callable[[float], float] = linear_rate
    breakpoints: tuple[float, ...] = ()
    inverse_rate: Callable[[float], float] | None = None
    reverse: bool = False

    def _edges(self, region: Region) -> tuple[float, float]:
        return (region.right, region.left) if self.reverse else (region.left, region.right)

    def __post_init__(self) -> None:
        finite(*self.breakpoints)
        if self.time.start < 0:
            raise ValueError("highlight pass needs a nonnegative start")
        if type(self.round) is not int or self.round < 0:
            raise ValueError("highlight round must be a nonnegative integer")
        if any(t < 0 or t > self.time.duration for t in self.breakpoints):
            raise ValueError("highlight breakpoint lies outside pass duration")

    def front(self, time: float) -> float:
        """Return the line-local front coordinate at absolute Scene seconds."""
        start, end = self._edges(self.region)
        if self.time.duration == 0:
            return start if time < self.time.start else end
        if time <= self.time.start:
            return start
        if time >= self.time.end:
            return end
        value = self.rate((time - self.time.start) / self.time.duration)
        finite(value)
        return start + (end - start) * max(0, min(1, value))

    def arrival(self, x: float) -> float | None:
        """Return an exact crossing clock using a declared monotone inverse.

        Arbitrary forward callbacks cannot be reliably inverted by sampling.
        A nonlinear rate therefore needs inverse_rate for arrival bindings.
        """
        if not self.region.left <= x <= self.region.right or not self.region.width:
            return None
        if self.time.duration == 0:
            return self.time.start
        start, end = self._edges(self.region)
        progress = (x - start) / (end - start)
        if self.inverse_rate is not None:
            fraction = self.inverse_rate(progress)
        elif self.rate is linear_rate:
            fraction = progress
        else:
            raise ValueError("nonlinear highlight arrival requires inverse_rate")
        finite(fraction)
        if not 0 <= fraction <= 1:
            raise ValueError("inverse_rate must return a time fraction in 0..1")
        return self.time.start + fraction * self.time.duration


@dataclass(frozen=True)
class _PassFront:
    passes: tuple[HighlightPass, ...]
    source_origin: float

    def at(self, seconds: float, /) -> float:
        t = seconds + self.source_origin
        active = next((p for p in reversed(self.passes) if p.time.start <= t), self.passes[0])
        return active.front(t)


class _PassCrossings(_PassFront):
    def crossings(self, position: float, /) -> tuple[Crossing, ...]:
        events: list[Crossing] = []
        for sweep in self.passes:
            start, _ = sweep._edges(sweep.region)
            if position != start and (arrival := sweep.arrival(position)) is not None:
                events.append(Crossing(arrival - self.source_origin, -1 if sweep.reverse else 1))
        return tuple(events)


_FRONT_CELL = Struct("<8d")


def _front_cell(cell: Box, body: Region, drawing: Region) -> bytes:
    return _FRONT_CELL.pack(cell.left, cell.top, cell.width, cell.height,
                            body.left, body.right, drawing.left, drawing.right)


@dataclass(frozen=True)
class _ProjectedFront:
    span: HighlightPass
    vertical: bool
    cells: bytes

    def __call__(self, time: float) -> Vec2:
        return project_front(self.cells, self.span.front(time), self.vertical)

    def __setstate__(self, state: dict[str, object]) -> None:
        # Old saved rows contain (Box, source Region, drawing Region) triples.
        if isinstance(cells := state["cells"], tuple):
            state["cells"] = b"".join(_front_cell(*cell) for cell in cells)
        vars(self).update(state)


@dataclass(frozen=True)
class Highlight:
    """A named paint contribution for one lyric unit, independent of Track streams."""

    id: str
    unit: int
    passes: tuple[HighlightPass, ...]
    paint: StatePatch
    priority: int = 0
    repeat: Literal["hold", "reset"] = "hold"
    end: Literal["hold", "hide"] = "hold"
    glow: LyricGlow = None
    material: LyricMaterial = None
    secondary_outline: SecondaryOutline | None = None

    def __post_init__(self) -> None:
        if (
            not self.id
            or type(self.unit) is not int
            or self.unit < 0
            or not self.passes
        ):
            raise ValueError("highlight needs identity, unit and passes")
        if self.repeat not in ("hold", "reset") or self.end not in ("hold", "hide"):
            raise ValueError("invalid highlight lifecycle")
        if not self.paint.channels <= frozenset(
            ("fill", "outline", "border", "blur", "shadow", "opacity", "face_opacity")
        ):
            raise ValueError("highlight paint cannot change layout geometry")
        self.paint.interpolate(VisualState(), 1)
        for before, after in zip(self.passes, self.passes[1:], strict=False):
            if before.time.end > after.time.start or before.round > after.round:
                raise ValueError("highlight passes must be ordered and nonoverlapping")

    def regions(self, time: float) -> tuple[Region, ...]:
        """Resolve owned regions at absolute seconds, applying repeat/end policy."""
        if self.end == "hide" and time >= self.passes[-1].time.end:
            return ()
        started = tuple(span for span in self.passes if span.time.start <= time)
        if self.repeat == "reset" and started:
            started = tuple(span for span in started if span.round == started[-1].round)
        return union_regions(
            (Region(span.front(time), span.region.right) if span.reverse
             else Region(span.region.left, span.front(time)))
            for span in started
        )


@dataclass(frozen=True)
class _TimingHighlights:
    paint: StatePatch
    glow: LyricGlow
    material: LyricMaterial = None
    wipe: bool = True
    reverse: bool = False
    ruby_reading_units: bool = False

    segment_colors: Mapping[tuple[int, int], Color] | None = None

    ruby_fill: Color | None = None
    secondary_outline: SecondaryOutline | None = None

    def interval(self, start: float, end: float) -> TimeSpan:
        return TimeSpan(start, end if self.wipe else start)

    def for_target(self, highlight: Highlight, target: LyricTarget, glyph: PositionedText) -> Highlight:
        if self.wipe and isinstance(glyph.object, _VectorGuideText) and all(
            p.time.duration == 0 for p in highlight.passes
        ):
            def after_start(p: HighlightPass) -> HighlightPass:
                start = _after_onset(p.time.start, glyph.object.lifetime.end)
                return replace(p, time=TimeSpan(start, start))
            return replace(highlight, passes=tuple(after_start(p) for p in highlight.passes))
        if target.role != "ruby":
            return highlight
        paint = highlight.paint if self.ruby_fill is None else edit_record(highlight.paint, fill=self.ruby_fill)
        if not self.wipe and len(highlight.passes) == 1 and not isinstance(highlight, _SegmentHighlight):
            return highlight if paint is highlight.paint else replace(highlight, paint=paint)
        clock = target._reading_span if self.wipe and target._reading_span else target.timing[0]
        interval = self.interval(clock.start, clock.end)
        region = Region(min(p.region.left for p in highlight.passes),
                        max(p.region.right for p in highlight.passes))
        if isinstance(highlight, _SegmentHighlight):
            region = highlight.axis
        return replace(highlight, paint=paint, passes=(HighlightPass(interval, region, reverse=self.reverse),))

    def __call__(self, line: LyricLine) -> tuple[Highlight, ...]:
        layout = line.layout
        row, colors = layout._timing_highlights(wipe=self.wipe, reading_units=self.ruby_reading_units,
                                                 reverse=self.reverse, colors=self.segment_colors)
        result: list[Highlight] = []
        for index, unit in enumerate(row):
            for layer in unit["layers"]:
                segment = layer["segment"]
                passes = tuple(HighlightPass(TimeSpan(a, b), Region(l, r), round=round_id, reverse=layer["reverse"])
                               for a, b, l, r, round_id in layer["passes"])
                paint = self.paint
                if layer["color"] is not None:
                    paint = edit_record(paint, fill=colors[index, segment if segment is not None else 0])
                name = f"timing:{index}"
                if segment is None:
                    highlight = Highlight(name, index, passes, paint, glow=self.glow, material=self.material,
                                          secondary_outline=self.secondary_outline, repeat="reset" if layer["reset"] else "hold")
                else:
                    source = layout.lyrics.units[index]
                    highlight = _SegmentHighlight(
                        f"{name}:{segment}", index, passes, paint, glow=self.glow, material=self.material,
                        secondary_outline=self.secondary_outline, reading=source.segments[segment].timing,
                        axis=_sweep_axis(layout.body.range_bounds(source.start, source.end), layout._vertical),
                    )
                result.append(highlight)
        return tuple(result)


@dataclass(frozen=True, kw_only=True)
class _SegmentHighlight(Highlight):
    reading: TimedTextSpan
    axis: Region


def _sweep_axis(box: Box, vertical: bool) -> Region:
    return Region(box.top, box.top + box.height) if vertical else Region(box.left, box.right)


_EDGE_SECONDS = 0.02
_ITALIC_SWEEP_ANGLE = 19.0


def _check_sweep_angle(angle: float | None) -> None:
    if angle is None:
        return
    finite(angle)
    if not -90 < angle < 90:
        raise ValueError("sweep_angle must be between -90 and 90 degrees")


def _tilted_sweep_bounds(
    box: Box, glyph: PositionedText, slope: float, pivot_y: float, *, single: bool = False
) -> Box:
    """Extend the traverse to cover the whole timed unit with a tilted front."""
    if not slope:
        return box
    scale = glyph.layout_scale
    assert scale is not None
    node = glyph.object
    if single and isinstance(node, _VectorGuideText) and node.outline.path is not None:
        # A narrow guide can already be parallel to its front. Traverse its
        # projected ink for the full beat instead of the surrounding box.
        left, width = guide_projection(node.outline.path, slope, pivot_y)
        border = node.state.border * hypot(1, slope * scale.x / scale.y)
        return edit_record(box, left=node.state.position.x + left * scale.x - border,
                       width=width * scale.x + 2 * border)
    pivot = node.state.position.y + pivot_y * scale.y
    expansion = abs(slope) * scale.x / scale.y * max(
        abs(box.top - pivot), abs(box.top + box.height - pivot)
    )
    return edit_record(box, left=box.left - expansion, width=box.width + 2 * expansion)


def _coverage(highlights: tuple[Highlight, ...], time: float, mode: str,
              project: dict[str, object] | None = None) -> HighlightCoverage:
    # Arbitrary Python priorities only need their ordering on the wire.
    ranks = {p: i for i, p in enumerate(sorted({h.priority for h in highlights}))}
    layers: list[dict[str, object]] = [
        {"priority": ranks[h.priority], "regions": [(r.left, r.right) for r in h.regions(time)]} for h in highlights
    ]
    result = highlight_regions(mode, layers, project)
    for first, second in result["comparisons"]:
        a, b = highlights[first], highlights[second]
        if (a.paint, a.glow, a.material, a.secondary_outline) != (b.paint, b.glow, b.material, b.secondary_outline):
            if mode == "union":
                raise ValueError("union highlights require identical appearance at overlaps")
            raise ValueError("conflicting equal-priority highlights")
    return result


def _resolve_region_owners(
    highlights: tuple[Highlight, ...], time: float, mode: str
) -> tuple[tuple[Region, tuple[str, ...]], ...]:
    return tuple((Region(*region), tuple(highlights[i].id for i in owners))
                 for region, owners in _coverage(highlights, time, mode)["strips"])


@scene_record
@dataclass(frozen=True, kw_only=True)
class _FeatheredWipeClip(_SweepClip):
    """Mix incoming ink into the highlight layer behind its moving right edge."""
    width: float
    before_fill: Color
    before_outline: Color
    before_gradient: LinearGradient | None = None
    front_color: Color | None = None


@dataclass(frozen=True)
class _HighlightClipPlan:
    highlights: tuple[Highlight, ...]
    mode: str
    highlight_id: str | None
    time_origin: float
    target_delay: float
    # Map line-space body regions onto this glyph's local coordinates.
    body: Region
    drawing: Region
    glyph_left: float
    scale: float
    local_y: bool = False
    edge_duration: float = _EDGE_SECONDS
    slope: float = 0.0
    pivot_y: float = 0.0

    def strip(self, left: float, right: float) -> tuple[float, float, float, float]:
        if self.local_y:
            return -65536, left, 65536, right
        return left, -65536, right, 65536

    @property
    def breakpoints(self) -> tuple[float, ...]:
        return tuple(
            sorted(
                {
                    t + self.target_delay - self.time_origin
                    for h in self.highlights
                    for span in h.passes
                    for t in (
                        span.time.start,
                        span.time.end,
                        *(span.time.start + t for t in span.breakpoints),
                    )
                }
            )
        )

    def paint_stack(self) -> HighlightStack:
        priorities = tuple(h.priority for h in self.highlights)
        if any(type(p) is not int or not -(1 << 63) <= p < (1 << 63) for p in priorities):
            # Only relative priority matters, even for arbitrary-size Python integers.
            ranks = {p: i for i, p in enumerate(sorted(set(priorities)))}
            priorities = tuple(ranks[p] for p in priorities)
        return ((self.body.left, self.body.right), tuple(
            (priority, tuple((p.region.left, p.region.right, bool(p.reverse)) for p in h.passes))
            for priority, h in zip(priorities, self.highlights, strict=True)
        ))

    def wipe_layers(self, padding: float, feather: float, halo_padding: float | None) -> tuple[
        tuple[RectangleKeyframes, RectangleKeyframes], _PaintTrack | None,
    ]:
        passes = self.highlights[0].passes
        waiting, sung, halo = lyric_wipe_layers(
            (self.time_origin, self.target_delay, self.body.left, self.body.width, self.drawing.left,
             self.drawing.right, self.glyph_left, self.scale, padding, feather, self.edge_duration),
            ((p.time.start, p.time.end, p._edges(p.region)[1]) for p in passes),
            reverse=passes[0].reverse, vertical=self.local_y, halo_padding=halo_padding,
        )
        return ((RectangleKeyframes._from_records(waiting), RectangleKeyframes._from_records(sung)),
                _PaintTrack._from_data(halo) if halo is not None else None)

    def projection(self) -> dict[str, object]:
        owner = next((i for i, h in enumerate(self.highlights) if h.id == self.highlight_id), None)
        return {
            "owner": owner, "complement": self.highlight_id is None, "body": (self.body.left, self.body.right),
            "drawing": (self.drawing.left, self.drawing.right), "glyphLeft": self.glyph_left, "scale": self.scale,
        }


@dataclass(frozen=True)
class _HighlightStrip:
    ownership: _HighlightClipPlan
    index: int

    def __call__(self, time: float) -> tuple[float, float, float, float] | None:
        plan = self.ownership
        regions = _coverage(plan.highlights, plan.time_origin + time - plan.target_delay,
                            plan.mode, plan.projection())["local"]
        return plan.strip(*regions[self.index]) if self.index < len(regions) else None

    def portable(self, first: float, stop: float, fps: float, origin: float) -> dict[str, object] | None:
        plan = self.ownership
        appearances = []
        layers = []
        priorities = {p: i for i, p in enumerate(sorted({h.priority for h in plan.highlights}))}
        for h in plan.highlights:
            if type(h) not in (Highlight, _SegmentHighlight):
                return None
            passes = []
            rounds = {r: i for i, r in enumerate(sorted({p.round for p in h.passes}))}
            for p in h.passes:
                if type(p) is not HighlightPass or type(p.time) is not TimeSpan or type(p.region) is not Region:
                    return None
                if p.rate is linear_rate:
                    rate = "linear"
                elif p.rate is smooth_rate:
                    rate = "smooth"
                elif p.rate is smoother_rate:
                    rate = "smoother"
                else:
                    return None
                passes.append({"time": (p.time.start, p.time.end), "region": (p.region.left, p.region.right),
                               "rate": rate, "round": rounds[p.round], "reverse": p.reverse})
            appearance = h.paint, h.glow, h.material, h.secondary_outline
            if appearance not in appearances:
                appearances.append(appearance)
            layers.append({"priority": priorities[h.priority], "appearance": appearances.index(appearance),
                           "reset": h.repeat == "reset", "hide": h.end == "hide", "passes": passes})
        return {"layers": layers, "mode": plan.mode, "project": plan.projection(),
                "window": (first, stop), "fps": fps, "clockStart": origin, "sourceOrigin": plan.time_origin,
                "delay": plan.target_delay, "index": self.index, "vertical": plan.local_y}


def _blend_halo(
    halo: TextObject | PathObject, after: Color, after_opacity: float,
    ownership: _HighlightClipPlan, sigma: float, front: _PaintTrack,
) -> TextObject | PathObject:
    reverse = ownership.highlights[0].passes[0].reverse
    sign = -1 if reverse else 1
    axis = Vec2(0, sign) if ownership.local_y else Vec2(sign, sign * ownership.slope)
    origin = 0 if ownership.local_y else sign * ownership.slope * ownership.pivot_y
    opacity = max(halo.state.opacity, after_opacity)
    effect = _GlowMix(
        front, axis, origin, sigma, halo.state.fill, after,
        Vec2(halo.state.opacity / opacity, after_opacity / opacity),
    )
    return _painted_ink(
        halo, clip=None, state=edit_record(halo.state, opacity=opacity),
        material_effects=(MaterialClip(
            effect=effect, start=halo.lifetime.start - halo.time_origin, target="all",
        ),),
    )


@dataclass(frozen=True)
class _PaintLayers:
    face: TextObject | PathObject
    secondary: TextObject | PathObject | None
    glow: TextObject | PathObject | None


@dataclass(frozen=True)
class _GlyphPaint:
    base: _PaintLayers
    highlights: tuple[_PaintLayers, ...]


type _HighlightDrawing = tuple[
    LyricTarget, PositionedText, int, Box, tuple[Highlight, ...], LinearGradient | None, Glow | None,
]


@dataclass(frozen=True)
class _PreparedHighlights:
    line: LyricLine
    highlights: tuple[Highlight, ...]
    glyphs: tuple[_HighlightDrawing, ...]
    drawings: tuple[tuple[LyricTarget, PositionedText, int, Box], ...]
    render: Callable[[], tuple[LyricLine, dict[str, _GlyphPaint]]]


@dataclass(frozen=True, kw_only=True)
class LyricHighlights:
    """Build named union/priority/layer highlights with common visual objects.

    Each drawing uses ordinary per-layer alpha, with its glow clipped after blur.
    Existing masks/materials must be composed explicitly instead of overwritten.
    Ownership reaching a unit's outer edges includes its overhang, outline and
    glow, so a completed full-unit highlight owns the complete drawing. Interior
    region edges remain exact cuts. Clip uses disjoint rectangular strips so
    axis-aligned world-space edges share ASS integer pixel boundaries, avoiding
    antialiased vector-mask seams between translucent layers. Rotated/sheared
    masks still use vector clipping. Clip masks use local ±65536 outer bounds;
    use explicit custom masks for drawings outside that range.
    Glow factories receive the line and target once during construction, allowing
    distinct body/ruby geometry without invoking author selection on each frame.
    """

    highlights: tuple[Highlight, ...] | Callable[[LyricLine], tuple[Highlight, ...]]
    mode: Literal["union", "priority", "layer"] = "union"
    glow: LyricGlow = None
    base_paint: StatePatch = StatePatch()
    base_material: LyricMaterial = None
    hook_feather: float | LengthExpr = 0
    edge_duration: float = _EDGE_SECONDS
    blend_glow: bool = True
    front_color: Color | None = None
    secondary_outline: SecondaryOutline | None = None
    sweep_angle: float | None = None

    @property
    def _secondary_width(self) -> float:
        known = (self.highlights,) if isinstance(self.highlights, _TimingHighlights) else self.highlights
        rims = [self.secondary_outline]
        if isinstance(known, tuple):
            rims.extend(h.secondary_outline for h in known)
        return max((rim.width for rim in rims if rim), default=0)

    @property
    def _hard_border(self) -> float:
        borders = [_hard_glow_border(self.glow)]
        if not self.base_paint.blur:
            borders.append((self.base_paint.border or 0) + (self.secondary_outline.width if self.secondary_outline else 0))
        highlights = self.highlights
        known = (highlights,) if isinstance(highlights, _TimingHighlights) else highlights
        if isinstance(known, tuple):
            for h in known:
                if not h.paint.blur:
                    borders.append((h.paint.border or 0) + (h.secondary_outline.width if h.secondary_outline else 0))
                borders.append(_hard_glow_border(h.glow))
        return max(borders)

    @classmethod
    def from_timing(
        cls,
        paint: StatePatch,
        *,
        wipe: bool = True,
        reverse: bool = False,
        ruby_reading_units: bool = False,
        glow: LyricGlow = None,
        base_glow: LyricGlow = None,
        secondary_outline: SecondaryOutline | None = None,
        after_secondary_outline: SecondaryOutline | None = None,
        base_paint: StatePatch | None = None,
        base_material: LyricMaterial = None,
        material: LyricMaterial = None,
        hook_feather: float | LengthExpr = 0,
        segment_colors: Mapping[tuple[int, int], Color] | None = None,
        ruby_fill: Color | None = None,
        edge_duration: float = _EDGE_SECONDS,
        blend_glow: bool = True,
        front_color: Color | None = None,
        sweep_angle: float | None = None,
    ) -> LyricHighlights:
        """Sweep source timing across body/ruby without authoring clip geometry.

        secondary_outline surrounds both states. after_secondary_outline sets the rim after the transition.
        Both can be combined with glow.
        With reverse=True, each timed unit fills from its right edge.
        With wipe=False, each timed unit switches paint at its onset.
        Horizontal sweeps follow the font style by default: italic or oblique
        text uses a slanted front. Set sweep_angle to override its angle in
        degrees, or use 0 for a straight front. Positive angles tilt its top
        to the right, independent of the sweep direction.
        Timing progress uses undecorated measured text bounds. For a single
        linear interval in clip mode, outline/glow margins are traversed in
        separate shoulders before/after timing, reserved automatically. edge_duration
        sets their duration in seconds (default 0.02). segment_colors maps
        (unit index, reading index) to highlight colors. Mapped segments sweep successive
        equal portions of their body, holding their position through rests.
        ruby_fill overrides the highlight fill of all readings independently.
        blend_glow=False gives each side a clipped halo with its own color.
        Contiguous timed readings divide their host wipe equally at reading
        checkpoints. With ruby_reading_units=True, visible reading characters instead
        receive equal distances and empty readings hold position. Each reading retains its individual timing interval.
        Known rectangle keyframes allow continuous native ASS lowering. Repeated
        intervals retain the general ownership evaluator. Source timing clocks stay intact.
        base_material paints the base drawing. material paints the highlight drawing, leaving the separate glow
        color intact. It accepts a LinearGradient or a (line, target) factory called
        once during preparation; use LyricGradient for measured vertical colors.
        Local gradients currently require a
        positive single timing interval and axis-aligned scale/translation.
        base_paint changes only the base drawing; highlight layers retain the
        original appearance before applying paint. Use base_paint with opacity=0
        to reveal text instead of recoloring an already visible baseline.
        """
        return cls(
            highlights=_TimingHighlights(paint, glow, material, wipe, reverse, ruby_reading_units, segment_colors, ruby_fill,
                                         after_secondary_outline or secondary_outline),
            secondary_outline=secondary_outline,
            edge_duration=edge_duration, blend_glow=blend_glow,
            glow=base_glow,
            base_material=base_material,
            hook_feather=hook_feather,
            front_color=front_color,
            sweep_angle=sweep_angle,
            base_paint=StatePatch() if base_paint is None else base_paint,
        )

    def __post_init__(self) -> None:
        finite(self.edge_duration)
        _check_sweep_angle(self.sweep_angle)
        if self.edge_duration < 0:
            raise ValueError("sweep edge duration must be nonnegative")
        if not isinstance(self.hook_feather, LengthExpr):
            _width(self.hook_feather, 0, 0, "hook feather")
        if self.base_paint.channels - {"fill", "outline", "opacity", "border", "blur", "shadow", "face_opacity"}:
            raise ValueError("highlight base paint cannot change geometry")
        if self.mode not in ("union", "priority", "layer"):
            raise ValueError("invalid highlight mode")

    def __call__(self, line: LyricLine) -> LyricLine:
        """Return decorated visuals, reserving each target's shifted pass intervals.

        Pass times use original source seconds. A copied target's delay shifts
        both rendering and required_display; source timing spans stay unchanged.
        """
        return self._prepare_paint(line, self._widths(line)).render()[0]

    def _widths(self, line: LyricLine) -> dict[float, float]:
        layouts = (line.layout.body, *(reading.layout for reading in line.layout.ruby))
        sizes = {c.object.font_size for layout in layouts for c in layout.characters}
        return {s: _width(self.hook_feather, s, line.layout.script_height, f"{line.id}: hook_feather") for s in sizes}

    def _prepare_paint(
        self, line: LyricLine, widths: dict[float, float],
    ) -> _PreparedHighlights:
        """Reserve the time and resolve author brushes before constructing visual layers."""
        highlights = (
            self.highlights
            if isinstance(self.highlights, tuple)
            else self.highlights(line)
        )
        if len({h.id for h in highlights}) != len(highlights):
            raise ValueError("duplicate highlight identities")
        if any(h.unit >= len(line.layout.lyrics.units) for h in highlights):
            raise ValueError("highlight unit is outside lyrics")
        timing = self.highlights if isinstance(self.highlights, _TimingHighlights) else None
        automatic = timing is not None
        if self.sweep_angle and line.layout._vertical:
            raise ValueError("sweep_angle requires horizontal lyrics")
        if self.sweep_angle and not automatic:
            raise ValueError("sweep_angle requires LyricHighlights.from_timing")
        drawings = tuple(line._glyph_regions(automatic=automatic))

        by_unit: dict[int, list[Highlight]] = {}
        for highlight in highlights:
            by_unit.setdefault(highlight.unit, []).append(highlight)

        passes = (
            (highlight.unit, span.time.start, span.time.end,
             self.edge_duration if automatic and len(highlight.passes) == 1 else 0.)
            for highlight in highlights for span in highlight.passes
        )
        windows = highlight_windows(((unit, target.delay) for target, _, unit, _ in drawings), passes)
        required = tuple(TimeSpan(start, end) for start, end in windows)
        if required:
            # Match the same target clock used by the rendering ownership below.
            # Copies shift visuals while retaining original source pass times.
            start = min(line.lifetime.start, *(span.start for span in required))
            end = max(line.lifetime.end, *(span.end for span in required))
            if start != line.lifetime.start or end != line.lifetime.end or line.clock_start is None:
                line = line.with_display(replace(line.lifetime, start=start, end=end))
            line = line._keep_target_catalog(replace(line, required_display=(*line.required_display, *required)))

        def resolve_glyphs() -> Iterator[_HighlightDrawing]:
            for target, character, unit, box in drawings:
                chosen = tuple(by_unit.get(unit, ()))
                if not chosen:
                    continue
                if target.role == "ruby":
                    chosen = tuple(h for h in chosen if not isinstance(h, _SegmentHighlight) or h.reading in target.timing)
                if isinstance(self.highlights, _TimingHighlights):
                    chosen = tuple(self.highlights.for_target(h, target, character) for h in chosen)
                resolved = []
                for highlight in chosen:
                    glow = _resolve_glow(highlight.glow, line, target)
                    material = _resolve_material(highlight.material, line, target, character)
                    if glow is not highlight.glow or material is not highlight.material:
                        highlight = replace(highlight, glow=glow, material=material)
                    resolved.append(highlight)
                before_material = _resolve_material(self.base_material, line, target, character)
                base_glow = _resolve_glow(self.glow, line, target)
                yield target, character, unit, box, tuple(resolved), before_material, base_glow

        # Keep callbacks in source order, including on rows outside a preview.
        resolved_glyphs = tuple(resolve_glyphs())
        return _PreparedHighlights(
            line, highlights, resolved_glyphs, drawings,
            partial(self._paint_glyphs, line, widths, highlights, resolved_glyphs),
        )

    def _paint_glyphs(
        self, line: LyricLine, widths: dict[float, float], highlights: tuple[Highlight, ...],
        glyphs: tuple[_HighlightDrawing, ...],
    ) -> tuple[LyricLine, dict[str, _GlyphPaint]]:
        timing = self.highlights if isinstance(self.highlights, _TimingHighlights) else None
        automatic = timing is not None
        explicit_tilt = tan(radians(self.sweep_angle or 0))
        italic_tilt = tan(radians(_ITALIC_SWEEP_ANGLE))
        replacements: dict[str, tuple[SceneObject, ...]] = {}
        paint: dict[str, _GlyphPaint] = {}
        aliases: dict[str, tuple[str, ...]] = {}
        nodes = {node.id: node for node in line._nodes()}

        # Each body glyph can have its own clearance and projected sweep range.
        # Keep the layout map used for its paint so emitters share that geometry.
        projections: dict[int, bytearray] = {}
        front_targets: dict[str, FrontTarget] = {}

        def bind(
            target: LyricTarget, character: PositionedText, unit: int, box: Box,
            chosen: tuple[Highlight, ...], before_material: LinearGradient | None, base_glow: Glow | None,
        ) -> None:
            node = nodes[target.node_id]
            if node.clip is not None or node.material is not None or target.aliases:
                raise ValueError(
                    f"{node.id}: compose existing masks/materials explicitly"
                )
            assert not isinstance(node, ObjectGroup)
            source = line.layout.lyrics.units[unit]
            body = line.layout.body.range_bounds(source.start, source.end)
            vertical = automatic and line.layout._vertical
            body_axis, draw_axis = _sweep_axis(body, vertical), _sweep_axis(box, vertical)
            if not body_axis.width or not draw_axis.width:
                return
            scale = character.layout_scale
            assert scale is not None
            local_y = vertical and character.object.state.rotation == 0
            pen = character.object.state.position
            tilt = 0.0
            if timing is not None and timing.wipe and not vertical:
                tilt = explicit_tilt
                if self.sweep_angle is None and character._italic:
                    tilt = italic_tilt
            slope = tilt * scale.y / scale.x
            pivot_y = target.center.y if slope else 0
            if slope:
                draw_axis = _sweep_axis(_tilted_sweep_bounds(
                    box, character, slope, pivot_y,
                    single=source.start == character.start and source.end == character.end,
                ), vertical)
            # At the cell's mid-height the visible x is the projected edge
            # minus the same shear used by the paint shader.
            shift = slope * ((character.bounds.middle - pen.y) / scale.y - pivot_y) * scale.x
            mid_axis = Region(draw_axis.left - shift, draw_axis.right - shift) if shift else draw_axis
            if target.role == "character":
                projections.setdefault(unit, bytearray()).extend(_front_cell(character.bounds, body_axis, mid_axis))
            if len(chosen) == 1:
                passes = chosen[0].passes
                provider = (_PassCrossings if all(p.rate is linear_rate or p.inverse_rate is not None
                                                  or p.time.duration == 0 for p in passes) else _PassFront)
                center = Vec2(character.bounds.center, character.bounds.middle)
                axis = center.y if vertical else center.x
                position = body_axis.left + (axis - mid_axis.left) * body_axis.width / mid_axis.width
                front_targets[target.id] = FrontTarget(target.id, center, position,
                    provider(passes, node.time_origin - target.delay), node.time_origin)
            base = _HighlightClipPlan(
                chosen,
                self.mode,
                None,
                node.time_origin,
                target.delay,
                body_axis, draw_axis,
                pen.y if vertical else pen.x,
                scale.y if local_y else scale.x,
                local_y, self.edge_duration, slope, pivot_y,
            )
            if any(
                t < -node.time_origin or t > node.lifetime.end - node.time_origin
                for t in base.breakpoints
            ):
                raise ValueError(f"{node.id}: highlight timing lies outside display")
            native_wipe = (
                automatic
                and len(chosen) == 1
                and chosen[0].passes[-1].round == 0
            )
            # One shared spatial margin keeps body/glow ownership disjoint.
            states = (self.base_paint.interpolate(node.state, 1), *(h.paint.interpolate(node.state, 1) for h in chosen))
            rims = (self.secondary_outline, *(h.secondary_outline for h in chosen))
            glows = (base_glow, *(h.glow for h in chosen))
            layers = highlight_paint(tuple(
                (state.border, state.blur, state.shadow.x, state.opacity, rim.width if rim else 0.,
                 ((g.color.red << 16 | g.color.green << 8 | g.color.blue), g.border, g.blur, g.opacity)
                 if isinstance(g, Glow) else None)
                for state, rim, g in zip(states, rims, glows, strict=True)
            ), tilt, scale.x, self.blend_glow and native_wipe and chosen[0].passes[0].time.start < chosen[0].passes[-1].time.end,
                "wipe" if native_wipe else base.paint_stack())
            if layers["backed"] and any(
                clip.animation.channels & {"fill", "outline", "border", "blur", "shadow"} for clip in node.animations
            ):
                raise ValueError("compose existing paint animations with glow or secondary outline explicitly")
            padding = layers["padding"]
            blend = layers["blend"]
            feather = widths[character.object.font_size] / scale.x if native_wipe and not vertical else 0.
            masks = halo_front = None
            sigma = 0.
            if native_wipe:
                if blend is not None:
                    assert base_glow is not None
                    sigma = base_glow.blur * _ASS_BLUR_TO_SIGMA / base.scale
                masks, halo_front = base.wipe_layers(padding + feather, feather,
                                                     padding + 2 * sigma if blend is not None else None)
            pieces: list[TextObject | PathObject] = []
            stack = layers["stack"]
            for slots in stack:
                paint_index = slots["paint"]
                highlight = chosen[paint_index - 1] if paint_index else None
                identity = (
                    node.id
                    if highlight is None
                    else f"{node.id}/highlight:{highlight.id}"
                )
                ownership = base if native_wipe or highlight is None else replace(base, highlight_id=highlight.id)
                material = before_material if highlight is None else highlight.material
                assert not callable(material) and not isinstance(material, Mapping)
                brush = states[paint_index]
                style = layers["layers"][paint_index]
                rim = rims[paint_index]
                rim_border = style["rimBorder"]
                face = edit_record(brush, shadow=Vec2()) if rim_border is not None and brush.shadow != Vec2() else brush
                for index in range(slots["regions"]):
                    plain_clip = _LyricPaintClip(
                        0, 0, 1, 1, space="local", slope=base.slope, pivot_y=base.pivot_y,
                        deform=(masks[paint_index] if masks is not None
                                else RectangleFunction(_HighlightStrip(ownership, index), base.breakpoints)),
                    )
                    if (vertical and target.role == "character" and native_wipe
                            and len(chosen[0].passes) == 1 and not chosen[0].passes[0].reverse):
                        time = chosen[0].passes[0].time
                        plain_clip = _CellWipeClip(
                            **vars(plain_clip), start=time.start + target.delay - node.time_origin,
                            end=time.end + target.delay - node.time_origin,
                        )
                    face_clip = (_FeatheredWipeClip(
                        plain_clip.left, plain_clip.top, plain_clip.right, plain_clip.bottom,
                        space=plain_clip.space, deform=plain_clip.deform, slope=base.slope, pivot_y=base.pivot_y,
                        width=feather, before_fill=states[0].fill, before_outline=states[0].outline,
                        before_gradient=before_material, front_color=self.front_color,
                    ) if feather and highlight is not None else plain_clip)
                    piece = _painted_ink(node, id=identity if index == 0 else f"{identity}/region:{index}",
                                    clip=face_clip, state=face, material=material,
                                    extrusion=node.extrusion if highlight is None else None)
                    pieces.append(piece)
                    if slots["rim"] is not None:
                        assert rim_border is not None
                        assert rim is not None
                        rim_clip = plain_clip
                        if isinstance(face_clip, _FeatheredWipeClip) and self.secondary_outline and self.secondary_outline.width:
                            rim_clip = edit_record(face_clip, before_fill=self.secondary_outline.color,
                                               before_outline=self.secondary_outline.color, before_gradient=None,
                                               front_color=None)
                        secondary = _painted_ink(
                            piece, id=f"{piece.id}/secondary-outline", extrusion=None, material=None,
                            filled=False, layer=piece.layer - 1, clip=rim_clip,
                            state=edit_record(brush, fill=rim.color, outline=rim.color, blur=0, border=rim_border),
                        )
                        pieces.append(secondary)
                    glow = glows[paint_index]
                    alpha = style["glowOpacity"]
                    if slots["glow"] is not None:
                        assert alpha is not None
                        assert isinstance(glow, Glow)
                        halo = _painted_ink(
                            piece, id=f"{piece.id}/glow",
                            extrusion=None,
                            clip=edit_record(
                                piece.clip,
                                before_fill=base_glow.color,
                                before_outline=base_glow.color,
                                before_gradient=None,
                                front_color=None,
                            )
                            if isinstance(piece.clip, _FeatheredWipeClip)
                            and isinstance(base_glow, Glow)
                            else plain_clip,
                            material=None,
                            layer=piece.layer + layers["glowLayer"],
                            state=edit_record(
                                piece.state,
                                fill=glow.color,
                                outline=glow.color,
                                border=glow.border,
                                blur=glow.blur,
                                opacity=alpha,
                                shadow=Vec2(),
                            ),
                        )
                        if blend is not None:
                            highlight_glow = glows[1]
                            assert isinstance(highlight_glow, Glow) and halo_front is not None
                            halo = _blend_halo(halo, highlight_glow.color, blend[1], ownership, sigma, halo_front)
                        pieces.append(halo)
            primary_layers = [
                _PaintLayers(pieces[slots["face"]],
                             pieces[rim] if (rim := slots["rim"]) is not None else None,
                             pieces[glow_slot] if blend is None and (glow_slot := slots["glow"]) is not None else None)
                for slots in stack
            ]
            paint[node.id] = _GlyphPaint(primary_layers[0], tuple(primary_layers[1:]))
            aliases[node.id] = tuple(piece.id for piece in pieces[1:])
            replacements[node.id] = tuple(pieces)

        def apply(node: SceneObject, children: tuple[SceneObject, ...]) -> SceneObject:
            if isinstance(node, ObjectGroup):
                return edit_record(node, children=tuple(
                    piece for child in children for piece in replacements.get(child.id, (child,))
                ))
            return node

        for glyph in glyphs:
            bind(*glyph)
        result = _map_tree(line, apply)
        assert isinstance(result, LyricLine)
        front_cells = {unit: bytes(data) for unit, data in projections.items()}
        return replace(
            result,
            fronts=tuple(
                LyricFront(h.unit, span.time, _ProjectedFront(span, automatic and line.layout._vertical,
                                                              front_cells[h.unit]))
                for h in highlights if h.unit in front_cells for span in h.passes
            ),
            targets=tuple(
                edit_record(target, aliases=aliases.get(target.node_id, target.aliases), front=front_targets.get(target.id, target.front))
                if target.node_id in aliases or target.id in front_targets else target
                for target in line.targets
            ),
        ), paint


def _arrival_region(
    line: LyricLine, target: LyricTarget, *, automatic: bool,
) -> tuple[int, PositionedText, Region] | None:
    if target.role not in ("character", "ruby"):
        raise ValueError("highlight arrival requires a character or ruby target")
    unit_index, row, i, first, stop = line._arrival_glyphs[target.id]
    unit = line.layout.lyrics.units[unit_index]
    host = line.layout.body.range_bounds(unit.start, unit.end)
    drawing = row.bounds if target.role == "ruby" else host
    if automatic and target.role == "ruby":
        first, stop = i, i + 1
    flags = int(row._studio_spacing) | int(row._right_to_left) << 1 | int(automatic) << 2
    region = arrival_region(row._measured_cells, len(row.source.text), first, stop, i,
                            (host.left, host.width, drawing.left, drawing.width), flags)
    return (unit_index, row.characters[i], Region(*region)) if region is not None else None


@dataclass(frozen=True, kw_only=True)
class HighlightArrival:
    """Bind common animations to measured character crossings before allocation.

    Use as LyricRule.anchor. first selects the earliest highlight per repeat round;
    each keeps every highlight, and names restricts either selection explicitly.
    Thresholds use original measured geometry, independent of animation and paint
    priority. The interval length is full character traversal. A partial traversal
    requires duration here; LyricRule.duration may further override that length.
    Nonlinear passes require a declared inverse_rate. No runtime state is retained.
    """

    highlights: tuple[Highlight, ...] | Callable[[LyricLine], tuple[Highlight, ...]]
    threshold: Literal["enter", "center", "complete"] = "enter"
    selection: Literal["first", "each"] = "first"
    names: frozenset[str] = frozenset()
    retrigger: bool = True
    duration: float | None = None

    def __post_init__(self) -> None:
        if self.threshold not in ("enter", "center", "complete"):
            raise ValueError("invalid arrival threshold")
        if self.selection not in ("first", "each"):
            raise ValueError("invalid arrival selection")
        if self.duration is not None:
            finite(self.duration)
            if self.duration <= 0:
                raise ValueError("arrival duration must be positive")

    def __call__(self, line: LyricLine, target: LyricTarget) -> tuple[TimeSpan, ...]:
        """Resolve this target's selected crossings and durations in absolute seconds."""
        return self._intervals(line, target)

    def _intervals(
        self, line: LyricLine, target: LyricTarget, prepared: tuple[Highlight, ...] | None = None,
    ) -> tuple[TimeSpan, ...]:
        geometry = _arrival_region(
            line, target, automatic=isinstance(self.highlights, _TimingHighlights),
        )
        if geometry is None:
            return ()
        unit_index, character, region = geometry
        highlights = prepared if prepared is not None else (
            self.highlights if isinstance(self.highlights, tuple) else self.highlights(line)
        )
        if len({h.id for h in highlights}) != len(highlights):
            raise ValueError("duplicate highlight identities")
        missing = self.names - {h.id for h in highlights}
        if missing:
            raise ValueError(f"unknown arrival highlights: {sorted(missing)}")
        candidates: list[tuple[float, str, int, float]] = []

        def arrivals(
            passes: tuple[HighlightPass, ...], threshold: str
        ) -> tuple[float, ...]:
            times = []
            for span in passes:
                entry, exit = span._edges(region)
                start, end = span._edges(span.region)
                point = {"enter": entry, "center": region.center, "complete": exit}[threshold]
                if (threshold == "enter" and point == end) or (threshold == "complete" and point == start):
                    continue
                time = span.arrival(point)
                if time is not None:
                    times.append(time)
            return tuple(times)

        for highlight in highlights:
            if highlight.unit != unit_index or (
                self.names and highlight.id not in self.names
            ):
                continue
            if isinstance(self.highlights, _TimingHighlights):
                highlight = self.highlights.for_target(highlight, target, character)
            for round_id in sorted({span.round for span in highlight.passes}):
                passes = tuple(
                    span for span in highlight.passes if span.round == round_id
                )
                if all(p.rate is linear_rate and p.inverse_rate is None for p in passes):
                    enter, center, complete = arrival_clocks(
                        region.left, region.right,
                        ((p.time.start, p.time.end, a, b) for p in passes for a, b in (p._edges(p.region),)),
                    )
                    clock = {"enter": enter, "center": center, "complete": complete}[self.threshold]
                else:
                    clock = min(arrivals(passes, self.threshold), default=None)
                    if clock is None:
                        continue
                    enter = min(arrivals(passes, "enter"), default=None)
                    complete = min(arrivals(passes, "complete"), default=None)
                if clock is None:
                    continue
                duration = self.duration
                if duration is None:
                    if enter is None or complete is None:
                        raise ValueError(
                            "incomplete character traversal; specify arrival duration"
                        )
                    duration = complete - enter
                candidates.append((clock, highlight.id, round_id, duration))
        seen: set[tuple[int | None, str | None]] = set()
        result: list[TimeSpan] = []
        for start, identity, round_id, duration in sorted(candidates):
            key = (
                round_id if self.retrigger else None,
                identity if self.selection == "each" else None,
            )
            if key in seen:
                continue
            seen.add(key)
            if duration > 0:
                result.append(
                    TimeSpan(start + target.delay, start + target.delay + duration)
                )
        return tuple(result)
