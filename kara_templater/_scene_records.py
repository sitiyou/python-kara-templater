"""Rebuild the declared fields of editable built-in scene records."""

from collections.abc import Callable
from dataclasses import fields, is_dataclass, replace
from typing import Any, cast

_field_sets: dict[tuple[str, ...], frozenset[str]] = {}


def copy_scene_fields(source: object, names: tuple[str, ...], changes: dict[str, object], /) -> dict[str, object]:
    name_set = _field_sets.get(names)
    if name_set is None:
        name_set = frozenset(names)
        _field_sets[names] = name_set
    if changes and not (changes.keys() <= name_set):
        extra = next(k for k in changes if k not in name_set)
        raise TypeError(f"unexpected scene field: {extra}")
    src = cast(dict[str, object], source.__dict__)
    if src.keys() == name_set:
        out = src.copy()
        if changes:
            out.update(changes)
        return out
    return {
        name: changes[name] if name in changes else (src[name] if name in src else getattr(source, name))
        for name in names
    }

# Only records with generated, field-only initialization opt in. Subclasses
# and custom constructors retain the standard dataclass replacement protocol.
_schemas: dict[type, tuple[tuple[str, ...], Callable[[Any], None] | None]] = {}


def scene_record[T](cls: type[T]) -> type[T]:
    if not is_dataclass(cls) or any(not f.init for f in fields(cls)):
        raise TypeError("scene record requires generated field initialization")
    _schemas[cls] = tuple(f.name for f in fields(cls)), getattr(cls, "__post_init__", None)
    return cls


def edit_record[T](source: T, /, **changes: object) -> T:
    cls = type(source)
    schema = _schemas.get(cls)
    if schema is None:
        return replace(source, **changes)  # ty: ignore[invalid-argument-type]
    names, validate = schema
    result = object.__new__(cls)
    object.__setattr__(result, "__dict__", copy_scene_fields(source, names, changes))
    if validate is not None:
        validate(result)
    return result


def _copy_fields[T](source: T, /, **changes: object) -> T:
    cls = type(source)
    names = _schemas[cls][0]
    result = object.__new__(cls)
    object.__setattr__(result, "__dict__", copy_scene_fields(source, names, changes))
    return result
