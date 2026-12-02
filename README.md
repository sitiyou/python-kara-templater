# kara-templater

Build animated karaoke scenes in Python, write custom effects in WGSL, and preview them live in a browser.

![Japanese lyrics and their readings fill with gold as the highlight sweeps across each syllable](docs/examples/assets/chorus-hook.gif)

[Documentation overview](docs/README.md) · [Quickstart](docs/getting-started.md) · [Core concepts](docs/concepts.md) · [Example scripts](docs/examples/README.md) · [API reference](docs/reference/README.md) · [简体中文文档](docs/zh-cn/README.md)

## What it does

`kara-templater` reads timed ASS lyrics (`\k` tags, ruby readings, and cues), shapes font glyphs and lets you author reusable karaoke templates in Python. Its Rust engine also runs in the browser. JavaScript can compile timed lyrics and font bytes directly or load an entire scene saved from Python. [Compile in a browser](docs/output/hook.md#compile-in-a-browser)

In Python, a template follows these four stages.

1. **`Document`** holds your script resolution (`PlayRes`), styles, and timed lyric lines.
2. **`Track`** selects a vocal part (such as lead or harmony), places rows or columns, and applies built-in or custom effects.
3. **`Scene`** collects the measured lyric lines and any extra text, shapes, or groups into one renderable composition.
4. **Preview or export** compiles WGSL materials to GLSL with Naga. Try a real-time Wasm preview in the [effect gallery](https://sitiyou.github.io/python-kara-templater/gallery/), package the shader and its textures for mpv or FFmpeg, or export renderer resources for your own player.

## Quick install and first export

Use Python 3.12 or newer. Install a prebuilt wheel inside a virtual environment — it includes both the desktop engine and the WebAssembly bundle:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install kara-templater
```

Save your timed ASS lyrics as `song.ass`, or download the [sample lyrics](examples/karaoke.ass) under that name. Run the preset in the same directory.

```sh
kara-templater song.ass karaoke.hook
```

Or build a `Scene` in Python to control colors, placement, ruby readings, and animations:

```python
from kara_templater import (
    Color, Document, LyricSegment, LyricSource, LyricUnit, Scene, Track, WipeHighlight,
)

line = LyricSource("lead-1", 0, 3, "星に届け", (
    LyricUnit(0, 1, (LyricSegment(0, 0.9, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(0.9, 1.35),)),
    LyricUnit(2, 4, (LyricSegment(1.35, 3, "とどけ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)

lead = Track(source=song, font="Noto Sans CJK JP", size=72, color=Color.hex("#281c26"),
             highlight=WipeHighlight(color=Color.hex("#FFE09A"), reading_units=True))
Scene(width=song.width, height=song.height).add(lead).export("chorus.hook")
```

The exported `.hook` can play over video in mpv or be rendered into a video with FFmpeg. See the [Quickstart](docs/getting-started.md) and [Preview and export](docs/output/README.md).

## Explore the docs

- **Start here**: [Overview](docs/README.md) · [Quickstart](docs/getting-started.md) · [Core concepts](docs/concepts.md) · [Example scripts](docs/examples/README.md)
- **Learn by building**: [Tutorials](docs/tutorials/README.md) · [Design a song layout](docs/tutorials/karaoke-design.md) · [Effect recipes](docs/tutorials/effect-recipes.md)
- **Task guides & reference**: [Guides](docs/guides/README.md) · [Command line](docs/guides/cli.md) · [Preview and export](docs/output/README.md) · [API reference](docs/reference/README.md) · [Template authoring skill](skills/kara-templater/SKILL.md)
- **中文文档**：从[简体中文文档概览](docs/zh-cn/README.md)开始阅读完整中文用户教程与指南，开发者请见[中文开发指南](docs/zh-cn/contributing/README.md)。

[Developer guide](docs/contributing/README.md) · [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY.md)
