# 搭建开发环境

从源码构建需要 Python 3.12 或更高版本、Rust 1.87 或更高版本，以及平台链接器。
Linux 上安装 C 工具链，Windows 上安装包含 C++ 工作负载的 Visual Studio Build
Tools，macOS 上安装 Xcode Command Line Tools。运行多语言示例和测试需要
DejaVu Sans 和 Noto Sans CJK。项目的 Rust 核心负责字体查找与整形，无需外部 C 字体库。

日常开发使用当前的 Rust stable 工具链。在 Arch Linux 上，如果 rustup 默认选择了其他工具链，
可以在用于开发的 shell 中切换到 stable。

```sh
rustup update stable
export RUSTUP_TOOLCHAIN=stable
```

在仓库根目录添加 WebAssembly 目标，并以可编辑方式安装项目和检查依赖：

```sh
rustup target add wasm32-unknown-unknown
uv sync --locked --group checks
```

也可在已激活的虚拟环境中使用 pip 25.1 或更高版本：

```sh
python -m pip install --group checks -e .
```

只构建桌面库时可设置 `KARA_SKIP_WASM=1`。修改 Rust 源码后，
用下列命令重新构建源码目录中的二进制文件：

```sh
uv run --no-sync python setup.py build_ext --inplace
```

需要对照桌面导出和浏览器预览时，取消设置 `KARA_SKIP_WASM`，运行上面的原地构建命令，同时更新桌面库和 `kara_templater/wasm/`。两个目录都存在时，`wasm_assets_dir()` 优先加载包内副本。下面的独立构建命令只更新 `build/wasm/`。

## 构建 WebAssembly 产物

```sh
uv run --no-sync python -m tools.build_wasm
node native/core/test.mjs build/wasm/kara_core.wasm
```

`build/wasm/` 包含 Wasm 模块、JavaScript 绑定和再分发许可声明。
浏览器集成见[在 WebAssembly 中编译同一场景](../guides/wgsl-and-extensions.md#在-webassembly-中编译同一场景)。

渲染测试需要带 `libplacebo` 滤镜的 FFmpeg 和可用的 Vulkan 驱动。
另见[完整检查命令](checks.md)与 [Hook 播放命令](../getting-started.md#播放或渲染-hook)。
