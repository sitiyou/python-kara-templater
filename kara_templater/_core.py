"""Native bindings to the Rust scene, lyric and Hook compiler."""

from __future__ import annotations

import ctypes
import json
import os
import sys
from array import array
from collections.abc import Callable, Iterable, Iterator
from functools import cached_property, lru_cache
from pathlib import Path
from struct import Struct, iter_unpack, pack, unpack, unpack_from
from threading import Lock
from typing import TYPE_CHECKING, Any, Literal, TypedDict, cast
from weakref import finalize

from .geometry import (
    Affine2D,
    Contour,
    CubicSegment,
    LineSegment,
    Segment2D,
    Vec2,
    VectorPath,
)

if TYPE_CHECKING:
    from .document_text import DocumentText

try:
    import orjson as _orjson
except ImportError:
    _orjson = None


def _dumps(value: object) -> bytes:
    if _orjson is not None:
        try:
            return _orjson.dumps(value)
        except (TypeError, ValueError):
            pass
    return json.dumps(value, separators=(",", ":")).encode()


def _loads(data: bytes | str) -> Any:  # noqa: ANN401
    if _orjson is not None:
        try:
            return _orjson.loads(data)
        except ValueError:
            pass
    return json.loads(data)


_name = {"win32": "kara_core.dll", "darwin": "libkara_core.dylib"}.get(sys.platform, "libkara_core.so")
_lib = ctypes.CDLL(str(Path(__file__).with_name(_name)))
_ptr = ctypes.c_void_p
_size = ctypes.c_size_t
_uint = ctypes.c_uint32
_double = ctypes.c_double
_lib.kara_mix_rgb.argtypes = [_uint, _uint, _double]
_lib.kara_mix_rgb.restype = _uint
_lib.kara_sample_ramp.argtypes = [ctypes.c_char_p, _size, _double]
_lib.kara_sample_ramp.restype = ctypes.c_int
_RGB_STOP = Struct("<dI")


def mix_rgb(a: int, b: int, progress: float) -> int:
    return int(_lib.kara_mix_rgb(a, b, progress))


def sample_ramp(stops: Iterable[tuple[float, int]], position: float) -> int:
    data = b"".join(_RGB_STOP.pack(t, c) for t, c in stops)
    value = int(_lib.kara_sample_ramp(data, len(data), position))
    if value < 0:
        raise ValueError("a color ramp needs at least two strictly ordered stops and a finite position")
    return value


_lib.kara_schedule.argtypes = [_ptr, _ptr, _size, _uint, _uint, _uint, _double]
_lib.kara_schedule.restype = _size
_lib.kara_lane_distances.argtypes = [_ptr, _ptr, _size, _double, _double]
_lib.kara_lane_distances.restype = None


_lib.kara_line_origins.argtypes = [_ptr, _size, _double, _double, _double, _ptr]
_lib.kara_line_origins.restype = None


def line_origins(items: array[float], origin: Vec2, width: float) -> Iterator[tuple[float, float]]:
    count = len(items) // 6
    output = array("d", [0.]) * (2 * count)
    _lib.kara_line_origins(items.buffer_info()[0], count, origin.x, origin.y, width, output.buffer_info()[0])
    return zip(output[::2], output[1::2], strict=True)


def schedule(
    lines: array[float], rows: int, available: bool, reset_on_lead: bool, reset_after: float,
) -> tuple[array[float], int]:
    count = len(lines) // 10
    assert lines.typecode == "d" and count * 10 == len(lines)
    output = array("d", [0.0]) * (count * 5)
    # At most one new lane can be occupied per line.
    failed = _lib.kara_schedule(
        lines.buffer_info()[0], output.buffer_info()[0], count, min(rows, count + 1),
        available, reset_on_lead, reset_after,
    )
    return output, int(failed)


def lane_distances(lines: array[float], body: float, clearance: float) -> array[float]:
    count = len(lines) // 4
    assert lines.typecode == "d" and count * 4 == len(lines)
    output = array("d", [0.0]) * count
    _lib.kara_lane_distances(lines.buffer_info()[0], output.buffer_info()[0], count, body, clearance)
    return output


_lib.kara_scene_index.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint, _uint, _uint, _double, _double]
_lib.kara_scene_index.restype = _ptr
_lib.kara_free_bytes.argtypes = [_ptr, _size]
_lib.kara_free_bytes.restype = None


_lib.kara_plane_coverage.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_plane_coverage.restype = _ptr


def plane_coverage(payload: bytes) -> bytes:
    length = _size()
    ptr = _lib.kara_plane_coverage(payload, len(payload), ctypes.byref(length))
    if not ptr:
        raise ValueError("invalid Hook plane geometry")
    try:
        return ctypes.string_at(ptr, length.value)
    finally:
        _lib.kara_free_bytes(ptr, length.value)


_lib.kara_draw_batches.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint]
_lib.kara_draw_batches.restype = _ptr


def draw_batches(payload: bytes, *, bind: bool = False) -> bytes:
    length = _size()
    ptr = _lib.kara_draw_batches(payload, len(payload), ctypes.byref(length), bind)
    if not ptr:
        raise ValueError("invalid Hook draw batches")
    try:
        return ctypes.string_at(ptr, length.value)
    finally:
        _lib.kara_free_bytes(ptr, length.value)


_lib.kara_relocate.argtypes = [_ptr, _size, _ptr, _size, _ptr, _size, _uint, _uint]
_lib.kara_relocate.restype = ctypes.c_int


def relocate(values: array[float], sites: Iterable[int], kind: int, *, base: int = 0,
             mapping: Iterable[int] = ()) -> None:
    offsets = array("I", sites)
    if not offsets:
        return
    lookup = array("I", mapping)
    assert values.typecode == "f"
    if _lib.kara_relocate(*values.buffer_info(), *offsets.buffer_info(), *lookup.buffer_info(), base, kind):
        raise ValueError("invalid Hook record relocation")


def hook_tile_index(
    groups: list[tuple[int, bytes]], width: int, height: int, offset: int, start: float, stop: float,
) -> tuple[bytes, int, tuple[float, int, int, int, int] | None]:
    payload = bytearray()
    for relocation, spans in groups:
        payload.extend(pack("<iI", relocation, len(spans)))
        payload.extend(spans)
    length = _size()
    ptr = _lib.kara_scene_index(bytes(payload), len(payload), ctypes.byref(length), width, height, offset, start, stop)
    try:
        root = int.from_bytes(ctypes.string_at(ptr, 4), "little", signed=True)
        if root == -1:
            time, tile, owner, count, limit = unpack("<diiqq", ctypes.string_at(ptr + 4, 32))
            return b"", -1, (float(time), int(tile), int(owner), int(count), int(limit))
        data = ctypes.string_at(ptr + 4, length.value - 4)
        if root < 0:
            raise ValueError(data.decode())
        return data, root, None
    finally:
        _lib.kara_free_bytes(ptr, length.value)


_lib.kara_text_bounds.argtypes = [_ptr, _size, _ptr, _size, _size, _uint, _ptr]
_lib.kara_text_bounds.restype = None


def text_bounds(cells: array[float], requests: array[float], length: int, flags: int) -> array[float]:
    count = len(requests) // 8
    assert cells.typecode == requests.typecode == "d" and len(cells) % 13 == 0 and len(requests) == 8 * count
    out = array("d", [0.]) * (count * 5)
    _lib.kara_text_bounds(cells.buffer_info()[0], len(cells) // 13, requests.buffer_info()[0],
                          count, length, flags, out.buffer_info()[0])
    return out


type TextRangePlan = tuple[tuple[int, ...], array[float]]

_lib.kara_prepare_text_range.argtypes = [_ptr, _size, _size, _double, _double, _ptr]
_lib.kara_prepare_text_range.restype = ctypes.c_ssize_t
_lib.kara_posed_text_bounds.argtypes = [_ptr, _ptr, _size, _ptr]
_lib.kara_posed_text_bounds.restype = ctypes.c_int


