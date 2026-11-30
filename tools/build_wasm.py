"""Build the browser module, JavaScript binding and redistribution notices."""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    target = ROOT / "native" / "target"
    output = ROOT / "build" / "wasm"
    subprocess.run([
        "cargo", "build", "--manifest-path", str(ROOT / "native/core/Cargo.toml"),
        "--target-dir", str(target), "--locked", "--release", "--target", "wasm32-unknown-unknown",
    ], check=True)
    output.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target / "wasm32-unknown-unknown/release/kara_core.wasm", output)
    shutil.copy2(ROOT / "native/core/wrapper.mjs", output)
    shutil.copy2(ROOT / "LICENSE", output)
    for name in ("core", "wgsl"):
        shutil.copy2(ROOT / "vendor/runtime-licenses" / name / "LICENSES.txt", output / f"{name}-licenses.txt")
    print(output)


if __name__ == "__main__":
    main()
