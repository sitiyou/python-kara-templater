"""Behavioral tests for the v2.0 Hook-only CLI and all runnable examples."""

import runpy
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

from kara_templater import Document, Scene, wasm_assets_dir

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_cli_compiles_default_preset_hook(tmp_path: Path):
    out = tmp_path / "out.hook"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "kara_templater",
            str(EXAMPLES / "karaoke.ass"),
            str(out),
            "--before",
            "#ffffff",
            "--after",
            "#ff66aa",
            "--pulse",
            "utopia",
            "--fade-in-ms",
            "200",
            "--fade-out-ms",
            "200",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert b"//!HOOK MAIN" in out.read_bytes()


def test_cli_rejects_removed_ass_flag(tmp_path: Path):
    out = tmp_path / "out.ass"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "kara_templater",
            str(EXAMPLES / "karaoke.ass"),
            str(out),
            "--ass",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0


def test_cli_with_effect_script_and_resources(tmp_path: Path):
    res_dir = tmp_path / "resources"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "kara_templater",
            str(EXAMPLES / "karaoke.ass"),
            str(res_dir),
            "--effect",
            str(EXAMPLES / "basic_wipe.py"),
            "--resources",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert (res_dir / "scene.frag").is_file()
    assert (res_dir / "textures.json").is_file()


def test_all_v2_examples_run_cleanly(tmp_path: Path):
    doc = Document.load(EXAMPLES / "karaoke.ass")
    for name in (
        "basic_wipe.py",
        "wgsl_material.py",
        "bilingual_tracks.py",
        "vertical_and_extrusion.py",
    ):
        ns = runpy.run_path(str(EXAMPLES / name))
        builder = cast(Callable[[Document], Scene], ns["build"])
        scene = builder(doc)
        hook = scene.compile_hook()
        assert b"//!HOOK MAIN" in hook, f"{name} did not produce a valid Hook"

    prep_ns = runpy.run_path(str(EXAMPLES / "prepared_preview.py"))
    export_windows = cast(Callable[[Path, Path], list[Path]], prep_ns["export_windows"])
    written = export_windows(EXAMPLES / "karaoke.ass", tmp_path / "prep")
    assert len(written) == 2
    assert all(p.is_file() and b"//!HOOK MAIN" in p.read_bytes() for p in written)


def test_wasm_assets_bundled_and_valid():
    wasm_dir = wasm_assets_dir()
    wasm_bin = wasm_dir / "kara_core.wasm"
    wrapper = wasm_dir / "wrapper.mjs"
    assert wasm_bin.is_file()
    assert wasm_bin.read_bytes()[:4] == b"\x00asm"
    assert wrapper.is_file()
    assert "export async function loadCore" in wrapper.read_text(encoding="utf-8")
