"""Morph two illustrations above lyrics with a stipple wake and swept-ink dissolve."""

from pathlib import Path

from kara_templater import (
    Color,
    Document,
    Icon,
    Scene,
    StippleDissolve,
    StippleMotif,
    StippleVignette,
    StippleWake,
    Track,
    Vec2,
    VectorPath,
    WipeHighlight,
    em,
)


def build(document: Document) -> Scene:
    """Build the example over the document's lyric interval."""
    first = min(event.start for event in document.events)
    last = max(event.end for event in document.events)
    half = (first + last) / 2
    amber = Color.hex("#F4BC73")
    coral = Color.hex("#EA866F")
    apricot = Color.hex("#F3AA80")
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
        tail=1.2,
        color=white,
        highlight=WipeHighlight(
            color=apricot,
            front_color=coral,
            feather=em(0.14),
            wake=StippleWake(colors=(amber, coral, white), particle_shape=dot),
            dissolve=StippleDissolve(
                delay=0.40,
                colors=(white, amber, coral),
                particle_shape=dot,
            ),
        ),
    )
    return Scene(width=document.width, height=document.height).add(vignette).add(lyrics)


if __name__ == "__main__":
    doc = Document.load(Path(__file__).with_name("karaoke.ass"))
    build(doc).export(Path("build/stipple.hook"))
