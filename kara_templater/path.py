"""Declarative vector contours and path primitives for custom Scene draws."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from struct import unpack_from

from . import _core
from .fonts import FontSource
from .types import Vec2

_ZERO = Vec2()
Segment = tuple[float, float] | tuple[float, float, float, float, float, float]


@dataclass(frozen=True, slots=True)
class Contour:
    """Single closed or open vector contour composed of lines and cubic Beziers."""

    start: Vec2
    segments: tuple[Segment, ...]
    closed: bool = True

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        return {
            "start": self.start.to_list(),
            "segments": [list(seg) for seg in self.segments],
            "closed": self.closed,
        }


@dataclass(frozen=True, slots=True)
class VectorPath:
    """Immutable collection of vector contours."""

    contours: tuple[Contour, ...]

    @classmethod
    def from_text(cls, text: str, font: FontSource | str, *, size: float) -> VectorPath:
        """Shape text with one font face into filled contours centered on its layout box."""
        if not text or not math.isfinite(size) or size <= 0:
            raise ValueError("text must be nonempty and size must be positive and finite")
        if isinstance(font, str):
            data, index, _ = _core.system_face_bytes(font, codepoint=ord(text[0]))
        else:
            data, index = font.data, font.index
        face = _core.FontFace(data, index)
        try:
            packet = _core.text_outline(face, text, size)
        finally:
            face.close()
        contours = []
        offset = 0
        while offset < len(packet):
            closed, count, x, y = unpack_from("<IIdd", packet, offset)
            offset += 24
            segments: list[Segment] = []
            for _ in range(count):
                order = packet[offset]
                segments.append(unpack_from("<2d" if order == 1 else "<6d", packet, offset + 1))
                offset += 1 + 16 * order
            contours.append(Contour(Vec2(x, y), tuple(segments), bool(closed)))
        return cls(tuple(contours))

    @classmethod
    def polygon(
        cls, points: Sequence[tuple[float, float] | Vec2], *, closed: bool = True
    ) -> VectorPath:
        """Create a polygonal path from 2D vertices."""
        pts = [p if isinstance(p, Vec2) else Vec2(p[0], p[1]) for p in points]
        if len(pts) < 2:
            raise ValueError("polygon requires at least 2 points")
        segs: tuple[Segment, ...] = tuple((p.x, p.y) for p in pts[1:])
        return cls((Contour(start=pts[0], segments=segs, closed=closed),))

    @classmethod
    def rectangle(cls, width: float, height: float, *, centered: bool = True) -> VectorPath:
        """Create an axis-aligned rectangle contour."""
        x0 = -width * 0.5 if centered else 0.0
        y0 = -height * 0.5 if centered else 0.0
        x1 = x0 + width
        y1 = y0 + height
        return cls.polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], closed=True)

    @classmethod
    def circle(cls, radius: float, *, center: Vec2 = _ZERO) -> VectorPath:
        """Create a 4-cubic Bezier circle approximation."""
        if radius <= 0:
            raise ValueError("circle radius must be positive")
        k = radius * 0.5522847498307936
        cx, cy = center.x, center.y
        segs: tuple[Segment, ...] = (
            (cx + radius, cy + k, cx + k, cy + radius, cx, cy + radius),
            (cx - k, cy + radius, cx - radius, cy + k, cx - radius, cy),
            (cx - radius, cy - k, cx - k, cy - radius, cx, cy - radius),
            (cx + k, cy - radius, cx + radius, cy - k, cx + radius, cy),
        )
        return cls((Contour(start=Vec2(cx + radius, cy), segments=segs, closed=True),))

    @classmethod
    def star(cls, points: int, outer_radius: float, inner_radius: float) -> VectorPath:
        """Create a centered regular star polygon."""
        if points < 2:
            raise ValueError("star requires at least 2 points")
        verts: list[tuple[float, float]] = []
        for i in range(points * 2):
            angle = -math.pi * 0.5 + math.pi * i / points
            r = outer_radius if i % 2 == 0 else inner_radius
            verts.append((math.cos(angle) * r, math.sin(angle) * r))
        return cls.polygon(verts, closed=True)

    def translate(self, dx: float, dy: float) -> VectorPath:
        """Return a translated copy of this path."""
        shifted: list[Contour] = []
        for c in self.contours:
            segs: list[Segment] = []
            for seg in c.segments:
                if len(seg) == 2:
                    segs.append((seg[0] + dx, seg[1] + dy))
                else:
                    segs.append(
                        (
                            seg[0] + dx,
                            seg[1] + dy,
                            seg[2] + dx,
                            seg[3] + dy,
                            seg[4] + dx,
                            seg[5] + dy,
                        )
                    )
            shifted.append(
                Contour(
                    start=Vec2(c.start.x + dx, c.start.y + dy),
                    segments=tuple(segs),
                    closed=c.closed,
                )
            )
        return VectorPath(tuple(shifted))

    def to_portable(self) -> list[dict[str, object]]:
        """Serialize to the native Rust portable_scene wire format."""
        return [c.to_portable() for c in self.contours]
