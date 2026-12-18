"""Generate both component tables from the same catalogue as the preview site."""

import tomllib
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs"
GROUPS = {
    "entry": ("Entry", "入场"),
    "exit": ("Exit", "退场"),
    "highlight": ("Highlight", "走字与高亮"),
    "sweep": ("Sweep", "走字前沿与扫描线"),
    "post": ("Post-sweep effects", "扫后效果"),
    "particles": ("Particles and echoes", "粒子与残影"),
    "cues": ("Cues", "倒数提示"),
    "typography": ("Typography", "字体与字形样式"),
    "paint": ("Paint", "色彩与材质"),
    "layout": ("Layout", "歌词排版"),
    "motion": ("Motion", "动画与轨迹"),
    "geometry": ("Geometry", "路径与遮罩"),
}


def load_catalog() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Index component cards and their gallery uses in source order."""
    with (DOCS / "examples/components.toml").open("rb") as source:
        components = tomllib.load(source)["component"]
    with (DOCS / "examples/gallery.toml").open("rb") as source:
        gallery = tomllib.load(source)["demo"]
    cards = {}
    for card in components:
        cid = card["id"]
        if cid in cards or card["group"] not in GROUPS:
            raise ValueError(f"{cid}: duplicate component ID or unknown group")
        if card.get("kind") not in {"primitive", "preset", "example"}:
            raise ValueError(f"{cid}: select primitive, preset or example")
        cards[cid] = dict(card, galleries=[])
    for cid, card in cards.items():
        for part in card.get("uses", []):
            if (
                card["kind"] == "primitive"
                or cards.get(part, {}).get("kind") != "primitive"
            ):
                raise ValueError(
                    f"{cid}: expected an example or preset referencing a primitive, got {part}"
                )
    for demo in gallery:
        if demo["id"] in cards:
            raise ValueError(f"{demo['id']}: keep complete recipes in the gallery")
        for cid in demo["components"]:
            if cid not in cards:
                raise ValueError(f"{demo['id']}: unknown component {cid}")
            cards[cid]["galleries"].append(demo["id"])
    return cards, gallery


def render_coverage() -> dict[Path, str]:
    """Render card IDs, API links and recipe IDs in English and Chinese."""
    cards, _ = load_catalog()
    pages = {}
    for zh in (False, True):
        root = DOCS / "zh-cn" if zh else DOCS
        ref = "../../reference" if zh else "../reference"
        lines = [
            "# 组件预览与画廊搭配"
            if zh
            else "# Component previews and gallery combinations",
            "",
            "按组件 ID 预览单个动作，或运行同一行的画廊配方，观察这个动作如何配合其他图层。"
            if zh
            else "Preview one component by ID or run a recipe in the same row to see how it works with other layers.",
            "",
            "## 对比单个组件" if zh else "## Compare one component",
            "",
            "```sh",
            "python -m examples.component_previews entry-fold build/fold.hook",
            "python -m examples.component_previews oblique-fold build/oblique.hook",
            "```",
            "",
            "把命令中的 ID 换成下表的组件或配方 ID。可在[示例索引](README.md)按视觉目标选择对照。"
            if zh
            else "Substitute a component or recipe ID below. Use the [visual index](README.md) to choose a comparison.",
        ]
        for group, headings in GROUPS.items():
            lines.extend(
                [
                    "",
                    f"## {headings[zh]}",
                    "",
                    "| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |"
                    if zh
                    else "| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |",
                    "| --- | --- | --- | --- | --- |",
                ]
            )
            for card in cards.values():
                if card["group"] != group:
                    continue
                title = card["zh" if zh else "title"]
                page, anchor = card["reference"].split("#")
                api = card["api"].replace("|", r"\|")
                link = f"[`{api}`]({ref}/{page}.md#{anchor})"
                recipes = ("、" if zh else ", ").join(
                    f"`{slug}`" for slug in card["galleries"]
                )
                level = {
                    "primitive": ("Primitive", "基础能力"),
                    "preset": ("Preset", "效果预设"),
                    "example": ("Example", "用法示例"),
                }[card["kind"]][zh]
                parts = ("、" if zh else ", ").join(
                    f"`{pid}`" for pid in card.get("uses", [])
                )
                lines.append(
                    f"| {level} | {title} `{card['id']}` | {link} | {parts or '—'} | {recipes or '—'} |"
                )
        pages[root / "examples/component-coverage.md"] = "\n".join(lines) + "\n"
    return pages


if __name__ == "__main__":
    for path, content in render_coverage().items():
        path.write_text(content, encoding="utf-8")
