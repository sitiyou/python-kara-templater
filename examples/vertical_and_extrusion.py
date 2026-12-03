"""Vertical lyric track, 3D extruded title with DrawGradient, and sampled keyframes."""

import math
from pathlib import Path

from kara_templater import (
    Brush,
    Color,
    Document,
    DrawGradient,
    Extrusion,
    Group,
    Keyframe,
    PathDraw,
    Scene,
    TextDraw,
    Track,
    Vec2,
    VectorPath,
    fade_in_out,
    sample_keyframes,
)


def build(document: Document) -> Scene:
    """Combine vertical lyrics with an extruded animated title and vector badge."""
    vertical_track = Track(
        source=document,
        font="sans-serif",
        size=32.0,
        vertical=True,
    )
    wave = sample_keyframes(
        lambda t: Keyframe(time=t, y=math.sin(t * math.pi) * 8.0),
        start=0.0,
        end=2.5,
        fps=30.0,
    )
    title = TextDraw(
        text="3D KARAOKE",
        start=0.0,
        end=2.5,
        position=Vec2(240.0, 120.0),
        size=38.0,
        font="sans-serif",
        bold=True,
        brush=Brush(
            color=Color.hex("#fde047"),
            border=2.0,
            extrusion=Extrusion(offset=Vec2(4.0, 4.0), color=Color.hex("#92400e")),
        ),
        gradient=DrawGradient(
            fill=((0.0, Color.hex("#fef08a")), (48.0, Color.hex("#f97316"))),
            space="local",
        ),
        motion=wave,
    )
    badge = Group(
        draws=(
            PathDraw(
                shape=VectorPath.circle(18.0),
                start=0.0,
                end=2.5,
                position=Vec2(80.0, 120.0),
                brush=Brush(color=Color.hex("#22c55e"), border=2.0),
            ),
        ),
        motion=fade_in_out(0.0, 2.5, fade_in=0.2, fade_out=0.2),
    )
    return Scene(width=document.width, height=document.height).add(vertical_track, title, badge)


if __name__ == "__main__":
    doc = Document.load(Path(__file__).with_name("karaoke.ass"))
    build(doc).export(Path("build/vertical_and_extrusion.hook"))
