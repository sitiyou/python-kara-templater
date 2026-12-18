"""Select the host binding before loading any native libraries."""

import sys
from typing import TYPE_CHECKING

if not TYPE_CHECKING and sys.platform == "emscripten":
    from . import _wasm as backend
else:
    from . import _native as backend

FontFace = backend.FontFace
PreparedDraws = backend.PreparedDraws
export_draws = backend.export_draws
layout_scene = backend.layout_scene
parse_ass_document = backend.parse_ass_document
portable_fonts = backend.portable_fonts
shaped_outlines = backend.shaped_outlines
system_add_font = backend.system_add_font
system_face_bytes = backend.system_face_bytes
system_primary_face = backend.system_primary_face
text_outline = backend.text_outline
translate_wgsl = backend.translate_wgsl
write_draws = backend.write_draws