def prepare_text_range(cells: array[float], length: int, start: int, end: int) -> TextRangePlan | None:
    if not 0 <= start < end <= length:
        raise ValueError("text range must be a nonempty interval within the source")
    records = array("d", [0.]) * (len(cells) // 2)
    n = _lib.kara_prepare_text_range(cells.buffer_info()[0], len(cells) // 8, length, start, end,
                                     records.buffer_info()[0])
    if n == -2:
        return None
    if n < 0:
        raise ValueError("invalid measured glyph range")
    del records[n * 4:]
    return tuple(map(int, records[::4])), records


def posed_text_bounds(plan: TextRangePlan, transform: Callable[[int], Affine2D]) -> tuple[float, float, float, float]:
    indices, cells = plan
    matrices = array("d")
    for i in indices:
        m = transform(i)
        matrices.extend((m.a, m.b, m.c, m.d, m.tx, m.ty))
    result = array("d", [0.]) * 4
    if not _lib.kara_posed_text_bounds(cells.buffer_info()[0], matrices.buffer_info()[0], len(indices),
                                       result.buffer_info()[0]):
        raise ValueError("geometry and animation values must be finite")
    return result[0], result[1], result[2], result[3]


_lib.kara_arrival_region.argtypes = [_ptr, _size, _size, _size, _size, _size, _ptr, _uint, _ptr]
_lib.kara_arrival_region.restype = ctypes.c_int


def arrival_region(cells: array[float], length: int, first: int, stop: int, index: int,
                   axes: tuple[float, float, float, float], flags: int) -> tuple[float, float] | None:
    values = (ctypes.c_double * 4)(*axes)
    result = (ctypes.c_double * 2)()
    assert cells.typecode == "d" and len(cells) % 13 == 0
    status = _lib.kara_arrival_region(cells.buffer_info()[0], len(cells) // 13, length, first, stop, index,
                                      values, flags, result)
    if status < 0:
        raise ValueError("non-monotone character positions cannot define arrival")
    return (float(result[0]), float(result[1])) if status else None


_lib.kara_scatter_travel.argtypes = [_ptr, _uint, _double]
_lib.kara_scatter_travel.restype = None


def scatter_travel(seed: int, em: float) -> tuple[Vec2, float]:
    result = (_double * 3)()
    _lib.kara_scatter_travel(result, seed & 0xFFFFFFFF, em)
    return Vec2(result[0], result[1]), float(result[2])


_lib.kara_slide_offset.argtypes = [_ptr, _uint, _double, _double, _uint]
_lib.kara_slide_offset.restype = _uint


def slide_offset(kind: int, em: float, spread: float, entering: bool) -> Vec2:
    xy = (_double * 2)()
    if not _lib.kara_slide_offset(xy, kind, em, spread, entering):
        raise ValueError("invalid slide parameters")
    return Vec2(*xy)


_lib.kara_note_pulses.argtypes = [_ptr, _size, _uint, _ptr]
_lib.kara_note_pulses.restype = None


def note_pulses(notes: tuple[tuple[float, float], ...], zoom: bool) -> list[tuple[float, float, float]]:
    src = array("d", (v for note in notes for v in note))
    result = array("d", [0.]) * (len(notes) * 3)
    _lib.kara_note_pulses(src.buffer_info()[0], len(notes), zoom, result.buffer_info()[0])
    return list(zip(result[::3], result[1::3], result[2::3], strict=True))



_lib.kara_arrival_clocks.argtypes = [ctypes.c_double, ctypes.c_double, _ptr, _size, _ptr]
_lib.kara_arrival_clocks.restype = None


def arrival_clocks(left: float, right: float, passes: Iterable[tuple[float, float, float, float]]) -> tuple[
    float | None, float | None, float | None
]:
    data = array("d", (v for span in passes for v in span))
    result = (ctypes.c_double * 3)()
    _lib.kara_arrival_clocks(left, right, data.buffer_info()[0], len(data) // 4, result)
    enter, center, complete = (float(v) if v >= 0 else None for v in result)
    return enter, center, complete


_lib.kara_glyph_unit_ranges.argtypes = [_ptr, _size, _ptr, _size, _ptr]
_lib.kara_glyph_unit_ranges.restype = None


def glyph_unit_ranges(
    units: Iterable[tuple[int, int]], glyphs: Iterable[tuple[int, int]],
) -> Iterator[tuple[int, int]]:
    source = array("Q", (v for pair in units for v in pair))
    cells = array("Q", (v for pair in glyphs for v in pair))
    result = array("Q", [0]) * len(cells)
    _lib.kara_glyph_unit_ranges(source.buffer_info()[0], len(source) // 2,
                                cells.buffer_info()[0], len(cells) // 2, result.buffer_info()[0])
    return cast(Iterator[tuple[int, int]], iter_unpack("=QQ", result))


_lib.kara_text_units.argtypes = [_ptr, _size, _ptr, _size, ctypes.POINTER(_size)]
_lib.kara_text_units.restype = _ptr


def text_units(cells: array[float], ranges: Iterable[tuple[int, int]]) -> tuple[
    tuple[int, ...], tuple[tuple[bool, tuple[int, ...]], ...],
]:
    count = len(cells) // 13
    units = array("d", (v for interval in ranges for v in interval))
    size = _size()
    ptr = _lib.kara_text_units(cells.buffer_info()[0], count, units.buffer_info()[0], len(units) // 2, ctypes.byref(size))
    try:
        words = memoryview(ctypes.string_at(ptr, size.value)).cast("I")
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    owners = tuple(int(v) if v != 0xffffffff else -1 for v in words[:count])
    memberships = []
    pos = count
    while pos < len(words):
        split, n = words[pos:pos+2]
        end = pos + 2 + n
        memberships.append((bool(split), tuple(int(v) for v in words[pos+2:end])))
        pos = end
    return owners, tuple(memberships)


_lib.kara_row_metrics.argtypes = [_ptr, _ptr, _size, _ptr, _size, _ptr]
_lib.kara_row_metrics.restype = None


def row_metrics(
    header: tuple[float, float, float, float, float, float, float],
    borders: Iterable[float], readings: Iterable[tuple[float, float]],
) -> tuple[float, float, float, float]:
    body = array("d", borders)
    ruby = array("d", (v for pair in readings for v in pair))
    result = (ctypes.c_double * 4)()
    _lib.kara_row_metrics((ctypes.c_double * 7)(*header), body.buffer_info()[0], len(body),
                          ruby.buffer_info()[0], len(ruby) // 2, result)
    return float(result[0]), float(result[1]), float(result[2]), float(result[3])


_lib.kara_layout_rows.argtypes = [_ptr, _ptr, _ptr, _size, _ptr, _uint, _uint, _uint, _uint, _double]
_lib.kara_layout_rows.restype = _size


def layout_rows(
    lines: array[float], boxes: array[float], region: array[float],
    rows: int, anchor: int, smart: int, flags: int, gap: float,
) -> tuple[array[float], int]:
    count = len(lines) // 11
    assert len(boxes) == len(lines) == count * 11 and len(region) == 5
    assert lines.typecode == boxes.typecode == region.typecode == "d"
    output = array("d", [0.0]) * (count * 6)
    failed = _lib.kara_layout_rows(lines.buffer_info()[0], boxes.buffer_info()[0], output.buffer_info()[0],
                                   count, region.buffer_info()[0], rows, anchor, smart, flags, gap)
    return output, int(failed)


_lib.kara_shader.argtypes = [_uint, _double, ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_shader.restype = _ptr
_lib.kara_overlay_shader.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_overlay_shader.restype = _ptr


_lib.kara_motion_shader.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint]
_lib.kara_motion_shader.restype = _ptr


@lru_cache(maxsize=320)
def motion_shader(kind: str, options: int = 0) -> str:
    name = kind.encode()
    length = _size()
    ptr = _lib.kara_motion_shader(name, len(name), ctypes.byref(length), options)
    if not ptr:
        raise ValueError(f"invalid Hook motion program {kind!r}")
    try:
        return ctypes.string_at(ptr, length.value).decode()
    finally:
        _lib.kara_free_bytes(ptr, length.value)


def _strings(parts: tuple[str, ...]) -> bytes:
    payload = bytearray()
    for part in parts:
        raw = part.encode()
        payload.extend(pack("<I", len(raw)))
        payload.extend(raw)
    return bytes(payload)


_lib.kara_translate.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_translate.restype = _ptr


_lib.kara_material_shader.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint, _uint, _uint]
_lib.kara_material_shader.restype = _ptr


def material_shader(parts: tuple[str, ...], *, link: bool = False, functions: int = 0, tracks: bool = False) -> str:
    payload = _strings(parts)
    length = _size()
    ptr = _lib.kara_material_shader(payload, len(payload), ctypes.byref(length), link, functions, tracks)
    return _response(ptr, length.value).decode()


def translate_wgsl(module: str, namespace: str, entry: str = "kara_compile_paint") -> str:
    payload = _strings((module, namespace, entry))
    length = _size()
    ptr = _lib.kara_translate(payload, len(payload), ctypes.byref(length))
    return _response(ptr, length.value).decode()


def overlay_shader(source: str, tiles: array[float], width: int, height: int) -> str:
    data = pack("<III", width, height, len(tiles) * 4) + tiles.tobytes() + source.encode()
    length = _size()
    ptr = _lib.kara_overlay_shader(data, len(data), ctypes.byref(length))
    return _response(ptr, length.value).decode()


def assemble_shader(features: int, source_fps: float | None, parts: tuple[str, str, str, str, str]) -> str:
    payload = _strings(parts)
    length = _size()
    ptr = _lib.kara_shader(features, source_fps or 0., payload, len(payload), ctypes.byref(length))
    if not ptr:
        raise ValueError("invalid Hook shader input")
    try:
        return ctypes.string_at(ptr, length.value).decode()
    finally:
        _lib.kara_free_bytes(ptr, length.value)


_lib.kara_encode_hook.argtypes = [_ptr, _size, _ptr, _size, ctypes.c_char_p, _size, _ptr, _size]
_lib.kara_encode_hook.restype = _size
_lib.kara_write_hook.argtypes = [_size, _ptr, _size, _ptr, _size, ctypes.c_char_p, _size]
_lib.kara_write_hook.restype = ctypes.c_int


def _file_handle(fd: int) -> int:
    if sys.platform == "win32":
        import msvcrt

        return msvcrt.get_osfhandle(fd)
    return fd


def write_hook(
    fd: int, mask: bytes, data: array[float], shader: str, max_bytes: int | None,
) -> None:
    raw = shader.encode()
    ptr, count = data.buffer_info()
    args = mask, len(mask), ptr, count * data.itemsize, raw, len(raw)
    required = int(_lib.kara_encode_hook(*args, None, 0))
    if required == 0:
        raise ValueError("hook data texture is full; export a shorter interval")
    if max_bytes is not None and required > max_bytes:
        raise ValueError(f"Hook byte budget exceeded (limit {max_bytes} bytes)")
    error = int(_lib.kara_write_hook(_file_handle(fd), *args))
    if error:
        if sys.platform == "win32":
            raise ctypes.WinError(error)
        raise OSError(error, os.strerror(error))


_lib.kara_track_handoffs.argtypes = [_ptr, _size, ctypes.POINTER(_size)]
_lib.kara_track_handoffs.restype = _ptr


def track_handoffs(lines: array[float]) -> Iterator[tuple[float, ...]]:
    count = len(lines) // 19
    assert lines.typecode == "d" and len(lines) == count * 19
    length = _size()
    ptr = _lib.kara_track_handoffs(lines.buffer_info()[0], count, ctypes.byref(length))
    try:
        data = ctypes.string_at(ptr, length.value)
    finally:
        _lib.kara_free_bytes(ptr, length.value)
    return (tuple(map(float, fields)) for fields in iter_unpack("<5d", data))


class _AssRecords(TypedDict):
    meta: dict[str, str | int]
    records: list[str | tuple[str, dict[str, str], dict[str, Any]]]


_lib.kara_document.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint]
_lib.kara_serialize_ass.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_serialize_ass.restype = _ptr
_lib.kara_document.restype = _ptr
_lib.kara_ass_clock.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint]
_lib.kara_ass_clock.restype = _ptr


def _response(ptr: int, length: int) -> bytes:
    try:
        data = ctypes.string_at(ptr, length)
    finally:
        _lib.kara_free_bytes(ptr, length)
    if data[0]:
        raise ValueError(data[1:].decode())
    return data[1:]


_lib.kara_retained_records.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_retained_records.restype = _ptr


def retained_records(kinds: bytes) -> bytes:
    size = _size()
    ptr = _lib.kara_retained_records(kinds, len(kinds), ctypes.byref(size))
    return _response(ptr, size.value)


_lib.kara_track_window.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_track_window.restype = _ptr

type _Interval = tuple[float, float]
type TrackRule = tuple[float | Literal["enter", "exit"], float, float, bool, bool]


class _TrackWindow(TypedDict):
    base: _Interval
    display: _Interval
    reserved: _Interval | None
    entrance: float
    exit: float


type _BoxValues = tuple[float, float, float, float]


_lib.kara_measured_rows.argtypes = [_ptr, _size, ctypes.POINTER(_size)]
_lib.kara_measured_rows.restype = _ptr


def measured_rows(data: array[float]) -> bytes:
    size = _size()
    ptr = _lib.kara_measured_rows(*data.buffer_info(), ctypes.byref(size))
    return _response(ptr, size.value)


def _json_request(function: Callable[..., int], request: dict[str, object]) -> bytes:
    data = _dumps(request)
    size = _size()
    ptr = function(data, len(data), ctypes.byref(size))
    return _response(ptr, size.value)


_lib.kara_build_vector_shapes.argtypes = [ctypes.c_char_p, _size, _ptr, _size, _ptr, ctypes.c_bool, ctypes.POINTER(_size)]
_lib.kara_build_vector_shapes.restype = _ptr


def build_vector_shapes(records: bytearray, draws: bytearray, *, packed: bool) -> tuple[bytes, bytes, array[int]]:
    count, tail = divmod(len(records), 84)
    if tail:
        raise ValueError("invalid authored vector shape records")
    indices = array("I", [0]) * count
    instances = array("B", draws)
    size = _size()
    ptr = _lib.kara_build_vector_shapes(bytes(records), count, *instances.buffer_info(),
                                        indices.buffer_info()[0], not packed, ctypes.byref(size))
    return _response(ptr, size.value), instances.tobytes(), indices


_lib.kara_describe_motion_layers.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_describe_motion_layers.restype = _ptr


def describe_motion_layers(named: list[dict[str, object]], records: bytearray) -> list[dict[str, object]]:
    header = json.dumps(named, separators=(",", ":"), allow_nan=False).encode()
    data = b"".join((pack("<I", len(header)), header, records))
    size = _size()
    ptr = _lib.kara_describe_motion_layers(data, len(data), ctypes.byref(size))
    return cast(list[dict[str, object]], _loads(_response(ptr, size.value)))


class _MotionProgram(TypedDict):
    effect: str
    options: int
    channels: list[str]
    parameters: list[float]


_lib.kara_authored_motion.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_authored_motion.restype = _ptr


def authored_motion(motion: dict[str, object]) -> _MotionProgram:
    return cast(_MotionProgram, _loads(_json_request(_lib.kara_authored_motion, motion)))


class ParticlePlan(TypedDict):
    duration: float
    sprite: str
    rasterSize: float
    effect: str
    parameters: list[float]
    delay: float
    offset: tuple[float, float]
    rotation: float
    offsetBounds: tuple[tuple[float, float], tuple[float, float]]
    peakScale: float


_lib.kara_particle_plan.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_particle_plan.restype = _ptr


def particle_plan(kind: str, seed: int, index: int, size: float, em: float, box: Vec2,
                  duration: float, entering: bool, exiting: bool) -> ParticlePlan | None:
    return cast(ParticlePlan | None, _loads(_json_request(_lib.kara_particle_plan, {
        "kind": kind, "seed": seed & 0xFFFFFFFF, "index": index, "size": size, "em": em,
        "box": (box.x, box.y), "duration": duration, "entering": entering, "exiting": exiting,
    })))


type ParticleGlyph = tuple[bool | None, float, tuple[tuple[float, float], ...]]
type ParticleBurst = tuple[int, str, float, float, int, Literal["entry", "exit", "timing"], int]


_lib.kara_particle_schedule.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_particle_schedule.restype = _ptr


def particle_bursts(entry: tuple[str, float], exit: tuple[str, float], display: tuple[float, float],
                    stagger: float, decoration: str, rate: float | None, limit: int,
                    glyphs: list[ParticleGlyph]) -> list[ParticleBurst]:
    return cast(list[ParticleBurst], _loads(_json_request(_lib.kara_particle_schedule, {
        "entry": entry, "exit": exit, "display": display, "stagger": stagger, "decoration": decoration,
        "rate": rate, "maxParticles": min(limit, _size(-1).value), "glyphs": glyphs,
    })))


class StarPlan(ParticlePlan):
    variant: int
    index: int


_lib.kara_star_burst.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_star_burst.restype = _ptr


def star_burst(kind: str, seed: int, count: int, palette_size: int, size: float, box: Vec2,
               duration: float, exiting: bool) -> list[StarPlan]:
    return cast(list[StarPlan], _loads(_json_request(_lib.kara_star_burst, {
        "kind": kind, "seed": seed & 0xFFFFFFFF, "count": count, "maxParticles": max(1,count),
        "paletteSize": palette_size, "size": size, "box": (box.x, box.y),
        "duration": duration, "exiting": exiting,
    })))


_lib.kara_select_sources.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_select_sources.restype = _ptr


def select_sources(query: dict[str, object], sources: list[tuple[str, str, str, str, str | None]]) -> list[int]:
    return cast(list[int], _loads(_json_request(_lib.kara_select_sources, {"select": query, "sources": sources})))


_lib.kara_parameter_steps.argtypes = [_double, ctypes.c_char_p, _size]
_lib.kara_parameter_steps.restype = _double


def parameter_value(base: float, program: bytes) -> float:
    return float(_lib.kara_parameter_steps(base, program, len(program)))


class TargetGlyph(TypedDict):
    id: str
    index: int
    center: tuple[float, float]
    sourceStyle: str | None
    lineX: tuple[float, float]
    cellLeft: float


class _TargetReading(TypedDict):
    index: int
    segment: int
    glyphs: list[TargetGlyph]


class _TargetGroup(TypedDict):
    id: str
    index: int
    pivot: tuple[float, float]
    timing: tuple[float, float] | None
    segments: list[str]
    body: list[TargetGlyph]
    readings: list[_TargetReading]


class TargetPlan(TypedDict):
    center: tuple[float, float]
    timing: tuple[float, float] | None
    groups: list[_TargetGroup]
    unassigned: list[int]


_lib.kara_lyric_line.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_lyric_line.restype = _ptr


def lyric_line(request: dict[str, object]) -> TargetPlan:
    return cast(TargetPlan, _loads(_json_request(_lib.kara_lyric_line, request)))


class HighlightCoverage(TypedDict):
    comparisons: list[tuple[int, int]]
    strips: list[tuple[tuple[float, float], list[int]]]
    local: list[tuple[float, float]]


type _GlowValues = tuple[int, float, float, float]
type HighlightPaint = tuple[float, float, float, float, float, _GlowValues | None]


class _PaintLayer(TypedDict):
    rimBorder: float | None
    glowOpacity: float | None


class _PaintSlots(TypedDict):
    paint: int
    regions: int
    stride: int
    face: int
    rim: int | None
    glow: int | None


type HighlightPassBounds = tuple[int, tuple[tuple[float, float, bool], ...]]
type HighlightStack = tuple[tuple[float, float], tuple[HighlightPassBounds, ...]] | Literal["wipe"]


class _HighlightPaintPlan(TypedDict):
    stack: list[_PaintSlots]
    padding: float
    glowLayer: int
    backed: bool
    blend: list[float] | None
    layers: list[_PaintLayer]


_lib.kara_highlight_paint.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_highlight_paint.restype = _ptr


@lru_cache(maxsize=256)
def highlight_paint(layers: tuple[HighlightPaint, ...], tilt: float, scale: float, blend: bool,
                    stack: HighlightStack) -> _HighlightPaintPlan:
    return cast(_HighlightPaintPlan, _loads(_json_request(_lib.kara_highlight_paint, {
        "layers": layers, "tilt": tilt, "scale": scale, "blendGlow": blend,
        "stack": "wipe" if stack == "wipe" else {"projected": {"body": stack[0], "highlights": stack[1]}},
    })))


_lib.kara_highlight_regions.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_highlight_regions.restype = _ptr


def highlight_regions(
    mode: str, layers: list[dict[str, object]], project: dict[str, object] | None,
) -> HighlightCoverage:
    return cast(HighlightCoverage, _loads(_json_request(_lib.kara_highlight_regions, {
        "mode": mode, "layers": layers, "project": project, "compare_host_paints": True,
    })))


_lib.kara_rule_clocks.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_rule_clocks.restype = _ptr
type AnchorSource = tuple[tuple[tuple[float, float], ...], float]
type RuleClock = tuple[int, tuple[float, float] | None, float | None, float]


def rule_clocks(anchor: str, stagger: float, targets: list[AnchorSource], source: AnchorSource | None) -> list[RuleClock]:
    return cast(list[RuleClock], _loads(_json_request(_lib.kara_rule_clocks, {
        "anchor": anchor, "stagger": stagger, "targets": targets, "source": source,
    })))


_lib.kara_prepare_branch_targets.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), ctypes.POINTER(_ptr), _ptr, _size]
_lib.kara_prepare_branch_targets.restype = _ptr
_lib.kara_target_role_slots.argtypes = [_ptr, _uint, ctypes.POINTER(_size)]
_lib.kara_target_role_slots.restype = ctypes.POINTER(_uint)
_lib.kara_query_targets.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _ptr]
_lib.kara_query_targets.restype = _ptr
_lib.kara_free_targets.argtypes = [_ptr]
_lib.kara_free_targets.restype = None


