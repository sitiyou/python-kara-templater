"""Dual-track layout combining top and bottom tracks with cross-track reconciliation."""

from pathlib import Path

from kara_templater import (
    Color,
    Document,
    Rect,
    Scene,
    SwitchHighlight,
    Track,
    TransitionPreset,
    WipeHighlight,
)


def build(document: Document) -> Scene:
    """Coordinate two vocal tracks in separate screen regions."""
    lead = Track(
        source=document,
        font="sans-serif",
        size=48.0,
        anchor="bottom",
        region=Rect(60.0, document.height * 0.65, document.width - 120.0, document.height * 0.30),
        highlight=WipeHighlight(color=Color.hex("#38bdf8"), ruby_color=Color.hex("#f472b6")),
        transitions=TransitionPreset(enter="fade", exit="fade"),
    )
    backing = Track(
        source=document,
        font="sans-serif",
        size=34.0,
        anchor="top",
        region=Rect(60.0, 40.0, document.width - 120.0, document.height * 0.25),
        color=Color.hex("#cbd5e1"),
        highlight=SwitchHighlight(color=Color.hex("#fde047")),
        transitions=TransitionPreset(enter="slide_in", exit="fade"),
    )
    return Scene(width=document.width, height=document.height).add(backing, lead)


if __name__ == "__main__":
    doc = Document.load(Path(__file__).with_name("multi_reading.ass"))
    build(doc).export(Path("build/bilingual_tracks.hook"))
