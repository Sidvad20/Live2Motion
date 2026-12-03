# Console companion used only for CI smoke tests and troubleshooting.
# The release application is built from Live2Motion.spec with console=False.
from PyInstaller.utils.hooks import collect_all

ff_datas, ff_binaries, ff_hidden = collect_all("imageio_ffmpeg")
heif_datas, heif_binaries, heif_hidden = collect_all("pillow_heif")

a = Analysis(
    ["live2motion_gui.py"],
    pathex=[],
    binaries=ff_binaries + heif_binaries,
    datas=ff_datas + heif_datas,
    hiddenimports=ff_hidden + heif_hidden + ["live2motion", "live2motion_workflow", "pillow_heif"],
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
