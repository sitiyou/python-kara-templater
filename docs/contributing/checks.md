# Checks and documentation

Run the relevant checks from the repository root after
[setting up the environment](setup.md). For code changes, run the full suite:

```sh
uv run --no-sync ruff check .
uv run --no-sync ty check
cargo clippy --locked --manifest-path native/Cargo.toml --workspace --all-targets -- -D warnings
cargo clippy --locked --manifest-path native/core/Cargo.toml --target wasm32-unknown-unknown -- -D warnings
cargo test --locked --manifest-path native/Cargo.toml --workspace
uv run --no-sync python setup.py build_ext --inplace
uv run --no-sync python -m tools.build_wasm
node native/core/test.mjs build/wasm/kara_core.wasm
uv run --no-sync python -m pytest -ra
uv run --no-sync python -m tools.check_docs
```

## Stress-test full songs

On Linux with Noto Sans CJK JP installed, run the matrix in separate processes
to measure export time, peak resident memory, texture sizes and Hook size.
The command writes one JSON object per case and exits with a nonzero status
if any export fails. Pass case names to repeat a subset. Use `--keep` for
playback checks on selected Hooks. The full matrix can write several GiB.

```sh
uv run --no-sync python -m tools.stress_effects
uv run --no-sync python -m tools.stress_effects --keep build/stress normal-rich combined dense-4k-triple
```

For a high-load 1080p run, use `uv run --no-sync python -m tools.stress_extremes`.
Short clips cross the built-in entrances, exits, particles and three highlights
while cycling through six blur axes. Twelve heavy combinations then run on
120-line songs. Set `--jobs` to change the number of parallel clip workers
(default 4). The command prints JSON per case and exits nonzero on export failure.

## Run focused or parallel Python checks

During development, run the non-render tests and select the relevant playback
tests by name. For example, when changing stipple effects, run both commands.

```sh
uv run --no-sync python -m pytest --ignore=tests/test_vulkan_render.py -q
uv run --no-sync python -m pytest tests/test_vulkan_render.py -k stipple -q
```

To run the full Python suite in parallel, use the optional pytest-xdist plugin.
Reduce the worker count if concurrent FFmpeg processes strain your GPU or memory.

```sh
uv run --no-sync --with pytest-xdist python -m pytest -n 4 --dist worksteal -ra
```

The Vulkan tests play real Hooks and report a skip if FFmpeg with a working
Vulkan/libplacebo filter is unavailable. When adding a test, pass the zero-based
frame indices you need to `_render_frames`. The filter plays every frame through
the last requested index to preserve the Hook clock. Only selected frames move
back to the CPU for pixel comparisons.

## Maintain the documentation

Keep guides in `docs/` and `docs/zh-cn/` paired by path. The English API
reference is shared. After changing public exports, signatures, or docstrings,
regenerate it and run the documentation check:

```sh
uv run --no-sync python -m tools.generate_reference
uv run --no-sync python -m tools.check_docs
```

The check verifies local Markdown link targets, matching guide paths across
languages, and generated API reference freshness.

## Build the documentation site

Use Node.js 26 or later. From the repository root:

```sh
uv run --no-sync python -m tools.build_wasm
npm --prefix site ci
npm --prefix site run build
uv run --no-sync python -m tools.check_docs_site
node site/check-previews.mjs
```

The site uses the Markdown in `docs/` and writes to `build/docs-site/dist/`.
For local editing, use `npm --prefix site run dev`. Restart the dev server
after changing the Markdown to regenerate its staged content. Use
`DOCS_SITE` and `DOCS_BASE` when building for a specific host and path.

The site build uses the [documentation preview fonts](documentation-site.md#build-and-preview-locally). Publish the contents of `build/docs-site/dist/`. It includes the font subsets, scenes, worker and compressed Wasm module for real-time browser rendering.
