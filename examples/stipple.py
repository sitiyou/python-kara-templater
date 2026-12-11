"""Morph two illustrations above lyrics that shed particles from the wipe front."""

from pathlib import Path

from kara_templater import (
    Color,
    Document,
    Icon,
    Scene,
    StippleMotif,
    StippleVignette,
    StippleWake,
    Track,
    Vec2,
    VectorPath,
    WipeHighlight,
)


def build(document: Document) -> Scene:
    """Build the example over the document's lyric interval."""
    first = min(event.start for event in document.events)
    last = max(event.end for event in document.events)
    half = (first + last) / 2
    amber = Color.hex("#F4BC73")
    coral = Color.hex("#EA866F")
    white = Color.hex("#F6EADB")
    dot = VectorPath.star(4, outer_radius=1, inner_radius=0.55)
    vignette = StippleVignette(
        (
            StippleMotif(Icon("star", 170), first, half, color=white, accent=amber),
            StippleMotif(VectorPath.circle(75), half, last, color=amber, accent=coral),
        ),
        position=Vec2(document.width / 2, document.height * 0.32),
        particle_shape=dot,
    )
    lyrics = Track(
        source=document,
        rows=1,
        highlight=WipeHighlight(
            color=white,
            wake=StippleWake(colors=(amber, coral, white), particle_shape=dot),
        ),
    )
    return Scene(width=document.width, height=document.height).add(vignette).add(lyrics)


if __name__ == "__main__":
    doc = Document.load(Path(__file__).with_name("karaoke.ass"))
    build(doc).export(Path("build/stipple.hook"))
