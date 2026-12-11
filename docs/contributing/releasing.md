# Build and validate a release

Build source archives and platform wheels locally, verify installed packages outside the checkout, and follow the automated release workflow.

## Local artifacts

Use the [source build prerequisites](setup.md) and build into a fresh
directory under `build/`:

```sh
uv run --no-project --with build python -m build --outdir build/release
uv run --no-project --with twine python -m twine check --strict build/release/*
```

The [source manifest](../../MANIFEST.in) includes Python and Rust sources,
the Wasm binding, documentation, examples, the template authoring skill, tests, and
test fonts. Platform wheels include the desktop library and the Wasm module
with its JavaScript binding. Test fonts are shipped in the source archive.

To verify a local wheel, install it in a fresh virtual environment and
run the CLI from outside the checkout so that it imports the installed
package. Use an absolute path to [the example ASS file](../../examples/karaoke.ass):

```sh
python -m pip install "path/to/kara_templater-<version>-<python>-<abi>-<platform>.whl"
kara-templater /absolute/path/to/karaoke.ass out.hook
```

Update the [native dependency notices](../../vendor/runtime-licenses/README.md)
when changing locked Rust dependencies. Build and test configuration lives in
[`pyproject.toml`](../../pyproject.toml).

## CI artifacts and publication

The [release workflow](https://github.com/sitiyou/python-kara-templater/blob/main/.github/workflows/release.yml) runs Ruff, ty, Clippy, and
the Rust workspace tests. It builds and tests the standalone Wasm bundle, then
builds the source archive from Git. It checks archive metadata and tests the
installed package outside the checkout before building the platform wheels.

CI uses a pinned stable Rust release for artifacts and checks the minimum Rust
version separately. It builds one wheel per platform with CPython 3.12 and
tests each built wheel on CPython 3.15. The `py3-none-<platform>` tags reflect
the native library loaded through `ctypes`.

| Platform | Wheel tag | Desktop library |
| --- | --- | --- |
| Linux x86-64 | `py3-none-manylinux_2_28_x86_64` | `libkara_core.so`, repaired with auditwheel |
| Windows AMD64 | `py3-none-win_amd64` | `kara_core.dll`, built with a static C runtime |

For a release, update `project.version` in `pyproject.toml`, verify CI on
`main`, then push `vVERSION` matching that value. The workflow checks version
tags against `pyproject.toml` and uses PyPI Trusted Publishing in the `pypi`
GitHub environment. Publication runs only for a matching version tag pushed to
GitHub or explicitly selected in a manual run.
