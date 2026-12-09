"""Typed note-triggered particle settings."""

from dataclasses import dataclass
from typing import Literal

from .types import Color

ParticleKind = Literal["none", "ripple", "twinkle", "twinkle_classic", "note", "petal", "snow", "snow_solid"]


@dataclass(frozen=True, slots=True)
class ParticlePreset:
    """Emit a particle effect on note attacks with optional lifetime reservation."""

    kind: ParticleKind = "none"
    size: float = 0.4
    rate: float | None = None
    seed: int | None = None
    max_particles: int = 512
    colors: tuple[Color, ...] | None = None
    reserve_lifetime: bool = False

    def to_portable(self) -> dict[str, object]:
        """Serialize the effect and its occupancy request for the scene compiler."""
        out: dict[str, object] = {
            "kind": self.kind,
            "size": self.size,
            "maxParticles": self.max_particles,
            "reserveLifetime": self.reserve_lifetime,
        }
        if self.rate is not None:
            out["rate"] = self.rate
        if self.seed is not None:
            out["seed"] = self.seed
        if self.colors is not None:
            out["colors"] = [color.to_u32() for color in self.colors]
        return out
