"""Seekable motion along one layout axis, shared by paint and event consumers."""

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal, Protocol, runtime_checkable

from .geometry import Vec2, finite
from .scene import ObjectGroup
from .scene_animation import AnimationClip, StateAnimation, TimeSpan, local_seconds


class SweepFront(Protocol):
    """A position on a layout axis at local seconds, independent of prior queries."""

    def at(self, seconds: float, /) -> float:
        """Return the position on the layout axis at local seconds."""
        ...


@dataclass(frozen=True)
class Crossing:
    """Arrival at a layout coordinate in local seconds, with signed travel direction."""

    seconds: float
    direction: Literal[-1, 1]


@runtime_checkable
class CrossingFront(SweepFront, Protocol):
    """A front that also reports arrivals in time order, once per traversal."""

    def crossings(self, position: float, /) -> tuple[Crossing, ...]:
        """Return each traversal of this position in chronological order."""
        ...


@dataclass(frozen=True)
class KeyframeFront:
    """Piecewise-linear (local seconds, axis position) keys with held endpoints.

    Two consecutive keys at the same time describe a jump. A moving segment
    owns its arrival endpoint. Leaving a hold or reversing at that endpoint
    does not emit a second arrival there.
    """

    keys: tuple[tuple[float, float], ...]

    def __post_init__(self) -> None:
        keys = tuple((local_seconds(t, 0), x) for t, x in self.keys)
        if not keys:
            raise ValueError("a sweep front needs at least one key")
        for i, (t, x) in enumerate(keys):
            finite(t, x)
            if i and t < keys[i - 1][0]:
                raise ValueError("front times must be nondecreasing")
            if i >= 2 and t == keys[i - 2][0]:
                raise ValueError("a front jump has at most two keys at one time")
        object.__setattr__(self, "keys", keys)

    def at(self, seconds: float, /) -> float:
        """Sample the position, taking the new value exactly at a jump."""
        finite(seconds)
        seconds = local_seconds(seconds, 0)
        i = bisect_right(self.keys, seconds, key=lambda k: k[0])
        if i == 0:
            return self.keys[0][1]
        t, x = self.keys[i - 1]
        if i == len(self.keys):
            return x
        end, y = self.keys[i]
        return x + (y - x) * ((seconds - t) / (end - t))

    def crossings(self, position: float, /) -> tuple[Crossing, ...]:
        """Find every arrival, including all positions passed by an instantaneous jump."""
        finite(position)
        hits: list[Crossing] = []
        for (t, x), (end, y) in pairwise(self.keys):
            if x < position <= y or y <= position < x:
                at = end if position == y else t + (end - t) * ((position - x) / (y - x))
                hits.append(Crossing(at, 1 if x < y else -1))
        return tuple(hits)


@dataclass(frozen=True)
class FrontTarget:
    """A layout center projected onto a front, with an absolute clock origin.

    center is a point in the layout parent's pixels. position uses the provider's
    axis units. Arrivals are in local seconds, independent of visual transforms.
    """

    id: str
    center: Vec2
    position: float
    front: SweepFront
    time_origin: float

    def arrivals(self, *, action: str, occurrence: Literal["first", "each"] = "each",
                 direction: Literal[-1, 1] | None = None) -> tuple[Crossing, ...]:
        """Select visits to the layout point for an animation or an emission schedule."""
        if not isinstance(self.front, CrossingFront):
            raise ValueError(f"{action} on {self.id!r} requires crossings(position) from "
                             f"{type(self.front).__name__}; supply explicit animation clip times instead")
        if occurrence not in ("first", "each") or direction not in (None, -1, 1):
            raise ValueError("unknown crossing occurrence or direction")
        hits = tuple(hit for hit in self.front.crossings(self.position) if direction in (None, hit.direction))
        return hits[:1] if occurrence == "first" else hits


@dataclass(frozen=True)
class OnCrossing:
    """Start an animation on first or every arrival at a fixed layout coordinate.

    The front and returned animation clips use the same local clock in seconds.
    Optional direction filtering happens before selecting the first arrival.
    """

    animation: StateAnimation
    duration: float
    occurrence: Literal["first", "each"] = "first"
    direction: Literal[-1, 1] | None = None

    def __post_init__(self) -> None:
        finite(self.duration)
        if self.duration <= 0 or self.occurrence not in ("first", "each") or self.direction not in (-1, 1, None):
            raise ValueError("invalid crossing duration, occurrence or direction")

    def bind(self, target: FrontTarget) -> tuple[AnimationClip, ...]:
        """Bind on the target's layout clock and include its ID in capability errors."""
        hits = target.arrivals(action=type(self.animation).__name__, occurrence=self.occurrence,
                               direction=self.direction)
        return tuple(AnimationClip(hit.seconds, self.duration, self.animation, hold=False, compose=True)
                     for hit in hits)


@dataclass(frozen=True)
class LyricFront:
    """A painted body sweep for one lyric unit. Sample at original song seconds.

    The point is in the line's layout space. A copied line's target delay
    shifts its clock while leaving these source measurements reusable.
    """

    unit: int
    time: TimeSpan
    point: Callable[[float], Vec2]


@dataclass(frozen=True, kw_only=True)
class _FrontIcon(ObjectGroup):
    target: FrontTarget
    local_center: Vec2
