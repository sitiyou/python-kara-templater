import pytest

from kara_templater.fronts import Crossing, KeyframeFront


def test_step_crosses_multiple_centers_without_repeating_on_hold():
    front = KeyframeFront(((0, 0), (.2, 0), (.2, 80), (.8, 80), (.8, 120)))
    assert [front.crossings(x) for x in (20, 60, 100)] == [
        (Crossing(.2, 1),), (Crossing(.2, 1),), (Crossing(.8, 1),),
    ]
    for t, x in ((.8, 120), (.19, 0), (.79, 80), (.2, 80), (0, 0)):
        assert front.at(t) == x


def test_return_trip_and_turnaround():
    front = KeyframeFront(((0, 0), (1.2, 120), (2.4, 0)))
    for center in (20, 60, 100):
        outward, back = front.crossings(center)
        assert (outward.direction, back.direction) == (1, -1)
        assert (outward.seconds, back.seconds) == pytest.approx((center / 100, 2.4 - center / 100))
        assert front.at(back.seconds) == pytest.approx(center)
    assert front.crossings(120) == (Crossing(1.2, 1),)


def test_wipe_can_paint_a_sample_only_front_and_diagnose_arrival(tmp_path):
    from kara_templater import (
        CueContext,
        Document,
        EventOrigin,
        Jump,
        Lifetime,
        OnCrossing,
        Scene,
        SourceRef,
        WipeCue,
    )

    class SampleOnly:
        def at(self, seconds: float) -> float:
            return seconds ** 2

    context = CueContext("cue", Lifetime(1, 2), (1, 2), EventOrigin((SourceRef("lead"),), "cue"))
    front = SampleOnly()
    cue = WipeCue(front=front, size=20)(context)
    scene = Scene(Document.create()).add(*cue.objects)
    scene.export(tmp_path / "sampled.hook", fps=24)
    with pytest.raises(ValueError, match=r"Jump on 'cue/icon:0'.*crossings.*SampleOnly"):
        WipeCue(front=front, on_crossing=(OnCrossing(Jump(), .2),))(context)


@pytest.mark.parametrize("shape", ("circle", "star", "petal"))
def test_row_wipe_binds_same_clock_to_both_halves(shape, tmp_path):
    from kara_templater import (
        CueContext,
        Document,
        EventOrigin,
        Jump,
        Lifetime,
        ObjectGroup,
        OnCrossing,
        Scene,
        SourceRef,
        WipeCue,
    )

    context = CueContext("row", Lifetime(1, 2.2), (1, 2.2), EventOrigin((SourceRef("lead"),), "cue"))
    cue = WipeCue(shape=shape, size=20, count=3, spacing=20,
                  on_crossing=(OnCrossing(Jump(8), .2),))(context)
    scene = Scene(Document.create()).add(*cue.objects)
    from kara_templater import RectangleClip, RectangleKeyframes

    for index, group in enumerate(cue.objects):
        assert isinstance(group, ObjectGroup)
        hit = group.animations[0].start
        before, after = group.children
        assert hit == pytest.approx((.2, .6, 1)[index])
        assert isinstance(before.clip, RectangleClip) and isinstance(before.clip.deform, RectangleKeyframes)
        assert isinstance(after.clip, RectangleClip) and isinstance(after.clip.deform, RectangleKeyframes)
        assert before.clip.deform.bounds_at(hit)[0] == pytest.approx(10)
        assert after.clip.deform.bounds_at(hit)[2] == pytest.approx(10)
        for node in group.children:
            assert scene.evaluator().at(node.id, 1 + hit + .1).position.y == pytest.approx(-8)
    scene.export(tmp_path / "row.hook", fps=30)


