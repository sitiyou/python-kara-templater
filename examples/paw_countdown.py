"""Four paw prints squash and disappear one beat at a time before a lyric."""

from pathlib import Path

from kara_templater import (
    Document,
    Group,
    Keyframe,
    Motion,
    PathDraw,
    Scene,
    Track,
    Vec2,
    VectorPath,
)


def paw_countdown(
    position: Vec2, start: float, step_seconds: float
) -> tuple[Group, ...]:
    """Place four beat indicators above a row, starting at the leftmost paw."""
    if step_seconds <= 0:
        raise ValueError("step_seconds must be positive")
    pad_and_toes = (
        (0, 4, 8, 6),
        (-9, -3, 2.4, 3.4),
        (-3, -7, 2.6, 3.8),
        (3, -7, 2.6, 3.8),
        (9, -3, 2.4, 3.4),
    )
    dot = VectorPath.circle(1)
    paws = []
    for i in range(4):
        beat = start + i * step_seconds
        stop = beat + step_seconds
        motion = Motion(
            (
                Keyframe(start),
                Keyframe(beat + 0.44 * step_seconds),
                Keyframe(beat + 0.50 * step_seconds, scale_x=1.22, scale_y=0.84),
                Keyframe(beat + 0.63 * step_seconds),
            )
        )
        paws.append(
            Group(
                tuple(
                    PathDraw(
                        dot, start, stop, position=Vec2(x, y), scale=Vec2(rx, ry),
                        motion=motion,
                    )
                    for x, y, rx, ry in pad_and_toes
                ),
                position=Vec2(position.x + i * 30, position.y),
                start=start,
                end=stop,
            )
        )
    return tuple(paws)


if __name__ == "__main__":
    song = Document.load(Path(__file__).with_name("karaoke.ass"))
    scene = Scene(width=song.width, height=song.height).add(Track(source=song))
    scene.add(*paw_countdown(Vec2(song.width / 2 - 45, song.height / 2), 0, 0.25))
    scene.export("build/paw-countdown.hook")
