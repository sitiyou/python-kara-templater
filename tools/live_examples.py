"""Extract runnable Python from the catalogue and the bilingual tutorial fences."""

import ast
import inspect
import re
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Any

from examples import component_previews as examples
from kara_templater import Scene


@cache
def declarations() -> list[ast.stmt]:
    return ast.parse(inspect.getsource(examples)).body


def select_branch(nodes: list[ast.stmt], effect: str) -> Iterable[ast.stmt]:
    """Keep the selected branches of the repository's component dispatcher."""
    scope = {
        "effect": effect,
        "cue": effect.removesuffix("-cue") if effect.endswith("-cue") else "",
        "GALLERY": examples.GALLERY,
        "CAPTION_STUDIES": examples.CAPTION_STUDIES,
    }
    for node in nodes:
        if isinstance(node, ast.If):
            names = {n.id for n in ast.walk(node.test) if isinstance(n, ast.Name)}
            if names <= scope.keys():
                condition = eval(
                    compile(ast.Expression(node.test), "<catalogue>", "eval"), scope
                )
                branch = node.body if condition else node.orelse
                selected = list(select_branch(branch, effect))
                yield from selected
                if selected and isinstance(selected[-1], ast.Return):
                    break
                continue
        yield node
        if isinstance(node, ast.Return):
            break


def component_source(effect: str) -> str:
    if effect == "scatter-out":
        effect = "exit-scatter-out"
    dispatcher = ast.parse(inspect.getsource(examples.build)).body[0]
    assert isinstance(dispatcher, ast.FunctionDef)
    dispatcher.body = list(select_branch(dispatcher.body, effect))
    dispatcher.args.args.clear()
    dispatcher.body[:0] = ast.parse(f"effect = {effect!r}").body
    return package(ast.unparse(dispatcher), effect)


@cache
def definitions() -> dict[str, ast.stmt]:
    result = {}
    for node in declarations():
        if isinstance(node, ast.FunctionDef) and node.name != "build":
            result[node.name] = node
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            for target in ast.walk(node):
                if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store):
                    result[target.id] = node
    return result


def references(node: ast.AST) -> set[str]:
    return {
        n.id
        for n in ast.walk(node)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }


def package(body: str, slug: str) -> str:
    """Follow forward references as well as earlier declarations."""
    needed = references(ast.parse(body))
    pending = list(needed)
    used = set()
    while pending:
        definition = definitions().get(pending.pop())
        if definition is None or definition in used:
            continue
        used.add(definition)
        dependencies = references(definition) - needed
        pending.extend(dependencies)
        needed.update(dependencies)
    chunks = []
    for node in declarations():
        if isinstance(node, ast.ImportFrom):
            imports = [n.name for n in node.names if n.name in needed]
            if imports:
                chunks.append(f"from {node.module} import " + ", ".join(imports))
        elif node in used:
            if isinstance(node, ast.FunctionDef):
                chunks.append(inspect.getsource(getattr(examples, node.name)))
            else:
                chunks.append(ast.unparse(node))
    return "\n\n".join([*chunks, body, export_block(slug)])


def export_block(slug: str) -> str:
    return f'if __name__ == "__main__":\n    build().export("{slug}.hook")\n'


def study_source(call: str) -> str:
    return package(f"def build() -> Scene:\n    return {call}", "caption")


def run_script(code: str, slug: str) -> Scene:
    scope: dict[str, Any] = {"__name__": "example"}
    exec(compile(code, slug + ".py", "exec"), scope)
    scene = scope["build"]()
    if not isinstance(scene, Scene):
        raise TypeError(f"{slug}: expected Scene")
    return scene


