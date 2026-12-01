"""Single-path declarative Scene, custom draws, PreparedScene, and Hook compilation."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from struct import pack
from typing import Self

from . import _core
from .fonts import FontSource
from .motion import Motion, ShaderMotion
from .output.hook.resources import write_packed_resources
from .paint import Brush, DrawGradient, MaterialClip, ShaderPaint
from .path import VectorPath
from .track import Track
from .types import LengthExpr, TimeExpr, Vec2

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
class Group:
    """Painter-order group applying a shared transform, opacity, or motion to child draws."""

    draws: tuple[SceneItem, ...]
    position: Vec2 = Vec2()
    scale: Vec2 = Vec2(1.0, 1.0)
    rotation: float = 0.0
    opacity: float = 1.0
    start: float | None = None
    end: float | None = None
    motion: Motion | None = None


SceneItem = Track | TextDraw | PathDraw | Group | Mapping[str, object]


class PreparedScene:
    """Retained native scene for fast multi-window Hook or resource exports."""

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
        """Append tracks, text draws, path draws, or groups in painter order."""
        self._items.extend(items)
        return self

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
        """Run Rust layout_tracks on all Track entries in this Scene.

        Returns exact placed line/syllable/glyph coordinates, display windows,
        and cross-track conflicts so callers can generate custom PathDraw or
        TextDraw decorations on the same pipeline.
        """
        tracks = [item for item in self._items if isinstance(item, Track)]
        if not tracks:
            return {"tracks": [], "conflicts": []}
        return layout_tracks(tracks, fonts=fonts)

    def to_portable(self, *, max_bytes: int | None = None) -> dict[str, object]:
        """Serialize the entire Scene into a single portable_scene dictionary."""
        paths_map: dict[str, object] = {
            name: path.to_portable() for name, path in self._paths.items()
        }
        auto_id = 0

        def encode_item(item: SceneItem) -> dict[str, object]:
            nonlocal auto_id
            if isinstance(item, Track):
                return {"track": item.to_portable()}
            if isinstance(item, TextDraw):
                return item.to_portable()
            if isinstance(item, PathDraw):
                if isinstance(item.shape, str):
                    name = item.shape
                else:
                    name = f"__path_{auto_id}"
                    auto_id += 1
                    paths_map[name] = item.shape.to_portable()
                return item.to_portable(name)
            if isinstance(item, Group):
                grp: dict[str, object] = {
                    "transform": _affine_matrix(item.position, item.scale, item.rotation),
                    "opacity": item.opacity,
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
