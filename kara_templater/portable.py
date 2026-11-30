"""Compile the same declarative lyric track on the desktop and in Wasm."""

import json
from array import array
from collections.abc import Mapping, Sequence
from pathlib import Path
from struct import pack
from typing import TYPE_CHECKING, Self

from . import _core
from .ass import Document
from .parameters import LengthExpr, TimeExpr

try:
    import orjson
except ImportError:
    orjson = None

if TYPE_CHECKING:
    from .document_lyrics import LyricSegment
    from .lyrics.tracks import LyricSource


def _segment(source: LyricSegment) -> dict[str, object]:
    segment: dict[str, object] = {"time": [source.timing.start, source.timing.end]}
    if source.ruby is not None:
        segment.update(reading=source.ruby.source.text, mode=source.ruby.mode)
    return segment


def _source_line(source: LyricSource) -> dict[str, object]:
    if source.record_index is not None:
        raise ValueError("structured inputs must be sources without ASS record ownership")
    lyrics = source.lyrics
    return {
        "id": source.id, "chapter": source.chapter, "display": [source.display.start, source.display.end],
        "style": source.style, "actor": source.actor, "effect": source.effect,
        "text": lyrics.body.text,
        "units": [
            {"range": [u.start, u.end], "repeat": u.repeat, "segments": [_segment(s) for s in u.segments]}
            for u in lyrics.units
        ],
        "cues": [{"id": c.id, "preset": c.preset, "offset": c.offset, "placement": c.placement}
                 for c in lyrics.body.cues],
    }


def _source(source: str | Document | Mapping[str, object]) -> object:
    if isinstance(source, Document):
        ass = source.dumps()
        if source.lyric_sources or source.bpm is not None:
            return {"ass": ass, "lines": [_source_line(s) for s in source.lyric_sources], "bpm": source.bpm}
        return ass
    return source if isinstance(source, str) else dict(source)


def _faces(fonts: Sequence[bytes | tuple[bytes, int]]) -> tuple[_core.FontFace, ...]:
    faces = []
    for item in fonts:
        data, index = (item, 0) if isinstance(item, bytes) else item
        if type(index) is not int or not 0 <= index <= 0xffffffff:
            raise ValueError("invalid OpenType collection index")
        faces.append(_core.FontFace(data, index))
    return tuple(faces)


