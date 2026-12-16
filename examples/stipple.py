"""Apply sweep-front dust with --effect, or run the illustrated demo directly."""

import re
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


def wake_track(document: Document) -> Track:
    """Use this track alone for a whole song. Leave the readings free of dust."""
    return Track(
        source=document,
        color=Color.hex("#F6EADB"),
        highlight=WipeHighlight(
            color=Color.hex("#F3AA80"),
            front_color=Color.hex("#EA866F"),
            feather=em(0.14),
            wake=StippleWake(seed=7, include_ruby=False),
        ),
    )


def lyric_windows(document: Document) -> list[tuple[float, float]]:
    windows = [
        (line.start, line.end)
        for line in document.lyric_sources
        if line.text.strip() and line.end > line.start
    ]
    windows.extend(
        (event.start, event.end)
        for event in document.events
        if event.kind == "dialogue"
        and event.end > event.start
        and re.sub(r"\{[^}]*\}", "", event.text).strip()
    )
    if not windows:
        raise ValueError("Stipple requires non-empty lyrics with a positive duration")
    return windows


def build(document: Document) -> Scene:
    """Use just the wake for --effect. The standalone demo adds two illustrations."""
    lyric_windows(document)
    return Scene(width=document.width, height=document.height).add(wake_track(document))


def illustrated_demo(document: Document) -> Scene:
    """Time the illustrations to the demo and let the swept ink dissolve."""
    windows = lyric_windows(document)
    first = min(start for start, _ in windows)
    last = max(end for _, end in windows)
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
    track = Track(
        source=document,
        rows=1,
        tail=1.2,
        color=white,
        highlight=WipeHighlight(
            color=Color.hex("#F3AA80"),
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
    return Scene(width=document.width, height=document.height).add(vignette).add(track)


if __name__ == "__main__":
    doc = Document.load(Path(__file__).with_name("karaoke.ass"))
    illustrated_demo(doc).export(Path("build/stipple.hook"))
