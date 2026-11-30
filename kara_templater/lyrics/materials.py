"""GPU material functions specific to prepared karaoke timing."""

from dataclasses import dataclass
from pathlib import Path

from ..composition import Color
from ..geometry import Vec2
from ..paint_fields import (
    MaterialClip,
    MaterialEffect,
    PaintInput,
    PaintValue,
    _PaintTrack,
)


@dataclass(frozen=True)
class _GlowMix(MaterialEffect):
    front: _PaintTrack
    axis: Vec2
    origin: float
    sigma: float
    before: Color
    after: Color
    alphas: Vec2

    # Gaussian step response for the color transition. Coverage is supplied
    # by the already blurred silhouette. Color is mixed in premultiplied form.
    wgsl = Path(__file__).with_name("glow_mix.wgsl").read_text(encoding="utf-8")

    def _arguments(self) -> tuple[PaintValue | _PaintTrack, ...]:
        return self.front, self.axis, self.origin, self.sigma, self.before, self.after, self.alphas


def _solid_glow(effects: tuple[MaterialClip, ...]) -> bool:
    return any(isinstance(clip.effect, _GlowMix) for clip in effects)


class _SweepBlend(MaterialEffect):
    """Mix two sampled materials at the projected edge of a sweep."""

    wgsl = Path(__file__).with_name("sweep_blend.wgsl").read_text(encoding="utf-8")


@dataclass(frozen=True)
class _WipeTint(MaterialEffect):
    front: _PaintTrack
    axis: Vec2
    waiting: Color
    feather: float

    wgsl = Path(__file__).with_name("wipe_tint.wgsl").read_text(encoding="utf-8")

    def _arguments(self) -> tuple[PaintValue | _PaintTrack, ...]:
        return self.front, self.axis, self.waiting, self.feather


@dataclass(frozen=True)
class _ScanlineTint(MaterialEffect):
    front: _PaintTrack
    inverse_scale: _PaintTrack
    axis: Vec2
    origin: float
    color: Color | PaintInput
    width: float | PaintInput
    softness: float | PaintInput
    rows: Vec2
    strength: float | PaintInput
    overlay: float

    wgsl = Path(__file__).with_name("scanline.wgsl").read_text(encoding="utf-8")

    def _arguments(self) -> tuple[PaintValue | PaintInput | _PaintTrack, ...]:
        return (
            self.front, self.inverse_scale, self.axis, self.origin, self.color,
            self.width, self.softness, self.rows, self.strength, self.overlay,
        )