def _portable_value(value: object) -> object:
    if isinstance(value, (LengthExpr, TimeExpr)):
        return value.to_portable()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _scene_payload(scene: Mapping[str, object], mask_bytes: bytearray | bytes = b"", *, authored: bool = True) -> bytes:
    paths = scene.get("paths")
    buffers = []
    if isinstance(paths, Mapping):
        buffers = [(name, value) for name, value in paths.items() if isinstance(value, bytes)]
        if buffers:
            scene = {**scene, "paths": {name: value for name, value in paths.items() if not isinstance(value, bytes)},
                     "packedPaths": [(name, len(data)) for name, data in buffers]}
    definitions = scene.get("definitions")
    key_buffers: list[bytes] = []
    if isinstance(definitions, Mapping) and isinstance(clips := definitions.get("clips"), (tuple, list)):
        packed_keys = []
        header_clips = list(clips)
        for index, clip in enumerate(clips):
            if isinstance(clip, Mapping) and "keyData" in clip:
                data = clip["keyData"]
                if not isinstance(data, bytes) or "keys" in clip or "highlight" in clip:
                    raise ValueError("keyData requires packed rectangle bytes and a single key source")
                key_buffers.append(data)
                packed_keys.append((index, len(data)))
                header_clips[index] = {k: v for k, v in clip.items() if k != "keyData"}
        if packed_keys:
            scene = {**scene, "definitions": {**definitions, "clips": header_clips}, "packedClipKeys": packed_keys}
    draw_data = scene.get("shapeDrawData", b"")
    if not isinstance(draw_data, bytes):
        raise ValueError("shapeDrawData requires packed drawing bytes")
    if "shapeDrawData" in scene:
        scene = dict(scene)
        del scene["shapeDrawData"]
        scene["packedShapeDrawBytes"] = len(draw_data)
    paint_keys = scene.get("paintKeyData", b"")
    if "paintKeyData" in scene:
        if not isinstance(paint_keys, bytes) or "paintKeys" in scene:
            raise ValueError("paintKeyData requires packed bytes and a single paint key table")
        scene = {key: value for key, value in scene.items() if key != "paintKeyData"}
        scene["packedPaintKeyBytes"] = len(paint_keys)
    layer_data = scene.get("motionLayerData", b"")
    if not isinstance(layer_data, bytes):
        raise ValueError("motionLayerData requires packed motion layer bytes")
    if "motionLayerData" in scene:
        scene = {key: value for key, value in scene.items() if key != "motionLayerData"}
        scene["packedMotionLayerBytes"] = len(layer_data)
    vector_shapes = scene.get("vectorShapeData", b"")
    if not isinstance(vector_shapes, bytes):
        raise ValueError("vectorShapeData requires packed vector shape bytes")
    if "vectorShapeData" in scene:
        scene = {key: value for key, value in scene.items() if key != "vectorShapeData"}
        scene["packedVectorShapeBytes"] = len(vector_shapes)
    assert isinstance(paint_keys, bytes)
    # Authored scenes contain JSON primitives with optional fields omitted.
    # Preserve strict finite-number validation if the encoder produces a null
    # (including a genuine optional value) or cannot represent an integer.
    header = None
    if authored and orjson is not None:
        try:
            header = orjson.dumps(scene, option=orjson.OPT_PASSTHROUGH_DATACLASS | orjson.OPT_PASSTHROUGH_DATETIME)
        except orjson.JSONEncodeError:
            pass
        else:
            if b"null" in header:
                header = None
    if header is None:
        header = json.dumps(scene, ensure_ascii=False, allow_nan=False, default=_portable_value, separators=(",", ":")).encode()
    return b"".join((pack("<I", len(header)), header, *(data for _, data in buffers), *key_buffers, draw_data, paint_keys, layer_data, vector_shapes, mask_bytes))


def _compile_saved_scene(scene: Mapping[str, object], *, resources: bool = False) -> bytes:
    return _core.export_draws(_scene_payload(scene), (), resources=resources)


def _track_layer(track: Mapping[str, object]) -> Mapping[str, object]:
    source = track.get("source")
    return {**track, "source": _source(source)} if isinstance(source, Document) else track


def layout_tracks(
    tracks: Sequence[Mapping[str, object]], *, fonts: Sequence[bytes | tuple[bytes, int]],
) -> dict[str, object]:
    """Measure source tracks together and report conflicting required windows.

    Each track supplies source, layout, optional output paints and font stack indices as
    in compile_scene_hook. The result contains tracks in input order, their placed lines
    with stable source IDs, and conflicts with track indices, source IDs and song seconds.
    The same handoffs apply to sibling track draws when reconcileTracks is true on the scene.
    A layout track with includeTargets set to true includes a semantic target catalog on each
    placed line, with source timing, group pivots, body and reading glyph slots and cue identities.
    """
    data = json.dumps([_track_layer(t) for t in tracks], ensure_ascii=False, allow_nan=False, default=_portable_value,
                      separators=(",", ":")).encode()
    return _core.layout_tracks(data, _faces(fonts))


