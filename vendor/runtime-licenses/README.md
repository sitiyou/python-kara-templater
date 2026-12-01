# Native dependency notices

The [Rust scene core](core/LICENSES.txt) and [WGSL translator](wgsl/LICENSES.txt)
notices cover locked dependencies for the desktop and WebAssembly builds.
Builds use these version-controlled files. Update the notices when the
corresponding dependencies in [`native/Cargo.lock`](../../native/Cargo.lock) change.

## Historical Windows runtime bundle

The remaining snapshots record the MSYS2 DLLs shipped by past Windows builds.
They are retained for attribution. The Fontconfig and Expat COPYING files
accompanied the font provider and XML parser. The source texts came from
MSYS2 UCRT64 package archives. GCC runtime texts are shared by libgcc and
libstdc++.

| Directory | MSYS2 component | Package version |
| --- | --- | --- |
| `brotli` | `brotli` | `1.2.1-1` |
| `bzip2` | `bzip2` | `1.0.8-4` |
| `freetype` | `freetype` | `2.15.0-1` |
| `fribidi` | `fribidi` | `1.0.18-1` |
| `gcc-runtime` | `libgcc / libstdc++` | `16.2.0-7` |
| `gettext-runtime` | `gettext-runtime` | `1.0-1` |
| `glib` | `glib2` | `2.90.1-1` |
| `graphite` | `graphite2` | `1.3.15-1` |
| `harfbuzz` | `harfbuzz` | `15.1.0-1` |
| `iconv` | `libiconv` | `1.19.1-1` |
| `libpng` | `libpng` | `1.6.59-2` |
| `pcre2` | `pcre2` | `10.49-2` |
| `winpthreads` | `libwinpthread` | `14.0.0.r598.ge3d18511f-1` |
| `zlib` | `zlib` | `1.4-2` |

Package archive prefix: `mingw-w64-ucrt-x86_64-`; suffix: `-any.pkg.tar.zst`.
The GCC libstdc++ archive uses the same package version as libgcc.

Sources: [MSYS2 package repository](https://repo.msys2.org/mingw/ucrt64/),
[MSYS2 build recipes](https://github.com/msys2/MINGW-packages).

These notices preserve upstream license texts. Dependency redistribution must
also follow the applicable upstream terms, including corresponding-source and
runtime-exception provisions where relevant.

