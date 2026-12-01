import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from setuptools import Distribution, setup
from setuptools.command.build_ext import build_ext
from setuptools.command.build_py import build_py

ROOT = Path(__file__).parent.resolve()
CORE_LIBRARY = {"win32": "kara_core.dll", "darwin": "libkara_core.dylib"}.get(
    sys.platform, "libkara_core.so"
)
WASM_TARGET = "wasm32-unknown-unknown"
WASM_BINARY = "kara_core.wasm"
WASM_WRAPPER = ROOT / "native" / "core" / "wrapper.mjs"


def _skip_wasm() -> bool:
    return os.environ.get("KARA_SKIP_WASM", "").strip().lower() in {"1", "true", "yes"}


def install_binary(source: Path, destination: Path) -> None:
    # A running editor may still map the old library during an in-place rebuild.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / destination.name
        shutil.copy2(source, staged)
        staged.replace(destination)


def build_core(target_dir: Path) -> Path:
    cargo = [
        "cargo",
        "rustc",
        "--lib",
        "--locked",
        "--release",
        "--target-dir",
        str(target_dir),
        "--manifest-path",
        str(ROOT / "native/core/Cargo.toml"),
    ]
    if sys.platform == "win32":
        cargo.extend(("--", "-C", "target-feature=+crt-static"))
    subprocess.run(cargo, check=True)
    return target_dir / "release" / CORE_LIBRARY


def build_wasm(target_dir: Path) -> Path:
    subprocess.run(
        [
            "cargo",
            "build",
            "--manifest-path",
            str(ROOT / "native/core/Cargo.toml"),
            "--target-dir",
            str(target_dir),
            "--locked",
            "--release",
            "--target",
            WASM_TARGET,
        ],
        check=True,
    )
    return target_dir / WASM_TARGET / "release" / WASM_BINARY


def install_wasm_assets(target_dir: Path, package_dir: Path) -> list[Path]:
    if _skip_wasm():
        return []
    built_wasm = build_wasm(target_dir)
    wasm_dir = package_dir / "wasm"
    wasm_out = wasm_dir / WASM_BINARY
    wrapper_out = wasm_dir / WASM_WRAPPER.name
    install_binary(built_wasm, wasm_out)
    install_binary(WASM_WRAPPER, wrapper_out)
    return [wasm_out, wrapper_out]


class BinaryDistribution(Distribution):
    def has_ext_modules(self) -> bool:
        return True


class BuildPy(build_py):
    def run(self):
        super().run()
        target_dir = Path(self.get_finalized_command("build").build_temp).resolve() / "core"
        pkg_dir = Path(self.build_lib) / "kara_templater"
        built = build_core(target_dir)
        install_binary(built, pkg_dir / CORE_LIBRARY)
        install_wasm_assets(target_dir, pkg_dir)


class NativeBuild(build_ext):
    def run(self):
        target_dir = Path(self.build_temp).resolve() / "core"
        pkg_dir = Path(self.build_lib) / "kara_templater"
        built = build_core(target_dir)
        install_binary(built, pkg_dir / CORE_LIBRARY)
        wasm_outputs = install_wasm_assets(target_dir, pkg_dir)
        if self.inplace:
            install_binary(built, ROOT / "kara_templater" / CORE_LIBRARY)
            if wasm_outputs:
                install_binary(wasm_outputs[0], ROOT / "kara_templater" / "wasm" / WASM_BINARY)
                install_binary(wasm_outputs[1], ROOT / "kara_templater" / "wasm" / WASM_WRAPPER.name)

    def get_outputs(self):
        pkg_dir = Path(self.build_lib) / "kara_templater"
        outputs = [str(pkg_dir / CORE_LIBRARY)]
        if not _skip_wasm():
            outputs.extend(
                [
                    str(pkg_dir / "wasm" / WASM_BINARY),
                    str(pkg_dir / "wasm" / WASM_WRAPPER.name),
                ]
            )
        return outputs


cmdclass: dict[str, type] = {"build_py": BuildPy, "build_ext": NativeBuild}

try:
    from setuptools.command.bdist_wheel import bdist_wheel as _bdist_wheel
except ImportError:
    pass
else:

    class BdistWheel(_bdist_wheel):
        def get_tag(self):
            _, _, plat = super().get_tag()
            return "py3", "none", plat

    cmdclass["bdist_wheel"] = BdistWheel

setup(distclass=BinaryDistribution, cmdclass=cmdclass)
