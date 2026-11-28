"""Lower independent draw groups, then link their records into one ordinary shader.

Only the compiler is partitioned. The emitted scene has a single draw order,
clock, atlas, instruction table and GPU pass on every platform.
"""

from __future__ import annotations

from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import islice
from math import ceil

from ..._workers import compiler_workers
from ...scene import TextObject
from .bands import band_key
from .clock import HookClock
from .draws import HookDrawResolver, _text_key
from .export import (
    _TILE,
    _Atlas,
    _HookRecordTable,
    _lower_draws,
    _SpanGroups,
)
from .materials import MaterialPrograms
from .wipes import match_wipe


class _Address(int):
    def __radd__(self, tag: int) -> int:
        return _Address(tag + int(self))

    def __rsub__(self, tag: int) -> int:
        return _NegativeAddress(tag - int(self))


class _NegativeAddress(int):
    pass


class _AtlasX(int):
    pass


class _PaintCase(int):
    pass


class _MotionCase(int):
    pass


class _LocalAtlas(_Atlas):
    def add(self, width: int, height: int, pixels: bytes) -> tuple[int, int]:
        # Workers emit symbolic mask coordinates. Only the linker packs pixels.
        key = width, height, pixels
        point = self.locations.get(key)
        if point is None:
            point = self.locations[key] = _AtlasX(len(self.locations)), 0
        return point


class _Cases(dict[str, int]):
    def __init__(self, kind: type[int]) -> None:
        super().__init__()
        self.kind = kind

    def setdefault(self, key: str, default: int = 0, /) -> int:
        return super().setdefault(key, self.kind(default))


_RELOCATIONS = (_Address, _NegativeAddress, _AtlasX, _PaintCase, _MotionCase)


class _LocalTable(_HookRecordTable):
    """Keep relocation sites distinct from numerically identical scalar constants."""

    def __init__(self, clock: HookClock) -> None:
        super().__init__(clock)
        self.paints = _Cases(_PaintCase)
        self.programs = _Cases(_MotionCase)
        self.sites: dict[type[int], list[int]] = defaultdict(list)
        self.pools: dict[tuple[tuple[int, type], ...], dict[bytes, int]] = defaultdict(dict)

    def add(self, *record: float, material_invocation: bool = False) -> int:
        sites = tuple((i, type(v)) for i, v in enumerate(record) if isinstance(v, _RELOCATIONS))
        pool = self.material_invocations if material_invocation else self.pools[sites]
        packed = array("f", record).tobytes()
        found = pool.get(packed)
        if found is not None:
            return found
        address = _Address(len(self.values))
        self.values.frombytes(packed)
        pool[packed] = address
        for index, kind in sites:
            self.sites[kind].append(int(address) + index)
        return address


_FLAGS = ("has_feather", "has_gradient", "has_fixed_stroke", "has_group_clip", "animated_colors",
          "has_motion", "has_composed", "has_bands", "has_batches")


@dataclass
class _Group:
    values: array[float]
    sites: dict[type[int], list[int]]
    masks: dict[tuple[int, int, bytes], tuple[int, int]]
    paints: tuple[str, ...]
    motions: tuple[str, ...]
    functions: tuple[str, ...]
    materials: MaterialPrograms
    material_sites: list[int]
    flags: tuple[str, ...]
    spans: bytes


_worker: tuple[HookDrawResolver, HookClock, float | None] | None = None


def _initialize(frames: HookDrawResolver, clock: HookClock, callback_fps: float | None) -> None:
    import gc

    # These immutable scene objects live for the duration of the forked job.
    # Scanning them in each worker dirties otherwise shared memory pages.
    gc.freeze()
    global _worker
    _worker = frames, clock, callback_fps


def _lower(intervals: list[tuple[int, int]]) -> _Group:
    assert _worker is not None
    frames, clock, callback_fps = _worker
    atlas, table = _LocalAtlas(), _LocalTable(clock)
    table.has_materials = frames.has_materials
    width, height = frames.resolution
    spans = _lower_draws(frames, atlas, table, ceil(width / _TILE), ceil(height / _TILE),
                         None, callback_fps, intervals)
    table.materials.discard_draw_cache()
    return _Group(table.values, table.sites, atlas.locations, tuple(table.paints), tuple(table.programs),
                  tuple(table.functions), table.materials, list(table.material_invocations.values()),
                  tuple(flag for flag in _FLAGS if getattr(table, flag)), spans)


def _try_lower(intervals: list[tuple[int, int]]) -> _Group | None:
    try:
        return _lower(intervals)
    except Exception:
        # Template exceptions may contain unpicklable callbacks. The normal
        # in-process lowering path reproduces the original diagnostic.
        return None


