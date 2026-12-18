# Set up a development environment

Source builds require Python 3.12 or later, Rust 1.87 or later, and a platform
linker. Install a C toolchain on Linux, Visual Studio Build Tools with the C++
workload on Windows, or Xcode Command Line Tools on macOS. Install DejaVu Sans
and Noto Sans CJK to run the multilingual examples and tests. The Rust
core handles font discovery and shaping without external C font libraries.

Use the current stable Rust toolchain for development. On Arch Linux, if
rustup defaults to another toolchain, select stable in your development shell.

```sh
rustup update stable
export RUSTUP_TOOLCHAIN=stable
```

From the repository root, add the WebAssembly target and install the editable
package with the check dependencies:

```sh
rustup target add wasm32-unknown-unknown
uv sync --locked --group checks
```

For a plain virtual environment with pip 25.1 or later:

```sh
python -m pip install --group checks -e .
```

Set `KARA_SKIP_WASM=1` for a desktop-only source build. After editing Rust
sources, refresh the in-place binaries:

```sh
uv run --no-sync python setup.py build_ext --inplace
```

For desktop and browser parity, leave `KARA_SKIP_WASM` unset and run the in-place build above. It refreshes both the desktop library and `kara_templater/wasm/`. When both directories exist, `wasm_assets_dir()` loads the packaged copy first. The standalone bundle command below only updates `build/wasm/`.

## Build the WebAssembly bundle

```sh
uv run --no-sync python -m tools.build_wasm
node native/core/test.mjs build/wasm/kara_core.wasm
```

The output in `build/wasm/` includes the Wasm module, JavaScript binding, and
redistribution notices. For browser integration see
[Compile the same scene in WebAssembly](../guides/wgsl-and-extensions.md#compile-the-same-scene-in-webassembly).

Install FFmpeg with the `libplacebo` filter and a working Vulkan driver to run
the renderer tests. See [all contributor checks](checks.md) and the
[Hook playback commands](../getting-started.md#play-or-render-a-hook).
