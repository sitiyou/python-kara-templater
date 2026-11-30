"""Compile WGSL paint functions and serialize their per-plane invocations."""

from array import array
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from functools import lru_cache
from hashlib import sha256
from struct import Struct

from ..._core import material_shader, relocate
from ...composition import Color
from ...geometry import Vec2, finite
from ...lyrics.materials import _GlowMix, _ScanlineTint, _SweepBlend, _WipeTint
from ...paint_fields import (
    MaterialClip,
    PaintControl,
    PaintInput,
    PaintValue,
    _PaintTrack,
)
from .clock import HookClock, shader_seconds
from .draws import DrawCommand

_CALL = Struct("<I4fI")
_ARG = Struct("<II")


@dataclass(frozen=True)
class _Program:
    namespace: str
    glsl: str


@lru_cache(maxsize=128)
def _compile(source: str, entry: str, types: tuple[str, ...]) -> _Program:
    namespace = "kara_effect_" + sha256(repr((source, entry, types)).encode()).hexdigest()[:24]
    return _Program(namespace, material_shader((source, namespace, entry, *types)))



@lru_cache(maxsize=256)
def _input_symbol(name: str) -> str:
    return "kara_input_" + sha256(name.encode()).hexdigest()[:24]


def _value(value: PaintValue) -> tuple[str, str, tuple[float, ...]]:
    if isinstance(value, Color):
        return "color", "vec3", (value.red / 255, value.green / 255, value.blue / 255)
    if isinstance(value, Vec2):
        if max(abs(value.x), abs(value.y)) > 3.4028234663852886e38:
            raise ValueError("material coordinates must fit in f32")
        return "vec2", "vec2", (value.x, value.y)
    if isinstance(value, (float, int)) and not isinstance(value, bool):
        finite(value)
        if abs(value) > 3.4028234663852886e38:
            raise ValueError("material scalar must fit in f32")
        return "float", "float", (value,)
    raise ValueError("material parameters must be finite floats, colors or vectors")


@dataclass(frozen=True)
class _Input:
    kind: str
    symbols: tuple[str, ...]
    values: tuple[float, ...]
    control: PaintControl | None


