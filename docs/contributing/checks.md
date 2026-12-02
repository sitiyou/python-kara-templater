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

The Vulkan render tests exercise real Hook playback and report a skip if
FFmpeg with a working Vulkan/libplacebo filter is unavailable.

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

Use Node.js 22.23.4 or later. From the repository root:

```sh
uv run --no-sync python -m tools.build_wasm
npm --prefix site ci
npm --prefix site run build
uv run --no-sync python -m tools.check_docs_site
```

The site uses the Markdown in `docs/` and writes to `build/docs-site/dist/`.
For local editing, use `npm --prefix site run dev`. Restart the dev server
after changing the Markdown to regenerate its staged content. Use
`DOCS_SITE` and `DOCS_BASE` when building for a specific host and path.

Build from a Git checkout containing v1.2.2. In a shallow clone, run `git fetch origin tag v1.2.2` to obtain the archive. Card rendering uses FFmpeg with libplacebo, a Vulkan driver, DejaVu Sans and Noto Sans CJK JP. Publish the contents of `build/docs-site/dist/`. It includes the preview fonts, scenes, worker and Wasm module.
