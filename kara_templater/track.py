"""Declarative karaoke lyric Track and effect presets for single-path Rust compilation."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, replace
from typing import Literal

import kara_templater

from .ass import Document, LyricSource, SourceFilter
from .cues import LyricCue
from .motion import Motion, TransitionPreset
from .paint import Brush, Glow, Gradient, MaterialClip, SecondaryOutline, VariableBlur
from .particles import ParticlePreset
from .path import VectorPath
from .types import DEFAULT_LYRIC_SIZE, Color, FontSpec, LengthExpr, Rect, Vec2

Alignment = Literal["left", "center", "right"]
Anchor = Literal["top", "center", "bottom"]


@dataclass(frozen=True, slots=True)
class Scanline:
    """Luminous band on a WipeHighlight or ContourHighlight.

    Width and softness can use script pixels or relative lengths. The band's
    width follows the sweep direction or the local contour. Reading-only
    scanlines use the body on units without a complete reading.
    """

    color: Color = Color(255, 255, 255)
    width: float | LengthExpr | None = None
    softness: float | LengthExpr | None = None
    strength: float = 1.0
    reading_only: bool = False

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene scanline wire format."""
        out: dict[str, object] = {
            "color": self.color.to_u32(),
            "strength": self.strength,
            "readingOnly": self.reading_only,
        }
        if self.width is not None:
            out["width"] = (
                self.width.to_portable() if isinstance(self.width, LengthExpr) else self.width
            )
        if self.softness is not None:
            out["softness"] = (
                self.softness.to_portable()
                if isinstance(self.softness, LengthExpr)
                else self.softness
            )
        return out


@dataclass(frozen=True, slots=True)
class StippleWake:
    """Particles emitted where the moving wipe front crosses each glyph."""

    colors: tuple[Color, ...] = ()
    density: float = 1.0
    spread: float = 1.0
    lifetime: float = 0.55
    size: float = 1.0
    seed: int = 0
    include_ruby: bool = True
    particle_shape: VectorPath | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.density) or self.density <= 0:
            raise ValueError("StippleWake density must be positive and finite")
        if not math.isfinite(self.spread) or self.spread <= 0:
            raise ValueError("StippleWake spread must be positive and finite")
        if not math.isfinite(self.lifetime) or self.lifetime <= 0:
            raise ValueError("StippleWake lifetime must be positive and finite")
        if not math.isfinite(self.size) or self.size <= 0:
            raise ValueError("StippleWake size must be positive and finite")

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene stipple wake wire format."""
        out: dict[str, object] = {
            "density": self.density,
            "spread": self.spread,
            "lifetime": self.lifetime,
            "size": self.size,
            "seed": self.seed,
            "includeRuby": self.include_ruby,
        }
        if self.colors:
            out["colors"] = [color.to_u32() for color in self.colors]
        if self.particle_shape is not None:
            out["particleShape"] = self.particle_shape.to_portable()
        return out


@dataclass(frozen=True, slots=True)
class StippleDissolve:
    """Peel swept glyphs into drifting particles after a delay in scene seconds."""

    delay: float = 0.22
    feather: float = 0.14
    colors: tuple[Color, ...] = ()
    density: float = 1.0
    drift: Vec2 = Vec2(52.0, -76.0)
    spread: float = 1.0
    lifetime: float = 1.1
    size: float = 1.0
    seed: int = 0
    include_ruby: bool = True
    particle_shape: VectorPath | None = None

    def __post_init__(self) -> None:
        for field, value in (("delay", self.delay), ("spread", self.spread)):
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"StippleDissolve {field} must be finite and non-negative")
        for field, value in (
            ("feather", self.feather), ("density", self.density),
            ("lifetime", self.lifetime), ("size", self.size),
        ):
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"StippleDissolve {field} must be finite and positive")

    def at(self, start: float, *, duration: float | None = None) -> kara_templater.Animation:
        """Peel the whole glyph at start, using duration or feather. Only a wipe uses delay."""
        return kara_templater.Animation(start, dissolve=self, duration=duration)

    def during(self, interval: kara_templater.Interval) -> kara_templater.Animation:
        """Peel the whole glyph over an interval. Particles keep their own lifetime."""
        return self.at(interval.start, duration=interval.duration)

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene stipple dissolve wire format."""
        out: dict[str, object] = {
            "delay": self.delay,
            "feather": self.feather,
            "density": self.density,
            "drift": [self.drift.x, self.drift.y],
            "spread": self.spread,
            "lifetime": self.lifetime,
            "size": self.size,
            "seed": self.seed,
            "includeRuby": self.include_ruby,
        }
        if self.colors:
            out["colors"] = [color.to_u32() for color in self.colors]
        if self.particle_shape is not None:
            out["particleShape"] = self.particle_shape.to_portable()
        return out