def lessons(docs: Path) -> Iterable[tuple[str, str]]:
    for slug, page, indices, target in (
        ("lesson-scanline", "lyric-highlights", (0, 1), "scene"),
        ("highlight-dust", "lyric-highlights", (0, 1, 3), "alternate"),
        ("slit-reveal", "effect-recipes", (3,), "scene"),
        ("typewriter", "effect-recipes", (5,), "scene"),
        ("shards", "effect-recipes", (8,), "scene"),
        ("wave-sparks", "custom-animation", (0,), "scene"),
        ("song-layout", "karaoke-design", (0, 1, 2), "scene"),
    ):
        scripts = []
        for root in (docs, docs / "zh-cn"):
            text = (root / "tutorials" / f"{page}.md").read_text()
            blocks = re.findall(r"```python\n(.*?)```", text, re.S)
            lines = [
                line
                for i in indices
                for line in blocks[i].splitlines()
                if ".export(" not in line and not line.startswith("print(")
            ]
            scripts.append("\n".join("    " + line if line else "" for line in lines))
        if scripts[0] != scripts[1]:
            raise ValueError(f"{slug}: tutorial code differs between languages")
        yield (
            slug,
            (
                f"def build():\n{scripts[0]}\n    if {target}.end is None:\n"
                f"        {target}.end = 4\n    return {target}\n\n"
                + export_block(slug)
            ),
        )


# Historical captures can use different footage, lettering or timing.
# Identify these as related experiments rather than reproductions.
MEDIA_EXAMPLES = {
    "lyric-studies.gif": "highlight-utopia",
    "lyric-ornament.gif": "lyric-badge",
    "karaoke-builtins.gif": "scanline-and-glow",
    "lyric-no-sweep.gif": "highlight-no-wipe",
    "slit-reveal.gif": "slit-reveal",
    "karaoke-signals.gif": "cue-placement",
    "word-backgrounds.gif": "word-backplate",
    "gpu-gradient.gif": "gradient-outline-wipe",
    "relative-ruby.png": "sweep-feather",
    "track-themes.png": "song-layout",
    "soft-front-vocal.gif": "highlight-zoom-pulse",
    "highlight-motion.gif": "lyric-highlights",
    "soft-lyric-shadow.jpg": "type-soft-shadow",
    "fontworks-lyric-faces.jpg": "type-family",
}


def add_media_examples(body: str, zh: bool) -> str:
    def expand(match: re.Match[str]) -> str:
        name = match[1]
        if name not in MEDIA_EXAMPLES:
            raise ValueError(f"Missing live example for {name}")
        slug = MEDIA_EXAMPLES[name]
        label = "编辑相关示例" if zh else "Edit a related example"
        return (
            f"{match[0]}\n\n<details><summary>{label} · {slug}</summary>\n"
            f'<kara-example data-example="{slug}"></kara-example></details>'
        )

    return re.sub(
        r"^!\[.*?\]\(.*?/docs-media/examples/assets/([^/)]+)\)$",
        expand,
        body,
        flags=re.M,
    )


# Only promote literals whose value reaches this particular portable scene.
# Several recipes share a dispatcher with inactive branches and replaced styles.
CONTROL_RANGES = {
    "width": (1, 100, 1, "px"),
    "softness": (0, 50, 1, "px"),
    "strength": (0, 1, 0.01, ""),
    "opacity": (0, 1, 0.01, ""),
    "feather": (0, 50, 1, "px"),
    "angle": (0, 60, 1, "°"),
    "rotation": (0, 180, 1, "°"),
    "size": (10, 120, 1, "px"),
    "blur": (0, 20, 0.05, "px"),
    "density": (0.1, 2, 0.05, ""),
    "lifetime": (0.1, 2, 0.01, "s"),
    "spread": (0.1, 2, 0.05, ""),
    "border": (0, 12, 0.1, "px"),
    "spacing": (0, 20, 1, "px"),
    "seed": (0, 100, 1, ""),
    "enter_duration": (0.05, 1.5, 0.01, "s"),
    "exit_duration": (0.05, 1.5, 0.01, "s"),
}


