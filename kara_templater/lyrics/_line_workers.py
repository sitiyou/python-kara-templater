"""Materialize independent, already-planned catalog rows in source order."""

import gc
import multiprocessing
import pickle
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from functools import lru_cache, partial
from io import BytesIO
from struct import pack
from threading import Lock
from types import BuiltinFunctionType, FunctionType, NotImplementedType
from weakref import WeakValueDictionary

from .. import _core
from .._scene_branches import Branch, DuplicateId, RowPaint
from ..lyric_line import LyricLine, _LyricBinding
from ..scene import SceneObject

# Only rows returned by the independent built-in paint job are eligible for
# parallel Hook lowering. Replacing a row gives it a new identity.
independent_rows: WeakValueDictionary[int, LyricLine] = WeakValueDictionary()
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
    refs = (layout.lyrics, layout, layout.body.source, *(r.layout.source for r in layout.ruby),
            *row.targets, *(t for target in row.targets for t in target.timing),
            *(binding.animation for binding in bindings))
    return tuple({id(ref): ref for ref in refs}.values())


@lru_cache(maxsize=128)
def _memo_prefix(count: int) -> bytes:
    # Seed the receiving Unpickler in the same dense order as the writer.
    # BINPERSID retrieves the original parent object, MEMOIZE retains it and
    # POP clears the stack. The following row pickle can use ordinary BINGETs.
    return (pickle.PROTO + b"\x05" + b"".join(
        pickle.BININT + pack("<i", i) + pickle.BINPERSID + pickle.MEMOIZE + pickle.POP
        for i in range(count)
    ) + pickle.NONE + pickle.STOP)


class _RowPickler(pickle.Pickler):
    # Host reducers and their __setstate__ hooks belong in the original eager
    # receive transaction, where failures can replay the entire row locally.
    eager = False
    root: LyricLine | None = None
    root_referenced = False

    # The pickle protocol accepts NotImplemented to delegate to the normal reducer.
    def reducer_override(self, obj: object, /) -> NotImplementedType:  # ty: ignore[incompatible-method-override]
        if obj is self.root:
            self.root_referenced = True
        if not self.eager:
            cls = obj if isinstance(obj, (type, FunctionType, BuiltinFunctionType)) else type(obj)
            module = cls.__module__ or ""
            if not (module.startswith("kara_templater.") or module in ("builtins", "array", "functools", "copyreg")):
                self.eager = True
        return NotImplemented


def _materialize(index: int) -> tuple[bytes, bool, bool] | None:
    assert _finish is not None
    try:
        value = _finish(index)
        refs = _references[index]
        output = BytesIO()
        output.write(_memo_prefix(len(refs)))
        writer = _RowPickler(output, protocol=5)
        writer.memo = {id(obj): (i, obj) for i, obj in enumerate(refs)}
        try:
            branch = Branch((value,)) if type(value) is LyricLine and not any(v is value for v in refs) else None
        except DuplicateId:
            # Preserve the editable result. An evaluator will diagnose its IDs.
            branch = None
        if branch is not None and branch.reusable and not branch.references and not branch.wide_layers:
            from ..output.hook.leaf_table import row_paint

            # Keep one memo for aliases between root fields and descendants.
            # The saved header has no backlink to the receiving row, so an
            # unopened child stream is reclaimed when the user drops the row.
            writer.root = value
            state = vars(value).copy()
            state.pop("_target_catalog", None)  # Prepared against the receiver's native branch on first query.
            children = state.pop("children")
            semantics = state.pop("targets"), state.pop("fronts", None)
            writer.dump((state, branch.native, row_paint(branch)))
            writer.dump(semantics)
            writer.dump(children)
            if writer.root_referenced:
                # A host value points back to the worker's actual row. It is
                # already memoized; return that same object after eager decoding.
                writer.dump(value)
        else:
            writer.dump(value)
        return output.getvalue(), writer.eager, writer.root_referenced
    except Exception:
        # Local template classes may have no transferable representation.
        # Materializing in the caller retains the original result or diagnostic.
        return None


class _PendingChildren:
    def __init__(self, native: _core.SceneBranch, paint: RowPaint | None, reader: pickle.Unpickler,
                 restore: Callable[[], LyricLine]) -> None:
        self.native = native
        self.paint = paint
        self._reader = reader
        self._restore = restore
        self._lock = Lock()

    def _load_semantics(self, row: LyricLine) -> None:
        state = vars(row)
        if "targets" not in state:
            state["targets"], state["fronts"] = self._reader.load()

    def _replay(self, row: LyricLine) -> None:
        restored = self._restore()
        vars(row).update(targets=restored.targets, fronts=restored.fronts, children=restored.children)
        vars(row).pop("_pending_children", None)

    def read_semantics(self, row: LyricLine) -> None:
        with self._lock:
            try:
                self._load_semantics(row)
            except (ImportError, AttributeError, TypeError, pickle.UnpicklingError):
                self._replay(row)

    def read(self, row: LyricLine) -> tuple[SceneObject, ...]:
        with self._lock:
            if "children" not in vars(row):
                try:
                    self._load_semantics(row)
                    vars(row)["children"] = self._reader.load()
                    vars(row).pop("_pending_children")
                except (ImportError, AttributeError, TypeError, pickle.UnpicklingError):
                    self._replay(row)
            return row.children


def finish_rows(finish: Callable[[int], LyricLine], references: tuple[tuple[object, ...], ...],
                eligible: tuple[int, ...], workers: int, *,
                restorers: tuple[Callable[[], LyricLine], ...] = ()) -> Iterator[LyricLine]:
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
                    data, eager, root_referenced = payload
                    reader = pickle.Unpickler(BytesIO(data))
                    reader.persistent_load = references[index].__getitem__
                    try:
                        reader.load()  # shared reference memo
                        value = reader.load()
                        if isinstance(value, tuple):
                            state, native, paint = value
                            value = object.__new__(LyricLine)
                            vars(value).update(state)
                            if eager or root_referenced:
                                vars(value)["targets"], vars(value)["fronts"] = reader.load()
                                vars(value)["children"] = reader.load()
                                if root_referenced:
                                    value = reader.load()
                            else:
                                restore = restorers[index] if restorers else partial(finish, index)
                                vars(value)["_pending_children"] = _PendingChildren(native, paint, reader, restore)
                    except (ImportError, AttributeError, TypeError, pickle.UnpicklingError):
                        pass
                    else:
                        assert isinstance(value, LyricLine)
                        independent_rows[id(value)] = value
                        yield value
                        continue
            yield finish(index)
