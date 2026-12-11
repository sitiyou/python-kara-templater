# 构建与验证发行包

在本地构建源码包与平台 Wheel、在仓库外验证安装结果，并了解自动化发布流程。

## 本地产物

按[搭建开发环境](setup.md)安装源码构建工具，然后选择 `build/` 下的新目录：

```sh
uv run --no-project --with build python -m build --outdir build/release
uv run --no-project --with twine python -m twine check --strict build/release/*
```

[源码清单](../../../MANIFEST.in)包含 Python 和 Rust 源码、Wasm 绑定、文档、
示例、模板创作技能、测试和测试字体。平台 Wheel 包含桌面库、Wasm 模块及其
JavaScript 绑定。测试字体随源码包分发。

验证本地 Wheel 时，先安装到全新的虚拟环境，再到仓库目录外运行命令行工具，
确保载入的是已安装的软件包。请为 [ASS 示例](../../../examples/karaoke.ass)
填写绝对路径：

```sh
python -m pip install "path/to/kara_templater-<version>-<python>-<abi>-<platform>.whl"
kara-templater /absolute/path/to/karaoke.ass out.hook
```

变更锁定的 Rust 依赖时，同步更新[原生依赖许可声明](../../../vendor/runtime-licenses/README.md)。
构建和测试配置见 [`pyproject.toml`](../../../pyproject.toml)。

## CI 产物与发布

[发布工作流](https://github.com/sitiyou/python-kara-templater/blob/main/.github/workflows/release.yml)运行 Ruff、ty、Clippy 和
Rust workspace 测试。工作流构建并测试独立的 Wasm 产物，再从 Git 构建源码包，
检查源码包元数据，并在仓库之外测试安装结果，最后构建平台 Wheel。

CI 使用固定的 Rust 稳定版构建发布产物，并单独检查最低 Rust 版本。每个平台用
CPython 3.12 构建一个 Wheel，再用 CPython 3.15 验证安装后的 Wheel。Python
通过 `ctypes` 载入原生库，因此 Wheel 标签使用 `py3-none-<platform>`。

| 平台 | Wheel 标签 | 桌面库 |
| --- | --- | --- |
| Linux x86-64 | `py3-none-manylinux_2_28_x86_64` | `libkara_core.so`，由 auditwheel 修复 |
| Windows AMD64 | `py3-none-win_amd64` | `kara_core.dll`，使用静态 C 运行库 |

发布前更新 `pyproject.toml` 的 `project.version`，确认 `main` 的 CI 通过后，
推送与该值对应的 `vVERSION` 标签。工作流校验标签与项目版本一致，并通过
`pypi` GitHub 环境使用 PyPI Trusted Publishing。推送匹配的版本标签，或手动
执行工作流时明确选择该标签，才会触发发布。
