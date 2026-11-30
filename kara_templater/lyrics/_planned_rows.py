"""Defer built-in lyric row tree construction until edited or lowered directly to Hook draws."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from threading import Lock
from typing import TYPE_CHECKING

from .. import _core
from .._scene_records import edit_record
from ..lyric_line import LyricLine, _animation_prefix, _LyricBinding, _RuleFit
from ..scene import Lifetime, SceneObject, TextObject
from ..scene_animation import AnimationClip, _native_scalar
from ..text.layout import TextLayout
from .layout import LyricLayout

if TYPE_CHECKING:
    from ..karaoke_effects import _PlannedPaint
    from ..sources import EventOrigin
    from .placement import LineLayoutRequest, Placement
    from .tracks import LyricSource, Track


def _retime_text_layout(layout: TextLayout, previous: Lifetime, display: Lifetime, native: bool) -> TextLayout:
    changed = layout.lifetime != display
    characters = []
    for item in layout.characters:
        glyph = item.object
        if glyph.lifetime == previous and (display != previous or glyph.clock_start is None):
            updated = glyph._retimed_ink(previous, display, trim=False) if native and type(glyph) is TextObject else None
            if updated is None:
                updated = edit_record(glyph, lifetime=display, clock_start=glyph.time_origin)
            item = edit_record(item, object=updated)
            changed = True
        characters.append(item)
    return replace(layout, lifetime=display, characters=tuple(characters)) if changed else layout


def _retime_layout(layout: LyricLayout, previous: Lifetime, display: Lifetime) -> LyricLayout:
    native = (
        type(previous) is Lifetime
        and type(display) is Lifetime
        and all(_native_scalar(t) for t in (previous.start, previous.end, display.start, display.end))
    )
    body = _retime_text_layout(layout.body, previous, display, native)
    ruby = tuple(
        row if (updated := _retime_text_layout(row.layout, previous, display, native)) is row.layout
        else replace(row, layout=updated)
        for row in layout.ruby
    )
    if body is layout.body and all(a is b for a, b in zip(ruby, layout.ruby, strict=True)):
        return layout
    return replace(layout, body=body, ruby=ruby)


def _root_animations(
    root_id: str,
    display: Lifetime,
    time_origin: float,
    existing: tuple[AnimationClip, ...],
    bindings: tuple[_LyricBinding, ...],
    fit: _RuleFit,
) -> tuple[AnimationClip, ...]:
    from .._karaoke_motion import RowSlide

    root_bindings = [b for b in bindings if b.target.node_id == root_id]
    if not root_bindings:
        return existing
    timing = (fit.enter, fit.exit, fit.display_end, fit.release_end, fit.timing_end, fit.adaptive)
    clocks = [(display.start, display.end, time_origin)]
    records: list[tuple[int, float, float, float, tuple[int, ...]]] = []
    for binding in root_bindings:
        at = binding.at
        flags = (
            int(at == "enter")
            | int(at == "exit") << 1
            | int(binding.target.role == "cue") << 2
            | int(binding.fit_end == "before_exit") << 3
            | int(binding.fit_end == "display") << 4
            | int(binding.hold) << 5
        )
        records.append((flags, float(at) if isinstance(at, (int, float)) else 0.0, binding.duration, binding.offset, (0,)))
    plans, timelines, assignments = _core.fit_lyric_row(timing, clocks, records)
    clips: list[AnimationClip] = []
    for binding, plan in zip(root_bindings, plans, strict=True):
        if plan is None:
            continue
        hold, prefix, positions = plan
        motion = binding.animation if prefix == 1 else _animation_prefix(binding.animation, prefix)
        if isinstance(motion, RowSlide):
            motion = motion.for_row(fit.row)
        clips.extend(AnimationClip(start, duration, motion, hold, compose=binding.compose) for start, duration in positions)
    added = tuple(clips[i] for i in timelines[assignments[0]])
    return (*existing, *added) if added else existing


class _PlannedRow:
    """Retained lyric row plan that materializes editable children only on demand."""

    def __init__(
        self,
        track: Track,
        source: LyricSource,
        layout_request: LineLayoutRequest,
        placement: Placement,
        unplaced: LyricLine,
        bindings: tuple[_LyricBinding, ...],
        paint: _PlannedPaint,
        entry_scale: float,
        exit_scale: float,
        fit: _RuleFit,
        finish: Callable[[], LyricLine],
    ) -> None:
        self.track = track
        self.source = source
        self.layout_request = layout_request
        self.placement = placement
        self.unplaced = unplaced
        self.bindings = bindings
        self.paint = paint
        self.entry_scale = entry_scale
        self.exit_scale = exit_scale
        self.fit = fit
        self._finish = finish
        self._lock = Lock()
        self.root_id = unplaced.id
        self._id_prefixes = (f"{unplaced.id}/unit:", f"{unplaced.id}/text:", f"{unplaced.id}/ruby:")

    def might_contain(self, name: str) -> bool:
        return name.startswith(self._id_prefixes)

    def materialize(self, row: LyricLine) -> LyricLine:
        with self._lock:
            state = vars(row)
            if "children" not in state:
                restored = self._finish()
                state["children"] = restored.children
                state["targets"] = restored.targets
                state["fronts"] = restored.fronts
                state.pop("_planned_row", None)
                state.pop("_target_catalog", None)
                state.pop("_role_cache", None)
            return row

    def read_semantics(self, row: LyricLine) -> None:
        self.materialize(row)

    def read(self, row: LyricLine) -> tuple[SceneObject, ...]:
        self.materialize(row)
        return row.children


def plan_row(
    track: Track,
    source: LyricSource,
    layout_request: LineLayoutRequest,
    placement: Placement,
    unplaced: LyricLine,
    bindings: tuple[_LyricBinding, ...],
    paint: _PlannedPaint,
    finish: Callable[[], LyricLine],
    stamp: Callable[[EventOrigin | None], EventOrigin],
) -> LyricLine:
    entry_scale, exit_scale = _core.transition_fit(
        layout_request.timing.start,
        layout_request.timing.end,
        placement.display.start,
        placement.display.end,
        layout_request.entrance,
        layout_request.exit,
        layout_request._adaptive_handoff,
    )
    fit = _RuleFit(
        entry_scale,
        exit_scale,
        placement.display.end,
        placement.display.end - layout_request.exit * exit_scale,
        layout_request.timing.end,
        layout_request._adaptive_handoff,
        placement.row,
    )
    display = placement.display
    clock_start = unplaced.time_origin
    animations = _root_animations(unplaced.id, display, clock_start, unplaced.animations, bindings, fit)
    layout = _retime_layout(unplaced.layout, unplaced.lifetime, display)
    state = replace(unplaced.state, position=unplaced.state.position + placement.position)
    origin = stamp(unplaced.origin)

    row = object.__new__(LyricLine)
    vars(row).update(
        id=unplaced.id,
        lifetime=display,
        state=state,
        layer=unplaced.layer,
        animations=animations,
        clip=unplaced.clip,
        clock_start=clock_start,
        reference=unplaced.reference,
        origin=origin,
        layout=layout,
        independent=(),
        track_index=unplaced.track_index,
        required_display=unplaced.required_display,
        _fit_display=False,
        _flexible_end=0,
        _optional_display=(),
        _optional_objects=frozenset(),
        _scheduled=(),
        _at_placement=None,
        _planned_row=_PlannedRow(
            track, source, layout_request, placement, unplaced, bindings, paint,
            entry_scale, exit_scale, fit, finish,
        ),
    )
    return row
