# 检查项与文档

提交代码前请运行全部检查：

```sh
ruff check .
ty check
cargo clippy --manifest-path native/core/Cargo.toml --all-targets -- -D warnings
cargo clippy --manifest-path native/core/Cargo.toml --target wasm32-unknown-unknown -- -D warnings
cargo test --manifest-path native/core/Cargo.toml
python setup.py build_ext --inplace
python -m tools.build_wasm && node native/core/test.mjs build/wasm/kara_core.wasm
python -m tools.check_docs
python -m pytest tests -v
```

## 重新生成 API 参考

修改 `kara_templater/__init__.py` 或公开接口签名/文档字符串后，请重新生成 `docs/reference/`：

```sh
python -m tools.generate_reference
```
