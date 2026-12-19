"""Persist the shader and row-aligned textures for WebGL and Vulkan playback."""

import hashlib
import json
from pathlib import Path
from struct import Struct
from tempfile import TemporaryDirectory

from .vulkan import write_vulkan_sources

_HEADER = Struct("<3I")


def write_packed_resources(path: Path, packed: bytes, *, sample: float | None = None) -> None:
    metadata_bytes, shader_bytes, mask_bytes = _HEADER.unpack_from(packed)
    first = _HEADER.size
    shader_at = first + metadata_bytes
    mask_at = shader_at + shader_bytes
    data_at = mask_at + mask_bytes
    metadata = json.loads(packed[first:shader_at])
    if sample is not None:
        metadata["sample"] = sample
    shader = packed[shader_at:mask_at].decode()
    data = memoryview(packed)
    uniforms = tuple(u for slot in metadata.get("parameters", {}).values() for u in slot["uniforms"])
    write_resources(path, data[mask_at:data_at], data[data_at:], shader, metadata, uniforms)


def write_resources(
    path: Path, mask: bytes | memoryview, data: bytes | memoryview, shader: str,
    metadata: dict[str, object], uniforms: tuple[str, ...],
) -> None:
    with TemporaryDirectory(dir=path.parent) as tmp:
        staging = Path(tmp) / "resources"
        staging.mkdir()
        hashes = {}
        for name, raw, pixel_size in (("KARAMASK", mask, 1), ("KARADATA", data, 16)):
            shape = metadata[name]
            if not isinstance(shape, list) or len(shape) != 2:
                raise ValueError(f"invalid {name} texture dimensions")
            width, height = shape
            if width < 1 or height < 1 or len(raw) != width * height * pixel_size:
                raise ValueError(f"{name} data does not match texture dimensions")
            (staging / (name + ".bin")).write_bytes(raw)
            hashes[name] = hashlib.sha256(raw).hexdigest()
        metadata["hashes"] = hashes
        metadata["vulkan"] = write_vulkan_sources(staging, shader, uniforms)
        (staging / "textures.json").write_text(json.dumps(metadata), encoding="ascii")
        (staging / "scene.frag").write_text(shader, encoding="utf-8")
        staging.rename(path)
