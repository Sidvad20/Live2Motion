"""Save pictures of the app window, so layout changes can be checked on real Windows.

Usage: python packaging/capture_gui.py OUTPUT_FOLDER

Runs with a throwaway home folder, so it never touches saved settings.
"""
import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    out = Path(sys.argv[1])
    sys.stdout.reconfigure(encoding="utf-8")    # Windows pipes can't encode the arrows otherwise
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

        live2motion_gui.messagebox.showinfo = lambda title, text: print(f"[{title}] {text}")
        app = live2motion_gui.App()
        app.attributes("-topmost", True)
        app.geometry("+20+20")
        app.input_path.set(str(photos))
        app.output_path.set(str(photos) + "_MotionPhotos")

        def grab(name):
            x, y = app.winfo_rootx(), app.winfo_rooty()
            box = (x, y, x + app.winfo_width(), y + app.winfo_height())
            ImageGrab.grab(bbox=box).save(out / f"{name}.png")
            page = app.pages[app.current_page]
            button = app.run_btn if app.current_page == "Convert" else app.log_btn
            bottom = button.winfo_rooty() + button.winfo_height()
            visible = button.winfo_ismapped() and bottom <= page.winfo_rooty() + page.winfo_height()
            print(f"{name}: '{button['text']}' button visible: {bool(visible)}; note: {app.folder_note['text']}")
            if not visible:
                hidden.append(name)

        def steps():
            """Each yield is how long to let the window settle, in milliseconds."""
            yield 2500
            grab("convert")
            app._toggle_more()
            yield 800
            grab("convert-more-options")
            app.geometry("880x620")
            yield 800
            grab("convert-smallest-window")
            app.geometry("1040x720")
            app.start(check_only=True)      # the real worker, on the empty sample files
            yield 1000
            while app.proc is not None:
                yield 500
            yield 1000
            grab("activity")
            app.destroy()

        hidden = []
        script = steps()

        def advance():
            wait = next(script, None)
            if wait is not None:
                app.after(wait, advance)

        def fail(kind, error, trace):
            """Tk only prints callback errors, which would leave the window open forever."""
            errors.append(error)
            traceback.print_exception(kind, error, trace)
            app.destroy()

        errors = []
        app.report_callback_exception = fail
        app.after(0, advance)
        app.mainloop()
    if errors:
        sys.exit(1)
    if hidden:
        sys.exit("Buttons are cut off in: " + ", ".join(hidden))

if __name__ == "__main__":
    main()
