"""Single-path declarative Scene, custom draws, PreparedScene, and Hook compilation."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from struct import pack
from typing import Self, cast

from . import _core
from .fonts import FontSource
from .motion import Motion, ShaderMotion
from .output.hook.resources import write_packed_resources
from .paint import Brush, DrawGradient, MaterialClip, PaintInput, ShaderPaint
from .path import VectorPath
from .track import Track
from .types import Color, EasingName, LengthExpr, TimeExpr, Vec2, encode_curve

try:
    import orjson
except ImportError:  # pragma: no cover
    orjson = None


_ZERO = Vec2()
_ONE = Vec2(1.0, 1.0)


def _affine_matrix(
    position: Vec2 = _ZERO,
    scale: Vec2 = _ONE,
    rotation: float = 0.0,
) -> list[float]:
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


def _encode_faces(
    fonts: Sequence[FontSource | bytes | tuple[bytes, int]],
) -> tuple[_core.FontFace, ...]:
    faces: list[_core.FontFace] = []
    for item in fonts:
        if isinstance(item, FontSource):
            faces.append(_core.FontFace(item.data, item.index))
        elif isinstance(item, bytes):
            faces.append(_core.FontFace(item, 0))
        else:
            data, index = item
            faces.append(_core.FontFace(data, index))
    return tuple(faces)


def _json_default(value: object) -> object:
    if isinstance(value, (LengthExpr, TimeExpr)):
        return value.to_portable()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _pack_scene_json(payload: Mapping[str, object]) -> bytes:
    header: bytes | None = None
    if orjson is not None:
        try:
            header = orjson.dumps(
                payload,
                option=orjson.OPT_PASSTHROUGH_DATACLASS | orjson.OPT_PASSTHROUGH_DATETIME,
            )
        except orjson.JSONEncodeError:
            header = None
        else:
            if b"null" in header:
                header = None
    if header is None:
        header = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            default=_json_default,
            separators=(",", ":"),
        ).encode("utf-8")
    return pack("<I", len(header)) + header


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
class PathDraw:
    """Standalone declarative vector path draw (referencing a named VectorPath or inline one)."""

    shape: str | VectorPath
    start: float
    end: float
    position: Vec2 = Vec2()
    scale: Vec2 = Vec2(1.0, 1.0)
    rotation: float = 0.0
    brush: Brush = Brush()
    gradient: DrawGradient | None = None
    motion: Motion | None = None
    materials: tuple[MaterialClip, ...] = ()

    def to_portable(self, path_name: str) -> dict[str, object]:
        """Serialize to the native Rust portable_scene wire format."""
        draw: dict[str, object] = {
            "first": self.start,
            "stop": self.end,
            "transform": _affine_matrix(self.position, self.scale, self.rotation),
            "opacity": self.brush.opacity,
            "path": {
                **self.brush.to_portable(),
                "shape": path_name,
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
class Transform:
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


SceneItem = Track | TextDraw | PathDraw | Transform | Group | Mapping[str, object]


class PreparedScene:
    """Retained native scene for fast multi-window Hook or resource exports.

    Create one with `Scene.prepare()` and close it or use it as a context manager.
    """

    def __init__(
        self,
        payload: bytes,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> None:
        self._draws = _core.PreparedDraws(payload, _encode_faces(fonts))

    def export_hook(
        self,
        *,
        start: float | None = None,
        end: float | None = None,
        fps: float | None = None,
        max_bytes: int | None = None,
        overlay: bool | None = None,
    ) -> bytes:
        """Compile an independently playable standalone Hook for the given time window."""
        opts: dict[str, object] = {}
        if start is not None:
            opts["start"] = start
        if end is not None:
            opts["end"] = end
        if fps is not None:
            opts["sourceFps"] = fps
        if max_bytes is not None:
            opts["maxBytes"] = max_bytes
        if overlay is not None:
            opts["overlay"] = overlay
        return self._draws.compile(opts, resources=False)

    def export_resources(
        self,
        directory: str | Path,
        *,
        start: float | None = None,
        end: float | None = None,
        fps: float | None = None,
    ) -> Path:
        """Write shader, textures, and metadata for this window to a new directory."""
        opts: dict[str, object] = {}
        if start is not None:
            opts["start"] = start
        if end is not None:
            opts["end"] = end
        if fps is not None:
            opts["sourceFps"] = fps
        packed = self._draws.compile(opts, resources=True)
        dest = Path(directory)
        write_packed_resources(dest, packed)
        return dest

    def close(self) -> None:
        """Release retained native resources."""
        self._draws.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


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
        reconcile_tracks: bool = True,
    ) -> None:
        self.width = width
        self.height = height
        self.start = start
        self.end = end
        self.fps = fps
        self.overlay = overlay
        self.reconcile_tracks = reconcile_tracks
        self._items: list[SceneItem] = []
        self._materials: dict[str, ShaderPaint] = {}
        self._motions: dict[str, ShaderMotion] = {}
        self._paths: dict[str, VectorPath] = {}

    def add(self, *items: SceneItem) -> Self:
        """Append tracks, text draws, path draws, transforms, or groups in painter order."""
        self._items.extend(items)
        return self

    def morph_lines(self, outgoing: str, incoming: str) -> Self:
        """Morph between two lyric line IDs in their measured display gap.

        Add the tracks first. Each ID must identify one line in the scene.
        Body and ruby use the outgoing sung and incoming waiting appearances.
        """
        return self.add({"lyricTransform": {"source": outgoing, "target": incoming}})

    def register_material(self, paint: ShaderPaint) -> Self:
        """Register a custom WGSL ShaderPaint program by name."""
        self._materials[paint.name] = paint
        return self

    def register_motion(self, motion: ShaderMotion) -> Self:
        """Register a custom WGSL ShaderMotion program by name."""
        self._motions[motion.name] = motion
        return self

    def register_path(self, name: str, path: VectorPath) -> Self:
        """Register a named VectorPath for reuse across PathDraw entries."""
        self._paths[name] = path
        return self

    def layout(
        self,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> dict[str, object]:
        """Measure the top-level Track objects in this scene.

        Returns row positions, display windows and cross-track conflicts. Set
        include_targets=True on a track to request syllable and glyph positions.
        """
        tracks = [item.to_portable(width=self.width, height=self.height)
                  for item in self._items if isinstance(item, Track)]
        if not tracks:
            return {"tracks": [], "conflicts": []}
        return layout_tracks(tracks, fonts=fonts)

    def to_portable(self, *, max_bytes: int | None = None) -> dict[str, object]:
        """Serialize the entire Scene into a single portable_scene dictionary."""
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

        def encode_item(item: SceneItem) -> dict[str, object]:
            if isinstance(item, Track):
                return {"track": item.to_portable(width=self.width, height=self.height)}
            if isinstance(item, TextDraw):
                return item.to_portable()
            if isinstance(item, PathDraw):
                return item.to_portable(path_name(item.shape))
            if isinstance(item, Transform):
                return item.to_portable(path_name(item.source), path_name(item.target))
            if isinstance(item, Group):
                grp: dict[str, object] = {
                    "base": {
                        "position": item.position.to_list(),
                        "scale": item.scale.to_list(),
                        "rotation": item.rotation,
                        "opacity": item.opacity,
                    },
                    "draws": [encode_item(child) for child in item.draws],
                }
                if item.start is not None:
                    grp["first"] = item.start
                if item.end is not None:
                    grp["stop"] = item.end
                if item.motion is not None:
                    grp["motion"] = item.motion.to_portable()
                return {"group": grp}
            return dict(item)

        draws = [encode_item(item) for item in self._items]
        payload: dict[str, object] = {
            "width": self.width,
            "height": self.height,
            "start": self.start,
            "sourceFps": self.fps,
            "overlay": self.overlay,
            "reconcileTracks": self.reconcile_tracks,
            "draws": draws,
        }
        if self.end is not None:
            payload["end"] = self.end
        if max_bytes is not None:
            payload["maxBytes"] = max_bytes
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
        return payload

    def material_inputs(
        self,
    ) -> dict[str, float | Color | tuple[float, float] | tuple[float, float, float]]:
        """Collect all declared live `PaintInput` defaults referenced in this Scene."""
        inputs: dict[
            str, float | Color | tuple[float, float] | tuple[float, float, float]
        ] = {}

        def scan_clips(clips: Sequence[MaterialClip]) -> None:
            for clip in clips:
                for arg in clip.arguments:
                    if isinstance(arg, PaintInput):
                        inputs.setdefault(arg.name, arg.value)

        def scan_item(item: SceneItem) -> None:
            if isinstance(item, (TextDraw, PathDraw)):
                scan_clips(item.materials)
            elif isinstance(item, Track):
                for effect in item.effects:
                    if effect.material is not None:
                        scan_clips((effect.material,))
                    scan_clips(tuple(piece.mask for piece in effect.fragments))
            elif isinstance(item, Group):
                for child in item.draws:
                    scan_item(child)

        for item in self._items:
            scan_item(item)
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
        raw_payload = self.to_portable(max_bytes=max_bytes)
        payload = cast(
            dict[str, object],
            json.loads(
                json.dumps(
                    raw_payload,
                    ensure_ascii=False,
                    allow_nan=False,
                    default=_json_default,
                )
            ),
        )
        caller_fonts: list[FontSource] = []
        for item in fonts:
            if isinstance(item, FontSource):
                caller_fonts.append(item)
            elif isinstance(item, bytes):
                caller_fonts.append(FontSource(item, 0))
            else:
                caller_fonts.append(FontSource(item[0], item[1]))
        caller_count = len(caller_fonts)
        resolved: list[FontSource] = list(caller_fonts)
        dedup: dict[tuple[str | bytes, int], int] = {}

        def add_face(family: str, bold: bool, italic: bool, cp: int) -> int:
            data, index, path_str = _core.system_face_bytes(
                family, bold=bold, italic=italic, codepoint=cp
            )
            key: tuple[str | bytes, int] = (
                path_str if path_str is not None else data[:64] + bytes([len(data) & 0xFF]),
                index,
            )
            if path_str is None:
                key = (data, index)
            existing = dedup.get(key)
            if existing is not None:
                return existing
            idx = len(resolved)
            resolved.append(FontSource(data, index))
            dedup[key] = idx
            return idx

        def resolve_stack(family: str, bold: bool, italic: bool, text: str) -> list[int]:
            indices = [add_face(family, bold, italic, 0)]
            cps = sorted({ord(ch) for ch in text if ord(ch) >= 0x20})
            if cps:
                selectors = _core.system_fallbacks(family, cps, bold=bold, italic=italic)
                seen_sel: set[int] = {0}
                for sel in selectors:
                    if sel not in seen_sel:
                        seen_sel.add(sel)
                        idx = add_face(family, bold, italic, sel)
                        if idx not in indices:
                            indices.append(idx)
            return indices

        def extract_source_text_and_family(source: object) -> tuple[str, str]:
            chars: list[str] = []
            ass_family = ""

            def scan_ass(ass: str) -> None:
                nonlocal ass_family
                in_styles = False
                in_events = False
                font_col = 1
                text_col = 9
                for raw_line in ass.splitlines():
                    line = raw_line.strip()
                    if line.startswith("[") and line.endswith("]"):
                        low = line.lower()
                        in_styles = low in {"[v4+ styles]", "[v4 styles]"}
                        in_events = low == "[events]"
                        continue
                    if in_styles:
                        if line.startswith("Format:"):
                            cols = [c.strip().lower() for c in line[7:].split(",")]
                            if "fontname" in cols:
                                font_col = cols.index("fontname")
                        elif not ass_family and line.startswith("Style:"):
                            parts = line[6:].split(",")
                            if font_col < len(parts):
                                ass_family = parts[font_col].strip()
                    elif in_events:
                        if line.startswith("Format:"):
                            cols = [c.strip().lower() for c in line[7:].split(",")]
                            if "text" in cols:
                                text_col = cols.index("text")
                        elif line.startswith(("Dialogue:", "Comment:")):
                            body = line.split(":", 1)[1]
                            parts = body.split(",", text_col)
                            if len(parts) > text_col:
                                chars.append(parts[text_col])

            if isinstance(source, str):
                scan_ass(source)
            elif isinstance(source, dict):
                if isinstance(source.get("ass"), str):
                    scan_ass(source["ass"])
                lines = source.get("lines")
                if isinstance(lines, list):
                    for line in lines:
                        if not isinstance(line, dict):
                            continue
                        if isinstance(line.get("text"), str):
                            chars.append(line["text"])
                        units = line.get("units")
                        if isinstance(units, list):
                            for unit in units:
                                if not isinstance(unit, dict):
                                    continue
                                segs = unit.get("segments")
                                if isinstance(segs, list):
                                    for seg in segs:
                                        if isinstance(seg, dict) and isinstance(
                                            seg.get("reading"), str
                                        ):
                                            chars.append(seg["reading"])
            return "".join(chars), ass_family or "sans-serif"

        def font_spec_parts(spec: object) -> tuple[str, bool | None, bool | None]:
            if isinstance(spec, str):
                return spec, None, None
            if isinstance(spec, dict):
                fam = spec.get("family")
                bold = spec.get("bold")
                italic = spec.get("italic")
                return (
                    fam if isinstance(fam, str) else "",
                    bold if isinstance(bold, bool) else None,
                    italic if isinstance(italic, bool) else None,
                )
            return "", None, None

        def walk_draws(entries: object) -> None:
            if not isinstance(entries, list):
                return
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if isinstance(entry.get("track"), dict):
                    track = entry["track"]
                    need_body = "fonts" not in track and (
                        "font" in track or caller_count == 0
                    )
                    need_ruby = not track.get("rubyFonts") and "rubyFont" in track
                    if need_body or need_ruby:
                        text, ass_fam = extract_source_text_and_family(track.get("source"))
                        layout = track.get("layout")
                        layout_bold = (
                            bool(layout.get("bold", False))
                            if isinstance(layout, dict)
                            else False
                        )
                        layout_italic = (
                            bool(layout.get("italic", False))
                            if isinstance(layout, dict)
                            else False
                        )
                        if need_body:
                            fam, b, it = font_spec_parts(track.get("font"))
                            track["fonts"] = resolve_stack(
                                fam or ass_fam,
                                layout_bold if b is None else b,
                                layout_italic if it is None else it,
                                text,
                            )
                        if need_ruby:
                            fam, b, it = font_spec_parts(track.get("rubyFont"))
                            ruby_style = (
                                layout.get("rubyStyle")
                                if isinstance(layout, dict)
                                else None
                            )
                            rb = (
                                b
                                if b is not None
                                else (
                                    bool(ruby_style.get("bold", layout_bold))
                                    if isinstance(ruby_style, dict)
                                    else layout_bold
                                )
                            )
                            ri = (
                                it
                                if it is not None
                                else (
                                    bool(ruby_style.get("italic", layout_italic))
                                    if isinstance(ruby_style, dict)
                                    else layout_italic
                                )
                            )
                            track["rubyFonts"] = resolve_stack(
                                fam or ass_fam, rb, ri, text
                            )
                elif isinstance(entry.get("group"), dict):
                    walk_draws(entry["group"].get("draws"))
                elif isinstance(entry.get("text"), dict):
                    text_obj = entry["text"]
                    if "fonts" not in text_obj and (
                        "font" in text_obj or caller_count == 0
                    ):
                        fam = text_obj.get("font")
                        val = text_obj.get("value")
                        text_obj["fonts"] = resolve_stack(
                            fam if isinstance(fam, str) and fam else "sans-serif",
                            bool(text_obj.get("bold", False)),
                            bool(text_obj.get("italic", False)),
                            val if isinstance(val, str) else "",
                        )

        walk_draws(payload.get("draws"))
        return payload, resolved

    def compile_hook(
        self,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
        max_bytes: int | None = None,
    ) -> bytes:
        """Compile this Scene into standalone libplacebo Hook bytes."""
        packed = _pack_scene_json(self.to_portable(max_bytes=max_bytes))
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
        data = self.compile_hook(fonts=fonts, max_bytes=max_bytes)
        dest.write_bytes(data)
        return dest

    def export_resources(
        self,
        directory: str | Path,
        *,
        fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    ) -> Path:
        """Export shader, textures, and metadata to a new directory for preview/debugging."""
        packed_scene = _pack_scene_json(self.to_portable())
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
        packed = _pack_scene_json(self.to_portable())
        return PreparedScene(packed, fonts=fonts)


def layout_tracks(
    tracks: Sequence[Track | Mapping[str, object]],
    *,
    fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
) -> dict[str, object]:
    """Measure and lay out one or more lyric tracks together in Rust."""
    encoded = [
        track.to_portable() if isinstance(track, Track) else dict(track)
        for track in tracks
    ]
    data = json.dumps(
        encoded,
        ensure_ascii=False,
        allow_nan=False,
        default=_json_default,
        separators=(",", ":"),
    ).encode("utf-8")
    return _core.layout_tracks(data, _encode_faces(fonts))


def compile_hook(
    scene: Scene | Mapping[str, object],
    *,
    fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    max_bytes: int | None = None,
) -> bytes:
    """Compile a Scene or raw portable_scene mapping directly into Hook bytes."""
    if isinstance(scene, Scene):
        return scene.compile_hook(fonts=fonts, max_bytes=max_bytes)
    payload = dict(scene)
    if max_bytes is not None:
        payload["maxBytes"] = max_bytes
    return _core.export_draws(_pack_scene_json(payload), _encode_faces(fonts), resources=False)


def wasm_assets_dir() -> Path:
    """Return the directory containing the bundled `kara_core.wasm` and `wrapper.mjs`.

    Prefers the packaged `kara_templater/wasm/` directory installed with the wheel,
    falling back to `build/wasm/` in a source checkout built with `tools.build_wasm`.
    """
    pkg_wasm = Path(__file__).resolve().parent / "wasm"
    if (pkg_wasm / "kara_core.wasm").is_file() and (pkg_wasm / "wrapper.mjs").is_file():
        return pkg_wasm
    repo_wasm = Path(__file__).resolve().parent.parent / "build" / "wasm"
    if (repo_wasm / "kara_core.wasm").is_file() and (repo_wasm / "wrapper.mjs").is_file():
        return repo_wasm
    raise FileNotFoundError(
        "Bundled WebAssembly assets (kara_core.wasm, wrapper.mjs) not found in "
        f"{pkg_wasm}. Rebuild with `python setup.py build_ext --inplace` or "
        "`python -m tools.build_wasm`."
    )
