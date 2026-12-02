"""Morph a four-character phrase, preserving each glyph as a separate object."""

from pathlib import Path

from kara_templater import (
    Brush,
    Color,
    Document,
    PathDraw,
    Scene,
    Transform,
    Vec2,
    VectorPath,
)

PHRASES = ("山河入梦", "星海回声")
FONT = "Noto Serif CJK SC"


def build(document: Document) -> Scene:
    width, height = document.width, document.height
    cell = min(width / 5.4, height / 2)
    ink = Color.hex("#f1e9dc")
    scene = Scene(width=width, height=height, end=4.0)
    for i, (before, after) in enumerate(zip(*PHRASES, strict=True)):
        position = Vec2(width / 2 + (i - 1.5) * cell, height / 2)
        source = VectorPath.from_text(before, FONT, size=cell * 1.32)
        target = VectorPath.from_text(after, FONT, size=cell * 1.32)
        scene.add(
            PathDraw(source, 0, 0.75, position=position, brush=Brush(color=ink)),
            Transform(source, target, 0.75, 3.25, position=position, color=ink),
            PathDraw(target, 3.25, 4, position=position, brush=Brush(color=ink)),
        )
    return scene


if __name__ == "__main__":
    build(Document(width=768, height=288)).export(
        Path("build/text-transform/text.hook")
    )
