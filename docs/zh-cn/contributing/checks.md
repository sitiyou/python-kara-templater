# 检查与文档维护

[搭好开发环境](setup.md)后，在仓库根目录运行与改动相关的检查。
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

Vulkan 渲染测试实际播放 Hook。如果 FFmpeg 的 Vulkan/libplacebo 滤镜不可用，
测试会报告跳过。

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

使用 Node.js 22.23.4 或更高版本。在仓库根目录运行：

```sh
uv run --no-sync python -m tools.build_wasm
npm --prefix site ci
npm --prefix site run build
uv run --no-sync python -m tools.check_docs_site
```

文档站读取 `docs/` 下的 Markdown，产物写入 `build/docs-site/dist/`。
本地编辑时可运行 `npm --prefix site run dev`。修改 Markdown 后重启开发服务器，
以便重新生成站点内容。针对指定域名和路径构建时，可设置 `DOCS_SITE` 和 `DOCS_BASE`。

在带有 v1.2.2 历史的 Git 检出中构建。浅克隆可以先运行 `git fetch origin tag v1.2.2` 获取归档。卡片渲染使用带 libplacebo 的 FFmpeg、Vulkan 驱动、DejaVu Sans 和 Noto Sans CJK JP。仅需上传 `build/docs-site/dist/`。预览用的字体、场景、Worker 与 Wasm 都在其中。
