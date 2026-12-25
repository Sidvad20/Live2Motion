"""Use the real app window on made-up Live Photos, and save pictures of each step.

Usage: python packaging/capture_gui.py OUTPUT_FOLDER [PHOTO_COUNT]

Fails if a step does not happen or a button is cut off. Runs with a throwaway
home folder, so it never touches saved settings.
"""
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]


def main():
    out = Path(sys.argv[1])
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        os.environ["HOME"] = os.environ["USERPROFILE"] = temp
        import demo_photos
        from live2motion import find_ffmpeg
        photos = Path(temp) / "Summer 2026"
        demo_photos.make(photos, count, find_ffmpeg(), broken=(count - 1,),
                         faces={3: {}, 6: {"eyes_open": False}, 9: {"smile": False, "backdrop": 4}})
        (photos / "IMG_9999.JPG").write_bytes((photos / "IMG_0001.JPG").read_bytes())
        run(out, photos, count)


def run(out, photos, count):
    from PIL import ImageGrab
    begun = time.monotonic()
    from live2motion_window import App
    app = App("v0-test")
    app.update()
    print(f"window open after {time.monotonic() - begun:.2f} s, scale {app.scale:.2f}")
    app.attributes("-topmost", True)
    app.geometry("+0+0")
    errors = []

    def fail(kind, error, trace):
        """Tk only prints callback errors, which would leave the window open forever."""
        errors.append(error)
        traceback.print_exception(kind, error, trace)
        app.destroy()

    app.report_callback_exception = fail

    def grab(name):
        app.update_idletasks()
        x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(out / f"{name}.png")
        for button in (app.main_btn, app.best_btn, app.back_btn, app.cancel_btn, app.empty_btn):
            if button.winfo_ismapped():
                assert button.winfo_rooty() + button.winfo_height() <= y + h, f"{name}: {button['text']} is cut off"
                assert button.winfo_width() >= button.box[0], f"{name}: {button['text']} is squeezed"
        print(f"{name}: {app.headline['text']} | {app.detail['text']}")

    def until(what, test, seconds=60):
        """Wait inside the running window, so that it keeps working meanwhile."""
        limit = time.monotonic() + seconds
        while not test():
            assert time.monotonic() < limit, f"gave up waiting for: {what}"
            yield 50

    def steps():
        yield 600
        assert app.state_name == "empty"
        grab("1-start")
        app._dropped(app.tk.call("list", str(photos / "IMG_0001.JPG")))
        yield from until("photos found", lambda: app.state_name == "ready")
        yield from until("thumbnails", lambda: all(app.wall.shown[i].thumb for i in app.wall._visible()))
        assert app.main_btn["text"] == f"Convert {count} photos", app.main_btn["text"]
        yield 300
        grab("2-ready")
        app.wall._point(type("Pointer", (), {"x": app.wall.left + 20, "y": 20}))
        yield from until("photo playing", lambda: app.wall.clip and len(app.wall.clip.frames) > 5)
        app.wall._point(None)
        app.toggle_options()
        yield 300
        grab("3-options")
        app.geometry(f"{app.px(820)}x{app.px(560)}")
        yield 700
        app.toggle_options()
        yield 300
        grab("4-smallest")
        app.geometry(f"{min(app.px(1120), app.winfo_screenwidth())}x{min(app.px(780), app.winfo_screenheight() - 80)}")
        yield 700
        app.find_best()
        yield from until("best photos", lambda: app.state_name == "picks")
        assert [Path(t.photo).stem for t in app.wall.shown] == ["IMG_0003", "IMG_0009"], app.headline["text"]
        yield 300
        grab("4b-dp-photos")
        app.wall._toggle(1)
        app.save_picks()
        yield from until("DP photo saved", lambda: app.main_btn["text"] == "Open DP photos")
        assert [p.name for p in (Path(app.output_path.get()) / "DP_Photos").iterdir()] == ["IMG_0003_DP.jpg"]
        app.show_picks("post")
        yield 300
        grab("4c-instagram-photos")
        posts = {f"{Path(t.photo).stem}_Insta.jpg" for t in app.wall.shown}
        assert posts, app.headline["text"]
        app.save_picks()
        yield from until("Instagram photos saved", lambda: app.main_btn["text"] == "Open Instagram photos")
        assert {p.name for p in (Path(app.output_path.get()) / "Instagram_Photos").iterdir()} == posts
        app.leave_picks()
        yield 500
        assert app.state_name == "ready" and app.main_btn["text"] == f"Convert {count} photos"
        app.start()
        yield from until("some photos done", lambda: len(app.results) >= count * .4)
        grab("5-converting")
        yield from until("finish", lambda: app.state_name == "finished", 120)
        yield 400
        grab("6-finish-sweep")
        yield 1500
        grab("7-finished")
        assert app.headline["text"] == f"{count - 1} photos converted", app.headline["text"]
        app.toggle_problems()
        assert len(app.wall.shown) == 1
        app.wall._open(0)
        yield 900
        grab("8-problem")
        app.viewer.close()
        app.toggle_problems()
        yield 300
        app.wall._open(0)
        yield from until("viewer playing", lambda: app.viewer.clip and len(app.viewer.clip.frames) > 5)
        yield 1000
        grab("9-viewer")
        app.viewer.close()
        app.open_folder(str(photos), app.output_path.get())
        yield from until("same folder again", lambda: app.state_name == "ready")
        assert app.main_btn["text"] == "Convert 1 photo", app.main_btn["text"]
        yield 500
        app.preserve_hdr.set(False)         # and once more without HDR, into a new folder
        app.output_path.set(str(photos) + " SDR")
        app.start()
        yield from until("finish without HDR", lambda: app.state_name == "finished", 120)
        assert app.detail["text"] == "1 could not be converted.", app.detail["text"]
        app.on_close()

    script = steps()

    def advance():
        wait = next(script, None)
        if wait is not None:
            app.after(wait, advance)

    app.after(0, advance)
    app.mainloop()
    if errors:
        sys.exit(1)
    check_hdr_post(photos)


def check_hdr_post(folder):
    """An HDR photo stays HDR when it is saved for Instagram. Needs the HDR encoder, which only Windows builds have."""
    from live2motion_ultrahdr import find_bridge
    if find_bridge() is None:
        print("HDR for Instagram: not checked, no encoder here")
        return
    sys.path.insert(0, str(ROOT / "tests"))
    from live2motion_picks import POST, Verdict, frame_post, save
    from test_live2motion_picks import hdr_photo
    photo = folder / "HDR.HEIC"
    photo.write_bytes(hdr_photo((960, 1920)))
    saved, hdr = save(photo, Verdict(90, frame_post(960, 1920)), folder / "hdr", POST)
    from PIL import Image
    with Image.open(saved) as picture:
        assert hdr and picture.size == (960, 1280), (hdr, picture.size)
    assert b"hdrgm" in saved.read_bytes(), "no gain map in the saved photo"
    print("HDR for Instagram: kept")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
