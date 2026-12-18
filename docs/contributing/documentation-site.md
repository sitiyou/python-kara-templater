# Write and build the documentation site

Author bilingual guides, add gallery and component previews, and build the Astro and Starlight documentation site locally.

## Document the current version

Write the README, guides, API reference and examples for the code in the current checkout. When an interface changes, update the affected steps, commands and examples in place. Remove obsolete instructions and check that illustrations still match the behavior described. Earlier documentation lives in its Git tag or commit. Build and publish only the current documentation.

## Audience and bilingual layout

Public documentation has two audiences:

- **Users and template authors**: `README.md`, `docs/`, `docs/zh-cn/`, `docs/reference/`, `examples/`, and the packaged template authoring skill in `skills/kara-templater/SKILL.md`. Keep user guides self-contained so readers can install, author templates, and export Hooks without jumping into developer setup pages.
- **Developers**: `docs/contributing/` and its Simplified Chinese mirror `docs/zh-cn/contributing/`, covering build environments, architecture, checks, documentation-site builds, and releases.

Keep all public documentation self-contained within tracked repository files.

English source pages live in `docs/`. Simplified Chinese mirrors them file-for-file in `docs/zh-cn/` with identical relative paths. The generated [API reference](../reference/README.md) (`docs/reference/`) is English-only; Starlight serves English fallback pages under `/zh-cn/reference/`.

`uv run --no-sync python -m tools.check_docs` fails if an English page lacks a Chinese counterpart or vice versa, in addition to checking local link targets and generated reference freshness.

Use relative Markdown links ending in `.md`:

- From English pages, link to sibling and parent pages inside `docs/`.
- From Chinese pages, link to Chinese counterparts inside `docs/zh-cn/`.
- For English-only or shared assets from nested Chinese pages (such as `docs/zh-cn/guides/` or `docs/zh-cn/contributing/`), resolve to the real path: `../../reference/...` for API reference pages, `../../examples/assets/...` for media, and `../../../...` for repository files such as `examples/`, `skills/`, or `LICENSE`. From top-level `docs/zh-cn/*.md` pages, use one fewer `../` level.

## Write documentation

Start each Markdown page with a title. For a new guide, use this structure:

1. **Line 1**: `# Title` — short, task-shaped, sentence case in English (`Lay out vocal tracks`), or a concise verb-object phrase without a trailing period in Chinese (`布置声部轨道`).
2. **Line 3**: one plain-prose lead paragraph (1–2 sentences, no links, inline code, lists, or images) stating what the reader achieves and when to use the page. The builder lifts a plain opening paragraph of up to 420 characters into the page description. Longer or formatted introductions stay in the body.
3. **Body**: `##` sections (prefer 3–7 sections; avoid `####`).
4. **Closing** (optional): `## Next steps` (Chinese: `## 下一步`) with 2–4 links.

Use GitHub alert syntax for callouts; the site converts them into Starlight asides. Supported kinds are `NOTE`, `TIP`, `IMPORTANT`, `WARNING`, and `CAUTION`. Keep callouts to at most two per page:

```md
> [!NOTE]
> Explain one constraint or pitfall concisely.
```

### English voice

- **Audience**: someone making karaoke subtitles who knows timed ASS (`\k` tags) and basic Python, not necessarily graphics programming.
- **Style**: second person, imperative, present tense ("Add a `Track`", not "One may add"). Lead with the result, then the code, then what to change; explain *why* only where a reader would otherwise make a mistake.
- **Clarity**: one idea per paragraph (≤ 4 sentences; sentences ≤ ~25 words). Define terms on first use or link to [Core concepts](../concepts.md). Avoid internal jargon (`lowering`, `frontend`, `provenance`, `semantic`, `contract`, `allocator`) in user-facing pages unless the public API uses the term, and then explain it plainly.
- **API and defaults**: format public symbols in code font (`Track`, `Scene.export`) and do not capitalize ordinary words for emphasis. Introduce WGSL material authoring, Naga translation, and live preview before naming playback targets. Describe libplacebo where the `.hook` package is used. Cover ASS input syntax in [Import timed lyrics](../guides/documents.md). Omit optional arguments in examples unless the argument is the point. Keep docs independent of specific editors and production workflows.
- **Formatting**: use tables for options and comparisons, lists for steps, and prose for reasoning. Write descriptive link text (such as "Lay out vocal tracks"), never "here" or "this page".

### Chinese voice

