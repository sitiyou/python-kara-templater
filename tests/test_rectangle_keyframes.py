"""Known rectangle curves share the mask evaluator with arbitrary callbacks."""

from dataclasses import replace

import pytest

from kara_templater import (
    AssBudget,
    Document,
    Lifetime,
    ObjectGroup,
    PathObject,
    RectangleClip,
    RectangleKeyframes,
    Scene,
    SceneCompileError,
    VectorPath,
)
from kara_templater._raster import rasterize


def curve():
    return RectangleKeyframes(
        (
            (0, (0, 0, 0, 12)),
            (0.2, (0, 0, 8, 12)),
            (0.4, (0, 0, 8, 12)),
            (0.4, (0, 0, 2, 12)),
            (0.6, (0, 0, 12, 12)),
        )
    )


def test_known_curve_holds_pauses_resets_and_preserves_empty_coordinates():
    mask = curve()
    assert mask.bounds_at(-1) == (0, 0, 0, 12)
    assert mask.sample(0) is None
    assert mask.sample(0.1) == (0, 0, 4, 12)
    assert mask.sample(0.3) == (0, 0, 8, 12)
    assert mask.bounds_at(0.4, before=True) == (0, 0, 8, 12)
    assert mask.sample(0.4) == (0, 0, 2, 12)
    assert mask.sample(0.5) == pytest.approx((0, 0, 7, 12))
    assert mask.sample(2) == (0, 0, 12, 12)
    assert mask.breakpoints == (0, 0.2, 0.4, 0.6)


@pytest.mark.parametrize("inverse", (False, True))
def test_known_curve_uses_common_sampling_and_keeps_clock_after_crop(inverse):
    doc = Document.create(width=32, height=32)
    leaf = PathObject(
        id="masked",
        lifetime=Lifetime(1.1, 1.8),
        clock_start=1,
        path=VectorPath.rectangle(16, 12),
        clip=RectangleClip(0, 0, 16, 12, inverse=inverse, deform=curve()),
    )
    group = ObjectGroup(
        id="root",
        lifetime=leaf.lifetime,
        children=(leaf,),
    )
    budget = AssBudget()
    result = Scene(doc).add(group).ass.compile(budget=budget)
    for time, front in ((1100, 4), (1200, 8), (1300, 8), (1400, 2), (1600, 12)):
        reference = (
            Scene(doc)
            .add(replace(leaf, clip=RectangleClip(0, 0, front, 12, inverse=inverse)))
            .ass.compile()
        )
        assert (
            rasterize(result.document.dumps(), time, (32, 32)).rgba
            == rasterize(reference.document.dumps(), time, (32, 32)).rgba
        )


@pytest.mark.parametrize(
    "keys",
    (
        (),
        ((1, (0, 0, 1, 1)), (0, (0, 0, 1, 1))),
        ((0, (1, 0, 0, 1)),),
        ((0, (0, 1, 1, 0)),),
        ((float("nan"), (0, 0, 1, 1)),),
        ((0, (0, 0, float("inf"), 1)),),
        ((0, (0, 0, 1, 1)),) * 3,
    ),
)
def test_invalid_known_curves_are_rejected(keys):
    with pytest.raises(ValueError):
        RectangleKeyframes(keys)


@pytest.mark.parametrize("inverse", (False, True))
def test_native_curve_preserves_cropped_clock_pauses_resets_and_event_cost(inverse):

    doc = Document.create(width=32, height=32)
    leaf = PathObject(
        id="native",
        lifetime=Lifetime(1.1, 1.8),
        clock_start=1,
        path=VectorPath.rectangle(16, 12),
        clip=RectangleClip(0, 0, 16, 12, inverse=inverse, deform=curve()),
    )
    scene = Scene(doc).add(leaf)
    result = scene.ass.compile(native_tweens=True, budget=AssBudget(max_events=4))
    assert result.event_count == 4
    assert result.objects[0].strategy == "native-clip"
    events = result.document.lines
    assert r"\t(-100,100,1," in events[0].text
    assert r"\t(" not in events[1].text  # plateau
    assert r"\t(" not in events[-1].text  # held tail
    with pytest.raises(SceneCompileError, match="event budget"):
        scene.ass.compile(native_tweens=True, budget=AssBudget(max_events=3))
    for time, front in (
        (1100, 4),
        (1150, 6),
        (1200, 8),
        (1390, 8),
        (1400, 2),
        (1440, 4),
        (1500, 7),
        (1600, 12),
    ):
        reference = (
            Scene(doc)
            .add(replace(leaf, clip=RectangleClip(0, 0, front, 12, inverse=inverse)))
            .ass.compile()
        )
        assert (
            rasterize(result.document.dumps(), time, (32, 32)).rgba
            == rasterize(reference.document.dumps(), time, (32, 32)).rgba
        )


