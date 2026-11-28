"""Time coordinates for the standalone Hook and its texture records."""

from dataclasses import dataclass
from struct import pack, unpack

from ...scene_animation import local_seconds


def shader_seconds(seconds: float) -> float:
    """Round a timestamp the same way as a GLSL float uniform and texture."""
    return unpack("=f", pack("=f", seconds))[0]


def next_shader_second(seconds: float) -> float:
    """First shader timestamp after a nonnegative, finite sample."""
    bits = unpack("=I", pack("=f", max(0.0, seconds)))[0]
    return unpack("=f", pack("=I", bits + 1))[0]


@dataclass(frozen=True)
class HookClock:
    start: float
    end: float

    @staticmethod
    def boundary(seconds: float) -> float:
        return local_seconds(seconds, 0)