class TargetCatalog:
    def __init__(self, data: bytes, branches: tuple[SceneBranch, ...] = (), shareable: bool = False) -> None:
        self._data = data
        self._branches = branches
        self.shareable = shareable
        self._roles: dict[int, tuple[int, ...]] = {}
        handles = (_ptr * len(branches))(*(b.handle for b in branches))
        self._handle = _ptr()
        size = _size()
        ptr = _lib.kara_prepare_branch_targets(data, len(data), ctypes.byref(size), ctypes.byref(self._handle), handles, len(branches))
        _response(ptr, size.value)
        finalize(self, _lib.kara_free_targets, self._handle)

    def __reduce__(self) -> tuple[type[TargetCatalog], tuple[bytes, tuple[SceneBranch, ...], bool]]:
        return type(self), (self._data, self._branches, self.shareable)

    def role_slots(self, mask: int) -> tuple[int, ...]:
        slots = self._roles.get(mask)
        if slots is None:
            count = _size()
            ptr = _lib.kara_target_role_slots(self._handle, mask, ctypes.byref(count))
            if not ptr:
                raise ValueError("invalid lyric role mask")
            slots = self._roles[mask] = tuple(cast(list[int], ptr[:count.value]))
        return slots

    def query(self, request: dict[str, object]) -> list[int]:
        data = _dumps(request)
        size = _size()
        ptr = _lib.kara_query_targets(data, len(data), ctypes.byref(size), self._handle)
        return cast(list[int], _loads(_response(ptr, size.value)))


_lib.kara_preview_slice.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_preview_slice.restype = _ptr


def preview_slice(request: dict[str, object]) -> slice:
    start, stop = _loads(_json_request(_lib.kara_preview_slice, request))
    return slice(start, stop)


_lib.kara_cue_plan.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_cue_plan.restype = _ptr


_lib.kara_project_front.argtypes = [ctypes.c_char_p, _size, _double, _uint, _ptr]
_lib.kara_project_front.restype = ctypes.c_int


