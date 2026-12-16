"""Convert a synthetic photo + video pair with a packaged Live2Motion executable.

Usage: python packaging/smoke_onefile_convert.py dist/Live2Motion-delta.exe

Runs the executable's hidden worker mode, the same path the GUI uses when the
user presses Convert, and checks that a Motion Photo was written.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
from PIL import Image


def main() -> int:
    exe = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="l2m-onefile-smoke-") as td:
        root = Path(td)
        src = root / "src"
        out = root / "out"
        src.mkdir()
        photo, video = src / "IMG_0001.JPG", src / "IMG_0001.MOV"
        Image.new("RGB", (320, 240), (200, 170, 110)).save(photo, "JPEG", quality=92)
        subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)],
            check=True,
        )
        log = root / "worker.log"
        log.touch()
        env = dict(os.environ, LIVE2MOTION_WORKER_LOG=str(log))
        result = subprocess.run(
            [str(exe), "--l2m-worker", str(photo), str(video), "-o", str(out), "-j", "1", "--gui"],
            env=env, timeout=300,
        )
        print(log.read_text(encoding="utf-8", errors="replace"))
        outputs = list((out / "Motion_Photos").rglob("*.jpg")) + list((out / "Motion_Photos").rglob("*.JPG"))
        if result.returncode != 0 or not outputs:
            print(f"FAILED: exit code {result.returncode}, outputs {outputs}")
            return 1
        print(f"OK: {outputs[0].name} ({outputs[0].stat().st_size} bytes)")
        return 0


if __name__ == "__main__":
    sys.exit(main())
