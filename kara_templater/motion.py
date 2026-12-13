"""Declarative motions, keyframe sampling, presets, and WGSL ShaderMotion."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

import kara_templater

from .types import Color, Curve, EasingName, Vec2, encode_curve


@dataclass(frozen=True, slots=True)
class Keyframe:
    """Pose keyframe at a time in scene seconds. The easing applies toward the next keyframe."""

    time: float
    x: float = 0.0
    y: float = 0.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0
    easing: Curve = "linear"


@dataclass(frozen=True, slots=True)
class Motion:
    """Declarative keyframe or shader-driven motion for a draw or group."""

    keyframes: tuple[Keyframe, ...] = ()
    program: str | None = None
    start: float | None = None
    duration: float | None = None
    parameters: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if self.program is not None:
            if self.keyframes:
                raise ValueError("Motion cannot combine keyframes with a shader program")
            if self.duration is not None and self.duration <= 0.0:
                raise ValueError("shader motion duration must be positive")
        elif len(self.keyframes) < 2:
            raise ValueError("keyframe Motion requires at least 2 keyframes")

    def at(self, start: float, *, duration: float | None = None) -> kara_templater.Animation:
        """Place a lyric motion, optionally fitting its full timeline to duration."""
        return kara_templater.Animation(start, motion=self, duration=duration)

    def during(self, interval: kara_templater.Interval) -> kara_templater.Animation:
        """Fit the motion to a scene interval, preserving relative keyframe spacing."""
        return self.at(interval.start, duration=interval.duration)

    @classmethod
    def from_relative_keyframes(cls, start: float, *keyframes: Keyframe) -> Motion:
        """Place pose keyframes at offsets in seconds from a scene start time."""
        return cls(tuple(replace(frame, time=start + frame.time) for frame in keyframes))

    @classmethod
    def shader(
        cls,
        program: str,
        *,
        start: float | None = None,
        duration: float | None = None,
        parameters: Sequence[float] = (),
    ) -> Motion:
        """Bind a registered ShaderMotion program by name."""
        return cls(
            program=program,
            start=start,
            duration=duration,
            parameters=tuple(float(p) for p in parameters),
        )

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene Motion wire format."""
        return self._encode(fit=False)

    def _encode(self, *, fit: bool) -> dict[str, object]:
        if self.program is not None:
            out: dict[str, object] = {
                "type": "glyph",
                "effect": self.program,
                "parameters": list(self.parameters),
            }
            if not fit and self.start is not None:
                out["start"] = self.start
            if not fit and self.duration is not None:
                out["duration"] = self.duration
            return out

        length = self.keyframes[-1].time if fit else 1.0
        if not math.isfinite(length) or length <= 0:
            raise ValueError("fitting a motion requires a positive last keyframe time")
        k0 = self.keyframes[0]
        base: dict[str, object] = {
            # Browser JSON drops the sign of zero coordinates.
            "position": [k0.x + 0.0, k0.y + 0.0],
            "scale": [k0.scale_x, k0.scale_y],
            "rotation": k0.rotation,
            "opacity": k0.opacity,
        }
        clips: list[dict[str, object]] = []
        for prev, nxt in zip(self.keyframes, self.keyframes[1:], strict=False):
            dur = nxt.time - prev.time
            if dur <= 0:
                continue
            clips.append(
                {
                    "at": prev.time / length,
                    "duration": dur / length,
                    "curve": encode_curve(prev.easing),
                    "hold": True,
                    "motion": {
                        "type": "tween",
                        "target": {
                            "position": [nxt.x + 0.0, nxt.y + 0.0],
                            "scale": [nxt.scale_x, nxt.scale_y],
                            "rotation": nxt.rotation,
                            "opacity": nxt.opacity,
                        },
                    },
                }
            )
        return {
            "type": "layers",
            "layers": [{"base": base, "timeline": {"clips": clips}}],
        }


