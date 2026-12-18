"""Stage the bilingual documentation and its browser-rendered examples."""

import gzip
import hashlib
import inspect
import io
import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import quote, unquote, urlsplit

from fontTools import subset
from fontTools.ttLib import TTFont

from examples import component_previews as examples
from kara_templater import Document, Scene, resolve_font
from kara_templater.fonts import FontSource
from tools.generate_coverage import load_catalog
from tools.live_examples import (
    add_media_examples,
    component_source,
    editable_source,
    lessons,
    package,
    run_script,
    study_source,
)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
BUILD = ROOT / "build/docs-site"
ASSETS = BUILD / "assets"
SOURCE = Path(examples.__file__)
COMPONENT_HOLD = round(0.25 * 30) / 30


def document_path(source: Path) -> Path:
    path = source.relative_to(DOCS)
    if path == Path("README.md") or path == Path("zh-cn/README.md"):
        return path.with_name("guide") / "index.md"
    return path.with_name("index.md") if path.name == "README.md" else path


LINK = re.compile(r"\]\((<[^>]+>|[^\s)]+)(?=[\s)])")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
ALERT_HEADER = re.compile(r"^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$")
ALERT_LABELS = {
    "NOTE": ("note", "Note", "说明"),
    "TIP": ("tip", "Tip", "提示"),
    "IMPORTANT": ("important", "Important", "重要"),
    "WARNING": ("warning", "Warning", "注意"),
    "CAUTION": ("caution", "Caution", "警告"),
}
NON_PROSE_PREFIX = ("#", "-", "*", ">", "|", "`", "~", "!", "<", ":::")
ORDERED_LIST = re.compile(r"^\d+\.\s")


def extract_lead(body: str) -> tuple[str | None, str]:
    """Lift a plain-text opening paragraph into frontmatter.description."""
    lines = body.splitlines()
    start = 0
    while start < len(lines) and not lines[start].strip():
        start += 1
    if start >= len(lines):
        return None, body

    end = start
    while end < len(lines) and lines[end].strip():
        end += 1

    paragraph_lines = lines[start:end]
    first = paragraph_lines[0].lstrip()
    if first.startswith(NON_PROSE_PREFIX) or ORDERED_LIST.match(first):
        return None, body

    text = " ".join(line.strip() for line in paragraph_lines)
    if len(text) > 420 or "](" in text or "`" in text or "**" in text or "__" in text:
        return None, body

    remaining = "\n".join(lines[end:]).lstrip("\n")
    return text, remaining + ("\n" if remaining else "")


def convert_github_alerts(body: str, *, in_zh: bool = False) -> str:
    """Convert GitHub alert blockquotes (> [!NOTE]) to styled callout asides."""
    lines = body.splitlines(keepends=True)
    result: list[str] = []
    fence = ""
    index = 0
    while index < len(lines):
        line = lines[index]
        delimiter = FENCE.match(line)
        if delimiter:
            marker = delimiter[1]
            if not fence:
                fence = marker
            elif marker.startswith(fence):
                fence = ""
            result.append(line)
            index += 1
            continue
        if fence:
            result.append(line)
            index += 1
            continue

        header = ALERT_HEADER.match(line.rstrip("\r\n"))
        if not header:
            result.append(line)
            index += 1
            continue

        kind, en_label, zh_label = ALERT_LABELS[header[1]]
        label = zh_label if in_zh else en_label
        index += 1
        inner: list[str] = []
        while index < len(lines) and lines[index].startswith(">"):
            content = lines[index][1:]
            if content.startswith(" "):
                content = content[1:]
            inner.append(content)
            index += 1
        result.append(
            f'<aside class="kara-callout kara-callout-{kind}" aria-label="{label}">\n'
            f'<p class="kara-callout-title">{label}</p>\n\n'
        )
        result.extend(inner)
        if inner and not inner[-1].endswith("\n"):
            result.append("\n")
        result.append("\n</aside>\n")
    return "".join(result)


