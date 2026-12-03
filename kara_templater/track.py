"""Declarative karaoke lyric Track and effect presets for single-path Rust compilation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from .ass import Document, LyricSource, SourceFilter
from .motion import Motion, TransitionPreset
from .paint import Glow, Gradient, MaterialClip, SecondaryOutline
from .types import DEFAULT_LYRIC_SIZE, Color, FontSpec, LengthExpr, Rect, Vec2


@dataclass(frozen=True, slots=True)
class Scanline:
    """Glowing scanline sweep attached to a WipeHighlight."""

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
    reading_units: bool = False
    edge_duration: float = 0.02
    pulse: Literal["utopia", "zoom"] | None = None
    curve_level: int = 1
    scanline: Scanline | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wipe wire format."""
        out: dict[str, object] = {
            "type": "wipe",
            "color": self.color.to_u32(),
            "readingUnits": self.reading_units,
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
            out["pulse"] = self.pulse
        if self.scanline is not None:
            out["scanline"] = self.scanline.to_portable()
        return out


Highlight = SwitchHighlight | WipeHighlight


@dataclass(frozen=True, slots=True)
class SungAccent:
    """Override the sung fill and outline on a line. Ranges are half-open Unicode character offsets in the body and concatenated displayed ruby."""

    line: str
    color: Color
    outline_color: Color
    body: tuple[int, int] | None = None
    ruby: tuple[int, int] | None = None

    def to_portable(self) -> dict[str, object]:
        """Serialize the selected spans and their sung paint."""
        return {
            "line": self.line,
            "color": self.color.to_u32(),
            "outlineColor": self.outline_color.to_u32(),
            "body": self.body,
            "ruby": self.ruby,
        }


@dataclass(frozen=True, slots=True)
class LyricSpan:
    """A literal phrase on one lyric line. Occurrences are numbered from one."""

    line: str
    phrase: str
    occurrence: int | None = None

    @classmethod
    def text(
        cls, line: str, phrase: str, *, occurrence: int | None = None
    ) -> LyricSpan:
        """Select a unique phrase, or a numbered match when the phrase repeats."""
        return cls(line, phrase, occurrence)


@dataclass(frozen=True, slots=True)
class LyricFragment:
    """A copy of the selected ink with an all-plane shader mask and local motion."""

    mask: MaterialClip
    motion: Motion

    def to_portable(self) -> dict[str, object]:
        """Encode the mask and motion relative to the selected singing onset."""
        return {"mask": self.mask.to_portable(), "motion": self.motion.to_portable()}


@dataclass(frozen=True, slots=True)
class LyricEffect:
    """Style measured glyphs, including their readings. Motion times are onset-relative seconds."""

    span: LyricSpan
    material: MaterialClip | None = None
    motion: Motion | None = None
    clock: Literal["syllable", "span"] = "syllable"
    target: Literal["both", "body", "ruby"] = "both"
    fragments: tuple[LyricFragment, ...] = ()

    def to_portable(self) -> dict[str, object]:
        """Encode the selection and its effects for native or browser compilation."""
        out: dict[str, object] = {
            "span": {
                "line": self.span.line,
                "phrase": self.span.phrase,
                "occurrence": self.span.occurrence,
            },
            "clock": self.clock,
            "target": self.target,
        }
        if self.material is not None:
            out["material"] = self.material.to_portable()
        if self.motion is not None:
            out["motion"] = self.motion.to_portable()
        if self.fragments:
            out["fragments"] = [piece.to_portable() for piece in self.fragments]
        return out


@dataclass(frozen=True, slots=True)
class Track:
    """Vocal lyric track. The body em defaults to 72 canvas pixels and the ruby em to half the body size."""

    source: Document | Sequence[LyricSource] | str | Mapping[str, object]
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
    rows: int | None = None
    anchor: Literal["top", "center", "bottom"] = "bottom"
    region: Rect | None = None
    lane_gap: float = 0.30
    preview: float = 5.0
    tail: float | None = None
    color: Color = Color(255, 255, 255)
    ruby_color: Color | None = None
    outline_color: Color = Color(0, 0, 0)
    ruby_outline_color: Color | None = None
    blur: float = 0.0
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
    include_targets: bool = False
    cues: Mapping[str, Mapping[str, object]] | None = None
    particles: Mapping[str, object] | None = None
    section_gap: float = 4.0
    sung_accents: tuple[SungAccent, ...] = ()
    effects: tuple[LyricEffect, ...] = ()
    row_policy: Literal["pages", "strict", "available"] = "pages"
    row_alignment: Literal["left", "center", "right", "alternating"] | None = None
    row_gap: float | None = None
    ruby_gap: float | None = None
    reserved_border: float | None = None
    row_offsets: tuple[Vec2, ...] = ()
    bottom_align_rows: bool = False

    def to_portable(
        self, *, width: int = 1920, height: int = 1080
    ) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        src: object
        if isinstance(self.source, Document):
            src = self.source.to_portable()
        elif isinstance(self.source, str):
            src = self.source
        elif isinstance(self.source, Mapping):
            src = dict(self.source)
        else:
            src_dict: dict[str, object] = {
                "width": width,
                "height": height,
                "lines": [line.to_portable() for line in self.source],
            }
            if self.bpm is not None:
                src_dict["bpm"] = self.bpm
            src = src_dict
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
            "includeTargets": self.include_targets,
        }
        if self.ruby_gap is not None:
            layout["rubyGap"] = self.ruby_gap
        if self.reserved_border is not None:
            layout["reservedBorder"] = self.reserved_border
        if self.row_policy != "pages":
            track_opts["policy"] = self.row_policy
        if self.bottom_align_rows:
            track_opts["bottomAlignRows"] = True
        if self.row_offsets:
            track_opts["offsets"] = [offset.to_list() for offset in self.row_offsets]
        if self.row_alignment is not None:
            track_opts["alignment"] = self.row_alignment
        if self.row_gap is not None:
            track_opts["gap"] = self.row_gap
        if self.section_gap != 4.0:
            track_opts["sectionGap"] = self.section_gap
        if self.rows is not None:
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
            track_opts["cues"] = {k: dict(v) for k, v in self.cues.items()}
        if self.particles:
            track_opts["particles"] = dict(self.particles)
        layout["track"] = track_opts

        output: dict[str, object] = {
            "color": self.color.to_u32(),
            "outlineColor": self.outline_color.to_u32(),
            "blur": self.blur,
            "shadow": self.shadow.to_list(),
            "shadowColor": self.shadow_color.to_u32(),
            "blendGlow": self.blend_glow,
        }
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
        if self.effects:
            output["effects"] = [effect.to_portable() for effect in self.effects]
        if self.sung_accents:
            output["sungAccents"] = [accent.to_portable() for accent in self.sung_accents]
        if self.glow is not None:
            output["glow"] = self.glow.to_portable()
        if self.after_glow is not None:
            output["afterGlow"] = self.after_glow.to_portable()
        if self.secondary_outline is not None:
            output["secondaryOutline"] = self.secondary_outline.to_portable()
        if self.after_secondary_outline is not None:
            output["afterSecondaryOutline"] = self.after_secondary_outline.to_portable()

        entry: dict[str, object] = {
            "source": src,
            "layout": layout,
            "output": output,
        }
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
