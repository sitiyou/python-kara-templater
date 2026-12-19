# 检查与文档维护

[搭建开发环境](setup.md)后，在仓库根目录运行与改动相关的检查。
代码改动需要运行完整检查：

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

## 全曲压力测试

在安装了 Noto Sans CJK JP 的 Linux 上运行以下命令。每个用例都在独立进程中执行，输出一行 JSON，包含导出耗时、峰值常驻内存、两张纹理的尺寸和 Hook 大小。任一导出失败都会使命令返回非零状态。可以按名称复测部分用例，并用 `--keep` 保留 Hook 做播放验证。保存整套用例可能需要数 GiB 空间。

```sh
uv run --no-sync python -m tools.stress_effects
uv run --no-sync python -m tools.stress_effects --keep build/stress normal-rich combined dense-4k-triple
```

只测 1080p 高负载组合时，运行 `uv run --no-sync python -m tools.stress_extremes`。短片交叉测试内置入场、退场、粒子与三种高亮，轮换六种动态模糊方向。随后用 120 行全曲复测 12 组重负载组合。用 `--jobs` 调整短片测试的并行进程数，默认值为 4。输出为逐例 JSON，导出失败时返回非零状态。

## 按需选择或并行运行 Python 测试

开发时可以先跑非渲染测试，再按名称选择相关的播放测试。例如，修改点描效果时，
可以运行下面两条命令。

```sh
uv run --no-sync python -m pytest --ignore=tests/test_vulkan_render.py -q
uv run --no-sync python -m pytest tests/test_vulkan_render.py -k stipple -q
```

要并行运行完整的 Python 测试集，可以使用可选插件 pytest-xdist。
如果多个 FFmpeg 进程同时运行时显卡或内存负载过高，调小 `-n` 后的进程数。

```sh
uv run --no-sync --with pytest-xdist python -m pytest -n 4 --dist worksteal -ra
```

Vulkan 测试实际播放 Hook。如果 FFmpeg 的 Vulkan/libplacebo 滤镜不可用，
测试会报告跳过。添加测试时，向 `_render_frames` 传入需要检查的帧号，从 0 开始计数。
滤镜会逐帧播放到最后一个指定帧，保持 Hook 的时序，只把选中的帧传回 CPU 比较像素。

## 维护文档

`docs/` 与 `docs/zh-cn/` 下的指南按路径配对。两种语言共用英文 API 参考。
修改公开导出项、签名或文档字符串后，重新生成参考并运行文档检查：

```sh
uv run --no-sync python -m tools.generate_reference
uv run --no-sync python -m tools.check_docs
```

文档检查验证本地 Markdown 链接目标、中英文指南路径是否配对，以及生成的 API
参考是否与源码一致。

## 构建文档站

使用 Node.js 26 或更高版本。在仓库根目录运行：

```sh
uv run --no-sync python -m tools.build_wasm
npm --prefix site ci
npm --prefix site run build
uv run --no-sync python -m tools.check_docs_site
node site/check-previews.mjs
```

文档站读取 `docs/` 下的 Markdown，产物写入 `build/docs-site/dist/`。
本地编辑时可运行 `npm --prefix site run dev`。修改 Markdown 后重启开发服务器，
以便重新生成站点内容。针对指定域名和路径构建时，可设置 `DOCS_SITE` 和 `DOCS_BASE`。

构建站点需要[文档预览字体](documentation-site.md#本地构建与预览)。发布 `build/docs-site/dist/` 中的内容即可，其中包含浏览器实时渲染所需的字体子集、场景、Worker 与压缩的 Wasm 模块。
