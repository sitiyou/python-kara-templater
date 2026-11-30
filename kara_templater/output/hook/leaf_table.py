"""Resolve retained row faces in native painter order on first access."""

from array import array
from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import overload

from ..._core import fragment_schedule
from ..._scene_branches import Branch, RowPaint
from ..._scene_tree import SceneLeaf
from ...paint_fields import LinearGradient
from ...scene import (
    AssDialogue,
    PathObject,
    RectangleClip,
    TextObject,
    _ColorStripClip,
    _LyricPaintClip,
)
from ...scene_evaluation import SceneEvaluator
from ...text_geometry import _VectorGuideText


class _ExtrusionSide(SceneLeaf):
    """A second paint pass sharing the face's identity and animation clock."""


def side(leaf: SceneLeaf) -> SceneLeaf:
    node = leaf.node
    # A lyric timing partition belongs to the face; other masks also cut the side.
    node = replace(node, material=None, shader_paint=None, material_effects=(),
                   clip=None if isinstance(node.clip, _LyricPaintClip) else node.clip)
    return _ExtrusionSide(node, leaf.parents, leaf.start, leaf.end, leaf.evaluator)


def band_key(leaf: SceneLeaf) -> str:
    clip = leaf.node.clip
    return clip.band if isinstance(clip, _ColorStripClip) else ""


def geometry_issue(node: TextObject | PathObject, live: bool) -> str | None:
    if isinstance(node.material, LinearGradient) and any(
        ramp is not None and len(ramp.stops) > 16 for ramp in (node.material.fill, node.material.outline)
    ):
        return "gradients with more than 16 stops"
    if not live and isinstance(node, PathObject) and node.deform is not None:
        return "deformed paths"
    if node.clip is not None and (not isinstance(node.clip, RectangleClip) or node.clip.inverse):
        return "vector/inverse clips"
    return None


def row_paint(branch: Branch) -> RowPaint | None:
    """Check eager preparation constraints while the worker still owns the tree."""
    if any(isinstance(node, AssDialogue) for node, _ in branch.entries):
        return None
    bands: dict[int, str] = {}
    materials = False
    end = 0.
    for slot in branch.native.faces:
        node, parents = branch.entries[slot]
        if (not isinstance(node, (PathObject, TextObject)) or isinstance(node, _VectorGuideText)
                or geometry_issue(node, False) or any(p.clip is not None for p in parents)):
            return None
        materials |= bool(node.material_effects)
        end = max(end, branch.native.windows[2 * slot + 1])
        if isinstance(node.clip, _ColorStripClip):
            bands[slot] = node.clip.band
    return RowPaint(end, materials, bands)


type PaintBranch = Branch | tuple[SceneLeaf, ...]


class RowPasses(Sequence[SceneLeaf]):
    def __init__(self, blocks: list[PaintBranch], order: array[int], evaluator: SceneEvaluator) -> None:
        self._evaluator = evaluator
        self._blocks = blocks
        self._order = order
        self._cache: list[SceneLeaf | None] = [None] * (len(order) // 2)
        self._owners: list[int | None] = []
        for group in blocks:
            if isinstance(group, Branch):
                self._owners.append(id(group.root))
            else:
                self._owners.append(id(group[0].parents[0]) if group and group[0].parents else None)

    def __len__(self) -> int:
        return len(self._cache)

    def roots(self) -> Iterator[int | None]:
        return (self._owners[owner] for owner in self._order[1::2])

    def fragment_schedule(self, owners: dict[int, int], workers: int, minimum: int) -> tuple[list[array[int]], array[int]]:
        # Keep each block's face labels local. Rust gathers them directly in
        # painter order without materializing a single deferred glyph.
        identities = {"": 0}
        blocks = array("I")
        bands = array("I")
        for root, block in zip(self._owners, self._blocks, strict=True):
            first = len(bands)
            if isinstance(block, Branch):
                assert block.paint is not None
                labels = {slot: identities.setdefault(key, len(identities)) for slot, key in block.paint.bands.items()}
                bands.extend(labels.get(slot, 0) for slot in block.native.faces)
            else:
                bands.extend(identities.setdefault(band_key(leaf), len(identities)) for leaf in block)
            blocks.extend((owners.get(root, 0) if root is not None else 0, first, len(bands) - first))
        return fragment_schedule(self._order, workers, minimum, blocks=blocks, bands=bands)

    def same_root(self, a: int, b: int) -> bool:
        return self._owners[self._order[2 * a + 1]] == self._owners[self._order[2 * b + 1]]

    def band(self, index: int) -> str:
        face = self._order[2 * index] >> 1
        block = self._blocks[self._order[2 * index + 1]]
        if isinstance(block, Branch):
            assert block.paint is not None
            return block.paint.bands.get(block.native.faces[face], "")
        return band_key(block[face])

    @overload
    def __getitem__(self, index: int) -> SceneLeaf: ...
    @overload
    def __getitem__(self, index: slice) -> tuple[SceneLeaf, ...]: ...
    def __getitem__(self, index: int | slice) -> SceneLeaf | tuple[SceneLeaf, ...]:
        if isinstance(index, slice):
            return tuple(self[i] for i in range(*index.indices(len(self))))
        leaf = self._cache[index]
        if leaf is not None:
            return leaf
        record = self._order[2 * index]
        block = self._blocks[self._order[2 * index + 1]]
        if isinstance(block, Branch):
            slot = block.native.faces[record >> 1]
            node, parents = block.entry(slot)
            assert isinstance(node, (TextObject, PathObject))
            windows = block.native.windows
            leaf = SceneLeaf(node, parents, windows[2 * slot], windows[2 * slot + 1], self._evaluator)
        else:
            leaf = block[record >> 1]
        if record & 1:
            leaf = side(leaf)
        self._cache[index] = leaf
        return leaf

    def windows(self) -> Iterator[tuple[float, float]]:
        for i in range(0, len(self._order), 2):
            face = self._order[i] >> 1
            block = self._blocks[self._order[i + 1]]
            if isinstance(block, Branch):
                slot = block.native.faces[face]
                yield block.native.windows[2 * slot], block.native.windows[2 * slot + 1]
            else:
                leaf = block[face]
                yield leaf.start, leaf.end
