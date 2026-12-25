#!/usr/bin/env python3
"""Start the Live2Motion window, or the converter worker that it runs.

The window is imported only when it is needed: each worker process loads this
file again, and has no use for it.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

APP_VERSION = "v1.5.7-beta"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()

    if len(sys.argv) > 1 and sys.argv[1] == "--l2m-worker":
        log_path = os.environ.get("LIVE2MOTION_WORKER_LOG")
        if log_path:
            worker_log = open(log_path, "a", encoding="utf-8", buffering=1)
            sys.stdout = worker_log
            sys.stderr = worker_log
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        from live2motion_workflow import main as converter_main
        converter_main()
    elif len(sys.argv) > 1 and sys.argv[1] == "--l2m-self-test":
        import traceback
        test_log = Path(tempfile.gettempdir()) / "Live2Motion-self-test.log"
        try:
            import imageio_ffmpeg
            import pillow_heif  # noqa: F401
            from PIL import Image  # noqa: F401
            from live2motion_faces import networks
            networks()      # the bundled face models load
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            if os.name == "nt":      # Linux test machines may have no screen
                import tkinter
                from tkinterdnd2 import TkinterDnD
                import live2motion_window  # noqa: F401
                probe = tkinter.Tk()
                probe.withdraw()
                TkinterDnD._require(probe)      # the bundled drag and drop library loads
                probe.destroy()
            result = subprocess.run([ffmpeg, "-version"], check=True, capture_output=True,
                                    text=True, errors="replace", creationflags=NO_WINDOW)
            test_log.write_text("SELF-TEST OK\nFFmpeg: " + ffmpeg + "\n" + result.stdout[:1200],
                                encoding="utf-8")
            sys.exit(0)
        except Exception:
            test_log.write_text(traceback.format_exc(), encoding="utf-8")
            sys.exit(1)
    else:
        from live2motion_window import App
        App(APP_VERSION).mainloop()
