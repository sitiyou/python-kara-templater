"""Thin ctypes bridge to the single-path native kara-core library."""

from __future__ import annotations

import ctypes
import json
import os
import sys
import warnings
from collections.abc import Sequence
from pathlib import Path
from struct import pack, unpack_from
from typing import cast

try:
    import orjson
except ImportError:  # pragma: no cover
    orjson = None


def _library_name() -> str:
    if sys.platform == "win32":
        return "kara_core.dll"
    if sys.platform == "darwin":
        return "libkara_core.dylib"
    return "libkara_core.so"


def _load_library() -> ctypes.CDLL:
    here = Path(__file__).resolve().parent
    path = here / _library_name()
    if not path.is_file():
        raise RuntimeError(
            f"native library not found at {path}; build with `python setup.py build_ext --inplace`"
        )
    return ctypes.CDLL(str(path))


_lib = _load_library()
_ptr = ctypes.c_void_p
_size = ctypes.c_size_t
_size_p = ctypes.POINTER(_size)
_u32 = ctypes.c_uint32

_lib.kara_free_bytes.argtypes = [_ptr, _size]
_lib.kara_free_bytes.restype = None

_lib.kara_font_new.argtypes = [ctypes.c_char_p, _size, _u32]
_lib.kara_font_new.restype = _ptr

_lib.kara_font_text_path.argtypes = [
    ctypes.POINTER(_ptr), _size, ctypes.c_char_p, _size, ctypes.POINTER(ctypes.c_double),
    _u32, _u32, _u32, _size_p,
]
_lib.kara_font_text_path.restype = _ptr

_lib.kara_font_free.argtypes = [_ptr]
_lib.kara_font_free.restype = None

_lib.kara_system_add_font.argtypes = [ctypes.c_char_p, _size, _size_p]
_lib.kara_system_add_font.restype = _ptr

_lib.kara_system_primary_face.argtypes = [
    ctypes.c_char_p,
    _size,
    _u32,
    _u32,
    _u32,
    _size_p,
]
_lib.kara_system_primary_face.restype = _ptr

_lib.kara_system_fallbacks.argtypes = [
    ctypes.c_char_p,
    _size,
    _u32,
    _u32,
    ctypes.POINTER(_u32),
    _size,
    _size_p,
]
_lib.kara_system_fallbacks.restype = _ptr

_lib.kara_document.argtypes = [ctypes.c_char_p, _size, _size_p]
_lib.kara_document.restype = _ptr

_lib.kara_export_draws.argtypes = [
    ctypes.c_char_p,
    _size,
    _size_p,
    ctypes.POINTER(_ptr),
    _size,
]
_lib.kara_export_draws.restype = _ptr
_lib.kara_export_draws_file.argtypes = [*_lib.kara_export_draws.argtypes, _size]
_lib.kara_export_draws_file.restype = _ptr

_lib.kara_scene_resources.argtypes = [
    ctypes.c_char_p,
    _size,
    _size_p,
    ctypes.POINTER(_ptr),
    _size,
]
_lib.kara_scene_resources.restype = _ptr

_lib.kara_prepare_draws.argtypes = [
    ctypes.c_char_p,
    _size,
    _size_p,
    ctypes.POINTER(_ptr),
    _size,
    ctypes.POINTER(_ptr),
]
_lib.kara_prepare_draws.restype = _ptr

_lib.kara_compile_prepared.argtypes = [
    ctypes.c_char_p,
    _size,
    _size_p,
    _ptr,
    _u32,
]
_lib.kara_compile_prepared.restype = _ptr

_lib.kara_free_scene.argtypes = [_ptr]
_lib.kara_free_scene.restype = None

_lib.kara_layout_tracks.argtypes = [
    ctypes.c_char_p,
    _size,
    _size_p,
    ctypes.POINTER(_ptr),
    _size,
]
_lib.kara_layout_tracks.restype = _ptr

_lib.kara_translate.argtypes = [ctypes.c_char_p, _size, _size_p]
_lib.kara_translate.restype = _ptr


def _loads(data: bytes) -> object:
    if orjson is not None:
        return orjson.loads(data)
    return json.loads(data)


