"""Construct numeric lyric effects from a fitted scene before compilation."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import Any, Literal, NamedTuple, cast

from . import _core
from .compiler import _encode_faces, _pack_scene_json, _scene_json
from .fonts import FontSource
from .layout import MeasuredGlyph, MeasuredSpan, SweepTiming
from .motion import Motion
from .paint import MaterialClip
from .track import LyricSpan


@dataclass(frozen=True, slots=True)
class Animation:
    """Place a local motion or material at an absolute scene time in seconds.

    An omitted shader or material duration uses the target's singing duration.
    """

    at: float
    motion: Motion | None = None
    material: MaterialClip | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.at):
            raise ValueError("animation start must be finite")
        if self.motion is None and self.material is None:
            raise ValueError("animation needs a motion or material")

    def _definition(self) -> dict[str, object]:
        definition = {}
        if self.motion is not None:
            definition["motion"] = self.motion.to_portable()
        if self.material is not None:
            definition["material"] = self.material.to_portable()
        return definition


@dataclass(frozen=True, slots=True)
class GlyphContext:
    """One visible body cell in the selected part of a fitted line, in logical order."""

    selection: MeasuredSpan
    glyphs: tuple[MeasuredGlyph, ...]
    index: int

    @property
    def target(self) -> MeasuredGlyph:
        """Return the current shaped glyph."""
        return self.glyphs[self.index]

    def relative(self, offset: int) -> MeasuredGlyph | None:
        """Look up a selected neighbour in reading order, or None at the boundary."""
        index = self.index + offset
        return self.glyphs[index] if 0 <= index < len(self.glyphs) else None


@dataclass(frozen=True, slots=True)
class SweepHit:
    """One complete crossing of a selected body glyph in traversal order."""

    selection: MeasuredSpan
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

    def relative(self, offset: int) -> SweepHit | None:
        """Move in traversal order within the binding scope, or return None."""
        index = self.index + offset
        if 0 <= index < len(self.crossings):
            return SweepHit(self.selection, self.crossings, index)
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

    def _bind(
        self, selection: MeasuredSpan, path: tuple[int, ...]
    ) -> Iterable[tuple[MeasuredGlyph, Animation]]:
        glyphs = tuple(g for g in selection.body if g.ink is not None)
        contexts = (GlyphContext(selection, glyphs, i) for i in range(len(glyphs)))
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

    def __post_init__(self) -> None:
        if self.scope not in ("round", "line"):
            raise ValueError("sweep binding scope must be round or line")
        if self.channel not in ("fill", "outline"):
            raise ValueError("sweep binding channel must be fill or outline")

    def _bind(
        self, selection: MeasuredSpan, path: tuple[int, ...]
    ) -> Iterable[tuple[MeasuredGlyph, Animation]]:
        return _effects(self.build, self._contexts(selection), path)

    def _contexts(self, selection: MeasuredSpan) -> Iterable[SweepHit]:
        """Visit each sweep round in traversal order, breaking ties by reading order."""
        groups: dict[
            tuple[tuple[int, int], int] | None, list[tuple[MeasuredGlyph, SweepTiming]]
        ] = {}
        for glyph in selection.body:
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
                yield SweepHit(selection, crossings, index)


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
        for selection in selections[key]:
            for glyph, animation in job._bind(selection, path):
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
            instances.append(
                [item.record, *item.glyph.body_range, item.animation.at, ids[key]]
            )
        output["animations"] = {"definitions": definitions, "instances": instances}
