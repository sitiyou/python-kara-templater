"""Inline and independently positioned count-in components using ordinary objects."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol

from . import _core
from .appearance import _DEFAULT_AFTER_FILL, _DEFAULT_BEFORE_FILL, PaintPair
from .ass import Style
from .composition import Color, Paint
from .document_text import CueMarker
from .fronts import FrontTarget, _FrontIcon
from .geometry import Box, Vec2, VectorPath, finite
from .lyric_line import LyricLine
from .lyrics.highlights import LyricGradient
from .lyrics.layout import LyricLayout, PositionedRuby, _move, _shift
from .scene import (
    Lifetime,
    ObjectGroup,
    PathObject,
    SceneObject,
    TextObject,
    VisualNode,
)
from .scene_animation import AnimationClip, Transform, VisualState
from .sources import EventOrigin, SourceRef
from .text.layout import PositionedText, TextLayout, _union
from .text.measurement import text_extents

_DEFAULT_COLORS = PaintPair(
    Paint(_DEFAULT_BEFORE_FILL, Color(34, 34, 34)), Paint(_DEFAULT_AFTER_FILL, Color(34, 34, 34))
)


@dataclass(frozen=True)
class CueContext:
    """Factory input containing a stable cue ID, absolute seconds lifetime, absolute step boundaries, and source origin.

    Factories create local objects for that interval. host is the measured text
    cluster at the marker (the final cluster for an end marker), when available. colors supplies the before/after paint for the first nonblank role.
    role_font_size is its authored size for decoration scaling; role_em is its measured em in script pixels. base_gradient and gradient supply its base and highlight fill ramps.
    zoom_pulse_curve_level selects the lyric zoom curve for cue steps, or None for steady size.
    """

    id: str
    lifetime: Lifetime
    steps: tuple[float, ...]
    origin: EventOrigin
    host: TextObject | None = None
    host_em: float | None = None
    colors: PaintPair = _DEFAULT_COLORS
    zoom_pulse_curve_level: int | None = None
    role_em: float | None = None
    gradient: LyricGradient | None = None
    base_gradient: LyricGradient | None = None
    host_height: float | None = None
    role_font_size: float | None = None


@dataclass(frozen=True)
class CueContent:
    """Local objects and reserved space. ink_center_y aligns visible ink for inline cues.

    Its default is the center of the reserved height. A measured lyric cue can
    use from_line to obtain its visible body center automatically.
    """

    objects: tuple[SceneObject, ...]
    width: float
    height: float
    ink_center_y: float | None = field(default=None, kw_only=True)
    front_target: FrontTarget | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        finite(self.width, self.height, self.ink_center_y or 0)
        if self.width < 0 or self.height < 0:
            raise ValueError("cue dimensions cannot be negative")

    @staticmethod
    def from_line(line: LyricLine) -> CueContent:
        """Place a measured line in local cue coordinates and align its body ink."""
        bounds = line.layout.bounds
        ink = tuple(item.ink_bounds for item in line.layout.body.characters if item.ink_bounds is not None)
        body_middle = (_union(ink) if ink else line.layout.body.bounds).middle
        local = replace(line, state=replace(line.state, position=Vec2(-bounds.left, -bounds.top)))
        return CueContent((local,), bounds.width, bounds.height, ink_center_y=body_middle - bounds.top)


@dataclass(frozen=True)
class _SharedGradientCue(CueContent):
    """A cue whose fill can use the lyric span once all inline slots are measured."""

    ink_left: float
    paint_span: Callable[[float, float], tuple[SceneObject, ...]]


class CueFactory(Protocol):
    """A typed callable that maps CueContext to local CueContent.

    Implement it with an ordinary function or callable object to customize cue text,
    geometry, and animation.
    """

    def __call__(self, context: CueContext, /) -> CueContent:
        """Return custom local objects and reserved dimensions for the supplied cue context."""
        ...


@dataclass(frozen=True, kw_only=True)
class CuePreset:
    """A cue factory with lead/duration in seconds, normalized step fractions, gap, position, and reservation policy.

    On a Track, line_edge places an independent cue above or below the measured
    lyric row (including ruby), reserves its dimensions and applies gap in pixels.
    Automatic gap is one eighth of the authored host font size (12 script pixels without a host).
    With no line_edge, independent cues use absolute position.
    An explicit trigger overrides the relevant timing interval default. colors fixes
    the cue fill and outline pair across hosts. Omit it to follow the lyric palette.
    """

    factory: CueFactory
    lead: float | None = None
    duration: float | None = None
    steps: tuple[float, ...] = (0, 1 / 3, 2 / 3, 1)
    gap: float | None = None
    position: Vec2 = Vec2()
    line_edge: Literal["above", "below"] | None = None
    keep_space: bool = True
    trigger: float | None = None
    colors: PaintPair | None = None

    def __post_init__(self) -> None:
        if self.line_edge not in (None, "above", "below"):
            raise ValueError("line_edge must be above or below")
        finite(*self.steps)
        if self.gap is not None:
            finite(self.gap)
        if self.lead is not None:
            finite(self.lead)
        if self.duration is not None:
            finite(self.duration)
        if self.trigger is not None:
            finite(self.trigger)
        if (
            (self.lead is not None and self.lead < 0)
            or (self.duration is not None and self.duration <= 0)
            or (self.gap is not None and self.gap < 0)
        ):
            raise ValueError("cue lead/gap must be nonnegative and duration positive")
        if (
            len(self.steps) < 2
            or self.steps[0] != 0
            or self.steps[-1] != 1
            or any(a >= b for a, b in zip(self.steps, self.steps[1:], strict=False))
        ):
            raise ValueError("cue steps must increase strictly from 0 to 1")

    def resolve_timing(self, *, bpm: float | None = None) -> tuple[float, float]:
        """Return (lead, duration) in seconds for a fixed song tempo.

        Without BPM, each omitted field defaults to one second. With BPM,
        omitted lead follows duration. VolumeCue budgets a beat for the final fill
        and flash_ratio beats for each flash. Other cues budget four beats
        per step, halved at 1800 ms or longer, then applies the step fractions
        when binding the cue. Explicit seconds always take precedence.
        """
        clock = self._clock(bpm)
        return clock["lead"], clock["duration"]

    def _clock(self, bpm: float | None, trigger: float | None = None) -> _core.CueClock:
        from .karaoke_cues import VolumeCue

        _validate_bpm(bpm)
        volume = (self.factory.flashes, self.factory.flash_ratio) if isinstance(self.factory, VolumeCue) else None
        return _core.cue_clock({"bpm": bpm, "lead": self.lead, "duration": self.duration,
                                "steps": self.steps, "volume": volume, "trigger": trigger})


def _validate_bpm(bpm: float | None) -> None:
    if bpm is not None:
        finite(bpm)
        if bpm <= 0:
            raise ValueError("cue BPM must be positive")


@dataclass(frozen=True)
class BarsCue:
    """A CueFactory producing a stepwise bar countdown from vector objects.

    Automatic height follows the authored host font size (48 script pixels without a host).
    Automatic width is 1.5 times the height. Dimensions include the hard outline.
    """

    width: float | None = None
    height: float | None = None
    color: Color | None = None
    border: float = 2
    outline: Color | None = None

    direction: Literal["left_to_right", "right_to_left"] = "left_to_right"

    def __call__(self, context: CueContext) -> CueContent:
        """Create local bar objects and explicit reserved dimensions for the supplied cue clock."""
        plan = _core.cue_bars({"width": self.width, "height": self.height, "border": self.border,
                               "hostSize": context.host.font_size if context.host else None,
                               "steps": context.steps, "rightToLeft": self.direction == "right_to_left"})
        objects: list[SceneObject] = []
        for index, (x, y, bar_width, bar_height, end) in enumerate(plan["bars"]):
            objects.append(
                PathObject(
                    id=f"{context.id}/bar:{index}",
                    lifetime=Lifetime(context.lifetime.start, end),
                    path=VectorPath.rectangle(bar_width, bar_height),
                    state=VisualState(
                        position=Vec2(x, y),
                        fill=self.color or context.colors.after.fill,
                        opacity=context.colors.after.opacity,
                        outline=self.outline or context.colors.after.outline,
                        border=plan["border"],
                    ),
                    origin=context.origin,
                )
            )
        return CueContent(tuple(objects), *plan["size"])


@dataclass(frozen=True)
class TextCue:
    """A CueFactory displaying configurable countdown text for each step.

    It measures the requested font and returns objects plus explicit reserved width
    and height.
    """

    labels: tuple[str, ...] = ("3", "2", "1")
    font: str = "DejaVu Sans"
    font_size: float | None = None
    color: Color | None = None

    def __call__(self, context: CueContext) -> CueContent:
        """Create the configured step text objects and measured reserved dimensions for this cue."""
        if len(self.labels) != len(context.steps) - 1:
            raise ValueError("countdown labels must match the explicit step intervals")
        size = self.font_size if self.font_size is not None else (context.host.font_size if context.host else 48)
        metrics = tuple(
            text_extents(Style(fontname=self.font, fontsize=size, outline=0), label)
            for label in self.labels
        )
        plan = _core.cue_text(tuple((m[0], m[1]) for m in metrics), context.steps)
        width, height = plan["size"]
        objects = tuple(
            TextObject(
                id=f"{context.id}/text:{index}",
                text=label,
                font=self.font,
                font_size=size,
                lifetime=Lifetime(start, end),
                state=VisualState(
                    position=Vec2(x, 0),
                    fill=self.color or context.colors.after.fill, outline=context.colors.after.outline,
                    opacity=context.colors.after.opacity,
                ),
                origin=context.origin,
            )
            for index, (label, (x, start, end)) in enumerate(zip(self.labels, plan["labels"], strict=True))
        )
        return CueContent(objects, width, height)


@dataclass(frozen=True)
class CuePlacement:
    """A bound marker, preset, content, and trigger placement in the lyric layout.

    It retains the data needed to reserve or release inline space.
    """

    marker: CueMarker
    content: CueContent
    preset: CuePreset
    lifetime: Lifetime
    position: Vec2
    host_height: float | None = None
    host_font_size: float | None = None

    @property
    def gap(self) -> float:
        """Resolved clearance from the cue to its host, in script pixels."""
        if self.preset.gap is not None:
            return self.preset.gap
        return self.host_font_size / 8 if self.host_font_size is not None else 12

    def _advance(self, axis: Vec2) -> Vec2:
        extent = self.content.height if axis.y else self.content.width
        return axis * (extent + self.gap)


@dataclass(frozen=True)
class CuedLayout:
    """A plain-text layout after cue binding, with inline and independent cue groups.

    Its group combines the adjusted text and reserved-space behavior.
    """

    text: TextLayout
    cues: tuple[CuePlacement, ...]
    inline: tuple[ObjectGroup, ...]
    independent: tuple[ObjectGroup, ...]

    def group(self, *, position: Vec2 | None = None) -> ObjectGroup:
        """Only inline cues follow this lyric group; independent cues stay separate."""
        starts = [
            self.text.lifetime.start,
            *(node.lifetime.start for node in self.inline),
        ]
        ends = [self.text.lifetime.end, *(node.lifetime.end for node in self.inline)]
        return ObjectGroup(
            id=self.text.id,
            lifetime=Lifetime(min(starts), max(ends)),
            state=VisualState(position=Vec2() if position is None else position),
            children=(
                *tuple(item.object for item in self.text.characters),
                *self.inline,
            ),
        )


def _stamp(node: SceneObject, origin: EventOrigin) -> SceneObject:
    if isinstance(node, ObjectGroup):
        return replace(
            node,
            origin=origin if node.origin is None else node.origin,
            children=tuple(_stamp(child, origin) for child in node.children),
        )
    return replace(node, origin=origin if node.origin is None else node.origin)


def bind_cues(
    layout: TextLayout,
    presets: Mapping[str, CuePreset],
    *,
    markers: tuple[CueMarker, ...] | None = None,
    bpm: float | None = None,
) -> CuedLayout:
    """Bind input markers or equivalent Python values to the same object model.

    Defaults trigger at the first timing interval. Optional BPM sets automatic cue timing.
    A preset can supply an absolute trigger. Inline reservations are included in
    range/background measurements and optionally released after the cue ends.
    """
    return _bind_cues(layout, presets, markers, bpm, ())[0]


def _rect(box: Box) -> tuple[float, float, float, float]:
    return box.left, box.top, box.width, box.height


def _bind_cues(
    layout: TextLayout, presets: Mapping[str, CuePreset], markers: tuple[CueMarker, ...] | None,
    bpm: float | None, readings: tuple[tuple[int, int], ...],
) -> tuple[CuedLayout, list[_core.CueAdjustment]]:
    _validate_bpm(bpm)
    markers = layout.source.cues if markers is None else markers
    if not markers:
        bounds = _union(tuple(item.bounds for item in layout.characters))
        if bounds != layout.bounds or layout._cue_gradient_edge is not None:
            layout = replace(layout, bounds=bounds, _cue_gradient_edge=None)
        return CuedLayout(layout, (), (), ()), []
    if len({marker.id for marker in markers}) != len(markers):
        raise ValueError("duplicate cue identity")
    boundaries = {
        0,
        len(layout.source.text),
        *(item.start for item in layout.characters),
        *(item.end for item in layout.characters),
    }
    axis = Vec2(0, 1) if layout._vertical else Vec2(-1 if layout._right_to_left else 1, 0)
    placements: list[CuePlacement] = []
    origins: list[EventOrigin] = []
    inline: list[ObjectGroup] = []
    independent: list[ObjectGroup] = []
    first = next((run.appearance for run in layout.source.runs if run.text.strip()), None)
    role = next((g for g in layout.characters if g.object.text.strip()), None)
    border = role.object.state.border if role else 0
    colors = (
        PaintPair(Paint(first.secondary, first.outline, border), Paint(first.primary, first.outline, border))
        if first else _DEFAULT_COLORS
    )
    for marker in sorted(markers, key=lambda marker: marker.offset):
        if marker.offset not in boundaries:
            raise ValueError(
                f"record {layout.record_index}, cue {marker.id}: anchor splits a cluster or is outside the text"
            )
        if marker.preset not in presets:
            raise ValueError(
                f"record {layout.record_index}, cue {marker.id}: unknown preset {marker.preset!r}"
            )
        preset = presets[marker.preset]
        if preset.trigger is None:
            trigger = min(
                (
                    span.start
                    for span in layout.timing
                    if span.end_offset > span.start_offset
                ),
                default=None,
            )
            if trigger is None:
                raise ValueError(
                    f"cue {marker.id}: supply an absolute trigger for untimed text"
                )
        else:
            trigger = preset.trigger
        if type(preset).resolve_timing is CuePreset.resolve_timing:
            clock = preset._clock(bpm, trigger)
            assert clock["lifetime"] is not None and clock["steps"] is not None
            lifetime = Lifetime(*clock["lifetime"])
            steps = tuple(clock["steps"])
        else:
            lead, duration = preset.resolve_timing(bpm=bpm)
            start = trigger - lead
            lifetime = Lifetime(start, start + duration)
            steps = tuple(start + step * duration for step in preset.steps)
        identifier = f"{layout.id}/cue:{marker.id}"
        origin = EventOrigin((SourceRef(layout.id),), f"cue {marker.id}")
        host = next(
            (glyph for glyph in layout.characters if glyph.start == marker.offset),
            layout.characters[-1] if layout.characters else None,
        )
        context = CueContext(
            identifier,
            lifetime,
            steps,
            origin,
            host.object if host is not None else None,
            host.em_size if host is not None else None,
            preset.colors or colors,
            role_em=role.em_size if role else None,
            role_font_size=role.object.font_size if role else None,
            host_height=host.bounds.height if host else None,
        )
        content = preset.factory(context)
        for node in content.objects:
            if node.lifetime.start < lifetime.start or node.lifetime.end > lifetime.end:
                raise ValueError(
                    f"cue {marker.id}: factory objects must fit the declared lifetime"
                )
        origins.append(origin)
        placements.append(CuePlacement(marker, content, preset, lifetime, preset.position,
                                       context.host_height, context.host.font_size if context.host else None))
    plan = _core.cue_layout({
        "bounds": _rect(layout.bounds), "length": len(layout.source.text),
        "rightToLeft": layout._right_to_left, "vertical": layout._vertical, "readings": readings,
        "glyphs": [{"start": g.start, "end": g.end, "bounds": _rect(g.bounds),
                    "ink": _rect(g.ink_bounds) if g.ink_bounds else None} for g in layout.characters],
        "cues": [{"offset": p.marker.offset, "size": [p.content.width, p.content.height], "gap": p.gap,
                  "inkCenterY": p.content.ink_center_y,
                  "position": None if p.marker.placement == "inline" else [p.position.x, p.position.y]}
                 for p in placements],
    })
    for i, (placement, xy) in enumerate(zip(placements, plan["positions"], strict=True)):
        marker, content, lifetime = placement.marker, placement.content, placement.lifetime
        position = Vec2(*xy)
        placements[i] = replace(placement, position=position)
        identifier = f"{layout.id}/cue:{marker.id}"
        origin = origins[i]
        children = tuple(_stamp(node, origin) for node in content.objects)
        if content.front_target is not None:
            target = content.front_target
            children = (_FrontIcon(id=target.id, lifetime=lifetime, children=children, target=target,
                                   local_center=target.center, origin=origin),)
        group = ObjectGroup(
            id=identifier,
            lifetime=lifetime,
            state=VisualState(position=position),
            children=children,
            origin=origin,
        )
        (inline if marker.placement == "inline" else independent).append(group)
    characters: list[PositionedText] = []
    for item, (shift, refs) in zip(layout.characters, plan["body"], strict=True):
        shifted = _shift(item, *shift)
        reservations = tuple(placements[i] for i, _ in refs)
        characters.append(replace(shifted, object=_released(shifted.object, reservations, axis=axis)))
    body_bounds = _union(tuple(item.bounds for item in characters))
    inline_placements = tuple(p for p in placements if p.marker.placement == "inline")
    shared = {
        p.marker.id: p.position.x + (p.content.width - p.content.ink_left
                                     if layout._right_to_left else p.content.ink_left)
        for p in inline_placements
        if not layout._vertical and p.marker.offset == 0 and isinstance(p.content, _SharedGradientCue) and characters
    }
    role_boxes = [g.bounds for g in characters if role and g.source_style == role.source_style]
    gradient_left = min(shared.values(), default=body_bounds.left)
    gradient_right = max((b.right for b in role_boxes), default=body_bounds.right)
    if layout._right_to_left:
        gradient_right = max(shared.values(), default=body_bounds.right)
        gradient_left = min((b.left for b in role_boxes), default=body_bounds.left)
    painted: dict[str, CuePlacement] = {}
    for index, placement in enumerate(inline_placements):
        content = placement.content
        if placement.marker.id in shared and isinstance(content, _SharedGradientCue):
            x = placement.position.x
            objects = content.paint_span(gradient_left - x, gradient_right - x)
            painted[placement.marker.id] = replace(placement, content=replace(content, objects=objects))
            inline[index] = replace(inline[index], children=objects)
    placements = [painted.get(p.marker.id, p) for p in placements]
    inline = [
        _released(group, inline_placements[:index], axis=axis)
        for index, group in enumerate(inline)
    ]
    bound = replace(
        layout,
        characters=tuple(characters),
        bounds=body_bounds,
        _cue_gradient_edge=(gradient_right if layout._right_to_left else gradient_left) if shared else None,
    )
    return CuedLayout(bound, tuple(placements), tuple(inline), tuple(independent)), plan["readings"]


def _released[T: VisualNode](
    node: T,
    reservations: tuple[CuePlacement, ...],
    *,
    weights: tuple[float, ...] | None = None,
    axis: Vec2,
) -> T:
    shifts: list[tuple[float, float, float]] = []
    weights = (1.0,) * len(reservations) if weights is None else weights
    for placement, weight in zip(reservations, weights, strict=True):
        if not placement.preset.keep_space and placement.lifetime.end < node.lifetime.end:
            shift = placement._advance(axis) * weight
            shifts.append((placement.lifetime.end, shift.x, shift.y))
    if not shifts:
        return node
    clips = _core.cue_releases((node.lifetime.start, node.lifetime.end), shifts)
    return replace(node, animations=(*node.animations, *(
        AnimationClip(time, duration, Transform(offset=Vec2(x, y))) for time, duration, x, y in clips
    )))


@dataclass(frozen=True)
class CuedLyrics:
    """Body/ruby with shared cue reservations; independent cues remain separate."""

    lyrics: LyricLayout
    cues: tuple[CuePlacement, ...]
    inline: tuple[ObjectGroup, ...]
    independent: tuple[ObjectGroup, ...]

    def group(self, *, position: Vec2 | None = None) -> ObjectGroup:
        """Build the adjusted body, readings, and cue content as one editable object hierarchy."""
        group = self.lyrics.group(position=position)
        return replace(
            group,
            lifetime=Lifetime(
                min(
                    group.lifetime.start, *(node.lifetime.start for node in self.inline)
                ),
                max(group.lifetime.end, *(node.lifetime.end for node in self.inline)),
            )
            if self.inline
            else group.lifetime,
            children=(*group.children, *self.inline),
        )


def bind_lyric_cues(
    layout: LyricLayout,
    presets: Mapping[str, CuePreset],
    *,
    markers: tuple[CueMarker, ...] | None = None,
    bpm: float | None = None,
) -> CuedLyrics:
    """Reserve/release body space and translate associated ruby by the same rule.

    Markers use projected body offsets. A reservation inside a body unit moves
    its ruby by half the reserved width, keeping its original center offset from
    the expanded body box; before a unit it moves ruby by the full width.
    """
    bound, reading_shifts = _bind_cues(layout.body, presets, markers, bpm,
                                       tuple((r.body_start, r.body_end) for r in layout.ruby))
    if not bound.inline:
        bounds = _union((bound.text.bounds, *(ruby.layout.bounds for ruby in layout.ruby)))
        if bound.text is not layout.body or layout.bounds != bounds:
            layout = replace(layout, body=bound.text, bounds=bounds)
        return CuedLyrics(layout, bound.cues, bound.inline, bound.independent)
    ruby_items: list[PositionedRuby] = []
    axis = Vec2(0, 1) if layout._vertical else Vec2(-1 if layout.body._right_to_left else 1, 0)
    for ruby, (shift, refs) in zip(layout.ruby, reading_shifts, strict=True):
        reservations = tuple(bound.cues[i] for i, _ in refs)
        weights = tuple(w for _, w in refs)
        moved = _move(ruby.layout, *shift)
        moved = replace(
            moved,
            characters=tuple(
                replace(
                    item, object=_released(item.object, reservations, weights=weights, axis=axis)
                )
                for item in moved.characters
            ),
        )
        ruby_items.append(replace(ruby, layout=moved))
    lyrics = replace(
        layout,
        body=bound.text,
        ruby=tuple(ruby_items),
        bounds=_union(
            (bound.text.bounds, *(ruby.layout.bounds for ruby in ruby_items))
        ),
    )
    return CuedLyrics(lyrics, bound.cues, bound.inline, bound.independent)
