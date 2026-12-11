# kara-templater

Build animated karaoke scenes in Python, write custom effects in WGSL, and preview them live in a browser.

[Documentation](https://sitiyou.github.io/python-kara-templater/) · [Quickstart](https://sitiyou.github.io/python-kara-templater/getting-started/) · [Live effect gallery](https://sitiyou.github.io/python-kara-templater/gallery/) · [简体中文](https://sitiyou.github.io/python-kara-templater/zh-cn/)

![Three diamonds count in before a gold and iridescent highlight sweeps across Japanese lyrics and their readings](assets/readme-showcase.webp)

[Showcase source](examples/readme_showcase.py)

## What it does

`kara-templater` reads timed ASS lyrics (`\k` tags, ruby readings, and cues), shapes font glyphs and lets you author reusable karaoke templates in Python. Its Rust engine also runs in the browser. JavaScript can compile timed lyrics and font bytes directly or load an entire scene saved from Python. [Compile in a browser](https://sitiyou.github.io/python-kara-templater/output/hook/#compile-in-a-browser)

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
song = Document.from_lyrics([line], width=1920, height=1080)

lead = Track(source=song, font="Noto Sans CJK JP", color=Color.hex("#281c26"),
             highlight=WipeHighlight(color=Color.hex("#FFE09A")))
Scene(width=song.width, height=song.height).add(lead).export("chorus.hook")
```

The exported `.hook` can play over video in mpv or be rendered into a video with FFmpeg. See [Preview and export](https://sitiyou.github.io/python-kara-templater/output/).

## Docs for this checkout

The documentation site tracks `main`. For docs that match this commit or tag, see the [English docs](docs/README.md) or [简体中文文档](docs/zh-cn/README.md).

[Developer guide](docs/contributing/README.md) · [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY.md)
