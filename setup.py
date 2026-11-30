import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext

ROOT = Path(__file__).parent.resolve()
DEPS = ["freetype2", "harfbuzz", "fribidi", "fontconfig"]
WGSL_COMPILER = "_kara_wgsl.exe" if sys.platform == "win32" else "_kara_wgsl"
CORE_LIBRARY = {"win32": "kara_core.dll", "darwin": "libkara_core.dylib"}.get(sys.platform, "libkara_core.so")


def install_binary(source: Path, destination: Path) -> None:
    # A running editor may still map the old library during an in-place rebuild.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / destination.name
        shutil.copy2(source, staged)
        staged.replace(destination)


class NativeBuild(build_ext):
    def run(self):
        super().run()
        target = Path(self.build_temp).resolve() / "wgsl"
        cargo = [
            "cargo", "rustc", "--bin", "kara-wgsl", "--locked", "--release", "--target-dir", str(target),
            "--manifest-path", str(ROOT / "native/wgsl/Cargo.toml"),
        ]
        if sys.platform == "win32":
            # The translator is a separate process with its own DLL search path.
            cargo.extend(("--", "-C", "target-feature=+crt-static"))
        subprocess.run(cargo, check=True)
        compiler = target / "release" / ("kara-wgsl.exe" if sys.platform == "win32" else "kara-wgsl")
        subprocess.run([
            "cargo", "build", "--locked", "--release", "--target-dir", str(target),
            "--manifest-path", str(ROOT / "native/core/Cargo.toml"),
        ], check=True)
        for source, name in ((compiler, WGSL_COMPILER), (target / "release" / CORE_LIBRARY, CORE_LIBRARY)):
            output = Path(self.build_lib) / "kara_templater" / name
            install_binary(source, output)
            if self.inplace:
                install_binary(source, ROOT / "kara_templater" / name)

    def get_outputs(self):
        package = Path(self.build_lib) / "kara_templater"
        return [*super().get_outputs(), str(package / WGSL_COMPILER), str(package / CORE_LIBRARY)]

    def build_extensions(self):
        build = Path(self.build_temp).resolve()
        result = subprocess.run([
            "cargo", "rustc", "--release", "--locked", "--target-dir", str(build / "wgsl"),
            "--manifest-path", str(ROOT / "native/text/Cargo.toml"), "--message-format=json",
            "--", "--print", "native-static-libs",
        ], stdout=subprocess.PIPE, text=True)
        libraries = []
        archive = None
        for raw in result.stdout.splitlines():
            item = json.loads(raw)
            if item["reason"] == "compiler-message":
                message = item["message"]["message"]
                if message.startswith("native-static-libs:"):
                    libraries = shlex.split(message.partition(":")[2])
                elif item["message"]["level"] in ("error", "warning"):
                    print(item["message"]["rendered"], file=sys.stderr)
            elif item["reason"] == "compiler-artifact" and item["target"]["name"] == "kara_text":
                archive, = item["filenames"]
        result.check_returncode()
        if archive is None:
            raise RuntimeError("Cargo did not produce the desktop text library")
        if sys.platform == "win32":
            self.build_windows(build, archive, libraries)
            return
        cflags = shlex.split(
            subprocess.check_output(["pkg-config", "--cflags", *DEPS], text=True)
        )
        ldflags = shlex.split(
            subprocess.check_output(["pkg-config", "--libs", *DEPS], text=True)
        )
        for ext in self.extensions:
            ext.extra_objects.append(archive)
            ext.depends.extend((archive, str(ROOT / "native/text/api.h")))
            ext.extra_compile_args.extend(cflags)
            ext.extra_link_args.extend([*libraries, *ldflags])
        super().build_extensions()

    def build_windows(self, build, archive, libraries):
        project = build / "native"
        project.mkdir(parents=True, exist_ok=True)
        for name in ("meson.build", "meson.options", "metrics.cpp"):
            shutil.copy2(ROOT / "native" / name, project / name)
        (project / "text").mkdir(exist_ok=True)
        shutil.copy2(ROOT / "native/text/api.h", project / "text")
        output = build / "meson"
        env = {**os.environ, "CC": "gcc", "CXX": "g++"}
        subprocess.run(
            [
                "meson",
                "setup",
                "--reconfigure",
                str(output),
                str(project),
                f"-Dpython={sys.executable}",
                f"-Dtext_archive={archive}",
                "-Dtext_libraries=" + ",".join(libraries),
            ],
            env=env,
            check=True,
        )
        subprocess.run(["meson", "compile", "-C", str(output)], env=env, check=True)
        (module,) = output.glob("_text_native*.pyd")
        target = Path(self.get_ext_fullpath("kara_templater._text_native"))
        install_binary(module, target)


setup(
    ext_modules=[
        Extension(
            "kara_templater._text_native",
            ["native/metrics.cpp"],
            language="c++",
            extra_compile_args=["-std=c++17"],
        )
    ],
    cmdclass={"build_ext": NativeBuild},
)
