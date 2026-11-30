"""Tests for lazy planned karaoke rows and direct Rust KPR1 Hook lowering."""

from __future__ import annotations

import gc
import weakref
from dataclasses import replace
from pathlib import Path

import pytest

from kara_templater import (
    BLUE,
    GREEN,
    RED,
    WHITE,
    Color,
    ColorRamp,
    ColorStop,
    Document,
    FollowObject,
    Glow,
    KaraokeEffects,
    KaraokeRows,
    Lifetime,
    Line,
    LinearGradient,
    SecondaryOutline,
    Style,
    TextObject,
    Track,
    Vec2,
    VisualState,
    build_lyric_scene,
)


def _doc(*lines: Line, italic: bool = False) -> Document:
    doc = Document.create(
        width=1280,
        height=720,
        styles=(
            Style(
                name="Main",
                fontname="DejaVu Sans",
                fontsize=48,
                outline=3,
                shadow=2,
                italic=italic,
            ),
        ),
    )
    doc.records.extend(lines)
    return doc


def _parity_check(
    doc: Document,
    effect: KaraokeEffects,
    tmp_path: Path,
    *,
    name: str,
    window: tuple[float, float] | None = None,
) -> tuple[bytes, bytes]:
    """Compare direct KPR1 planned-row Hook output against forced Python materialization."""
    track = Track(id="main", source=lambda s: s.style == "Main", layout=KaraokeRows(), effects=(effect,))
    direct_scene = build_lyric_scene(doc, tracks=(track,))
    mat_scene = build_lyric_scene(doc, tracks=(track,))
    # Direct scene keeps rows planned before export.
    assert any("_planned_row" in vars(plan.line) for plan in direct_scene.plans)
    # Force full Python materialization on the reference scene.
    for plan in mat_scene.plans:
        _ = plan.line.children
    assert all("_planned_row" not in vars(plan.line) for plan in mat_scene.plans)

    direct_hook = tmp_path / f"{name}_direct.hook"
    mat_hook = tmp_path / f"{name}_mat.hook"
    if window is not None:
        direct_scene.export_continuous(direct_hook, start=window[0], duration=window[1] - window[0])
        mat_scene.export_continuous(mat_hook, start=window[0], duration=window[1] - window[0])
    else:
        direct_scene.export_continuous(direct_hook)
        mat_scene.export_continuous(mat_hook)

    # Exporting the direct scene must NOT have materialized the planned rows.
    assert any("_planned_row" in vars(plan.line) for plan in direct_scene.plans)
    return direct_hook.read_bytes(), mat_hook.read_bytes()