- Address the reader as "你" in direct, natural written Chinese. Avoid translationese ("被……所", "进行……操作", "对于……来说").
- Rewrite idiomatically rather than translating word for word. Keep information equivalent to the English page and keep code blocks identical (translate comments only when they are explanatory prose, never identifiers or strings relied on by tests).
- Add a half-width space between Chinese characters and Latin letters or digits; use full-width punctuation in Chinese prose; keep code, API names, commands, and filenames in English code font.
- Use verb-object headings without trailing periods, and write descriptive link text.

### Glossary

| English | 简体中文 |
| --- | --- |
| karaoke | 卡拉 OK |
| timed lyrics / timed ASS | 带时间轴的歌词 / 带时间轴的 ASS |
| syllable / timed unit | 音节 / 计时单元 |
| karaoke wipe / sweep | 走字（扫色） |
| highlight | 高亮 |
| before / after fill | 唱前填充 / 唱后填充 |
| held note | 长音 |
| line | 歌词行 |
| ruby / reading | 注音 / 读音（日语语境可写"振假名"） |
| vocal / lead / harmony | 声部 / 主唱 / 和声 |
| `Track` | `Track`（声部轨道；首次出现时说明） |
| `Document` | `Document`（歌词文档） |
| `Scene` | `Scene`（场景） |
| Hook | Hook（libplacebo 着色器 Hook） |
| count-in / cue | 倒数 / 提示 |
| entry / exit | 入场 / 退场 |
| effect / preset / template | 特效 / 预设 / 模板 |
| material / paint | 材质 / 着色 |
| fill / outline / shadow / glow | 填充 / 描边 / 阴影 / 辉光 |
| gradient | 渐变 |
| clip / mask | 裁剪 / 遮罩 |
| particle | 粒子 |
| easing | 缓动 |
| keyframe | 关键帧 |
| canvas / script resolution | 画布 / 脚本分辨率（PlayRes） |
| render / renderer | 渲染 / 渲染器 |
| frame rate | 帧率 |
| budget | 预算（资源上限） |

## Build and preview locally

