"""Invoke the bundled Naga translator."""

from pathlib import Path
from subprocess import run
from sys import platform


def run_compiler(module: str, *arguments: str) -> str:
    filename = "_kara_wgsl.exe" if platform == "win32" else "_kara_wgsl"
    compiler = Path(__file__).resolve().parent / filename
    try:
        result = run([str(compiler), *arguments], input=module, capture_output=True, text=True,
                     encoding="utf-8", check=False)
    except OSError as error:
        raise ValueError("cannot launch the bundled WGSL compiler; rebuild the installed package") from error
    if result.returncode:
        raise ValueError(result.stderr.strip())
    return result.stdout