class MaterialPrograms:
    def __init__(self) -> None:
        self._functions: dict[str, str] = {}
        self._cases: dict[str, int] = {}
        self._inputs: dict[str, _Input] = {}
        self._tracks = False
        self._catalog_calls: dict[tuple[MaterialClip, float, float], bytes] = {}
        self._draw_calls: dict[tuple[str, int], tuple[bytes, ...]] = {}

    def sweep(self) -> str:
        program = _compile(_SweepBlend.wgsl, _SweepBlend.entry_point, ("vec3<f32>", "f32", "vec3<f32>", "f32"))
        namespace = program.namespace
        return program.glsl + f"""
vec3 paintSweep(vec3 ink,vec3 waiting,float phase,int core) {{
    {namespace}_KaraPaintContext context={namespace}_KaraPaintContext(vec2(0.),vec2(0.),0.,0.,0.,0);
    return {namespace}_kara_compile_paint(vec4(ink,1.),context,waiting,phase,
                                          core>=0 ? rgbAt(core) : ink,float(core>=0)).rgb;
}}
"""

    def calls(self, draw: DrawCommand, component: int, clock: HookClock) -> tuple[bytes, ...]:
        # A node keeps the same clips and local clock throughout this export.
        key = draw.object_id, component
        if key in self._draw_calls:
            return self._draw_calls[key]
        calls: list[bytes] = []
        for clip in draw.material_effects:
            targets = {"fill": 0, "outline": 1, "shadow": 2, "all": component}
            if targets[clip.target] != component:
                continue
            start = draw.time_origin + clip.start
            stop = draw.time_end if clip.duration is None else start + clip.duration
            # Catalog clips have immutable arguments. Aliased paint planes
            # evaluate the same invocation with their own shader component.
            shared = type(clip.effect) in (_GlowMix, _ScanlineTint, _WipeTint)
            instance = (clip, draw.time_origin, stop)
            if shared and (invocation := self._catalog_calls.get(instance)) is not None:
                calls.append(invocation)
                continue
            first = clock.boundary(start)
            end = clock.boundary(stop)
            if max(first, clock.start) >= min(end, clock.end):
                continue
            first, end = shader_seconds(first), shader_seconds(end)
            if first == end:
                continue
            arguments: list[str] = []
            payload = bytearray()
            count = offset = 0
            types: list[str] = []
            for argument in clip.effect._arguments():
                if isinstance(argument, _PaintTrack):
                    types.append("f32")
                    arguments.append(f"paintTrack(refAt(data+{offset}),time)")
                    payload.extend(_ARG.pack(1, len(argument.keys)))
                    payload.extend(array("f", (field for time, value in argument.keys
                                               for field in (draw.time_origin + time, value))).tobytes())
                    count += 1
                    offset += 1
                    self._tracks = True
                    continue
                named = isinstance(argument, PaintInput)
                kind, glsl, numbers = _value(argument.value if named else argument)
                types.append("f32" if glsl == "float" else f"{glsl}<f32>")
                if named:
                    prefix = _input_symbol(argument.name)
                    symbols = tuple(f"{prefix}_{i}" for i in range(len(numbers)))
                    slot = _Input(kind, symbols, numbers, argument.control)
                    if self._inputs.setdefault(argument.name, slot) != slot:
                        raise ValueError(f"paint input {argument.name!r} has conflicting types, values or controls")
                    parts = symbols
                else:
                    parts = tuple(f"item(data+{offset + i})" for i in range(len(numbers)))
                    payload.extend(_ARG.pack(0, len(numbers)))
                    payload.extend(array("f", numbers).tobytes())
                    offset += len(numbers)
                    count += 1
                arguments.append(parts[0] if glsl == "float" else f"{glsl}({','.join(parts)})")
            try:
                program = _compile(clip.effect.wgsl, clip.effect.entry_point, tuple(types))
            except ValueError as error:
                raise ValueError(f"{type(clip.effect).__name__}: {error}") from error
            ns = program.namespace
            self._functions[ns] = program.glsl
            context = f"{ns}_KaraPaintContext(local,screen,coverage,t,progress,component)"
            code = f"material={ns}_kara_compile_paint({','.join(('material', context, *arguments))});"
            index = self._cases.setdefault(code, len(self._cases))
            invocation = _CALL.pack(index, first, end, start, stop - start, count) + payload
            if shared:
                self._catalog_calls[instance] = invocation
            calls.append(invocation)
        result = self._draw_calls[key] = tuple(calls)
        return result

    def merge(self, other: "MaterialPrograms") -> list[int]:
        """Link a separately lowered group's material cases and parameter declarations."""
        self._functions.update(other._functions)
        self._tracks |= other._tracks
        for name, slot in other._inputs.items():
            if self._inputs.setdefault(name, slot) != slot:
                raise ValueError(f"paint input {name!r} has conflicting types, values or controls")
        return [self._cases.setdefault(code, len(self._cases)) for code in other._cases]

    def discard_draw_cache(self) -> None:
        self._draw_calls.clear()
        self._catalog_calls.clear()

    def finalize(self, values: array[float], invocations: Iterable[int]) -> str:
        if not self._cases:
            return ""
        # Use the same linked program when two windows discover the same
        # effects in a different order. Only dispatch IDs change in the texture.
        ordered = sorted(self._cases)
        remap = [0] * len(ordered)
        for index, code in enumerate(ordered):
            remap[self._cases[code]] = index
        relocate(values, invocations, 3, mapping=remap)
        self._inputs = dict(sorted(self._inputs.items()))
        functions = tuple(self._functions[name] for name in sorted(self._functions))
        return material_shader((*functions, *ordered), link=True, functions=len(functions), tracks=self._tracks)

    def parameters(self) -> dict[str, dict[str, object]]:
        parameters: dict[str, dict[str, object]] = {}
        for name, slot in self._inputs.items():
            entry: dict[str, object] = {"kind": slot.kind, "uniforms": slot.symbols, "default": slot.values}
            if slot.control is not None:
                entry["control"] = asdict(slot.control)
            parameters[name] = entry
        return parameters

    def symbols(self) -> tuple[str, ...]:
        return tuple(symbol for slot in self._inputs.values() for symbol in slot.symbols)

    def hook_parameters(self) -> str:
        return "".join(
            f"//!PARAM {symbol}\n//!TYPE DYNAMIC float\n{value:.9g}\n\n"
            for slot in self._inputs.values()
            for symbol, value in zip(slot.symbols, slot.values, strict=True)
        )