def project_front(cells: bytes, edge: float, vertical: bool) -> Vec2:
    out = (_double * 2)()
    if _lib.kara_project_front(cells, len(cells) // 64, edge, vertical, out):
        raise ValueError("invalid measured lyric front")
    return Vec2(out[0], out[1])


_lib.kara_front_prepare.argtypes = [_ptr, _size]
_lib.kara_front_prepare.restype = ctypes.c_int
_lib.kara_front_at.argtypes = [_ptr, _size, _double]
_lib.kara_front_at.restype = _double
_lib.kara_front_crossings.argtypes = [_ptr, _size, _double, _ptr]
_lib.kara_front_crossings.restype = _size


def prepare_front(keys: tuple[tuple[float, float], ...]) -> array[float]:
    values = array("d", (v for t, x in keys for v in (t, x)))
    status = _lib.kara_front_prepare(values.buffer_info()[0], len(keys))
    if status:
        raise ValueError(("a sweep front needs at least one key", "front times must be nondecreasing",
                          "a front jump has at most two keys at one time", "front keys must be finite")[status - 1])
    return values


def front_at(values: array[float], time: float) -> float:
    return float(_lib.kara_front_at(values.buffer_info()[0], len(values) // 2, time))


def front_crossings(values: array[float], position: float) -> Iterator[tuple[float, Literal[-1, 1]]]:
    out = array("d", [0.]) * len(values)
    n = _lib.kara_front_crossings(values.buffer_info()[0], len(values) // 2, position, out.buffer_info()[0])
    return ((out[i], 1 if out[i+1] > 0 else -1) for i in range(0, 2*n, 2))


class CueClock(TypedDict):
    lead: float
    duration: float
    lifetime: tuple[float, float] | None
    steps: list[float] | None


type CueAdjustment = tuple[tuple[float, float], list[tuple[int, float]]]


class CueLayout(TypedDict):
    positions: list[tuple[float, float]]
    body: list[CueAdjustment]
    readings: list[CueAdjustment]


def cue_clock(request: dict[str, object]) -> CueClock:
    return cast(CueClock, _loads(_json_request(_lib.kara_cue_plan, {"operation": "clock", **request})))


def cue_layout(request: dict[str, object]) -> CueLayout:
    return cast(CueLayout, _loads(_json_request(_lib.kara_cue_plan, {"operation": "layout", **request})))


class CueBars(TypedDict):
    size: tuple[float, float]
    border: float
    bars: list[tuple[float, float, float, float, float]]


class CueVolume(TypedDict):
    size: tuple[float, float]
    edge: float
    right: float
    note: float
    flashes: list[tuple[float, float, float, bool]]
    columns: list[tuple[float, float, float, float, float]]


def cue_bars(request: dict[str, object]) -> CueBars:
    return cast(CueBars, _loads(_json_request(_lib.kara_cue_plan, {"operation": "bars", **request})))


def cue_volume(request: dict[str, object]) -> CueVolume:
    return cast(CueVolume, _loads(_json_request(_lib.kara_cue_plan, {"operation": "volume", **request})))


class CueText(TypedDict):
    size: tuple[float, float]
    labels: list[tuple[float, float, float]]


def cue_text(metrics: tuple[tuple[float, float], ...], steps: tuple[float, ...]) -> CueText:
    return cast(CueText, _loads(_json_request(_lib.kara_cue_plan, {
        "operation": "text", "metrics": metrics, "steps": steps,
    })))


class CueWipeIcon(TypedDict):
    x: float
    center: float
    clips: tuple[list[tuple[float, _BoxValues]], list[tuple[float, _BoxValues]]]


class CueWipe(TypedDict):
    size: tuple[float, float]
    inkCenterY: float
    bounds: _BoxValues
    keys: list[tuple[float, float]]
    icons: list[CueWipeIcon]


def cue_wipe(request: dict[str, object]) -> CueWipe:
    return cast(CueWipe, _loads(_json_request(_lib.kara_cue_plan, {"operation": "wipe", **request})))


class CueSignal(TypedDict):
    size: tuple[float, float]
    border: float
    shine: tuple[float, float, float] | None
    lamps: list[tuple[float, float, float, float]]


def cue_signal(request: dict[str, object]) -> CueSignal:
    return cast(CueSignal, _loads(_json_request(_lib.kara_cue_plan, {"operation": "signal", **request})))


def cue_row(request: dict[str, object]) -> tuple[_BoxValues, list[tuple[float, float]]]:
    return cast(tuple[_BoxValues, list[tuple[float, float]]],
                _loads(_json_request(_lib.kara_cue_plan, {"operation": "row", **request})))


def cue_releases(lifetime: tuple[float, float], reservations: list[tuple[float, float, float]]) -> list[_BoxValues]:
    return cast(list[_BoxValues], _loads(_json_request(_lib.kara_cue_plan, {
        "operation": "releases", "lifetime": lifetime, "reservations": reservations,
    })))


class VerticalCell(TypedDict):
    bounds: _BoxValues
    position: tuple[float, float]
    rotation: float
    ink: _BoxValues | None


class _VerticalPlan(TypedDict):
    body: list[VerticalCell]
    readings: list[list[VerticalCell] | None]


_lib.kara_vertical_layout.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_vertical_layout.restype = _ptr


def vertical_layout(request: dict[str, object]) -> _VerticalPlan:
    return cast(_VerticalPlan, _loads(_json_request(_lib.kara_vertical_layout, request)))


_lib.kara_highlight_windows.argtypes = [_ptr, _size, _ptr, _size, ctypes.POINTER(_size)]
_lib.kara_highlight_windows.restype = _ptr


def highlight_windows(targets: Iterable[tuple[int, float]], passes: Iterable[tuple[int, float, float, float]]
                      ) -> Iterator[tuple[float, float]]:
    cells = array("d", (v for target in targets for v in target))
    clocks = array("d", (v for part in passes for v in part))
    size = _size()
    ptr = _lib.kara_highlight_windows(cells.buffer_info()[0], len(cells) // 2,
                                      clocks.buffer_info()[0], len(clocks) // 4, ctypes.byref(size))
    try:
        data = ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    return cast(Iterator[tuple[float, float]], iter_unpack("<dd", data))


_lib.kara_unit_timing.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_unit_timing.restype = _ptr


class TimingLayer(TypedDict):
    segment: int | None
    color: int | None
    reset: bool
    reverse: bool
    passes: list[tuple[float, float, float, float, int]]


class TimingUnit(TypedDict):
    parts: list[tuple[float, float, float, float]]
    layers: list[TimingLayer]


_lib.kara_timing_highlights.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _ptr, _size]
_lib.kara_timing_highlights.restype = _ptr


def timing_highlights(request: dict[str, object], cells: array[float]) -> list[TimingUnit]:
    data = json.dumps(request, separators=(",", ":"), allow_nan=False).encode()
    size = _size()
    ptr = _lib.kara_timing_highlights(data, len(data), ctypes.byref(size), cells.buffer_info()[0], len(cells) // 13)
    return cast(list[TimingUnit], _loads(_response(ptr, size.value)))


class _UnitPlan(TypedDict):
    spans: list[tuple[int, float]]
    checkpoints: list[tuple[int, float, float, float]]
    readings: list[tuple[int, float, float, float]]


type _ReverseUnit = tuple[bool, bool, tuple[tuple[float, float, str | None], ...]]


def reverse_units(units: tuple[_ReverseUnit, ...]) -> list[list[tuple[float, float]]]:
    return cast(list[list[tuple[float, float]]], _loads(_json_request(_lib.kara_unit_timing, {"units": units})))


def unit_timing(notes: tuple[tuple[float, float, str | None], ...], repeat: bool) -> _UnitPlan:
    data = _json_request(_lib.kara_unit_timing, {"notes": notes, "repeat": repeat})
    return cast(_UnitPlan, _loads(data))


def reading_clock(start: float, end: float, count: int, onset: float | None, stop: float) -> list[_Interval]:
    data = _json_request(_lib.kara_unit_timing, {"start": start, "end": end, "count": count, "onset": onset, "stop": stop})
    return cast(list[_Interval], _loads(data))


_lib.kara_transitions.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_transitions.restype = _ptr

type TransitionSide = tuple[str, float, bool]
type TransitionGlyph = tuple[bool, int, int | None, float | None, bool]
type TransitionBinding = tuple[
    int, bool, bool, float | Literal["enter", "exit"], float, float, int | None, bool, bool, Literal["display"] | None,
]


@lru_cache(maxsize=512)
def transition_clock(entry: str, exit: str, entry_duration: float, exit_duration: float,
                     zoom: bool, timing: _Interval | None) -> tuple[float, float, float]:
    a, b, release = _loads(_json_request(_lib.kara_transitions, {
        "entry": entry, "exit": exit, "entryDuration": entry_duration, "exitDuration": exit_duration,
        "zoom": zoom, "timing": timing,
    }))
    return float(a), float(b), float(release)


@lru_cache(maxsize=2)
def transition_copies(kind: str) -> tuple[tuple[float, float], ...]:
    pairs = _loads(_json_request(_lib.kara_transitions, {"ornament": kind}))
    return tuple((float(width), float(opacity)) for width, opacity in pairs)


class OrnamentPass(TypedDict):
    kind: Literal["glow", "stretch"]
    entering: bool
    clocks: list[_Interval]
    copies: list[_Interval]


class OrnamentRow(TypedDict):
    scaleBorder: bool
    releases: list[float] | None
    passes: list[OrnamentPass]


def ornament_row(display: _Interval, entry: tuple[str, float], exit: tuple[str, float], stagger: float,
                 individual_exit: bool, glyphs: list[tuple[bool, int]]) -> OrnamentRow:
    data = _json_request(_lib.kara_transitions, {"ornaments": {
        "display": display, "entry": entry, "exit": exit, "stagger": stagger,
        "individualExit": individual_exit, "glyphs": glyphs,
    }})
    return cast(OrnamentRow, _loads(data))


_lib.kara_stretch_pen.argtypes = [_uint, ctypes.c_double, ctypes.c_double]
_lib.kara_stretch_pen.restype = ctypes.c_double


def stretch_pen(entering: bool, progress: float, width: float) -> float:
    return float(_lib.kara_stretch_pen(entering, progress, width))


_lib.kara_flash_ink.argtypes = [_double, _double, _double, _ptr]
_lib.kara_flash_ink.restype = None


def flash_ink(width: float, window: float, progress: float) -> tuple[float, float]:
    ink = (_double * 2)()
    _lib.kara_flash_ink(width, window, progress, ink)
    return float(ink[0]), float(ink[1])


class TransitionMotion(TypedDict):
    effect: str
    parameters: list[float]
    rate: str


def transition_bindings(
    entry: TransitionSide, exit: TransitionSide, first: float, display: _Interval, stagger: float,
    release: float, adaptive: bool, glyphs: list[TransitionGlyph], geometry: dict[str, object],
) -> list[tuple[TransitionBinding, TransitionMotion]]:
    return cast(list[tuple[TransitionBinding, TransitionMotion]], _loads(_json_request(_lib.kara_transitions, {
        "entry": entry, "exit": exit, "first": first, "display": display, "stagger": stagger,
        "release": release, "adaptive": adaptive, "glyphs": glyphs, "geometry": geometry,
    })))


_lib.kara_transition_motions.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_transition_motions.restype = _ptr


def transition_motions(targets: list[dict[str, object]]) -> list[TransitionMotion]:
    return cast(list[TransitionMotion], _loads(_json_request(_lib.kara_transition_motions, {"targets": targets})))


_lib.kara_transition_fit.argtypes = [*([_double] * 6), _uint, _ptr]
_lib.kara_transition_fit.restype = ctypes.c_int


def transition_fit(first: float, last: float, start: float, stop: float, entrance: float, exit: float,
                   adaptive: bool) -> tuple[float, float]:
    out = (_double * 2)()
    if _lib.kara_transition_fit(first, last, start, stop, entrance, exit, adaptive, out):
        raise ValueError("invalid row transition window")
    return float(out[0]), float(out[1])


def track_window(
    source: _Interval, timing: _Interval, preview: float, tail: float | None, *,
    rules: tuple[TrackRule, ...] = (), scheduled: tuple[TrackRule, ...] = (),
    cues: tuple[_Interval, ...] = (), optional: tuple[_Interval, ...] = (),
    visuals: list[dict[str, object]] | None = None,
    required: tuple[_Interval, ...] = (), authored: _Interval | None = None, flexible_end: float = 0,
) -> _TrackWindow:
    data = _dumps({
        "source": source, "timing": timing, "preview": preview, "tail": tail, "rules": rules,
        "scheduled": scheduled, "cues": cues, "optional": optional, "required": required,
        "authored": authored, "flexibleEnd": flexible_end, "visuals": visuals or [],
    })
    size = _size()
    ptr = _lib.kara_track_window(data, len(data), ctypes.byref(size))
    return cast(_TrackWindow, _loads(_response(ptr, size.value)))


def ass_clock(value: str, *, format_time: bool = False) -> str:
    data = value.encode()
    size = _size()
    ptr = _lib.kara_ass_clock(data, len(data), ctypes.byref(size), format_time)
    return _response(ptr, size.value).decode()


type AssRecord = str | tuple[str, list[tuple[str, str]], dict[str, object]]


def serialize_ass(records: list[AssRecord], *, newline: bool = False) -> str:
    return _json_request(_lib.kara_serialize_ass, {"operation": "serialize", "records": records, "newline": newline}).decode()


def ass_visual_text(event: dict[str, object]) -> str:
    return _json_request(_lib.kara_serialize_ass, {"operation": "visual", "event": event}).decode()


def ass_tween_tag(tween: dict[str, object]) -> str:
    return _json_request(_lib.kara_serialize_ass, {"operation": "tween", "tween": tween}).decode()


_lib.kara_ass_edges_new.argtypes = [_ptr, _size, _double, _double, _double, _uint]
_lib.kara_ass_edges_new.restype = _ptr
_lib.kara_ass_edges_step.argtypes = [_ptr, _ptr, _ptr]
_lib.kara_ass_edges_step.restype = ctypes.c_int
_lib.kara_ass_edges_free.argtypes = [_ptr]
_lib.kara_ass_edges_free.restype = None


def ass_clip_sections(
    knots: tuple[float, ...], visible: tuple[float, float], tolerance: float, budget: int,
    bounds: Callable[[float, bool], tuple[float, float, float, float]],
) -> tuple[tuple[float, float], ...]:
    times = array("d", knots)
    cursor = _lib.kara_ass_edges_new(times.buffer_info()[0], len(times), *visible, tolerance, min(budget, 0xffffffff))
    if not cursor:
        raise ValueError("invalid ASS clip knots, window or tolerance")
    try:
        pair = (ctypes.c_double * 2)()
        status = _lib.kara_ass_edges_step(cursor, None, pair)
        result: list[tuple[float, float]] = []
        while status & 1:
            first, last = pair
            a = bounds(first, False)
            b = bounds(last, True)
            middle = bounds((first + last) / 2, False)
            samples = (ctypes.c_double * 12)(*a, *middle, *b)
            status = _lib.kara_ass_edges_step(cursor, samples, pair)
            if status == -2:
                raise ValueError(f"transformed clip exceeds {tolerance:g}px at ASS time resolution")
            if status == -3:
                raise ValueError("native clip event budget exceeded")
            if status < 0:
                raise ValueError("invalid ASS clip bounds")
            if status & 2:
                result.append((first, last))
        return tuple(result)
    finally:
        _lib.kara_ass_edges_free(cursor)


type AssMotionPhase = tuple[float, float, tuple[float, float], tuple[float, float], float]


def ass_motion_sections(phases: list[AssMotionPhase], smoother: bool, budget: int) -> list[tuple[float, float]] | None:
    return cast(list[tuple[float, float]] | None, _loads(_json_request(_lib.kara_serialize_ass, {
        "operation": "rectangle", "plan": {"kind": "motion", "phases": phases, "smoother": smoother,
                                          "budget": min(0xffffffff, max(0, budget))},
    })))


def ass_scale_controls(knots: tuple[tuple[float, tuple[float, float]], ...], smoother: bool) -> list[int] | None:
    return cast(list[int] | None, _loads(_json_request(_lib.kara_serialize_ass, {
        "operation": "rectangle", "plan": {"kind": "scale", "knots": knots, "smoother": smoother},
    })))


class EventInsertion(TypedDict):
    section: int | None
    format: int | None
    end: int
    columns: list[str]


def ass_event_insertion(raw: list[str | None]) -> EventInsertion:
    return cast(EventInsertion, _loads(_json_request(_lib.kara_serialize_ass, {
        "operation": "eventInsertion", "raw": raw,
    })))


def peak_events(intervals: Iterable[tuple[float, float]]) -> int:
    def clock(value: float) -> str | float:
        return str(value) if isinstance(value, int) and value.bit_length() > 53 else value
    return int(_json_request(_lib.kara_serialize_ass, {"operation": "peakEvents",
               "intervals": [(clock(a), clock(b)) for a, b in intervals]}))


def ass_formats() -> tuple[str, str]:
    style, event = _json_request(_lib.kara_serialize_ass, {"operation": "formats"}).decode().splitlines()
    return style, event


def create_ass(width: int, height: int, styles: list[AssRecord]) -> str:
    return _json_request(_lib.kara_serialize_ass, {
        "operation": "create", "dimensions": [str(width), str(height)], "records": styles,
    }).decode()


def parse_ass(text: str) -> _AssRecords:
    payload = text.encode()
    length = _size()
    ptr = _lib.kara_document(payload, len(payload), ctypes.byref(length), 0)
    data = _response(ptr, length.value)
    doc = _loads(data)
    if b'"integer":' in data or b'"float":' in data:
        # Tagged numbers preserve arbitrary-precision integers and nonfinite
        # ASS style values. Raw columns can themselves be named integer/float.
        for fields in (doc["meta"], *(r[2] for r in doc["records"] if isinstance(r, list))):
            for attr, v in fields.items():
                if isinstance(v, dict):
                    fields[attr] = int(v["integer"]) if "integer" in v else float(v["float"])
    return cast(_AssRecords, doc)


type _Colors = tuple[int | None, int | None, int | None, int | None]


class _EventText(TypedDict):
    tokens: list[tuple[str, int, bool]]
    runs: list[tuple[str, int, int, str, _Colors]]
    timing: list[tuple[int, Literal["k", "K", "kf", "ko"], float]]
    cues: list[tuple[str, str, int, Literal["inline", "independent"]]]
    issues: list[tuple[int, str]]
    resets: list[str]


_lib.kara_bind_sources.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_bind_sources.restype = _ptr


def bind_sources(events: list[tuple[int, bool, str, str, str]], owner: str, styles: Iterable[str],
                 soft_break: str, lyrics_only: bool) -> list[tuple[int, str | None, str, _EventText]]:
    request = {"events": events, "owner": owner, "styles": tuple(styles), "soft_break": soft_break,
               "lyrics_only": lyrics_only}
    return cast(list[tuple[int, str | None, str, _EventText]], _loads(_json_request(_lib.kara_bind_sources, request)))


def source_ids(records: list[tuple[int, str | None, AssRecord | None]]) -> list[str]:
    return cast(list[str], _loads(_json_request(_lib.kara_serialize_ass, {"operation": "sourceIds", "records": records})))


_lib.kara_bind_ass_text.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_bind_ass_text.restype = _ptr


def bind_ass_text(text: str, soft_break: str, record: int, default: str,
                  styles: Iterable[str], lyrics_only: bool) -> _EventText:
    payload = _dumps((text, soft_break, record, default, tuple(styles), lyrics_only))
    length = _size()
    ptr = _lib.kara_bind_ass_text(payload, len(payload), ctypes.byref(length))
    return cast(_EventText, _loads(_response(ptr, length.value)))


type _Span = tuple[int, int, int, float, float]
type _Reading = tuple[int, int, Literal["join", "break", "spill"]]


class _Projection(TypedDict):
    slices: list[tuple[int, int, int, int]]
    units: list[tuple[int, int, list[tuple[_Span, _Reading | None]]]]
    cues: list[int]


_lib.kara_project_lyrics.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint]
_lib.kara_project_lyrics.restype = _ptr


def _lyric_json(source: DocumentText, start: float, layout: bool, timing_only: bool) -> object:
    tags = [(t.offset, t.seconds) for t in source.timing]
    cues = [(c.id, c.offset) for c in source.cues] if not timing_only else []
    payload = _dumps((source.text, tags, cues, source.record_index, start, layout))
    length = _size()
    ptr = _lib.kara_project_lyrics(payload, len(payload), ctypes.byref(length), timing_only)
    return _loads(_response(ptr, length.value))


def lyric_projection(source: DocumentText, start: float, layout: bool) -> _Projection:
    return cast(_Projection, _lyric_json(source, start, layout, False))


def lyric_spans(source: DocumentText, start: float) -> list[_Span]:
    return cast(list[_Span], _lyric_json(source, start, False, True))


_lib.kara_world_breakpoints.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_world_breakpoints.restype = _ptr


def world_breakpoints(nodes: list[dict[str, object]], window: tuple[float, float] | None) -> tuple[float, ...]:
    return tuple(cast(list[float], _loads(_json_request(_lib.kara_world_breakpoints, {
        "nodes": nodes, "window": window,
    }))))


_lib.kara_sample_times.argtypes = [_double, _double, _double, _ptr, _size, ctypes.POINTER(_size)]
_lib.kara_sample_times.restype = _ptr


def sample_times(start: float, end: float, fps: float, breakpoints: Iterable[float]) -> array[float]:
    points = array("d", breakpoints)
    size = _size()
    ptr = _lib.kara_sample_times(start, end, fps, points.buffer_info()[0], len(points), ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid callback clock or more than 250000 samples in this window")
    try:
        return array("d", ctypes.string_at(ptr, size.value))
    finally:
        _lib.kara_free_bytes(ptr, size.value)


_lib.kara_intervals.argtypes = [_ptr, _size]
_lib.kara_intervals.restype = _ptr
_lib.kara_interval_query.argtypes = [_ptr, _double, _double, _uint, ctypes.POINTER(_size)]
_lib.kara_interval_query.restype = _ptr
_lib.kara_free_intervals.argtypes = [_ptr]
_lib.kara_free_intervals.restype = None


class LifetimeIndex:
    def __init__(self, lifetimes: Iterable[tuple[float, float]]) -> None:
        times = array("d", (t for pair in lifetimes for t in pair))
        self._handle = _lib.kara_intervals(times.buffer_info()[0], len(times) // 2)
        if not self._handle:
            raise ValueError("invalid draw interval")
        finalize(self, _lib.kara_free_intervals, self._handle)

    def query(self, start: float, end: float | None = None) -> list[int]:
        size = _size()
        ptr = _lib.kara_interval_query(self._handle, start, start if end is None else end, end is not None, ctypes.byref(size))
        try:
            return array("I", ctypes.string_at(ptr, size.value)).tolist()
        finally:
            _lib.kara_free_bytes(ptr, size.value)


_lib.kara_scene_branch.argtypes = [ctypes.c_char_p, _size, _ptr]
_lib.kara_scene_branch.restype = _ptr
_lib.kara_scene_branch_free.argtypes = [_ptr]
_lib.kara_scene_branch_free.restype = None
_lib.kara_scene_paint_order.argtypes = [_ptr, _size, _ptr, _size, ctypes.POINTER(_size)]
_lib.kara_scene_paint_order.restype = _ptr
_lib.kara_scene_branch_paints.argtypes = _lib.kara_scene_paint_order.argtypes
_lib.kara_scene_branch_paints.restype = _ptr
_lib.kara_scene_branch_refs.argtypes = [_ptr, _size, _ptr, _size, _ptr, _ptr, _size]
_lib.kara_scene_branch_refs.restype = ctypes.c_int


_lib.kara_scene_branch_faces.argtypes = [_ptr, ctypes.POINTER(_size)]
_lib.kara_scene_branch_faces.restype = _ptr
_lib.kara_scene_branch_names.argtypes = [_ptr, ctypes.c_char_p, _size]
_lib.kara_scene_branch_names.restype = ctypes.c_bool
_lib.kara_scene_directory.argtypes = [_ptr, _size, ctypes.POINTER(ctypes.c_int32)]
_lib.kara_scene_directory.restype = _ptr
_lib.kara_scene_directory_find.argtypes = [_ptr, ctypes.c_char_p, _size]
_lib.kara_scene_directory_find.restype = ctypes.c_int32
_lib.kara_scene_directory_free.argtypes = [_ptr]
_lib.kara_scene_directory_free.restype = None


class SceneBranch:
    def __init__(self, records: bytes, names: bytes | None = None) -> None:
        self._records = records
        self._names = names
        self.windows = array("d", [0.0]) * (len(records) // 16)
        self.handle = _lib.kara_scene_branch(records, len(records), self.windows.buffer_info()[0])
        if not self.handle:
            raise ValueError("invalid scene hierarchy")
        finalize(self, _lib.kara_scene_branch_free, self.handle)
        if names is not None and not _lib.kara_scene_branch_names(self.handle, names, len(names)):
            raise ValueError("scene branch names do not match its slots")

    @cached_property
    def faces(self) -> array[int]:
        size = _size()
        ptr = _lib.kara_scene_branch_faces(self.handle, ctypes.byref(size))
        if not ptr:
            raise ValueError("too many scene slots")
        try:
            indices = array("I", ctypes.string_at(ptr, size.value))
            if sys.byteorder != "little":
                indices.byteswap()
            return indices
        finally:
            _lib.kara_free_bytes(ptr, size.value)

    def __reduce__(self) -> tuple[type[SceneBranch], tuple[bytes, bytes | None]]:
        return type(self), (self._records, self._names)


class DuplicateSceneSlot(ValueError):
    pass


class SceneDirectory:
    def __init__(self, branches: tuple[SceneBranch, ...]) -> None:
        handles = (_ptr * len(branches))(*(b.handle for b in branches))
        self._branches = branches
        duplicate = ctypes.c_int32(-1)
        self._handle = _lib.kara_scene_directory(handles, len(handles), ctypes.byref(duplicate))
        if not self._handle:
            if duplicate.value >= 0:
                raise DuplicateSceneSlot(duplicate.value)
            raise ValueError("invalid scene branch directory")
        finalize(self, _lib.kara_scene_directory_free, self._handle)

    def __reduce__(self) -> tuple[type[SceneDirectory], tuple[tuple[SceneBranch, ...]]]:
        return type(self), (self._branches,)

    def find(self, name: str) -> int:
        key = name.encode("utf-8", "surrogatepass")
        return int(_lib.kara_scene_directory_find(self._handle, key, len(key)))


def scene_paint_order(branches: tuple[SceneBranch, ...], ranks: array[int], *, local: bool = False) -> array[int]:
    handles = (_ptr * len(branches))(*(b.handle for b in branches))
    size = _size()
    order_fn = _lib.kara_scene_branch_paints if local else _lib.kara_scene_paint_order
    ptr = order_fn(handles, len(handles), *ranks.buffer_info(), ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid scene painter order")
    try:
        order = array("I", ctypes.string_at(ptr, size.value))
        if sys.byteorder != "little":
            order.byteswap()
        return order
    finally:
        _lib.kara_free_bytes(ptr, size.value)


_lib.kara_fragment_schedule.argtypes = [_ptr, _size, _uint, _uint, _ptr, _size, _ptr, _size, _ptr, _ptr, _ptr]
_lib.kara_fragment_schedule.restype = _size
_lib.kara_fragment_positions.argtypes = [_ptr, _size, _ptr, _size, _ptr, _size, _ptr, _size, _ptr]
_lib.kara_fragment_positions.restype = ctypes.c_int


def fragment_schedule(passes: array[int], limit: int, minimum: int, *, blocks: array[int] | None = None,
                      bands: array[int] | None = None) -> tuple[list[array[int]], array[int]]:
    count = len(passes) // 2
    if passes.typecode != "I" or len(passes) % 2 or not (0 < limit < 2**32 and 0 < minimum < 2**32):
        raise ValueError("invalid fragment schedule")
    stops = array("I", [0]) * count
    order = array("I", [0]) * count
    ends = array("I", [0]) * (min(count, limit) + 1)
    if (blocks is None) != (bands is None) or (blocks is not None and (blocks.typecode != "I" or len(blocks) % 3)):
        raise ValueError("invalid fragment blocks")
    if bands is not None and bands.typecode != "I":
        raise ValueError("invalid fragment bands")
    block_ptr, block_words = (0, 0) if blocks is None else blocks.buffer_info()
    band_ptr, face_count = (0, 0) if bands is None else bands.buffer_info()
    groups = _lib.kara_fragment_schedule(passes.buffer_info()[0], count, limit, minimum, block_ptr, block_words // 3,
                                         band_ptr, face_count, stops.buffer_info()[0],
                                         order.buffer_info()[0], ends.buffer_info()[0])
    if not groups:
        raise ValueError("invalid fragment schedule")
    start = 0
    jobs: list[array[int]] = []
    for end in ends[:groups]:
        jobs.append(order[start:end])
        start = end
    return jobs, stops


def fragment_positions(order: array[int], emitted: array[int], joins: array[int] | None = None,
                       band_ends: array[int] | None = None) -> array[int] | None:
    if any(a is not None and a.typecode != "I" for a in (order, emitted, joins, band_ends)):
        raise ValueError("fragment positions require unsigned indices")
    result = array("I", [0]) * len(emitted)
    ptr, count = joins.buffer_info() if joins is not None else (0, 0)
    bands, total = band_ends.buffer_info() if band_ends is not None else (0, 0)
    status = _lib.kara_fragment_positions(*order.buffer_info(), *emitted.buffer_info(), ptr, count,
                                          bands, total, result.buffer_info()[0])
    if status < 0:
        raise ValueError("invalid fragment painter positions")
    return result if status else None


def scene_dependencies(branches: tuple[SceneBranch, ...], edges: array[int], count: int) -> tuple[array[int], bytes, int]:
    handles = (_ptr * len(branches))(*(b.handle for b in branches))
    order = array("I", [0]) * count
    dependent = (ctypes.c_ubyte * count)()
    cycles = int(_lib.kara_scene_branch_refs(handles, len(handles), *edges.buffer_info(),
                                             order.buffer_info()[0], dependent, count))
    if cycles < 0:
        raise ValueError("invalid scene dependencies")
    return order, bytes(dependent), cycles


_lib.kara_glyph_cells.argtypes = [
    _ptr, _ptr, _size, _double, _uint, _uint, _double, _double, _double, _uint,
]
_lib.kara_glyph_cells.restype = None


def glyph_cells(inputs: array[float], start: float, percent: int, biting: bool, gap: float,
                border: float, secondary: float, rtl: bool) -> array[float]:
    count = len(inputs) // 9
    assert inputs.typecode == "d" and len(inputs) == count * 9
    output = array("d", [0.0]) * (count * 5)
    _lib.kara_glyph_cells(inputs.buffer_info()[0], output.buffer_info()[0], count, start, percent,
                          biting, gap, border, secondary, rtl)
    return output


_lib.kara_font_new.argtypes = [ctypes.c_char_p, _size, _uint]
_lib.kara_font_new.restype = _ptr
_lib.kara_font_free.argtypes = [_ptr]
_lib.kara_font_free.restype = None
_lib.kara_font_layout.argtypes = [_ptr, _size, _ptr, _size, ctypes.c_char_p, _size, _ptr, _uint, ctypes.POINTER(_size)]
_lib.kara_font_layout.restype = _ptr


_lib.kara_font_missing.argtypes = [_ptr, ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_font_missing.restype = _ptr


_lib.kara_cluster_ends.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_cluster_ends.restype = _ptr


def cluster_ends(text: str) -> list[int]:
    data = text.encode()
    size = _size()
    ptr = _lib.kara_cluster_ends(data, len(data), ctypes.byref(size))
    return cast(list[int], _loads(_response(ptr, size.value)))


class FontFace:
    """One OpenType face borrowing a pinned immutable font resource."""

    def __init__(self, source: bytes, index: int, family: str = "", style: str = "") -> None:
        self.family = family
        self.style = style
        handle = _lib.kara_font_new(source, len(source), index)
        if not handle:
            raise ValueError("invalid or unsupported OpenType face")
        self._source = source
        self._handle = _ptr(handle)
        self._release = finalize(self, _lib.kara_font_free, handle)

    def missing(self, text: str) -> list[int]:
        raw = text.encode()
        length = _size()
        ptr = _lib.kara_font_missing(self._handle, raw, len(raw), ctypes.byref(length))
        return cast(list[int], _loads(_response(ptr, length.value)))

    def run(self, text: str, options: tuple[float, ...], palt: bool, *, glyphs: bool = False, clusters: bool = False,
            fallbacks: tuple[FontFace, ...] = (), selectors: tuple[int, ...] = (), resolved: bool = False) -> bytes:
        raw = text.encode()
        length = _size()
        args = (ctypes.c_double * 6)(*options)
        flags = int(palt) | int(glyphs) << 1 | int(clusters) << 5 | int(resolved) << 9
        count = 1 + len(fallbacks)
        handles = ((_ptr * count)(self._handle, *(face._handle for face in fallbacks))
                   if fallbacks else ctypes.byref(self._handle))
        indices = (_uint * len(selectors))(*selectors) if selectors else None
        ptr = _lib.kara_font_layout(handles, count, indices, len(selectors) // 2, raw, len(raw),
                                    args, flags, ctypes.byref(length))
        data = _response(ptr, length.value)
        return b"" if clusters and data == b"null" else data


_lib.kara_font_outlines.argtypes = [_ptr, _size, ctypes.c_char_p, _size, _ptr, _uint, ctypes.POINTER(_size)]
_lib.kara_font_outlines.restype = _ptr


def font_outlines(faces: tuple[FontFace, ...], placements: bytes, options: tuple[float, ...],
                  bold: bool, italic: bool, *, bounds: bool = False) -> bytes:
    handles = (_ptr * len(faces))(*(f._handle for f in faces))
    args = (ctypes.c_double * 6)(*options)
    size = _size()
    flags = int(italic) << 3 | int(bold) << 6 | int(bounds) << 8
    ptr = _lib.kara_font_outlines(handles, len(faces), placements, len(placements), args, flags, ctypes.byref(size))
    return _response(ptr, size.value)


_lib.kara_positioned_path.argtypes = [ctypes.c_char_p, _size, _uint, _uint, ctypes.POINTER(_size)]
_lib.kara_positioned_path.restype = _ptr


def positioned_path(data: bytes, alignment: int, limit: int) -> bytes:
    size = _size()
    ptr = _lib.kara_positioned_path(data, len(data), alignment, min(limit, 0xffffffff), ctypes.byref(size))
    return _response(ptr, size.value)


_lib.kara_system_add_font.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_system_add_font.restype = _ptr
_lib.kara_system_primary_face.argtypes = [ctypes.c_char_p, _size, _uint, _uint, _uint, ctypes.POINTER(_size)]
_lib.kara_system_primary_face.restype = _ptr
_lib.kara_system_fallbacks.argtypes = [ctypes.c_char_p, _size, _uint, _uint, _ptr, _size, ctypes.POINTER(_size)]
_lib.kara_system_fallbacks.restype = _ptr


def system_add_font(data: bytes) -> str:
    size = _size()
    ptr = _lib.kara_system_add_font(data, len(data), ctypes.byref(size))
    return _response(ptr, size.value).decode()


def system_primary_face(family: str, bold: bool, italic: bool, codepoint: int) -> tuple[str | bytes, int, str, str]:
    raw = family.encode()
    size = _size()
    ptr = _lib.kara_system_primary_face(raw, len(raw), int(bold), int(italic), codepoint, ctypes.byref(size))
    buf = _response(ptr, size.value)
    kind = buf[0]
    index, fam_len = unpack_from("<II", buf, 1)
    pos = 9
    fam = buf[pos : pos + fam_len].decode()
    pos += fam_len
    (style_len,) = unpack_from("<I", buf, pos)
    pos += 4
    style = buf[pos : pos + style_len].decode()
    pos += style_len
    (src_len,) = unpack_from("<I", buf, pos)
    pos += 4
    src_bytes = buf[pos : pos + src_len]
    source: str | bytes = src_bytes if kind == 1 else src_bytes.decode()
    return source, int(index), fam, style


def system_fallback_selectors(family: str, bold: bool, italic: bool, codepoints: list[int]) -> dict[int, int]:
    raw = family.encode()
    count = len(codepoints)
    arr = (_uint * count)(*codepoints) if count else None
    size = _size()
    ptr = _lib.kara_system_fallbacks(raw, len(raw), int(bold), int(italic), arr, count, ctypes.byref(size))
    buf = _response(ptr, size.value)
    if not count:
        return {}
    selected = unpack_from(f"<{count}I", buf)
    return dict(zip(codepoints, selected, strict=True))


_lib.kara_export_ass_track.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _ptr, _size, _size]
_lib.kara_export_ass_track.restype = _ptr


_lib.kara_export_draws.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _ptr, _size]
_lib.kara_export_draws.restype = _ptr
_lib.kara_export_draws_file.argtypes = [*_lib.kara_export_draws.argtypes, _size]
_lib.kara_export_draws_file.restype = _ptr
_lib.kara_scene_resources.argtypes = _lib.kara_export_draws.argtypes
_lib.kara_scene_resources.restype = _ptr


_lib.kara_layout_tracks.argtypes = _lib.kara_export_draws.argtypes
_lib.kara_layout_tracks.restype = _ptr


def layout_tracks(payload: bytes, faces: tuple[FontFace, ...]) -> dict[str, object]:
    handles = (_ptr * len(faces))(*(face._handle for face in faces))
    length = _size()
    ptr = _lib.kara_layout_tracks(payload, len(payload), ctypes.byref(length), handles, len(faces))
    return cast(dict[str, object], _loads(_response(ptr, length.value)))


def export_draws(payload: bytes, faces: tuple[FontFace, ...], *, resources: bool = False) -> bytes:
    handles = (_ptr * len(faces))(*(face._handle for face in faces))
    length = _size()
    compile_scene = _lib.kara_scene_resources if resources else _lib.kara_export_draws
    ptr = compile_scene(payload, len(payload), ctypes.byref(length), handles, len(faces))
    return _hook_response(ptr, length.value)


_lib.kara_prepare_draws.argtypes = [*_lib.kara_export_draws.argtypes, ctypes.POINTER(_ptr)]
_lib.kara_prepare_draws.restype = _ptr
_lib.kara_compile_prepared.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _ptr, _uint]
_lib.kara_compile_prepared.restype = _ptr
_lib.kara_free_scene.argtypes = [_ptr]
_lib.kara_free_scene.restype = None


class PreparedDraws:
    def __init__(self, payload: bytes, faces: tuple[FontFace, ...]) -> None:
        handles = (_ptr * len(faces))(*(face._handle for face in faces))
        self._handle = _ptr()
        self._lock = Lock()
        size = _size()
        ptr = _lib.kara_prepare_draws(payload, len(payload), ctypes.byref(size), handles, len(faces),
                                      ctypes.byref(self._handle))
        _hook_response(ptr, size.value)
        self._release = finalize(self, _lib.kara_free_scene, self._handle)

    def compile(self, options: dict[str, object], *, resources: bool = False) -> bytes:
        settings = json.dumps(options, allow_nan=False, separators=(",", ":")).encode()
        with self._lock:
            if not self._release.alive:
                raise ValueError("prepared scene is closed")
            size = _size()
            ptr = _lib.kara_compile_prepared(settings, len(settings), ctypes.byref(size), self._handle, resources)
            return _hook_response(ptr, size.value)

    def close(self) -> None:
        with self._lock:
            self._release()


def write_scene_hook(payload: bytes, fd: int) -> None:
    length = _size()
    ptr = _lib.kara_export_draws_file(payload, len(payload), ctypes.byref(length), None, 0, _file_handle(fd))
    _hook_response(ptr, length.value)


def export_track(payload: bytes, faces: tuple[FontFace, ...], body_count: int) -> bytes:
    handles = (_ptr * len(faces))(*(face._handle for face in faces))
    length = _size()
    ptr = _lib.kara_export_ass_track(payload, len(payload), ctypes.byref(length), handles, len(faces), body_count)
    return _hook_response(ptr, length.value)


class HookByteLimit(ValueError):
    """The completed standalone Hook would exceed its caller's byte limit."""


def _hook_response(ptr: int, length: int) -> bytes:
    try:
        status = ctypes.c_ubyte.from_address(ptr).value
        if status == 4:
            error = int.from_bytes(ctypes.string_at(ptr + 1, 4), "little", signed=True)
            if sys.platform == "win32":
                raise ctypes.WinError(error)
            raise OSError(error, os.strerror(error))
        if status == 3:
            raise HookByteLimit("Hook byte budget exceeded")
        if status == 2:
            t, tile, owner, count, limit = unpack("<diiqq", ctypes.string_at(ptr + 5, 32))
            raise ValueError(f"Hook GPU work budget exceeded at {t:g}s in tile {tile}, draw {owner}: {count} > {limit}")
        data = ctypes.string_at(ptr + 1, length - 1)
        if status:
            raise ValueError(data.decode())
        return data
    finally:
        _lib.kara_free_bytes(ptr, length)


_AFFINE_INPUT = Struct("=16d")
_AFFINE_OUTPUT = ctypes.c_double * 8
_lib.kara_affine_samples.argtypes = [_uint, ctypes.c_char_p, _ptr, _size]
_lib.kara_affine_samples.restype = ctypes.c_int


def affine_sample(kind: int, base: tuple[float, ...], arguments: tuple[float, ...]) -> tuple[float, ...]:
    result = _AFFINE_OUTPUT()
    if _lib.kara_affine_samples(kind, _AFFINE_INPUT.pack(*base, *arguments), result, 1):
        raise ValueError("geometry and animation values must be finite")
    return cast(tuple[float, ...], tuple(result))


_lib.kara_glyph_samples.argtypes = [ctypes.c_char_p, _size, ctypes.c_char_p, _ptr, _size, _size, _uint]
_lib.kara_glyph_samples.restype = ctypes.c_int
_GLYPH_STEPS = ctypes.c_double * 18


def glyph_sample(name: bytes, base: tuple[float, ...], progress: float, parameters: tuple[float, ...],
                 *, custom: bool) -> tuple[float, ...]:
    output = _GLYPH_STEPS() if custom else _AFFINE_OUTPUT()
    n = len(parameters)
    if _lib.kara_glyph_samples(
        name, len(name), pack(f"={9+n}d", *base, progress, *parameters), output, 1, n, custom,
    ):
        raise ValueError("invalid glyph motion parameters or nonfinite sample")
    return cast(tuple[float, ...], tuple(output))


_lib.kara_glyph_envelope.argtypes = [_uint, _ptr, _size, ctypes.POINTER(_size)]
_lib.kara_glyph_envelope.restype = _ptr


def glyph_envelope(kind: int, state: tuple[float, ...], base: Affine2D, outer: Affine2D, inner: Affine2D,
                   parameters: tuple[float, ...]) -> bytes:
    fields = array("d", state)
    for m in (base, outer, inner):
        fields.extend((m.a, m.b, m.c, m.d, m.tx, m.ty))
    fields.extend(parameters)
    length = _size()
    ptr = _lib.kara_glyph_envelope(kind, *fields.buffer_info(), ctypes.byref(length))
    if not ptr:
        raise ValueError("invalid glyph motion bounds")
    try:
        return ctypes.string_at(ptr, length.value)
    finally:
        _lib.kara_free_bytes(ptr, length.value)


_CONTOUR = Struct("<IIdd")
_LINE = Struct("<Bdd")
_CUBIC = Struct("<B6d")
_lib.kara_path.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint, _double, _uint]
_lib.kara_path.restype = _ptr


def _path_bytes(contours: tuple[Contour, ...]) -> bytes:
    payload = bytearray()
    for contour in contours:
        payload.extend(_CONTOUR.pack(contour.closed, len(contour.segments), contour.start.x, contour.start.y))
        for segment in contour.segments:
            if isinstance(segment, CubicSegment):
                a, b, c = segment.control1, segment.control2, segment.end
                payload.extend(_CUBIC.pack(3, a.x, a.y, b.x, b.y, c.x, c.y))
            else:
                payload.extend(_LINE.pack(1, segment.end.x, segment.end.y))
    return bytes(payload)


_lib.kara_path_edit.argtypes = [ctypes.c_char_p, _size, ctypes.c_char_p, _size, ctypes.POINTER(_size),
                                _uint, _double, _uint, _uint]
_lib.kara_path_edit.restype = _ptr
_lib.kara_polyline.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _uint, _double, _double, _uint]
_lib.kara_polyline.restype = _ptr


def polyline(data: bytes, op: int, a: float = 0., b: float = 0., count: int = 0) -> bytes:
    length = _size()
    ptr = _lib.kara_polyline(data, len(data), ctypes.byref(length), op, a, b, min(count, 0xffffffff))
    return _response(ptr, length.value)


def path_edit(path: VectorPath, op: int, *, second: bytes = b"", arg: float = 0.,
              count: int = 0, limit: int = 4096) -> bytes:
    data = _path_bytes(path.contours)
    length = _size()
    ptr = _lib.kara_path_edit(data, len(data), second, len(second), ctypes.byref(length), op,
                              arg, min(count, 0xffffffff), min(limit, 0xffffffff))
    return _response(ptr, length.value)


def decoded_path(data: bytes) -> VectorPath | None:
    contours = []
    offset = 0
    while offset < len(data):
        closed, count, x, y = _CONTOUR.unpack_from(data, offset)
        offset += _CONTOUR.size
        segments: list[Segment2D] = []
        for _ in range(count):
            if data[offset] == 1:
                _, a, b = _LINE.unpack_from(data, offset)
                segments.append(LineSegment(Vec2(a, b)))
                offset += _LINE.size
            else:
                _, a, b, c, d, e, f = _CUBIC.unpack_from(data, offset)
                segments.append(CubicSegment(Vec2(a, b), Vec2(c, d), Vec2(e, f)))
                offset += _CUBIC.size
        contours.append(Contour(Vec2(x, y), tuple(segments), bool(closed)))
    return VectorPath(tuple(contours)) if contours else None


_lib.kara_cue_icon.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _double, _double, _uint]
_lib.kara_cue_icon.restype = _ptr


@lru_cache(maxsize=256)
def guide_projection(path: VectorPath, slope: float, pivot: float) -> tuple[float, float]:
    return cast(tuple[float, float], unpack("<2d", path_edit(path, 9, arg=slope, second=pack("<d", pivot))))


@lru_cache(maxsize=128)
def place_guide(path: VectorPath, size: float, baseline: float, advance: float) -> tuple[
    VectorPath, tuple[float, float, float, float, float],
]:
    data = path_edit(path, 8, arg=size, second=pack("<dd", baseline, advance))
    result = decoded_path(data[40:])
    assert result is not None
    return result, cast(tuple[float, float, float, float, float], unpack("<5d", data[:40]))


@lru_cache(maxsize=128)
def cue_path(shape: str, width: float, height: float, *, sprite: bool = False) -> VectorPath:
    name = shape.encode()
    length = _size()
    ptr = _lib.kara_cue_icon(name, len(name), ctypes.byref(length), width, height, sprite)
    path = decoded_path(_response(ptr, length.value))
    assert path is not None
    return path


_lib.kara_raster_fill.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _double, _double, _uint, _uint, _uint]
_lib.kara_raster_fill.restype = _ptr


def raster_fill(contours: tuple[Contour, ...], left: int, top: int, width: int, height: int, budget: int) -> bytes:
    payload = _path_bytes(contours)
    length = _size()
    ptr = _lib.kara_raster_fill(payload, len(payload), ctypes.byref(length), left, top, width, height,
                                min(budget, 0xffffffff))
    return _response(ptr, length.value)


_lib.kara_raster_stroke.argtypes = [*_lib.kara_raster_fill.argtypes, _double]
_lib.kara_raster_stroke.restype = _ptr


def raster_stroke(contours: tuple[Contour, ...], left: int, top: int, width: int, height: int,
                  budget: int, radius: float) -> bytes:
    payload = _path_bytes(contours)
    length = _size()
    ptr = _lib.kara_raster_stroke(payload, len(payload), ctypes.byref(length), left, top, width, height,
                                  min(budget, 0xffffffff), radius)
    return _response(ptr, length.value)


_lib.kara_mask_planes.argtypes = [ctypes.c_char_p, ctypes.c_char_p, _size, _uint, _uint, _double,
                                  _uint, _double, _double, ctypes.POINTER(_size)]
_lib.kara_mask_planes.restype = _ptr
_MASK_HEADER = Struct("<2i3I")
_lib.kara_path_paint.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size), _double, _double,
                                 _uint, _double, _double, _uint]
