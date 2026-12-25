"""Save pictures of the app window, so layout changes can be checked on real Windows.

Usage: python packaging/capture_gui.py OUTPUT_FOLDER

Runs with a throwaway home folder, so it never touches saved settings.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        os.environ["HOME"] = os.environ["USERPROFILE"] = temp
        photos = Path(temp) / "iPhone photos"
        photos.mkdir()
        for number in range(1, 13):
            (photos / f"IMG_{number:04}.HEIC").touch()
            (photos / f"IMG_{number:04}.MOV").touch()
        (photos / "IMG_0099.HEIC").touch()

        from PIL import ImageGrab
        import live2motion_gui

        app = live2motion_gui.App()
        app.attributes("-topmost", True)
        app.geometry("+20+20")
        app.input_path.set(str(photos))
        app.output_path.set(str(photos) + "_MotionPhotos")

        def settle(ms=1200):
            done = live2motion_gui.tk.BooleanVar(app, False)
            app.after(ms, done.set, True)
            app.wait_variable(done)

        def grab(name):
            settle()
            x, y = app.winfo_rootx(), app.winfo_rooty()
            box = (x, y, x + app.winfo_width(), y + app.winfo_height())
            ImageGrab.grab(bbox=box).save(out / f"{name}.png")
            page = app.pages[app.current_page]
            print(f"{name}: page needs {page.winfo_reqheight()} px, has {page.winfo_height()} px")

        grab("convert")
        app.show_page("Queue")
        grab("activity")
        app.destroy()


if __name__ == "__main__":
    main()
