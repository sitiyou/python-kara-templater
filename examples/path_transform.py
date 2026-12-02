"""A continuous circle → square → star loop rendered entirely by the Hook."""

from itertools import pairwise
from pathlib import Path

from kara_templater import (
    Color,
    Document,
    DrawGradient,
    Scene,
    Transform,
    Vec2,
    VectorPath,
)


def build(document: Document) -> Scene:
    width, height = document.width, document.height
    radius = min(width, height) * 0.28
    circle = VectorPath.circle(radius)
    square = VectorPath.rectangle(radius * 1.8, radius * 1.8)
    star = VectorPath.star(5, radius * 1.22, radius * 0.53)
    gradient = DrawGradient(
        fill=(
            (-radius, Color.hex("#92f5ea")),
            (0.0, Color.hex("#67b6fa")),
            (radius, Color.hex("#ae82f9")),
        )
    )
    scene = Scene(width=width, height=height)
    shapes = (circle, square, star, circle)
    for i, (source, target) in enumerate(pairwise(shapes)):
        scene.add(
            Transform(
                source,
                target,
                1.5 * i,
                1.5 * (i + 1),
                position=Vec2(width / 2, height / 2),
                gradient=gradient,
            )
        )
    return scene


if __name__ == "__main__":
    build(Document(width=640, height=360)).export(Path("build/path_transform.hook"))
