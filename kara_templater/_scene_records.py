"""Rebuild the declared fields of editable built-in scene records."""

from collections.abc import Callable
from dataclasses import fields, is_dataclass, replace
from typing import Any

from ._text_native import copy_scene_fields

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
