# Third-party notices

The Live2Motion application source code is distributed under the MIT License in `LICENSE`. The portable Windows package also contains the third-party components below, which keep their own licences. Full licence texts are in the `licenses/` folder of the package.

Some bundled components are licensed under the GNU GPL or LGPL (FFmpeg, x265, libheif, libde265). Because of that, the portable Windows package as a whole is distributed under the terms of those licences in addition to Live2Motion's MIT licence. Live2Motion's own source code remains MIT-licensed and can be used under the MIT licence on its own.

## Source code for GPL and LGPL components

The corresponding source code for every GPL or LGPL component in the package is available from the upstream locations listed in each section below.

Written offer: for at least three years after we last distribute a given Live2Motion release, we will provide the complete corresponding source code for the GPL and LGPL components shipped in that release, for no more than the cost of physically performing the distribution. To request it, open an issue at https://github.com/Sidvad20/Live2Motion/issues and name the release version.

## FFmpeg executable (GPL-3.0-or-later)

- Location in package: `_internal/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe`
- Version: FFmpeg 9.0.2, Gyan Doshi "essentials" static Windows build (`9.0.2-essentials_build-www.gyan.dev`), as shipped in the imageio-ffmpeg 0.8.2 Windows wheel.
- Configured with `--enable-gpl --enable-version3`, so the binary is licensed under the GNU GPL version 3 or later. The exact configuration is recorded in `FFmpeg-BUILD-INFO.txt`, and FFmpeg's own licence statement in `FFmpeg-LICENSE-INFO.txt`.
- Licence text: `licenses/GPL-3.0.txt`
- FFmpeg source: https://ffmpeg.org/download.html and https://github.com/FFmpeg/FFmpeg/commit/946fcce07b
- Build information and the external libraries linked into this build: https://www.gyan.dev/ffmpeg/builds/
- Upstream Windows build release: https://github.com/GyanD/codexffmpeg/releases/tag/9.0.2

This is a static build. It also contains external libraries, including x264 and x265 (GPL), libaom, libvpx, libwebp, libopus, libvorbis, libmp3lame, libass, freetype, harfbuzz, fribidi, fontconfig, libxml2, gnutls, gmp, zlib, bzip2, xz and others listed in `FFmpeg-BUILD-INFO.txt`. Their source is covered by the written offer above.

FFmpeg runs as a separate child process; Live2Motion does not link FFmpeg libraries into its own code. If an `ffmpeg` executable is already on the system `PATH`, Live2Motion uses that one instead of the bundled copy.

## pillow-heif and its native libraries (GPL-2.0 binary wheel)

The pillow-heif 1.9.0 Python source is licensed under the BSD 3-Clause License. Its Windows binary wheel, which this package bundles, is licensed under the GNU GPL version 2 because of the libraries it contains. These libraries are loaded into the Live2Motion process.

| Component | Version | Licence | File in `_internal/` | Source |
|---|---|---|---|---|
| pillow-heif | 1.9.0 | BSD-3-Clause (source), GPL-2.0 (Windows wheel) | `pillow_heif/`, `_pillow_heif.cp311-win_amd64.pyd` | https://github.com/bigcat88/pillow_heif |
| libheif | 1.23.7 | LGPL-3.0 | `libheif-*.dll` | https://github.com/strukturag/libheif/tree/v1.23.7 |
| libde265 | 1.1.3 | LGPL-3.0 | `libde265-0-*.dll` | https://github.com/strukturag/libde265/tree/v1.1.3 |
| x265 | 4.3 | GPL-2.0-or-later | `libx265-*.dll` | https://github.com/Multicorewareinc/x265/tree/4.3 |
| MinGW-w64 runtime | bundled by pillow-heif | GPL-3.0 with GCC Runtime Library Exception (libgcc, libstdc++); MIT/BSD (libwinpthread) | `libgcc_s_seh-1-*.dll`, `libstdc++-6-*.dll`, `libwinpthread-1-*.dll` | https://sourceforge.net/projects/mingw-w64/ |

