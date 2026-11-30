"""Validated dependency graph and seekable world-state evaluation."""

from array import array
from bisect import bisect_right
from dataclasses import replace
from math import atan2, degrees, hypot

from . import _core
from ._scene_branches import DuplicateId, Entry, scene_branches
from .geometry import Vec2, finite
from .object_references import FollowObject
from .scene import AssDialogue, Scene, SceneObject
from .scene_animation import CHANNELS, VisualState, _pose_channels, _sample_affine
from .sources import EventOrigin


class SceneReferenceError(ValueError):
    """An invalid dependency, reference cycle, or failed world-state evaluation.

    object_id and optional origin locate the affected Scene object.
    """

    def __init__(
        self, message: str, *, object_id: str, origin: EventOrigin | None = None
    ) -> None:
        super().__init__(f"{object_id}: {message}")
        self.object_id = object_id
        self.origin = origin


def compose_states(parent: VisualState, child: VisualState) -> VisualState:
    if (parent.scale.x == parent.scale.y == 1 and parent.rotation == 0
            and parent.skew.x == parent.skew.y == 0):
        if parent.position.x == parent.position.y == 0 and parent.opacity == 1:
            return child
        return replace(child, position=parent.position + child.position,
                       opacity=parent.opacity * child.opacity)
    if type(parent) is VisualState and type(child) is VisualState:
        return _sample_affine(parent, 0, _pose_channels(child), child)
    # Subclasses can supply their own affine basis and singularity rule.
    position = parent.transform.apply(child.position)
    # Preserve the existing decomposed channels when no shear is introduced.
    if (
        parent.skew == Vec2()
        and child.skew == Vec2()
        and (parent.scale.x == parent.scale.y or child.rotation == 0)
    ):
        return replace(
            child,
            position=position,
            scale=Vec2(child.scale.x * parent.scale.x, child.scale.y * parent.scale.y),
            rotation=child.rotation + parent.rotation,
            opacity=child.opacity * parent.opacity,
        )
    matrix = parent.transform @ child.transform
    sx = hypot(matrix.a, matrix.b)
    if sx == 0:
        # The first basis vector has collapsed. Align the surviving y basis
        # without inventing a shear or dividing by its missing x scale.
        sy = hypot(matrix.c, matrix.d)
        return replace(
            child,
            position=position,
            scale=Vec2(0, sy),
            rotation=degrees(atan2(-matrix.c, matrix.d)) if sy else 0,
            skew=Vec2(),
            opacity=child.opacity * parent.opacity,
        )
    ux, uy = matrix.a / sx, matrix.b / sx
    return replace(
        child,
        position=position,
        scale=Vec2(
            sx,
            0 if parent.singular or child.singular else ux * matrix.d - uy * matrix.c,
        ),
        rotation=degrees(atan2(matrix.b, matrix.a)),
        skew=Vec2((ux * matrix.c + uy * matrix.d) / sx, 0),
        opacity=child.opacity * parent.opacity,
    )


