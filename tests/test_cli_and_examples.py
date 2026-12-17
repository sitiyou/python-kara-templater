"""Behavioral tests for the Hook-only CLI and all runnable examples."""

import inspect
import runpy
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from examples import component_previews, stipple
from kara_templater import (
    Document,
    LyricSegment,
    LyricSource,
    LyricSpan,
    LyricUnit,
    Motion,
    ParticlePreset,
    PathDraw,
    PhaseMotion,
    Scene,
    StippleWake,
    Track,
    Vec2,
    WipeHighlight,
    resolve_font,
    wasm_assets_dir,
)
from kara_templater.__main__ import _build_parser, _default_scene
from tools.build_docs_site import recipe_source, validate_related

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
        "path_morph.py",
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


def lyric_documents() -> tuple[Document, Document]:
    line = LyricSource("lead", 1, 3, "夜空に", (
        LyricUnit(0, 2, (LyricSegment(1, 2.5, "よぞら"),)),
        LyricUnit(2, 3, (LyricSegment(2.5, 3),)),
    ))
    return Document.load(EXAMPLES / "karaoke.ass"), Document.from_lyrics([line])


@pytest.mark.parametrize("builder", [stipple.build, stipple.illustrated_demo])
def test_stipple_lyric_inputs(builder: Callable[[Document], Scene]):
    for document in lyric_documents():
        assert b"//!HOOK MAIN" in builder(document).compile_hook()
    ass = (EXAMPLES / "karaoke.ass").read_text(encoding="utf-8")
    for empty in (
        Document(),
        Document.from_lyrics([]),
        Document.parse(ass.replace("Dialogue:", "Comment:")),
        Document.parse(ass.split("{")[0] + r"{\k50}"),
        Document.from_lyrics([LyricSource("zero", 1, 1, "夜", ())]),
    ):
        with pytest.raises(ValueError, match="non-empty lyrics"):
            builder(empty)


def test_particle_preview_triggers():
    [onset] = component_previews.build("decoration-twinkle")._items
    [front] = component_previews.build("stipple-wake")._items
    assert isinstance(onset, Track) and isinstance(front, Track)
    assert isinstance(onset.particles, ParticlePreset)
    assert onset.particles.kind == "twinkle"
    assert isinstance(onset.highlight, WipeHighlight) and onset.highlight.wake is None
    assert isinstance(front.highlight, WipeHighlight)
    assert isinstance(front.highlight.wake, StippleWake)
    assert front.particles is None


with (ROOT / "docs/examples/gallery.toml").open("rb") as gallery_file:
    GALLERY = tomllib.load(gallery_file)["demo"]


@pytest.mark.parametrize("slug", [demo["id"] for demo in GALLERY])
def test_downloaded_gallery_template(slug: str):
    factory = component_previews.GALLERY[slug]
    as_template = "document" in inspect.signature(factory).parameters
    code = recipe_source(slug, as_template=as_template)
    namespace: dict[str, Any] = {"__name__": "download"}
    exec(compile(code, f"{slug}.py", "exec"), namespace)
    if slug == "puzzle-caption":
        if resolve_font("Pinyon Script")["match"] == "fallback":
            pytest.skip("The script heading needs Pinyon Script")
        assert b"//!HOOK MAIN" in namespace["puzzle_caption"]().compile_hook()
        return
    build = namespace["build"]
    if slug == "lollipop" and resolve_font("Zen Maru Gothic Black").get("match") == "fallback":
        pytest.skip("Lollipop requires the documentation site's Zen Maru Gothic Black")
    assert b"//!HOOK MAIN" in build().compile_hook()
    for document in lyric_documents():
        scene = build(document)
        assert (scene.width, scene.height) == (document.width, document.height)
        assert any(isinstance(item, Track) and item.source is document for item in scene._items)
        assert b"//!HOOK MAIN" in scene.compile_hook()


def test_related_gallery_recipes():
    validate_related(GALLERY)
    for changes in ({}, {"related": []}, {"related": ["self"]}, {"related": ["missing"]}):
        with pytest.raises(ValueError, match="related"):
            validate_related([{"id": "self", "components": ["glow"], **changes}])


def test_print_plate_shares_fitted_origins_and_sweep_without_ruby_shadow():
    _, song = lyric_documents()
    scene = component_previews.print_register(song)
    plate, face = scene._items
    assert isinstance(plate, Track) and isinstance(face, Track)
    assert plate.layout_role == "overlay" and plate.source is face.source
    assert plate.ruby_shadow == Vec2() and plate.shadow != Vec2()
    spans = {"pair": LyricSpan("lead")}
    lower = scene.measure(plate, spans, sweep="fill")["pair"]
    upper = scene.measure(face, spans, sweep="fill")["pair"]
    assert lower.ruby and lower.glyphs == upper.glyphs
    assert lower.display == upper.display


def test_fold_keeps_shared_readings_on_the_body_clock():
    _, song = lyric_documents()
    [track] = component_previews.oblique_fold(song)._items
    assert isinstance(track, Track) and track.transitions
    for phase in (track.transitions.enter, track.transitions.exit):
        assert isinstance(phase, PhaseMotion) and phase.target == "both"
        for motion in phase.cycle:
            assert isinstance(motion, Motion)
            assert (motion.keyframes[0].time, motion.keyframes[-1].time) == (0, 1)


