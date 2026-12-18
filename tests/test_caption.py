"""Composition, glyph scheduling and independent focus geometry."""

from dataclasses import replace

import pytest

from kara_templater import (
    AlphaLevels,
    BackingLayer,
    Brush,
    ClusterMotion,
    FocusSweep,
    InkDevelop,
    Keyframe,
    LinearField,
    Motion,
    OpacityMask,
    Scene,
    ShaderPaint,
    Stagger,
    VariableBlur,
    Vec2,
    VectorPath,
    compose,
)


def test_shaped_clusters_keep_disconnected_marks_and_order():
    scene = Scene()
    settle = ClusterMotion(
        lambda i: Motion((Keyframe(0, x=30 + 7 * i), Keyframe(0.5))), Stagger(0.1)
    )
    letters = compose(settle).draws(scene, "i B", "DejaVu Sans", 58, 3, 5, Vec2())
    assert len(letters) == 2
    first, last = letters
    assert first.motion and last.motion
    assert first.motion.keyframes[0].x == 30
    assert last.motion.keyframes[0].x == 37
    assert last.motion.keyframes[0].time == pytest.approx(3.1)
    assert last.motion.keyframes[-1].x == 0
    assert last.motion.keyframes[-1].time == pytest.approx(3.6)
    for order in ("reverse", "random"):
        style = compose(replace(settle, stagger=Stagger(0.1, order, seed=9)))
        runs = style.draws(scene, "i B", "DejaVu Sans", 58, 3, 5, Vec2())
        assert runs == style.draws(scene, "i B", "DejaVu Sans", 58, 3, 5, Vec2())
        assert [r.shape for r in runs] == [first.shape, last.shape]
        if order == "reverse":
            assert runs[0].motion and runs[0].motion.keyframes[0].time == pytest.approx(
                3.1
            )


def test_focus_directions_and_custom_schedule():
    left = FocusSweep("left_to_right", duration=2, feather=10)
    assert left.mask(100, 30).keyframes == ((0, -5), (2, 105))
    assert replace(left, reverse=True).mask(100, 30).keyframes == ((0, 105), (2, -5))
    assert FocusSweep("inward").mask(100, 30).feather < 0
    assert FocusSweep("radial").mask(100, 30).center == Vec2(50, -15)
    assert FocusSweep(45).mask(100, 30).angle == pytest.approx(45)
    front = FocusSweep(
        "top_to_bottom", keys=((0, 0), (1, 0.5)), relative=True, feather=0.5
    )
    assert front.mask(100, 30).keyframes[-1][1] == pytest.approx(-15)
    assert front.mask(100, 30).feather == 15
    trace = FocusSweep("path", path=(Vec2(0, -15), Vec2(100, -15)), feather=10)
    assert 20 <= trace.mask(100, 30).keyframes[-1][1] < 24
    with pytest.raises(ValueError, match="polyline"):
        FocusSweep("path", path=(Vec2(), Vec2())).mask(100, 30)
    with pytest.raises(ValueError, match="direction"):
        replace(front, reverse=True).mask(100, 30)


def test_compose_shared_field_short_cue_and_motion():
    scene = Scene(width=800, height=240, end=1.2)
    style = compose(
        InkDevelop(blur=(0, 0)),
        FocusSweep(37),
        BackingLayer(Brush(blur=8)),
        ClusterMotion(
            lambda i: Motion((Keyframe(0, skew_x=-0.2), Keyframe(1))), Stagger(0.3)
        ),
        OpacityMask(start=0.3, duration=0.4),
        Motion((Keyframe(0.8), Keyframe(1.2, x=-30))),
    )
    draws = style.draws(scene, "Test", "DejaVu Sans", 60, 0.5, 1.2, Vec2(240, 110))
    glow, *letters = draws
    assert len(letters) == 4
    assert glow.brush.blur and not glow.materials
    for letter in letters:
        assert letter.motion and letter.brush.variable_blur
        keys = [k.time for k in letter.motion.keyframes]
        assert keys == sorted(set(keys)) and keys[0] >= 0.5 and keys[-1] == 1.2
        assert [c.program for c in letter.materials] == [
            "ink_develop",
            "opacity_mask",
        ]
    scene.add(*draws)
    assert b"karaVariableBlur" in scene.compile_hook()


def test_invalid_effect_combinations():
    with pytest.raises(ValueError, match="duplicate"):
        compose(Motion((Keyframe(0), Keyframe(1))), Motion((Keyframe(0), Keyframe(1))))
    with pytest.raises(ValueError, match="focus field"):
        compose(InkDevelop(), FocusSweep()).draws(
            Scene(), "A", "DejaVu Sans", 30, 0, 2, Vec2()
        )
    with pytest.raises(ValueError, match="consecutive uniform"):
        compose(FocusSweep(), VariableBlur(((0, 0), (1, 4)), axis="uniform")).draws(
            Scene(), "A", "DejaVu Sans", 30, 0, 2, Vec2()
        )


