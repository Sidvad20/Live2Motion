# Third-party notices

The Live2Motion application source code is distributed under the MIT License in `LICENSE`. The following third-party components are included in the portable Windows package and retain their own licences.

## imageio-ffmpeg

The Python wrapper is distributed under the BSD 2-Clause License:
https://github.com/imageio/imageio-ffmpeg/blob/main/LICENSE

## FFmpeg executable

The Windows wheel used by this build includes the FFmpeg 9.0.2 executable sourced from the Gyan Doshi Essentials build. Gyan identifies these builds as GPLv3-licensed. FFmpeg is invoked as a separate executable process; Live2Motion does not link FFmpeg libraries into its own code.

- FFmpeg project and source: https://github.com/FFmpeg/FFmpeg/commit/946fcce07b
- Upstream Windows build source/package: https://github.com/GyanD/codexffmpeg/releases/tag/9.0.2
- Gyan build and licensing information: https://www.gyan.dev/ffmpeg/builds/
- GNU GPL version 3: https://www.gnu.org/licenses/gpl-3.0.html

The FFmpeg executable's licence is separate from Live2Motion's MIT licence. Please consult the upstream source and licence pages before redistributing modified FFmpeg binaries.


## Google libultrahdr native encoder

The v1.5 Ultra HDR path uses Google's libultrahdr v1.5.1, built as a separate Windows x64 executable and invoked as a child process. The upstream project is distributed under both the MIT License and Apache License 2.0. The portable release includes the upstream LICENSE, LICENSE-MIT, and LICENSE-APACHE files in licenses/libultrahdr/.

- Upstream project and pinned release: https://github.com/google/libultrahdr/tree/v1.5.1
- Upstream licence files: https://github.com/google/libultrahdr/tree/v1.5.1
- Adobe gain-map technology notice: https://github.com/google/libultrahdr/tree/v1.5.1/adobe-hdr-gain-map-license

The upstream distribution also contains an Adobe gain-map technology notice. That notice is included with the bundled licence files. This notice is separate from Live2Motion's MIT licence.
