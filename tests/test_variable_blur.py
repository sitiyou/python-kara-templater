"""Spatial and temporal blur in native and portable scenes."""

from dataclasses import replace
from pathlib import Path

import pytest

from kara_templater import (
    Brush,
    Color,
    Document,
    Scene,
    TextDraw,
    Track,
    VariableBlur,
    Vec2,
    WipeHighlight,
    compile_hook,
)


def test_variable_blur_scene_and_window():
    blur = VariableBlur(((0, -20), (1, 80)), axis="radial", center=Vec2(20, 10), feather=-12)
    text = TextDraw("Echo", 1, 3, Vec2(120, 60), font="DejaVu Sans")
    scene = Scene(width=240, height=120, end=3)
    assert b"karaVariableBlur" not in scene.add(text).compile_hook()
    scene.add(replace(text, brush=Brush(variable_blur=blur)))
    portable, fonts = scene.export_portable()
    assert b"karaVariableBlur" in compile_hook(portable, fonts=fonts)
    with scene.prepare() as prepared:
        assert b"karaVariableBlur" in prepared.export_hook(start=1.5, end=2.5)


def test_variable_blur_track_with_ruby_and_wipe():
    document = Document.load(Path(__file__).parents[1] / "examples/multi_reading.ass")
    track = Track(
        source=document, highlight=WipeHighlight(color=Color.hex("#ffaa00")),
        variable_blur=VariableBlur(((0, 7), (1, 0)), axis="uniform"),
    )
    scene = Scene(width=document.width, height=document.height).add(track)
    assert b"karaVariableBlur" in scene.compile_hook()


def test_invalid_blur():
    with pytest.raises(ValueError, match="feather"):
        VariableBlur(((0, 2),), feather=0)
    with pytest.raises(ValueError, match="increasing"):
        VariableBlur(((0, 2), (0, 4)))
    with pytest.raises(ValueError, match="radius"):
        VariableBlur(((0, 9),), max_blur=8, axis="uniform")
    with pytest.raises(ValueError, match="finite"):
        VariableBlur(((0, float("nan")),))
