"""Behavioral tests for the Hook-only CLI and all runnable examples."""

import runpy
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from kara_templater import Document, Scene, Track, wasm_assets_dir
from kara_templater.__main__ import _build_parser, _default_scene

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_portable_compilation_loads_only_the_compiler_in_a_fresh_process():
    run = subprocess.run(
        [sys.executable, "-c", """
import sys
from typing import get_type_hints

from kara_templater import compile_hook

scene = {"schemaVersion": 1, "width": 64, "height": 36, "draws": [
    {"first": 0, "stop": 1, "path": {"rectangle": [20, 20]}},
]}
assert b"//!HOOK MAIN" in compile_hook(scene)
for module in ("scene", "track", "cues", "layout"):
    assert f"kara_templater.{module}" not in sys.modules

from kara_templater import LayoutReport, Scene, WipeCue

assert get_type_hints(Scene.layout)["return"] is LayoutReport
assert WipeCue().to_portable()["type"] == "wipe"
"""],
        capture_output=True, text=True, check=False,
    )
    assert run.returncode == 0, run.stderr


def test_default_lyric_sizes_ignore_ass_styles():
    song = Document.load(EXAMPLES / "multi_reading.ass")
    implicit = Scene(width=song.width, height=song.height).add(Track(source=song))
    explicit = Scene(width=song.width, height=song.height).add(Track(source=song, size=72, ruby_size=36))
    assert implicit.compile_hook() == explicit.compile_hook()

    styles = "[V4+ Styles]\nFormat: Name, Fontname"
    for doc, options, size in (
        (Document(), [], 72),
        (Document.parse(styles + "\nStyle: Lead,Arial"), [], 72),
        (Document.parse(styles + ", Fontsize\nStyle: Lead,Arial,144"), [], 72),
        (song, ["--size", "80"], 80),
    ):
        args = _build_parser().parse_args(["song.ass", "out.hook", *options])
        scene = _default_scene(doc, args)
        draws = cast(list[dict[str, Any]], scene.to_portable()["draws"])
        assert draws[0]["track"]["layout"]["size"] == size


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
        "path_transform.py",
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


def test_wgsl_example_material_follows_a_late_lyric():
    ass = (EXAMPLES / "karaoke.ass").read_text(encoding="utf-8")
    doc = Document.parse(ass.replace("0:00:01.00,0:00:03.00", "0:01:01.00,0:01:03.00"))
    ns = runpy.run_path(str(EXAMPLES / "wgsl_material.py"))
    builder = cast(Callable[[Document], Scene], ns["build"])

    assert b"//!PARAM kara_input_tint_0" in builder(doc).compile_hook()


def test_wasm_assets_bundled_and_valid(tmp_path: Path):
    import json

    from kara_templater import (
        Brush,
        Color,
        MaterialClip,
        PaintInput,
        ShaderPaint,
        TextDraw,
        Track,
        Vec2,
        WipeHighlight,
    )

    wasm_dir = wasm_assets_dir()
    wasm_bin = wasm_dir / "kara_core.wasm"
    wrapper = wasm_dir / "wrapper.mjs"
    assert wasm_bin.is_file()
    assert wasm_bin.read_bytes()[:4] == b"\x00asm"
    assert wrapper.is_file()
    assert "export async function loadCore" in wrapper.read_text(encoding="utf-8")

    # End-to-end: Python Scene -> export_portable() -> kara_core.wasm PreparedScene
    doc = Document.load(EXAMPLES / "karaoke.ass")
    wgsl = (
        "fn tint(m: vec4<f32>, c: KaraPaintContext, col: vec3<f32>, amt: f32) -> vec4<f32> {\n"
        "  return vec4<f32>(mix(m.rgb, col, amt), m.a);\n"
        "}\n"
    )
    scene = Scene(width=1280, height=720, start=0.0, end=4.0)
    scene.register_material(ShaderPaint("tint", wgsl, entry="tint"))
    scene.add(
        Track(
            source=doc,
            font="sans-serif",
            color=Color.hex("#ffffff"),
            highlight=WipeHighlight(color=Color.hex("#ff88aa")),
        )
    )
    scene.add(
        TextDraw(
            text="Title",
            start=0.0,
            end=4.0,
            font="sans-serif",
            position=Vec2(640.0, 100.0),
            brush=Brush(color=Color.hex("#ffffff")),
            materials=(
                MaterialClip(
                    "tint",
                    start=0.0,
                    end=4.0,
                    arguments=(
                        PaintInput("accent", Color.hex("#44ddff")),
                        PaintInput("strength", 0.5),
                    ),
                ),
            ),
        )
    )
    assert scene.material_inputs() == {
        "accent": Color.hex("#44ddff"),
        "strength": 0.5,
    }
    portable, resolved_fonts = scene.export_portable()
    assert resolved_fonts, "expected desktop fontdb to resolve at least one font"
    if shutil.which("node") is None:
        return

    bundle = tmp_path / "portable.json"
    font_files = []
    for i, src in enumerate(resolved_fonts):
        fp = tmp_path / f"font_{i}.bin"
        fp.write_bytes(src.data)
        font_files.append({"path": str(fp), "index": src.index})
    bundle.write_text(
        json.dumps({"scene": portable, "fonts": font_files}), encoding="utf-8"
    )

    script = tmp_path / "check_wasm.mjs"
    script.write_text(
        f"""
import {{ readFileSync }} from 'node:fs';
import {{ loadCore }} from {json.dumps(wrapper.as_uri())};
const core = await loadCore(readFileSync({json.dumps(str(wasm_bin))}));
const payload = JSON.parse(readFileSync({json.dumps(str(bundle))}, 'utf8'));
const faces = payload.fonts.map(f => new core.FontFace(readFileSync(f.path), f.index));
const prepared = new core.PreparedScene(payload.scene, faces);
const packed = prepared.compile({{ start: 0.0, end: 2.0, sourceFps: 60.0 }}, true);
const view = new DataView(packed.buffer, packed.byteOffset, packed.byteLength);
const metaLen = view.getUint32(0, true);
const fragLen = view.getUint32(4, true);
const maskLen = view.getUint32(8, true);
const meta = JSON.parse(new TextDecoder().decode(packed.subarray(12, 12 + metaLen)));
if (!meta.KARAMASK || !meta.KARADATA || !meta.parameters || !meta.parameters.accent) {{
  throw new Error('missing expected metadata keys: ' + JSON.stringify(meta));
}}
if (fragLen < 100 || maskLen < 1) throw new Error('empty shader or mask');
prepared.close();
faces.forEach(f => f.close());
""",
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
