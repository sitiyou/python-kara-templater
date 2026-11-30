"""Lyric semantics bound to ordinary visual nodes and AnimationClips."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import TYPE_CHECKING, Literal, Self, cast

from ._core import (
    AnchorSource,
    TargetCatalog,
    TargetGlyph,
    _dumps,
    fit_lyric_row,
    rule_clocks,
)
from ._scene_records import _copy_fields, edit_record, scene_record
from .characters import LayoutCapabilityError
from .document_text import TimedTextSpan
from .fronts import FrontTarget, LyricFront, _FrontIcon
from .geometry import Box, Vec2, finite
from .lyrics.layout import LyricLayout, _reading_intervals
from .paint_fields import Extrusion
from .parameters import LengthExpr, TimeExpr
from .scene import (
    Lifetime,
    ObjectGroup,
    RectangleClip,
    RectangleKeyframes,
    SceneObject,
    TextObject,
    _map_tree,
)
from .scene_animation import (
    AnimationClip,
    AnimationSequence,
    ShaderMotion,
    StateAnimation,
    StateFunction,
    TimeSpan,
    Transform,
    _native_scalar,
    _resolve_pivot,
    _timeline_error,
)
from .sources import EventOrigin
from .text.layout import PositionedText, TextLayout

if TYPE_CHECKING:
    from .lyrics._line_workers import _PendingChildren
    from .lyrics._planned_rows import _PlannedRow


type LyricRole = Literal["line", "syllable", "segment", "character", "ruby", "cue", "cue_icon"]
# Bit positions follow Role in the shared Rust target catalog.
_LYRIC_ROLES = {role: 1 << i for i, role in enumerate(("line", "syllable", "segment", "character", "ruby", "cue", "cue_icon"))}
_CHAR_RUBY_MASK = _LYRIC_ROLES["character"] | _LYRIC_ROLES["ruby"]
type LyricAnchor = Literal["enter", "exit", "timing", "after_timing"]


def _line_x(character: PositionedText, left: float, right: float) -> tuple[float, float]:
    assert character.layout_scale is not None
    origin, scale = character.object.state.position.x, character.layout_scale.x
    return (left - origin) / scale, (right - origin) / scale


@scene_record
@dataclass(frozen=True)
class LyricTarget:
    """Stable semantic identity referring to an existing visual node.

    Several repeated timing segments may refer to the same body node. Selecting
    them never creates copies or changes visual parentage. timing retains the
    original absolute seconds and decoded text offsets.
    center is the undecorated measured center in the node's local coordinates.
    Line/syllable centers use body text, so ruby/glow do not shift the pivot.
    source_style is the body cluster's active ASS style, inherited by its readings.
    A factory changing a target's local coordinate origin must update center too.
    """

    id: str
    node_id: str
    role: LyricRole
    timing: tuple[TimedTextSpan, ...] = ()
    tags: frozenset[str] = frozenset()

    delay: float = 0
    aliases: tuple[str, ...] = ()
    center: Vec2 = Vec2()
    baseline: float | None = None
    em_size: float | None = None
    source_style: str | None = None
    front: FrontTarget | None = None
    font_size: float | None = None
    _line_x: tuple[float, float] | None = field(default=None, repr=False)
    _reading_span: TimedTextSpan | None = field(default=None, repr=False)
    _cell_left: float = field(default=0, repr=False)

    def _clock_source(self) -> AnchorSource:
        return tuple((s.start, s.end) for s in self.timing), self.delay

    @property
    def _baseline_pivot(self) -> Vec2:
        """Scale about the horizontal cell edge, including any offset from the font pen."""
        return self.center if self.baseline is None else Vec2(self._cell_left, self.baseline)

    def _visual_timing(self) -> tuple[TimedTextSpan, ...]:
        return (self._reading_span,) if self._reading_span else self.timing


@dataclass(frozen=True)
class LyricAnimationContext:
    """Measured target and current timing request for an animation factory.

    interval contains absolute seconds, including a visual copy's delay, before
    rule offset/stagger. It is None for display-relative enter/exit, whose final
    times depend on allocation. target retains all original timing spans.
    requested_duration is the rule's optional explicit override. Factories run
    once per resolved interval (once per target for display anchors), never per
    rendered frame. Return an ordinary StateAnimation or AnimationSequence.
    """

    line: LyricLine
    target: LyricTarget
    interval: TimeSpan | None
    requested_duration: float | None = None
    note_duration: float | None = None

    def resolve(self, expression: LengthExpr | TimeExpr) -> float:
        """Read a relative parameter from the same facts used for declarative binding."""
        if isinstance(expression, LengthExpr):
            return expression._pixels(self.target.font_size, self.line.layout.script_height, self.target.id)
        seconds = self.requested_duration if self.requested_duration is not None else (
            self.interval.duration if self.interval is not None else None
        )
        return expression._seconds(self.note_duration, seconds, self.target.id)

    @property
    def duration(self) -> float:
        """Requested seconds, or the current interval's length including zero.

        Raises ValueError for a display anchor without an explicit duration.
        Such a factory can return an authored sequence without reading duration.
        This value excludes gaps between repeated timing intervals.
        """
        if self.requested_duration is not None:
            return self.requested_duration
        if self.interval is not None:
            return self.interval.duration
        raise ValueError("display animation factory has no requested duration")


@dataclass(frozen=True)
class LyricRule:
    """Bind a common animation to selected lyric nodes at a semantic anchor.

    enter/exit use the node's display start/end; exit ends at the anchor.
    timing binds each selected timing interval. An omitted duration uses a
    sequence's authored length, or otherwise the timing interval's length.
    after_timing starts at the selected target's final timing interval's end and requires
    a duration or sequence length. Select segment to trigger after each repeat,
    character to trigger only after that character's final timing interval.
    A factory receives a LyricAnimationContext once per resolved interval,
    before layout, and returns the same animation protocol as direct authoring.
    Repeated timing intervals can therefore choose different amplitudes/curves.
    duration and offset accept relative time expressions. Note.duration uses the
    selected note (the final note for after_timing); Animation.duration can
    supply an offset once the animation length is bound.
    offset is relative seconds; display-anchor factories must return a sequence
    when duration is omitted.
    stagger adds nonnegative seconds between targets in selection order. For
    exit, the last target ends at the display end (plus offset); earlier targets
    finish earlier. Other anchors shift later targets forward from their own
    anchor, so timing with stagger deliberately offsets original timing clocks.
    A callable anchor receives the measured line and target and returns absolute
    second intervals, before layout occupancy is allocated. This permits custom
    arrival clocks without adding another animation evaluator. Returned intervals
    already include any visual copy delay.
    No state interpolation or ASS encoding occurs in this declaration.
    target accepts a role, a queried semantic target, or a tuple of targets.
    Explicit targets must belong to the receiving line; current aliases are
    resolved at binding. Duplicate selections and selected descendants are
    suppressed. Role/tag queries and empty tuples may select nothing.
    """

    target: LyricRole | LyricTarget | tuple[LyricTarget, ...]
    anchor: (
        LyricAnchor
        | LyricTarget
        | Callable[[LyricLine, LyricTarget], tuple[TimeSpan, ...]]
    )
    animation: StateAnimation | Callable[[LyricAnimationContext], StateAnimation]
    duration: float | TimeExpr | None = None
    offset: float | TimeExpr = 0
    hold: bool = True
    tags: frozenset[str] = frozenset()
    stagger: float = 0
    compose: bool = False

    def __post_init__(self) -> None:
        finite(self.stagger)
        if not isinstance(self.offset, TimeExpr):
            finite(self.offset)
        if self.stagger < 0:
            raise ValueError("lyric stagger must be nonnegative seconds")
        if isinstance(self.target, str):
            if self.target not in _LYRIC_ROLES:
                raise ValueError("unknown lyric target")
        elif not isinstance(self.target, LyricTarget) and not (
            isinstance(self.target, tuple)
            and all(isinstance(target, LyricTarget) for target in self.target)
        ):
            raise TypeError(
                "lyric target must be a role, semantic target, or target tuple"
            )
        if isinstance(self.anchor, str) and self.anchor not in (
            "enter",
            "exit",
            "timing",
            "after_timing",
        ):
            raise ValueError("unknown lyric anchor")
        if isinstance(self.anchor, LyricTarget) and not self.anchor.timing:
            raise ValueError("referenced lyric anchor has no timing intervals")
        if self.duration is None:
            if (
                isinstance(self.anchor, str)
                and self.anchor != "timing"
                and isinstance(self.animation, StateAnimation)
                and not isinstance(self.animation, AnimationSequence)
            ):
                raise ValueError("display/after_timing anchors require an explicit duration")
        elif not isinstance(self.duration, TimeExpr):
            finite(self.duration)
            if self.duration <= 0:
                raise ValueError("lyric animation duration must be positive")

    def timing_intervals(self, target: LyricTarget) -> tuple[TimeSpan, ...]:
        """Resolve source clocks, optionally from an explicit other-track target.

        A referenced target is an immutable snapshot of its source timing and
        visual delay, independent of input ordering or runtime evaluation order.
        Display anchors are resolved separately from the actual target lifetime.
        """
        source = self.anchor if isinstance(self.anchor, LyricTarget) else target
        anchor = "after_timing" if self.anchor == "after_timing" else "timing"
        clocks = rule_clocks(anchor, 0, [source._clock_source()], None)
        return tuple(TimeSpan(*span) for _, span, _, _ in clocks if span is not None)

    def _factory_clocks(
        self, line: LyricLine, targets: tuple[LyricTarget, ...],
    ) -> Iterator[tuple[LyricTarget, TimeSpan | None, float | None, float]]:
        anchor = self.anchor
        if not isinstance(anchor, (str, LyricTarget)):
            for index, target in enumerate(targets):
                for span in anchor(line, target):
                    yield target, span, None, self.stagger * index
            return
        if type(self).timing_intervals is not LyricRule.timing_intervals and anchor not in ("enter", "exit"):
            for index, target in enumerate(targets):
                for span in self.timing_intervals(target):
                    note = span.duration
                    if anchor == "after_timing":
                        last = max(target.timing, key=lambda s: s.end, default=None)
                        note = None if last is None else last.end - last.start
                    yield target, span, note, self.stagger * index
            return
        source = anchor._clock_source() if isinstance(anchor, LyricTarget) else None
        kind = "timing" if isinstance(anchor, LyricTarget) else anchor
        clocks: list[AnchorSource]
        if source is None and kind in ("timing", "after_timing"):
            clocks = [target._clock_source() for target in targets]
        else:
            clocks = [((), 0.)] * len(targets)
        for index, interval, note, stagger in rule_clocks(kind, self.stagger, clocks, source):
            yield targets[index], TimeSpan(*interval) if interval is not None else None, note, stagger



@dataclass(frozen=True)
class _LyricBinding:
    target: LyricTarget
    animation: StateAnimation
    at: float | Literal["enter", "exit"]
    duration: float
    offset: float
    hold: bool

    compose: bool = False
    flexible: bool = False
    fit_end: Literal["display", "before_exit"] | None = None

    def retarget(self, names: Mapping[str, str], delay: float) -> _LyricBinding:
        target = self.target
        if target.node_id in names:
            target = edit_record(
                target,
                id=names[target.node_id] + target.id[len(target.node_id) :],
                node_id=names[target.node_id],
                aliases=tuple(names.get(name, name) for name in target.aliases),
                delay=target.delay + delay,
            )
        return replace(
            self,
            target=target,
            at=self.at + delay if isinstance(self.at, (int, float)) else self.at,
        )


@dataclass(frozen=True)
class _RuleFit:
    enter: float = 1.
    exit: float = 1.
    display_end: float = 0.
    release_end: float = 0.
    timing_end: float = 0.
    adaptive: bool = False
    row: int | None = None


def _animation_prefix(animation: StateAnimation, fraction: float) -> StateAnimation:
    from ._karaoke_motion import ZoomScale

    if isinstance(animation, Transform) and isinstance(animation.scale, ZoomScale):
        return replace(animation, scale=replace(animation.scale, duration=animation.scale.duration * fraction))
    if isinstance(animation, ShaderMotion):
        return replace(animation, progress_scale=animation.progress_scale * fraction)
    return StateFunction(lambda base, t: animation.sample(base, t * fraction), animation.channels)


@dataclass(frozen=True, kw_only=True)
class LyricLine(ObjectGroup):
    """An editable lyric line, with the same animate method as any visual node.

    Body and ruby belong to syllable groups, so whole-line and syllable animation
    compose through the ordinary Scene hierarchy. track_index counts lines in
    timing order within the selected track, starting at zero. query is a logical selection;
    it never reparents objects. The original measured layout remains available.
    required_display declares absolute-seconds visual intervals for allocation;
    it does not move the original timing clocks or create animation events.
    """

    layout: LyricLayout
    targets: tuple[LyricTarget, ...]
    fronts: tuple[LyricFront, ...] | None = None
    independent: tuple[ObjectGroup, ...] = ()
    track_index: int = 0
    required_display: tuple[TimeSpan, ...] = ()
    _fit_display: bool = field(default=False, repr=False, compare=False)
    _flexible_end: float = field(default=0, repr=False, compare=False)
    _optional_display: tuple[TimeSpan, ...] = field(default=(), repr=False, compare=False)
    _optional_objects: frozenset[str] = field(default=frozenset(), repr=False, compare=False)
    _scheduled: tuple[_LyricBinding, ...] = field(default=(), repr=False)
    _at_placement: tuple[Callable[[LyricLine, float, float], LyricLine], ...] | None = field(default=None, repr=False, compare=False)

    def __getstate__(self) -> object:
        state = vars(self)
        if pending := state.get("_pending_children") or state.get("_planned_row"):
            pending.read(self)
        return super().__getstate__()

    def __post_init__(self) -> None:
        super().__post_init__()
        if any(span.start < 0 or span.duration <= 0 for span in self.required_display):
            raise ValueError(
                "required display intervals must be positive absolute intervals"
            )

    @classmethod
    def from_layout(
        cls,
        layout: LyricLayout,
        *,
        tags: frozenset[str] = frozenset(),
        inline: tuple[ObjectGroup, ...] = (),
        independent: tuple[ObjectGroup, ...] = (),
        track_index: int = 0,
    ) -> LyricLine:
        """Build a line from shaped text, retaining repeat and ruby associations.

        Independent syllable animation requires boundaries that do not split a
        shaping cluster. Such boundaries fail explicitly, never split codepoints.
        """
        body = layout.body
        plan = layout._target_plan()

        def envelope(spans: tuple[TimedTextSpan, ...], bounds: tuple[float, float] | None) -> tuple[TimedTextSpan, ...]:
            return (replace(spans[0], start=bounds[0], end=bounds[1]),) if bounds is not None else ()

        targets = [LyricTarget(
            body.id, body.id, "line", envelope(body.timing, plan["timing"]), tags,
            center=Vec2(*plan["center"]), em_size=body.characters[0].em_size if body.characters else None,
        )]

        def glyph_target(
            facts: TargetGlyph, character: PositionedText, role: LyricRole, timing: tuple[TimedTextSpan, ...],
            reading: TimedTextSpan | None = None,
        ) -> LyricTarget:
            name = facts["id"]
            return LyricTarget(name, name, role, timing, tags, center=Vec2(*facts["center"]),
                               source_style=facts["sourceStyle"], font_size=character.object.font_size,
                               _line_x=tuple(facts["lineX"]), baseline=character.baseline, em_size=character.em_size,
                               _cell_left=facts["cellLeft"], _reading_span=reading)

        children: list[SceneObject] = []
        custom_units = (type(layout).unit_group is not LyricLayout.unit_group
                        or type(body).range_bounds is not TextLayout.range_bounds)
        assigned: set[str] = set()
        for group in plan["groups"]:
            index = group["index"]
            unit = layout.lyrics.units[index]
            if custom_units:
                visual = layout.unit_group(index)
                assigned.update(child.id for child in visual.children)
            else:
                members = [body.characters[g["index"]].object for g in group["body"]]
                members.extend(g.object for row in group["readings"] for g in layout.ruby[row["index"]].layout.characters)
                visual = layout._place_unit(group["id"], Vec2(*group["pivot"]), members)
            children.append(visual)
            spans = tuple(segment.timing for segment in unit.segments)
            targets.append(LyricTarget(visual.id, visual.id, "syllable", envelope(spans, group["timing"]), tags))
            for i, name in enumerate(group["segments"]):
                name = name if visual.id == group["id"] else f"{visual.id}/segment:{i}"
                targets.append(LyricTarget(name, visual.id, "segment", (spans[i],), tags))
            targets.extend(glyph_target(g, body.characters[g["index"]], "character", spans)
                           for g in group["body"] if not custom_units or g["id"] in assigned)
            for row in group["readings"]:
                ruby = layout.ruby[row["index"]]
                timing = (spans[row["segment"]],)
                targets.extend(glyph_target(g, ruby.layout.characters[g["index"]], "ruby", timing, clock)
                               for g, clock in zip(row["glyphs"], _reading_intervals(ruby, unit), strict=True))

        if custom_units:
            children.extend(item.object for item in body.characters if item.object.id not in assigned)
        else:
            children.extend(body.characters[i].object for i in plan["unassigned"])
        children.extend(inline)
        targets.extend(
            LyricTarget(cue.id, cue.id, "cue", (), tags)
            for cue in (*inline, *independent)
        )
        for cue in (*inline, *independent):
            targets.extend(LyricTarget(node.id, node.id, "cue_icon", tags=tags, front=node.target, center=node.local_center)
                           for node in cue._nodes() if isinstance(node, _FrontIcon))
        line = cls(
            id=body.id,
            lifetime=body.lifetime,
            children=tuple(children),
            layout=layout,
            targets=tuple(targets),
            independent=independent,
            track_index=track_index,
        )
        if cls is LyricLine and not custom_units:
            vars(line)["_simple_roles"] = True
        return line

    def with_display(self, display: Lifetime) -> LyricLine:
        """Change shared lyric visibility while preserving all existing local clocks.

        Nodes with this line's original window follow the change. Independently
        timed decorations and independent cues retain their own windows.
        """
        previous = self.lifetime
        native = (type(previous) is Lifetime and type(display) is Lifetime and
                  all(_native_scalar(t) for t in (previous.start, previous.end, display.start, display.end)))

        shared: dict[int, TextObject] = {}

        def adjust(node: SceneObject, children: tuple[SceneObject, ...]) -> SceneObject:
            if native and type(node) is TextObject and (updated := node._retimed_ink(previous, display, trim=True)) is not None:
                if updated is not node and updated.clip is node.clip:
                    shared[id(node)] = updated
                return updated
            if node.lifetime == previous:
                mask = node.clip
                limit = display.end - node.time_origin
                if isinstance(mask, RectangleClip) and isinstance(mask.deform, RectangleKeyframes):
                    keys = mask.deform
                    if keys._time_range[1] > limit:
                        mask = edit_record(mask, deform=keys._trim_end(limit))
                if display != previous or node.clock_start is None or mask is not node.clip:
                    if type(node) is ObjectGroup and native and mask is None and not node.animations and node.reference is None and 0. <= node.time_origin <= display.end:
                        return _copy_fields(node, lifetime=display, clock_start=node.time_origin, children=children)
                    if isinstance(node, ObjectGroup):
                        return edit_record(node, lifetime=display, clock_start=node.time_origin, clip=mask, children=children)
                    updated = edit_record(node, lifetime=display, clock_start=node.time_origin, clip=mask)
                    if isinstance(updated, TextObject) and mask is node.clip:
                        shared[id(node)] = updated
                    return updated
            if isinstance(node, ObjectGroup) and any(a is not b for a, b in zip(node.children, children, strict=True)):
                return edit_record(node, children=children)
            return node

        def measured(layout: TextLayout) -> TextLayout:
            characters = []
            changed = layout.lifetime != display
            for item in layout.characters:
                glyph = item.object
                if glyph.lifetime == previous and (display != previous or glyph.clock_start is None):
                    updated = shared.get(id(glyph))
                    if updated is None and native and type(glyph) is TextObject:
                        updated = glyph._retimed_ink(previous, display, trim=False)
                    if updated is None:
                        updated = edit_record(glyph, lifetime=display, clock_start=glyph.time_origin)
                    item = _copy_fields(item, object=updated) if type(item) is PositionedText else edit_record(item, object=updated)
                    changed = True
                characters.append(item)
            return replace(layout, lifetime=display, characters=tuple(characters)) if changed else layout

        result = _map_tree(self, adjust)
        assert isinstance(result, LyricLine)
        body = measured(self.layout.body)
        ruby = tuple(row if (layout := measured(row.layout)) is row.layout else replace(row, layout=layout)
                     for row in self.layout.ruby)
        if body is not self.layout.body or any(a is not b for a, b in zip(ruby, self.layout.ruby, strict=True)):
            result = replace(result, layout=replace(self.layout, body=body, ruby=ruby))
        # Retiming the built-in nodes above keeps every ID, edge and paint alias.
        self_vars = vars(self)
        res_vars = vars(result)
        if isinstance(catalog := self_vars.get("_target_catalog"), TargetCatalog) and catalog.shareable:
            res_vars["_target_catalog"] = catalog
            if (roles := self_vars.get("_role_cache")) is not None:
                res_vars["_role_cache"] = roles
        elif self_vars.get("_simple_roles") and type(self) is LyricLine:
            res_vars["_simple_roles"] = True
            if (roles := self_vars.get("_role_cache")) is not None:
                res_vars["_role_cache"] = roles
        return result

    @property
    def objects(self) -> tuple[ObjectGroup, ...]:
        """The line and its independently positioned cues for Scene.add."""
        return (self, *self.independent)

    def copy(self, *, id: str, offset: Vec2 | None = None, delay: float = 0) -> Self:
        """Copy visuals and retarget semantic identities, retaining original source.

        delay shifts visual anchors and lifetimes, never edits the source timing
        spans. offset moves the lyric group; independently positioned cues retain
        their own positions. Already-bound animations retain their local clocks.
        """
        copied = super().copy(id=id, offset=offset, delay=delay)
        independent = tuple(
            cue.copy(id=cue.id if id == self.id else f"{id}/{cue.id}", delay=delay)
            for cue in self.independent
        )
        names: dict[str, str] = {}

        def pair(original: SceneObject, clone: SceneObject) -> None:
            names[original.id] = clone.id
            if isinstance(original, ObjectGroup) and isinstance(clone, ObjectGroup):
                for before, after in zip(
                    original.children, clone.children, strict=True
                ):
                    pair(before, after)

        pair(self, copied)
        for before, after in zip(self.independent, independent, strict=True):
            pair(before, after)
        return replace(
            copied,
            independent=independent,
            _scheduled=tuple(
                binding.retarget(names, delay) for binding in self._scheduled
            ),
            targets=tuple(
                edit_record(
                    target,
                    id=names[target.node_id] + target.id[len(target.node_id) :],
                    node_id=names[target.node_id],
                    front=replace(target.front, id=names[target.node_id], time_origin=target.front.time_origin + delay)
                    if target.front is not None else None,
                    aliases=tuple(names[name] for name in target.aliases),
                    delay=target.delay + delay,
                )
                for target in self.targets
            ),
        )

    def _retarget_copy(self, names: Mapping[str, str], delay: float) -> Self:
        copied = super()._retarget_copy(names, delay)
        return replace(
            copied,
            required_display=tuple(
                TimeSpan(span.start + delay, span.end + delay)
                for span in self.required_display
            ),
            _scheduled=tuple(
                binding.retarget(names, delay) for binding in self._scheduled
            ),
            targets=tuple(
                edit_record(
                    target,
                    id=names[target.node_id] + target.id[len(target.node_id) :],
                    node_id=names[target.node_id],
                    front=replace(target.front, id=names[target.node_id], time_origin=target.front.time_origin + delay)
                    if target.front is not None else None,
                    aliases=tuple(names.get(name, name) for name in target.aliases),
                    delay=target.delay + delay,
                )
                if target.node_id in names
                else target
                for target in self.targets
            ),
        )

    @cached_property
    def _arrival_glyphs(self) -> dict[str, tuple[int, TextLayout, int, int, int]]:
        """Map a semantic target to its measured row, slot and source-order siblings."""
        owners, memberships = self.layout._unit_cells
        slots: dict[str, tuple[int, TextLayout, int, int, int]] = {}
        for i, (target, unit) in enumerate(zip(self.query("character"), owners, strict=True)):
            if unit >= 0:
                siblings = memberships[unit][1]
                slots[target.id] = unit, self.layout.body, i, siblings[0], siblings[-1] + 1
        readings = ((r, i) for r in self.layout.ruby for i in range(len(r.layout.characters)))
        for target, (row, i) in zip(self.query("ruby"), readings, strict=True):
            slots[target.id] = row.unit_index, row.layout, i, 0, len(row.layout.characters)
        return slots

    def _glyph_regions(
        self, *, automatic: bool,
    ) -> Iterator[tuple[LyricTarget, PositionedText, int, Box]]:
        """Pair semantic targets with their timed body's or reading's sweep bounds."""
        body = self.layout.body
        owners = self.layout._unit_cells[0]
        if any(index < 0 for index in owners):
            raise LayoutCapabilityError("shaped glyph has no containing lyric unit")
        queries = []
        for index, glyph in zip(owners, body.characters, strict=True):
            unit = self.layout.lyrics.units[index]
            queries.append((unit.start, unit.end, glyph._gap_shift, glyph.bounds) if automatic and not self.layout._vertical
                           else (unit.start, unit.end, 0., None))
        boxes = body._measure_ranges(tuple(queries))
        yield from zip(self.query("character"), body.characters, owners, boxes, strict=True)
        readings = ((glyph, ruby) for ruby in self.layout.ruby for glyph in ruby.layout.characters)
        for target, (glyph, ruby) in zip(self.query("ruby"), readings, strict=True):
            layout = ruby.layout
            if automatic and self.layout._vertical:
                bounds = glyph.ink_bounds or glyph.bounds
            elif automatic:
                bounds = layout._sweep_bounds(glyph.start, glyph.end, glyph)
            else:
                bounds = layout.bounds
            yield target, glyph, ruby.unit_index, bounds

    def query(
        self, *roles: LyricRole, tags: frozenset[str] = frozenset()
    ) -> tuple[LyricTarget, ...]:
        """Select roles/tags without changing hierarchy; ancestors win over children.

        Multiple segment identities sharing one node are retained for their
        separate clocks. An explicitly selected ancestor suppresses descendants
        so a bulk transform cannot be applied twice through parent inheritance.
        """
        mask = 0
        for role in roles:
            if role not in _LYRIC_ROLES:
                raise ValueError("unknown lyric target role")
            mask |= _LYRIC_ROLES[role]
        if not tags:
            state = vars(self)
            cache = cast("dict[int, tuple[LyricTarget, ...]] | None", state.get("_role_cache"))
            if cache is not None and (hit := cache.get(mask)) is not None:
                return hit
            if state.get("_simple_roles") and mask and ((mask & (mask - 1)) == 0 or mask == _CHAR_RUBY_MASK):
                selected = tuple(t for t in self.targets if _LYRIC_ROLES[t.role] & mask)
            else:
                indices = self._target_catalog.role_slots(mask)
                selected = tuple(self.targets[i] for i in indices)
            if cache is None:
                cache = state["_role_cache"] = {}
            cache[mask] = selected
            return selected
        indices = self._target_catalog.query({"roles": roles, "tags": tuple(tags)})
        return tuple(self.targets[i] for i in indices)

    @cached_property
    def _target_catalog(self) -> TargetCatalog:
        from ._scene_branches import _FROZEN

        if (planned := cast("_PlannedRow | None", vars(self).get("_planned_row"))) is not None:
            planned.materialize(self)
        parents: dict[str, str] = {}
        stable = type(self) is LyricLine and type(self.independent) is tuple and type(self.targets) is tuple
        retained = cast("_PendingChildren | None", vars(self).get("_pending_children"))
        pending = list(reversed(self.independent))
        if retained is None:
            pending.append(self)
        while pending:
            group = pending.pop()
            stable = stable and type(group) in _FROZEN and type(group.children) is tuple
            for child in group.children:
                parents[child.id] = group.id
                if type(child) not in _FROZEN:
                    stable = False
            pending.extend(child for child in reversed(group.children) if isinstance(child, ObjectGroup))
        # Record fields follow the native Target schema. Most semantic targets
        # have the same ID as their visual node.
        entries = [(t.id, t.node_id if t.node_id != t.id else None, t.role, tuple(t.tags), t.aliases)
                   for t in self.targets]
        stable = stable and all(type(t) is LyricTarget and type(t.aliases) is tuple and type(t.tags) is frozenset
                                for t in self.targets)
        data = _dumps({"id": self.id, "parents": parents, "targets": entries})
        return TargetCatalog(data, (retained.native,) if retained else (), stable)

    def _keep_target_catalog(self, row: LyricLine) -> LyricLine:
        # Metadata-only plan changes can share the immutable Rust catalog.
        # A template's replacement children, aliases or independent cues must
        # always be queried against their own ancestry.
        if row.id == self.id and row.targets is self.targets and row.children is self.children and row.independent is self.independent:
            self_vars = vars(self)
            row_vars = vars(row)
            if isinstance(catalog := self_vars.get("_target_catalog"), TargetCatalog) and catalog.shareable:
                row_vars["_target_catalog"] = catalog
                if (roles := self_vars.get("_role_cache")) is not None:
                    row_vars["_role_cache"] = roles
            elif self_vars.get("_simple_roles") and type(self) is LyricLine and type(row) is LyricLine:
                row_vars["_simple_roles"] = True
                if (roles := self_vars.get("_role_cache")) is not None:
                    row_vars["_role_cache"] = roles
        return row

    @cached_property
    def _targets_by_id(self) -> dict[str, LyricTarget]:
        return {target.id: target for target in self.targets}

    def _rule_targets(self, rule: LyricRule) -> tuple[LyricTarget, ...]:
        if isinstance(rule.target, LyricTarget):
            requested = (rule.target,)
        elif isinstance(rule.target, tuple):
            requested = rule.target
        else:
            return self.query(rule.target, tags=rule.tags)
        indices = self._target_catalog.query({
            "targets": [(t.id, t.node_id, t.role) for t in requested], "tags": tuple(rule.tags),
        })
        return tuple(self.targets[i] for i in indices)

    def _resolve(self, rules: tuple[LyricRule, ...]) -> tuple[_LyricBinding, ...]:
        bindings: list[_LyricBinding] = []
        selections = tuple((rule, self._rule_targets(rule)) for rule in rules)
        for rule, targets in selections:
            for target, span, note, stagger in rule._factory_clocks(self, targets):
                duration = rule.duration
                if isinstance(duration, TimeExpr):
                    duration = duration._seconds(note, None, f"{target.id}: LyricRule.duration")
                    if duration < 0:
                        raise ValueError(f"{target.id}: negative lyric duration")
                animation = (
                    rule.animation
                    if isinstance(rule.animation, StateAnimation)
                    else rule.animation(LyricAnimationContext(self, target, span, duration, note))
                )
                animation = _resolve_pivot(animation, target.center)
                if duration is None and isinstance(animation, AnimationSequence):
                    duration = animation.duration
                if duration is None:
                    if span is None or rule.anchor == "after_timing":
                        raise ValueError(
                            "display/after_timing anchors require an explicit "
                            "duration or animation sequence"
                        )
                    duration = span.duration
                offset = rule.offset
                if isinstance(offset, TimeExpr):
                    offset = offset._seconds(note, duration, f"{target.id}: LyricRule.offset")
                if duration > 0:
                    bindings.append(_LyricBinding(
                        target, animation,
                        span.start if span is not None
                        else "enter" if rule.anchor == "enter" else "exit",
                        duration, offset + stagger, rule.hold, rule.compose,
                    ))
        return tuple(bindings)

    def schedule(self, *rules: LyricRule) -> LyricLine:
        """Declare animations inside a Track effect, returning a new line.

        Factories resolve once per interval against this measured line. Track preparation
        reserves their time before layout and attaches clips after decoration
        and allocation, including any subsequently added material aliases.
        Display-relative enter/exit anchors use the final allocated lifetime.
        This method does not attach clips immediately; use bind for an already
        allocated line used directly in a Scene.
        """
        return self._keep_target_catalog(replace(self, _scheduled=(*self._scheduled, *self._resolve(rules))))

    def bind(self, *rules: LyricRule) -> LyricLine:
        """Resolve factories and semantic clocks into ordinary immutable clips.

        Sequences retain their authored seconds length unless duration overrides
        it. Unspecified pure animations use the timing interval length. Missing
        targets and zero-duration intervals do not invent animation time.
        """
        return self._bind(self._resolve(rules))

    def _bound_clips(
        self, bindings: tuple[_LyricBinding, ...], fit: _RuleFit | None, nodes: tuple[SceneObject, ...],
    ) -> dict[str, tuple[AnimationClip, ...]]:
        from ._karaoke_motion import RowSlide

        by_name = {node.id: node for node in nodes}
        clocks: list[tuple[float, float, float]] = []
        slots: dict[str, int] = {}
        alias_sets: dict[int, tuple[int, ...]] = {}
        missing: dict[int, str] = {}
        context = fit or _RuleFit()
        timing = (context.enter, context.exit, context.display_end, context.release_end,
                  context.timing_end, context.adaptive)
        targets = self._targets_by_id if fit is not None else {}
        records = []
        target_ids = []
        for binding in bindings:
            target = targets.get(binding.target.id, binding.target)
            key = id(target)
            target_ids.append(key)
            if (aliases := alias_sets.get(key)) is None:
                ids = []
                for name in (target.node_id, *target.aliases):
                    slot = slots.get(name)
                    if slot is None:
                        slot = slots[name] = len(clocks)
                        node = by_name.get(name)
                        clocks.append((node.lifetime.start, node.lifetime.end, node.time_origin) if node is not None else (0., 0., 0.))
                    if name not in by_name:
                        missing.setdefault(key, name)
                    ids.append(slot)
                aliases = alias_sets[key] = tuple(ids)
            at = binding.at
            flags = (int(at == "enter") | int(at == "exit") << 1 | int(binding.target.role == "cue") << 2
                     | int(binding.fit_end == "before_exit") << 3 | int(binding.fit_end == "display") << 4
                     | int(binding.hold) << 5)
            # Only surviving rules require a live target.
            records.append((flags, float(at) if isinstance(at, (int, float)) else 0., binding.duration,
                            binding.offset, aliases))
        plans, timelines, assignments = fit_lyric_row(timing, clocks, records)
        clips: list[AnimationClip] = []
        for binding, key, plan in zip(bindings, target_ids, plans, strict=True):
            if plan is None:
                continue
            if fit is not None and binding.target.id not in targets:
                raise KeyError(binding.target.id)
            hold, prefix, positions = plan
            motion = binding.animation if prefix == 1 else _animation_prefix(binding.animation, prefix)
            if fit is not None and isinstance(motion, RowSlide):
                motion = motion.for_row(fit.row)
            if key in missing:
                raise KeyError(missing[key])
            clips.extend(AnimationClip(start, duration, motion, hold, compose=binding.compose) for start, duration in positions)
        shared = [tuple(clips[i] for i in sequence) for sequence in timelines]
        return {name: shared[slot] for name, slot in zip(slots, assignments, strict=True) if shared[slot]}

    def _bind(
        self, bindings: tuple[_LyricBinding, ...], *,
        stamp: Callable[[EventOrigin | None], EventOrigin] | None = None, fit: _RuleFit | None = None,
        extrusion: Extrusion | None = None, glyphs: frozenset[str] = frozenset(),
    ) -> LyricLine:
        if not bindings and stamp is None:
            return self
        from .lyrics._bound_timelines import bind_text_timelines

        nodes = tuple(node for root in self.objects for node in root._nodes()) if bindings else ()
        additions = self._bound_clips(bindings, fit, nodes) if bindings else {}
        timelines = bind_text_timelines(nodes, additions)

        def apply(node: SceneObject, children: tuple[SceneObject, ...]) -> SceneObject:
            extra = additions.get(node.id)
            origin = stamp(node.origin) if stamp is not None else node.origin
            if type(node) is TextObject and (bound := timelines.get(id(node))) is not None:
                clips, status = bound
                if status:
                    _timeline_error(status, node.id)
                return node._with_bound_timeline(clips, origin,
                    extrusion if extrusion is not None and node.id in glyphs else node.extrusion)
            animations = (*node.animations, *extra) if extra else node.animations
            if isinstance(node, ObjectGroup):
                if stamp is None and not extra and all(a is b for a, b in zip(children, node.children, strict=True)):
                    return node
                lifetime = node.lifetime
                if extra and isinstance(node, _FrontIcon):
                    end = max(node.time_origin + clip.end for clip in extra)
                    if end > lifetime.end:
                        lifetime = Lifetime(lifetime.start, end)
                return edit_record(node, animations=animations, children=children, origin=origin, lifetime=lifetime)
            if stamp is None and not extra:
                return node
            return edit_record(node, animations=animations, origin=origin,
                           extrusion=extrusion if extrusion is not None and node.id in glyphs else node.extrusion)

        result = _map_tree(self, apply)
        assert isinstance(result, LyricLine)
        independent = tuple(_map_tree(cue, apply) for cue in self.independent)
        assert all(isinstance(cue, ObjectGroup) for cue in independent)
        return replace(
            result,
            independent=tuple(
                cue for cue in independent if isinstance(cue, ObjectGroup)
            ),
        )


class _RowField:
    # Non-data descriptors leave ordinary rows on normal instance lookup.
    def __init__(self, name: str) -> None:
        self.name = name

    def __get__(self, row: LyricLine | None, owner: type[LyricLine]) -> object:
        if row is not None:
            state = vars(row)
            pending = cast("_PendingChildren | _PlannedRow | None", state.get("_pending_children") or state.get("_planned_row"))
            if pending is not None:
                if self.name == "children":
                    return pending.read(row)
                pending.read_semantics(row)
            if self.name in state:
                return state[self.name]
        if self.name == "fronts":
            return None
        raise AttributeError(self.name)


for _field in ("children", "targets", "fronts"):
    type.__setattr__(LyricLine, _field, _RowField(_field))
