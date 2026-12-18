"""Declarative scenes and drawable items."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from stat import S_IMODE, S_ISREG
from tempfile import TemporaryDirectory
from typing import Any, Literal, Self, cast

import kara_templater

from . import _core
from .ass import Document
from .binding import Job, bind, bound_effects
from .compiler import (
    PreparedScene,
    _encode_faces,
    _font_sources,
    _pack_scene_json,
    _scene_json,
)
from .fonts import FontSource
from .motion import Motion, ShaderMotion
from .output.hook.resources import write_packed_resources
from .paint import (
    _DRY_INK,
    _RADIAL_FLARE,
    Brush,
    DrawGradient,
    MaterialClip,
    PaintInput,
    ShaderPaint,
)
from .path import VectorPath
from .track import LyricSpan, Track
from .types import Color, CueIcon, EasingName, Rect, Vec2, encode_curve

_ZERO = Vec2()
_ONE = Vec2(1.0, 1.0)
_GOLD = Color(255, 181, 18)
_WHITE = Color(255, 255, 255)


def _affine_matrix(
    position: Vec2 = _ZERO,
    scale: Vec2 = _ONE,
    rotation: float = 0.0,
) -> list[float]:
    if rotation == 0.0:
        return [scale.x, 0.0, 0.0, scale.y, position.x, position.y]
    rad = math.radians(rotation)
    c = math.cos(rad)
    s = math.sin(rad)
    return [
        c * scale.x,
        s * scale.x,
        -s * scale.y,
        c * scale.y,
        position.x,
        position.y,
    ]


@dataclass(frozen=True, slots=True)
class TextDraw:
    """Standalone declarative text draw compiled on the single Rust pipeline."""

    text: str
    start: float
    end: float
    position: Vec2 = Vec2()
    size: float = 48.0
    font: str | None = None
    fonts: tuple[int, ...] | None = None
    bold: bool = False
    italic: bool = False
    palt: bool = False
    alignment: int = 5
    spacing: float = 0.0
    scale: Vec2 = Vec2(1.0, 1.0)
    rotation: float = 0.0
    brush: Brush = Brush()
    gradient: DrawGradient | None = None
    motion: Motion | None = None
    materials: tuple[MaterialClip, ...] = ()

    def to_portable(self) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        shape: dict[str, object] = {
            **self.brush.to_portable(),
            "value": self.text,
            "size": self.size,
            "alignment": self.alignment,
            "spacing": self.spacing,
            "bold": self.bold,
            "italic": self.italic,
            "palt": self.palt,
        }
        if self.font is not None:
            shape["font"] = self.font
        if self.fonts is not None:
            shape["fonts"] = list(self.fonts)
        draw: dict[str, object] = {
            "first": self.start,
            "stop": self.end,
            "transform": _affine_matrix(self.position, self.scale, self.rotation),
            "opacity": self.brush.opacity,
            "text": shape,
        }
        if self.gradient is not None:
            draw["gradient"] = self.gradient.to_portable()
        if self.motion is not None:
            draw["motion"] = self.motion.to_portable()
        if self.materials:
            draw["materials"] = [m.to_portable() for m in self.materials]
        return draw


@dataclass(frozen=True, slots=True)
class Icon:
    """Built-in count-in artwork drawn independently of a lyric."""

    kind: CueIcon
    size: float


@dataclass(frozen=True, slots=True)
class PathDraw:
    """Standalone declarative vector path draw (referencing a named VectorPath or inline one)."""

    shape: str | VectorPath | Icon
    start: float
    end: float
    position: Vec2 = Vec2()
    scale: Vec2 = Vec2(1.0, 1.0)
    rotation: float = 0.0
    brush: Brush = Brush()
    gradient: DrawGradient | None = None
    motion: Motion | None = None
    materials: tuple[MaterialClip, ...] = ()

    def to_portable(self, path_name: str | Icon) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        source = (
            {"shape": path_name} if isinstance(path_name, str)
            else {"icon": path_name.kind, "size": path_name.size}
        )
        draw: dict[str, object] = {
            "first": self.start,
            "stop": self.end,
            "transform": _affine_matrix(self.position, self.scale, self.rotation),
            "opacity": self.brush.opacity,
            "path": {
                **self.brush.to_portable(),
                **source,
            },
        }
        if self.gradient is not None:
            draw["gradient"] = self.gradient.to_portable()
        if self.motion is not None:
            draw["motion"] = self.motion.to_portable()
        if self.materials:
            draw["materials"] = [m.to_portable() for m in self.materials]
        return draw


@dataclass(frozen=True, slots=True)
class PathMorph:
    """Morph two filled vector paths over the draw interval on the Hook clock.

    Pair closed contours in declaration order. Lines and cubic curves may have
    different segment counts. Missing contours grow from or shrink to the last
    anchor. The default easing is Manim’s normalized sigmoid.
    """

    source: str | VectorPath
    target: str | VectorPath
    start: float
    end: float
    position: Vec2 = Vec2()
    color: Color = Color(255, 255, 255)
    easing: EasingName | None = None
    gradient: DrawGradient | None = None

    def to_portable(self, source_name: str, target_name: str) -> dict[str, object]:
        """Serialize the morph using its registered endpoint paths."""
        props: dict[str, object] = {
            "source": source_name,
            "target": target_name,
            "first": self.start,
            "stop": self.end,
            "transform": _affine_matrix(self.position),
            "color": self.color.to_u32(),
        }
        if self.easing is not None:
            props["easing"] = encode_curve(self.easing)
        if self.gradient is not None:
            props["gradient"] = self.gradient.to_portable()
        return {"pathTransform": props}


@dataclass(frozen=True, slots=True)
class StippleMotif:
    """A silhouette and the duration of its outgoing transition."""

    shape: str | VectorPath | Icon
    start: float
    end: float
    color: Color = Color(236, 231, 221)
    accent: Color | None = None
    accent_shape: str | VectorPath | Icon | None = None
    transition: float = 0.85
    position: Vec2 = Vec2()
    scale: Vec2 = Vec2(1.0, 1.0)
    rotation: float = 0.0

    def __post_init__(self) -> None:
        if not (math.isfinite(self.start) and math.isfinite(self.end) and self.start < self.end):
            raise ValueError("StippleMotif requires start < end")
        if not math.isfinite(self.transition) or self.transition < 0:
            raise ValueError("StippleMotif transition must be non-negative")


@dataclass(frozen=True, slots=True)
class StippleVignette:
    """A continuous particle field that morphs between ordered, non-overlapping silhouettes."""

    motifs: tuple[StippleMotif, ...]
    position: Vec2 = Vec2()
    scale: Vec2 = Vec2(1.0, 1.0)
    rotation: float = 0.0
    dots: int = 420
    ambient_dots: int = 72
    ambient_region: Rect | None = None
    ambient_color: Color | None = None
    dot_size: float = 1.0
    breath_bpm: float | None = 120.0
    breath_amplitude: float = 0.018
    seed: int = 0
    fade_in: float = 0.35
    fade_out: float = 0.35
    particle_shape: VectorPath | None = None

    def __post_init__(self) -> None:
        if not self.motifs:
            raise ValueError("StippleVignette requires at least one motif")
        if not (32 <= self.dots <= 900):
            raise ValueError("StippleVignette dots must be between 32 and 900")
        if not (0 <= self.ambient_dots <= 512):
            raise ValueError("StippleVignette ambient_dots must be between 0 and 512")
        if any(a.end > b.start for a, b in pairwise(self.motifs)):
            raise ValueError("StippleVignette motifs must be ordered and cannot overlap")
        if not math.isfinite(self.dot_size) or self.dot_size <= 0:
            raise ValueError("StippleVignette dot_size must be positive")
        if any(not math.isfinite(v) or v < 0 for v in (self.breath_amplitude, self.fade_in, self.fade_out)):
            raise ValueError("StippleVignette breath amplitude and fades must be non-negative and finite")
        if self.breath_bpm is not None and (not math.isfinite(self.breath_bpm) or self.breath_bpm <= 0):
            raise ValueError("StippleVignette breath_bpm must be positive and finite")

    def to_portable(self, resolve_shape: Callable[[str | VectorPath], str]) -> dict[str, object]:
        """Serialize the vignette stage using a caller-supplied path registrar."""
        def encode_shape(shape: str | VectorPath | Icon) -> object:
            if isinstance(shape, Icon):
                return {"icon": shape.kind, "size": shape.size}
            return resolve_shape(shape)

        encoded_motifs: list[dict[str, object]] = []
        for motif in self.motifs:
            m: dict[str, object] = {
                "shape": encode_shape(motif.shape),
                "start": motif.start,
                "end": motif.end,
                "color": motif.color.to_u32(),
                "transition": motif.transition,
                "transform": _affine_matrix(motif.position, motif.scale, motif.rotation),
            }
            if motif.accent is not None:
                m["accent"] = motif.accent.to_u32()
            if motif.accent_shape is not None:
                m["accentShape"] = encode_shape(motif.accent_shape)
            encoded_motifs.append(m)

        props: dict[str, object] = {
            "motifs": encoded_motifs,
            "transform": _affine_matrix(self.position, self.scale, self.rotation),
            "dots": self.dots,
            "ambientDots": self.ambient_dots,
            "dotSize": self.dot_size,
            "breathAmplitude": self.breath_amplitude,
            "breathBpm": self.breath_bpm,
            "seed": self.seed,
            "fadeIn": self.fade_in,
            "fadeOut": self.fade_out,
        }
        if self.ambient_region is not None:
            props["ambientRegion"] = [
                self.ambient_region.x,
                self.ambient_region.y,
                self.ambient_region.width,
                self.ambient_region.height,
            ]
        if self.ambient_color is not None:
            props["ambientColor"] = self.ambient_color.to_u32()
        if self.particle_shape is not None:
            props["particleShape"] = self.particle_shape.to_portable()
        return {"stippleVignette": props}


@dataclass(frozen=True, slots=True)
class LyricAnchor:
    """Place a group at a selected glyph center in a sibling track.

    The group follows the glyph's placement, transitions and bound motion.
    Set detach_at to capture its pose at that scene time and move independently.
    Cell indices start at zero within the selection. Specify the track ID to
    disambiguate a selection that matches in multiple sibling tracks.
    """

    span: LyricSpan
    target: Literal["body", "ruby"] = "body"
    cell: int = 0
    track: str | None = None
    detach_at: float | None = None

    def to_portable(self) -> dict[str, object]:
        return {
            "span": self.span.to_portable(),
            "target": self.target,
            "cell": self.cell,
            "track": self.track,
            "detachAt": self.detach_at,
        }


@dataclass(frozen=True, slots=True)
class Group:
    """Place and animate child draws together around the group origin.

    The group applies its motion in local coordinates before its placement.
    Keyframes use scene seconds. Children retain their own motions and lifetimes.
    """

    draws: tuple[SceneItem, ...]
    position: Vec2 = Vec2()
    scale: Vec2 = Vec2(1.0, 1.0)
    rotation: float = 0.0
    opacity: float = 1.0
    start: float | None = None
    end: float | None = None
    motion: Motion | None = None
    anchor: LyricAnchor | None = None

    def __post_init__(self) -> None:
        if self.motion and any(
            frame.border is not None or frame.fill is not None or frame.outline is not None
            for frame in self.motion.keyframes
        ):
            raise ValueError("set border and colour keyframes on individual draws inside the group")


@dataclass(frozen=True, slots=True)
class _LyricMorph:
    outgoing: str | kara_templater.LineRef
    incoming: str | kara_templater.LineRef
    style: Literal["path", "stipple"]
    matching: Literal["order", "shape"]
    transform_mismatches: bool
    accent: Color | None
    particle_shape: VectorPath | None

    def to_portable(self) -> dict[str, object]:
        def endpoint(ref: str | kara_templater.LineRef) -> dict[str, str]:
            if isinstance(ref, str):
                return {"line": ref}
            return {"track": ref.track, "line": ref.line}

        props: dict[str, object] = {"source": endpoint(self.outgoing), "target": endpoint(self.incoming)}
        if self.style != "path":
            props["style"] = self.style
        if self.matching != "order":
            props["matching"] = self.matching
        if self.transform_mismatches:
            props["transformMismatches"] = True
        if self.accent is not None:
            props["accent"] = self.accent.to_u32()
        if self.particle_shape is not None:
            props["particleShape"] = self.particle_shape.to_portable()
        return {"lyricTransform": props}


SceneItem = Track | TextDraw | PathDraw | PathMorph | StippleVignette | Group | _LyricMorph


class Scene:
    """Single-path declarative scene compiled directly by Rust portable_scene."""

    def __init__(
        self,
        *,
        width: int = 1920,
        height: int = 1080,
        start: float = 0.0,
        end: float | None = None,
        fps: float = 60.0,
        overlay: bool = False,
    ) -> None:
        self.width = width
        self.height = height
        self.start = start
        self.end = end
        self.fps = fps
        self.overlay = overlay
        self._items: list[SceneItem] = []
        self._materials: dict[str, ShaderPaint] = {}
        self._motions: dict[str, ShaderMotion] = {}
        self._paths: dict[str, VectorPath] = {}

    def add(self, *items: SceneItem) -> Self:
        """Append tracks, text draws, path draws, path morphs, and groups in painter order."""
        self._items.extend(items)
        return self

    def morph_lines(
        self,
        outgoing: str | kara_templater.LineRef,
        incoming: str | kara_templater.LineRef,
        *,
        style: Literal["path", "stipple"] = "path",
        matching: Literal["order", "shape"] = "order",
        transform_mismatches: bool = False,
        accent: Color | None = None,
        particle_shape: VectorPath | None = None,
    ) -> Self:
        """Morph between two displayed lyric lines in their measured display gap.

        Add the tracks first. Use a source ID unique among the sibling tracks
        or use LineRef to name a specific track.
        Body and ruby use the outgoing sung and incoming waiting appearances.
        Set `style="stipple"` to dissolve the outgoing body and ruby into
        particles that form the incoming line. The alpha of `accent` controls
        how strongly it tints some of the particles in flight.
        Pass a closed `VectorPath` as `particle_shape` to change their silhouette.
        Set `matching="shape"` to move matching glyph outlines and fade unmatched
        glyphs. Match body and ruby separately.
        Set `transform_mismatches=True` with shape matching to also morph the
        remaining glyphs in reading order.
        """
        if style == "stipple" and matching != "order":
            raise ValueError('matching requires style="path"')
        if accent is not None and style != "stipple":
            raise ValueError('accent requires style="stipple"')
        if particle_shape is not None and style != "stipple":
            raise ValueError('particle_shape requires style="stipple"')
        if transform_mismatches and matching != "shape":
            raise ValueError('transform_mismatches requires matching="shape"')
        return self.add(_LyricMorph(outgoing, incoming, style, matching, transform_mismatches, accent, particle_shape))

    def register_material(self, paint: ShaderPaint) -> Self:
        """Register a custom WGSL ShaderPaint program by name."""
        previous = self._materials.get(paint.name)
        if previous and previous != paint:
            from .caption import _CAPTION_SHADERS

            presets = (_RADIAL_FLARE, _DRY_INK, *_CAPTION_SHADERS)
            if previous in presets or paint in presets:
                raise ValueError(f"conflicting material: {paint.name}")
        self._materials[paint.name] = paint
        return self

    def dry_ink(
        self, *, scale: float = 1.0, strength: float = 1.0, seed: int = 0,
    ) -> MaterialClip:
        """Cut fine streaks and irregular flecks out of the fill, preserving its colour.

        Scale sets the grain size in local coordinates. Strength controls how much
        ink is removed, from 0 to 1. Change the seed for a different fixed pattern.
        """
        if not math.isfinite(scale) or scale <= 0:
            raise ValueError("dry ink scale must be positive and finite")
        if not 0 <= strength <= 1:
            raise ValueError("dry ink strength must be between 0 and 1")
        if type(seed) is not int:
            raise ValueError("dry ink seed must be an integer")
        self.register_material(_DRY_INK)
        # Keep both translations small enough for subpixel detail in the shader.
        offset = ((seed * 137) % 4093, (seed * 293) % 4091)
        return MaterialClip(_DRY_INK.name, arguments=(scale, strength, offset))

    def radial_flare(
        self,
        *,
        center: Vec2 | None = None,
        radius: float | None = None,
        duration: float = 1.5,
        color: Color = _GOLD,
        flash: Color = _WHITE,
    ) -> MaterialClip:
        """Return a radial flash and shifting highlights that settle back to the original paint.

        The center defaults to the canvas center and the radius to a third of its width.
        Both use screen pixels. Apply the clip on the display clock for a lyric entrance.
        """
        if center is None:
            center = Vec2(self.width / 2, self.height / 2)
        if radius is None:
            radius = self.width / 3
        if not math.isfinite(radius) or radius <= 0:
            raise ValueError("radial flare radius must be positive and finite")
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("radial flare duration must be positive and finite")
        if color.a != 255 or flash.a != 255:
            raise ValueError("radial flare colors must be opaque")
        self.register_material(_RADIAL_FLARE)
        return MaterialClip(
            _RADIAL_FLARE.name,
            duration=duration,
            target="all",
            arguments=((center.x, center.y), radius, color, flash),
        )

    def register_motion(self, motion: ShaderMotion) -> Self:
        """Register a custom WGSL ShaderMotion program by name."""
        self._motions[motion.name] = motion
        return self

    def register_path(self, name: str, path: VectorPath) -> Self:
        """Register a named VectorPath for reuse in path draws and count-in cues."""
        self._paths[name] = path
        return self

    def layout(
        self,
        *,
        include_syllables: bool = False,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> kara_templater.LayoutReport:
        """Inspect all lyric tracks in painter order, including tracks inside groups.

        Each track includes its ID if named, and its path in painter order.
        Positions are in the track's layout space. The report includes the
        transform to the canvas, display windows, and conflicts across groups.
        Set include_syllables to measure body units and their note windows.
        Use measure() to inspect selected glyphs and readings.
        """
        request = b'{"type":"layout","syllables":true}' if include_syllables else b""
        data = _core.layout_scene(_pack_scene_json(self._describe()[0]), _encode_faces(fonts), request=request)
        return kara_templater.LayoutReport._from_wire(data)

    def measure(
        self, track: Track | str, spans: Mapping[str, LyricSpan], *,
        target: Literal["both", "body", "ruby"] = "both",
        include_spacing: bool = False,
        sweep: Literal["fill", "outline"] | None = None,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> dict[str, kara_templater.MeasuredSpan]:
        """Measure selections on a track object or a scene-unique track ID.

        Returned geometry is in the track's local layout coordinates.
        Request untimed spacing with include_spacing or horizontal sweep times
        for the fill or outline with sweep.
        """
        location: str | tuple[int, ...]
        if isinstance(track, str):
            location = track
        else:
            matches: list[tuple[int, ...]] = []

            def locate(items: Sequence[SceneItem], parent: tuple[int, ...]) -> None:
                for index, item in enumerate(items):
                    path = (*parent, index)
                    if item is track:
                        matches.append(path)
                    elif isinstance(item, Group):
                        locate(item.draws, path)

            locate(self._items, ())
            if len(matches) != 1:
                raise ValueError("measure needs a track present exactly once in the scene")
            if not spans and track.id is None:
                return {}
            location = track.id if track.id is not None else matches[0]
        request = json.dumps({
            "type": "measure",
            "track": location,
            "spans": {
                name: {"span": span.to_portable(), "target": target, "includeSpacing": include_spacing, "sweep": sweep}
                for name, span in spans.items()
            },
        }, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        result = _core.layout_scene(
            _pack_scene_json(self._describe()[0]), _encode_faces(fonts), request=request,
        )
        rows = cast(dict[str, dict[str, Any]], result["measurements"])
        return {name: kara_templater.MeasuredSpan._from_wire(row) for name, row in rows.items()}

    def to_portable(
        self, *, max_bytes: int | None = None,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> dict[str, object]:
        """Serialize the scene, evaluating lyric bindings with the supplied font faces."""
        payload, jobs = self._describe(max_bytes)
        bind(payload, jobs, fonts)
        return payload

    def _describe(self, max_bytes: int | None = None) -> tuple[dict[str, object], list[Job]]:
        jobs: list[Job] = []
        lyric_sources: list[object] = []
        source_uses: dict[int, dict[str, object] | int] = {}
        paths_map: dict[str, object] = {
            name: path.to_portable() for name, path in self._paths.items()
        }
        auto_id = 0

        def path_name(path: str | VectorPath) -> str:
            nonlocal auto_id
            if isinstance(path, str):
                return path
            while (name := f"__path_{auto_id}") in paths_map:
                auto_id += 1
            auto_id += 1
            paths_map[name] = path.to_portable()
            return name

        def encode_item(item: SceneItem, location: tuple[int, ...]) -> dict[str, object]:
            if isinstance(item, Track):
                jobs.extend((location, binding) for binding in item.bindings)
                if isinstance(item.source, Document):
                    identity = id(item.source)
                    previous = source_uses.get(identity)
                    if isinstance(previous, dict):
                        index = len(lyric_sources)
                        lyric_sources.append(previous.pop("source"))
                        previous["sourceRef"] = index
                        source_uses[identity] = index
                        previous = index
                    if isinstance(previous, int):
                        return {"track": item._portable_layer({"sourceRef": previous})}
                    layer = item._describe(self.width, self.height)
                    source_uses[identity] = layer
                    return {"track": layer}
                return {"track": item._describe(self.width, self.height)}
            if isinstance(item, TextDraw):
                return item.to_portable()
            if isinstance(item, PathDraw):
                shape = item.shape if isinstance(item.shape, Icon) else path_name(item.shape)
                return item.to_portable(shape)
            if isinstance(item, PathMorph):
                return item.to_portable(path_name(item.source), path_name(item.target))
            if isinstance(item, StippleVignette):
                return item.to_portable(path_name)
            if isinstance(item, Group):
                grp: dict[str, object] = {
                    "base": {
                        "position": item.position.to_list(),
                        "scale": item.scale.to_list(),
                        "rotation": item.rotation,
                        "opacity": item.opacity,
                    },
                    "draws": [encode_item(child, (*location, i)) for i, child in enumerate(item.draws)],
                }
                if item.anchor is not None:
                    grp["anchor"] = item.anchor.to_portable()
                if item.start is not None:
                    grp["first"] = item.start
                if item.end is not None:
                    grp["stop"] = item.end
                if item.motion is not None:
                    grp["motion"] = item.motion.to_portable()
                return {"group": grp}
            if isinstance(item, _LyricMorph):
                return item.to_portable()
            raise TypeError(f"Unsupported scene item {type(item).__name__}")

        draws = [encode_item(item, (i,)) for i, item in enumerate(self._items)]
        payload: dict[str, object] = {
            "schemaVersion": 1,
            "width": self.width,
            "height": self.height,
            "start": self.start,
            "sourceFps": self.fps,
            "overlay": self.overlay,
            "draws": draws,
        }
        if self.end is not None:
            payload["end"] = self.end
        if max_bytes is not None:
            payload["maxBytes"] = max_bytes
        if lyric_sources:
            payload["lyricSources"] = lyric_sources
        if paths_map:
            payload["paths"] = paths_map
        if self._materials:
            payload["materials"] = {
                name: mat.to_portable() for name, mat in self._materials.items()
            }
        if self._motions:
            payload["motions"] = {
                name: mot.to_portable() for name, mot in self._motions.items()
            }
        return payload, jobs

    def material_inputs(
        self, *, fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> dict[str, float | Color | tuple[float, float] | tuple[float, float, float]]:
        """Collect live `PaintInput` defaults, evaluating any lyric bindings with these faces."""
        dynamic = False
        inputs: dict[
            str, float | Color | tuple[float, float] | tuple[float, float, float]
        ] = {}

        def scan_clips(clips: Sequence[MaterialClip]) -> None:
            for clip in clips:
                for arg in clip.arguments:
                    if isinstance(arg, PaintInput):
                        inputs.setdefault(arg.name, arg.value)

        def scan_item(item: SceneItem) -> None:
            nonlocal dynamic
            if isinstance(item, (TextDraw, PathDraw)):
                scan_clips(item.materials)
            elif isinstance(item, Track):
                dynamic |= bool(item.bindings)
                for effect in item.effects:
                    if effect.material is not None:
                        scan_clips((effect.material,))
                    scan_clips(tuple(piece.mask for piece in effect.fragments if piece.mask is not None))
                for replacement in item.replacements:
                    scan_clips(replacement.materials)
            elif isinstance(item, Group):
                for child in item.draws:
                    scan_item(child)

        for item in self._items:
            scan_item(item)
        if dynamic:
            payload, jobs = self._describe()
            for instance in bound_effects(payload, jobs, fonts):
                if instance.animation.material is not None:
                    scan_clips((instance.animation.material,))
        return inputs

    def export_portable(
        self,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
        max_bytes: int | None = None,
    ) -> tuple[dict[str, object], list[FontSource]]:
        """Serialize this Scene and resolve all desktop fonts into portable `FontSource`s.

        The returned `(portable_scene, font_sources)` pair has explicit integer font
        indices and can be passed directly to the WebAssembly `kara_core.wasm` compiler
        without system font access.
        """
        caller_fonts = _font_sources(fonts)
        payload, jobs = self._describe(max_bytes)
        scene, resolved = _core.portable_fonts(_scene_json(payload), len(caller_fonts))
        sources = [*caller_fonts, *(FontSource(data, index) for data, index in resolved)]
        bind(scene, jobs, sources)
        return scene, sources

    def compile_hook(
        self,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
        max_bytes: int | None = None,
    ) -> bytes:
        """Compile this Scene into standalone libplacebo Hook bytes."""
        packed = _pack_scene_json(self.to_portable(max_bytes=max_bytes, fonts=fonts))
        return _core.export_draws(packed, _encode_faces(fonts), resources=False)

    def export(
        self,
        path: str | Path,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
        max_bytes: int | None = None,
    ) -> Path:
        """Compile and write this Scene to a `.hook` file."""
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        target = dest.resolve()
        packed = _pack_scene_json(self.to_portable(max_bytes=max_bytes, fonts=fonts))
        faces = _encode_faces(fonts)
        try:
            mode = target.stat().st_mode
        except FileNotFoundError:
            mode = None
        if mode is not None and not S_ISREG(mode):
            with target.open("wb") as stream:
                _core.write_draws(packed, faces, stream.fileno())
            return dest
        with TemporaryDirectory(dir=target.parent) as tmp:
            staged = Path(tmp) / target.name
            with staged.open("wb") as stream:
                _core.write_draws(packed, faces, stream.fileno())
            if mode is not None:
                staged.chmod(S_IMODE(mode))
            staged.replace(target)
        return dest

    def export_resources(
        self,
        directory: str | Path,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> Path:
        """Export shader, textures, and metadata to a new directory for preview/debugging."""
        packed_scene = _pack_scene_json(self.to_portable(fonts=fonts))
        packed_res = _core.export_draws(packed_scene, _encode_faces(fonts), resources=True)
        dest = Path(directory)
        write_packed_resources(dest, packed_res)
        return dest

    def prepare(
        self,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> PreparedScene:
        """Snapshot and prepare this Scene for fast multi-window compilation."""
        packed = _pack_scene_json(self.to_portable(fonts=fonts))
        return PreparedScene(packed, fonts=fonts)
