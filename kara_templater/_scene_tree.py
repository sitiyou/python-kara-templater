"""Resolve drawable leaves in scene order and intersect their visible lifetimes."""

from collections.abc import Iterable
from dataclasses import dataclass

from ._scene_branches import Branch
from .scene import (
    AssDialogue,
    ObjectGroup,
    PathObject,
    Scene,
    TextObject,
)
from .scene_animation import VisualState
from .scene_evaluation import SceneEvaluator
from .text_geometry import _VectorGuideText, text_to_path


@dataclass(frozen=True)
class SceneLeaf:
    node: TextObject | PathObject
    parents: tuple[ObjectGroup, ...]
    start: float
    end: float
    evaluator: SceneEvaluator

    @property
    def referenced(self) -> bool:
        # This slot already belongs to the validated evaluator snapshot.
        return self.node.id in self.evaluator._dependent

    def at(self, time: float) -> VisualState:
        return self.evaluator.at(self.node.id, time)


def scene_leaves(
    scene: Scene,
    evaluator: SceneEvaluator,
) -> tuple[
    tuple[SceneLeaf, ...],
    tuple[AssDialogue, ...],
    tuple[str, ...],
]:
    evaluator._materialize_all_planned()
    return branch_leaves(evaluator._branches, evaluator)


def branch_leaves(
    branches: Iterable[Branch], evaluator: SceneEvaluator,
) -> tuple[tuple[SceneLeaf, ...], tuple[AssDialogue, ...], tuple[str, ...]]:
    leaves: list[SceneLeaf] = []
    native: list[AssDialogue] = []
    order: list[str] = []
    for branch in branches:
        for i, (node, parents) in enumerate(branch.entries):
            if isinstance(node, AssDialogue):
                native.append(node)
                order.append(node.id)
                continue
            if isinstance(node, ObjectGroup):
                continue
            start, end = branch.native.windows[i * 2:i * 2 + 2]
            if end > start:
                if isinstance(node, _VectorGuideText):
                    node = text_to_path(node, path=node.outline.path)
                leaves.append(SceneLeaf(node, parents, start, end, evaluator))
                order.append(node.id)
    return tuple(leaves), tuple(native), tuple(order)