def rewrite_links(body: str, source: Path, base: str, source_ref: str) -> str:
    in_zh = source.relative_to(DOCS).parts[0] == "zh-cn"

    def resolve(match: re.Match[str]) -> str:
        target = urlsplit(match[1].strip("<>"))
        if target.scheme or target.netloc or not target.path:
            return match[0]
        path = (source.parent / unquote(target.path)).resolve()
        if path.is_relative_to(DOCS) and path.suffix == ".md":
            relative = document_path(path).with_suffix("")
            route = relative.parent if relative.name == "index" else relative
            route_str = route.as_posix().rstrip("/")
            if in_zh and path.is_relative_to(DOCS / "reference"):
                route_str = f"zh-cn/{route_str}"
            href = f"{base}/{route_str}/"
        elif path.is_relative_to(DOCS / "examples" / "assets"):
            media = quote(path.relative_to(DOCS).as_posix())
            href = f"{base}/docs-media/{media}"
        else:
            kind = "tree" if path.is_dir() else "blob"
            relative = quote(path.relative_to(ROOT).as_posix())
            href = f"https://github.com/sitiyou/python-kara-templater/{kind}/{source_ref}/{relative}"
        query = f"?{target.query}" if target.query else ""
        fragment = f"#{target.fragment}" if target.fragment else ""
        return f"]({href}{query}{fragment}"

    result: list[str] = []
    fence = ""
    for line in body.splitlines(keepends=True):
        delimiter = FENCE.match(line)
        if delimiter:
            marker = delimiter[1]
            if not fence:
                fence = marker
            elif marker.startswith(fence):
                fence = ""
            result.append(line)
        else:
            result.append(line if fence else LINK.sub(resolve, line))
    return "".join(result)


