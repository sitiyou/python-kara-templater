# Desktop & Portable Fonts

## `FontSource`

Explicit OpenType font bytes (plus optional TTC collection index).

```python
FontSource(
    data: bytes,
    index: int = 0,
)
```

### Methods

- `FontSource.load(path: 'str | Path', *, index: 'int' = 0) -> 'FontSource'` — Read an OpenType font file from disk.

## `FontSpec`

Desktop font family selector resolved by the built-in Rust fontdb registry.

```python
FontSpec(
    family: str,
    bold: bool | None = None,
    italic: bool | None = None,
)
```

### Methods

- `FontSpec.to_portable(self) -> 'str | dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `load_font`

Register a custom TTF/OTF/TTC/WOFF1 font in the desktop font registry.

Registered fonts take priority over system fonts whenever a Track or TextDraw
resolves a font by family name. Returns the registered family name.

```python
def load_font(source: 'str | Path | bytes') -> 'str'
```

## `resolve_font`

Inspect the selected desktop face. `match` identifies a family, alias, generic or fallback.

```python
def resolve_font(family: 'str', *, bold: 'bool' = False, italic: 'bool' = False, codepoint: 'int' = 0) -> 'dict[str, object]'
```
