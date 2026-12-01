"""Minimal single-path karaoke wipe with glow, scanline, and double outline."""

from pathlib import Path

from kara_templater import (
    Color,
    Document,
    Glow,
    Gradient,
    Scanline,
    Scene,
    SecondaryOutline,
    Track,
    TransitionPreset,
    WipeHighlight,
    em,
)


def build(document: Document) -> Scene:
    """Build a standard lead vocal karaoke scene."""
    track = Track(
        source=document,
        font="sans-serif",
        size=52.0,
        border=2.5,
        outline_color=Color.hex("#111827"),
        highlight=WipeHighlight(
            color=Color.hex("#ff5c8a"),
            feather=em(0.18),
            angle=10.0,
            pulse="utopia",
            scanline=Scanline(
                color=Color.hex("#fff5d6"),
                width=em(0.16),
                softness=em(0.08),
                strength=0.85,
            ),
        ),
        gradient=Gradient(
            stops=((0.0, Color.hex("#ffffff")), (1.0, Color.hex("#dbeafe"))),
        ),
        glow=Glow(color=Color.hex("#ff5c8a"), border=5.0, blur=8.0, opacity=0.65),
        secondary_outline=SecondaryOutline(width=3.0, color=Color.hex("#312e81")),
        transitions=TransitionPreset(enter="char_fade", exit="fade"),
    )
    return Scene(width=document.width, height=document.height).add(track)


if __name__ == "__main__":
    doc = Document.load(Path(__file__).with_name("karaoke.ass"))
    build(doc).export(Path("build/basic_wipe.hook"))
