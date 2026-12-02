"""Check the built documentation site's local links, bilingual routes, and previews."""

import json
import os
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from tools.build_docs_site import BUILD, DOCS, document_path

BODY_BLOCKS = {"blockquote", "dd", "li", "p", "pre", "td"}


class Page(HTMLParser):
    def __init__(self, file: Path) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.links: set[str] = set()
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
        for name, value in attrs:
            if not value:
                continue
            if name == "id":
                self.ids.add(value)
            if (
                (tag in {"a", "link"} and name == "href")
                or name == "src"
                or (tag == "video" and name == "data-src")
            ):
                self.links.add(value)

    def handle_endtag(self, tag: str) -> None:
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

    # Retired API types may live only in the archive. Guide bookmarks still
    # need a current article even if the corresponding source is deleted.
    for locale in (dist, dist / "zh-cn"):
        archive = locale / "v1"
        for chapter in archive.rglob("index.html"):
            route = chapter.relative_to(archive)
            if route.parts[0] == "reference":
                continue
            current = (
                locale / "guide" if route == Path("index.html") else locale
            ) / route
            if current not in pages or not pages[current].has_body:
                errors.append(
                    f"{current.relative_to(dist)}: missing current version of archived guide"
                )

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


def check_card(folder: Path, *, animated: bool = True) -> None:
    if animated:
        with (folder / "card.mp4").open("rb") as video:
            if video.read(8)[4:] != b"ftyp":
                raise ValueError(f"{folder.name}: invalid MP4 preview")
    with (folder / "card.jpg").open("rb") as poster:
        if poster.read(2) != b"\xff\xd8":
            raise ValueError(f"{folder.name}: invalid JPEG poster")


def check_previews(dist: Path, prefix: str) -> int:
    entries = json.loads((BUILD / "gallery.json").read_text(encoding="utf-8"))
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
        if listed != recipes:
            raise ValueError(f"{gallery_path}: wrong combinations: {listed ^ recipes}")
    for entry in entries:
        slug = entry["id"]
        if slug in recipes:
            ids = entry["components"]
            if len(ids) < 2 or len(ids) != len(set(ids)) or set(ids) - card_ids:
                raise ValueError(
                    f"{slug}: expected at least two distinct component cards"
                )
        folder = dist / "previews" / slug
        check_card(folder)
        source = folder / entry["source"]
        if source.read_text(encoding="utf-8") != entry["code"]:
            raise ValueError(f"{slug}: downloadable script differs from displayed code")
        if not (dist / "gallery" / slug / "index.html").is_file():
            raise ValueError(f"{slug}: missing English example page")
        if not (dist / "zh-cn" / "gallery" / slug / "index.html").is_file():
            raise ValueError(f"{slug}: missing Chinese example page")
        manifest = json.loads((folder / "scene.json").read_text())
        runtime = (folder / manifest["runtime"]).resolve()
        if (
            not runtime.is_relative_to(dist)
            or not (runtime / "kara_core.wasm").is_file()
        ):
            raise ValueError(f"{slug}: missing static Wasm compiler")
        if not manifest["scene"]["draws"] or not entry.get("zh-cn", {}).get("title"):
            raise ValueError(f"{slug}: missing scene or translation")
        for name in manifest["fonts"]:
            if not (runtime / "fonts" / name).is_file():
                raise ValueError(f"{slug}: missing font {name}")
    return len(entries)


def check_components(dist: Path) -> int:
    catalog = json.loads((BUILD / "components.json").read_text(encoding="utf-8"))
    entries = catalog["cards"].values()
    if not entries:
        raise ValueError("The component library has no entries")
    for locale in (Path(), Path("zh-cn")):
        page = Page(dist / locale / "components/index.html")
        for entry in entries:
            if entry["id"] not in page.ids:
                raise ValueError(f"{locale / 'components'}: missing #{entry['id']}")
    for entry in entries:
        check_card(
            (dist / entry["poster"]).parent,
            animated="video" in entry,
        )
    return len(entries)


def main() -> None:
    path = os.environ.get("DOCS_BASE", "").strip("/")
    prefix = f"/{path}" if path else ""
    dist = BUILD / "dist"
    pages, errors = check_links(dist, prefix)
    previews = check_previews(dist, prefix)
    components = check_components(dist)
    if errors:
        raise SystemExit("\n".join(errors))
    print(
        f"{pages} pages, {previews} runnable previews and {components} component cards checked"
    )


if __name__ == "__main__":
    main()
