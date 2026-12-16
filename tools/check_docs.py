"""Verify Markdown documentation links, bilingual parity, and API reference freshness."""

from __future__ import annotations

import re
import tomllib
from collections import Counter
from pathlib import Path

from tools.generate_reference import REF_DIR, render_pages

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")


def _check_links(md_files: list[Path]) -> list[str]:
    errors: list[str] = []
    for path in md_files:
        text = path.read_text(encoding="utf-8")
        for match in LINK_RE.finditer(text):
            target = match.group(1).strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            resolved = (path.parent / target).resolve()
            if not resolved.exists():
                errors.append(f"{path.relative_to(ROOT)}: broken link -> {target}")
    return errors


def _check_bilingual_parity() -> list[str]:
    en_pages = {
        p.relative_to(DOCS).as_posix()
        for p in DOCS.rglob("*.md")
        if not p.is_relative_to(DOCS / "zh-cn") and not p.is_relative_to(REF_DIR)
    }
    zh_dir = DOCS / "zh-cn"
    zh_pages = {p.relative_to(zh_dir).as_posix() for p in zh_dir.rglob("*.md")}
    errors: list[str] = []
    for missing in sorted(en_pages - zh_pages):
        errors.append(f"docs/zh-cn/{missing}: missing Chinese translation")
    for extra in sorted(zh_pages - en_pages):
        errors.append(f"docs/{extra}: missing English counterpart")
    return errors


def _check_component_titles() -> list[str]:
    with (DOCS / "examples/components.toml").open("rb") as source:
        cards = tomllib.load(source)["component"]
    errors = []
    for root, key in ((DOCS, "title"), (DOCS / "zh-cn", "zh")):
        page = root / "examples/component-coverage.md"
        titles = Counter(
            line.split(" | ", 1)[0].removeprefix("| ")
            for line in page.read_text(encoding="utf-8").splitlines()
            if line.startswith("| ") and " | [`" in line
        )
        expected = Counter(card[key] for card in cards)
        if titles != expected:
            errors.append(
                f"{page.relative_to(ROOT)}: missing {dict(expected - titles)}, "
                f"extra {dict(titles - expected)}"
            )
    return errors


def _check_reference_freshness() -> list[str]:
    errors: list[str] = []
    expected = render_pages()
    for filename, content in expected.items():
        path = REF_DIR / filename
        if not path.is_file() or path.read_text(encoding="utf-8") != content:
            errors.append(f"docs/reference/{filename}: regenerate API reference")
    return errors


def main() -> int:
    md_files = sorted([
        ROOT / "README.md",
        ROOT / "THIRD_PARTY.md",
        *DOCS.rglob("*.md"),
        *ROOT.glob("skills/*/SKILL.md"),
        ROOT / "vendor/runtime-licenses/README.md",
    ])
    errors = [
        *_check_links(md_files),
        *_check_bilingual_parity(),
        *_check_component_titles(),
        *_check_reference_freshness(),
    ]
    if errors:
        for err in errors:
            print(err)
        return 1
    print(f"{len(md_files)} Markdown pages: links, bilingual parity, component titles and API reference verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
