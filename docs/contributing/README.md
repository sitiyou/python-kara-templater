# Developer guide

Set up a local build, verify changes, and navigate the kara-templater codebase. Start here when working on the library, native engine, documentation site, or release pipeline.

All developer documentation lives under `docs/contributing/` (with a Simplified Chinese mirror in `docs/zh-cn/contributing/`), while the rest of `docs/` serves users and template authors.

## Engineering conventions

- Design public APIs with sane defaults so common karaoke effects work without extra configuration.
- When implementing or revising a built-in effect preset, weigh Hook compilation cost against per-frame rendering cost. If the current design cannot keep both acceptable, investigate a more efficient algorithm or propose a revised interface with expected savings and trade-offs before changing public APIs.
- Keep user and template-author documentation self-contained under `docs/` and `docs/zh-cn/`, keep English and Simplified Chinese guides paired by path, and regenerate the shared [API reference](../reference/README.md) when public signatures or docstrings change.
- Keep template-authoring guidance independent of specific editors and application workflows, and write generated build outputs and reports under `build/`.

## Quick check

Install the package and check tools using [Set up a development environment](setup.md). From the checkout root, confirm your environment passes linting, type checking, core tests, and documentation checks:

```sh
uv run ruff check .
uv run ty check
uv run python -m pytest
uv run python -m tools.check_docs
```

## Verify visual changes

When you change an effect or rendering path, export a short representative lyric as a Hook and inspect both sides of every timing boundary the change touches. For example, check before and after a note handoff whenever you modify karaoke sweeps. Add a focused regression test if the existing suite does not cover that boundary. See [Checks and documentation](checks.md) for test selection and preview commands.

## Developer map

| Goal | Guide |
| --- | --- |
| Install Python, Rust, and font prerequisites | [Set up a development environment](setup.md) |
| Find where lyrics, scenes, and exporters live | [Architecture](architecture.md) |
| Run checks, tests, reference generation, and previews | [Checks and documentation](checks.md) |
| Write bilingual docs, add gallery demos, and build the site | [Write and build the documentation site](documentation-site.md) |
| Build wheels, run isolated checks, and publish a release | [Build and validate a release](releasing.md) |

## Next steps

- [Set up a development environment](setup.md)
- [Architecture](architecture.md)
- [Checks and documentation](checks.md)
