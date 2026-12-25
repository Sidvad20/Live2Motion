"""The Live2Motion app window."""
import csv
import ctypes
import json
import os
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import ImageTk

from live2motion_controls import BLACK, GOLD, INK, LINE, MUTED, TEXT, TITLE, Button, Note, Pill, Switch, Toggle, live_mark
from live2motion_previews import Loader, photo_shape
from live2motion_wall import PhotoWall, Pick, PickStage, StartScreen, Tile, Viewer

SCRIPT = Path(__file__).with_name("live2motion.py")
SETTINGS = Path.home() / ".live2motion_gui.json"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
CONVERTED = ("converted", "converted_with_warning", "already_converted")


# ---- wording and settings, kept free of the window so they can be tested
def upgrade_settings(s):
    """Bring settings saved by an older version up to date, in place."""
    version = int(s.get("settings_version", 0) or 0)
    if version < 2:
        # Keep the safer file-handling default from v1.5.0.
        s["archive_originals"] = False
    if version < 5:
        # HDR falls back to a normal photo when it can't be kept, so it is on
        # for everyone.
        s["preserve_hdr"] = True
        s["settings_version"] = 5
    # HDR photos now play in Samsung Gallery without a setting of their own.
    s.pop("samsung", None)


def count_of(number, noun):
    return f"{number:,} {noun}" + ("" if number == 1 else "s")


def describe_outcome(results, total):
    """Headline and detail for a finished run, from the worker's result for each photo."""
    fresh = [r for r in results if r["status"] in CONVERTED and r["status"] != "already_converted"]
    earlier = sum(r["status"] == "already_converted" for r in results)
    failed = sum(r["status"] == "failed" for r in results)
    unmoved = sum(r["status"] in ("archive_failed", "archive_warning") for r in results)
    done = len(fresh) + unmoved
    if not done and earlier and not failed:
        return "Everything is already converted", f"{count_of(earlier, 'photo')} from an earlier run."
    if len(results) < total:
        headline = f"Stopped at {len(results):,} of {total:,}"
    elif not done:
        headline = f"{count_of(failed, 'photo')} could not be converted"
    else:
        headline = f"{count_of(done, 'photo')} converted"
    parts = []
    hdr = sum(r.get("image_mode") == "ULTRA_HDR" for r in fresh)
    lost = sum(bool(r.get("hdr_warning")) for r in fresh)
    if hdr:
        parts.append("All in HDR." if hdr == done else f"{hdr:,} in HDR.")
    if lost:
        parts.append(f"{count_of(lost, 'photo')} could not keep HDR.")
    if earlier:
        parts.append(f"{earlier:,} already done earlier.")
    if failed and (done or len(results) < total):
        parts.append(f"{failed:,} could not be converted.")
    if unmoved:
        parts.append(f"{count_of(unmoved, 'original')} could not be moved.")
    if len(results) < total:
        parts.append("Finished photos are kept, and are skipped next time.")
    return headline, " ".join(parts)


def describe_time_left(elapsed, done, total):
    seconds = elapsed / done * (total - done)
    if seconds < 10:
        return "A few seconds left"
    if seconds < 60:
        return f"About {round(seconds / 10) * 10:.0f} seconds left"
    if seconds < 5400:
        return f"About {count_of(round(seconds / 60), 'minute')} left"
    return f"About {count_of(round(seconds / 3600), 'hour')} left"


def describe_picks(kind, number, good_enough, unreadable=0):
    """Headline and detail for the photos chosen for one use."""
    missed = f" {count_of(unreadable, 'photo')} could not be opened." if unreadable else ""
    if kind == "dp":
        if not number:
            return "No clear faces found", "A DP needs one face, sharp and close enough to see." + missed
        if good_enough:
            return (count_of(number, "good DP photo"),
                    "Best first, framed for the circle. Untick the ones you don't want." + missed)
        headline = "Nothing stands out"
    else:
        if not number:
            return "Nothing to post here", "No photo is sharp and well lit enough." + missed
        if good_enough:
            return (f"{count_of(number, 'photo')} worth posting",
                    "Best first, as they look on your profile. They are saved at full size." + missed)
        headline = "Nothing stands out"
    return headline, (f"{'This is' if number == 1 else 'These are'} the closest. "
                      "Under this is what holds each one back.") + missed


