# Vector Paths & Geometry

## `VectorPath`

Immutable collection of vector contours.

```python
VectorPath(
    contours: tuple[Contour, ...],
)
```

### Methods

- `VectorPath.circle(radius: 'float', *, center: 'Vec2' = Vec2(x=0.0, y=0.0)) -> 'VectorPath'` — Create a 4-cubic Bezier circle approximation.
- `VectorPath.from_text(text: 'str', font: 'FontSource | str', *, size: 'float') -> 'VectorPath'` — Shape text with one font face into filled contours centered on its layout box.
- `VectorPath.polygon(points: 'Sequence[tuple[float, float] | Vec2]', *, closed: 'bool' = True) -> 'VectorPath'` — Create a polygonal path from 2D vertices.
- `VectorPath.rectangle(width: 'float', height: 'float', *, centered: 'bool' = True) -> 'VectorPath'` — Create an axis-aligned rectangle contour.
- `VectorPath.star(points: 'int', outer_radius: 'float', inner_radius: 'float') -> 'VectorPath'` — Create a centered regular star polygon.
- `VectorPath.to_portable(self) -> 'list[dict[str, object]]'` — Serialize to the native Rust portable_scene wire format.
- `VectorPath.translate(self, dx: 'float', dy: 'float') -> 'VectorPath'` — Return a translated copy of this path.

## `Contour`

Single closed or open vector contour composed of lines and cubic Beziers.

```python
Contour(
    start: Vec2,
    segments: tuple[Segment, ...],
    closed: bool = True,
)
```

### Methods

- `Contour.to_portable(self) -> 'dict[str, object]'` — Serialize to the native Rust portable_scene wire format.

## `Vec2`

Two-dimensional vector or script-pixel point.

```python
Vec2(
    x: float = 0.0,
    y: float = 0.0,
)
```

### Methods

- `Vec2.to_list(self) -> 'list[float]'` — Return coordinates as a JSON-friendly list of floats.

## `Rect`

Axis-aligned rectangle in script pixels.

```python
Rect(
    x: float,
    y: float,
    width: float,
    height: float,
)
```

### Properties

- `Rect.bottom: float` — Bottom edge y coordinate in script pixels.
- `Rect.center: Vec2` — Center point in script pixels.
- `Rect.left: float` — Left edge x coordinate in script pixels.
- `Rect.right: float` — Right edge x coordinate in script pixels.
- `Rect.top: float` — Top edge y coordinate in script pixels.

### Methods

- `Rect.to_list(self) -> 'list[float]'` — Return coordinates as a JSON-friendly list of floats.