@pytest.mark.parametrize(
    ("name", "effect", "italic"),
    [
        (
            "utopia_scanline_tilt_spin",
            KaraokeEffects(
                highlight="utopia_scanline",
                entry="tilt_pop",
                exit="spin_flip",
                after_fill=Color(255, 210, 80),
                before_fill=WHITE,
                secondary_outline=SecondaryOutline(RED, 3),
                after_secondary_outline=SecondaryOutline(BLUE, 4),
                glow=Glow(BLUE, border=10, blur=5, opacity=0.6),
                base_glow=Glow(GREEN, border=8, blur=4, opacity=0.4),
            ),
            False,
        ),
        (
            "zoom_pulse_scanline_hard_strips",
            KaraokeEffects(
                highlight="zoom_pulse_scanline",
                entry="fade",
                exit="fade",
                scanline_softness=0,
                scanline_width=14,
                after_fill=Color(255, 160, 100),
                before_fill=WHITE,
            ),
            False,
        ),
        (
            "scanline_shader_overlay",
            KaraokeEffects(
                highlight="utopia_scanline",
                entry="rise",
                exit="slide_out",
                scanline_strength=0.65,
                after_fill=Color(120, 230, 255),
                before_fill=WHITE,
            ),
            False,
        ),
        (
            "glow_in_out_and_gradients",
            KaraokeEffects(
                highlight="none",
                entry="glow_in",
                exit="glow_out",
                material=LinearGradient(
                    fill=ColorRamp((ColorStop(0.0, RED), ColorStop(1.0, BLUE))),
                    axis="y",
                ),
                base_material=LinearGradient(
                    fill=ColorRamp((ColorStop(0.0, WHITE), ColorStop(1.0, GREEN))),
                    axis="y",
                ),
            ),
            False,
        ),
        (
            "stretch_in_out_reverse_italic",
            KaraokeEffects(
                highlight="utopia_scanline",
                entry="stretch_in",
                exit="stretch_out",
                reverse_wipe=True,
                hook_feather=10,
                front_color=Color(255, 255, 180),
            ),
            True,
        ),
        (
            "char_drip_no_wipe",
            KaraokeEffects(
                highlight="no_wipe",
                entry="char_drip",
                exit="char_drip",
                after_fill=RED,
                before_fill=WHITE,
            ),
            False,
        ),
    ],
)
def test_planned_row_direct_rust_lowering_matches_materialized_hook(
    tmp_path: Path, name: str, effect: KaraokeEffects, italic: bool,
) -> None:
    doc = _doc(
        Line(start_time=1000, end_time=3500, style="Main", text=r"{\k80}Hel{\k90}lo {\k80}world"),
        Line(start_time=4000, end_time=6500, style="Main", text=r"{\k70}Sec{\k80}ond {\k100}line"),
        italic=italic,
    )
    direct, materialized = _parity_check(doc, effect, tmp_path, name=name)
    assert direct == materialized


def test_planned_row_with_ruby_matches_materialized_hook(tmp_path: Path) -> None:
    doc = _doc(
        Line(start_time=1000, end_time=4000, style="Main", text=r"{\k100}漢|かん{\k100}字|じ {\k100}歌|うた"),
    )
    effect = KaraokeEffects(
        highlight="utopia_scanline",
        entry="tilt_pop",
        exit="spin_flip",
        secondary_outline=SecondaryOutline(RED, 2),
        glow=Glow(BLUE, border=8, blur=4, opacity=0.5),
    )
    direct, materialized = _parity_check(doc, effect, tmp_path, name="ruby")
    assert direct == materialized


def test_planned_row_partial_edit_preserves_global_painter_order(tmp_path: Path) -> None:
    """Editing one middle line materializes only that line and merges in exact painter order."""
    doc = _doc(
        Line(start_time=1000, end_time=3000, style="Main", text=r"{\k100}First {\k100}row"),
        Line(start_time=1500, end_time=3500, style="Main", text=r"{\k100}Middle {\k100}row"),
        Line(start_time=2000, end_time=4000, style="Main", text=r"{\k100}Third {\k100}row"),
    )
    effect = KaraokeEffects(highlight="utopia_scanline", entry="tilt_pop", exit="spin_flip")
    track = Track(id="main", source=lambda s: s.style == "Main", layout=KaraokeRows(rows=3), effects=(effect,))

    direct_scene = build_lyric_scene(doc, tracks=(track,))
    mat_scene = build_lyric_scene(doc, tracks=(track,))

    # Only edit the middle line in direct_scene; leave rows 0 and 2 planned.
    mid_direct = direct_scene.plans[1].line
    edited_direct = replace(mid_direct, layer=mid_direct.layer + 1, children=mid_direct.children)
    direct_scene.objects[1] = edited_direct
    assert "_planned_row" in vars(direct_scene.plans[0].line)
    assert "_planned_row" not in vars(direct_scene.plans[1].line)
    assert "_planned_row" in vars(direct_scene.plans[2].line)

    # Materialize all three in reference scene and apply the same middle-line edit.
    for plan in mat_scene.plans:
        _ = plan.line.children
    mid_mat = mat_scene.plans[1].line
    mat_scene.objects[1] = replace(mid_mat, layer=mid_mat.layer + 1, children=mid_mat.children)

    a = tmp_path / "partial_direct.hook"
    b = tmp_path / "partial_mat.hook"
    direct_scene.export_continuous(a)
    mat_scene.export_continuous(b)
    assert a.read_bytes() == b.read_bytes()
    # Untouched rows stayed planned!
    assert "_planned_row" in vars(direct_scene.plans[0].line)
    assert "_planned_row" in vars(direct_scene.plans[2].line)


