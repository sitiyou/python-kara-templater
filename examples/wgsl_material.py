"""Custom WGSL ShaderPaint (with live PaintInput) and WGSL ShaderMotion on one pipeline."""

from pathlib import Path
from typing import cast

from kara_templater import (
    Brush,
    Color,
    Document,
    MaterialClip,
    Motion,
    PaintInput,
    PathDraw,
    Scene,
    ShaderMotion,
    ShaderPaint,
    Track,
    Vec2,
    VectorPath,
    WipeHighlight,
)

SHIMMER_WGSL = """
fn shade(material: vec4<f32>, ctx: KaraPaintContext, tint: vec3<f32>, strength: f32) -> vec4<f32> {
    let wave = 0.5 + 0.5 * sin(ctx.local.x * 0.08 - ctx.time * 6.0);
    let rgb = mix(material.rgb, tint, wave * strength);
    return vec4<f32>(rgb, material.a);
}
"""

FLOAT_WGSL = """
fn offset(p: f32, amp: f32) -> vec2<f32> {
    return vec2<f32>(0.0, sin(p * 6.2831853) * amp);
}
"""


def build(document: Document) -> Scene:
    """Attach layout-driven custom vector ornaments shaded and animated in WGSL."""
    track = Track(
        source=document,
        font="sans-serif",
        size=48.0,
        highlight=WipeHighlight(color=Color.hex("#38bdf8")),
    )
    scene = Scene(width=document.width, height=document.height)
    scene.register_material(ShaderPaint(name="shimmer", wgsl=SHIMMER_WGSL))
    scene.register_motion(ShaderMotion(name="float_bob", wgsl=FLOAT_WGSL, arity=1))
    scene.register_path("spark", VectorPath.star(5, 16.0, 7.0))
    scene.add(track)

    # Query Rust layout_tracks to place ornaments directly beside each lyric line.
    measured = scene.layout()
    tracks = cast(list[dict[str, object]], measured["tracks"])
    if tracks:
        for line in cast(list[dict[str, object]], tracks[0]["lines"]):
            display = cast(list[float], line["display"])
            pos = cast(list[float], line["position"])
            scene.add(
                PathDraw(
                    shape="spark",
                    start=display[0],
                    end=display[1],
                    position=Vec2(max(32.0, pos[0] - 28.0), pos[1] + 18.0),
                    brush=Brush(color=Color.hex("#fde047"), border=1.5),
                    motion=Motion.shader("float_bob", parameters=(8.0,)),
                    materials=(
                        MaterialClip(
                            program="shimmer",
                            start=display[0],
                            end=display[1],
                            arguments=(
                                PaintInput("tint", Color.hex("#f472b6")),
                                0.6,
                            ),
                        ),
                    ),
                )
            )
    return scene


if __name__ == "__main__":
    doc = Document.load(Path(__file__).with_name("karaoke.ass"))
    build(doc).export(Path("build/wgsl_material.hook"))
