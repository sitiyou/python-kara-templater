"""Execute a trusted example in a fresh module in the editor worker."""

import json
from pathlib import Path
from typing import Any

from kara_templater import Document, LyricSegment, LyricSource, LyricUnit, Scene, Vec2


def read_song(path: str) -> Document:
    if path.endswith(".ass"):
        return Document.load(path)
    data = json.loads(Path(path).read_text())
    for line in data["lines"]:
        for unit in line["units"]:
            unit["segments"] = tuple(LyricSegment(**s) for s in unit["segments"])
        line["units"] = tuple(LyricUnit(**u) for u in line["units"])
    return Document.from_lyrics(
        [LyricSource(**line) for line in data.pop("lines")], **data
    )


def execute(
    source: str, song: str, hook: bool, layout: bool
) -> tuple[bytes, int, int, str]:
    scope: dict[str, Any] = {"__name__": "example"}
    exec(compile(source, "example.py", "exec"), scope)
    build = scope["build"]
    scene = build(read_song(song)) if song else build()
    if not isinstance(scene, Scene):
        raise TypeError("build() must return a Scene")
    with scene.prepare() as prepared:
        data = (
            prepared.export_hook()
            if hook
            else prepared._draws.compile({}, resources=True)
        )
    boxes = []
    if layout:
        for track in scene.layout(include_syllables=True).tracks:
            if track.transform is None:
                raise ValueError("Animated groups have no fixed canvas transform")
            for line in track.lines:
                for syllable in line.syllables:
                    rect = syllable.bounds
                    corners = []
                    for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        pos = track.transform.point(
                            Vec2(rect.x + dx * rect.width, rect.y + dy * rect.height)
                        )
                        corners.append((pos.x, pos.y))
                    boxes.append((line.display, syllable.segments, corners))
    return data, scene.width, scene.height, json.dumps(boxes)
