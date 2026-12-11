"""Construct numeric lyric effects from a fitted scene before compilation."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import groupby
from types import MappingProxyType
from typing import Any, Literal, NamedTuple, cast

from . import _core
from .compiler import _encode_faces, _pack_scene_json, _scene_json
from .fonts import FontSource
from .layout import Interval, MeasuredGlyph, MeasuredSpan, SweepTiming
from .motion import Motion
from .paint import MaterialClip
from .track import LyricSpan, StippleDissolve


@dataclass(frozen=True, slots=True)
class Animation:
    """Place a local motion, material or whole-glyph dissolve at an absolute scene time in seconds.

    A supplied duration fits all effects to the same interval. Otherwise, local timing
    applies and an omitted shader or material duration uses the target's singing duration.
    A whole-glyph dissolve ignores the wipe delay and defaults to its feather time.
    """

    at: float
    motion: Motion | None = None
    material: MaterialClip | None = None
    dissolve: StippleDissolve | None = None
    duration: float | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.at):
            raise ValueError("animation start must be finite")
        if self.motion is None and self.material is None and self.dissolve is None:
            raise ValueError("animation needs a motion, material or dissolve")
        if self.duration is not None and (
            not math.isfinite(self.duration) or self.duration <= 0
        ):
            raise ValueError("animation duration must be finite and positive")

    @property
    def interval(self) -> Interval:
        """Scene interval from placement through the last explicit finish."""
        return Interval(self.at, self.end)

    @property
    def end(self) -> float:
        """Latest explicit end of the animation, excluding drifting particles.

        Raise ValueError when a duration depends on the target's singing interval.
        """
        if self.duration is not None:
            return self.at + self.duration
        ends = []
        if self.motion is not None:
            motion = self.motion
            if motion.keyframes:
                ends.append(motion.keyframes[-1].time)
            elif motion.duration is not None:
                ends.append((motion.start or 0) + motion.duration)
            else:
                raise ValueError(
                    "shader motion needs an explicit duration to compute end"
                )
        if self.material is not None:
            clip = self.material
            if clip.end is not None:
                ends.append(clip.end)
            elif clip.duration is not None:
                ends.append(clip.start + clip.duration)
            else:
                raise ValueError("material needs an explicit duration to compute end")
        if self.dissolve is not None:
            ends.append(self.dissolve.feather)
        return self.at + max(ends)

    def _definition(self) -> dict[str, object]:
        definition = {}
        if self.motion is not None:
            definition["motion"] = self.motion._encode(fit=self.duration is not None)
        if self.material is not None:
            definition["material"] = self.material.to_portable()
        if self.dissolve is not None:
            style = self.dissolve.to_portable()
            del style["delay"]
            if self.duration is not None:
                del style["feather"]
            definition["dissolve"] = style
        return definition


def _tail_index(index: int, size: int, count: int) -> int:
    offset = index - max(size - count, 0)
    if count < 1 or offset < 0:
        raise ValueError("target is outside the requested tail")
    return offset


@dataclass(frozen=True, slots=True)
class _Context:
    selection: MeasuredSpan
    lines: tuple[MeasuredSpan, ...] = field(kw_only=True, default=(), repr=False)
    line_index: int = field(kw_only=True, default=0)
    references: Mapping[str, MeasuredSpan] = field(
        kw_only=True, default_factory=lambda: MappingProxyType({}), hash=False
    )

    @property
    def line(self) -> Interval:
        """Singing interval of the full line."""
        return self.selection.line.timing

    def relative_line(self, offset: int) -> MeasuredSpan | None:
        """Return the selection on a neighbouring matched line, or None at the boundary."""
        if offset == 0:
            return self.selection
        index = self.line_index + offset
        return self.lines[index] if 0 <= index < len(self.lines) else None


@dataclass(frozen=True, slots=True)
class GlyphContext(_Context):
    """One visible body cell in the selected part of a fitted line, in logical order."""

    glyphs: tuple[MeasuredGlyph, ...]
    index: int

    @property
    def target(self) -> MeasuredGlyph:
        """Return the current shaped glyph."""
        return self.glyphs[self.index]

    def tail_index(self, count: int) -> int:
        """Zero-based position among the last count glyphs. Raise outside that tail."""
        return _tail_index(self.index, len(self.glyphs), count)

    def relative(self, offset: int) -> MeasuredGlyph | None:
        """Look up a selected neighbour in reading order, or None at the boundary."""
        index = self.index + offset
        return self.glyphs[index] if 0 <= index < len(self.glyphs) else None


@dataclass(frozen=True, slots=True)
class SweepHit(_Context):
    """One complete crossing of a selected body glyph in traversal order."""

    crossings: tuple[tuple[MeasuredGlyph, SweepTiming], ...]
    index: int

    @property
    def target(self) -> MeasuredGlyph:
        """Return the glyph reached by this crossing."""
        return self.crossings[self.index][0]

    @property
    def timing(self) -> SweepTiming:
        """Return absolute crossing times and the source sweep window."""
        return self.crossings[self.index][1]

    def tail_index(self, count: int) -> int:
        """Zero-based position among the last count crossings. Raise outside that tail."""
        return _tail_index(self.index, len(self.crossings), count)

    def relative(self, offset: int) -> SweepHit | None:
        """Move in traversal order within the binding scope, or return None."""
        index = self.index + offset
        if 0 <= index < len(self.crossings):
            return replace(self, index=index)
        return None


def _effects[C: GlyphContext | SweepHit](
    build: Callable[[C], Animation | Iterable[Animation]],
    contexts: Iterable[C],
    path: tuple[int, ...],
) -> Iterable[tuple[MeasuredGlyph, Animation]]:
    for ctx in contexts:
        glyph = ctx.target
        try:
            result = build(ctx)
            for animation in (result,) if isinstance(result, Animation) else result:
                if not isinstance(animation, Animation):
                    raise TypeError(
                        "a lyric binding must return an Animation or iterable of Animations"
                    )
                yield glyph, animation
        except Exception as exc:
            exc.add_note(
                f"track {path}, line {glyph.line!r}, glyph {glyph.text!r} {glyph.body_range}"
            )
            raise


@dataclass(frozen=True, slots=True)
class GlyphBinding:
    """Build animations for each visible body glyph of a lyric selection."""

    span: LyricSpan
    build: Callable[[GlyphContext], Animation | Iterable[Animation]]
    references: Mapping[str, LyricSpan] | None = None

    def _bind(
        self, ctx: _Context, path: tuple[int, ...]
    ) -> Iterable[tuple[MeasuredGlyph, Animation]]:
        glyphs = tuple(g for g in ctx.selection.body if g.ink is not None)
        contexts = (
            GlyphContext(
                ctx.selection,
                glyphs,
                i,
                lines=ctx.lines,
                line_index=ctx.line_index,
                references=ctx.references,
            )
            for i in range(len(glyphs))
        )
        return _effects(self.build, contexts, path)


@dataclass(frozen=True, slots=True)
class SweepBinding:
    """Build animations for each complete horizontal body sweep crossing.

    The default round scope keeps repeated notes and independent sweeps separate.
    Use scope="line" to visit all selected crossings by entry time across syllables
    and repeats. Ties retain logical order.
    """

    span: LyricSpan
    build: Callable[[SweepHit], Animation | Iterable[Animation]]
    channel: Literal["fill", "outline"] = "fill"
    scope: Literal["round", "line"] = "round"
    references: Mapping[str, LyricSpan] | None = None

    def __post_init__(self) -> None:
        if self.scope not in ("round", "line"):
            raise ValueError("sweep binding scope must be round or line")
        if self.channel not in ("fill", "outline"):
            raise ValueError("sweep binding channel must be fill or outline")

    def _bind(
        self, ctx: _Context, path: tuple[int, ...]
    ) -> Iterable[tuple[MeasuredGlyph, Animation]]:
        return _effects(self.build, self._contexts(ctx), path)

    def _contexts(self, ctx: _Context) -> Iterable[SweepHit]:
        """Visit each sweep round in traversal order, breaking ties by reading order."""
        groups: dict[
            tuple[tuple[int, int], int] | None, list[tuple[MeasuredGlyph, SweepTiming]]
        ] = {}
        for glyph in ctx.selection.body:
            if glyph.ink is not None:
                for timing in glyph.sweeps:
                    key = (
                        (timing.body_range, timing.round)
                        if self.scope == "round"
                        else None
                    )
                    groups.setdefault(key, []).append((glyph, timing))
        for group in groups.values():
            crossings = tuple(sorted(group, key=lambda item: item[1].enter))
            for index in range(len(crossings)):
                yield SweepHit(
                    ctx.selection,
                    crossings,
                    index,
                    lines=ctx.lines,
                    line_index=ctx.line_index,
                    references=ctx.references,
                )


type Job = tuple[tuple[int, ...], GlyphBinding | SweepBinding]


class _Instance(NamedTuple):
    path: tuple[int, ...]
    record: int
    glyph: MeasuredGlyph
    animation: Animation


def bound_effects(
    payload: dict[str, Any],
    jobs: list[Job],
    fonts: Sequence[FontSource | bytes | tuple[bytes, int]],
) -> Iterable[_Instance]:
    if not jobs:
        return
    # Scope changes iteration order only. Share the fitted cells across callbacks
    # without regrouping callbacks or changing their declaration order.
    keys = [
        (path, job.span, job.channel if isinstance(job, SweepBinding) else None)
        for path, job in jobs
    ]
    unique = dict.fromkeys(keys)
    for (_, job), (path, _, channel) in zip(jobs, keys, strict=True):
        for span in (job.references or {}).values():
            unique[path, span, channel] = None
    queries = [
        (path, {"span": span.to_portable(), "target": "body", "sweep": channel})
        for path, span, channel in unique
    ]
    report = _core.layout_scene(
        _pack_scene_json(payload),
        _encode_faces(fonts),
        request=_scene_json({"type": "bindings", "queries": queries}),
    )
    rows = cast(list[list[dict[str, Any]]], report["selections"])
    selections = {
        key: tuple(MeasuredSpan._from_wire(row) for row in lines)
        for key, lines in zip(unique, rows, strict=True)
    }
    for (path, job), key in zip(jobs, keys, strict=True):
        named = {}
        for name, span in (job.references or {}).items():
            matches = selections[path, span, key[2]]
            if len(matches) != 1:
                raise ValueError(
                    f"track {path}, reference {name!r} matches {len(matches)} lines"
                )
            named[name] = matches[0]
        references = MappingProxyType(named)
        lines = selections[key]
        for i, selection in enumerate(lines):
            ctx = _Context(selection, lines=lines, line_index=i, references=references)
            for glyph, animation in job._bind(ctx, path):
                yield _Instance(path, selection.line.source_record, glyph, animation)


def bind(
    payload: dict[str, Any],
    jobs: list[Job],
    fonts: Sequence[FontSource | bytes | tuple[bytes, int]],
) -> None:
    # Scene traversal emits all bindings of a track together. Release the interning
    # index after each track and keep only numeric references in the scene.
    bound = bound_effects(payload, jobs, fonts)
    for path, group in groupby(bound, key=lambda item: item.path):
        container = payload
        for index in path[:-1]:
            container = container["draws"][index]["group"]
        output = container["draws"][path[-1]]["track"]["output"]
        ids: dict[bytes, int] = {}
        definitions = []
        instances = []
        for item in group:
            definition = item.animation._definition()
            # Material arguments can include mutable lists, so compare encoded values.
            key = _scene_json(definition)
            if key not in ids:
                ids[key] = len(definitions)
                definitions.append(definition)
            instance = [
                item.record,
                *item.glyph.body_range,
                item.animation.at,
                ids[key],
            ]
            if item.animation.duration is not None:
                instance.append(item.animation.duration)
            instances.append(instance)
        output["animations"] = {"definitions": definitions, "instances": instances}