def editable_source(source: str, slug: str) -> tuple[str, list[dict[str, Any]]]:
    tree = ast.parse(source)
    baseline = run_script(source, slug).to_portable()
    controls = []
    declarations = []
    names = set()
    replacements: dict[ast.Constant, str] = {}
    if slug in {"morph-path", "path-function"}:
        edits = 0
        for call in ast.walk(tree):
            if isinstance(call, ast.Call) and ast.unparse(call.func) in {
                "PathDraw",
                "PathMorph",
            }:
                for arg in call.args:
                    if isinstance(arg, ast.Constant) and arg.value == 2.5:
                        replacements[arg] = "demo_finish"
                        edits += 1
        if edits != 2:
            raise ValueError(f"{slug}: expected matching morph and hold times")
        declarations.append(ast.parse("demo_finish = 2.5").body[0])
        controls.append(
            {"key": "demo_finish", "min": 0.5, "max": 2.6, "step": 0.01, "unit": "s"}
        )

    # Keep the demonstrated parameter ahead of shared styling in the five slots.
    primary = slug.removeprefix("sweep-")
    swatch = {
        "sweep-color": "PINK",
        "sweep-front-tint": "GOLD",
        "sweep-ruby": "GOLD",
    }.get(slug)
    primary_color = next(
        (
            stmt.value
            for stmt in tree.body
            if isinstance(stmt, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == swatch for t in stmt.targets)
        ),
        None,
    )
    defaults = {
        node
        for fn in tree.body
        if isinstance(fn, ast.FunctionDef) and fn.name == "sample_track"
        for node in ast.walk(fn)
    }

    def priority(node: ast.AST) -> int:
        if node in defaults:
            return 4
        if isinstance(node, ast.keyword):
            if node.arg == primary:
                return 0
            return 2 if node.arg == "size" else 1
        return 0 if node is primary_color else 3

    for node in sorted(ast.walk(tree), key=priority):
        if isinstance(node, ast.keyword) and node.arg in CONTROL_RANGES:
            name = node.arg
            if (name == "exit_duration" and slug.startswith("entry-")) or (
                name == "enter_duration" and slug.startswith("exit-")
            ):
                continue
            literal = node.value
            if isinstance(literal, ast.IfExp) and name in {
                "enter_duration",
                "exit_duration",
            }:
                literal = (
                    literal.body
                    if slug in {"entry-write", "exit-unwrite"}
                    else literal.orelse
                )
            if (
                not isinstance(literal, ast.Constant)
                or not isinstance(literal.value, int | float)
                or isinstance(literal.value, bool)
            ):
                continue
            low, high, step, unit = CONTROL_RANGES[name]
            if name == "feather":
                if slug == "stipple-dissolve":
                    low, high, step, unit = 0.01, 1, 0.01, "s"
                elif slug in {"variable-blur", "opacity-mask"}:
                    low = 1
            if not low <= literal.value <= high:
                continue
            probe = (
                literal.value + step
                if literal.value + step <= high
                else literal.value - step
            )
            spec = {"min": low, "max": high, "step": step, "unit": unit}
        elif (
            isinstance(node, ast.Call)
            and ast.unparse(node.func) == "Color.hex"
            and node.args
        ):
            literal = node.args[0]
            if not isinstance(literal, ast.Constant) or not re.fullmatch(
                "#[0-9a-fA-F]{6}", str(literal.value)
            ):
                continue
            name = f"tone_{1 + sum(key.startswith('tone_') for key in names)}"
            probe = "#012345"
            spec = {}
        else:
            continue
        if name in names:
            continue
        value = literal.value
        literal.value = probe
        changed = run_script(ast.unparse(tree), slug).to_portable() != baseline
        literal.value = value
        if not changed:
            continue
        names.add(name)
        key = "demo_" + name
        controls.append(dict(key=key, **spec))
        declarations.append(ast.parse(f"{key} = {value!r}").body[0])
        replacements[literal] = key
        if len(controls) == 5:
            break

    class Promote(ast.NodeTransformer):
        def visit_Constant(self, node: ast.Constant) -> ast.expr:
            if node in replacements:
                return ast.Name(id=replacements[node], ctx=ast.Load())
            return node

    Promote().visit(tree)
    if not controls:
        raise ValueError(f"{slug}: missing editable controls")
    start = next(
        i for i, n in enumerate(tree.body) if not isinstance(n, ast.ImportFrom)
    )
    tree.body[start:start] = declarations
    return ast.unparse(tree), controls
