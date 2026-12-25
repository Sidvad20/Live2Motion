"""Use the real app window on made-up Live Photos, and save pictures of each step.

Usage: python packaging/capture_gui.py OUTPUT_FOLDER [PHOTO_COUNT]

Fails if a step does not happen or a button is cut off. Runs with a throwaway
home folder, so it never touches saved settings.
"""
import json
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
        come_back(photos)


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
        controls = [c for c in app.showing.controls if c.shown and c.box[0]]
        for control in controls:
            assert 0 <= control.x and control.x + control.box[0] <= w and control.y + control.box[1] <= h, \
                f"{name}: {getattr(control, 'text', 'a control')} is cut off"
            for other in controls:
                assert other is control or not (abs(2 * (control.x - other.x) + control.box[0] - other.box[0]) < control.box[0] + other.box[0] and
                                                abs(2 * (control.y - other.y) + control.box[1] - other.box[1]) < control.box[1] + other.box[1]), \
                    f"{name}: two controls overlap"
        print(f"{name}: {app.headline} | {app.detail}")

    def until(what, test, seconds=60):
        """Wait inside the running window, so that it keeps working meanwhile."""
        limit = time.monotonic() + seconds
        while not test():
            assert time.monotonic() < limit, f"gave up waiting for: {what}"
            yield 50

    def steps():
        yield 1300
        assert app.state_name == "empty"
        grab("1-start")
        app._dropped(app.tk.call("list", str(photos / "IMG_0001.JPG")))
        yield from until("photos found", lambda: app.state_name == "ready")
        yield from until("thumbnails", lambda: all(app.wall.shown[i].thumb for i in app.wall._visible()))
        assert app.main_btn.text == f"Convert {count} photos", app.main_btn.text
        yield 300
        grab("2-ready")
        app.wall._pointer(type("Pointer", (), {"x": 20, "y": app.px(300)}))
        yield from until("photo playing", lambda: app.wall.clip and len(app.wall.clip.frames) > 5)
        app.wall._pointer(None)
        app.toggle_options()
        yield 300
        grab("3-options")
        app.geometry(f"{app.px(820)}x{app.px(560)}")
        yield 700
        app.toggle_options()
        yield 300
        grab("4-smallest")
        app.geometry(f"{min(app.px(1180), app.winfo_screenwidth())}x{min(app.px(780), app.winfo_screenheight() - 80)}")
        yield 700
        app.find_best()
        yield from until("best photos", lambda: app.state_name == "picks")
        assert [Path(t.photo).stem for t in app.gallery.shown] == ["IMG_0003", "IMG_0009"], app.headline
        yield 300
        grab("4b-dp-photos")
        app.gallery.toggle(1)
        app.save_picks()
        yield from until("DP photo saved", lambda: app.save_btn.text == "Open DP photos")
        assert [p.name for p in (Path(app.output_path.get()) / "DP_Photos").iterdir()] == ["IMG_0003_DP.jpg"]
        app.show_picks("post")
        yield 300
        grab("4c-instagram-photos")
        posts = {f"{Path(t.photo).stem}_Insta.jpg" for t in app.gallery.shown}
        assert posts, app.headline
        app.save_picks()
        yield from until("Instagram photos saved", lambda: app.save_btn.text == "Open Instagram photos")
        assert {p.name for p in (Path(app.output_path.get()) / "Instagram_Photos").iterdir()} == posts
        app.leave_picks()
        yield 500
        assert app.state_name == "ready" and app.main_btn.text == f"Convert {count} photos"
        app.start()
        yield from until("some photos done", lambda: len(app.results) >= count * .4)
        grab("5-converting")
        yield from until("finish", lambda: app.state_name == "finished", 120)
        yield 400
        grab("6-finish-sweep")
        yield 1500
        grab("7-finished")
        assert app.headline == f"{count - 1} photos converted", app.headline
        app.geometry(f"{app.px(820)}x{app.px(560)}")
        yield 700
        grab("7b-finished-smallest")
        app.geometry(f"{min(app.px(1180), app.winfo_screenwidth())}x{min(app.px(780), app.winfo_screenheight() - 80)}")
        yield 700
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
        assert app.main_btn.text == "Convert 1 photo", app.main_btn.text
        yield 500
        app.preserve_hdr.set(False)         # and once more without HDR, into a new folder
        app.output_path.set(str(photos) + " SDR")
        app.start()
        yield from until("finish without HDR", lambda: app.state_name == "finished", 120)
        assert app.detail == "1 could not be converted.", app.detail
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


def come_back(photos):
    """Open the app the way it opens for someone who has used it before, with what it remembered."""
    from live2motion_window import SETTINGS, App
    nothing = photos.parent / "No photos"
    nothing.mkdir()
    results = str(photos) + " SDR"      # where the last run left converted photos
    used = {"settings_version": 5, "output": results, "preserve_hdr": True, "archive_originals": False, "workers": ""}
    for what, saved, state in (
            ("a folder", {**used, "input": str(photos)}, "ready"),
            ("a folder, from v1.5.4", {"settings_version": 4, "samsung": True, "input": str(photos), "output": ""}, "ready"),
            ("originals are moved", {**used, "input": str(photos), "archive_originals": True}, "ready"),
            ("a folder without photos", {**used, "input": str(nothing)}, "empty"),
            ("a folder that is gone", {**used, "input": str(photos.parent / "Gone")}, "empty"),
            ("no folder", {**used, "input": "", "output": ""}, "empty"),
            ("a damaged settings file", "{not json", "empty")):
        SETTINGS.write_text(saved if isinstance(saved, str) else json.dumps(saved), encoding="utf-8")
        app, errors = App("v0-test"), []
        app.report_callback_exception = lambda kind, error, trace: errors.append(error) or traceback.print_exception(kind, error, trace)
        limit = time.monotonic() + 30
        searching = app.state_name == "looking"
        while not errors and (app.state_name == "looking" or app.wall.tiles and not any(t.thumb for t in app.wall.tiles)):
            assert time.monotonic() < limit, f"gave up waiting, with {what} remembered"
            app.update()
            time.sleep(.01)
        app.update()
        assert not errors, f"failed with {what} remembered"
        assert app.state_name == state, (what, app.state_name)
        assert searching == (isinstance(saved, dict) and Path(saved["input"]).is_dir() and bool(saved["input"])), what
        app.on_close()
        print(f"opened with {what} remembered: {state}")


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
