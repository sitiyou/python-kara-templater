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


class BinaryDistribution(Distribution):
    def has_ext_modules(self) -> bool:
        return True


class BuildPy(build_py):
    def run(self):
        super().run()
        build_temp = Path(self.get_finalized_command("build").build_temp).resolve()
        built = build_core(build_temp / "core")
        install_binary(built, Path(self.build_lib) / "kara_templater" / CORE_LIBRARY)


class NativeBuild(build_ext):
    def run(self):
        built = build_core(Path(self.build_temp).resolve() / "core")
        output = Path(self.build_lib) / "kara_templater" / CORE_LIBRARY
        install_binary(built, output)
        if self.inplace:
            install_binary(built, ROOT / "kara_templater" / CORE_LIBRARY)

    def get_outputs(self):
        return [str(Path(self.build_lib) / "kara_templater" / CORE_LIBRARY)]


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