_lib.kara_path_paint.restype = _ptr


def path_paint(contours: tuple[Contour, ...], border: float, blur: float, flags: int,
               dx: float, dy: float, budget: int) -> Iterator[tuple[int, int, int, int, int, bytes]]:
    payload = _path_bytes(contours)
    length = _size()
    ptr = _lib.kara_path_paint(payload, len(payload), ctypes.byref(length), border, blur, flags, dx, dy,
                               min(budget, 0xffffffff))
    return _mask_images(_response(ptr, length.value))


def mask_planes(fill: bytes, stroke: bytes | None, width: int, height: int, sigma: float, flags: int,
                dx: float = 0, dy: float = 0) -> Iterator[tuple[int, int, int, int, int, bytes]]:
    if stroke is not None and len(stroke) != len(fill):
        raise ValueError("stroke and fill must share their raster bounds")
    length = _size()
    ptr = _lib.kara_mask_planes(fill, stroke, len(fill), width, height, sigma, flags, dx, dy, ctypes.byref(length))
    return _mask_images(_response(ptr, length.value))


def _mask_images(data: bytes) -> Iterator[tuple[int, int, int, int, int, bytes]]:
    offset = 0
    while offset < len(data):
        x, y, w, h, kind = cast(tuple[int, int, int, int, int], _MASK_HEADER.unpack_from(data, offset))
        offset += _MASK_HEADER.size
        end = offset + w * h
        yield x, y, w, h, kind, data[offset:end]
        offset = end