def stage_docs(stage: Path, base: str, source_ref: str) -> None:
    for source in sorted(DOCS.rglob("*.md")):
        destination = stage / "content" / document_path(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        title, _, raw_body = source.read_text(encoding="utf-8").partition("\n")
        if not title.startswith("# "):
            raise ValueError(f"{source.relative_to(ROOT)} must start with a title")
        lead, body = extract_lead(raw_body)
        frontmatter_lines = [
            "---",
            f"title: {json.dumps(title[2:].strip(), ensure_ascii=False)}",
        ]
        if lead:
            frontmatter_lines.append(
                f"description: {json.dumps(lead, ensure_ascii=False)}"
            )
        frontmatter_lines.append("---\n")
        in_zh = source.relative_to(DOCS).parts[0] == "zh-cn"
        staged_body = convert_github_alerts(
            rewrite_links(body, source, base, source_ref), in_zh=in_zh
        )
        staged_body = re.sub(
            r'^<!-- live-example id="([a-z0-9-]+)"(?: compare="([a-z0-9-]+)")? -->$',
            lambda m: f'<kara-example data-example="{m[1]}" data-compare="{m[2] or ""}"></kara-example>',
            staged_body, flags=re.M,
        )
        staged_body = add_media_examples(staged_body, in_zh)
        destination.write_text(
            "\n".join(frontmatter_lines) + staged_body, encoding="utf-8"
        )
    shutil.copytree(
        DOCS / "examples" / "assets",
        stage / "assets/docs-media/examples/assets",
        dirs_exist_ok=True,
    )
    shutil.copyfile(ROOT / "site" / "favicon.png", stage / "assets/favicon.png")


def scene_characters(node: object) -> set[str]:
    """Collect text passed to shaping, including structured lyrics and cue labels."""
    chars: set[str] = set()
    if isinstance(node, list):
        for item in node:
            chars.update(scene_characters(item))
    if isinstance(node, dict):
        track = node.get("track")
        ass = track.get("source") if isinstance(track, dict) else node.get("ass")
        if isinstance(ass, str):
            for event in Document.parse(ass).events:
                if event.kind.lower() == "dialogue":
                    value = re.sub(r"\{[^}]*\}", "", event.text)
                    chars.update(value.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", "\u00a0"))
        if node.get("guideSymbols"):
            chars.add("M")  # The layout engine measures each guide marker with this glyph.
        for field in ("text", "reading"):
            value = node.get(field)
            if field == "text" and isinstance(value, dict):
                value = value.get("value")
            if isinstance(value, str):
                chars.update(value)
        if node.get("type") == "text":
            labels = node.get("labels")
            chars.update("".join(labels) if labels else "0123456789")
        for child in node.values():
            chars.update(scene_characters(child))
    return chars


class PreviewScene(NamedTuple):
    entry: dict[str, Any]
    scene: dict[str, object]
    fonts: list[tuple[str, int]]


def stage_scenes(
    examples_to_stage: list[tuple[dict[str, Any], Scene]], runtime: Path, wasm_name: str
) -> None:
    # Keep one subset per source face so browsing new previews reuses its request.
    faces: dict[tuple[str, int], tuple[FontSource, set[str]]] = {}
    scenes: list[PreviewScene] = []
    for entry, example in examples_to_stage:
        scene, sources = example.export_portable()
        chars = scene_characters(scene)
        keys = []
        for face in sources:
            key = hashlib.sha256(face.data).hexdigest(), face.index
            faces.setdefault(key, (face, set()))[1].update(chars)
            keys.append(key)
        scenes.append(PreviewScene(entry, scene, keys))

    font_names = {}
    # Caption.draws converts these strings to paths before export_portable.
    # The editor needs their original glyphs to run the Python again.
    for family, text in (("Pinyon Script", "Melody"), ("Noto Serif CJK JP", "夜空に響く声")):
        info = resolve_font(family)
        if info["match"] == "fallback":
            raise ValueError(f"Missing caption font {family}")
        path, index = info["path"], info["index"]
        assert isinstance(path, str) and isinstance(index, int)
        face = FontSource.load(path, index=index)
        key = hashlib.sha256(face.data).hexdigest(), face.index
        faces.setdefault(key, (face, set()))[1].update(text)
    aliases = []
    for key, (face, chars) in faces.items():
        with TTFont(io.BytesIO(face.data), fontNumber=face.index, recalcTimestamp=False) as font:
            family = font["name"].getDebugName(1)
            assert family is not None
            alias = "GallerySubset-" + hashlib.sha256(family.encode()).hexdigest()[:10]
            ps = alias + "-" + key[0][:8]
            bold = font["name"].getDebugName(2) == "Bold"
            aliases.append({"family": family, "bold": bold, "italic": False, "postScriptName": ps})
            if family == "Noto Sans CJK JP" and bold:
                # The italic demonstrations use this upright face with a synthetic slant.
                aliases.append({"family": family, "bold": True, "italic": True, "postScriptName": ps})
            subsetter = subset.Subsetter()
            subsetter.populate(text="".join(sorted(chars)))
            subsetter.subset(font)
            for record in font["name"].names:
                if record.nameID in (1, 3, 4, 6, 16):
                    name = alias if record.nameID in (1, 16) else ps
                    record.string = name.encode(record.getEncoding())
            buffer = io.BytesIO()
            font.save(buffer)
            data = buffer.getvalue()
            extension = "otf" if font.sfntVersion == "OTTO" else "ttf"
        name = f"{hashlib.sha256(data).hexdigest()[:24]}.{extension}"
        (runtime / "fonts" / name).write_bytes(data)
        font_names[key] = name

    (runtime / "fonts.json").write_text(json.dumps({"aliases": aliases, "files": list(font_names.values())}))
    # Isolate Python, Wasm, worker and font aliases as one cacheable build.
    digest = hashlib.sha256()
    for asset in sorted(runtime.iterdir()):
        if asset.is_file():
            digest.update(asset.name.encode())
            digest.update(hashlib.sha256(asset.read_bytes()).digest())
    runtime = runtime.rename(ASSETS / ("runtime-" + digest.hexdigest()[:20]))
    folder = ASSETS / "scenes"
    folder.mkdir()
    for entry, scene, keys in scenes:
        script = entry.pop("_script", None) or entry["code"]
        script_name = hashlib.sha256(script.encode()).hexdigest()[:24] + ".py"
        (folder / script_name).write_text(script)
        manifest = json.dumps(
            {
                "scene": scene,
                "script": script_name,
                "controls": entry.get("controls", []),
                "acceptsLyrics": bool(entry.get("inputCommand")),
                "fonts": [font_names[key] for key in keys],
                "runtime": f"../{runtime.name}/",
                "wasm": wasm_name,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
        filename = f"{hashlib.sha256(manifest).hexdigest()[:24]}.json"
        (folder / filename).write_bytes(manifest)
        entry["scene"] = f"scenes/{filename}"


def preview_window(entry: dict[str, Any], example: Scene, still: float) -> None:
    if example.end is None or not example.start <= still < example.end:
        raise ValueError(f"{entry['id']}: still time {still} outside the preview window")
    entry.update(width=example.width, height=example.height, still=still - example.start)


def recipe_source(slug: str) -> str:
    """Use the same entry point in the editor and the downloadable script."""
    return package(f"build = {examples.GALLERY[slug].__name__}", slug)


def validate_related(gallery: list[dict[str, Any]]) -> None:
    recipes = {demo["id"] for demo in gallery if demo.get("components")}
    for demo in gallery:
        slug = demo["id"]
        related = demo.get("related")
        if not isinstance(related, list) or not related:
            raise ValueError(f"{slug}: missing related gallery recipes")
        for other in related:
            if not isinstance(other, str) or other == slug or other not in recipes:
                raise ValueError(f"{slug}: invalid related gallery recipe {other!r}")
        if len(set(related)) != len(related):
            raise ValueError(f"{slug}: duplicate related gallery recipes")


def main() -> None:
    for directory in (BUILD / "content", BUILD / "component-scripts", ASSETS):
        if directory.exists():
            shutil.rmtree(directory)
    stage_docs(
        BUILD,
        os.environ.get("DOCS_BASE", "").rstrip("/"),
        os.environ.get("GITHUB_SHA", "main"),
    )
    cards, gallery = load_catalog()
    validate_related(gallery)
    for key in ("previews", "component-previews"):
        (ASSETS / key).mkdir()
    shutil.copyfile(SOURCE, ASSETS / "component-previews" / SOURCE.name)
    runtime = ASSETS / "runtime"
    runtime.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "site/node_modules/web-naga/LICENSE", runtime / "web-naga-LICENSE.txt")
    for name in (
        "kara_templater.zip",
        "wrapper.mjs",
        "LICENSE",
        "core-licenses.txt",
        "wgsl-licenses.txt",
    ):
        shutil.copyfile(ROOT / "build/wasm" / name, runtime / name)
    for name in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"):
        shutil.copyfile(ROOT / "site/node_modules/pyodide" / name, runtime / name)
    for name in ("edit-worker.mjs", "execute.py"):
        shutil.copyfile(ROOT / "site/runtime" / name, runtime / name)
    fonts = runtime / "fonts"
    fonts.mkdir()
    shutil.copyfile(ROOT / "tests/fonts/LICENSE", fonts / "DejaVu-LICENSE.txt")
    for name in ("Noto-OFL.txt", "ZenMaruGothic-OFL.txt", "PinyonScript-OFL.txt"):
        shutil.copyfile(ROOT / "site/public-licenses" / name, fonts / name)
    # The binary extension keeps the gzip payload opaque to the static host.
    wasm = gzip.compress((ROOT / "build/wasm/kara_core.wasm").read_bytes(), mtime=0)
    wasm_name = f"kara_core-{hashlib.sha256(wasm).hexdigest()[:24]}.bin"
    (runtime / wasm_name).write_bytes(wasm)
    scenes: list[tuple[dict[str, Any], Scene]] = []
    # ast.unparse collapses multiline calls. Format the extracted functions
    # together, then execute the exact text that the editor will receive.
    scripts = BUILD / "component-scripts"
    scripts.mkdir(exist_ok=True)
    for cid in cards:
        code, cards[cid]["controls"] = editable_source(component_source(cid), cid)
        (scripts / f"{cid}.py").write_text(code)
    for demo in gallery:
        slug = demo["id"]
        code, demo["controls"] = editable_source(recipe_source(slug), slug)
        (scripts / f"gallery-{slug}.py").write_text(code)
    subprocess.run(["ruff", "format", "--quiet", str(scripts)], check=True)
    for cid, card in cards.items():
        card["_script"] = (scripts / f"{cid}.py").read_text()
        example = run_script(card["_script"], cid)
        if example.to_portable() != examples.build(cid).to_portable():
            raise ValueError(f"{cid}: extracted example differs from card")
        assert example.end is not None
        animated = not card.pop("static", False)
        default_time = (example.start + example.end) / 2 if animated else example.start
        preview_window(card, example, card.get("still", default_time))
        card["animated"] = animated
        card["hold"] = COMPONENT_HOLD if animated else 0
        scenes.append((card, example))
    for demo in gallery:
        slug = demo["id"]
        folder = ASSETS / "previews" / slug
        builder = examples.GALLERY[slug]
        code = (scripts / f"gallery-{slug}.py").read_text()
        example = run_script(code, slug)
        if example.to_portable()!=builder().to_portable():
            raise ValueError(f"{slug}: editable recipe differs from gallery")
        preview_window(demo, example, demo["still"])
        scenes.append((demo, example))
        folder.mkdir()
        filename = slug.replace("-", "_") + ".py"
        as_template = "document" in inspect.signature(builder).parameters
        (folder / filename).write_text(code, encoding="utf-8")
        demo.update(
            source=filename,
            code=code,
            command=f"python {filename}",
        )
        if as_template:
            demo["inputCommand"] = (
                f"python -m kara_templater lyrics.ass build/lyrics.hook --effect {filename}"
            )
    studies = {}
    combined: dict[str, Any] = {"_script": study_source("caption_combination()")}
    scenes.append((combined, run_script(combined["_script"], "combined")))
    with (DOCS/"examples/caption-studies.toml").open("rb") as handle:
        studies_data = tomllib.load(handle)["study"]
    if [item["id"] for item in studies_data] != list(examples.CAPTION_STUDIES):
        raise ValueError("caption study metadata and examples disagree")
    for item in studies_data:
        cid = item["id"]
        param, values, option, choices = examples.CAPTION_STUDIES[cid]
        for part in item["uses"]:
            if cards[part]["kind"] != "primitive":
                raise ValueError(f"{cid}: expected a primitive, got {part}")
            cards[part].setdefault("studies", []).append(cid)
        variants = []
        for i in range(len(values)):
            row = []
            for j in range(len(choices)):
                entry: dict[str, Any] = {}
                entry["_script"] = study_source(f"caption_study({cid!r}, {i}, {j})")
                scenes.append((entry, run_script(entry["_script"], cid)))
                row.append(entry)
            variants.append(row)
        steps = []
        for step in range(5):
            entry = {}
            entry["_script"] = study_source(f"caption_study({cid!r}, step={step})")
            scenes.append((entry, run_script(entry["_script"], cid)))
            steps.append(entry)
        comparison: dict[str, Any] = {"_script": study_source(f"caption_combination(omit={cid!r})")}
        scenes.append((comparison, run_script(comparison["_script"], cid)))
        studies[cid] = {
            **item,
            "comparison": comparison,
            "combined": combined,
            "param": param,
            "values": values,
            "option": option,
            "choices": choices,
            "variants": variants,
            "steps": steps,
        }
    tutorials = {}
    for slug, script in lessons(DOCS):
        example = run_script(script, slug)
        lesson: dict[str, Any] = {"id": slug, "_script": script}
        if slug in ("lesson-scanline", "highlight-dust"):
            controls: list[dict[str, Any]] = [{"key": "sung_color"}, {"key": "reading_color"}]
            lesson["controls"] = controls
            if slug == "lesson-scanline":
                controls.extend(
                    {"key": key, "min": 0.01, "max": 0.5, "step": 0.01, "unit": "em"}
                    for key in ("band_width", "band_softness")
                )
        still = {"wave-sparks": 1.2, "slit-reveal": 0.32, "typewriter": 0.42}
        preview_window(lesson, example, still.get(slug, 2.35))
        tutorials[slug] = lesson
        scenes.append((lesson, example))
    stage_scenes(scenes, runtime, wasm_name)
    (BUILD / "tutorials.json").write_text(json.dumps(tutorials))
    index = {entry["id"]: entry for entry in [*cards.values(), *gallery, *tutorials.values()]}
    if len(index) != len(cards) + len(gallery) + len(tutorials):
        raise ValueError("Duplicate example ID")
    for entry, example in scenes:
        if "id" not in entry:
            entry.update(width=example.width, height=example.height, still=0)
            index[Path(entry["scene"]).stem] = entry
    coverage = {}
    for page in (BUILD / "content").rglob("*.md"):
        ids = re.findall(r'data-(?:example|compare)="([^"]+)"', page.read_text())
        relative = page.relative_to(BUILD / "content").as_posix()
        if ids:
            coverage[relative] = ids
        for slug in ids:
            if slug not in index:
                raise ValueError(f"{page}: unknown example {slug}")
    for relative, ids in coverage.items():
        mirror = relative.removeprefix("zh-cn/") if relative.startswith("zh-cn/") else f"zh-cn/{relative}"
        if coverage.get(mirror) != ids:
            raise ValueError(f"{relative}: live examples differ between languages")
    (BUILD / "live-coverage.json").write_text(json.dumps(coverage, indent=2))
    (ASSETS / "examples.json").write_text(json.dumps({
        slug: {
            **{field: item[field] for field in ("scene", "width", "height", "still")},
            "paper": "id" not in item or slug in {"ink-develop", "azure-sweep"},
        }
        for slug, item in index.items()
    }))
    (BUILD / "caption-studies.json").write_text(json.dumps(studies))
    (BUILD / "components.json").write_text(
        json.dumps({"cards": cards}, ensure_ascii=False)
    )
    (BUILD / "gallery.json").write_text(json.dumps(gallery, ensure_ascii=False))


if __name__ == "__main__":
    main()