@dataclass(frozen=True, slots=True)
class SwitchHighlight:
    """Instant color-switch karaoke highlight on syllable onset."""

    color: Color
    ruby_color: Color | None = None
    outline_color: Color | None = None
    ruby_outline_color: Color | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        out: dict[str, object] = {
            "type": "switch",
            "color": self.color.to_u32(),
        }
        if self.ruby_color is not None:
            out["rubyColor"] = self.ruby_color.to_u32()
        if self.outline_color is not None:
            out["outlineColor"] = self.outline_color.to_u32()
        if self.ruby_outline_color is not None:
            out["rubyOutlineColor"] = self.ruby_outline_color.to_u32()
        return out


@dataclass(frozen=True, slots=True)
class ScalePulse:
    """Scale a lyric glyph around its center within its sung interval."""

    peak: float = 1.1
    peak_at: float = 0.5

    def to_portable(self) -> dict[str, object]:
        """Serialize the peak scale and its fractional position within the note."""
        return {"peak": self.peak, "peakAt": self.peak_at}


@dataclass(frozen=True, slots=True)
class WipeHighlight:
    """Continuous karaoke wipe highlight with optional feather, tilt, scanline, and pulse."""

    color: Color
    ruby_color: Color | None = None
    outline_color: Color | None = None
    ruby_outline_color: Color | None = None
    feather: float | LengthExpr = 0.0
    ruby_feather: float | LengthExpr | None = None
    angle: float | None = None
    reverse: bool | None = None
    pacing: Literal["continuous", "notes", "readings"] = "continuous"
    edge_duration: float = 0.02
    pulse: Literal["utopia", "zoom"] | ScalePulse | None = None
    curve_level: int = 1
    scanline: Scanline | None = None
    front_color: Color | None = None
    wake: StippleWake | None = None
    dissolve: StippleDissolve | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wipe wire format."""
        out: dict[str, object] = {
            "type": "wipe",
            "color": self.color.to_u32(),
            "pacing": self.pacing,
            "edgeDuration": self.edge_duration,
            "curveLevel": self.curve_level,
        }
        if self.ruby_color is not None:
            out["rubyColor"] = self.ruby_color.to_u32()
        if self.outline_color is not None:
            out["outlineColor"] = self.outline_color.to_u32()
        if self.ruby_outline_color is not None:
            out["rubyOutlineColor"] = self.ruby_outline_color.to_u32()
        if isinstance(self.feather, LengthExpr):
            out["feather"] = self.feather.to_portable()
        elif self.feather != 0.0:
            out["feather"] = self.feather
        if self.ruby_feather is not None:
            out["rubyFeather"] = (
                self.ruby_feather.to_portable()
                if isinstance(self.ruby_feather, LengthExpr)
                else self.ruby_feather
            )
        if self.angle is not None:
            out["angle"] = self.angle
        if self.reverse is not None:
            out["reverse"] = self.reverse
        if self.pulse is not None:
            out["pulse"] = self.pulse.to_portable() if isinstance(self.pulse, ScalePulse) else self.pulse
        if self.scanline is not None:
            out["scanline"] = self.scanline.to_portable()
        if self.front_color is not None:
            out["frontColor"] = self.front_color.to_u32()
        if self.wake is not None:
            out["wake"] = self.wake.to_portable()
        if self.dissolve is not None:
            out["dissolve"] = self.dissolve.to_portable()
        return out


@dataclass(frozen=True, slots=True)
class ContourHighlight:
    """Color body and ruby glyphs progressively along their outlines.

    The fill takes its timing from the nearest contour point. Sung color remains
    visible after the sweep. Add a Scanline to light the moving front. Ruby uses
    its own timing for the fill and the band.
    """

    color: Color
    scanline: Scanline | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust contour highlight wire format."""
        out: dict[str, object] = {"type": "contour", "color": self.color.to_u32()}
        if self.scanline is not None:
            out["scanline"] = self.scanline.to_portable()
        return out


