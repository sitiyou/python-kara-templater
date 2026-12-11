"""Run python -m examples.timed_dissolve to export both 30 fps Hooks."""

from dataclasses import replace
from pathlib import Path

from examples.component_previews import HEIGHT, WIDTH, sample_line, sample_track
from kara_templater import (
    Animation,
    Color,
    Keyframe,
    LyricSpan,
    Motion,
    Scene,
    StippleDissolve,
    SweepBinding,
    SweepHit,
    TransitionPreset,
    Vec2,
    WipeHighlight,
    em,
)

STEP = 0.2
dust = StippleDissolve(
    colors=(Color.hex("#f6f3ec"), Color.hex("#d97757"), Color.hex("#b5ada2")),
    drift=Vec2(48, -70),
    density=1.1,
    seed=11,
)


def disappear(hit: SweepHit) -> Animation:
    """Follow the crossing two places ahead, then finish in order after singing."""
    ahead = hit.relative(2)
    if ahead is not None:
        return dust.during(ahead.timing.interval)
    return dust.at(hit.line.end + hit.tail_index(2) * STEP, duration=STEP)


lift = Motion((Keyframe(0, easing="smooth"), Keyframe(0.24, y=-66)))


def leave(hit: SweepHit) -> Animation | tuple[Animation, Animation]:
    """Lift the last pair, then let the next line cue their release."""
    following = hit.relative_line(1)
    if following is None or hit.relative(2) is not None:
        return disappear(hit)
    start = following.line.timing.start
    return (
        lift.at(hit.line.end),
        dust.at(start + hit.tail_index(2) * 0.30, duration=0.30),
    )


def build(*, handoff: bool = False) -> Scene:
    """Add a second line on the same row to demonstrate overlapping exits."""
    first = sample_line(
        ("星|ほし", 0.45),
        ("の", 0.22),
        ("声|こえ", 0.55),
        ("が", 0.20),
        ("溶|と", 0.52),
        ("け", 0.28),
        ("る", 0.42),
        start=0.50,
    )
    track = replace(
        sample_track(first),
        font="Noto Serif CJK JP",
        size=56,
        tail=0,
        color=Color.hex("#cfc6b8"),
        outline_color=Color.hex("#1c1a18"),
        highlight=WipeHighlight(
            color=Color.hex("#f3aa80"),
            front_color=Color.hex("#d97757"),
            feather=em(0.14),
        ),
        transitions=TransitionPreset(exit="none"),
        bindings=(SweepBinding(LyricSpan(), disappear, scope="line"),),
    )
    if not handoff:
        return Scene(width=WIDTH, height=HEIGHT, fps=30, end=5.2).add(track)

    second = sample_line(
        ("夜空", 0.30),
        ("に", 0.25),
        ("響く", 0.40),
        ("光の中", 1.05),
        start=3.4,
        line_id="second",
    )
    overlap = replace(
        track,
        source=(first, second),
        size=52,
        preview=0.09,
        lane_gap=0,
        transitions=TransitionPreset(enter="fade", enter_duration=0.08, exit="none"),
        bindings=(SweepBinding(LyricSpan(), leave, scope="line"),),
    )
    return Scene(width=WIDTH, height=HEIGHT, fps=30, end=7.3).add(overlap)


if __name__ == "__main__":
    build().export(Path("build/timed_dissolve.hook"))
    build(handoff=True).export(Path("build/timed_handoff.hook"))
