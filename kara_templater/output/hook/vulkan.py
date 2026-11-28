"""Wrap the same GLSL scene core in the Vulkan playback interface."""

from math import ceil
from pathlib import Path

_VERTEX = """#version 450
void main() {
    vec2 p=vec2((gl_VertexIndex<<1)&2,gl_VertexIndex&2);
    gl_Position=vec4(p*2.-1.,0.,1.);
}
"""

_FRAGMENT = """#version 450
layout(set=0,binding=0) uniform sampler2D KARAMASK;
layout(set=0,binding=1) uniform sampler2D KARADATA;
layout(push_constant) uniform Playback {
    vec2 size;
    vec2 offset;
    float seconds;
    float opacity;
} playback;
layout(location=0) out vec4 pixel;
"""

_MAIN = """
void main() {
    vec2 uv=(gl_FragCoord.xy-playback.offset)/playback.size;
    if(any(lessThan(uv,vec2(0.))) || any(greaterThanEqual(uv,vec2(1.)))) discard;
    pixel=karaSceneAt(vec4(0.),uv,playback.seconds)*playback.opacity;
}
"""


def write_vulkan_sources(directory: Path, shader: str, symbols: tuple[str, ...]) -> dict[str, object]:
    uniforms = ""
    if symbols:
        uniforms = (
            "layout(set=0,binding=2,std140) uniform MaterialInputs {\n"
            f"    vec4 slots[{ceil(len(symbols) / 4)}];\n"
            "} materialInputs;\n"
            + "".join(
                f"#define {symbol} materialInputs.slots[{i // 4}][{i % 4}]\n"
                for i, symbol in enumerate(symbols)
            )
        )
    core, _ = shader.rsplit("vec4 hook()", 1)
    (directory / "scene.vert").write_text(_VERTEX, encoding="utf-8")
    (directory / "scene.vk.frag").write_text(_FRAGMENT + uniforms + core + _MAIN, encoding="utf-8")
    return {
        "version": 1, "vertex": "scene.vert", "fragment": "scene.vk.frag",
        "materialSlots": symbols,
    }