Highlight = SwitchHighlight | WipeHighlight | ContourHighlight


@dataclass(frozen=True, slots=True)
class LyricSpan:
    """Select shaped text on a track, chapter, or line. Phrase occurrences start at one."""

    line: str | None = None
    phrase: str | None = None
    occurrence: int | Literal["all"] | None = None
    bounds: tuple[int, int] | None = None
    reading: str | None = None
    reading_occurrence: int | Literal["all"] | None = None
    chapter: str | None = None
    boundary: Literal["strict", "expand"] = "strict"

    def slice(self, start: int, end: int) -> LyricSpan:
        """Select a half-open Unicode range relative to this body phrase or line."""
        if self.bounds is not None:
            raise ValueError("a lyric span already has a slice")
        return replace(self, bounds=(start, end))

    def with_reading(
        self, phrase: str, *, occurrence: int | Literal["all"] | None = None
    ) -> LyricSpan:
        """Restrict the reading selection to a phrase within the selected units."""
        return replace(self, reading=phrase, reading_occurrence=occurrence)

    def to_portable(self) -> dict[str, object]:
        optional = {
            "line": self.line,
            "chapter": self.chapter,
            "phrase": self.phrase,
            "occurrence": self.occurrence,
            "bounds": self.bounds,
            "reading": self.reading,
            "readingOccurrence": self.reading_occurrence,
        }
        return {
            "boundary": self.boundary,
            **{key: value for key, value in optional.items() if value is not None},
        }

    @classmethod
    def text(
        cls,
        line: str,
        phrase: str,
        *,
        occurrence: int | Literal["all"] | None = None,
        boundary: Literal["strict", "expand"] = "strict",
    ) -> LyricSpan:
        """Select a unique phrase, a numbered occurrence or all non-overlapping matches."""
        return cls(line, phrase, occurrence, boundary=boundary)


@dataclass(frozen=True, slots=True)
class LyricWipe:
    """Sweep a selected phrase with its own scene time and paint channel."""

    span: LyricSpan
    start: float
    end: float
    color: Color
    target: Literal["fill", "outline"] = "fill"

    def to_portable(self) -> dict[str, object]:
        """Serialize an independent lyric sweep."""
        return {
            "span": self.span.to_portable(),
            "time": [self.start, self.end],
            "color": self.color.to_u32(),
            "target": self.target,
        }


@dataclass(frozen=True, slots=True)
class FragmentClip:
    """Keep the half-open interval of a glyph's local projection onto a normal."""

    normal: Vec2
    minimum: float | None = None
    maximum: float | None = None
    origin: Vec2 = Vec2(0.0, 0.0)

    def to_portable(self) -> dict[str, object]:
        """Encode the local dot-product clip for a lyric fragment."""
        out: dict[str, object] = {
            "normal": [self.normal.x, self.normal.y],
            "origin": [self.origin.x, self.origin.y],
        }
        if self.minimum is not None:
            out["minimum"] = self.minimum
        if self.maximum is not None:
            out["maximum"] = self.maximum
        return out


@dataclass(frozen=True, slots=True)
class LyricFragment:
    """Move a piece of the selected ink with a geometric clip or all-plane shader mask."""

    mask: MaterialClip | None
    motion: Motion
    clip: FragmentClip | None = None

    def to_portable(self) -> dict[str, object]:
        """Encode the clipping and motion relative to the selected singing onset."""
        out: dict[str, object] = {"motion": self.motion.to_portable()}
        if self.mask is not None:
            out["mask"] = self.mask.to_portable()
        if self.clip is not None:
            out["clip"] = self.clip.to_portable()
        return out


