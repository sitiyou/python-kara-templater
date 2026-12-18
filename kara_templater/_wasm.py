"""Pyodide binding to the host's synchronous karaCore JS instance."""

import json
import os
from collections.abc import Sequence
from typing import Any, cast

from js import JSON, karaCore  # ty: ignore[import-not-found]
from pyodide.ffi import to_js  # ty: ignore[import-not-found]

from ._font_bindings import _apply_font_bindings


class FontFace:
    js: Any = None

    def __init__(self, data: bytes, index: int = 0) -> None:
        self.js = karaCore.FontFace.new(to_js(data), index)

    def close(self) -> None:
        if self.js is not None:
            self.js.close()

    def __del__(self) -> None:
        self.close()


def _faces(faces: Sequence[FontFace]) -> object:
    return to_js([f.js for f in faces])


def shaped_outlines(face: FontFace, text: str, size: float) -> dict[str, Any]:
    return face.js.shapedOutlines(text, size).to_py()


def text_outline(face: FontFace, text: str, size: float) -> bytes:
    return bytes(face.js.textOutline(text, size).to_py())


def system_add_font(data: bytes) -> str:
    return str(karaCore.registerFont(to_js(data))[0].families[0])


def system_primary_face(
    family: str, *, bold: bool = False, italic: bool = False, codepoint: int = 0
) -> dict[str, object]:
    return cast(dict[str, object], karaCore.resolveFont(family, bold, italic, codepoint).to_py())


def system_face_bytes(
    family: str, *, bold: bool = False, italic: bool = False, codepoint: int = 0
) -> tuple[bytes, int, None]:
    info = karaCore.resolveFont(family, bold, italic, codepoint, True)
    return bytes(info.data.to_py()), int(info.index), None


def portable_fonts(payload: bytes, caller_count: int) -> tuple[dict[str, object], list[tuple[bytes, int]]]:
    result = karaCore.portableFonts(payload.decode(), caller_count)
    scene = cast(dict[str, object], json.loads(payload))
    _apply_font_bindings(scene, result.bindings.to_py())
    return scene, [(bytes(f.data.to_py()), f.index) for f in result.fonts]


def parse_ass_document(text: str) -> dict[str, object]:
    return cast(dict[str, object], karaCore.parseAssDocument(text).to_py())


def export_draws(payload: bytes, faces: Sequence[FontFace] = (), *, resources: bool = False) -> bytes:
    fn = karaCore.sceneResources if resources else karaCore.exportDraws
    return bytes(fn(to_js(payload), _faces(faces)).to_py())


def write_draws(payload: bytes, faces: Sequence[FontFace], fd: int) -> None:
    data = memoryview(export_draws(payload, faces))
    while data:
        n = os.write(fd, data)
        if not n:
            raise OSError("failed to write Hook")
        data = data[n:]


def layout_scene(
    payload: bytes, faces: Sequence[FontFace] = (), *, request: bytes = b"",
) -> dict[str, object]:
    opts = JSON.parse('{"request":' + request.decode() + '}' if request else '{}')
    return cast(dict[str, object], karaCore.layoutScene(to_js(payload), _faces(faces), opts).to_py())


def translate_wgsl(source: str, namespace: str = "kara_effect_user", entry: str = "shade") -> str:
    return str(karaCore.translateWgsl(source, namespace, entry))


class PreparedDraws:
    js: Any = None

    def __init__(self, payload: bytes, faces: Sequence[FontFace] = ()) -> None:
        self.js = karaCore.PreparedScene.new(to_js(payload), _faces(faces))

    def compile(self, options: dict[str, object], *, resources: bool = False) -> bytes:
        return bytes(self.js.compile(JSON.parse(json.dumps(options)), resources).to_py())

    def close(self) -> None:
        if self.js is not None:
            self.js.close()

    def __del__(self) -> None:
        self.close()