def vector_path(contours: tuple[Contour, ...], operation: int, argument: float = 0, limit: int = 4096) -> array[float]:
    payload = _path_bytes(contours)
    length = _size()
    ptr = _lib.kara_path(payload, len(payload), ctypes.byref(length), operation, argument, min(limit, 0xffffffff))
    result = array("d")
    result.frombytes(_response(ptr, length.value))
    if sys.byteorder != "little":
        result.byteswap()
    return result


_lib.kara_records_new.argtypes = [_uint]
_lib.kara_records_new.restype = _ptr
_lib.kara_records_free.argtypes = [_ptr]
_lib.kara_records_free.restype = None
_lib.kara_records_add.argtypes = [_ptr, _ptr, _size, ctypes.c_char_p, _uint, _uint]
_lib.kara_records_add.restype = ctypes.c_int
_lib.kara_records_section.argtypes = [_ptr, _uint, ctypes.POINTER(_size)]
_lib.kara_records_section.restype = _ptr






def _span_response(ptr: int, length: int) -> tuple[bool, bytes]:
    try:
        status = ctypes.c_ubyte.from_address(ptr).value
        data = ctypes.string_at(ptr + 1, length - 1)
    finally:
        _lib.kara_free_bytes(ptr, length)
    if status == 255:
        raise ValueError(data.decode())
    return bool(status), data


