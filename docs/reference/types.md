# Colors, Expressions & Curves

## `Color`

sRGB color with alpha in 0..255.

```python
Color(
    r: int,
    g: int,
    b: int,
    a: int = 255,
)
```

### Methods

- `Color.hex(value: 'str') -> 'Self'` — Parse `#RGB`, `#RRGGBB`, or `#RRGGBBAA` (with or without leading `#`).
- `Color.rgb(r: 'int', g: 'int', b: 'int', a: 'int' = 255) -> 'Self'` — Construct a color from 0..255 RGB(A) channels.
- `Color.to_hex(self) -> 'str'` — Format as `#rrggbb` (or `#rrggbbaa` when translucent).
- `Color.to_rgb_f32(self) -> 'list[float]'` — Return normalized [r, g, b] channels in 0..1.
- `Color.to_u32(self) -> 'int'` — Pack as 0xRRGGBBTT where TT is ASS transparency (0 = opaque, 255 = transparent).
- `Color.with_alpha(self, alpha: 'int') -> 'Color'` — Return a copy with a new 0..255 alpha value.

## `LengthExpr`

Portable length expression in script pixels or em units.

```python
LengthExpr(
    value: float,
    unit: Literal['px', 'em'] = 'px',
)
```

### Methods

- `LengthExpr.to_portable(self) -> 'float | dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `TimeExpr`

Portable duration expression in seconds or multiples of the current note duration.

```python
TimeExpr(
    value: float,
    unit: Literal['s', 'beats'] = 's',
)
```

### Methods

- `TimeExpr.to_portable(self) -> 'float | dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `EasingName`

```python
EasingName = Literal['linear', 'smooth', 'smoother', 'ease_in', 'ease_out', 'ease_in_out', 'jump']
```

## `Curve`

```python
Curve = Literal['linear', 'smooth', 'smoother', 'ease_in', 'ease_out', 'ease_in_out', 'jump'] | Sequence[tuple[float, float]]
```

## `px`

Express a length in script pixels.

```python
def px(value: 'float') -> 'LengthExpr'
```

## `em`

Express a length relative to the active font size.

```python
def em(value: 'float') -> 'LengthExpr'
```

## `seconds`

Express a duration in seconds.

```python
def seconds(value: 'float') -> 'TimeExpr'
```

## `beats`

Multiply the current note duration by the given value.

```python
def beats(value: 'float') -> 'TimeExpr'
```
