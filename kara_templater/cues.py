"""Typed presets for karaoke count-ins."""

from dataclasses import dataclass
from typing import Literal

from .types import Color, CueIcon, CuePlacement, Rect, Vec2


@dataclass(frozen=True, slots=True)
class CuePath:
    """A unit-scale count-in symbol registered with Scene.register_path."""

    name: str


@dataclass(frozen=True, slots=True, kw_only=True)
class CountInClock:
    """Resolve step times for independently placed custom count-in artwork."""

    steps: int = 3
    step_duration_hint: float = 1.0
    end_offset: float = 0.0

    def _timing(self, kind: str) -> dict[str, object]:
        return {
            "type": kind,
            "steps": self.steps,
            "stepDurationHint": self.step_duration_hint,
            **({"endOffset": self.end_offset} if self.end_offset else {}),
        }

    def to_portable(self) -> dict[str, object]:
        """Serialize a count-in that only supplies timing."""
        return self._timing("clock")


@dataclass(frozen=True, slots=True, kw_only=True)
class _Cue(CountInClock):
    gap: float | None = None
    position: Vec2 | None = None
    line_edge: Literal["above", "below"] | None = None
    keep_space: bool = True
    before: Color | None = None
    after: Color | None = None
    outline_color: Color | None = None

    def _portable(self, kind: str, **options: object) -> dict[str, object]:
        out = self._timing(kind)
        out.update((key, value) for key, value in options.items() if value is not None)
        if self.gap is not None:
            out["gap"] = self.gap
        if self.position is not None:
            out["position"] = self.position.to_list()
        if self.line_edge is not None:
            out["lineEdge"] = self.line_edge
        if not self.keep_space:
            out["keepSpace"] = False
        for field, color in (("before", self.before), ("after", self.after), ("outlineColor", self.outline_color)):
            if color is not None:
                out[field] = color.to_u32()
        return out


@dataclass(frozen=True, slots=True, kw_only=True)
class _IconCue(_Cue):
    shape: CueIcon | CuePath = "circle"
    size: float | None = None
    size_ratio: float = 1.0
    spacing: float | None = None

    def _icon(self, kind: str, **options: object) -> dict[str, object]:
        if isinstance(self.shape, CuePath):
            return self._portable(kind, shape="custom", path=self.shape.name, size=self.size,
                                  sizeRatio=self.size_ratio, spacing=self.spacing, **options)
        return self._portable(kind, shape=self.shape, size=self.size, sizeRatio=self.size_ratio,
                              spacing=self.spacing, **options)


@dataclass(frozen=True, slots=True, kw_only=True)
class SignalCue(_IconCue):
    """Extinguish one lamp at each countdown step."""

    direction: Literal["left_to_right", "right_to_left"] = "left_to_right"
    border: float | None = None
    role_size: float | None = None
    transition: float = 0.67
    edge_brightness: float = 0.6
    slide: Vec2 | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize the preset for desktop or browser compilation."""
        return self._icon("signal", direction=self.direction, border=self.border, roleSize=self.role_size,
                          transition=self.transition, edgeBrightness=self.edge_brightness,
                          slide=self.slide.to_list() if self.slide is not None else None)


@dataclass(frozen=True, slots=True, kw_only=True)
class WipeCue(_IconCue):
    """Fill a row of count-in icons over successive steps."""

    direction: Literal["left_to_right", "right_to_left", "top_to_bottom", "bottom_to_top"] = "left_to_right"
    progress: Literal["continuous", "stepped"] = "continuous"
    count: int | None = None
    borders: Vec2 | None = None
    ink: Rect | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize the preset for desktop or browser compilation."""
        return self._icon("wipe", direction=self.direction, progress=self.progress, count=self.count,
                          borders=self.borders.to_list() if self.borders is not None else None,
                          ink=self.ink.to_list() if self.ink is not None else None)


@dataclass(frozen=True, slots=True, kw_only=True)
class StepWipeCue(_Cue):
    """Wipe one vector symbol per step, retaining completed symbols until the countdown ends."""

    shape: CuePath
    size: float
    advance: float
    reserve: Vec2
    offset: Vec2 = Vec2()
    feather: float = 0.0

    def to_portable(self) -> dict[str, object]:
        """Serialize the slot, symbol and brush geometry for the step wipes."""
        return self._portable("stepWipe", path=self.shape.name, size=self.size, advance=self.advance,
                              reserve=self.reserve.to_list(), offset=self.offset.to_list(), feather=self.feather)


@dataclass(frozen=True, slots=True, kw_only=True)
class TextCue(_Cue):
    """Show one text label per step, counting down from the step count by default."""

    labels: tuple[str, ...] | None = None
    font_size: float | None = None
    fonts: tuple[int, ...] | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize the preset for desktop or browser compilation."""
        return self._portable("text", fontSize=self.font_size,
                              labels=list(self.labels) if self.labels is not None else None,
                              fonts=list(self.fonts) if self.fonts is not None else None)


@dataclass(frozen=True, slots=True, kw_only=True)
class BarsCue(_Cue):
    """Remove one bar at each step from a descending row of bars."""

    width: float | None = None
    height: float | None = None
    border: float | None = None
    right_to_left: bool = False

    def to_portable(self) -> dict[str, object]:
        """Serialize the preset for desktop or browser compilation."""
        return self._portable("bars", width=self.width, height=self.height, border=self.border,
                              rightToLeft=self.right_to_left)


@dataclass(frozen=True, slots=True, kw_only=True)
class VolumeCue(_Cue):
    """Pulse a row of columns as they fill with the sung color."""

    height: float | None = None
    border: float | None = None
    size_ratio: float = 1.0
    column_width_ratio: float = 0.25
    ratio: float = 3.0
    spacing: float = 0.0
    align: Literal["top", "center", "bottom"] = "center"
    count: int = 4
    transition: float = 0.67

    def to_portable(self) -> dict[str, object]:
        """Serialize the preset for desktop or browser compilation."""
        return self._portable("volume", height=self.height, border=self.border, sizeRatio=self.size_ratio,
                              columnWidthRatio=self.column_width_ratio, ratio=self.ratio, spacing=self.spacing,
                              align=self.align, count=self.count, transition=self.transition)


CuePreset = CountInClock | SignalCue | WipeCue | StepWipeCue | TextCue | BarsCue | VolumeCue


@dataclass(frozen=True, slots=True)
class LyricCue:
    """Bind a named count-in preset to a line through `Track.line_cues`."""

    id: str
    preset: str
    offset: int = 0
    placement: CuePlacement = "independent"

    def to_portable(self) -> dict[str, object]:
        """Serialize the track's count-in assignment."""
        return {
            "id": self.id,
            "preset": self.preset,
            "offset": self.offset,
            "placement": self.placement,
        }


@dataclass(frozen=True, slots=True)
class ChapterCue:
    """Place a count-in before each chapter's first line or its line count-in."""

    preset: CuePreset
    placement: CuePlacement | None = None
    chapters: tuple[str, ...] | None = None
    start_with_cue: bool = False

    def to_portable(self) -> dict[str, object]:
        """Serialize the chapter's preset, placement, and entrance policy."""
        preset = self.preset.to_portable()
        placement = self.placement or ("inline" if isinstance(self.preset, _Cue) else "independent")
        out: dict[str, object] = {"preset": preset, "placement": placement}
        if self.chapters is not None:
            out["chapters"] = list(self.chapters)
        if self.start_with_cue:
            out["startWithCue"] = True
        return out
