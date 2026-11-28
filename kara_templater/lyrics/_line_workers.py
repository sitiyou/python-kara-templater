"""Materialize independent, already-planned catalog rows in source order."""

import gc
import multiprocessing
import pickle
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from io import BytesIO

from ..lyric_line import LyricLine, _LyricBinding

_finish: Callable[[int], LyricLine] | None = None
_references: tuple[tuple[object, ...], ...] = ()


def _initialize(finish: Callable[[int], LyricLine], references: tuple[tuple[object, ...], ...]) -> None:
    global _finish, _references
    _finish, _references = finish, references
    gc.freeze()


def row_references(row: LyricLine, bindings: tuple[_LyricBinding, ...]) -> tuple[object, ...]:
    # Measured lyric sources and authored timings belong to the input plan.
    # Preserve their identity across the process boundary, including references
    # from newly constructed highlight targets and measured glyphs.
    layout = row.layout
    return (layout.lyrics, layout, layout.body.source, *(r.layout.source for r in layout.ruby),
            *row.targets, *(t for target in row.targets for t in target.timing),
            *(binding.animation for binding in bindings))


def _materialize(index: int) -> bytes | None:
    assert _finish is not None
    try:
        value = _finish(index)
        shared = {id(obj): i for i, obj in enumerate(_references[index])}
        output = BytesIO()
        writer = pickle.Pickler(output, protocol=5)
        writer.persistent_id = lambda obj: shared.get(id(obj))
        writer.dump(value)
        return output.getvalue()
    except Exception:
        # Local template classes may have no transferable representation.
        # Materializing in the caller retains the original result or diagnostic.
        return None


def finish_rows(finish: Callable[[int], LyricLine], references: tuple[tuple[object, ...], ...],
                eligible: tuple[int, ...], workers: int) -> Iterator[LyricLine]:
    try:
        pool = ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork"),
                                   initializer=_initialize, initargs=(finish, references))
    except OSError:
        yield from map(finish, range(len(references)))
        return
    with pool:
        try:
            submitted = {index: pool.submit(_materialize, index) for index in eligible}
        except (OSError, BrokenProcessPool):
            submitted = {}
        for index in range(len(references)):
            future = submitted.pop(index, None)
            if future is not None:
                try:
                    payload = future.result()
                except (OSError, BrokenProcessPool):
                    payload = None
                if payload is not None:
                    reader = pickle.Unpickler(BytesIO(payload))
                    reader.persistent_load = references[index].__getitem__
                    try:
                        value = reader.load()
                    except (ImportError, AttributeError, TypeError, pickle.UnpicklingError):
                        pass
                    else:
                        assert isinstance(value, LyricLine)
                        yield value
                        continue
            yield finish(index)