def compile_scene_hook(
    scene: Mapping[str, object] | bytes, *, fonts: Sequence[bytes | tuple[bytes, int]] = (),
) -> bytes:
    """Compile ordered lyric tracks, text and coverage draws to one standalone Hook.

    The scene uses the Wasm engine's exportDraws format with width, height, end (seconds)
    and draws in painter order. A track entry takes source, layout and output paint options
    as in compile_track_hook. Its fonts and rubyFonts index the scene's ordered font stack.
    Named paths accept contours or the bytes returned by the JS engine’s packPath.
    Shared clip definitions accept keyData containing little-endian float64 records
    of local seconds, left, top, right and bottom.
    A motion layer timeline accepts clips in local seconds. Each clip declares
    a motion or indexes definitions.animations with motionRef. Rust resolves
    captured clips in start order and composed clips in declaration order.
    Material clips can declare glowMix, scanline or wipeTint in lyricPaint.
    A trackRange argument indexes paintKeys or packed paintKeyData pairs of local
    seconds and value. Each component in the packed table is a little-endian float64.
    vectorShapeData appends a packed Wasm vector shape catalog after definitions.shapes.
    For animated shape instances, shapeDrawData accepts the packed painter-order
    records described in the Hook output guide. motionLayerData can interleave
    local poses and their timelines with named motionLayers on the same index space.
    Coverage planes carry their masks as bytes in pixels. The outer scene owns its export
    window, sourceFps, material definitions and maxBytes budget. A scene saved as UTF-8
    JSON can be passed directly as bytes when all its shapes are self-contained.
    """
    return _core.export_draws(_draw_payload(scene), _faces(fonts))


class SceneFragmentPlan:
    """Partition ordered draw passes for independent producers on one canvas.

    Supply (row, band) pairs in final painter order. None as a row reserves a
    pass for the caller. None or an empty band name marks an ordinary pass.
    Adjacent passes sharing a band stay in the same group, including when a
    band connects multiple rows to the caller. workers limits the number of
    worker groups. minimum_passes sets the minimum independent pass count per
    worker on average. A workload below two workers stays with the caller.
    """

    def __init__(self, passes: Sequence[tuple[str | int | None, str | None]], *,
                 workers: int, minimum_passes: int = 1) -> None:
        if type(workers) is not int or type(minimum_passes) is not int:
            raise ValueError("fragment worker and pass counts must be positive integers")
        rows: dict[str | int, int] = {}
        bands: dict[str, int] = {}
        labels = array("I")
        for row, band in passes:
            if (row is not None and type(row) not in (int, str)) or (band is not None and not isinstance(band, str)):
                raise TypeError("fragment passes require a row identity and optional band name")
            labels.append(0 if row is None else rows.setdefault(row, len(rows) + 1))
            labels.append(bands.setdefault(band, len(bands) + 1) if band else 0)
        groups, self._ends = _core.fragment_schedule(labels, workers, minimum_passes)
        self._groups = tuple(tuple(group) for group in groups)

    @property
    def groups(self) -> tuple[tuple[int, ...], ...]:
        """Ascending global pass positions per producer, starting with the caller."""
        return self._groups

    @property
    def band_ends(self) -> tuple[int, ...]:
        """Exclusive end of the consecutive band at each pass, or the next position."""
        return tuple(self._ends)

    def positions(self, order: Sequence[int], emitted: Sequence[int], *, joins: Sequence[int] = ()) -> tuple[int, ...] | None:
        """Relocate locally emitted draws into this plan's final painter order.

        order maps all source passes to strictly increasing global positions.
        emitted selects local passes in nondecreasing order, one per output draw.
        Each joins entry requires that local pass and its successor to remain
        adjacent. Include every local band boundary examined together and each
        fused wipe pair. A broken adjacency or a band continuing into another
        producer returns None so the host can lower the affected passes together.
        Invalid indices raise ValueError. The result feeds compose_scene_fragments.
        """
        def indices(items: Sequence[int]) -> array[int]:
            if any(type(i) is not int or not 0 <= i < 2**32 for i in items):
                raise ValueError("invalid fragment painter positions")
            return array("I", items)

        if order and (type(order[-1]) is not int or order[-1] >= len(self._ends)):
            raise ValueError("invalid fragment painter positions")
        result = _core.fragment_positions(indices(order), indices(emitted), indices(joins), self._ends)
        return tuple(result) if result is not None else None


