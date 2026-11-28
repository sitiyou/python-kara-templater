"""Portable author-provided WGSL motion for scene evaluation and playback."""

from collections.abc import Callable
from ctypes import c_float
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
from math import ceil, cos, floor, pow, sin, sqrt
from operator import add, mul, neg, sub, truediv

from ._wgsl import run_compiler
from .geometry import Vec2, finite
from .scene_animation import ShaderMotion, VisualState

_OPERATIONS: dict[str, Callable[..., float]] = {
    "add": add, "sub": sub, "mul": mul, "div": truediv, "neg": neg,
    "sin": sin, "cos": cos, "floor": floor, "ceil": ceil, "abs": abs,
    "min": min, "max": max, "clamp": lambda x, lo, hi: min(max(x, lo), hi),
    "pow": pow, "sqrt": sqrt,
}


@lru_cache(maxsize=128)
def _offset_program(source: str, entry: str, count: int) -> tuple[str, str, Callable[..., Vec2]]:
    if not entry.isascii() or not entry.isidentifier():
        raise ValueError("offset entry must be an ASCII identifier")
    instructions = run_compiler(source, "--offset-ir", entry).splitlines()
    if instructions[0] != f"args {count + 1}":
        raise ValueError(f"{entry} needs progress followed by {count} scalar parameters")
    # Naga has already type-checked these scalar SSA instructions. Only fixed
    # operators and numeric indices from its portable subset enter this program.
    steps: list[Callable[[tuple[float, ...], list[float]], float]] = []
    result: tuple[int, int] | None = None
    for line in instructions[1:]:
        op, *args = line.split()
        if op == "return":
            result = int(args[0]), int(args[1])
        elif op == "literal":
            steps.append(lambda inputs, registers, value=float(args[0]): value)
        elif op == "arg":
            steps.append(lambda inputs, registers, index=int(args[0]): inputs[index])
        else:
            fn, indices = _OPERATIONS[op], tuple(map(int, args))
            steps.append(lambda inputs, registers, fn=fn, indices=indices: fn(*(registers[i] for i in indices)))
    if result is None:
        raise ValueError("missing offset result")
    x, y = result

    def sample(*inputs: float) -> Vec2:
        registers: list[float] = []
        for step in steps:
            registers.append(c_float(step(inputs, registers)).value)
        return Vec2(registers[x], registers[y])

    signature = "".join(f", a{i}: f32" for i in range(count))
    arguments = "".join(f", a{i}" for i in range(count))
    wrapper = f"""
fn kara_compile_offset(p: f32{signature}) -> vec2<f32> {{
    return {entry}(p{arguments});
}}
@fragment fn kara_compile_fragment() -> @location(0) vec4<f32> {{
    return vec4<f32>(kara_compile_offset(0.0{", 0.0" * count}), 0.0, 1.0);
}}
"""
    module = source + wrapper
    namespace = "kara_effect_" + sha256(module.encode()).hexdigest()[:24]
    functions = run_compiler(module, namespace, "kara_compile_offset")
    parameters = "".join(f",item(data+{i})" for i in range(count))
    return functions, f"pos += {namespace}_kara_compile_offset(p{parameters});", sample


def wgsl_offset(source: str, *parameters: float, entry: str = "offset") -> ShaderMotion:
    """Bind one WGSL function returning a parent-space offset in script pixels.

    The first f32 argument is normalized clip progress. Remaining f32 arguments
    receive positional parameters. Return vec2<f32> built from scalar expressions.
    The portable subset supports let bindings, arithmetic, sin, cos, abs, min,
    max, clamp, floor, ceil, sqrt and pow. Scene evaluation and tile coverage
    use the same source. Pass the result to animate, OnCrossing or LyricRule.
    """
    finite(*(c_float(value).value for value in parameters))
    functions, body, sample = _offset_program(source, entry, len(parameters))
    def apply(base: VisualState, progress: float) -> VisualState:
        return replace(base, position=base.position + sample(progress, *parameters))
    return ShaderMotion(apply, frozenset({"position"}), body, tuple(parameters), functions=functions)