def test_planned_row_evaluator_root_and_descendant_access() -> None:
    doc = _doc(
        Line(start_time=1000, end_time=3000, style="Main", text=r"{\k100}Alpha {\k100}beta"),
    )
    effect = KaraokeEffects(highlight="utopia_scanline", entry="tilt_pop", exit="spin_flip")
    track = Track(id="main", source=lambda s: s.style == "Main", layout=KaraokeRows(rows=3), effects=(effect,))
    scene = build_lyric_scene(doc, tracks=(track,))
    line = scene.plans[0].line
    assert "_planned_row" in vars(line)

    # Root-only evaluator access must NOT materialize the planned row.
    evaluator = scene.evaluator()
    root_state = evaluator.at(line.id, 1.5)
    assert root_state.opacity > 0
    assert "_planned_row" in vars(line)

    # Attaching a FollowObject referencing a descendant of the planned row materializes on demand.
    descendant_id = f"{line.id}/unit:0"
    follower = TextObject(
        id="follower",
        text="*",
        font="DejaVu Sans",
        font_size=24,
        lifetime=Lifetime(1.0, 3.0),
        state=VisualState(position=Vec2(0, 0)),
        reference=FollowObject(descendant_id),
    )
    scene.add(follower)
    ev2 = scene.evaluator()
    followed = ev2.at("follower", 1.5)
    assert followed.opacity > 0
    assert "_planned_row" not in vars(line)


def test_planned_row_prepared_hook_window_and_resources(tmp_path: Path) -> None:
    doc = _doc(
        Line(start_time=1000, end_time=3000, style="Main", text=r"{\k100}One {\k100}two"),
        Line(start_time=5000, end_time=7000, style="Main", text=r"{\k100}Three {\k100}four"),
    )
    effect = KaraokeEffects(highlight="utopia_scanline", entry="tilt_pop", exit="spin_flip")
    track = Track(id="main", source=lambda s: s.style == "Main", layout=KaraokeRows(rows=3), effects=(effect,))
    direct = build_lyric_scene(doc, tracks=(track,))
    materialized = build_lyric_scene(doc, tracks=(track,))
    for plan in materialized.plans:
        _ = plan.line.children

    # Windowed PreparedHook export
    p_direct = direct.prepare_hook()
    p_mat = materialized.prepare_hook()
    w1 = tmp_path / "w_direct.hook"
    w2 = tmp_path / "w_mat.hook"
    p_direct.export(w1, start=1.2, duration=1.0)
    p_mat.export(w2, start=1.2, duration=1.0)
    assert w1.read_bytes() == w2.read_bytes()

    # export_resources parity
    r1 = tmp_path / "res_direct"
    r2 = tmp_path / "res_mat"
    direct.export_resources(r1)
    materialized.export_resources(r2)
    for fname in ("textures.json", "scene.glsl", "mask.bin", "data.bin"):
        p1, p2 = r1 / fname, r2 / fname
        assert p1.exists() == p2.exists()
        if p1.exists():
            assert p1.read_bytes() == p2.read_bytes()


def test_planned_row_gc_no_reference_cycle() -> None:
    doc = _doc(Line(start_time=1000, end_time=3000, style="Main", text=r"{\k100}Cycle {\k100}test"))
    effect = KaraokeEffects(highlight="utopia_scanline", entry="tilt_pop", exit="spin_flip")
    track = Track(id="main", source=lambda s: s.style == "Main", layout=KaraokeRows(rows=3), effects=(effect,))
    scene = build_lyric_scene(doc, tracks=(track,))
    ref = weakref.ref(scene.plans[0].line)
    del scene
    gc.collect()
    assert ref() is None
