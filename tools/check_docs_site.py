"""Check the built documentation site's local links, bilingual routes, and previews."""

import json
import os
import re
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

from tools.build_docs_site import BUILD, DOCS, document_path, validate_related
from tools.live_examples import run_script

BODY_BLOCKS = {"blockquote", "dd", "li", "p", "pre", "td"}


class Page(HTMLParser):
    def __init__(self, file: Path) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.links: set[str] = set()
        self.card_scenes: list[str] = []
        self.component_groups: dict[str, list[str]] = {}
        self.active_group: list[str] | None = None
        self.component: str | None = None
        self.gallery_links: dict[str, list[str]] = {}
        self.search: dict[str, str] = {}
        self.has_body = False
        self.has_native_select = False
        self.markdown_depth = 0
        self.body_depth = 0
        self.feed(file.read_text(encoding="utf-8"))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "select":
            self.has_native_select = True
        if tag == "div":
            classes = (dict(attrs).get("class") or "").split()
            if self.markdown_depth or "sl-markdown-content" in classes:
                self.markdown_depth += 1
        if self.markdown_depth and tag in BODY_BLOCKS:
            self.body_depth += 1
        attributes = dict(attrs)
        if tag == "section" and "component-section" in (attributes.get("class") or "").split():
            group = attributes.get("aria-labelledby")
            if not group or group in self.component_groups:
                raise ValueError(f"Missing or duplicate component group: {group}")
            self.active_group = []
            self.component_groups[group] = self.active_group
        if tag == "article" and (cid := attributes.get("id")):
            if self.active_group is not None:
                self.active_group.append(cid)
            self.component = cid
            self.gallery_links[cid] = []
            self.search[cid] = attributes.get("data-search") or ""
        if self.component and tag == "a" and "component-example" in (attributes.get("class") or "").split():
            self.gallery_links[self.component].append(attributes.get("href") or "")
        if scene := attributes.get("data-scene"):
            self.card_scenes.append(scene)
        for name, value in attrs:
            if not value:
                continue
            if name == "id":
                self.ids.add(value)
            if (
                (tag in {"a", "link"} and name == "href")
                or name == "src"
                or name in {"data-scene", "data-resources", "data-switch-resources"}
            ):
                self.links.add(value)

    def handle_endtag(self, tag: str) -> None:
        if tag == "section":
            self.active_group = None
        if tag == "article":
            self.component = None
        if self.markdown_depth and tag in BODY_BLOCKS:
            self.body_depth -= 1
        if tag == "div" and self.markdown_depth:
            self.markdown_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.markdown_depth and self.body_depth and data.strip():
            self.has_body = True


def check_links(dist: Path, prefix: str) -> tuple[int, list[str]]:
    pages = {path: Page(path) for path in sorted(dist.rglob("*.html"))}
    errors: list[str] = []
    for source in sorted(DOCS.rglob("*.md")):
        relative = document_path(source)
        route = (
            relative.parent if relative.name == "index.md" else relative.with_suffix("")
        )
        destination = dist / route / "index.html"
        if destination not in pages:
            errors.append(f"{source.relative_to(DOCS)}: missing rendered page")
        elif not pages[destination].has_body:
            errors.append(f"{source.relative_to(DOCS)}: no rendered Markdown body")

    for required in (
        dist / "index.html",
        dist / "zh-cn" / "index.html",
        dist / "gallery" / "index.html",
        dist / "zh-cn" / "gallery" / "index.html",
    ):
        if required not in pages:
            errors.append(f"{required.relative_to(dist)}: missing required site page")

    for path, page in pages.items():
        relative = path.relative_to(dist)
        if page.has_native_select:
            errors.append(f"{relative}: native select bypasses the site dropdown")
        page_url = f"{prefix}/{relative.as_posix().removesuffix('index.html')}"
        for target in sorted(page.links):
            href = urlsplit(urljoin(page_url, target))
            if href.scheme or href.netloc:
                continue
            if not href.path.startswith(f"{prefix}/"):
                errors.append(f"{relative}: outside of site base {target}")
                continue
            destination = dist / unquote(href.path.removeprefix(f"{prefix}/"))
            if destination.is_dir():
                destination /= "index.html"
            if not destination.is_file():
                errors.append(f"{relative}: missing {target}")
            elif (
                href.fragment
                and destination in pages
                and unquote(href.fragment) not in pages[destination].ids
            ):
                errors.append(f"{relative}: missing anchor {target}")
    return len(pages), errors