- Licence texts: `licenses/GPL-2.0.txt`, `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt`, and pillow-heif's own files in `licenses/pillow-heif/`.
- libheif and libde265 are shipped as separate DLLs, so you can replace them with your own compatible builds, as the LGPL allows.

## Google libultrahdr native encoder (MIT or Apache-2.0)

The v1.5 Ultra HDR path uses Google's libultrahdr v1.5.1, built as a separate Windows x64 executable (`_internal/native/ultrahdr_bridge/live2motion_ultrahdr_bridge.exe`) and invoked as a child process. The upstream project is distributed under both the MIT License and Apache License 2.0. The package includes the upstream `LICENSE`, `LICENSE-MIT` and `LICENSE-APACHE` files and the Adobe gain-map technology notice in `licenses/libultrahdr/`.

- Upstream project and pinned release: https://github.com/google/libultrahdr/tree/v1.5.1
- Adobe gain-map technology notice: https://github.com/google/libultrahdr/tree/v1.5.1/adobe-hdr-gain-map-license

This product includes Gain Map technology under license by Adobe.

## MediaPipe face models (Apache-2.0)

"Find best photos" uses the models of Google's MediaPipe Face Landmarker: face detector, face landmarks and face blendshapes, float16 version 1. They run on the PC, and no photo is uploaded. `packaging/pack_models.py` changed their file format to `_internal/live2motion_models.npz`; the weights are unchanged. No MediaPipe code is included.

- Licence text: `licenses/Apache-2.0.txt`
- Source: https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task and https://github.com/google-ai-edge/mediapipe

## NIMA picture model (Apache-2.0)

"Find best photos" also uses idealo's NIMA aesthetic model (MobileNet), in the LiteRT Community's float16 conversion, to judge how good a whole picture looks. It runs on the PC too, and `packaging/pack_models.py` stores it in the same file with the weights unchanged. No code from either project is included.

- Licence text: `licenses/Apache-2.0.txt`
- Source: https://github.com/idealo/image-quality-assessment and https://huggingface.co/litert-community/NIMA-LiteRT

## Python runtime (PSF License)

The package embeds the CPython 3.11 runtime (`_internal/python311.dll` and the standard library). CPython is distributed under the Python Software Foundation License. The Windows build of CPython also includes OpenSSL 3 (Apache-2.0), libffi (MIT), Tcl/Tk (BSD-style), bzip2, xz/liblzma, zlib, expat, SQLite and mpdecimal. The full CPython licence, including the licences of these components, is in `licenses/python/LICENSE.txt`. The Tcl/Tk licence is also in `_internal/_tk_data/license.terms`.

- Source: https://www.python.org/downloads/source/

## Microsoft Visual C++ and Universal C runtime

`VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `ucrtbase.dll` and the `api-ms-win-*.dll` files are Microsoft runtime libraries redistributed with the CPython runtime under Microsoft's redistribution terms.

## Python packages

| Package | Licence | Licence files in package |
|---|---|---|
| imageio-ffmpeg 0.8.2 (Python wrapper only) | BSD-2-Clause | `licenses/imageio-ffmpeg/` |
| Pillow | MIT-CMU (HPND). Its Windows wheel also bundles libjpeg-turbo, libpng, libtiff, libwebp, libavif, freetype, lcms2, openjpeg, zlib and others under their own licences. | `licenses/pillow/` |
| numpy 2.4.6 | BSD-3-Clause, with bundled OpenBLAS and other components under their own licences | `licenses/numpy/` |
| tkinterdnd2 0.7.0, with the tkdnd library | MIT (tkinterdnd2); BSD-style (tkdnd, by George Petasis) | `licenses/tkinterdnd2/`; the tkdnd terms are at the top of `_internal/tkinterdnd2/tkdnd/win-x64/tkdnd.tcl` |

## PyInstaller bootloader

`Live2Motion.exe` contains the PyInstaller bootloader. PyInstaller is licensed under the GNU GPL version 2 or later with a special exception that allows the bootloader to be used in programs under any licence. The full text is in `licenses/pyinstaller/`.

- Source: https://github.com/pyinstaller/pyinstaller