def _take_bytes(ptr: int | None, length: int) -> bytes:
    if not ptr:
        raise RuntimeError("native core returned a null buffer")
    try:
        if not length:
            raise RuntimeError("native core returned an empty response")
        status = ctypes.c_ubyte.from_address(ptr).value
        body, size = ptr + 1, length - 1
        if status == 0:
            return ctypes.string_at(body, size)
        if status == 2 and size >= 4:
            (warning_size,) = unpack_from("<I", ctypes.string_at(body + size - 4, 4))
            payload_size = size - 4 - warning_size
            if payload_size >= 0:
                warning = ctypes.string_at(body + payload_size, warning_size).decode("utf-8")
                warnings.warn(warning, RuntimeWarning, stacklevel=3)
                return ctypes.string_at(body, payload_size)
            raise RuntimeError("native core returned an invalid advisory")
        if status == 4 and size >= 4:
            (code,) = unpack_from("<i", ctypes.string_at(body, 4))
            raise OSError(code, os.strerror(code) if code > 0 else "I/O error")
        message = ctypes.string_at(body, size).decode("utf-8", errors="replace")
        raise ValueError(message or f"native error {status}")
    finally:
        _lib.kara_free_bytes(ptr, length)


class FontFace:
    """Pinned OpenType face handle owned by Python until closed or garbage-collected."""

    def __init__(self, data: bytes, index: int = 0) -> None:
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("font data must be bytes")
        if type(index) is not int or not 0 <= index <= 0xFFFFFFFF:
            raise ValueError("font collection index must be a 32-bit unsigned integer")
        self._data = bytes(data)
        handle = _lib.kara_font_new(self._data, len(self._data), index)
        if not handle:
            raise ValueError("invalid or unsupported OpenType font data")
        self._handle: int | None = int(handle)

    @property
    def handle(self) -> int:
        if self._handle is None:
            raise ValueError("font face is closed")
        return self._handle

    def close(self) -> None:
        if self._handle is not None:
            _lib.kara_font_free(self._handle)
            self._handle = None

    def __del__(self) -> None:
        self.close()


def _face_array(faces: Sequence[FontFace]) -> tuple[ctypes.Array[ctypes.c_void_p] | None, int]:
    if not faces:
        return None, 0
    arr = (_ptr * len(faces))(*(face.handle for face in faces))
    return arr, len(faces)


def text_outline(face: FontFace, text: str, size: float) -> bytes:
    """Return the centered outline of a shaped run in the native path format."""
    raw = text.encode("utf-8")
    faces, count = _face_array((face,))
    options = (ctypes.c_double * 6)(size, 100, 100, 0, 0, 0)
    length = _size()
    ptr = _lib.kara_font_text_path(
        faces, count, raw, len(raw), options, 0, 5, 65536, ctypes.byref(length)
    )
    packet = _take_bytes(ptr, length.value)
    if not packet:
        raise ValueError("font does not cover transform text")
    return packet[32:]


def system_add_font(data: bytes) -> str:
    """Register font bytes (TTF/OTF/TTC/WOFF1) in the desktop font registry."""
    out = _size(0)
    ptr = _lib.kara_system_add_font(data, len(data), ctypes.byref(out))
    return _take_bytes(ptr, out.value).decode("utf-8")


def system_primary_face(
    family: str, *, bold: bool = False, italic: bool = False, codepoint: int = 0
) -> dict[str, object]:
    """Resolve a desktop font face using the pure-Rust fontdb registry."""
    raw = family.encode("utf-8")
    out = _size(0)
    ptr = _lib.kara_system_primary_face(
        raw, len(raw), int(bold), int(italic), codepoint, ctypes.byref(out)
    )
    buf = _take_bytes(ptr, out.value)
    kind = buf[0]
    index, fam_len = unpack_from("<II", buf, 1)
    pos = 9
    fam = buf[pos : pos + fam_len].decode("utf-8")
    pos += fam_len
    (style_len,) = unpack_from("<I", buf, pos)
    pos += 4
    style = buf[pos : pos + style_len].decode("utf-8")
    pos += style_len
    (src_len,) = unpack_from("<I", buf, pos)
    pos += 4
    src_bytes = buf[pos : pos + src_len]
    result: dict[str, object] = {
        "registered": kind == 1,
        "family": fam,
        "style": style,
        "index": int(index),
    }
    if kind == 1:
        result["bytes_len"] = len(src_bytes)
    else:
        result["path"] = src_bytes.decode("utf-8")
    match = buf[pos + src_len :]
    if match:
        result["match"] = match.decode("ascii")
    return result