def compose_scene_fragments(
    scenes: Sequence[Mapping[str, object] | bytes], *, order: Sequence[int] | None = None,
    positions: Sequence[Sequence[int]] | None = None,
) -> bytes:
    """Pack independent scenes for a single Hook, resource set or prepared snapshot.

    The first scene sets the canvas and export clock. Every fragment uses the same
    canvas and font stack. Paths, shape indices, paint keys and pixel masks are
    local. Material and motion programs sharing a name must have equal definitions.
    Each order entry selects the next expanded draw from a zero-based fragment.
    It must consume every draw once, including draws from groups and source tracks.
    Alternatively, positions supplies one nondecreasing sequence of unsigned 32-bit
    painter positions per fragment, one per expanded draw. Ties retain fragment
    order, then local draw order. Omit both arguments to concatenate the scenes. Each input may be a mapping, UTF-8 scene
    JSON, or bytes previously returned by this function. A single scene can be
    packed for transfer to another process or the Wasm engine.
    """
    return _fragment_payload([_draw_payload(scene) for scene in scenes], order=order, positions=positions)


def _layered_fragment_payload(parts: Sequence[bytes], keys: Sequence[bytes | None]) -> bytes:
    if not parts or len(parts) != len(keys):
        raise ValueError("layered fragments require one key table per part")
    chunks = [b"KFR1", pack("<II", len(parts), 0xfffffffd)]
    for part in parts:
        chunks.extend((pack("<I", len(part)), part))
    for table in keys:
        if table is None:
            chunks.append(pack("<I", 0xffffffff))
        else:
            if len(table) % 12 != 0:
                raise ValueError("invalid layered fragment key table")
            chunks.extend((pack("<I", len(table) // 12), table))
    return b"".join(chunks)


def _fragment_payload(
    parts: Sequence[bytes], *, order: Sequence[int] | None = None, positions: Sequence[Sequence[int]] | None = None,
) -> bytes:
    if not parts:
        raise ValueError("at least one scene fragment is required")
    mode = 0xffffffff
    tail: list[bytes] = []
    if positions is not None:
        if order is not None or len(positions) != len(parts):
            raise ValueError("supply either order or one position table per fragment")
        mode -= 1
        for table in positions:
            if any(type(i) is not int or not 0 <= i <= 0xffffffff for i in table):
                raise ValueError("invalid fragment painter position")
            tail.append(pack(f"<{len(table) + 1}I", len(table), *table))
    elif order is not None:
        if len(order) >= mode - 1 or any(type(i) is not int or not 0 <= i < len(parts) for i in order):
            raise ValueError("invalid fragment draw order")
        mode = len(order)
        tail.append(pack(f"<{mode}I", *order))
    return b"".join((b"KFR1", pack("<II", len(parts), mode),
                     *(item for part in parts for item in (pack("<I", len(part)), part)), *tail))


def _draw_payload(scene: Mapping[str, object] | bytes) -> bytes:
    if isinstance(scene, bytes):
        return scene if scene.startswith(b"KFR1") else pack("<I", len(scene)) + scene
    masks = bytearray()
    offsets: dict[bytes, int] = {}

    def entries(draws: object) -> list[dict[str, object]]:
        if not isinstance(draws, Sequence) or isinstance(draws, (str, bytes)):
            raise ValueError("expected scene draws in painter order")
        payload: list[dict[str, object]] = []
        for draw in draws:
            if not isinstance(draw, Mapping):
                raise ValueError("expected a scene draw")
            entry = dict(draw)
            group = entry.get("group")
            if isinstance(group, Mapping):
                entry["group"] = {**group, "draws": entries(group.get("draws"))}
            track = entry.get("track")
            if isinstance(track, Mapping):
                entry["track"] = _track_layer(track)
            if "planes" in draw:
                planes = []
                for plane in draw["planes"]:
                    descriptor = dict(plane)
                    pixels = descriptor.pop("pixels", None)
                    if pixels is None and descriptor.get("solid") is True:
                        planes.append(descriptor)
                        continue
                    if not isinstance(pixels, bytes):
                        raise ValueError("expected coverage mask bytes in pixels")
                    offset = offsets.get(pixels)
                    if offset is None:
                        offsets[pixels] = offset = len(masks)
                        masks.extend(pixels)
                    planes.append({**descriptor, "offset": offset, "length": len(pixels)})
                entry["planes"] = planes
            payload.append(entry)
        return payload

    payload = entries(scene.get("draws"))
    return _scene_payload({**scene, "draws": payload}, masks, authored=False)


class PreparedPortableScene:
    """Compile multiple windows of a saved scene with one native layout and font selection.

    Accepts the same mapping or UTF-8 JSON as compile_scene_hook. Geometry, source
    tracks, materials and pixel masks are snapshotted during construction. Exports
    use the recipe’s window and settings unless overridden. Times are absolute seconds.
    """

    def __init__(self, scene: Mapping[str, object] | bytes, *, fonts: Sequence[bytes | tuple[bytes, int]] = ()) -> None:
        self._draws = _core.PreparedDraws(_draw_payload(scene), _faces(fonts))

    def export_hook(self, *, start: float | None = None, end: float | None = None,
                    source_fps: float | None = None, max_bytes: int | None = None,
                    overlay: bool | None = None) -> bytes:
        """Return an independently playable Hook for this half-open time window."""
        return self._draws.compile({"start": start, "end": end, "sourceFps": source_fps,
                                    "maxBytes": max_bytes, "overlay": overlay})

    def export_resources(self, directory: str | Path, *, start: float | None = None, end: float | None = None,
                         source_fps: float | None = None) -> None:
        """Write the window’s shader, textures and metadata to a new directory."""
        from .output.hook.resources import write_packed_resources

        packed = self._draws.compile({"start": start, "end": end, "sourceFps": source_fps}, resources=True)
        write_packed_resources(Path(directory), packed)

    def close(self) -> None:
        """Release the retained native scene. A context manager also closes it on exit."""
        self._draws.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def compile_track_hook(
    source: str | Document | Mapping[str, object],
    layout: Mapping[str, object],
    output: Mapping[str, object] | None = None,
    *,
    fonts: Sequence[bytes | tuple[bytes, int]],
    ruby_fonts: Sequence[bytes | tuple[bytes, int]] = (),
) -> bytes:
    """Compile a timed ASS string, Document or structured lyric mapping directly to standalone Hook bytes.

    Use the same JSON-compatible layout and output options as the Wasm face's exportTrack.
    Layout requires a body font size in script pixels. Its track mapping controls row allocation
    and transitions. Output can set an absolute start/end window in seconds, sourceFps, paints
    and highlight. Wipe feather, scanline width and scanline softness accept LengthExpr
    in script pixels, evaluated separately at the body and reading sizes. Fonts are ordered
    OpenType byte strings or (bytes, zero-based collection
    index) pairs. Readings use the body stack unless ruby_fonts is supplied. A Document can
    combine timed ASS records and full-precision in-memory lyric sources. ValueError reports
    invalid settings, unsupported drawing requirements and output budgets.
    """
    options = dict(layout)
    track = options.pop("track", {})
    if not isinstance(track, Mapping):
        raise ValueError("track options must be a mapping")
    payload = json.dumps({**track, "source": _source(source), "layout": options, "output": dict(output or {})},
                         ensure_ascii=False, allow_nan=False, default=_portable_value, separators=(",", ":")).encode()
    return _core.export_track(payload, _faces((*fonts, *ruby_fonts)), len(fonts))
