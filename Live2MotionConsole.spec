# Console companion used for CI smoke tests and troubleshooting.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ff_datas, ff_binaries, ff_hidden = collect_all("imageio_ffmpeg")
heif_datas, heif_binaries, heif_hidden = collect_all("pillow_heif")

# The release workflow builds this executable before invoking PyInstaller.
# Keep local source builds usable for SDR conversion if the native bridge
# has not been built; HDR conversion reports the missing bridge explicitly.
native_bridge = Path("build/ultrahdr/Release/live2motion_ultrahdr_bridge.exe")
bridge_binaries = (
    [(str(native_bridge), "native/ultrahdr_bridge")]
    if native_bridge.is_file() else []
)

a = Analysis(
    ["live2motion_gui.py"],
    pathex=[],
    binaries=ff_binaries + heif_binaries + bridge_binaries,
    datas=ff_datas + heif_datas + [("live2motion_models.npz", ".")],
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
    [],
    exclude_binaries=True,
    name="Live2MotionConsole",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="Live2MotionConsole",
)