def system_face_bytes(
    family: str, *, bold: bool = False, italic: bool = False, codepoint: int = 0
) -> tuple[bytes, int, str | None]:
    """Resolve raw OpenType bytes and TTC face index for a desktop font face."""
    raw = family.encode("utf-8")
    out = _size(0)
    ptr = _lib.kara_system_primary_face(
        raw, len(raw), int(bold), int(italic), codepoint, ctypes.byref(out)
    )
    buf = _take_bytes(ptr, out.value)
    kind = buf[0]
    index, fam_len = unpack_from("<II", buf, 1)
    pos = 9 + fam_len
    (style_len,) = unpack_from("<I", buf, pos)
    pos += 4 + style_len
    (src_len,) = unpack_from("<I", buf, pos)
    pos += 4
    src_bytes = buf[pos : pos + src_len]
    if kind == 1:
        return src_bytes, int(index), None
    path_str = src_bytes.decode("utf-8")
    return Path(path_str).read_bytes(), int(index), path_str


def system_fallbacks(
    family: str,
    codepoints: Sequence[int],
    *,
    bold: bool = False,
    italic: bool = False,
) -> list[int]:
    """Return per-codepoint selector codepoints (0 = covered by primary face)."""
    if not codepoints:
        return []
    raw = family.encode("utf-8")
    arr = (_u32 * len(codepoints))(*codepoints)
    out = _size(0)
    ptr = _lib.kara_system_fallbacks(
        raw, len(raw), int(bold), int(italic), arr, len(codepoints), ctypes.byref(out)
    )
    buf = _take_bytes(ptr, out.value)
    count = len(codepoints)
    return list(unpack_from(f"<{count}I", buf, 0))


def parse_ass_document(text: str) -> dict[str, object]:
    """Parse an ASS document into typed metadata and record tuples."""
    raw = text.encode("utf-8")
    out = _size(0)
    ptr = _lib.kara_document(raw, len(raw), ctypes.byref(out))
    return cast(dict[str, object], _loads(_take_bytes(ptr, out.value)))


def export_draws(
    payload: bytes,
    faces: Sequence[FontFace] = (),
    *,
    resources: bool = False,
) -> bytes:
    """Compile a packed portable_scene payload into Hook bytes or packed resources."""
    arr, count = _face_array(faces)
    out = _size(0)
    fn = _lib.kara_scene_resources if resources else _lib.kara_export_draws
    ptr = fn(payload, len(payload), ctypes.byref(out), arr, count)
    return _take_bytes(ptr, out.value)

def write_draws(payload: bytes, faces: Sequence[FontFace], fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        fd = msvcrt.get_osfhandle(fd)
    arr, count = _face_array(faces)
    out = _size(0)
    ptr = _lib.kara_export_draws_file(payload, len(payload), ctypes.byref(out), arr, count, fd)
    _take_bytes(ptr, out.value)


def layout_tracks(payload: bytes, faces: Sequence[FontFace] = ()) -> dict[str, object]:
    """Measure and lay out one or more lyric tracks in Rust."""
    arr, count = _face_array(faces)
    out = _size(0)
    ptr = _lib.kara_layout_tracks(payload, len(payload), ctypes.byref(out), arr, count)
    return cast(dict[str, object], _loads(_take_bytes(ptr, out.value)))


def translate_wgsl(source: str, namespace: str = "kara_effect_user", entry: str = "shade") -> str:
    """Translate a WGSL shader module using Naga inside libkara_core."""
    parts = [s.encode("utf-8") for s in (source, namespace, entry)]
    packed = b"".join(pack("<I", len(p)) + p for p in parts)
    out = _size(0)
    ptr = _lib.kara_translate(packed, len(packed), ctypes.byref(out))
    return _take_bytes(ptr, out.value).decode("utf-8")


class PreparedDraws:
    """Retained expanded native scene for fast multi-window Hook compilation."""

    def __init__(self, payload: bytes, faces: Sequence[FontFace] = ()) -> None:
        self._handle: int | None = None
        arr, count = _face_array(faces)
        out = _size(0)
        handle = _ptr(0)
        ptr = _lib.kara_prepare_draws(
            payload, len(payload), ctypes.byref(out), arr, count, ctypes.byref(handle)
        )
        _take_bytes(ptr, out.value)
        if not handle.value:
            raise RuntimeError("kara_prepare_draws succeeded without returning a scene handle")
        self._handle = int(handle.value)

    def compile(self, options: dict[str, object], *, resources: bool = False) -> bytes:
        if self._handle is None:
            raise ValueError("prepared scene is closed")
        raw = json.dumps(options, separators=(",", ":")).encode("utf-8")
        out = _size(0)
        ptr = _lib.kara_compile_prepared(
            raw, len(raw), ctypes.byref(out), self._handle, int(resources)
        )
        return _take_bytes(ptr, out.value)

    def close(self) -> None:
        if self._handle is not None:
            _lib.kara_free_scene(self._handle)
            self._handle = None

    def __del__(self) -> None:
        self.close()