def test_native_curve_maps_local_bounds_and_falls_back_for_custom_animation():
    from kara_templater import StateFunction, Vec2, VisualState

    doc = Document.create(width=64, height=32)
    leaf = PathObject(
        id="local",
        lifetime=Lifetime(0, 1),
        path=VectorPath.rectangle(16, 12),
        state=VisualState(position=Vec2(8, 6), scale=Vec2(2, 1)),
        clip=RectangleClip(0, 0, 16, 12, space="local", deform=curve()),
    )
    result = Scene(doc).add(leaf).ass.compile(native_tweens=True)
    assert result.objects[0].strategy == "native-clip"
    assert r"\clip(8,6,8,18)" in result.document.lines[0].text
    assert r"\clip(8,6,24,18)" in result.document.lines[0].text
    animated = leaf.animate(
        StateFunction(lambda state, t: replace(state, scale=state.scale * (1 + t * t))),
        duration=1,
    )
    with pytest.raises(SceneCompileError, match="frame sampling"):
        Scene(doc).add(animated).ass.compile()


@pytest.mark.parametrize("inverse", (False, True))
def test_native_empty_mask_matches_normal_and_inverse_visibility(inverse):
    doc = Document.create(width=32, height=32)
    leaf = PathObject(
        id="empty",
        lifetime=Lifetime(0, 1),
        path=VectorPath.rectangle(16, 12),
        clip=RectangleClip(
            0,
            0,
            16,
            12,
            inverse=inverse,
            deform=RectangleKeyframes(
                (
                    (0, (0, 0, 0, 12)),
                    (0.2, (0, 0, 0, 12)),
                    (0.4, (0, 0, 8, 12)),
                )
            ),
        ),
    )
    actual = Scene(doc).add(leaf).ass.compile(native_tweens=True)
    reference = Scene(doc)
    if inverse:
        reference.add(replace(leaf, clip=None))
    expected = reference.ass.compile()
    for time in (0, 100, 200):
        assert (
            rasterize(actual.document.dumps(), time, (32, 32)).rgba
            == rasterize(expected.document.dumps(), time, (32, 32)).rgba
        )


def test_overridden_curve_evaluation_is_not_assumed_linear():
    class CurvedRectangle(RectangleKeyframes):
        def bounds_at(
            self, time: float, *, before: bool = False
        ) -> tuple[float, float, float, float]:
            left, top, right, bottom = super().bounds_at(time, before=before)
            return left, top, right * right / 8, bottom

    leaf = PathObject(
        id="custom",
        lifetime=Lifetime(0, 1),
        path=VectorPath.rectangle(16, 12),
        clip=RectangleClip(
            0,
            0,
            16,
            12,
            deform=CurvedRectangle(
                (
                    (0, (0, 0, 0, 12)),
                    (1, (0, 0, 8, 12)),
                )
            ),
        ),
    )
    with pytest.raises(SceneCompileError, match="frame sampling"):
        Scene(Document.create(width=32, height=32)).add(leaf).ass.compile()


@pytest.mark.parametrize("inverse", (False, True))
def test_sampled_known_masks_budget_only_changing_sections_and_keep_resets(inverse):
    from kara_templater import AnimationClip, StateFunction

    # A late arbitrary animation forces sampled output. Long held mask ranges
    # must not inflate preflight, including an instantaneous reset in the hold.
    mask = RectangleKeyframes(
        (
            (1, (0, 0, 0, 12)),
            (2, (0, 0, 16, 12)),
            (15, (0, 0, 16, 12)),
            (15, (0, 0, 8, 12)),
            (29, (0, 0, 8, 12)),
        )
    )
    node = PathObject(
        id="long-hold",
        lifetime=Lifetime(0, 30),
        path=VectorPath.rectangle(16, 12),
        clip=RectangleClip(0, 0, 16, 12, inverse=inverse, deform=mask),
        animations=(
            AnimationClip(
                29,
                1,
                StateFunction(
                    lambda state, p: replace(state, opacity=1 - p),
                    frozenset(("opacity",)),
                ),
            ),
        ),
    )
    doc = Document.create(width=32, height=32)
    with pytest.raises(SceneCompileError, match="frame sampling"):
        Scene(doc).add(node).ass.compile()


def test_packed_glyph_rectangles_retain_resets_and_editable_fields_across_pickle():
    import pickle
    from array import array

    from kara_templater import _core

    path = array("d", (.25, 2., .5, .5, 7., 1., .75, 12., .5))
    strips = tuple(_core.scanline_strips(path, 5, 0, 2, 9, sides=True, same_coverage=False,
                                        same_paint=False, reverse=True))
    assert [(weight, paint, host) for weight, paint, host, _ in strips] == [(1, False, False), (1, True, True)]
    track = RectangleKeyframes._from_records(strips[0][3])
    for source in (track, pickle.loads(pickle.dumps(track))):
        assert source.bounds_at(.25, before=True) == (0, 2, 0, 9)
        assert source.bounds_at(.25) == (.75, 2, 2, 9)
        assert source.bounds_at(.75, before=True) == (10.75, 2, 12, 9)
        assert source.bounds_at(.75) == (0, 2, 0, 9)
        assert replace(source) == RectangleKeyframes(source.keyframes)
        assert source.breakpoints == (.25, .5, .75)
    assert pickle.loads(pickle.dumps(track)).keyframes == track.keyframes


