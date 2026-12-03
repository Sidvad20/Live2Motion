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
