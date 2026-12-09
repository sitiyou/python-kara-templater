"""Compile portable scenes and retain native data for windowed exports."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from struct import pack
from typing import Self

import kara_templater

from . import _core
from .fonts import FontSource

try:
    import orjson
except ImportError:  # pragma: no cover
    orjson = None


def _font_sources(
    fonts: Sequence[FontSource | bytes | tuple[bytes, int]],
) -> list[FontSource]:
    sources = []
    for item in fonts:
        if isinstance(item, FontSource):
            sources.append(item)
        elif isinstance(item, bytes):
            sources.append(FontSource(item))
        else:
            sources.append(FontSource(*item))
    return sources


def _encode_faces(
    fonts: Sequence[FontSource | bytes | tuple[bytes, int]],
) -> tuple[_core.FontFace, ...]:
    return tuple(_core.FontFace(source.data, source.index) for source in _font_sources(fonts))


def _json_default(value: object) -> object:
    from .types import LengthExpr

    if isinstance(value, LengthExpr):
        return value.to_portable()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _scene_json(payload: Mapping[str, object]) -> bytes:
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
    return header


def _pack_scene_json(payload: Mapping[str, object]) -> bytes:
    header = _scene_json(payload)
    return pack("<I", len(header)) + header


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
        from .output.hook.resources import write_packed_resources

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


def compile_hook(
    scene: kara_templater.Scene | Mapping[str, object],
    *,
    fonts: Sequence[FontSource | bytes | tuple[bytes, int]] = (),
    max_bytes: int | None = None,
) -> bytes:
    """Compile a Scene or raw portable_scene mapping directly into Hook bytes."""
    if not isinstance(scene, Mapping):
        if not isinstance(scene, kara_templater.Scene):
            raise TypeError("expected a Scene or portable scene mapping")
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