def test_rectangle_from_older_packed_pickle_retains_reset_before_edits():
    import pickle
    from array import array

    # Previous wheels saved a native-endian array as the only field of generated masks.
    mask = object.__new__(RectangleKeyframes)
    mask.__dict__["_records"] = array("d", (value for time, rect in curve().keyframes for value in (time, *rect)))
    assert mask._time_range == (0., .6)
    assert mask.bounds_at(.4, before=True) == (0., 0., 8., 12.)
    restored = pickle.loads(pickle.dumps(mask))
    assert restored._trim_end(.4).keyframes[-2:] == curve().keyframes[2:4]
    assert replace(restored) == curve()


def test_packed_definition_keys_precede_mask_bytes_and_keep_projection():
    from struct import pack

    from kara_templater import PreparedPortableScene, compile_scene_hook

    keys = curve().keyframes
    clip = {"space": "local", "bounds": [0, 0, 1, 1], "projection": [.25, 2.]}
    scene = {"width": 32, "height": 32, "end": 1, "definitions": {"clips": [{**clip, "keys": keys}]},
             "draws": [{"first": 0, "stop": 1, "clipRef": 0, "planes": [
                 {"x": 0, "y": 0, "width": 2, "height": 2, "pixels": bytes((20, 111, 43, 252))}]}]}
    expected = compile_scene_hook(scene)
    data = b"".join(pack("<5d", t, *rect) for t, rect in keys)
    packed = {**scene, "definitions": {"clips": [{**clip, "keyData": data}]}}
    with PreparedPortableScene(packed) as prepared:
        assert prepared.export_hook() == expected
    with pytest.raises(ValueError):
        compile_scene_hook({**scene, "definitions": {"clips": [{**clip, "keyData": data[:-1]}]}})


def test_row_paint_edits_keep_alias_clocks_material_identity_and_original_nodes():
    from kara_templater import MaterialClip, MaterialEffect, TextObject
    from kara_templater.lyrics._glyph_paint import GlyphPaintEdits

    mask = curve()
    clip = RectangleClip(0, 0, 20, 20, deform=mask)
    face = TextObject(id="face", text="a", lifetime=Lifetime(3, 4), clip=clip)
    rim = replace(face, id="rim")
    later = replace(face, id="later", clock_start=3.1)
    tint = MaterialClip(effect=MaterialEffect())
    edits = GlyphPaintEdits()
    edits.tint(tint, (face, rim))
    edits.release(3.55, [face, rim])
    edits.scale([face, rim, later])
    edits.substitute(replace(rim, filled=False))
    edits.tint(tint, (face, rim))
    edits.release(3.25, [face, rim, later])
    inks = edits.apply()
    assert inks["face"].material_effects == (tint, tint)
    assert inks["face"].material_effects[0] is inks["rim"].material_effects[0] is tint
    assert inks["rim"].material_effects == (tint,) and not inks["rim"].filled
    def mask_of(ink: TextObject) -> RectangleKeyframes:
        assert isinstance(ink.clip, RectangleClip) and isinstance(ink.clip.deform, RectangleKeyframes)
        return ink.clip.deform

    assert mask_of(inks["face"]) is mask_of(inks["rim"])
    assert mask_of(inks["face"]) is not mask_of(inks["later"])
    assert mask_of(inks["face"]).keyframes[-1][0] == .25
    assert mask_of(inks["later"]).keyframes[-1][0] == .15
    assert all(node.scale_border for node in inks.values())
    assert mask_of(face) is mask and face.material_effects == () and not face.scale_border
    invalid = GlyphPaintEdits()
    invalid.release(4.5, [face])
    with pytest.raises(ValueError, match="clip breakpoint outside object lifetime"):
        invalid.apply()


def test_row_paint_keeps_each_custom_ink_constructor_call():
    from dataclasses import dataclass

    from kara_templater import MaterialClip, MaterialEffect, TextObject
    from kara_templater.lyrics._glyph_paint import GlyphPaintEdits

    calls = []
    @dataclass(frozen=True, kw_only=True)
    class CustomInk(TextObject):
        def __post_init__(self):
            super().__post_init__()
            calls.append(len(self.material_effects))

    first = CustomInk(id="first", text="x", lifetime=Lifetime(1, 2))
    other = replace(first, id="other")
    tint = MaterialClip(effect=MaterialEffect())
    edits = GlyphPaintEdits()
    edits.tint(tint, (first, other))
    edits.tint(tint, (other, first))
    assert calls == [0, 0, 1, 1, 2, 2]
    assert edits.apply()["first"].material_effects == (tint, tint)