class SceneEvaluator:
    """Immutable object snapshot; no previous-frame state or cross-call cache."""

    def __init__(self, scene: Scene) -> None:
        try:
            self._branches = scene_branches(scene)
        except DuplicateId as error:
            raise SceneReferenceError("duplicate object identity or group cycle", object_id=error.args[0]) from None
        self._planned_indices: list[int] = [i for i, b in enumerate(self._branches) if b.planned_row is not None]
        if self._planned_indices:
            self._resolve_planned_collisions()
        self._ends: list[int] = []
        self._rebuild_index()
        self._resolved: dict[str, tuple[SceneObject, str | None]] = {}
        owners = [node for b in self._branches for node in b.references]
        self._declared = {node.id: frozenset(node.reference.dependencies) for node in owners if node.reference is not None}
        self._writable = {node.id: frozenset(node.reference.channels) for node in owners if node.reference is not None}
        self._breaks: dict[str, tuple[float, ...]] = {}
        self._dependent: set[str] = set()
        self._reference_breaks: dict[str, tuple[float, ...]] = {}
        if owners:
            if self._planned_indices:
                needed: set[int] = set()
                for owner in owners:
                    for name in self._declared[owner.id]:
                        if self._directory.find(name) < 0:
                            for idx in self._planned_indices:
                                planned = self._branches[idx].planned_row
                                if planned is not None and planned.might_contain(name):
                                    needed.add(idx)
                if needed:
                    self._materialize_planned(needed)
            handles = tuple(b.native for b in self._branches)
            count = self._ends[-1] if self._ends else 0
            edges = array("I")
            for owner in owners:
                refs = self._declared[owner.id]
                edges.extend((self._directory.find(owner.id), len(refs)))
                for name in refs:
                    index = self._directory.find(name)
                    if index < 0:
                        raise SceneReferenceError(f"missing visual dependency {name!r}", object_id=owner.id, origin=owner.origin)
                    edges.append(index)
            order, dependent, cycles = _core.scene_dependencies(handles, edges, count)
            if cycles:
                affected = [self._entry(i)[0] for i in order[:cycles]]
                raise SceneReferenceError("dependency cycle: " + ", ".join(node.id for node in affected),
                                          object_id=affected[0].id, origin=affected[0].origin)
            self._dependent = {self._entry(i)[0].id for i, active in enumerate(dependent) if active}
            self._reference_breaks = {node.id: node.reference.breakpoints for node in owners if node.reference is not None}

    def _resolve_planned_collisions(self) -> None:
        if any(b.paint is not None for b in self._branches):
            self._materialize_planned(self._planned_indices, rebuild=False)
            return
        planned_by_id = {
            b.planned_row.root_id: i
            for i in self._planned_indices
            if (b := self._branches[i]).planned_row is not None
        }
        colliding: set[int] = set()
        for branch in self._branches:
            if branch.planned_row is not None:
                continue
            for node, _ in branch.entries:
                nid = node.id
                for marker in ("/unit:", "/text:", "/ruby:"):
                    pos = nid.find(marker)
                    if pos > 0 and (idx := planned_by_id.get(nid[:pos])) is not None:
                        colliding.add(idx)
        if colliding:
            self._materialize_planned(colliding, rebuild=False)

    def _rebuild_index(self) -> None:
        ends: list[int] = []
        count = 0
        for branch in self._branches:
            count += len(branch.native.windows) // 2
            ends.append(count)
        self._ends = ends
        handles = tuple(b.native for b in self._branches)
        try:
            self._directory = _core.SceneDirectory(handles)
        except _core.DuplicateSceneSlot as error:
            node, _ = self._entry(error.args[0])
            raise SceneReferenceError("duplicate object identity or group cycle", object_id=node.id) from None

    def _materialize_planned(self, indices: set[int] | list[int], *, rebuild: bool = True) -> None:
        changed = False
        for idx in indices:
            branch = self._branches[idx]
            if branch.planned_row is not None:
                self._branches[idx] = branch.materialized()
                changed = True
        if changed:
            self._planned_indices = [i for i, b in enumerate(self._branches) if b.planned_row is not None]
            if rebuild:
                self._rebuild_index()

    def _materialize_all_planned(self) -> None:
        if self._planned_indices:
            self._materialize_planned(list(self._planned_indices))

    def _materialize_for_name(self, name: str) -> bool:
        if not self._planned_indices:
            return False
        needed = [
            idx for idx in self._planned_indices
            if (planned := self._branches[idx].planned_row) is not None and planned.might_contain(name)
        ]
        if not needed:
            return False
        self._materialize_planned(needed)
        return True

    def _entry(self, index: int) -> Entry:
        branch = bisect_right(self._ends, index)
        start = self._ends[branch - 1] if branch else 0
        return self._branches[branch].entry(index - start)

    def _visual(self, name: str) -> tuple[SceneObject, str | None]:
        resolved = self._resolved.get(name)
        if resolved is None:
            index = self._directory.find(name)
            if index < 0 and self._materialize_for_name(name):
                index = self._directory.find(name)
            if index < 0:
                raise KeyError(name)
            node, parents = self._entry(index)
            assert not isinstance(node, AssDialogue)
            self._resolved[name] = resolved = (node, parents[-1].id if parents else None)
        return resolved

    def _world_order(self, name: str) -> dict[str, int]:
        order: dict[str, int] = {}
        pending = [(name, False)]
        while pending:
            owner, visited = pending.pop()
            if owner in order:
                continue
            if visited:
                order[owner] = len(order)
                continue
            pending.append((owner, True))
            node, parent = self._visual(owner)
            if isinstance(ref := node.reference, FollowObject):
                pending.append((ref.target, False))
            if parent is not None:
                pending.append((parent, False))
        return order

    def referenced(self, name: str) -> bool:
        """Whether a node has effective animation dependencies requiring world-state evaluation."""
        if self._directory.find(name) < 0 and (
            not self._materialize_for_name(name) or self._directory.find(name) < 0
        ):
            raise KeyError(name)
        return name in self._dependent

    def breakpoints(self, name: str, *, window: tuple[float, float] | None = None) -> tuple[float, ...]:
        """Return sorted, unique declared world-clock boundaries in absolute seconds.

        An optional inclusive window limits the result after applying parent and
        follow dependencies, including signed delays. Custom references supply
        their own declared boundaries.
        """
        if window is None and name in self._breaks:
            return self._breaks[name]
        if window is not None:
            finite(*window)
        graph: list[dict[str, object]] = []
        order = self._world_order(name)
        for owner in order:
            node, parent = self._visual(owner)
            points = [node.lifetime.start, node.lifetime.end, *self._reference_breaks.get(owner, ())]
            for clip in node.animations:
                points.extend((node.time_origin + clip.start, node.time_origin + clip.end))
                points.extend(node.time_origin + (clip.start + t) for t in clip.breakpoints)
            ref = node.reference
            graph.append({"breakpoints": points, "parent": order[parent] if parent is not None else None,
                          "follow": {"target": order[ref.target], "delay": ref.delay} if isinstance(ref, FollowObject) else None})
        result = _core.world_breakpoints(graph, window)
        if window is None:
            self._breaks[name] = result
        return result

    def at(self, name: str, time: float) -> VisualState:
        """Evaluate a node world state at absolute seconds independently of previous queries."""
        return self._at(name, time, {})

    def _at(
        self, name: str, time: float, cache: dict[tuple[str, float], VisualState]
    ) -> VisualState:
        finite(time)
        try:
            node, parent = self._visual(name)
        except KeyError:
            raise SceneReferenceError("unknown visual object", object_id=name) from None
        t = max(node.lifetime.start, min(node.lifetime.end, time))
        key = (name, t)
        if key in cache:
            return cache[key]
        try:
            state = node.at(t)
            if parent is not None:
                state = compose_states(self._at(parent, t, cache), state)
            reference = node.reference
            if reference is not None:

                def lookup(target: str, at: float) -> VisualState:
                    if target not in self._declared[name]:
                        raise ValueError(f"undeclared dependency {target!r}")
                    return self._at(target, at, cache)

                value = reference.sample(state, t, lookup)
                if not isinstance(value, VisualState):
                    raise TypeError("reference must return VisualState")
                if any(
                    getattr(value, c) != getattr(state, c)
                    for c in CHANNELS - self._writable[name]
                ):
                    raise ValueError("reference wrote an undeclared channel")
                state = value
        except SceneReferenceError:
            raise
        except Exception as error:
            raise SceneReferenceError(
                f"sample at {t:.6f}s: {error}",
                object_id=name,
                origin=node.origin,
            ) from error
        cache[key] = state
        return state