@dataclass(frozen=True, slots=True)
class LyricEffect:
    """Apply paint, motion or fragments to selected cells. Times are seconds from the chosen clock."""

    span: LyricSpan
    material: MaterialClip | None = None
    motion: Motion | None = None
    clock: Literal["syllable", "span", "release", "display"] = "syllable"
    target: Literal["both", "body", "ruby"] = "both"
    fragments: tuple[LyricFragment, ...] = ()
    sung_fill: Color | None = None
    sung_outline: Color | None = None
    relative_to: LyricSpan | None = None
    clock_offset: float = 0.0
    binding: str | None = None
    mode: Literal["add", "replace", "remove"] = "add"

    def to_portable(self) -> dict[str, object]:
        """Encode the selection and its effects for native or browser compilation."""
        out: dict[str, object] = {
            "span": self.span.to_portable(),
            "clock": self.clock,
            "clockOffset": self.clock_offset,
            "target": self.target,
            "mode": self.mode,
        }
        if self.relative_to is not None:
            out["relativeTo"] = self.relative_to.to_portable()
        if self.binding is not None:
            out["binding"] = self.binding
        if self.sung_fill is not None:
            out["sungFill"] = self.sung_fill.to_u32()
        if self.sung_outline is not None:
            out["sungOutline"] = self.sung_outline.to_u32()
        if self.material is not None:
            out["material"] = self.material.to_portable()
        if self.motion is not None:
            out["motion"] = self.motion.to_portable()
        if self.fragments:
            out["fragments"] = [piece.to_portable() for piece in self.fragments]
        return out


@dataclass(frozen=True, slots=True)
class LyricReplacement:
    """Show a new word in a measured lyric slot for part of the line's display interval.

    The offset and duration use seconds. A slot fits the replacement to the source
    width. Reflow keeps its natural width and shifts subsequent text and readings.
    An empty string hides the selection. The replacement inherits the host's sung paint, or accepts its own Brush.
    """

    span: LyricSpan
    text: str
    at: Literal["onset", "release", "display"] = "onset"
    offset: float = 0.0
    duration: float | None = None
    layout: Literal["slot", "reflow"] = "slot"
    reflow_duration: float = 0.0
    relative_to: LyricSpan | None = None
    motion: Motion | None = None
    brush: Brush | None = None
    materials: tuple[MaterialClip, ...] = ()

    def to_portable(self) -> dict[str, object]:
        out: dict[str, object] = {
            "span": self.span.to_portable(),
            "text": self.text,
            "at": self.at,
            "offset": self.offset,
            "layout": self.layout,
            "reflowDuration": self.reflow_duration,
            "materials": [clip.to_portable() for clip in self.materials],
        }
        if self.relative_to is not None:
            out["relativeTo"] = self.relative_to.to_portable()
        if self.duration is not None:
            out["duration"] = self.duration
        if self.motion is not None:
            out["motion"] = self.motion.to_portable()
        if self.brush is not None:
            out["brush"] = {**self.brush.to_portable(), "opacity": self.brush.opacity}
        return out


@dataclass(frozen=True, slots=True)
class TrackRow:
    """Override a line's slot or alignment, or start a new row section."""

    row: int | None = None
    align: Alignment | None = None
    offset: Vec2 = Vec2()
    start_section: bool = False

    def to_portable(self) -> dict[str, object]:
        """Serialize a placement that stays in the track's rows."""
        out: dict[str, object] = {"kind": "row", "offset": self.offset.to_list()}
        if self.row is not None:
            out["row"] = self.row
        if self.align is not None:
            out["align"] = self.align
        if self.start_section:
            out["startSection"] = True
        return out


@dataclass(frozen=True, slots=True)
class SoloLine:
    """Place a single lyric independently, centered in its region by default."""

    anchor: Anchor = "center"
    align: Alignment = "center"
    region: Rect | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize a placement that leaves the track's row cycle untouched."""
        out: dict[str, object] = {"kind": "solo", "anchor": self.anchor, "align": self.align}
        if self.region is not None:
            out["region"] = self.region.to_list()
        return out


@dataclass(frozen=True, slots=True)
class RowContinuity:
    """Join handoffs within a section and hold its remaining rows through the close."""

    chapters: tuple[str, ...] | None = None
    hold_unpaired_rows: bool = True

    def to_portable(self) -> dict[str, object]:
        """Serialize the selected chapters and closing-row policy."""
        out: dict[str, object] = {}
        if self.chapters is not None:
            out["chapters"] = list(self.chapters)
        if not self.hold_unpaired_rows:
            out["holdUnpairedRows"] = False
        return out