def test_shape_handoff_uses_the_supplied_lines_and_gap():
    song = Document.from_lyrics([
        component_previews.sample_line(("星", .45), ("空", .3), start=1, line_id="a"),
        component_previews.sample_line(("星", .4), ("光", .3), start=2.5, line_id="b"),
    ])
    scene = component_previews.shape_handoff(song)
    [handoff] = scene.layout().tracks[0].morphs
    assert (handoff.source, handoff.target) == ("a", "b")
    assert 1.75 <= handoff.window.start < handoff.window.end <= 2.5
    assert b"//!HOOK MAIN" in scene.compile_hook()


def test_badge_fits_body_and_clears_during_a_rest():
    song = Document.load(EXAMPLES / "multi_reading.ass")
    scene = component_previews.lyric_badge(song)
    first, repeat, track = scene._items
    assert isinstance(first, PathDraw) and isinstance(repeat, PathDraw)
    assert isinstance(track, Track)
    span = scene.measure(track, {"word": LyricSpan()})["word"]
    assert span.ruby and first.position.x == pytest.approx(span.body_ink_bounds().center.x)
    assert first.position == repeat.position
    assert [(first.start, first.end), (repeat.start, repeat.end)] == [(1, 1.4), (1.7, 2.1)]


def test_press_follows_each_glyph_crossing_in_a_shared_unit():
    _, song = lyric_documents()
    scene = component_previews.sweep_press(song)
    [track] = scene._items
    assert isinstance(track, Track) and track.bindings
    body = scene.measure(track, {"line": LyricSpan()}, sweep="fill")["line"].body
    draws = cast(list[dict[str, Any]], scene.to_portable()["draws"])
    instances = draws[0]["track"]["output"]["animations"]["instances"]
    for cell, instance in zip(body, instances, strict=True):
        _, start, end, at, _, duration = instance
        assert (start, end) == cell.body_range
        assert at + duration / 2 == pytest.approx(cell.sweeps[0].center)
        assert 0 < duration <= 0.22


def test_puzzle_caption_short_lines_and_continuous_ornaments():
    lines = ((1, 1.1, "Air", "The air", ""), (1.1, 3, "Sea", "The sea", "海"))
    scene = component_previews.puzzle_caption(
        lines,
        fonts=("DejaVu Sans", "DejaVu Sans", "Noto Sans CJK JP"),
        origin=Vec2(0, 840),
        canvas=(1920, 1080),
        meter_speed=0,
    )
    [group] = scene._items
    assert isinstance(group, component_previews.Group)
    assert group.position == Vec2(0, 840)
    paths = [draw for draw in group.draws if isinstance(draw, PathDraw)]
    assert not any(clip.program == "caption_meter" for draw in paths for clip in draw.materials)
    titles = [draw for draw in paths if draw.materials and draw.materials[0].arguments[0] == 0]
    assert len(titles) == 2
    assert titles[0].start == 1 and titles[0].end == 1.1
    assert 1 <= titles[1].start < titles[0].end
    assert titles[1].end == 3
    body = [draw for draw in paths if draw.materials and draw.materials[0].arguments[0] == 1]
    assert len({(draw.start, draw.shape) for draw in body}) == len(body)
    assert body[0].motion and body[1].motion
    assert body[0].motion.keyframes[1].time < body[1].motion.keyframes[1].time
    for draw in body:
        assert draw.motion
        assert draw.motion.keyframes[0].skew_x < 0
        assert draw.motion.keyframes[-1].skew_x == 0
        assert draw.brush.variable_blur is not None
        times = [frame.time for frame in draw.motion.keyframes]
        assert times == sorted(set(times))
    assert paths[0].start == 1 and paths[0].end == 3
    assert b"//!HOOK MAIN" in scene.compile_hook()
    with pytest.raises(ValueError, match="non-overlapping"):
        component_previews.puzzle_caption(lines[::-1])


def test_caption_measured_bars():
    frames = ((1,) * 8, (1, 7, 4, 14, 2, 2, 4, 1))
    fonts = ("DejaVu Sans", "DejaVu Sans", "DejaVu Sans")
    scene = component_previews.puzzle_caption(
        ((0, 2, "I", "A line", ""),),
        fonts=fonts,
        meter_levels=frames,
    )
    [group] = scene._items
    assert isinstance(group, component_previews.Group)
    for time, heights in zip((0, 1), frames, strict=True):
        assert (
            tuple(
                clip.arguments[1]
                for draw in group.draws
                if isinstance(draw, PathDraw) and draw.start <= time < draw.end
                for clip in draw.materials
                if clip.program == "caption_meter"
            )
            == heights
        )
    assert b"//!HOOK MAIN" in scene.compile_hook()
    with pytest.raises(ValueError, match="eight heights"):
        component_previews.puzzle_caption(fonts=fonts, meter_levels=((1, 2),))