def test_primitives_are_independent_and_share_coordinates():
    field = LinearField(90)
    assert field.sample(Vec2(12, 37)) == pytest.approx(37)
    assert FocusSweep(field).mask(120, 60).angle == pytest.approx(90)
    assert Stagger(0.2, "reverse").offsets(3) == pytest.approx((0.4, 0.2, 0))
    assert Stagger(0.1).offsets(2, distances=(0, 10)) == (0, 1)
    scene = Scene()
    move = Motion((Keyframe(0), Keyframe(2, x=-30)))
    mask = OpacityMask(field, duration=2, feather=20)

    def line(*effects):
        return compose(*effects).draws(
            scene, "i", "DejaVu Sans", 56, 0, 2, Vec2(40, 80)
        )

    [masked] = line(mask)
    [moving] = line(move)
    [both] = line(move, mask)
    assert masked.motion is None and masked.brush.variable_blur is None
    assert not moving.materials
    assert both.materials == masked.materials and both.motion == moving.motion == move
    [copy, face] = line(BackingLayer(Brush(blur=5), move))
    assert copy.motion == move and face.motion is None and copy.shape == face.shape
    assert copy.brush.blur == 5 and not face.brush.blur
    with pytest.raises(ValueError, match="low"):
        AlphaLevels(0.7, 0.4)
    scene.add(*line(AlphaLevels(), mask))
    assert b"//!HOOK MAIN" in scene.compile_hook()


def test_lab_studies_are_not_automatically_presets():
    import tomllib

    from tools.generate_coverage import DOCS, load_catalog

    cards, _ = load_catalog()
    studies = tomllib.loads((DOCS / "examples/caption-studies.toml").read_text())[
        "study"
    ]
    assert {s["id"] for s in studies} & cards.keys() == {"ink-develop"}
    assert cards["ink-develop"]["kind"] == "preset"
    assert not {"azure-sweep", "spectrum-meter", "caption-frame"} & cards.keys()
    for study in studies:
        assert all(cards[part]["kind"] == "primitive" for part in study["uses"])
    for name in ("slide", "timeline"):
        assert cards[name]["kind"] == "example"


def test_word_bounce_separates_trace_from_sharp_word():
    from examples.component_previews import build
    from kara_templater import TextDraw
    from tools.generate_coverage import load_catalog

    assert load_catalog()[0]["word-bounce"]["kind"] == "example"
    scene = build("word-bounce")
    draws = [item for item in scene._items if isinstance(item, TextDraw)]
    first, *trace, second, last, translation = draws
    assert len(trace) == 3
    assert all(
        t.brush.blur and t.text == second.text and t.end == second.start for t in trace
    )
    assert all(t.start == 4 / scene.fps for t in trace)
    assert [word.start * scene.fps for word in (first, second, last)] == [5, 6, 7]
    assert translation.start == last.start
    assert last.end < second.end < first.end < translation.end
    assert b"//!HOOK MAIN" in scene.compile_hook()


@pytest.mark.parametrize("text", ["日A", "A日"])
def test_caption_does_not_substitute_a_font_for_the_first_character(text):
    with pytest.raises(ValueError, match="font does not cover"):
        compose().draws(Scene(), text, "DejaVu Sans", 50, 0, 2, Vec2())


@pytest.mark.parametrize("text", ["gj", "_"])
def test_baseline_masks_and_fit_include_descenders(text):
    scene = Scene()
    style = compose(
        OpacityMask(LinearField("top_to_bottom")),
        FocusSweep("top_to_bottom", feather=2),
    )
    [draw] = style.draws(
        scene,
        text,
        "DejaVu Sans",
        50,
        0,
        2,
        Vec2(30, 60),
        baseline=True,
        box=Vec2(400, 20),
    )
    assert isinstance(draw.shape, VectorPath)
    ys = [s[-1] for c in draw.shape.contours for s in c.segments]
    bounds = draw.materials[0].arguments[1]
    assert isinstance(bounds, tuple) and len(bounds) == 2
    top, bottom = bounds
    assert top <= min(ys) and bottom >= max(ys) > 0
    assert (bottom - top) * draw.scale.y == pytest.approx(20)
    blur = draw.brush.variable_blur
    assert blur and blur.keyframes == ((0, top - 1), (1, bottom + 1))
    assert b"karaVariableBlur" in scene.add(draw).compile_hook()


@pytest.mark.parametrize(
    ("effect", "name"),
    [
        (AlphaLevels(), "alpha_levels"),
        (InkDevelop(), "ink_develop"),
        (OpacityMask(), "opacity_mask"),
    ],
)
def test_caption_materials_reject_conflicts_in_either_order(effect, name):
    custom = ShaderPaint(name, "")
    style = compose(effect)
    args = ("A", "DejaVu Sans", 50, 0, 2, Vec2())
    scene = Scene().register_material(custom)
    with pytest.raises(ValueError, match="conflicting material"):
        style.draws(scene, *args)
    assert scene._materials[name] is custom
    scene = Scene()
    style.draws(scene, *args)
    style.draws(scene, *args)
    with pytest.raises(ValueError, match="conflicting material"):
        scene.register_material(custom)
