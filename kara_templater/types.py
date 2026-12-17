"""Core value types, colors, expressions, and easing curves for kara-templater."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Self

CuePlacement = Literal["inline", "independent"]
CueIcon = Literal[
    "circle", "star", "sparkle", "diamond", "heart", "petal",
    "crescent", "leaf", "bolt", "note8", "note16", "notepair",
]


DEFAULT_LYRIC_SIZE = 72.0

EasingName = Literal[
    "linear",
    "smooth",
    "smoother",
    "ease_in",
    "ease_out",
    "ease_in_out",
    "jump",
]

_EASING_TO_PORTABLE: dict[str, str] = {
    "linear": "linear",
    "smooth": "smooth",
    "smoother": "smoother",
    "ease_in": "easeIn",
    "ease_out": "easeOut",
    "ease_in_out": "easeInOut",
    "jump": "jump",
}


def _finite(value: float, name: str) -> float:
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite")
    return v


@dataclass(frozen=True, slots=True)
class Color:
    """sRGB color with alpha in 0..255."""

    r: int
    g: int
    b: int
    a: int = 255

    def __post_init__(self) -> None:
        for ch, val in (("r", self.r), ("g", self.g), ("b", self.b), ("a", self.a)):
            if type(val) is not int or not 0 <= val <= 255:
                raise ValueError(f"color channel {ch} must be an int in 0..255")

    @classmethod
    def rgb(cls, r: int, g: int, b: int, a: int = 255) -> Self:
        """Construct a color from 0..255 RGB(A) channels."""
        return cls(r, g, b, a)

    @classmethod
    def hex(cls, value: str) -> Self:
        """Parse `#RGB`, `#RRGGBB`, or `#RRGGBBAA` (with or without leading `#`)."""
        raw = value.strip().lstrip("#")
        if len(raw) == 3:
            raw = "".join(c * 2 for c in raw)
        if len(raw) == 6:
            return cls(int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16), 255)
        if len(raw) == 8:
            return cls(
                int(raw[0:2], 16),
                int(raw[2:4], 16),
                int(raw[4:6], 16),
                int(raw[6:8], 16),
            )
        raise ValueError(f"invalid hex color: {value!r}")

    def with_alpha(self, alpha: int) -> Color:
        """Return a copy with a new 0..255 alpha value."""
        return Color(self.r, self.g, self.b, alpha)

    def lerp(self, other: Color, fraction: float) -> Color:
        """Interpolate sRGB and alpha channels with a fraction clamped to 0..1."""
        fraction = max(0.0, min(1.0, _finite(fraction, "color interpolation fraction")))
        return Color(
            round(self.r + (other.r - self.r) * fraction),
            round(self.g + (other.g - self.g) * fraction),
            round(self.b + (other.b - self.b) * fraction),
            round(self.a + (other.a - self.a) * fraction),
        )

    def lighten(self, fraction: float) -> Color:
        """Interpolate toward white without changing alpha."""
        return self.lerp(Color(255, 255, 255, self.a), fraction)

    def scale_rgb(self, factor: float) -> Color:
        """Multiply the sRGB channels, clamping them to 0..255 and preserving alpha."""
        factor = _finite(factor, "RGB scale")
        return Color(
            round(max(0.0, min(255.0, self.r * factor))),
            round(max(0.0, min(255.0, self.g * factor))),
            round(max(0.0, min(255.0, self.b * factor))),
            self.a,
        )

    def to_u32(self) -> int:
        """Pack as 0xRRGGBBTT where TT is ASS transparency (0 = opaque, 255 = transparent)."""
        transparency = 255 - self.a
        return (self.r << 24) | (self.g << 16) | (self.b << 8) | transparency

    def to_rgb_f32(self) -> list[float]:
        """Return normalized [r, g, b] channels in 0..1."""
        return [self.r / 255.0, self.g / 255.0, self.b / 255.0]

    def to_hex(self) -> str:
        """Format as `#rrggbb` (or `#rrggbbaa` when translucent)."""
        if self.a == 255:
            return f"#{self.r:02x}{self.g:02x}{self.b:02x}"
        return f"#{self.r:02x}{self.g:02x}{self.b:02x}{self.a:02x}"


@dataclass(frozen=True, slots=True)
class Vec2:
    """Two-dimensional vector or script-pixel point."""

    x: float = 0.0
    y: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "x", _finite(self.x, "x"))
        object.__setattr__(self, "y", _finite(self.y, "y"))

    def __add__(self, other: Vec2) -> Vec2:
        return Vec2(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Vec2) -> Vec2:
        return Vec2(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar: float) -> Vec2:
        s = _finite(scalar, "scalar")
        return Vec2(self.x * s, self.y * s)

    def to_list(self) -> list[float]:
        """Return coordinates as a JSON-friendly list of floats."""
        return [self.x, self.y]


@dataclass(frozen=True, slots=True)
class Rect:
    """Axis-aligned rectangle in script pixels."""

    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "x", _finite(self.x, "x"))
        object.__setattr__(self, "y", _finite(self.y, "y"))
        w = _finite(self.width, "width")
        h = _finite(self.height, "height")
        if w < 0 or h < 0:
            raise ValueError("rectangle dimensions must be nonnegative")
        object.__setattr__(self, "width", w)
        object.__setattr__(self, "height", h)

    @property
    def left(self) -> float:
        """Left edge x coordinate in script pixels."""
        return self.x

    @property
    def top(self) -> float:
        """Top edge y coordinate in script pixels."""
        return self.y

    @property
    def right(self) -> float:
        """Right edge x coordinate in script pixels."""
        return self.x + self.width

    @property
    def bottom(self) -> float:
        """Bottom edge y coordinate in script pixels."""
        return self.y + self.height

    @property
    def center(self) -> Vec2:
        """Center point in script pixels."""
        return Vec2(self.x + self.width * 0.5, self.y + self.height * 0.5)

    def to_list(self) -> list[float]:
        """Return coordinates as a JSON-friendly list of floats."""
        return [self.x, self.y, self.width, self.height]


@dataclass(frozen=True, slots=True)
class FontSpec:
    """Desktop font family selector resolved by the built-in Rust fontdb registry."""

    family: str
    bold: bool | None = None
    italic: bool | None = None

    def to_portable(self) -> str | dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        if self.bold is None and self.italic is None:
            return self.family
        out: dict[str, object] = {"family": self.family}
        if self.bold is not None:
            out["bold"] = self.bold
        if self.italic is not None:
            out["italic"] = self.italic
        return out


@dataclass(frozen=True, slots=True)
class LengthExpr:
    """Portable length expression in script pixels or em units."""

    value: float
    unit: Literal["px", "em"] = "px"

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _finite(self.value, "length"))

    def to_portable(self) -> float | dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        if self.unit == "px":
            return self.value
        return {"field": "Glyph.font_size", "steps": [["multiply", self.value]]}


def px(value: float) -> LengthExpr:
    """Express a length in script pixels."""
    return LengthExpr(value, "px")


def em(value: float) -> LengthExpr:
    """Express a length relative to the active font size."""
    return LengthExpr(value, "em")


Curve = EasingName | Sequence[tuple[float, float]]


def encode_curve(curve: Curve) -> str | list[list[float]]:
    """Serialize a named easing or normalized knot curve to the Rust wire format."""
    if isinstance(curve, str):
        if curve not in _EASING_TO_PORTABLE:
            raise ValueError(f"unknown easing curve: {curve!r}")
        return _EASING_TO_PORTABLE[curve]
    knots = [[_finite(x, "curve x"), _finite(y, "curve y")] for x, y in curve]
    if len(knots) < 2 or knots[0] != [0.0, 0.0] or knots[-1] != [1.0, 1.0]:
        raise ValueError("custom curve knots must start at (0, 0) and end at (1, 1)")
    return knots