_lib.kara_fixed_register.argtypes = [_ptr, _ptr, _size, _ptr]
_lib.kara_fixed_register.restype = ctypes.c_int
_lib.kara_resolved_draws.argtypes = [_ptr, ctypes.c_char_p, _size, _uint, ctypes.POINTER(_size)]
_lib.kara_resolved_draws.restype = _ptr


_lib.kara_clip_windows.argtypes = [ctypes.c_char_p, _size, _double, _double, _double, ctypes.POINTER(_size)]
_lib.kara_clip_windows.restype = _ptr

_lib.kara_merge_color_strips.argtypes = [ctypes.c_char_p, _size, _size, _ptr, _ptr]
_lib.kara_merge_color_strips.restype = ctypes.c_int


def merge_color_strips(tracks: list[bytes]) -> tuple[tuple[int, ...], tuple[tuple[float, tuple[float, ...]], ...]] | None:
    if len(tracks) < 2 or not tracks[0] or any(len(t) != len(tracks[0]) for t in tracks):
        return None
    records = b"".join(tracks)
    keys = len(tracks[0]) // 40
    width = len(tracks) + 4
    order = array("I", [0]) * len(tracks)
    rows = array("d", [0.]) * (keys * width)
    status = _lib.kara_merge_color_strips(records, len(tracks), keys,
                                          order.buffer_info()[0], rows.buffer_info()[0])
    if status < 0:
        raise ValueError("invalid color strip rectangle track")
    if not status:
        return None
    return tuple(order), tuple((rows[i], tuple(rows[i+1:i+width])) for i in range(0, len(rows), width))


_lib.kara_validate_rectangles.argtypes = [ctypes.c_char_p, _size]
_lib.kara_validate_rectangles.restype = ctypes.c_int
_lib.kara_rectangle_at.argtypes = [ctypes.c_char_p, _size, _double, _uint, _ptr]
_lib.kara_rectangle_at.restype = ctypes.c_int


_lib.kara_wipe_partition.argtypes = [ctypes.c_char_p, ctypes.c_char_p, _size]
_lib.kara_wipe_partition.restype = ctypes.c_int