Install the [development tools](setup.md), Node.js 26 or later, DejaVu Sans, Noto Sans CJK JP, and Noto Serif CJK JP. Install the same [Zen Maru Gothic Black font used in CI](https://raw.githubusercontent.com/googlefonts/zen-marugothic/553c872b216d1290e2902a466edcdc9682f0df6a/fonts/ttf/ZenMaruGothic-Black.ttf) to build the Lollipop preview. Install [Pinyon Script](https://raw.githubusercontent.com/google/fonts/0b47e1b08b50836ad94e35c361000614cc7b1aa6/ofl/pinyonscript/PinyonScript-Regular.ttf) for the ink development study.

```sh
uv run --no-sync python -m tools.check_docs
uv run --no-sync python -m tools.build_wasm
npm --prefix site ci
npm --prefix site run build
uv run --no-sync python -m tools.check_docs_site
node site/check-previews.mjs
node site/check-editor.mjs
npm --prefix site run preview
```

The output in `build/docs-site/dist/` is static. The browser compiles examples as they enter the viewport in a shared Wasm worker. Previews scale for display pixel density, up to 2×. The detail player keeps at least the scene dimensions. Cards share a transparent GPU layer that can reduce its resolution to 1× when frame delivery slows. The build publishes one subset per source face, containing the characters used by the examples. The same scene and font URLs are shared by both languages and by the cards, detail players, and component dialogs. Serve that directory locally to check the published layout. Use the dev server for live edits to Astro and CSS. Restart it after changing guides or example scenes to stage them again.

Animated cards loop when at least 40% visible. They target 24 fps, or 30 fps under the pointer, and can drop to 15 fps under load. The grid chooses a scale between 1× and 2× based on its width and the viewport height, targeting about 1.5 million pixels. The main preview has its own playback clock. Expanding it suspends the grid. The library and gallery share a saved playback preference and initially follow the system’s reduced motion setting. Check scrolling and filtering with playback both enabled and paused. Measure first visits separately from cached shader runs.

## Choose where to put a preview

Use `group` to place cards in the library. Keep related effects together so readers can compare cuts, fades and folds under Entrances. Use `kind` to describe what readers can reuse for search and catalogue maintenance.

- The **component library** provides independently adjustable primitives and callable presets. Translation and opacity are primitives. The ink development preset controls when stroke cores, tips and fine joins appear.
- **Usage examples** teach how to combine existing operations. A library card can show one gesture. Use the lab to compare parameters or break down the steps. [Bouncing words](../guides/animation.md#bounce-words-in-sequence-and-reverse-the-exit) staggers keyframes and briefly adds blurred copies. This combination needs no new preset.
- The **gallery** offers complete recipes that readers can adapt by replacing lyrics and timing. Include type, colour, layout, entrances, exits and line handoffs. A single line demonstrates a wipe combined with translation. Azure sweep also uses a single line. It provides an entrance, a timed wipe and an exit for any supplied karaoke lyrics.

To check an entrance, locate the first sharp frame and inspect two frames on either side. Use a dark background to spot faint traces. Check that copies end when the sharp word appears. Compare brightness, outlines and position in the same crop. Similar total brightness can hide different edge softness.

## Add a combination to the gallery

Add the scene factory to [component_previews.py](../../examples/component_previews.py) and its gallery registry. In [gallery.toml](../../docs/examples/gallery.toml) give the entry an ID, component IDs, resting-frame time, guide and bilingual descriptions. Add `related` recipe IDs that solve the same visual problem in different ways. The builder generates the downloadable script and portable scene used by the card and the detail player. Check the code and scrub the result in both languages.

## Add a component

Add one bilingual record to [components.toml](../../docs/examples/components.toml) and a matching build case. Keep the text and its timing the same between variants. Set the component scene’s `start` and `end` around the demonstrated action. The animated card holds the first and last frames for about a quarter of a second each. An optional `still` in the catalogue selects the resting frame in absolute scene seconds. Check the resting frame and loop before publishing. See [component coverage](../examples/component-coverage.md).

Set `kind` to `primitive`, `preset` or `example`. Only list primitive IDs in `uses`. Register lab studies separately in `docs/examples/caption-studies.toml` and `CAPTION_STUDIES`. Keep complete recipes in the gallery.

Set `static = true` for a still card. Every component and recipe needs at least one editable parameter. The builder tests candidate literals against the portable scene and exposes the active ones as named Python assignments. Extend `editable_source` in `tools/live_examples.py` and the labels in `site/src/lib/editor.js` for new parameter kinds. Assign new recipes to a filter in `GalleryIndexPage.astro`. Without `still`, static cards use the first frame and animated cards use the midpoint. Use `aliases` for common search terms missing from both translations.

After editing either catalogue, run `python -m tools.generate_coverage` to regenerate both tables with the current gallery links. Verify them with `python -m tools.check_docs`.

## Embed an editable Python example

Add `<!-- live-example id="stipple-wake" -->` on its own line at the same point in each language. Keep ordinary code or a script link for repository readers. An optional `compare="highlight-dust"` names a second example on the same clock. The site loads a default scene near the viewport and requests CodeMirror and Pyodide on first edit.

Use catalogue IDs for components and gallery scripts. For a standalone tutorial, register its Python fences in order in `lessons` in `tools/live_examples.py`. Check both translations and the scene window. Map historical captures to related editable experiments in `MEDIA_EXAMPLES`. Keep the original media for comparison. Review `build/docs-site/live-coverage.json` after building.

The editor check runs Chromium headlessly by default. Set `CHROMIUM` to select the executable. With DejaVu Sans installed, run `LOCAL_FONTS=1 node site/check-editor.mjs` to test local fonts without a display or Xvfb. The temporary browser context grants access only to the loopback test origin and discards the permission on close. Set `HEADED=1` to watch the test on a desktop. Measure GPU performance and frame pacing separately on the target display.

### Test both preview backends

Run `npm --prefix site run check:renderers` on a GPU workstation after building. This runs the editor suite twice with strict backend selection. Each test starts a temporary Chromium process with `--enable-gpu`. WebGPU enables Vulkan and WebGL 2 uses ANGLE with OpenGL. An unavailable backend fails its check. The separate `node site/check-editor.mjs` run simulates a missing adapter and verifies the automatic WebGL 2 fallback.

By default the site requests a hardware WebGPU adapter and device, then translates the scene shader to WGSL in a worker. If initialization fails, the console reports why WebGL 2 was selected. Linux RDNA 4 uses WebGL 2 automatically because the WebGPU gallery triggered a graphics queue reset in testing. Inspect `canvas.dataset.renderer` to verify the active backend. The `renderer=webgpu` and `renderer=webgl2` query parameters force one backend for diagnostics. Shader errors and device loss are reported without retrying the scene on another backend.

## Deploy to GitHub Pages

The docs workflow runs on pull requests and checks the static site before publishing pushes to main. Configure GitHub Pages to use Actions. Set `DOCS_BASE=/python-kara-templater/` on both the build and the site check to reproduce a project-site path locally.

## Next steps

- [Checks and documentation](checks.md)
- [Set up a development environment](setup.md)
- [Example scripts](../examples/README.md)