@dataclass(frozen=True, slots=True)
class ShaderMotion:
    """Custom WGSL offset motion compiled natively by Naga inside libkara_core.

    The WGSL function must have signature:
    `fn <entry>(p: f32, ...arity f32 args) -> vec2<f32>`
    returning a parent-space offset in script pixels for normalized progress `p` in [0, 1].
    """

    name: str
    wgsl: str
    entry: str = "offset"
    arity: int = 0

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust MotionProgram::Wgsl wire format."""
        return {
            "wgsl": self.wgsl,
            "entry": self.entry,
            "arity": self.arity,
        }


TransitionKind = Literal[
    "none",
    "fade",
    "rise",
    "slide_in",
    "slide_out",
    "wave_in",
    "tracking_in",
    "stretch_in",
    "stretch_out",
    "glow_in",
    "glow_out",
    "write",
    "unwrite",
    "utopia",
    "char_fade",
    "char_drip",
    "tilt_pop",
    "spin_flip",
    "scatter_out",
    "converge_out",
    "sparkle",
    "assemble_in",
    "dissolve_out",
    "ripple",
    "note",
    "petal",
    "snow",
    "snow_solid",
]

TransitionUnit = Literal["preset", "character"]


@dataclass(frozen=True, slots=True)
class Slide:
    """Fade and translate by a body-em offset. The phase determines the direction of playback."""

    offset: Vec2 = Vec2()
    easing: EasingName = "smooth"

    def to_portable(self) -> dict[str, object]:
        return {
            "type": "slide",
            "offset": self.offset.to_list(),
            "curve": encode_curve(self.easing),
        }


@dataclass(frozen=True, slots=True)
class PhaseMotion:
    """Cycle operations over lyric units. Keyframe and shader times use 0..1 of the fitted phase."""

    cycle: tuple[Slide | Motion, ...]
    target: Literal["both", "body", "ruby"] = "both"
    stagger: float = 0.0

    def to_portable(self) -> dict[str, object]:
        if not self.cycle or not 0 <= self.stagger < 1:
            raise ValueError("a phase needs a nonempty cycle and stagger in [0, 1)")
        return {
            "cycle": [
                op.to_portable()
                if isinstance(op, Slide)
                else {"type": "motion", "motion": op.to_portable()}
                for op in self.cycle
            ],
            "target": self.target,
            "stagger": self.stagger,
        }


def four_way_in() -> PhaseMotion:
    """Move successive lyric units and their readings from left, top, bottom and right."""
    return PhaseMotion(
        tuple(
            Slide(Vec2(x, y))
            for x, y in ((-0.6, 0.0), (0.0, -0.85), (0.0, 0.85), (0.6, 0.0))
        )
    )


@dataclass(frozen=True, slots=True)
class PostSweep:
    """Trigger an exit on the last fill sweep of each horizontal body glyph.

    Count lag in visible glyphs in sweep order. Pick the reference crossing's
    enter, center or complete time, then add delay in seconds. At the end of
    the line, space missing crossings by tail_step seconds. Shared readings
    leave with the last departing glyph of their unit.
    """

    lag: int = 0
    at: Literal["enter", "center", "complete"] = "complete"
    delay: float = 0.0
    tail_step: float = 0.18

    def __post_init__(self) -> None:
        if type(self.lag) is not int or self.lag < 0:
            raise ValueError("PostSweep lag must be a nonnegative integer")
        if self.at not in ("enter", "center", "complete"):
            raise ValueError("PostSweep at must be enter, center or complete")
        for name, value in (("delay", self.delay), ("tail_step", self.tail_step)):
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"PostSweep {name} must be finite and nonnegative")

    def to_portable(self) -> dict[str, object]:
        return {"lag": self.lag, "at": self.at, "delay": self.delay, "tailStep": self.tail_step}


@dataclass(frozen=True, slots=True)
class TransitionPreset:
    """Lyric entrances and exits, with optional same-row morph duration in seconds.

    Set `exit_timing=PostSweep(lag=1)` to start each exit when the next glyph
    finishes its wipe. Then `exit_duration` is the duration per glyph in seconds.

    With the default `exit_unit="preset"`, horizontal body glyphs using `exit="utopia"`
    begin rotating and shrinking when their lyric unit finishes, even within a line.
    The same timing applies to `exit_by_line` overrides. Use `exit="fade"` to fade out
    the whole line during its exit window.

    `enter="write"` traces each glyph's contours before revealing its paint.
    `exit="unwrite"` reverses the animation, starting with the last glyph.

    Set `morph_style="stipple"` with `morph` to dissolve the outgoing body and
    ruby into particles that form the incoming line. The alpha of
    `morph_accent` controls how strongly it tints some of the particles in flight.
    Pass a closed `VectorPath` as `morph_particle_shape` to change their silhouette.
    Set `morph_matching="shape"` with `morph` to move matching glyph outlines
    to their new positions and fade unmatched glyphs.
    Set `morph_transform_mismatches=True` to morph the remaining glyphs in reading order.
    """

    enter: TransitionKind | PhaseMotion = "fade"
    exit: TransitionKind | PhaseMotion = "fade"
    enter_duration: float = 0.25
    exit_duration: float = 0.25
    stagger: float = 7.0 / 12.0
    enter_unit: TransitionUnit = "preset"
    exit_unit: TransitionUnit = "preset"
    seed: int = 0
    morph: float | None = None
    enter_by_line: Mapping[str, TransitionKind | PhaseMotion] | None = None
    exit_by_line: Mapping[str, TransitionKind | PhaseMotion] | None = None
    fit: Literal["shrink", "exit_first", "preserve"] = "shrink"
    morph_matching: Literal["order", "shape"] = "order"
    morph_transform_mismatches: bool = False
    morph_style: Literal["path", "stipple"] = "path"
    morph_accent: Color | None = None
    morph_particle_shape: kara_templater.VectorPath | None = None
    exit_timing: PostSweep | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust transitions::preset::Preset wire format."""

        if self.morph_style == "stipple" and self.morph_matching != "order":
            raise ValueError('morph_matching requires morph_style="path"')
        if self.morph_accent is not None and self.morph_style != "stipple":
            raise ValueError('morph_accent requires morph_style="stipple"')
        if self.morph_particle_shape is not None and self.morph_style != "stipple":
            raise ValueError('morph_particle_shape requires morph_style="stipple"')
        if self.morph_transform_mismatches and self.morph_matching != "shape":
            raise ValueError('morph_transform_mismatches requires morph_matching="shape"')

        def encode(phase: TransitionKind | PhaseMotion) -> object:
            return phase.to_portable() if isinstance(phase, PhaseMotion) else phase

        return {
            **(
                {"entryByLine": {k: encode(v) for k, v in self.enter_by_line.items()}}
                if self.enter_by_line
                else {}
            ),
            **(
                {"exitByLine": {k: encode(v) for k, v in self.exit_by_line.items()}}
                if self.exit_by_line
                else {}
            ),
            **({"morph": self.morph} if self.morph is not None else {}),
            **({"morphStyle": self.morph_style} if self.morph_style != "path" else {}),
            **({"morphMatching": self.morph_matching} if self.morph_matching != "order" else {}),
            **({"morphTransformMismatches": True} if self.morph_transform_mismatches else {}),
            **({"morphAccent": self.morph_accent.to_u32()} if self.morph_accent is not None else {}),
            **(
                {"morphParticleShape": self.morph_particle_shape.to_portable()}
                if self.morph_particle_shape is not None
                else {}
            ),
            "entry": encode(self.enter),
            "exit": encode(self.exit),
            "entryDuration": self.enter_duration,
            "exitDuration": self.exit_duration,
            **({"exitTiming": self.exit_timing.to_portable()} if self.exit_timing is not None else {}),
            "stagger": self.stagger,
            "entryUnit": self.enter_unit,
            "exitUnit": self.exit_unit,
            "seed": self.seed,
            "fit": self.fit,
        }


