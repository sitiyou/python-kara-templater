"""Translate WGSL with the scene engine's linked Naga compiler."""

from ._core import translate_wgsl as run_compiler

__all__ = ["run_compiler"]
