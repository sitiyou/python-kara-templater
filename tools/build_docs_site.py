"""Compile the bilingual catalogue examples and render their preview cards."""

import ast
import hashlib
import inspect
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from fontTools import subset
from fontTools.ttLib import TTFont

from examples import component_previews as examples
from kara_templater import Scene

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
BUILD = ROOT / "build/docs-site"
ASSETS = BUILD / "assets"
CACHE = BUILD / "card-cache"
SOURCE = Path(examples.__file__)
SIZE = f"{examples.WIDTH}x{examples.HEIGHT}"
FPS = 30
COMPONENT_HOLD_FRAMES = round(0.25 * FPS)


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
        destination.write_text(
            "\n".join(frontmatter_lines) + staged_body, encoding="utf-8"
        )
    shutil.copytree(
        DOCS / "examples" / "assets",
        stage / "assets/docs-media/examples/assets",
        dirs_exist_ok=True,
    )
    shutil.copyfile(ROOT / "site" / "favicon.png", stage / "assets/favicon.png")


def render(
    effect: str,
    scene: Scene,
    still: float,
    *,
    animated: bool = True,
    hold_frames: int = 0,
) -> Path:
    if scene.end is None or not scene.start <= still < scene.end:
        raise ValueError(f"{effect}: poster time {still} outside the preview window")
    start = scene.start if animated else still
    end = scene.end if animated else still + 1 / FPS
    with scene.prepare() as prepared:
        # FFmpeg's libplacebo can use the Hook's frame-number fallback.
        hook = prepared.export_hook(start=start, end=end, fps=FPS)
        settings = f"{SIZE}/{FPS}/{start}/{end}/{still}/{animated}/4"
        if hold_frames:
            settings += f"/hold={hold_frames}"
        key = hashlib.sha256(hook + settings.encode()).hexdigest()
        cache = CACHE / key
        if cache.exists():
            return cache
        print(f"Rendering {effect}", flush=True)
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            work = Path(tmp)
            folder = work / "resources"
            folder.mkdir()
            (work / "scene.hook").write_bytes(hook)
            ffmpeg = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
            output = (
                [
                    "-c:v",
                    "libx264",
                    "-threads",
                    "2",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(folder / "card.mp4"),
                ]
                if animated
                else ["-frames:v", "1", "-q:v", "2", str(folder / "card.jpg")]
            )
            filters = (
                # Use scene time in the shader and local time in the resulting MP4.
                f"settb=AVTB,setpts=PTS+round({start}/TB),format=rgba,hwupload,"
                "libplacebo=custom_shader_path=scene.hook:format=rgba,"
                "hwdownload,format=rgba,setpts=PTS-STARTPTS"
            )
            if hold_frames:
                filters += f",tpad=start={hold_frames}:stop={hold_frames}:start_mode=clone:stop_mode=clone"
            subprocess.run(
                [
                    *ffmpeg,
                    "-init_hw_device",
                    "vulkan=vk",
                    "-filter_hw_device",
                    "vk",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=c=0x172032:s={SIZE}:r={FPS}:d={end - start:.6f}",
                    "-vf",
                    filters,
                    *output,
                ],
                cwd=work,
                check=True,
            )
            if animated:
                subprocess.run(
                    [
                        *ffmpeg,
                        "-ss",
                        f"{still - start + hold_frames / FPS:.6f}",
                        "-i",
                        str(folder / "card.mp4"),
                        "-frames:v",
                        "1",
                        "-q:v",
                        "2",
                        str(folder / "card.jpg"),
                    ],
                    check=True,
                )
            folder.rename(cache)
    return cache