def test_birth_capture_and_attached_particle_are_seekable(tmp_path):
    from kara_templater import (
        Document,
        Emission,
        Lifetime,
        PathObject,
        Scene,
        Transform,
        Vec2,
        VectorPath,
        VisualState,
        emit_particles,
    )

    def character(time):
        return Vec2(20 + 80 * time, 20)

    def particle(context):
        return PathObject(id=context.id, lifetime=Lifetime(context.birth, context.birth + 1),
                          path=VectorPath.circle(3), state=VisualState(position=context.position))

    birth = (Emission("center", 1),)
    spark, = emit_particles(birth, particle, emitter=character, id="spark")
    ripple, = emit_particles(birth, particle, emitter=character, follow=True, id="ripple")
    scene = Scene(Document.create(width=200, height=60)).add(
        spark.animate(Transform(offset=lambda p: Vec2(20 * p, 0)), duration=1), ripple,
    )
    evaluator = scene.evaluator()
    for time, xs in ((1.5, (110, 140)), (1, (100, 100)), (1.5, (110, 140))):
        assert tuple(evaluator.at(node.id, time).position.x for node in (spark, ripple)) == xs
    scene.export(tmp_path / "particles.hook", fps=30)


def test_one_returning_provider_drives_fireworks_and_first_only_jumps():
    from dataclasses import replace

    from kara_templater import (
        CueContext,
        Emission,
        EventOrigin,
        Jump,
        Lifetime,
        OnCrossing,
        SourceRef,
        Sparkle,
        Vec2,
        WipeCue,
        emit_particles,
    )

    lifetime = Lifetime(0, 2.4)
    context = CueContext("count", lifetime, (0, 1.2, 2.4), EventOrigin((SourceRef("lead"),), "cue"))
    births = []
    def decorate(target, icon):
        events = target.arrivals(action="spark")
        particles = emit_particles(
            (Emission(str(i), target.time_origin + hit.seconds) for i, hit in enumerate(events)),
            Sparkle(duration=.05), emitter=lambda time: Vec2(10, 10), id=target.id + "/spark",
        )
        births.extend((hit.seconds, target.id, hit.direction) for hit in events)
        return replace(icon, children=(*icon.children, *particles))

    cue = WipeCue(size=20, count=3, spacing=20, front=KeyframeFront(((0, 0), (1.2, 1), (2.4, 0))),
                  on_crossing=(OnCrossing(Jump(8), .2),), decorate=decorate)(context)
    assert [len(icon.animations) for icon in cue.objects] == [1, 1, 1]
    ordered = sorted(births)
    assert [t for t, _, _ in ordered] == pytest.approx([.2, .6, 1, 1.4, 1.8, 2.2])
    assert [(target[-1], direction) for _, target, direction in ordered] == [
        ("0",1), ("1",1), ("2",1), ("2",-1), ("1",-1), ("0",-1),
    ]


def test_explicit_clock_can_drive_a_sample_only_cue():
    from kara_templater import (
        CueContext,
        EventOrigin,
        Jump,
        Lifetime,
        SourceRef,
        WipeCue,
    )

    class Custom:
        def at(self, time: float) -> float:
            return time*time

    context = CueContext("custom", Lifetime(0, 1), (0, 1), EventOrigin((SourceRef("lead"),), "cue"))
    content = WipeCue(front=Custom(), decorate=lambda target, icon: icon.animate(
        Jump(8), at=.4, duration=.2, compose=True,
    ))(context)
    assert content.objects[0].at(.5).position.y == pytest.approx(-8)


def test_cue_window_preserves_late_action_clock():
    from kara_templater import (
        CueContext,
        EventOrigin,
        Jump,
        Lifetime,
        ObjectGroup,
        OnCrossing,
        SourceRef,
        WipeCue,
    )

    life = Lifetime(3, 4)
    ctx = CueContext("short", life, (3, 4), EventOrigin((SourceRef("lead"),), "cue"))
    front = KeyframeFront(((0, 0), (.9, 0), (1, 1)))
    window, = WipeCue(size=20, front=front, on_crossing=(OnCrossing(Jump(8), .2),))(ctx).objects
    assert window.lifetime == life
    assert isinstance(window, ObjectGroup)
    icon, = window.children
    clip, = icon.animations
    assert clip.start == pytest.approx(.95)
    assert clip.duration == .2