def check_scene(dist: Path, entry: dict[str, Any]) -> None:
    path = dist / entry["scene"]
    manifest = json.loads(path.read_text(encoding="utf-8"))
    source = (path.parent / manifest["script"]).read_text(encoding="utf-8")
    if not manifest["controls"]:
        raise ValueError(f"{entry['id']}: missing controls")
    for spec in manifest["controls"]:
        key = spec["key"]
        assignment = re.compile(rf"^{re.escape(key)} = (.+)$", re.M)
        values = assignment.findall(source)
        if len(values) != 1:
            raise ValueError(f"{entry['id']}: expected one assignment to {key}")
        if "step" in spec:
            low, high, step = (Decimal(str(spec[k])) for k in ("min", "max", "step"))
            default = Decimal(values[0])
            if not low <= default <= high or (default - low) % step:
                raise ValueError(f"{entry['id']}: invalid slider default for {key}")
            probes = [str(low), str(high)]
        else:
            probes = ['"#123456"']
        for value in probes:
            edited = assignment.sub(f"{key} = {value}", source)
            run_script(edited, entry["id"]).to_portable()
    runtime = (path.parent / manifest["runtime"]).resolve()
    if not runtime.is_relative_to(dist) or not (runtime / manifest["wasm"]).is_file():
        raise ValueError(f"{entry['id']}: missing static Wasm compiler")
    scene = manifest["scene"]
    if not scene["draws"] or not 0 <= entry["still"] < scene["end"] - scene["start"]:
        raise ValueError(f"{entry['id']}: missing draws or invalid still time")
    for name in manifest["fonts"]:
        if not (runtime / "fonts" / name).is_file():
            raise ValueError(f"{entry['id']}: missing font {name}")


def check_previews(dist: Path, prefix: str) -> int:
    entries = json.loads((BUILD / "gallery.json").read_text(encoding="utf-8"))
    validate_related(entries)
    recipes = {entry["id"] for entry in entries if "components" in entry}
    if not recipes:
        raise ValueError("The effect gallery has no combinations")
    card_ids = json.loads((BUILD / "components.json").read_text(encoding="utf-8"))[
        "cards"
    ].keys()
    for locale in ("", "/zh-cn"):
        gallery_path = f"{prefix}{locale}/gallery/"
        page = Page(dist / locale.lstrip("/") / "gallery/index.html")
        listed = {
            href.removeprefix(gallery_path).strip("/")
            for href in page.links
            if href.startswith(gallery_path) and href != gallery_path
        }
        expected = [f"{prefix}/{entry['scene']}" for entry in entries if entry["id"] in recipes]
        if page.card_scenes != expected:
            raise ValueError(f"{gallery_path}: wrong card scenes")
        if listed != recipes:
            raise ValueError(f"{gallery_path}: wrong combinations: {listed ^ recipes}")
        for entry in entries:
            slug = entry["id"]
            path = dist / locale.lstrip("/") / "gallery" / slug / "index.html"
            if not path.is_file():
                raise ValueError(f"{gallery_path}{slug}: missing example page")
            detail = Page(path)
            expected_links = {f"{gallery_path}{other}/" for other in entry["related"]}
            if not expected_links <= detail.links:
                raise ValueError(f"{gallery_path}{slug}: missing related links")
    for entry in entries:
        slug = entry["id"]
        if slug in recipes:
            ids = entry["components"]
            if len(ids) < 2 or len(ids) != len(set(ids)) or set(ids) - card_ids:
                raise ValueError(
                    f"{slug}: expected at least two distinct component cards"
                )
        folder = dist / "previews" / slug
        check_scene(dist, entry)
        source = folder / entry["source"]
        if source.read_text(encoding="utf-8") != entry["code"]:
            raise ValueError(f"{slug}: downloadable script differs from displayed code")
        if not entry.get("zh-cn", {}).get("title"):
            raise ValueError(f"{slug}: missing translation")
    return len(entries)


def check_components(dist: Path, prefix: str) -> int:
    catalog = json.loads((BUILD / "components.json").read_text(encoding="utf-8"))
    entries = catalog["cards"].values()
    if not entries:
        raise ValueError("The component library has no entries")
    gallery = json.loads((BUILD / "gallery.json").read_text(encoding="utf-8"))
    for locale in ("", "/zh-cn"):
        page = Page(dist / locale.lstrip("/") / "components/index.html")
        expected_groups: dict[str, list[str]] = {}
        for entry in entries:
            expected_groups.setdefault(entry["group"], []).append(entry["id"])
        if page.component_groups != expected_groups:
            raise ValueError(f"{locale}/components/: expected one section per effect category")
        for entry in entries:
            cid = entry["id"]
            ids = [demo["id"] for demo in gallery if cid in demo["components"]]
            links = [f"{prefix}{locale}/gallery/{slug}/" for slug in ids]
            if entry["galleries"] != ids or page.gallery_links.get(cid) != links:
                raise ValueError(f"{locale}/components/#{cid}: wrong gallery links")
            terms = [entry.get(k) for k in ("title", "zh", "api", "details", "zh_details")]
            terms.extend(entry.get("aliases", []))
            if any(term and term not in page.search[cid] for term in terms):
                raise ValueError(f"{locale}/components/#{cid}: incomplete search terms")
        if sorted(page.card_scenes) != sorted(f"{prefix}/{entry['scene']}" for entry in entries):
            raise ValueError(f"{locale}/components/: wrong card scenes")
    for entry in entries:
        check_scene(dist, entry)
    return len(entries)


def main() -> None:
    path = os.environ.get("DOCS_BASE", "").strip("/")
    prefix = f"/{path}" if path else ""
    dist = BUILD / "dist"
    pages, errors = check_links(dist, prefix)
    previews = check_previews(dist, prefix)
    components = check_components(dist, prefix)
    if any(dist.glob("**/card*.mp4")) or any(dist.glob("**/card*.jpg")):
        errors.append("Unexpected pre-rendered card media")
    if errors:
        raise SystemExit("\n".join(errors))
    print(
        f"{pages} pages, {previews} runnable previews and {components} component cards checked"
    )


if __name__ == "__main__":
    main()
