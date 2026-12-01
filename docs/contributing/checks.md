# Checks and documentation

Run all checks before committing changes:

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

## Regenerating API reference

Whenever `kara_templater/__init__.py` or public docstrings/signatures change, regenerate `docs/reference/`:

```sh
python -m tools.generate_reference
```
