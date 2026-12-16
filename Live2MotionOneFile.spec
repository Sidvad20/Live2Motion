# PyInstaller spec for the single-file Windows x64 "delta" test build.
#
# Same contents as Live2Motion.spec (GUI, theme, FFmpeg, pillow-heif, Ultra HDR
# bridge), packed into one self-extracting executable. It unpacks to a temp
# folder on each launch, so it starts slower than the portable folder build.
# Built only by .github/workflows/build-windows-delta.yml; never published as
# a beta release asset; delta runs go to their own labelled pre-release.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ff_datas, ff_binaries, ff_hidden = collect_all("imageio_ffmpeg")
heif_datas, heif_binaries, heif_hidden = collect_all("pillow_heif")

native_bridge = Path("build/ultrahdr/Release/live2motion_ultrahdr_bridge.exe")
bridge_binaries = (
    [(str(native_bridge), "native/ultrahdr_bridge")]
    if native_bridge.is_file() else []
)

a = Analysis(
    ["live2motion_gui.py"],
    pathex=[],
    binaries=ff_binaries + heif_binaries + bridge_binaries,
    datas=ff_datas + heif_datas,
    hiddenimports=ff_hidden + heif_hidden + [
        "live2motion",
        "live2motion_workflow",
        "live2motion_hdr",
        "live2motion_apple_hdr",
        "live2motion_ultrahdr",
        "live2motion_motion_photo",
        "pillow_heif",
        "PIL.ImageCms",
        "numpy",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Live2Motion-delta",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # UPX-packed one-file executables trip antivirus heuristics far more often.
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