@dataclass(frozen=True, slots=True)
class RowFit:
    """Balance alternating pairs horizontally and fit their clearance to visible neighbors."""

    balance: bool = True
    clearance: float | LengthExpr | None = None

    def to_portable(self) -> dict[str, object]:
        """Request a fit based on the measured two-row layout."""
        out: dict[str, object] = {}
        if not self.balance:
            out["balance"] = False
        if self.clearance is not None:
            out["clearance"] = (
                self.clearance.to_portable()
                if isinstance(self.clearance, LengthExpr)
                else self.clearance
            )
        return out


@dataclass(frozen=True, slots=True)
class ChannelStyle:
    """Override the sung paint for a lyric color channel."""

    sung_fill: Color | None = None
    sung_outline: Color | None = None
    ruby_sung_fill: Color | None = None
    ruby_sung_outline: Color | None = None

    def to_portable(self) -> dict[str, int]:
        """Serialize the paint fields explicitly set for this channel."""
        return {
            field: color.to_u32()
            for field, color in (
                ("sungFill", self.sung_fill),
                ("sungOutline", self.sung_outline),
                ("rubySungFill", self.ruby_sung_fill),
                ("rubySungOutline", self.ruby_sung_outline),
            )
            if color is not None
        }


@dataclass(frozen=True, slots=True)
class LyricSymbol:
    """Draw a vector glyph in place of a timed lyric character."""

    path: VectorPath
    advance: float = 1.0
    size: float | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize the glyph, with its path and advance in em units."""
        out: dict[str, object] = {"path": self.path.to_portable(), "advance": self.advance}
        if self.size is not None:
            out["size"] = self.size
        return out


@dataclass(frozen=True, slots=True)
class Track:
    """Vocal lyric track with an optional scene-unique ID.

    The body em defaults to 72 canvas pixels and the ruby em to half the body size.
    Pass all options after the lyric source by keyword.

    Set `shadow` to an X/Y offset in canvas pixels. A zero offset hides the shadow.
    The track's `blur` applies to the fill, outline and shadow. See
    [Add a soft lyric shadow](../guides/karaoke-effects.md#add-a-soft-lyric-shadow)
    for a separate shadow layer.
    """

    source: Document | Sequence[LyricSource] | str
    _: KW_ONLY
    size: float = DEFAULT_LYRIC_SIZE
    font: str | FontSpec | None = None
    ruby_font: str | FontSpec | None = None
    ruby_size: float | None = None
    ruby_border: float | None = None
    ruby_bold: bool | None = None
    ruby_italic: bool | None = None
    bold: bool = False
    italic: bool = False
    border: float = 2.0
    spacing: float = 0.0
    vertical: bool = False
    right_to_left: bool = False
    palt: bool = False
    rows: int = 2
    anchor: Anchor = "bottom"
    region: Rect | None = None
    lane_gap: float = 0.30
    preview: float = 5.0
    tail: float | None = None
    color: Color = Color(255, 255, 255)
    ruby_color: Color | None = None
    outline_color: Color = Color(0, 0, 0)
    ruby_outline_color: Color | None = None
    blur: float = 0.0
    variable_blur: VariableBlur | None = None
    shadow: Vec2 = Vec2()
    ruby_shadow: Vec2 | None = None
    shadow_color: Color = Color(0, 0, 0, 128)
    highlight: Highlight | None = None
    gradient: Gradient | None = None
    after_gradient: Gradient | None = None
    glow: Glow | None = None
    after_glow: Glow | None = None
    blend_glow: bool = True
    secondary_outline: SecondaryOutline | None = None
    after_secondary_outline: SecondaryOutline | None = None
    transitions: TransitionPreset | None = None
    select: SourceFilter | None = None
    bpm: float | None = None
    fonts: tuple[int, ...] | None = None
    ruby_fonts: tuple[int, ...] = ()
    cues: Mapping[str, kara_templater.CuePreset] | None = None
    chapter_cue: kara_templater.ChapterCue | None = None
    particles: ParticlePreset | None = None
    effects: tuple[LyricEffect, ...] = ()
    bindings: tuple[kara_templater.GlyphBinding | kara_templater.SweepBinding, ...] = ()
    replacements: tuple[LyricReplacement, ...] = ()
    wipes: tuple[LyricWipe, ...] = ()
    channel_styles: Mapping[int, ChannelStyle] | None = None
    align: Alignment | None = None
    row_step: float | None = None
    row_reference: Literal["baseline", "top"] = "baseline"
    row_offsets: Mapping[int, Vec2] | None = None
    reset_on_chapter: bool = True
    center_unpaired_last_line: bool = True
    line_placements: Mapping[str, TrackRow | SoloLine] | None = None
    row_continuity: RowContinuity | None = None
    row_fit: RowFit | None = None
    ruby_gap: float | None = None
    reserved_border: float | None = None
    space_width_percent: int | None = None
    min_outline_gap: float | None = None
    symbols: Mapping[str, LyricSymbol] | None = None
    stroke_flash: bool = False
    id: str | None = None
    layout_role: Literal["vocal", "overlay"] = "vocal"
    line_cues: Mapping[str, tuple[LyricCue, ...]] | None = None

    def __post_init__(self) -> None:
        if self.id is not None and (not isinstance(self.id, str) or not self.id.strip()):
            raise ValueError("track ID must be a nonblank string")
        if self.layout_role not in ("vocal", "overlay"):
            raise ValueError("track layout_role must be vocal or overlay")

    def with_line_placement(
        self,
        lines: str | Sequence[str],
        placement: TrackRow | SoloLine,
    ) -> Track:
        """Replace the placement override for one or more source line IDs."""
        ids = (lines,) if isinstance(lines, str) else lines
        if not ids or not all(ids):
            raise ValueError("line placement requires source line IDs")
        return replace(self, line_placements={**(self.line_placements or {}), **dict.fromkeys(ids, placement)})

    def to_portable(
        self, *, width: int = 1920, height: int = 1080
    ) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        if self.bindings:
            raise ValueError("dynamic lyric bindings need Scene.to_portable() for fitted layout")
        return self._describe(width, height)

    def _describe(self, width: int, height: int) -> dict[str, object]:
        return self._portable_layer({"source": self._portable_source(width, height)})

    def _portable_source(self, width: int, height: int) -> object:
        src: object
        if isinstance(self.source, Document):
            src = self.source.to_portable()
        elif isinstance(self.source, str):
            src = self.source
        elif isinstance(self.source, Sequence):
            src_dict: dict[str, object] = {
                "width": width,
                "height": height,
                "lines": [line.to_portable() for line in self.source],
            }
            if self.bpm is not None:
                src_dict["bpm"] = self.bpm
            src = src_dict
        else:
            raise TypeError(f"Unsupported lyric source {type(self.source).__name__}")
        return src

    def _portable_layer(self, source: Mapping[str, object]) -> dict[str, object]:
        layout: dict[str, object] = {
            "size": self.size,
            "border": self.border,
            "spacing": self.spacing,
            "bold": self.bold,
            "italic": self.italic,
            "vertical": self.vertical,
            "rightToLeft": self.right_to_left,
            "palt": self.palt,
        }
        if any(
            v is not None
            for v in (self.ruby_size, self.ruby_border, self.ruby_bold, self.ruby_italic)
        ):
            layout["rubyStyle"] = {
                "size": self.ruby_size if self.ruby_size is not None else self.size * 0.5,
                "border": self.ruby_border if self.ruby_border is not None else self.border * 0.5,
                "bold": self.ruby_bold if self.ruby_bold is not None else self.bold,
                "italic": self.ruby_italic if self.ruby_italic is not None else self.italic,
                "palt": self.palt,
            }

        track_opts: dict[str, object] = {
            "anchor": self.anchor,
            "laneGap": self.lane_gap,
            "preview": self.preview,
        }
        if self.ruby_gap is not None:
            layout["rubyGap"] = self.ruby_gap
        if self.space_width_percent is not None:
            layout["spaceWidthPercent"] = self.space_width_percent
        if self.min_outline_gap is not None:
            layout["minOutlineGap"] = self.min_outline_gap
        if self.reserved_border is not None:
            layout["reservedBorder"] = self.reserved_border
        if self.symbols:
            layout["guideSymbols"] = {key: symbol.to_portable() for key, symbol in self.symbols.items()}
        if self.align is not None:
            track_opts["align"] = self.align
        if self.row_step is not None:
            track_opts["rowStep"] = self.row_step
        if self.row_reference != "baseline":
            track_opts["rowReference"] = self.row_reference
        if self.row_offsets:
            track_opts["rowOffsets"] = {str(row): offset.to_list() for row, offset in self.row_offsets.items()}
        if not self.reset_on_chapter:
            track_opts["resetOnChapter"] = False
        if not self.center_unpaired_last_line:
            track_opts["centerUnpairedLastLine"] = False
        if self.line_placements:
            track_opts["linePlacements"] = {
                line: placement.to_portable() for line, placement in self.line_placements.items()
            }
        if self.row_continuity is not None:
            track_opts["rowContinuity"] = self.row_continuity.to_portable()
        if self.row_fit is not None:
            track_opts["rowFit"] = self.row_fit.to_portable()
        track_opts["rows"] = self.rows
        if self.region is not None:
            track_opts["region"] = self.region.to_list()
        if self.tail is not None:
            track_opts["tail"] = self.tail
        if self.transitions is not None:
            track_opts["transitions"] = self.transitions.to_portable()
        if self.select is not None:
            sel = self.select.to_portable()
            if sel:
                track_opts["select"] = sel
        if self.bpm is not None:
            track_opts["bpm"] = self.bpm
        if self.cues:
            track_opts["cues"] = {name: cue.to_portable() for name, cue in self.cues.items()}
        if self.line_cues:
            track_opts["lineCues"] = {
                id: [marker.to_portable() for marker in markers] for id, markers in self.line_cues.items()
            }
        if self.chapter_cue is not None:
            track_opts["chapterCue"] = self.chapter_cue.to_portable()
        if self.particles:
            track_opts["particles"] = self.particles.to_portable()
        layout["track"] = track_opts

        output: dict[str, object] = {
            "color": self.color.to_u32(),
            "outlineColor": self.outline_color.to_u32(),
            "blur": self.blur,
            "shadow": self.shadow.to_list(),
            "shadowColor": self.shadow_color.to_u32(),
            "blendGlow": self.blend_glow,
        }
        if self.variable_blur is not None:
            output["variableBlur"] = self.variable_blur.to_portable()
        if self.ruby_color is not None:
            output["rubyColor"] = self.ruby_color.to_u32()
        if self.ruby_outline_color is not None:
            output["rubyOutlineColor"] = self.ruby_outline_color.to_u32()
        if self.ruby_shadow is not None:
            output["rubyShadow"] = self.ruby_shadow.to_list()
        if self.highlight is not None:
            output["highlight"] = self.highlight.to_portable()
        if self.gradient is not None:
            output["gradient"] = self.gradient.to_portable()
        if self.after_gradient is not None:
            output["afterGradient"] = self.after_gradient.to_portable()
        if self.replacements:
            output["replacements"] = [r.to_portable() for r in self.replacements]
        if self.effects:
            output["effects"] = [effect.to_portable() for effect in self.effects]
        if self.wipes:
            output["wipes"] = [wipe.to_portable() for wipe in self.wipes]
        if self.channel_styles:
            output["channelStyles"] = {
                str(channel): style.to_portable() for channel, style in self.channel_styles.items()
            }
        if self.glow is not None:
            output["glow"] = self.glow.to_portable()
        if self.after_glow is not None:
            output["afterGlow"] = self.after_glow.to_portable()
        if self.secondary_outline is not None:
            output["secondaryOutline"] = self.secondary_outline.to_portable()
        if self.after_secondary_outline is not None:
            output["afterSecondaryOutline"] = self.after_secondary_outline.to_portable()
        if self.stroke_flash:
            output["strokeFlash"] = True

        entry: dict[str, object] = {
            **source,
            "layout": layout,
            "output": output,
        }
        if self.id is not None:
            entry["id"] = self.id
        if self.layout_role == "overlay":
            entry["layoutRole"] = "overlay"
        if self.fonts is not None:
            entry["fonts"] = list(self.fonts)
        if self.ruby_fonts:
            entry["rubyFonts"] = list(self.ruby_fonts)
        if self.font is not None:
            entry["font"] = (
                self.font.to_portable() if isinstance(self.font, FontSpec) else self.font
            )
        if self.ruby_font is not None:
            entry["rubyFont"] = (
                self.ruby_font.to_portable()
                if isinstance(self.ruby_font, FontSpec)
                else self.ruby_font
            )
        return entry
