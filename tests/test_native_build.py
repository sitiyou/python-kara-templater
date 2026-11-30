"""The installed metrics engine must operate independently of subtitle renderers."""

import sys
from pathlib import Path

import pytest

from kara_templater import _metrics, _text_native


def test_native_font_geometry_is_standalone():
    width, height, _, baseline, glyphs = _metrics.text_shape(
        "sans-serif", 32, 0, 0, 100, 100, 0, 1, "Hello"
    )
    assert width > 0 and height >= baseline > 0
    assert len(glyphs) == 5 and all(glyph[0] for glyph in glyphs)
    assert not hasattr(_text_native, "rasterize")
    if sys.platform == "linux":
        assert not any("/libass.so" in line for line in Path("/proc/self/maps").read_text().splitlines())


def test_shaped_font_scale_uses_windows_cell_height():
    # This subset has a 1000-unit em, a 1209-unit Windows cell and a
    # 1210-unit hhea cell. Placement and contours must share the ASS scale.
    from kara_templater.fonts import load_font

    face = load_font(Path(__file__).parent / "fonts/KaraTestCJK.ttf")
    _, _, _, _, glyphs = _metrics.text_shape(face.family, 100, 0, 0, 100, 100, 0, 1, "時")
    assert glyphs[0][3][3] == 1000 / 1209


def test_portable_font_stack_preserves_glyph_order_and_face_positions(monkeypatch):
    from kara_templater.fonts import load_font

    for filename in ("DejaVuSans.ttf", "KaraTestCJK.ttf"):
        load_font(Path(__file__).parent / "fonts" / filename)
    args = ("DejaVu Sans", 37.5, 0, 0, 80, 110, .3, 1, "אבג A\n時々")
    expected = _text_native.text_shape(*args)

    def unexpected(*_args):
        raise AssertionError("OpenType line should have used the portable shaper")

    monkeypatch.setattr(_text_native, "text_shape", unexpected)
    assert _metrics.text_shape(*args) == expected


def test_resolved_missing_glyph_metrics_and_outline_diagnostics(monkeypatch):
    from kara_templater.fonts import load_font

    for filename in ("DejaVuSans.ttf", "KaraTestCJK.ttf"):
        load_font(Path(__file__).parent / "fonts" / filename)
    args = ("DejaVu Sans", 37.5, 0, 0, 80, 110, .3, 1, "A\\N時\U0010ffff時")
    expected = _text_native.text_extents(*args, 0., True, 2.)
    with pytest.raises(ValueError, match="missing glyph for U\\+10FFFF") as reference:
        _text_native.text_shape(*args, 0., True)

    def unexpected(*_args):
        raise AssertionError("resolved OpenType faces should use Rust")

    monkeypatch.setattr(_text_native, "text_extents", unexpected)
    monkeypatch.setattr(_text_native, "text_shape", unexpected)
    assert _metrics.text_extents(*args, 0., True, 2.) == expected
    with pytest.raises(ValueError) as actual:
        _metrics.text_shape(*args, 0., True)
    assert str(actual.value) == str(reference.value)



def test_registered_webfont_keeps_multiline_positions_and_replaces_cached_face(tmp_path):
    from fontTools.ttLib import TTFont

    from kara_templater.fonts import load_font

    with TTFont(Path(__file__).parent / "fonts/KaraTestPrimary.ttf") as font:
        family = "Kara Compressed Test"
        names = font["name"]
        for record in names.names:
            if record.nameID in (1, 4, 6, 16):
                names.setName(family, record.nameID, record.platformID, record.platEncID, record.langID)
        ttf, woff = tmp_path / "primary.ttf", tmp_path / "primary.woff"
        font.save(ttf)
        font.flavor = "woff"
        font.save(woff)

    assert load_font(ttf).family == family
    args = (family, 37.25, 1, 1, 83., 117., -.3, 1, "A\\hA\\N\tA\u2060A")
    outlines = _metrics.text_shape(*args)
    bounds = _metrics.text_extents(*args, 0., False, 1.5)
    assert load_font(woff).family == family
    assert _text_native.primary_face(family, True, True, 0)[0] == woff.read_bytes()
    assert _metrics.text_shape(*args) == _text_native.text_shape(*args) == outlines
    assert _metrics.text_extents(*args, 0., False, 1.5) == bounds

def test_positioned_outline_matches_freetype_points_across_faces_and_alignments(monkeypatch):
    from kara_templater import Lifetime, TextObject, outline_text
    from kara_templater.fonts import load_font

    for filename in ("DejaVuSans.ttf", "KaraTestCJK.ttf"):
        load_font(Path(__file__).parent / "fonts" / filename)
    nodes = [TextObject(id="word", text="אבג B\n時", font="DejaVu Sans", font_size=37.5,
                        alignment=a, spacing=.3, lifetime=Lifetime(0, 1)) for a in (1, 5, 9)]
    native = [outline_text(n) for n in nodes]
    monkeypatch.setattr(_metrics, "_outline_packet", lambda *args: None)
    for n, expected in zip(nodes, native, strict=True):
        outline = outline_text(n)
        assert outline == expected
        assert [f.em_ratio for f in outline.fonts] == [f.em_ratio for f in expected.fonts]