def _ranges(frames: HookDrawResolver, partitions: int) -> list[list[tuple[int, int]]]:
    # Keep masks of a glyph in one job so its outline and coverage caches
    # serve every occurrence. Absolute draw orders survive the global link.
    shapes: dict[object, list[tuple[int, int]]] = defaultdict(list)
    leaves = frames.leaves
    # Hot shapes still need several workers. Keep recurring placements in one
    # shard so the worker can reuse transforms and complete draw records.
    limit = max(1, 2 * ceil(len(leaves) / partitions))
    shape_keys = [_text_key(leaf.node) if isinstance(leaf.node, TextObject) else id(leaf.node.path)
                  for leaf in leaves]
    counts = Counter(shape_keys)
    bucket_sizes: dict[tuple[object, int], int] = defaultdict(int)
    first = 0
    previous_shape = group_shape = None
    for index, leaf in enumerate(leaves):
        node = leaf.node
        shape = shape_keys[index]
        shards = ceil(counts[shape] / limit)
        group: object = shape
        if shards > 1:
            bucket = shape, hash(node.state.position) % shards
            # Even one placement can have thousands of independent animations.
            group = bucket, bucket_sizes[bucket] // (2 * limit)
            bucket_sizes[bucket] += 1
        if index and group != previous_shape:
            previous = leaves[index - 1]
            band = band_key(previous)
            if (not band or band != band_key(leaf)) and match_wipe(previous, leaf) is None:
                shapes[group_shape].append((first, index))
                first = index
        if first == index:
            group_shape = group
        previous_shape = group
    if first < len(leaves):
        shapes[group_shape].append((first, len(leaves)))

    jobs: list[list[tuple[int, int]]] = [[] for _ in range(partitions)]
    costs = [0] * partitions
    groups = [(sum(b - a for a, b in runs), runs) for runs in shapes.values()]
    for cost, runs in sorted(groups, key=lambda group: -group[0]):
        worker = costs.index(min(costs))
        jobs[worker].extend(runs)
        costs[worker] += cost
    return [sorted(job) for job in jobs if job]


def lower_song(
    frames: HookDrawResolver, clock: HookClock, sample: float | None, callback_fps: float | None,
) -> tuple[_Atlas, _HookRecordTable, _SpanGroups, list[int]] | None:
    if sample is not None or len(frames.leaves) < 1000:
        return None
    active = sum(leaf.start < clock.end and leaf.end > clock.start for leaf in frames.leaves)
    workers = compiler_workers(active // 300) if active >= 1000 else 1
    if workers < 2:
        return None
    if workers <= 3 and active < 2400:
        # Cheap repeated masks rarely amortize a small process pool. Several
        # new glyphs or animated poses change that balance.
        shapes: set[object] = set()
        visible = (leaf for leaf in frames.leaves if leaf.start < clock.end and leaf.end > clock.start)
        for leaf in islice(visible, 0, None, max(1, active // 32)):
            node = leaf.node
            if workers > 2 and (node.animations or any(p.animations for p in leaf.parents)):
                break
            shapes.add(_text_key(node) if isinstance(node, TextObject) else id(node.path))
            if len(shapes) >= 4:
                break
        else:
            return None
    return _lower_partitioned(frames, clock, callback_fps, workers)


def _lower_partitioned(
    frames: HookDrawResolver, clock: HookClock, callback_fps: float | None, workers: int,
) -> tuple[_Atlas, _HookRecordTable, _SpanGroups, list[int]] | None:
    import multiprocessing as mp

    atlas, table = _Atlas(), _HookRecordTable(clock)
    table.has_materials = frames.has_materials
    width, height = frames.resolution
    table.values.extend((1, clock.start, clock.end, width, height, ceil(width / _TILE), 0))
    groups: _SpanGroups = []
    invocations: list[int] = []
    # Complex layers cluster by draw order. Several jobs per CPU balance the
    # work, while keeping recurring masks together can leave some jobs empty.
    partitions = min(workers * 3, max(workers, len(frames.leaves) // 150))
    jobs = _ranges(frames, partitions)
    workers = min(workers, len(jobs))
    if workers < 2:
        return None
    try:
        pool = mp.get_context("fork").Pool(workers, initializer=_initialize, initargs=(frames, clock, callback_fps))
    except OSError:
        return None
    with pool:
        for group in pool.imap(_try_lower, jobs):
            if group is None:
                return None
            data, sites = group.values, group.sites
            base = len(table.values)
            if base + len(data) >= 2**24 - 16:
                return None  # Use the compact serial table and its large-address alignment.
            for offset in sites.get(_Address, ()):
                data[offset] += base
            for offset in sites.get(_NegativeAddress, ()):
                data[offset] -= base
            try:
                masks = {xy: atlas.add(*image) for image, xy in group.masks.items()}
            except ValueError:
                return None  # Retry in the original atlas packing order.
            for idx in sites.get(_AtlasX, ()):
                data[idx], data[idx+1] = masks[int(data[idx]), int(data[idx + 1])]
            for registry, names, kind in ((table.programs, group.motions, _MotionCase),
                                          (table.paints, group.paints, _PaintCase)):
                mapping = [registry.setdefault(name, len(registry)) for name in names]
                for idx in sites.get(kind, ()):
                    data[idx] = mapping[int(data[idx])]
            material_ids = table.materials.merge(group.materials)
            for idx in group.material_sites:
                data[idx] = material_ids[int(data[idx])]
                invocations.append(base + idx)
            table.functions.update(dict.fromkeys(group.functions))
            for flag in group.flags:
                setattr(table, flag, True)
            table.values.extend(data)
            groups.append((base, group.spans))
    return atlas, table, groups, invocations