def problem_in(result):
    """What went wrong with a photo, or an empty string."""
    if result["status"] in CONVERTED:
        return ""
    message = result.get("message") or "It could not be converted."
    if message.startswith("ffmpeg failed"):     # the technical log has ffmpeg's own words
        return "Not converted: its MOV video can't be read. It may be damaged, or not fully copied from the iPhone."
    return message


# ---- Windows niceties
def sharpen_for_windows():
    """Ask Windows for real pixels. Without this it stretches the window, and text blurs."""
    if os.name == "nt":
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass


def animations_allowed():
    """Follow the Windows setting that turns animation effects off."""
    if os.name != "nt":
        return True
    enabled = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    return bool(enabled.value)


class App(tk.Tk):
    def __init__(self, version):
        sharpen_for_windows()
        super().__init__()
        self.withdraw()
        self.version = version
        self.scale = max(1.0, self.winfo_fpixels("1i") / 96)
        self.title("Live2Motion")
        self.configure(bg=BLACK)
        width = min(self.px(1180), self.winfo_screenwidth() - self.px(40))
        height = min(self.px(780), self.winfo_screenheight() - self.px(100))
        left, top = (self.winfo_screenwidth() - width) // 2, max(0, (self.winfo_screenheight() - height) // 2 - self.px(30))
        self.geometry(f"{width}x{height}+{left}+{top}")
        self.minsize(min(width, self.px(820)), min(height, self.px(560)))
        self.mark = ImageTk.PhotoImage(live_mark(64, GOLD), master=self)
        self.iconphoto(True, self.mark)

        s = self._load()
        upgrade_settings(s)
        self.input_path = tk.StringVar(value=s.get("input", ""))
        self.output_path = tk.StringVar(value=s.get("output", ""))
        self.preserve_hdr = tk.BooleanVar(value=s.get("preserve_hdr", True))
        self.archive_originals = tk.BooleanVar(value=s.get("archive_originals", False))
        self.workers = s.get("workers", "")
        self.proc = None
        self.running = self.cancelled = self.closing = False
        self.search = 0
        self.results, self.total, self.started = [], 0, 0.0
        self.by_photo = {}
        self.log_lines, self.log_view = [], None
        self.state_name = "empty"
        self.headline = self.detail = ""

        # Worker threads never touch the window; they leave work here for it.
        self.inbox = queue.SimpleQueue()
        self.loader = Loader(lambda *job: self.inbox.put(job))
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._title_bar()
        self._drain()
        if self.input_path.get() and Path(self.input_path.get()).is_dir():
            self.open_folder(self.input_path.get(), self.output_path.get())
        else:
            self._show_empty()
        self.deiconify()
        if self.state_name == "empty":
            self.update_idletasks()
            self.empty.resized()
            self.empty.appear()

    def px(self, value):
        return round(value * self.scale)

    # ---- settings
    def _load(self):
        try:
            saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
            return saved if isinstance(saved, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self):
        try:
            SETTINGS.write_text(json.dumps({
                "settings_version": 5, "input": self.input_path.get(), "output": self.output_path.get(),
                "preserve_hdr": self.preserve_hdr.get(),
                "archive_originals": self.archive_originals.get(), "workers": self.workers,
            }), encoding="utf-8")
        except OSError:
            pass
        if hasattr(self, "unusual"):
            self._show_unusual()

    # ---- layout
    def _build(self):
        scale = self.scale
        moving = animations_allowed()
        self.stage = tk.Frame(self, bg=BLACK)
        self.stage.pack(fill="both", expand=True)

        self.empty = StartScreen(self.stage, scale=scale, motion=moving)
        self.empty_btn = Pill(self.empty, "Choose folder", self.pick_folder, "main")
        self.empty.dock = [self.empty_btn]

        self.wall = wall = PhotoWall(self.stage, self.loader, scale=scale, motion=moving, on_open=self._view)
        self.change_btn = Pill(wall, "Change folder", self.pick_folder)
        self.options_btn = Pill(wall, "Options", self.toggle_options)
        self.hdr_switch = Toggle(wall, "Keep HDR", self.preserve_hdr, self._save)
        self.unusual = Note(wall)
        self.problems_btn = Pill(wall, "Show problems", self.toggle_problems, "bare")
        self.second_btn = Pill(wall, "Convert another folder", self.pick_folder, "bare")
        self.best_btn = Pill(wall, "Find best photos (beta)", self.find_best, "bare")
        self.main_btn = Pill(wall, "Convert", self.start, "main")
        self.cancel_btn = Pill(wall, "Cancel", self.cancel)

        self.gallery = PickStage(self.stage, self.loader, scale=scale, on_open=self._view, on_pick=self._picks_changed)
        self.tabs = {kind: Pill(self.gallery, text, lambda kind=kind: self.show_picks(kind), "tab")
                     for kind, text in (("dp", "DP"), ("post", "Instagram"))}
        self.back_btn = Pill(self.gallery, "Back to all photos", self.leave_picks, "bare")
        self.save_btn = Pill(self.gallery, "Save", self.save_picks, "main")
        self.showing = self.empty       # one of the three at a time

        self._build_options()
        self.viewer = Viewer(self, self.loader, scale=scale, describe=self._describe, reveal=self._reveal,
                             on_close=lambda: self.showing.focus_set())
        self.bind("<Escape>", self._escape)
        self._accept_drops()

    def _build_options(self):
        px, scale = self.px, self.scale
        self.sheet = tk.Frame(self, bg=BLACK)
        tk.Frame(self.sheet, bg=LINE, width=max(1, px(1))).pack(side="left", fill="y")
        inside = tk.Frame(self.sheet, bg=BLACK)
        inside.pack(fill="both", expand=True, padx=px(28), pady=px(26))
        self.sheet_first = Button(inside, "Done", self.toggle_options, scale=scale)
        self.sheet_first.pack(side="bottom", anchor="e")
        tk.Label(inside, text="Options", bg=BLACK, fg=INK, font=(TITLE, 18)).pack(anchor="w", pady=(0, px(18)))
        tk.Label(inside, text="Save converted photos in", bg=BLACK, fg=INK, font=(TITLE, 11)).pack(anchor="w")
        self.save_note = tk.Label(inside, textvariable=self.output_path, bg=BLACK, fg=MUTED, font=(TEXT, 10),
                                  wraplength=px(320), justify="left")
        self.save_note.pack(anchor="w", pady=(px(2), px(8)))
        self.output_btn = Button(inside, "Choose folder", self.pick_output, scale=scale)
        self.output_btn.pack(anchor="w", pady=(0, px(22)))
        self.option_switches = [
            Switch(inside, "Move originals when done", self.archive_originals, self._save, scale=scale, wrap=260,
                   note="Moves each converted photo and its video into Original_Pairs, beside the results."),
        ]
        for switch in self.option_switches:
            switch.pack(anchor="w", fill="x", pady=(0, px(14)))
        Button(inside, "Technical log", self.show_log, scale=scale, quiet=True).pack(anchor="w", pady=(px(6), 0))
        tk.Label(inside, text=f"Live2Motion {self.version}. Photos never leave this PC.", bg=BLACK, fg=MUTED,
                 font=(TEXT, 9)).pack(anchor="w", pady=(px(14), 0))

    def _title_bar(self):
        """A black title bar, so the window is one piece."""
        if os.name != "nt":
            return
        try:
            self.update_idletasks()
            window = ctypes.windll.user32.GetParent(self.winfo_id())
            for attribute, value in ((20, 1), (35, 0x000000), (34, 0x000000)):
                value = ctypes.c_int(value)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(window, attribute, ctypes.byref(value), ctypes.sizeof(value))
        except (OSError, AttributeError):
            pass

    def _accept_drops(self):
        try:
            from tkinterdnd2 import DND_FILES, TkinterDnD
            TkinterDnD._require(self)
            self.tk.call("tkdnd::drop_target", "register", self._w, (DND_FILES,))
        except (ImportError, RuntimeError, tk.TclError):
            self.can_drop = False       # "Choose folder" still works
            return
        self.can_drop = True
        for event, action in (("<<DropEnter>>", lambda *_: self._drop_glow(True)),
                              ("<<DropPosition>>", lambda *_: "copy"),
                              ("<<DropLeave>>", lambda *_: self._drop_glow(False))):
            self.tk.call("bind", self._w, event, self.register(action))
        self.tk.call("bind", self._w, "<<Drop>>", self.register(self._dropped) + " %D")

    def _drop_glow(self, on):
        self.empty.glow(on)
        return "refuse_drop" if self.running else "copy"

    def _dropped(self, data):
        self._drop_glow(False)
        paths = [Path(p) for p in self.tk.splitlist(data)]
        if paths and not self.running:
            folder = paths[0] if paths[0].is_dir() else paths[0].parent
            self.after(1, self.open_folder, str(folder))
        return "copy"

    # ---- which controls are showing
    def _set_state(self, name):
        """name is empty, looking, ready, converting, finished, judging or picks."""
        self.state_name = name
        self.showing = {"empty": self.empty, "picks": self.gallery}.get(name, self.wall)
        for surface in (self.empty, self.wall, self.gallery):
            if surface is not self.showing:
                surface.pack_forget()
        if not self.showing.winfo_manager():
            self.showing.pack(fill="both", expand=True)
        if name in ("ready", "looking"):
            self._show_unusual()
            self.wall.set_controls([self.change_btn, self.options_btn], [self.hdr_switch, self.unusual] + (
                [self.best_btn, self.main_btn] if name == "ready" else []))
        if name == "ready":
            self.main_btn.command = self.start
            self.main_btn.set_enabled(True)
        if name in ("converting", "judging"):
            self.cancel_btn.command = self.cancel if name == "converting" else self.leave_picks
            self.cancel_btn.set_enabled(True)
            self.wall.set_controls(dock=[self.cancel_btn])
        self._say(self.headline, self.detail)

    def _show_unusual(self):
        """A setting that moves files should never be on and out of sight."""
        self.unusual.set_text("Originals will be moved." if self.archive_originals.get() else "")

    def _show_empty(self, title="", note=""):
        welcome = "Drop your\niPhone photos" if self.can_drop else "Choose your\niPhone photos"
        self.empty_btn.set_text("Choose another folder" if note else "Choose folder")
        self._set_state("empty")
        self.empty.invite(title or welcome, note or "Or choose the folder that holds them. Each photo needs its MOV video beside it.",
                          large=not title)

    # ---- choosing photos
    def pick_folder(self):
        chosen = filedialog.askdirectory(title="Choose your iPhone photos folder", initialdir=self.input_path.get() or None)
        if chosen:
            self.open_folder(chosen)

    def pick_output(self):
        chosen = filedialog.askdirectory(title="Choose where to save the converted photos")
        if not chosen:
            return
        if self.input_path.get() and Path(chosen).resolve() == Path(self.input_path.get()).resolve():
            messagebox.showinfo("Choose another folder", "Converted photos need a folder of their own, "
                                "not the one that holds your iPhone photos.")
            return
        self.output_path.set(chosen)
        self._save()
        if self.input_path.get() and self.state_name != "empty":
            self.open_folder(self.input_path.get(), chosen)

    def open_folder(self, folder, output=None):
        """Find the Live Photos in a folder and hang them on the wall."""
        source = Path(folder)
        same = output and Path(output).resolve() == source.resolve()
        output = output if output and not same else str(source.parent / (source.name + "_MotionPhotos"))
        self.input_path.set(str(source))
        self.output_path.set(output)
        self._save()
        self.search += 1
        search = self.search
        self.wall.show([])
        self._progress(0)
        self._set_state("looking")
        self._say("Looking for Live Photos...", str(source))

        def look():
            try:
                from live2motion import scan
                pairs, photos, videos = scan(source, Path(output))
                earlier = self._earlier_results(Path(output))
                shapes = self._shapes([photo for photo, _video in pairs])
                self.inbox.put((self._found, search, source, pairs, shapes, len(photos) + len(videos), earlier))
            except OSError as exc:
                self.inbox.put((self._unreadable, search, exc))

        threading.Thread(target=look, daemon=True).start()

    @staticmethod
    def _shapes(photos):
        """The shape of each photo. On a slow drive the rest are taken to be upright, and cut to fit."""
        limit = time.monotonic() + 2
        return [photo_shape(photo) if time.monotonic() < limit else 3 / 4 for photo in photos]

    @staticmethod
    def _earlier_results(output):
        """Photos this output folder already holds, from the last run's report."""
        try:
            with (output / "conversion_report.csv").open(newline="", encoding="utf-8-sig") as stream:
                return {r["photo"]: r for r in csv.DictReader(stream)
                        if r.get("status") in CONVERTED and r.get("output") and Path(r["output"]).is_file()}
        except (OSError, csv.Error, UnicodeError, KeyError):
            return {}

    def _unreadable(self, search, error):
        if search == self.search:
            self._show_empty("That folder can't be opened", str(error))

    def _found(self, search, source, pairs, shapes, skipped, earlier):
        if search != self.search:
            return
        if not pairs:
            self._show_empty(f"No Live Photos in {source.name or source}",
                             "Each photo needs its MOV video beside it, with the same name, like IMG_1234.HEIC and IMG_1234.MOV.")
            return
        tiles = []
        for (photo, video), shape in zip(pairs, shapes):
            tile = Tile(str(photo), str(video), shape)
            before = earlier.get(tile.photo)
            if before:
                self._apply(tile, before)
            tiles.append(tile)
        self.by_photo = {tile.photo: tile for tile in tiles}
        fresh = sum(not tile.status for tile in tiles)
        notes = [f"In {source.name or source}."]
        if fresh < len(tiles):
            notes.append(f"{len(tiles) - fresh:,} already converted.")
        if skipped:
            notes.append(f"{count_of(skipped, 'other file')} without a matching photo or video will be skipped.")
        self._say(count_of(len(tiles), "Live Photo"), " ".join(notes))
        self.convert_words = "Convert again" if not fresh else f"Convert {count_of(fresh, 'photo')}"
        self.main_btn.set_text(self.convert_words)
        self._set_state("ready")
        self.wall.show(tiles)
        self.update_idletasks()
        self.wall.layout()

    def _say(self, headline, detail):
        self.headline, self.detail = headline, detail
        self.showing.say(headline, detail, counting=self.state_name in ("converting", "judging"))

    def _progress(self, share):
        self.share = share
        self.wall.progress(share)

    @staticmethod
    def _apply(tile, result):
        tile.status = "problem" if problem_in(result) else "done"
        tile.hdr = result.get("image_mode") == "ULTRA_HDR"
        tile.output = "" if result["status"] == "failed" else result.get("output") or ""
        warnings = " ".join(x for x in (result.get("hdr_warning"), result.get("video_warning")) if x)
        tile.message = problem_in(result) or warnings

    def _describe(self, tile):
        if isinstance(tile, Pick):
            return tile.words
        if tile.status == "problem":
            return tile.message
        if tile.status == "done":
            return ("Converted, with HDR." if tile.hdr else "Converted.") + (" " + tile.message if tile.message else "")
        return "Not converted yet."

    # ---- converting
    def start(self):
        folder, out = Path(self.input_path.get()), Path(self.output_path.get())
        if self.running or not self.wall.tiles:
            return
        if not folder.is_dir():
            self._show_empty("That folder is gone", f"{folder} can't be found. If it is on a phone or drive, connect it again.")
            return
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Can't save there", f"{out} can't be created. Choose another folder in Options.\n\n{exc}")
            return
        self._save()
        self._close_options()
        try:
            workers = max(1, int(self.workers))
        except (TypeError, ValueError):
            workers = min(8, os.cpu_count() or 4)
        arguments = [str(folder), "-o", str(out), "-j", str(workers), "--gui"]
        for flag, variable in (("--archive-originals", self.archive_originals), ("--preserve-hdr", self.preserve_hdr)):
            if variable.get():
                arguments.append(flag)
        frozen = getattr(sys, "frozen", False)
        command = [sys.executable, "--l2m-worker", *arguments] if frozen else [sys.executable, str(SCRIPT), *arguments]

        self.running, self.cancelled = True, False
        self.results, self.total, self.started = [], len(self.wall.tiles), time.monotonic()
        self.asked_for_hdr = self.preserve_hdr.get()
        self.wall.filter(None)
        self.wall.lights_down()
        self._progress(0)
        self._set_state("converting")
        self._say(f"0 of {self.total:,}", "Getting started")
        self.write_log("\n$ " + subprocess.list2cmdline(command) + "\n")
        threading.Thread(target=self._run_worker, args=(command, frozen), daemon=True).start()

    def _run_worker(self, command, frozen):
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        code, log_path = -1, None
        try:
            if frozen:
                # Windowed builds have no console streams, so the worker writes to a file.
                handle, name = tempfile.mkstemp(prefix="live2motion-", suffix=".log")
                os.close(handle)
                log_path = Path(name)
                env["LIVE2MOTION_WORKER_LOG"] = name
                self.proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL, env=env, creationflags=NO_WINDOW,
                                             start_new_session=True)
                with log_path.open(encoding="utf-8", errors="replace") as log:
                    rest = ""
                    while True:
                        ended = self.proc.poll() is not None
                        text = log.read()
                        *lines, rest = (rest + text).split("\n")     # a line may be half written
                        for line in lines:
                            self.inbox.put((self._worker_said, line))
                        if ended and not text:
                            break
                        if not text:
                            time.sleep(.05)
            else:
                self.proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                             encoding="utf-8", errors="replace", bufsize=1, env=env, creationflags=NO_WINDOW,
                                             start_new_session=True)
                for line in self.proc.stdout:
                    self.inbox.put((self._worker_said, line.rstrip("\n")))
            code = self.proc.wait()
        except OSError as exc:
            self.inbox.put((self._worker_said, f"The converter could not start: {exc}"))
        finally:
            self.proc = None
            if log_path:
                log_path.unlink(missing_ok=True)
            self.inbox.put((self._finished, code))

    def _worker_said(self, line):
        if line.startswith("PROGRESS "):
            return
        if not line.startswith("RESULT "):
            self.write_log(line + "\n")
            return
        result = json.loads(line[7:])
        if not self.asked_for_hdr:
            result["hdr_warning"] = ""      # the person turned HDR off, so it is not news
        self.results.append(result)
        tile = self.by_photo.get(result["photo"])
        if tile:
            self._apply(tile, result)
            self.wall.light(tile)
        done = len(self.results)
        self._progress(done / max(1, self.total))
        detail = self.detail
        if done >= 4 and not self.cancelled:
            detail = describe_time_left(time.monotonic() - self.started, done, max(done, self.total))
        self._say(f"{done:,} of {self.total:,}", detail)

    def _finished(self, code):
        self.running = False
        if self.closing:
            return
        headline, detail = describe_outcome(self.results, self.total)
        problems = any(t.status == "problem" for t in self.wall.tiles)
        complete = len(self.results) >= self.total
        if not complete and not self.cancelled:
            detail = "The converter stopped early. Options has the technical log. " + detail
        self._progress(1 if complete else len(self.results) / max(1, self.total))
        self._show_finished()
        self._say(headline, detail)
        self.wall.lights_up(wave=complete and not problems)
        if self.focus_displayof() is None:
            self._ask_for_attention()

    def _show_finished(self):
        self._set_state("finished")
        complete = len(self.results) >= self.total
        problems = any(t.status == "problem" for t in self.wall.tiles)
        self.problems_btn.set_text("Show problems")
        if complete and any(t.output for t in self.wall.tiles):
            self.main_btn.set_text("Open converted photos")
            self.main_btn.command = self.open_output
        else:
            self.main_btn.set_text("Try again" if complete or not self.cancelled else "Carry on")
            self.main_btn.command = self.start
        self.main_btn.set_enabled(True)
        self.wall.set_controls([self.options_btn], [self.problems_btn] * problems + [self.second_btn, self.best_btn, self.main_btn])

    def _ask_for_attention(self):
        if os.name == "nt":
            ctypes.windll.user32.FlashWindow(ctypes.windll.user32.GetParent(self.winfo_id()), True)

    def toggle_problems(self):
        showing_all = len(self.wall.shown) == len(self.wall.tiles) and self.problems_btn.text == "Show problems"
        self.wall.filter((lambda t: t.status == "problem") if showing_all else None)
        self.problems_btn.set_text("Show all photos" if showing_all else "Show problems")

    def cancel(self):
        process = self.proc
        if not process:
            return
        self.cancelled = True
        self.cancel_btn.set_enabled(False)
        self._say(self.headline, "Stopping")
        try:
            if os.name == "nt":      # also stops the worker's own processes
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, creationflags=NO_WINDOW)
            else:
                os.killpg(process.pid, signal.SIGTERM)
        except OSError:
            pass

    # ---- the best photos
    def find_best(self):
        """Look through the photos for the ones that would make a good DP or post."""
        self._close_options()
        self.before = self.state_name, self.headline, self.detail, self.share
        self.search += 1
        search, tiles = self.search, self.wall.tiles
        self.wall.filter(None)
        waiting = [t for t in tiles if t.verdicts is None]
        self.judged, self.to_judge, self.started = 0, len(waiting), time.monotonic()
        if not waiting:
            self._choose_picks()
            return
        self._progress(0)
        self._set_state("judging")
        self._say(f"0 of {len(waiting):,}", "Looking at faces, light, colour and sharpness")
        from live2motion_picks import judge_all
        judge_all([self._file_of(t) for t in waiting],
                  lambda number, verdicts: self.inbox.put((self._judged, search, waiting[number], verdicts)),
                  lambda: search == self.search)

    @staticmethod
    def _file_of(tile):
        """The original, or the converted photo if the original was moved."""
        return tile.output if tile.output and not Path(tile.photo).is_file() else tile.photo

    def _judged(self, search, tile, verdicts):
        tile.verdicts = verdicts
        if search != self.search:
            return
        self.judged += 1
        self._progress(self.judged / self.to_judge)
        detail = self.detail
        if self.judged >= 8:
            detail = describe_time_left(time.monotonic() - self.started, self.judged, self.to_judge)
        self._say(f"{self.judged:,} of {self.to_judge:,}", detail)
        if self.judged == self.to_judge:
            self._choose_picks()

    def _choose_picks(self):
        from io import BytesIO
        from PIL import Image
        from live2motion_picks import choose
        self.picks, self.pick_words = {}, {}
        unreadable = sum(t.verdicts is None for t in self.wall.tiles)
        for kind in ("dp", "post"):
            chosen, good_enough = choose([(t.photo, t.verdicts and t.verdicts[kind]) for t in self.wall.tiles], kind)
            self.picks[kind] = []
            for photo, verdict in chosen:
                tile = self.by_photo[photo]
                self.picks[kind].append(Pick(
                    tile.photo, tile.video, output=tile.output, words=verdict.words(), verdicts=tile.verdicts,
                    look=Image.open(BytesIO(verdict.preview)).convert("RGB"), shown=verdict.shown, picked=good_enough))
            self.pick_words[kind] = describe_picks(kind, len(chosen), good_enough, unreadable)
        self._progress(0)
        self._set_state("picks")
        self.show_picks("dp" if self.picks["dp"] or not self.picks["post"] else "post")

    def show_picks(self, kind):
        """Switch between the DP and the Instagram picks."""
        self.kind = kind
        self._say(*self.pick_words[kind])
        for name, button in self.tabs.items():
            button.set_chosen(name == kind)
        self.gallery.show(self.picks[kind], circles=kind == "dp")
        self._picks_changed()
        self.gallery.focus_set()

    def _picks_changed(self):
        number = sum(t.picked for t in self.gallery.shown)
        what = "DP photo" if self.kind == "dp" else "photo"
        self.save_btn.command = self.save_picks
        self.save_btn.set_text((f"Save {count_of(number, what)}" if number else f"Save {what}s")
                               + ("" if self.kind == "dp" else " for Instagram"))
        self.save_btn.set_enabled(number > 0)
        self.gallery.set_controls(self.tabs.values(), [self.back_btn] + [self.save_btn] * bool(self.gallery.shown), joined=True)

    def leave_picks(self):
        self.search += 1        # stops the search, if it is still going
        name, headline, detail, share = self.before
        self.picks = {}
        self._progress(share)
        if name == "finished":
            self._show_finished()
        else:
            self.main_btn.set_text(self.convert_words)
            self._set_state(name)
        self._say(headline, detail)
        self.wall.filter(None)

    def save_picks(self):
        kind = self.kind
        folder = Path(self.output_path.get()) / ("DP_Photos" if kind == "dp" else "Instagram_Photos")
        search, picks = self.search, [p for p in self.picks[kind] if p.picked]
        for button in (self.save_btn, *self.tabs.values()):
            button.set_enabled(False)
        self.save_btn.set_text(f"Saving 1 of {len(picks)}")

        def work():
            from live2motion_picks import save
            saved, hdr, problem = 0, 0, ""
            for number, pick in enumerate(picks, 1):
                self.inbox.put((self._saving, search, number, len(picks)))
                try:
                    _path, has_hdr = save(self._file_of(pick), pick.verdicts[kind], folder, kind)
                    saved, hdr = saved + 1, hdr + has_hdr
                except Exception as exc:        # carry on with the others
                    problem = str(exc)
            self.inbox.put((self._saved_picks, search, folder, saved, hdr, len(picks), problem))

        threading.Thread(target=work, daemon=True).start()

    def _saving(self, search, number, total):
        if search == self.search and self.state_name == "picks":
            self.save_btn.set_text(f"Saving {number} of {total}")

    def _saved_picks(self, search, folder, saved, hdr, wanted, problem):
        if search != self.search or self.state_name != "picks":
            return
        for button in self.tabs.values():
            button.set_enabled(True)
        if saved < wanted:
            messagebox.showerror("Not all photos were saved", f"{wanted - saved} could not be saved in {folder}.\n\n{problem}")
        if not saved:
            self._picks_changed()
            return
        kept = "" if not hdr else " All in HDR." if hdr == saved else f" {hdr:,} in HDR."
        self._say(f"{count_of(saved, 'DP photo' if self.kind == 'dp' else 'photo')} saved",
                  f"In {folder}.{kept} Your originals are unchanged.")
        self.save_btn.set_text("Open DP photos" if self.kind == "dp" else "Open Instagram photos")
        self.save_btn.command = lambda: self._open_path(folder)
        self.save_btn.set_enabled(True)

    # ---- looking at results
    def _view(self, index):
        self._close_options()
        self.viewer.open(self.showing.shown, index)

    def _reveal(self, tile):
        if os.name == "nt":
            subprocess.Popen(f'explorer /select,"{Path(tile.output)}"')
        else:
            self._open_path(Path(tile.output).parent)

    def open_output(self):
        self._open_path(Path(self.output_path.get()) / "Motion_Photos")

    @staticmethod
    def _open_path(path):
        try:
            if os.name == "nt":
                os.startfile(str(path))
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
        except OSError as exc:
            messagebox.showerror("Can't open the folder", f"{path}\n\n{exc}")

    def toggle_options(self):
        if self.sheet.winfo_manager():
            self._close_options()
        else:
            self.sheet.place(relx=1, rely=0, anchor="ne", width=self.px(380), relheight=1)
            self.sheet.lift()
            self.sheet_first.focus_set()

    def _close_options(self):
        self.sheet.place_forget()

    def _escape(self, _event):
        if self.viewer.tiles:
            self.viewer.close()
        else:
            self._close_options()

    def write_log(self, text):
        self.log_lines = [*self.log_lines[-1500:], text]
        if self.log_view and self.log_view.winfo_exists():
            self._append_log(text)

    def _append_log(self, text):
        self.log_view.configure(state="normal")
        self.log_view.insert("end", text)
        self.log_view.see("end")
        self.log_view.configure(state="disabled")

    def show_log(self):
        window = tk.Toplevel(self, bg=BLACK)
        window.title("Live2Motion technical log")
        window.geometry(f"{self.px(860)}x{self.px(460)}")
        self.log_view = tk.Text(window, bg=BLACK, fg=INK, font=("Consolas", 10), wrap="word", bd=0, highlightthickness=0,
                                padx=self.px(18), pady=self.px(14), insertbackground=INK)
        self.log_view.pack(fill="both", expand=True)
        self._append_log("".join(self.log_lines) or "Nothing has been converted since the app opened.\n")

    # ---- the rest
    def _drain(self):
        """Do the work other threads left for the window, a little at a time."""
        until = time.monotonic() + .02
        try:
            while time.monotonic() < until:
                action, *arguments = self.inbox.get_nowait()
                action(*arguments)
        except queue.Empty:
            pass
        finally:
            self.after(15, self._drain)

    def on_close(self):
        if self.running:
            if not messagebox.askyesno("Stop converting?", "Photos that are already done are kept. Stop and close?"):
                return
            self.closing = True
            self.cancel()
        self._save()
        self.destroy()
