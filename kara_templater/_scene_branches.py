"""Keep immutable object groups and their native local hierarchy across scene edits."""

from array import array
from collections.abc import Sequence
from struct import Struct
from typing import TYPE_CHECKING, NamedTuple, Self

from . import _core
from .fronts import _FrontIcon
from .geometry import Vec2
from .lyric_line import LyricLine
from .paint_fields import Extrusion
from .scene import (
    AssDialogue,
    Lifetime,
    ObjectGroup,
    PathObject,
    Scene,
    SceneObject,
    TextObject,
)
from .text_geometry import _VectorGuideText

if TYPE_CHECKING:
    from .lyrics._planned_rows import _PlannedRow

_SLOT = Struct("<iIqdd")
_FROZEN = {AssDialogue, ObjectGroup, TextObject, PathObject, LyricLine, _FrontIcon, _VectorGuideText}
type Entry = tuple[SceneObject | AssDialogue, tuple[ObjectGroup, ...]]


class RowPaint(NamedTuple):
    end: float
    materials: bool
    bands: dict[int, str]


class DuplicateId(ValueError):
    pass


class Branch:
    def __init__(self, roots: Sequence[SceneObject | AssDialogue]) -> None:
        pending: list[tuple[SceneObject | AssDialogue, tuple[ObjectGroup, ...], int]] = [
            (root, (), -1) for root in reversed(roots)
        ]
        self.root: LyricLine | None = None
        self.paint: RowPaint | None = None
        self.planned_row: _PlannedRow | None = None
        entries: list[Entry] = []
        self._entries: list[Entry] | None = entries
        names: dict[str, None] = {}
        self.references: list[SceneObject] = []
        self.reusable = True
        self.wide_layers = False
        records = bytearray()
        while pending:
            node, parents, parent = pending.pop()
            name = node.id
            if name in names:
                raise DuplicateId(name)
            names[name] = None
            index = len(entries)
            entries.append((node, parents))
            if type(node) not in _FROZEN:
                self.reusable = False
            if isinstance(node, AssDialogue):
                records.extend(_SLOT.pack(-1, 0, 0, 0, 0))
                continue
            if node.reference is not None:
                self.references.append(node)
            if type(node.lifetime) is not Lifetime:
                self.reusable = False
            if isinstance(node, ObjectGroup):
                kind = 1
                ancestors = (*parents, node)
                if type(node.children) is not tuple:
                    self.reusable = False
                pending.extend((child, ancestors, index) for child in reversed(node.children))
            else:
                extrusion = node.extrusion
                kind = 3 if extrusion is not None and extrusion.offset != Vec2() else 2
                if extrusion is not None and (type(extrusion) is not Extrusion or type(extrusion.offset) is not Vec2):
                    self.reusable = False
            layer = node.layer
            if not -(1 << 63) <= layer < 1 << 63:
                self.wide_layers = True
                layer = 0
            records.extend(_SLOT.pack(parent, kind, layer, node.lifetime.start, node.lifetime.end))
        self.native = _core.SceneBranch(bytes(records), b"\xff".join(s.encode("utf-8", "surrogatepass") for s in names))

    @classmethod
    def retained(cls, root: LyricLine, native: _core.SceneBranch, paint: RowPaint | None) -> Self:
        # Workers supply this hierarchy only for immutable, reference-free rows
        # with representable layers. The root stays editable like any LyricLine.
        branch = cls.__new__(cls)
        branch.root = root
        branch.paint = paint
        branch.planned_row = None
        branch._entries = None
        branch.references = []
        branch.reusable = True
        branch.wide_layers = False
        branch.native = native
        return branch

    @classmethod
    def planned(cls, root: LyricLine, planned: _PlannedRow) -> Self:
        branch = cls.__new__(cls)
        branch.root = root
        branch.paint = None
        branch.planned_row = planned
        branch._entries = None
        branch.references = []
        branch.reusable = True
        wide = not (-(1 << 63) <= root.layer < 1 << 63)
        branch.wide_layers = wide
        layer = 0 if wide else root.layer
        branch.native = _core.SceneBranch(
            _SLOT.pack(-1, 1, layer, root.lifetime.start, root.lifetime.end),
            root.id.encode("utf-8", "surrogatepass"),
        )
        return branch

    def materialized(self) -> "Branch":
        if self.planned_row is None:
            return self
        assert self.root is not None
        self.planned_row.materialize(self.root)
        return Branch((self.root,))

    @property
    def entries(self) -> list[Entry]:
        if self._entries is None:
            assert self.root is not None
            pending: list[Entry] = [(self.root, ())]
            entries = []
            while pending:
                entry = pending.pop()
                entries.append(entry)
                node, parents = entry
                if isinstance(node, ObjectGroup):
                    ancestors = (*parents, node)
                    pending.extend((child, ancestors) for child in reversed(node.children))
            self._entries = entries
        return self._entries

    def entry(self, index: int) -> Entry:
        if index == 0 and self.root is not None:
            return self.root, ()
        return self.entries[index]


class _BranchCache(dict[int, Branch]):
    def __reduce__(self) -> tuple[type[Self], tuple[()]]:
        # Native handles belong to this process. A restored scene indexes its own objects.
        return type(self), ()


def scene_branches(scene: Scene) -> list[Branch]:
    saved = vars(scene).get("_branch_cache")
    previous = saved if isinstance(saved, _BranchCache) else _BranchCache()
    current = _BranchCache()
    branches: list[Branch] = []
    loose: list[SceneObject | AssDialogue] = []
    for root in scene.objects:
        if not isinstance(root, ObjectGroup):
            loose.append(root)
            continue
        if loose:
            branches.append(Branch(loose))
            loose.clear()
        key = id(root)
        branch = previous.get(key)
        if branch is not None and branch.planned_row is not None and "_planned_row" not in vars(root):
            branch = None
        if branch is None:
            if type(root) is LyricLine and (planned := vars(root).get("_planned_row")) is not None:
                branch = Branch.planned(root, planned)
            elif type(root) is LyricLine and (pending := vars(root).get("_pending_children")) is not None:
                branch = Branch.retained(root, pending.native, pending.paint)
            else:
                branch = Branch((root,))
        if branch.reusable:
            current[key] = branch
        branches.append(branch)
    if loose:
        branches.append(Branch(loose))
    vars(scene)["_branch_cache"] = current
    return branches


def paint_order(branches: list[Branch], *, local: bool = False) -> array[int]:
    ranks = array("q")
    if any(b.wide_layers for b in branches):
        # Host integers can exceed i64. Rank the exact inherited values together
        # so wide layers in different branches still interleave correctly.
        levels = [
            node.layer + sum(parent.layer for parent in parents)
            for branch in branches
            for i, (node, parents) in enumerate(branch.entries)
            if isinstance(node, (TextObject, PathObject))
            and branch.native.windows[2 * i] < branch.native.windows[2 * i + 1]
        ]
        dense = {z: i for i, z in enumerate(sorted(set(levels)))}
        ranks.extend(dense[z] for z in levels)
    return _core.scene_paint_order(tuple(b.native for b in branches), ranks, local=local)