def sample_keyframes(
    fn: Callable[[float], Keyframe],
    start: float,
    end: float,
    *,
    fps: float = 60.0,
) -> Motion:
    """Sample a pure Python curve function into declarative keyframes."""
    if end <= start or fps <= 0:
        raise ValueError("sample_keyframes requires end > start and fps > 0")
    steps = max(1, int(math.ceil((end - start) * fps)))
    frames: list[Keyframe] = []
    for i in range(steps + 1):
        t = start + (end - start) * (i / steps)
        kf = fn(t)
        frames.append(
            Keyframe(
                time=t,
                x=kf.x,
                y=kf.y,
                scale_x=kf.scale_x,
                scale_y=kf.scale_y,
                rotation=kf.rotation,
                opacity=kf.opacity,
                easing="linear",
            )
        )
    return Motion(tuple(frames))


def lerp_motion(
    start: float,
    end: float,
    *,
    from_pos: tuple[float, float] = (0.0, 0.0),
    to_pos: tuple[float, float] = (0.0, 0.0),
    from_scale: tuple[float, float] = (1.0, 1.0),
    to_scale: tuple[float, float] = (1.0, 1.0),
    from_rotation: float = 0.0,
    to_rotation: float = 0.0,
    from_opacity: float = 1.0,
    to_opacity: float = 1.0,
    easing: Curve = "smooth",
) -> Motion:
    """Convenience helper for a two-keyframe interpolation."""
    return Motion(
        (
            Keyframe(
                time=start,
                x=from_pos[0],
                y=from_pos[1],
                scale_x=from_scale[0],
                scale_y=from_scale[1],
                rotation=from_rotation,
                opacity=from_opacity,
                easing=easing,
            ),
            Keyframe(
                time=end,
                x=to_pos[0],
                y=to_pos[1],
                scale_x=to_scale[0],
                scale_y=to_scale[1],
                rotation=to_rotation,
                opacity=to_opacity,
                easing="linear",
            ),
        )
    )


def fade_in_out(
    start: float,
    end: float,
    *,
    fade_in: float = 0.25,
    fade_out: float = 0.25,
    easing: Curve = "smooth",
) -> Motion:
    """Convenience opacity fade-in / hold / fade-out motion."""
    keys: list[Keyframe] = []
    t_in = min(start + fade_in, end)
    t_out = max(end - fade_out, t_in)
    if fade_in > 0:
        keys.append(Keyframe(time=start, opacity=0.0, easing=easing))
        keys.append(Keyframe(time=t_in, opacity=1.0, easing="linear"))
    else:
        keys.append(Keyframe(time=start, opacity=1.0, easing="linear"))
    if fade_out > 0:
        if t_out > keys[-1].time:
            keys.append(Keyframe(time=t_out, opacity=1.0, easing=easing))
        keys.append(Keyframe(time=end, opacity=0.0, easing="linear"))
    elif end > keys[-1].time:
        keys.append(Keyframe(time=end, opacity=1.0, easing="linear"))
    return Motion(tuple(keys))


def keyframes_from_points(points: Sequence[tuple[float, float, float]]) -> Motion:
    """Build a positional motion from `(time, x, y)` tuples."""
    return Motion(tuple(Keyframe(time=t, x=x, y=y) for t, x, y in points))
