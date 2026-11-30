# Build and validate a release

Build source distributions and repaired wheels, verify an installed wheel outside the checkout, and publish tagged releases to PyPI. Follow this guide when preparing a release or changing packaging and native dependencies.

## Release workflow overview

The workflow in `.github/workflows/release.yml` runs four jobs:

1. **`quality`**: runs Ruff and ty, builds the WebAssembly compiler and tests its JavaScript binding. The `wasm-compiler` artifact contains the module, wrapper and notices.
2. **`sdist`**: checks that a tag matches `pyproject.toml`, builds the source archive, runs `twine check --strict`, installs the archive outside the checkout, and runs the full `pytest tests` suite plus CLI Hook export.
3. **`wheels`**: builds repaired CPython 3.12–3.15 wheels for Linux x86-64 (`manylinux_2_28`) and Windows AMD64 with `cibuildwheel`, tests them, and checks wheel metadata.
4. **`publish`**: uploads artifacts to PyPI using Trusted Publishing, restricted to `v*` version tags.

The release job renders editable component cards once before building the source archive. All platform wheels reuse its catalog, JPGs, and MP4s. Reading installed previews requires no local rendering tools.

A local tag or `pyproject.toml` version edit alone does not publish a release.

## Build locally and update notices

After installing the native build prerequisites in [Set up a development environment](setup.md), build into a fresh output directory so old artifacts do not mix:

```sh
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```

The source distribution includes Python and native C++/Rust sources, dependency license notices, the offline HTML and JavaScript player, documentation and preview media, examples, skills, tests, and test fonts (configured in `MANIFEST.in`). It must not depend on `.dev/` or `build/`. Fonts have separate licenses and are not bundled into runtime wheels.

Native dependency notices live in `vendor/runtime-licenses/README.md` for Windows runtime DLLs and in the `core` and `wgsl` subdirectories for the Rust scene compiler and WGSL translator. Builds include these files directly without scanning the host; update them manually whenever you change native dependencies, the Windows DLL bundle, or `native/Cargo.lock`.

## Platform wheel packaging

- **Linux**: wheels target `py3-none-manylinux_2_28_x86_64` using `auditwheel repair --plat manylinux_2_28_x86_64 --only-plat`. `libkara_core.so` links only against the system C/math/unwind runtime (`libc`, `libm`, `libgcc_s`) with no third-party C libraries.
- **Windows**: builds compile `kara_core.dll` with `-C target-feature=+crt-static` into a `py3-none-win_amd64` wheel without MSYS2 or extra runtime DLLs. CI runs runtime checks inside `cibuildwheel` (`pytest tests/test_wgsl_material.py` and CLI Hook export) and inspects the wheel for `kara_core.dll`.

Review the fixed native dependency notices whenever you change `native/Cargo.lock`.

## Isolated distribution verification

Build a wheel from the source archive, then validate both artifacts against a clean virtual environment with `uv` installed:

```sh
uv run python -m tools.validate_distribution path/to/source.tar.gz path/to/package.whl build/distribution-check --python python3.12
```

The output directory must not already exist. `tools.validate_distribution` performs these checks:

1. Verifies wheel tags (Linux wheels must advertise only `manylinux_2_28_x86_64`), checks that `libkara_core.so` (`kara_core.dll` on Windows) is the sole native library, and confirms every `.py`, `.pyi`, and `py.typed` file matches the source archive byte-for-byte.
2. Creates a fresh virtual environment, installs the wheel, copies `tests/`, `examples/`, `tools/`, `docs/`, and `skills/` without `kara_templater/`, and confirms imports load from the installed wheel.
3. Runs `pytest tests`, `ty check tests/typing`, `tools.check_scene_types`, six runnable ASS and Hook examples, and four CLI workflows (default Hook, `--ass`, `--effect` builder, and `--effect` tracks).
4. Checks output formats and writes logs plus `distribution-validation.json` under `build/`.

Keep current verification reports separate from earlier runs; never cite an older snapshot as verification of modified code.

## Publish deliberately

Update `project.version` in [pyproject.toml](../../pyproject.toml) and ensure CI passes on `main`. Push a tag matching `vVERSION` exactly; the `sdist` job rejects mismatched tags. Publishing uses the `pypi` GitHub environment and PyPI Trusted Publishing, which must be configured in repository and environment settings beforehand. Branch pushes and branch-targeted manual runs never publish, and existing PyPI versions cannot be replaced.

> [!WARNING]
> Editing documentation, running local checks, or building test wheels does not require a release. Do not push version tags or trigger publication during routine maintenance.

## Next steps

- [Set up a development environment](setup.md)
- [Checks and documentation](checks.md)
- [Third-party sources](../../THIRD_PARTY.md)