def recipe_source(slug: str, *, as_template: bool = False) -> str:
    """Package the actual preview builder as a standalone, editable example."""
    recipe = examples.GALLERY[slug]
    body = inspect.getsource(recipe)
    for helper in (examples.lettering_sample, examples.sample_track, examples.sample_line):
        names = {node.id for node in ast.walk(ast.parse(body)) if isinstance(node, ast.Name)}
        if helper.__name__ in names:
            body = inspect.getsource(helper) + "\n\n" + body
    if as_template:
        body += f"\n\nbuild = {recipe.__name__}\n"
    body += f'\n\nif __name__ == "__main__":\n    {recipe.__name__}().export("build/{slug}.hook")\n'
    # Retain declarations from the original example, including transitive colour constants.
    names = {n.id for n in ast.walk(ast.parse(body)) if isinstance(n, ast.Name)}
    declarations = []
    for node in reversed(ast.parse(SOURCE.read_text()).body):
        if isinstance(node, ast.Assign):
            targets = {
                n.id
                for target in node.targets
                for n in ast.walk(target)
                if isinstance(n, ast.Name)
            }
            if names & targets:
                declarations.append(ast.unparse(node))
                names.update(
                    n.id for n in ast.walk(node.value) if isinstance(n, ast.Name)
                )
        elif isinstance(node, ast.ImportFrom):
            imports = [n.name for n in node.names if n.name in names]
            if imports:
                declarations.append(f"from {node.module} import " + ", ".join(imports))
    return "\n".join(reversed(declarations)) + "\n\n\n" + body.lstrip()


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    for directory in (BUILD / "content", ASSETS):
        if directory.exists():
            shutil.rmtree(directory)
    stage_docs(
        BUILD,
        os.environ.get("DOCS_BASE", "").rstrip("/"),
        os.environ.get("GITHUB_SHA", "main"),
    )
    with (DOCS / "examples/gallery.toml").open("rb") as f:
        gallery = tomllib.load(f)["demo"]
    with (DOCS / "examples/components.toml").open("rb") as f:
        components = tomllib.load(f)["component"]
    for key in ("previews", "component-previews"):
        (ASSETS / key).mkdir()
    shutil.copyfile(SOURCE, ASSETS / "component-previews" / SOURCE.name)
    runtime = ASSETS / "runtime"
    runtime.mkdir(exist_ok=True)
    for name in (
        "wrapper.mjs",
        "kara_core.wasm",
        "LICENSE",
        "core-licenses.txt",
        "wgsl-licenses.txt",
    ):
        shutil.copyfile(ROOT / "build/wasm" / name, runtime / name)
    fonts = runtime / "fonts"
    fonts.mkdir()
    shutil.copyfile(ROOT / "tests/fonts/LICENSE", fonts / "DejaVu-LICENSE.txt")
    for name in ("Noto-OFL.txt", "ZenMaruGothic-OFL.txt"):
        shutil.copyfile(ROOT / "site/public-licenses" / name, fonts / name)
    font_files: dict[tuple[str, int, str], str] = {}

    def stage_scene(example: Scene, dest: Path) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        scene, faces = example.export_portable()
        # A printable ASCII base covers Latin labels and generated cue numbers.
        # Include every non-ASCII character in the scene, including ruby readings.
        scene_chars = set(json.dumps(scene, ensure_ascii=False)) if faces else set()
        charset = "".join(sorted(scene_chars.union(map(chr, range(32, 127)))))
        paths = []
        for face in faces:
            key = hashlib.sha256(face.data).hexdigest(), face.index, charset
            if key not in font_files:
                font = TTFont(
                    io.BytesIO(face.data), fontNumber=face.index, recalcTimestamp=False
                )
                subsetter = subset.Subsetter()
                subsetter.populate(text=charset)
                subsetter.subset(font)
                chars_id = hashlib.sha256(charset.encode()).hexdigest()[:12]
                name = f"gallery-{key[0][:16]}-{face.index}-{chars_id}.otf"
                for record in font["name"].names:
                    if record.nameID in (1, 3, 4, 6, 16):
                        record.string = ("GallerySubset-" + key[0][:8]).encode(
                            record.getEncoding()
                        )
                font.save(fonts / name)
                font_files[key] = name
            paths.append(font_files[key])
        (dest / "scene.json").write_text(
            json.dumps(
                {
                    "scene": scene,
                    "fonts": paths,
                    "runtime": os.path.relpath(runtime, dest) + "/",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    cards = {}
    for card in components:
        cid = card["id"]
        example = examples.build(cid)
        assert example.end is not None
        # Outgoing glyphs are clearest early in the fade or scatter.
        fraction = 0.22 if card["group"] == "exit" or cid == "scatter-out" else 0.5
        still = card.get(
            "still", example.start + fraction * (example.end - example.start)
        )
        if card["group"] == "typography":
            still = example.start
        animated = (
            card["group"] != "typography"
            and not cid.startswith("cue-icon-")
            and cid != "extrusion"
        )
        media = render(
            cid,
            example,
            still,
            animated=animated,
            hold_frames=COMPONENT_HOLD_FRAMES if animated else 0,
        )
        directory = Path("component-previews") / cid
        dest = ASSETS / directory
        shutil.copytree(media, dest)
        card["poster"] = str(directory / "card.jpg")
        if animated:
            card["video"] = str(directory / "card.mp4")
        if cid in {
            "shader-paint",
            "sweep-width",
            "sweep-softness",
            "sweep-strength",
            "sweep-color",
        }:
            stage_scene(example, dest / "live")
            card["live"] = {
                "width": examples.WIDTH,
                "height": examples.HEIGHT,
                "still": still - example.start,
            }
        cards[cid] = card
    for demo in gallery:
        slug = demo["id"]
        folder = ASSETS / "previews" / slug
        builder = examples.GALLERY[slug]
        example = builder()
        media = render(slug, example, demo["still"])
        stage_scene(example, folder)
        for name in ("card.jpg", "card.mp4"):
            shutil.copyfile(media / name, folder / name)
        filename = slug.replace("-", "_") + ".py"
        as_template = "document" in inspect.signature(builder).parameters
        code = recipe_source(slug, as_template=as_template)
        (folder / filename).write_text(code, encoding="utf-8")
        demo.update(
            width=examples.WIDTH,
            height=examples.HEIGHT,
            source=filename,
            code=code,
            command=f"python {filename}",
        )
        if as_template:
            demo["inputCommand"] = (
                f"python -m kara_templater lyrics.ass build/lyrics.hook --effect {filename}"
            )
        for cid in demo["components"]:
            cards[cid].setdefault("gallery", slug)
    (BUILD / "components.json").write_text(
        json.dumps({"cards": cards}, ensure_ascii=False)
    )
    (BUILD / "gallery.json").write_text(json.dumps(gallery, ensure_ascii=False))


if __name__ == "__main__":
    main()