def wipe_partition(a: bytes, b: bytes) -> int:
    if len(a) != len(b):
        return -1
    return int(_lib.kara_wipe_partition(a, b, len(a) // 40))


def little_doubles(values: array[float]) -> bytes:
    if sys.byteorder != "little":
        values = values[:]
        values.byteswap()
    return values.tobytes()


def unpack_rectangles(data: bytes) -> tuple[tuple[float, tuple[float, float, float, float]], ...]:
    return tuple((float(t), (float(l), float(top), float(r), float(b)))
                 for t, l, top, r, b in iter_unpack("<5d", data))


def rectangle_records(keys: tuple[tuple[float, tuple[float, float, float, float]], ...]) -> bytes:
    records = array("d")
    for time, (left, top, right, bottom) in keys:
        records.extend((time, left, top, right, bottom))
    return _validated_rectangles(little_doubles(records))


_RECTANGLE_ERRORS = ("invalid lyric wipe geometry or timing", "rectangle keyframes cannot be empty",
                     "geometry and animation values must be finite", "rectangle keyframes cannot have inverted bounds",
                     "rectangle keyframe times must be nondecreasing", "rectangle resets require at most two keys at a time")


def _validated_rectangles(records: bytes) -> bytes:
    status = _lib.kara_validate_rectangles(records, len(records) // 40)
    if status:
        raise ValueError(_RECTANGLE_ERRORS[status])
    return records


def rectangle_at(records: bytes, time: float, before: bool) -> tuple[float, float, float, float]:
    out = (_double * 4)()
    if _lib.kara_rectangle_at(records, len(records) // 40, time, before, out):
        raise ValueError("geometry and animation values must be finite")
    return float(out[0]), float(out[1]), float(out[2]), float(out[3])


_lib.kara_rectangle_rows.argtypes = [ctypes.c_char_p, _size, _ptr]
_lib.kara_rectangle_rows.restype = None


def rectangle_rows(records: bytes) -> tuple[float, float]:
    out = (_double * 2)()
    _lib.kara_rectangle_rows(records, len(records) // 40, out)
    return float(out[0]), float(out[1])


_lib.kara_lyric_wipe_layers.argtypes = [_ptr, _size, _uint, _double, ctypes.POINTER(_size)]
_lib.kara_lyric_wipe_layers.restype = _ptr


def lyric_wipe_layers(
    geometry: tuple[float, ...], passes: Iterable[tuple[float, float, float]], *,
    reverse: bool, vertical: bool, halo_padding: float | None,
) -> tuple[bytes, bytes, bytes | None]:
    data = array("d", geometry)
    for part in passes:
        data.extend(part)
    flags = int(reverse) | int(vertical) << 2 | int(halo_padding is not None) << 3
    size = _size()
    ptr = _lib.kara_lyric_wipe_layers(*data.buffer_info(), flags, 0. if halo_padding is None else halo_padding, ctypes.byref(size))
    if not ptr:
        raise ValueError(_RECTANGLE_ERRORS[size.value])
    try:
        result = ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    count = len(result) // (80 if halo_padding is None else 96)
    width = count * 40
    return (result[:width], result[width:2 * width],
            result[2 * width:] if halo_padding is not None else None)


_lib.kara_replacement_clock.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_replacement_clock.restype = _ptr
_lib.kara_replacement_paint.argtypes = [_ptr, _size, _size, _size, _uint, ctypes.POINTER(_size)]
_lib.kara_replacement_paint.restype = _ptr


def replacement_clock(fragment: tuple[float, float], delay: float, reverse: bool,
                      passes: list[tuple[float, float, float, float, int]]) -> tuple[tuple[float, float], ...]:
    points = _json_request(_lib.kara_replacement_clock, {
        "fragment": fragment, "delay": delay, "reverse": reverse, "passes": passes,
    })
    return tuple((float(t), float(p)) for t, p in _loads(points))


def replacement_paint(points: tuple[tuple[float, float], ...], inks: list[_BoxValues],
                      glyphs: list[tuple[Affine2D, float]], slope: float, padding: float,
                      reverse: bool) -> Iterator[tuple[Vec2, bytes]]:
    data = array("d", (slope, padding))
    for box in inks:
        data.extend(box)
    for transform, clock in glyphs:
        data.extend((transform.a, transform.b, transform.c, transform.d, transform.tx, transform.ty, clock))
    for point in points:
        data.extend(point)
    size = _size()
    ptr = _lib.kara_replacement_paint(*data.buffer_info(), len(inks), len(glyphs), reverse, ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid replacement sweep geometry or clock")
    try:
        result = ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    start = len(glyphs) * 16
    stride = len(points) * 16
    for i in range(len(glyphs)):
        axis = Vec2(*unpack_from("<dd", result, i * 16))
        yield axis, result[start:start + stride]
        start += stride


def _little_doubles(data: bytes) -> array[float]:
    result = array("d")
    result.frombytes(data)
    if sys.byteorder != "little":
        result.byteswap()
    return result


_lib.kara_edit_rectangles.argtypes = [ctypes.c_char_p, _size, _size, _uint, ctypes.POINTER(_size)]
_lib.kara_edit_rectangles.restype = _ptr


def edit_rectangles(records: bytes, operation: int, args: Iterable[float]) -> bytes:
    data = records + little_doubles(array("d", args))
    size = _size()
    ptr = _lib.kara_edit_rectangles(data, len(data) // 8, len(records) // 40, operation, ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid rectangle edit geometry or clocks")
    try:
        return ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)


_lib.kara_retime_glyph.argtypes = [_double] * 9 + [_uint]
_lib.kara_retime_glyph.restype = ctypes.c_int


@lru_cache(maxsize=1024)
def retime_glyph(old_start: float, old_end: float, start: float, end: float, ink_start: float,
                 ink_end: float, origin: float, first: float, last: float, flags: int) -> int:
    return int(_lib.kara_retime_glyph(old_start, old_end, start, end, ink_start, ink_end, origin, first, last, flags))


type _InkPlan = tuple[list[tuple[int, bool, int | None, list[int]]], list[tuple[int, float, list[float]]]]
_lib.kara_glyph_paint_edits.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_glyph_paint_edits.restype = _ptr


def glyph_paint_edits(inks: list[tuple[int | None, float]], edits: list[dict[str, object]]) -> _InkPlan:
    return cast(_InkPlan, _loads(_json_request(_lib.kara_glyph_paint_edits, {"inks": inks, "edits": edits})))


_lib.kara_release_rectangles.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_release_rectangles.restype = _ptr


def release_rectangles(tracks: Iterable[tuple[bytes, float, list[float]]]) -> Iterator[bytes]:
    data = b"".join(part for keys, origin, times in tracks for part in (
        pack(f"<{3 + len(times)}d", len(keys) // 40, len(times), origin, *times), keys,
    ))
    if not data:
        return
    size = _size()
    ptr = _lib.kara_release_rectangles(data, len(data) // 8, ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid rectangle release geometry or clocks")
    try:
        output = ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    yield from _rectangle_tracks(output)


def _rectangle_tracks(output: bytes) -> Iterator[bytes]:
    i = 0
    while i < len(output):
        end = i + 8 + 40 * int(unpack_from("<d", output, i)[0])
        yield output[i+8:end]
        i = end


_lib.kara_scanline_strips.argtypes = [_ptr, _size, _double, _double, _double, _double, _uint, ctypes.POINTER(_size)]
_lib.kara_scanline_strips.restype = _ptr


def scanline_strips(tracks: array[float], width: float, softness: float,
                    top: float, bottom: float, *, sides: bool, same_coverage: bool, same_paint: bool,
                    reverse: bool) -> Iterator[tuple[float, bool, bool, bytes]]:
    count = len(tracks) // 3
    flags = int(sides) | int(same_coverage) << 1 | int(same_paint) << 2 | int(reverse) << 3
    size = _size()
    ptr = _lib.kara_scanline_strips(tracks.buffer_info()[0], count, width, softness, top, bottom,
                                    flags, ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid scanline strip geometry or clocks")
    try:
        output = ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    stride = 40 * (3 + count)
    for i in range(0, len(output), stride):
        strength, paint, host = unpack_from("<3d", output, i + 16)
        yield float(strength), bool(paint), bool(host), output[i+40:i+stride]


class ScanlineLayerPlan(TypedDict):
    rim: bool
    paired: bool
    fullHeight: bool
    action: Literal["tint", "overlay", "strips", "outsideStrips", "cappedStrips"]


class ScanlinePaintPlan(TypedDict):
    pen: float | None
    padding: float
    disjoint: list[ScanlineLayerPlan]
    overlapping: list[ScanlineLayerPlan]


_lib.kara_scanline_paint.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_scanline_paint.restype = _ptr
_lib.kara_scanline_glyph_bands.argtypes = [_ptr, _size, _ptr, _size, _double, _uint, ctypes.POINTER(_size)]
_lib.kara_scanline_glyph_bands.restype = _ptr


@lru_cache(maxsize=256)
def scanline_paint(*, mode: str, brightness: float, border: float, opacity: float,
                   rims: tuple[tuple[float, float] | None, ...], host: tuple[float, float, float] | None,
                   feather: float, softness: float, keyed_pair: bool, face_compatible: bool, rim_compatible: bool,
                   solid_face: bool, solid_rim: bool, adjustable: bool, shader: bool, transformed: bool) -> ScanlinePaintPlan:
    return cast(ScanlinePaintPlan, _loads(_json_request(_lib.kara_scanline_paint, {
        "mode":mode, "brightness":brightness, "border":border, "opacity":opacity, "rims":rims, "host":host,
        "feather":feather, "softness":softness, "keyedPair":keyed_pair, "faceCompatible":face_compatible,
        "rimCompatible":rim_compatible, "solidFace":solid_face, "solidRim":solid_rim, "adjustable":adjustable,
        "shader":shader, "transformed":transformed,
    })))


class BandPath:
    def __init__(self, data: bytes, start: int, count: int) -> None:
        stop = start + count * 24
        self.records = _little_doubles(data[start:stop])
        self.front = data[stop:stop + count * 16]
        self.inverse_scale = data[stop + count * 16:stop + count * 32]


_lib.kara_cut_scanline_masks.argtypes = [ctypes.c_char_p, _size, _size, _size, _double, _uint, ctypes.POINTER(_size)]
_lib.kara_cut_scanline_masks.restype = _ptr


def cut_scanline_masks(left: bytes, right: bytes, paths: tuple[BandPath, ...], width: float,
                       rows: tuple[float, float] | None) -> tuple[tuple[bytes, ...], tuple[bytes, ...]]:
    parts = [left, right]
    if rows is not None:
        parts.append(pack("<dd", *rows))
    for path in paths:
        parts.extend((pack("<d", len(path.records) // 3), little_doubles(path.records)))
    data = b"".join(parts)
    size = _size()
    ptr = _lib.kara_cut_scanline_masks(data, len(data), len(left) // 40, len(right) // 40,
                                      width, rows is not None, ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid rectangle edit geometry or clocks")
    try:
        tracks = tuple(_rectangle_tracks(ctypes.string_at(ptr, size.value)))
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    n = len(tracks) // 2
    return tracks[:n], tracks[n:]


_lib.kara_scanline_row.argtypes = [ctypes.c_char_p, _size]
_lib.kara_scanline_row.restype = _ptr
_lib.kara_scanline_row_free.argtypes = [_ptr]
_lib.kara_scanline_row_free.restype = None


class ScanlineRow:
    def __init__(self, units: list[dict[str, object]], glyphs: list[dict[str, object]],
                 *, reverse: bool, transformed: bool) -> None:
        data = json.dumps({"units": units, "glyphs": glyphs, "reverse": reverse, "transformed": transformed},
                          allow_nan=False, separators=(",", ":")).encode()
        handle = _lib.kara_scanline_row(data, len(data))
        if not handle:
            raise ValueError("invalid scanline row geometry or timing")
        self._handle = _ptr(handle)
        self._release = finalize(self, _lib.kara_scanline_row_free, handle)

    def paint(self, glyph: int, ink: tuple[float, float, float, float], cell_top: float, pen: Vec2, scale: Vec2,
              slope: float, pivot_y: float, origin: float, width: float, style: ScanlinePaintPlan, resume: float | None,
              pulses: Iterable[tuple[int, float, float, float, float, float]],
              ) -> tuple[float, float, list[ScanlineLayerPlan], tuple[BandPath, ...]]:
        size = _size()
        geometry = array("d", (*ink, cell_top, pen.x, pen.y, scale.x, scale.y, slope, pivot_y, origin, width, style["padding"]))
        for pulse in pulses:
            geometry.extend(pulse)
        ptr = _lib.kara_scanline_glyph_bands(self._handle, glyph, *geometry.buffer_info(), resume or 0.,
                                             resume is not None, ctypes.byref(size))
        if not ptr:
            raise ValueError("invalid scanline band geometry or timing")
        try:
            data = ctypes.string_at(ptr, size.value)
        finally:
            _lib.kara_free_bytes(ptr, size.value)
        top, bottom, disjoint = unpack_from("<3d", data)
        paths = []
        cursor = 24
        while cursor < len(data):
            length = int(unpack_from("<d", data, cursor)[0])
            cursor += 8
            paths.append(BandPath(data, cursor, length))
            cursor += length * 56
        return float(top), float(bottom), style["disjoint"] if disjoint else style["overlapping"], tuple(paths)


def clip_windows(keys: bytes, origin: float, first: float, stop: float) -> Iterator[tuple[float, float]]:
    size = _size()
    ptr = _lib.kara_clip_windows(keys, len(keys), origin, first, stop, ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid rectangle visibility window")
    try:
        windows = ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    return ((float(a), float(b)) for a, b in iter_unpack("<dd", windows))


class RecordTable:
    """Float texture interner shared by normal and relocatable Hook groups."""

    def __init__(self, base: int) -> None:
        self._handle = _lib.kara_records_new(base)
        if not self._handle:
            raise ValueError("invalid Hook record base")
        self._release = finalize(self, _lib.kara_records_free, self._handle)

    def register_stroke(self, grid: tuple[float, ...], parameters: tuple[float, ...]) -> int:
        if len(parameters) != 11:
            raise ValueError("invalid fixed stroke parameters")
        cells, params = array("f", grid), array("d", parameters)
        idx = int(_lib.kara_fixed_register(self._handle, *cells.buffer_info(), params.buffer_info()[0]))
        if idx < 0:
            raise ValueError("invalid fixed stroke grid")
        return idx

    def add(self, record: tuple[float, ...]) -> int:
        packed = array("f", record)
        address = int(_lib.kara_records_add(self._handle, *packed.buffer_info(), b"", 0, 0))
        if address < 0:
            raise ValueError("hook data texture is full; export a shorter interval")
        return address

    def resolved(self, payload: bytes, flags: int) -> tuple[bool, bytes]:
        count = _size()
        ptr = _lib.kara_resolved_draws(self._handle, payload, len(payload), flags, ctypes.byref(count))
        return _span_response(ptr, count.value)

    def _section(self, index: int) -> bytes:
        count = _size()
        ptr = _lib.kara_records_section(self._handle, index, ctypes.byref(count))
        return ctypes.string_at(ptr, 4 * count.value)

    def records(self) -> bytes:
        return self._section(0)

    def sites(self, kind: int) -> array[int]:
        result = array("I")
        result.frombytes(self._section(kind))
        return result


_lib.kara_atlas_new.argtypes = []
_lib.kara_atlas_new.restype = _ptr
_lib.kara_atlas_add.argtypes = [_ptr, _uint, _uint, ctypes.c_char_p, _size]
_lib.kara_atlas_add.restype = ctypes.c_int
_lib.kara_atlas_pixels.argtypes = [_ptr, ctypes.POINTER(_size)]
_lib.kara_atlas_pixels.restype = _ptr
_lib.kara_atlas_free.argtypes = [_ptr]
_lib.kara_atlas_free.restype = None


class MaskAtlas:
    """Own the Rust coverage atlas for a single export."""

    def __init__(self) -> None:
        self._handle = int(_lib.kara_atlas_new())
        self._release = finalize(self, _lib.kara_atlas_free, self._handle)

    def add(self, width: int, height: int, pixels: bytes) -> tuple[int, int]:
        address = int(_lib.kara_atlas_add(self._handle, width, height, pixels, len(pixels)))
        if address < 0:
            raise ValueError({
                -1: "hook mask exceeds 2048 pixels in width",
                -2: "hook mask atlas is full; export a shorter interval",
                -3: "invalid hook mask dimensions or pixel count",
            }[address])
        return address % 2048, address // 2048

    @property
    def data(self) -> bytes:
        length = _size()
        ptr = _lib.kara_atlas_pixels(self._handle, ctypes.byref(length))
        return ctypes.string_at(ptr, length.value)


_lib.kara_fit_lyric_row.argtypes = [ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_fit_lyric_row.restype = _ptr
_RULE_FIT = Struct("<5dI")
_RULE = Struct("<I3dI")
_NODE_CLOCK = Struct("<3d")
_BOUND = Struct("<dI")
_POSITION = Struct("<dd")
_COUNT = Struct("<I")
type _FittedRule = tuple[bool, float, list[tuple[float, float]]]


def _timeline_tables(data: bytes) -> tuple[list[array[int]], array[int]]:
    words = array("I")
    words.frombytes(data)
    if sys.byteorder != "little":
        words.byteswap()
    pos = 1
    timelines = []
    for _ in range(words[0]):
        stop = pos + 1 + words[pos]
        timelines.append(words[pos+1:stop])
        pos = stop
    return timelines, words[pos:]


def fit_lyric_row(
    fit: tuple[float, float, float, float, float, bool], clocks: list[tuple[float, float, float]],
    rules: list[tuple[int, float, float, float, tuple[int, ...]]],
) -> tuple[list[_FittedRule | None], list[array[int]], array[int]]:
    payload = bytearray(_RULE_FIT.pack(*fit))
    payload.extend(_COUNT.pack(len(clocks)))
    for clock in clocks:
        payload.extend(_NODE_CLOCK.pack(*clock))
    for flags, at, duration, offset, aliases in rules:
        payload.extend(_RULE.pack(flags, at, duration, offset, len(aliases)))
        payload.extend(pack(f"<{len(aliases)}I", *aliases))
    size = _size()
    ptr = _lib.kara_fit_lyric_row(bytes(payload), len(payload), ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid lyric rule or alias clock")
    try:
        data = ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    pos = 0
    plans: list[_FittedRule | None] = []
    for _ in rules:
        (status,) = _COUNT.unpack_from(data, pos)
        pos += _COUNT.size
        if not status:
            plans.append(None)
            continue
        fraction, count = _BOUND.unpack_from(data, pos)
        pos += _BOUND.size
        end = pos + count * _POSITION.size
        plans.append((status == 2, fraction, list(_POSITION.iter_unpack(data[pos:end]))))
        pos = end
    timelines, slots = _timeline_tables(data[pos:])
    return plans, timelines, slots


_lib.kara_motion_intervals.argtypes = [ctypes.c_char_p, _size, _double, _double, ctypes.POINTER(_size)]
_lib.kara_motion_intervals.restype = _ptr
_WINDOW_CLIP = Struct("<dddII")
_WINDOW_HEADER = Struct("<ddII")


@lru_cache(maxsize=2048)
def motion_intervals(
    first: float, stop: float, schedule: tuple[tuple[float, float, float, bool, bool, bool], ...],
) -> tuple[tuple[float, float, tuple[int, ...], bool], ...]:
    clips = b"".join(_WINDOW_CLIP.pack(origin, start, end, varies | (compose << 1) | (hold << 2), 0)
                     for origin, start, end, varies, compose, hold in schedule)
    size = _size()
    ptr = _lib.kara_motion_intervals(clips, len(schedule), first, stop, ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid animation clock")
    try:
        buf = ctypes.string_at(ptr, size.value)
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    windows = []
    offset = 0
    while offset < len(buf):
        lo, hi, composed, count = _WINDOW_HEADER.unpack_from(buf, offset)
        offset += _WINDOW_HEADER.size
        end = offset + 4 * count
        windows.append((float(lo), float(hi), tuple(int(i) for (i,) in iter_unpack("<I", buf[offset:end])), bool(composed)))
        offset = end
    return tuple(windows)


_lib.kara_clip_conflict.argtypes = [ctypes.c_char_p, _size]
_lib.kara_clip_conflict.restype = _uint
_lib.kara_check_visual_clips.argtypes = [ctypes.c_char_p, _size, _double, _double, _uint]
_lib.kara_check_visual_clips.restype = _uint
_lib.kara_bind_visual_timelines.argtypes = [ctypes.c_char_p, _size, ctypes.c_char_p, _size, ctypes.POINTER(_size)]
_lib.kara_bind_visual_timelines.restype = _ptr
_lib.kara_timeline_plan.argtypes = [ctypes.c_char_p, _size, _double, ctypes.POINTER(_size)]
_lib.kara_timeline_plan.restype = _ptr


_lib.kara_sample_timeline.argtypes = [
    ctypes.c_char_p, ctypes.c_char_p, _size, ctypes.c_char_p, _double, ctypes.POINTER(_double),
]
_lib.kara_sample_timeline.restype = ctypes.c_int


_lib.kara_interpolate_state.argtypes = [
    ctypes.c_char_p, ctypes.c_char_p, _uint, _double, ctypes.POINTER(_double),
]
_lib.kara_interpolate_state.restype = ctypes.c_bool


def interpolate_state(base: bytes, targets: bytes, mask: int, progress: float) -> tuple[float, ...] | None:
    assert len(base) == len(targets) == 152
    result = (_double * 19)()
    if _lib.kara_interpolate_state(base, targets, mask, progress, result):
        return cast(tuple[float, ...], tuple(result))
    return None


def sample_timeline(clips: bytes, operations: bytes, base: bytes, time: float) -> tuple[int, tuple[float, ...]]:
    count = len(clips) // 24
    assert len(clips) == count * 24 and len(operations) == count * 160 and len(base) == 152
    result = (_double * 19)()
    mask = _lib.kara_sample_timeline(clips, operations, count, base, time, result)
    return int(mask), cast(tuple[float, ...], tuple(result)) if mask > 0 else ()


def clip_conflict(clips: bytes) -> int:
    assert len(clips) % 24 == 0
    return int(_lib.kara_clip_conflict(clips, len(clips) // 24))


def check_visual_clips(clips: bytes, origin: float, end: float, reference: int) -> int:
    return int(_lib.kara_check_visual_clips(clips, len(clips) // 24, origin, end, reference))


def bind_visual_timelines(catalog: bytes, nodes: bytes) -> tuple[list[array[int]], list[tuple[int, int]]]:
    size = _size()
    ptr = _lib.kara_bind_visual_timelines(catalog, len(catalog) // 24, nodes, len(nodes), ctypes.byref(size))
    if not ptr:
        raise ValueError("invalid visual timeline clocks or clip references")
    try:
        definitions, nodes_and_status = _timeline_tables(ctypes.string_at(ptr, size.value))
    finally:
        _lib.kara_free_bytes(ptr, size.value)
    return definitions, list(zip(nodes_and_status[::2], nodes_and_status[1::2], strict=True))



def timeline_plan(clips: bytes, time: float) -> Iterator[tuple[int, int, int, float]]:
    assert len(clips) % 24 == 0
    length = _size()
    ptr = _lib.kara_timeline_plan(clips, len(clips) // 24, time, ctypes.byref(length))
    try:
        data = ctypes.string_at(ptr, length.value)
    finally:
        _lib.kara_free_bytes(ptr, length.value)
    return cast(Iterator[tuple[int, int, int, float]], iter_unpack("<IIId", data))
