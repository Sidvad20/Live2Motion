#!/usr/bin/env python3
"""Tkinter GUI for live2motion.py (keep both files in the same folder)."""
import csv
import ctypes
import json
import os
import platform
import re
import subprocess
import sys
import threading
import tempfile
import time
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_VERSION = "v1.5.4"
SCRIPT = Path(__file__).with_name("live2motion.py")
SETTINGS = Path.home() / ".live2motion_gui.json"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# Report status -> (what the Activity list calls it, colour tag, filter group)
STATUS_TEXT = {
    "planned": ("Ready to convert", "planned", "Ready"),
    "converted": ("Converted", "complete", "Converted"),
    "already_converted": ("Already converted", "complete", "Converted"),
    "converted_with_warning": ("Converted, see details", "warning", "Converted"),
    "failed": ("Not converted", "issue", "Problems"),
    "archive_failed": ("Converted, original not moved", "issue", "Problems"),
    "archive_warning": ("Converted, original not removed", "issue", "Problems"),
    "unmatched": ("Skipped", "unmatched", "Skipped"),
}


def upgrade_settings(s):
    """Bring settings saved by an older version up to date, in place."""
    if int(s.get("settings_version", 0) or 0) < 2:
        # Keep the safer file-handling default from v1.5.0.
        s["archive_originals"] = False
        s["settings_version"] = 2
    if int(s.get("settings_version", 0) or 0) < 3:
        s["samsung"] = True
        s["preserve_hdr"] = True
        s["settings_version"] = 3
    if int(s.get("settings_version", 0) or 0) < 4:
        # Google Photos Motion Photo playback is now the primary output.
        s["samsung"] = False
        s["preserve_hdr"] = False
        s["settings_version"] = 4
    if int(s.get("settings_version", 0) or 0) < 5:
        # HDR falls back to a normal photo when it can't be kept, so it is on
        # for everyone. Samsung mode moved to More options and starts off.
        s["samsung"] = False
        s["preserve_hdr"] = True
        s["settings_version"] = 5


def count_of(number, noun):
    return f"{number:,} {noun}" + ("" if number == 1 else "s")


def describe_folder(pairs, photos_only, videos_only):
    """Say what a chosen folder holds, before anything is converted."""
    if not pairs:
        return ("No Live Photos found here. Each photo needs its .MOV video "
                "in the same folder, with the same name.")
    text = count_of(pairs, "Live Photo") + " found."
    skipped = photos_only + videos_only
    if skipped:
        text += f" {count_of(skipped, 'other file')} will be skipped (no matching photo or video)."
    return text


def describe_result(summary):
    """Turn the worker's one-line summary into sentences for the finished message."""
    def number(pattern):
        found = re.search(r"(\d+) " + pattern, summary)
        return int(found.group(1)) if found else 0

    if summary.startswith("No matching"):
        return describe_folder(0, 0, 0)
    already, unmatched = number("already complete"), number("unmatched")
    lines = []
    if summary.startswith("Dry run:"):
        lines.append(f"{count_of(number('ready to convert'), 'photo')} ready to convert.")
    else:
        lines.append(f"{count_of(number('converted'), 'photo')} converted.")
        if number("kept"):
            lines.append(f"HDR kept in {number('kept'):,}.")
        if number("saved as SDR"):
            lines.append(f"HDR could not be kept in {number('saved as SDR'):,}. The Activity list says why.")
        if number("failed"):
            lines.append(f"{number('failed'):,} could not be converted. Convert again to retry.")
        if number("archive warnings"):
            lines.append(f"{count_of(number('archive warnings'), 'original')} could not be moved cleanly. "
                         "The Activity list has the details.")
    if already:
        lines.append(f"{already:,} already converted earlier.")
    if unmatched:
        lines.append(f"{count_of(unmatched, 'file')} skipped (no matching photo or video).")
    return "\n".join(lines)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Live2Motion")
        self.geometry("1040x720")
        self.minsize(880, 620)
        self.configure(bg="#000000")
        self.palette = {"bg": "#000000", "card": "#111111", "white": "#1A1A1A", "ink": "#F4F0E8", "muted": "#A9A29A", "accent": "#C5A46D", "mint": "#E8D7B5", "line": "#35302A", "soft": "#222222", "warning": "#D9A85F"}
        s = self._load()
        upgrade_settings(s)
        self.input_path = tk.StringVar(value=s.get("input", ""))
        self.output_path = tk.StringVar(value=s.get("output", str(Path.home() / "motion_photos")))
        self.h264 = tk.BooleanVar(value=s.get("h264", False))
        self.samsung = tk.BooleanVar(value=s.get("samsung", False))
        self.preserve_hdr = tk.BooleanVar(value=s.get("preserve_hdr", True))
        self.keep_structure = tk.BooleanVar(value=s.get("keep_structure", True))
        self.archive_originals = tk.BooleanVar(value=s.get("archive_originals", False))
        self.workers = tk.StringVar(value=str(s.get("workers", min(8, os.cpu_count() or 4))))
        self.proc = None
        self.cancelled = False
        self.history = s.get("history", [])[-30:]
        self.report_records = []
        self.queue_filter = tk.StringVar(value="All")
        self.queue_table = None
        self.queue_detail = None
        self.queue_rows = {}
        self.log_lines = []
        self.current_page = "Convert"
        self.current_run_dry_run = False
        self.folder_check = 0
        self.folder_check_timer = None
        self._refresh_report()
        self._build()
        for variable in (self.input_path, self.output_path):
            variable.trace_add("write", lambda *_: self._check_folder_soon())
        self._check_folder_soon()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(250, self._apply_native_titlebar_theme)

    # ---- settings
    def _load(self):
        try:
            return json.loads(SETTINGS.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save(self):
        try:
            SETTINGS.write_text(json.dumps({
                "settings_version": 5,
                "input": self.input_path.get(), "output": self.output_path.get(),
                "h264": self.h264.get(), "samsung": self.samsung.get(), "preserve_hdr": self.preserve_hdr.get(),
                "keep_structure": self.keep_structure.get(),
                "archive_originals": self.archive_originals.get(),
                "workers": self.workers.get(), "history": self.history[-30:],
            }), encoding="utf-8")
        except Exception:
            pass

    # ---- layout
    def _build(self):
        c = self.palette
        shell = tk.Frame(self, bg=c["bg"])
        shell.pack(fill="both", expand=True)
        shell.grid_rowconfigure(0, weight=1)
        shell.grid_columnconfigure(1, weight=1)

        sidebar = tk.Frame(shell, bg=c["card"], width=184,
                           highlightthickness=1, highlightbackground=c["line"])
        sidebar.grid(row=0, column=0, sticky="nsw")
        sidebar.grid_propagate(False)
        brand = tk.Frame(sidebar, bg=c["card"], padx=18, pady=22)
        brand.pack(fill="x")
        tk.Label(
            brand, text="◈  LIVE2MOTION", bg=c["card"], fg=c["accent"],
            font=("Segoe UI", 11, "bold")
        ).pack(anchor="w")
        tk.Label(
            brand, text="Live Photos to Motion Photos", bg=c["card"], fg=c["muted"],
            font=("Segoe UI", 8)
        ).pack(anchor="w", pady=(6, 0))

        self.pages = {}
        self.nav_buttons = {}
        for key, label in (("Convert", "Convert"), ("Queue", "Activity")):
            button = tk.Button(
                sidebar, text=label, anchor="w", highlightthickness=0,
                command=lambda p=key: self.show_page(p),
                bg=c["card"], fg=c["muted"],
                activebackground=c["soft"], activeforeground=c["ink"],
                relief="flat", bd=0, padx=18, pady=12, cursor="hand2",
                font=("Segoe UI", 10, "bold"),
            )
            button.pack(fill="x", padx=9, pady=3)
            self.nav_buttons[key] = button

        footer = tk.Frame(sidebar, bg=c["card"], padx=18, pady=18)
        footer.pack(side="bottom", fill="x")
        tk.Frame(footer, bg=c["line"], height=1).pack(fill="x", pady=(0, 11))
        tk.Label(
            footer, text=APP_VERSION, bg=c["card"], fg=c["accent"],
            font=("Segoe UI", 8, "bold")
        ).pack(anchor="w")
        tk.Label(
            footer, text="LOCAL PROCESSING", bg=c["card"], fg=c["muted"],
            font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", pady=(5, 0))

        main = tk.Frame(shell, bg=c["bg"])
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)
        header = tk.Frame(
            main, bg="#0B0B0B", padx=24, pady=15,
            highlightthickness=1, highlightbackground=c["line"]
        )
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        self.page_heading = tk.Label(
            header, text="Convert", bg="#0B0B0B", fg=c["ink"],
            font=("Segoe UI", 15, "bold")
        )
        self.page_heading.grid(row=0, column=0, sticky="w")
        self.top_status = tk.Label(
            header, text="●  READY", bg="#0B0B0B", fg="#75B895",
            font=("Segoe UI", 8, "bold")
        )
        self.top_status.grid(row=0, column=1, sticky="e")

        self.page_host = tk.Frame(main, bg=c["bg"], padx=24, pady=18)
        self.page_host.grid(row=1, column=0, sticky="nsew")
        self.page_host.grid_rowconfigure(0, weight=1)
        self.page_host.grid_columnconfigure(0, weight=1)
        for page in ("Convert", "Queue"):
            self.pages[page] = tk.Frame(self.page_host, bg=c["bg"])

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Glass.Horizontal.TProgressbar", troughcolor=c["soft"],
            background=c["accent"], bordercolor=c["soft"],
            lightcolor=c["accent"], darkcolor=c["accent"], thickness=8
        )
        style.configure(
            "L2M.Treeview", background=c["card"], fieldbackground=c["card"],
            foreground=c["ink"], borderwidth=0, rowheight=31,
            font=("Segoe UI", 9)
        )
        style.configure(
            "L2M.Treeview.Heading", background=c["soft"], foreground=c["accent"],
            relief="flat", font=("Segoe UI", 9, "bold")
        )
        style.map(
            "L2M.Treeview", background=[("selected", "#40372B")],
            foreground=[("selected", c["ink"])]
        )

        style.configure(
            "TScrollbar", background=c["line"], troughcolor=c["bg"], bordercolor=c["bg"],
            lightcolor=c["line"], darkcolor=c["line"], arrowcolor=c["muted"]
        )
        style.map("TScrollbar", background=[("disabled", c["card"]), ("active", c["muted"])])
        style.configure(
            "TCombobox", background=c["soft"], foreground=c["ink"], arrowcolor=c["ink"],
            bordercolor=c["line"], lightcolor=c["line"], darkcolor=c["line"]
        )
        style.map(
            "TCombobox", fieldbackground=[("readonly", c["white"])], foreground=[("readonly", c["ink"])],
            selectbackground=[("readonly", c["white"])], selectforeground=[("readonly", c["ink"])]
        )

        self._page_convert()
        self._page_queue()

        statusbar = tk.Frame(
            main, bg=c["card"], padx=18, pady=9,
            highlightthickness=1, highlightbackground=c["line"]
        )
        statusbar.grid(row=2, column=0, sticky="ew")
        statusbar.grid_columnconfigure(0, weight=1)
        tk.Label(
            statusbar, textvariable=self.status, bg=c["card"], fg=c["muted"],
            font=("Segoe UI", 8), anchor="w"
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            statusbar, text="NO CLOUD UPLOADS", bg=c["card"], fg=c["muted"],
            font=("Segoe UI", 8, "bold")
        ).grid(row=0, column=1, sticky="e")
        self.show_page("Convert")


    def _page_overview(self):
        c = self.palette
        page = self.pages["Overview"]
        page.pack(fill="both", expand=True)
        hero = tk.Frame(page, bg=c["bg"])
        hero.pack(fill="x", pady=(0, 18))
        hero.columnconfigure(0, weight=1)
        tk.Label(hero, text="Convert and organise your Live Photos.", bg=c["bg"], fg=c["ink"],
                 font=("Segoe UI", 23, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(hero, text="A careful local workflow for iPhone photos and Android Motion Photos.",
                 bg=c["bg"], fg=c["muted"], font=("Segoe UI", 10)).grid(row=1, column=0, sticky="w", pady=(5, 0))
        self._button(hero, "Scan folder", lambda: self.start(check_only=True)).grid(row=0, column=1, rowspan=2, sticky="e")

        folders = self._card(page, "01  ·  FOLDERS", "Choose your source and output root")
        self._folder_row(folders, "SOURCE", self.input_path, self.pick_input)
        self._folder_row(folders, "OUTPUT", self.output_path, self.pick_output)
        self.overview_metrics = tk.Frame(page, bg=c["bg"])
        self.overview_metrics.pack(fill="x", pady=(9, 8))
        self._render_overview_metrics()
        recent = self._card(page, "02  ·  RECENT ACTIVITY", "Latest batch")
        self.overview_recent = tk.Label(recent, text=self.history[-1].get("result", "No activity yet. Run a scan to see real results here.") if self.history else "No activity yet. Run a scan to see real results here.",
                                        bg=c["card"], fg=c["muted"], font=("Segoe UI", 10), anchor="w", justify="left", wraplength=850)
        self.overview_recent.pack(fill="x", pady=(3, 0))
        self._button(page, "Open conversion workspace", lambda: self.show_page("Convert"), secondary=True).pack(anchor="w", pady=(12, 0))

    def _folder_row(self, parent, label, variable, command):
        c = self.palette
        row = tk.Frame(parent, bg=c["card"])
        row.pack(fill="x", pady=6)
        tk.Label(row, text=label, width=10, anchor="w", bg=c["card"], fg=c["muted"],
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        entry = tk.Entry(row, textvariable=variable, relief="flat", bd=0, bg=c["white"], fg=c["ink"],
                         insertbackground=c["accent"], font=("Segoe UI", 10), highlightthickness=1,
                         highlightbackground=c["line"], highlightcolor=c["accent"])
        entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(8, 10))
        self._button(row, "Choose", command, secondary=True).pack(side="right")

    def _render_overview_metrics(self):
        if not hasattr(self, "overview_metrics") or not self.overview_metrics.winfo_exists():
            return
        for child in self.overview_metrics.winfo_children():
            child.destroy()
        rows = self._report_counts()
        cards = [
            ("PHOTO + VIDEO PAIRS", str(rows["pairs"]), "From conversion_report.csv"),
            ("READY / PLANNED", str(rows["planned"]), "Awaiting conversion"),
            ("VERIFIED OUTPUTS", str(rows["complete"]), "Converted or already verified"),
            ("NEEDS ATTENTION", str(rows["issues"]), "Failures, warnings or unmatched"),
        ]
        for i, (title, value, note) in enumerate(cards):
            self.overview_metrics.grid_columnconfigure(i, weight=1, uniform="metrics")
            card = tk.Frame(self.overview_metrics, bg=self.palette["card"], padx=15, pady=14,
                            highlightthickness=1, highlightbackground=self.palette["line"])
            card.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0 if i == 3 else 6))
            tk.Label(card, text=title, bg=self.palette["card"], fg=self.palette["muted"],
                     font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Label(card, text=value, bg=self.palette["card"], fg=self.palette["ink"],
                     font=("Segoe UI", 21, "bold")).pack(anchor="w", pady=(5, 2))
            tk.Label(card, text=note, bg=self.palette["card"], fg=self.palette["muted"],
                     font=("Segoe UI", 8)).pack(anchor="w")

    def _page_convert(self):
        c = self.palette
        page = self.pages["Convert"]
        page.pack(fill="both", expand=True)

        # The buttons are placed first so that they stay visible in a short window.
        actions = tk.Frame(page, bg=c["bg"])
        actions.pack(side="bottom", fill="x", pady=(12, 0))
        self.run_btn = self._button(actions, "Convert", self.start)
        self.run_btn.pack(side="left")
        self.cancel_btn = self._button(
            actions, "Cancel", self.cancel, secondary=True, state="disabled"
        )
        self.cancel_btn.pack(side="left", padx=8)
        self._button(
            actions, "Open converted photos", self.open_output, secondary=True
        ).pack(side="right")

        body, self.convert_canvas = self._scroll_area(page)
        tk.Label(
            body, text="Convert iPhone Live Photos", bg=c["bg"], fg=c["ink"],
            font=("Segoe UI", 20, "bold")
        ).pack(anchor="w")
        tk.Label(
            body, text="Each photo and its video become one moving photo for Android. Your originals are kept.",
            bg=c["bg"], fg=c["muted"], font=("Segoe UI", 9)
        ).pack(anchor="w", pady=(4, 6))

        folders = self._card(body, "STEP 1", "Choose your iPhone photos folder")
        self._folder_row(folders, "PHOTOS", self.input_path, self.pick_input)
        self.folder_note = tk.Label(
            folders, text="", bg=c["card"], fg=c["muted"], font=("Segoe UI", 9),
            anchor="w", justify="left", wraplength=640
        )
        self.folder_note.pack(fill="x", padx=(88, 0))
        self._folder_row(folders, "SAVE TO", self.output_path, self.pick_output)

        options = self._card(body, "STEP 2", "Check the settings, then convert")
        self._option(options, "Keep HDR", self.preserve_hdr,
                     "Keeps the extra brightness of iPhone HDR photos. Photos without HDR convert as usual.")
        self.more_btn = tk.Button(
            options, command=self._toggle_more, bg=c["card"], fg=c["accent"],
            activebackground=c["card"], activeforeground=c["mint"], relief="flat", bd=0,
            highlightthickness=0, padx=0, cursor="hand2", font=("Segoe UI", 9, "bold")
        )
        self.more_btn.pack(anchor="w", pady=(8, 0))
        self.more = tk.Frame(options, bg=c["card"])
        self._option(self.more, "Samsung Gallery mode", self.samsung,
                     "Only for photos you view in Samsung Gallery. Google Photos may not play the motion.")
        self._option(self.more, "Move originals after converting", self.archive_originals,
                     "Moves each converted photo and video into an Original_Pairs folder next to the results.")
        self.check_btn = self._button(
            self.more, "Check folder without converting", lambda: self.start(check_only=True), secondary=True
        )
        self.check_btn.pack(anchor="w", pady=(10, 0))
        # A setting that changes the result should not be on and out of sight.
        self.more_open = self.samsung.get() or self.archive_originals.get()
        self._show_more()

    def _option(self, parent, label, variable, note):
        c = self.palette
        tk.Checkbutton(
            parent, text=label, variable=variable, command=self._save,
            bg=c["card"], fg=c["ink"], activebackground=c["card"],
            activeforeground=c["mint"], selectcolor=c["soft"],
            font=("Segoe UI", 10, "bold"), relief="flat", bd=0, highlightthickness=0
        ).pack(anchor="w", pady=(4, 0))
        tk.Label(
            parent, text=note, bg=c["card"], fg=c["muted"], font=("Segoe UI", 9),
            anchor="w", justify="left", wraplength=700
        ).pack(anchor="w", padx=(24, 0))

    def _toggle_more(self):
        self.more_open = not self.more_open
        self._show_more()
        if self.more_open:
            self.update_idletasks()
            self.convert_canvas.yview_moveto(1)     # bring the opened options into view

    def _show_more(self):
        self.more_btn.configure(text="▾  More options" if self.more_open else "▸  More options")
        if self.more_open:
            self.more.pack(fill="x", pady=(4, 0))
        else:
            self.more.pack_forget()

    def _scroll_area(self, parent):
        """A frame that scrolls only when the window is too short for its content."""
        c = self.palette
        canvas = tk.Canvas(parent, bg=c["bg"], highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(canvas, bg=c["bg"])
        window = canvas.create_window(0, 0, anchor="nw", window=body)

        def fits():
            return body.winfo_reqheight() <= canvas.winfo_height()

        def refresh(_event=None):
            canvas.itemconfigure(window, width=canvas.winfo_width())
            canvas.configure(scrollregion=(0, 0, 0, max(body.winfo_reqheight(), canvas.winfo_height())))
            if fits():
                canvas.yview_moveto(0)
                bar.pack_forget()
            elif not bar.winfo_ismapped():
                bar.pack(side="right", fill="y", before=canvas)

        def wheel(event):
            if self.current_page == "Convert" and not fits():
                canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        body.bind("<Configure>", refresh)
        canvas.bind("<Configure>", refresh)
        self.bind("<MouseWheel>", wheel)
        return body, canvas

    # ---- live count of what the chosen folder holds
    def _check_folder_soon(self):
        if self.folder_check_timer:
            self.after_cancel(self.folder_check_timer)
        self.folder_check_timer = self.after(400, self._check_folder)

    def _check_folder(self):
        self.folder_check_timer = None
        self.folder_check += 1
        check = self.folder_check
        typed = self.input_path.get().strip()
        if not typed or not Path(typed).is_dir():
            self._show_folder("This folder can't be found." if typed else "", 0, ok=not typed)
            return
        self._show_folder("Looking for Live Photos...", 0)
        out = self.output_path.get().strip() or typed

        def look():
            try:
                from live2motion import scan
                pairs, photos, videos = scan(Path(typed), Path(out))
                result = (describe_folder(len(pairs), len(photos), len(videos)), len(pairs), bool(pairs))
            except OSError as exc:
                result = (f"This folder can't be read: {exc}", 0, False)

            def show():
                if check == self.folder_check:      # ignore a folder that was since changed
                    self._show_folder(*result)
            try:
                self.after(0, show)
            except (RuntimeError, tk.TclError):     # the window was closed meanwhile
                pass

        threading.Thread(target=look, daemon=True).start()

    def _show_folder(self, text, pairs, ok=True):
        self.folder_note.configure(text=text, fg=("#75B895" if pairs else self.palette["muted"]) if ok
                                   else self.palette["warning"])
        self.run_btn.configure(text=f"Convert {count_of(pairs, 'photo')}" if pairs else "Convert")

    def _page_queue(self):
        c = self.palette
        page = self.pages["Queue"]
        page.pack(fill="both", expand=True)
        heading = tk.Frame(page, bg=c["bg"])
        heading.pack(fill="x")
        tk.Label(heading, text="Progress and results", bg=c["bg"], fg=c["ink"], font=("Segoe UI", 20, "bold")).pack(side="left")
        self._button(heading, "Open converted photos", self.open_output, secondary=True).pack(side="right")
        self.queue_cancel_btn = self._button(heading, "Cancel", self.cancel, secondary=True, state="disabled")
        self.queue_cancel_btn.pack(side="right", padx=8)
        progress = tk.Frame(page, bg=c["card"], padx=24, pady=16,
                            highlightthickness=1, highlightbackground=c["line"])
        progress.pack(fill="x", pady=(12, 0))
        self.bar = ttk.Progressbar(progress, mode="determinate", maximum=100, style="Glass.Horizontal.TProgressbar")
        self.bar.pack(fill="x", pady=(0, 7))
        self.status = tk.StringVar(value="Ready")
        tk.Label(progress, textvariable=self.status, bg=c["card"], fg=c["ink"], font=("Segoe UI", 10, "bold")).pack(anchor="w")

        # Collapsed by default: most people only need the list above it.
        log_area = tk.Frame(page, bg=c["bg"])
        log_area.pack(side="bottom", fill="x", pady=(8, 0))
        self.log_btn = tk.Button(
            log_area, text="▸  Technical log", command=self._toggle_log, bg=c["bg"], fg=c["accent"],
            activebackground=c["bg"], activeforeground=c["mint"], relief="flat", bd=0,
            highlightthickness=0, padx=0, cursor="hand2", font=("Segoe UI", 9, "bold")
        )
        self.log_btn.pack(anchor="w")
        self.log = tk.Text(log_area, height=7, wrap="word", state="disabled", bg=c["white"], fg=c["ink"],
                           insertbackground=c["accent"], relief="flat", bd=0, font=("Consolas", 9), padx=10, pady=8)

        results = self._card(page, "RESULTS", "Your photos")
        results.pack_configure(fill="both", expand=True)
        toolbar = tk.Frame(results, bg=c["card"])
        toolbar.pack(fill="x", pady=(0, 7))
        tk.Label(toolbar, text="SHOW", bg=c["card"], fg=c["muted"], font=("Segoe UI", 8, "bold")).pack(side="left")
        filter_box = ttk.Combobox(toolbar, textvariable=self.queue_filter, state="readonly", width=13,
                                  values=("All", "Ready", "Converted", "Problems", "Skipped"))
        filter_box.pack(side="left", padx=8)
        filter_box.bind("<<ComboboxSelected>>", lambda _e: self._populate_queue())
        self.queue_detail = tk.Label(results, text="", bg=c["card"], fg=c["muted"], font=("Segoe UI", 8),
                                     anchor="w", justify="left", wraplength=760)
        self.queue_detail.pack(side="bottom", fill="x", pady=(8, 0))
        table_frame = tk.Frame(results, bg=c["card"])
        table_frame.pack(fill="both", expand=True)
        cols = ("photo", "status", "message")
        self.queue_table = ttk.Treeview(table_frame, columns=cols, show="headings", style="L2M.Treeview", height=4)
        for key, title, width in (("photo", "PHOTO", 190), ("status", "RESULT", 190), ("message", "DETAILS", 400)):
            self.queue_table.heading(key, text=title, anchor="w")
            self.queue_table.column(key, width=width, minwidth=65, anchor="w")
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.queue_table.yview)
        self.queue_table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.queue_table.pack(side="left", fill="both", expand=True)
        self.queue_table.tag_configure("complete", foreground="#75B895")
        self.queue_table.tag_configure("issue", foreground="#D97878")
        self.queue_table.tag_configure("unmatched", foreground="#A9A29A")
        self.queue_table.tag_configure("planned", foreground="#8EA9C2")
        self.queue_table.tag_configure("warning", foreground="#D9A85F")
        self.queue_table.bind("<<TreeviewSelect>>", self._queue_selection)
        self._refresh_report()
        self._populate_queue()

    def _toggle_log(self):
        if self.log.winfo_manager():
            self.log.pack_forget()
            self.log_btn.configure(text="▸  Technical log")
        else:
            self.log.pack(fill="x", pady=(6, 0))
            self.log_btn.configure(text="▾  Technical log")

    def _page_history(self):
        c = self.palette
        page = self.pages["History"]
        page.pack(fill="both", expand=True)
        tk.Label(page, text="History", bg=c["bg"], fg=c["ink"], font=("Segoe UI", 22, "bold")).pack(anchor="w")
        tk.Label(page, text="Recent batch summaries stored locally on this PC.", bg=c["bg"], fg=c["muted"],
                 font=("Segoe UI", 10)).pack(anchor="w", pady=(4, 15))
        card = self._card(page, "RECENT BATCHES", "Conversion history")
        self.history_table = ttk.Treeview(card, columns=("date","kind","result","source"), show="headings", style="L2M.Treeview", height=12)
        for key,title,width in (("date","DATE",140),("kind","TYPE",100),("result","RESULT",300),("source","SOURCE FOLDER",350)):
            self.history_table.heading(key,text=title)
            self.history_table.column(key,width=width,minwidth=80,anchor="w")
        self.history_table.pack(fill="both",expand=True)
        self._render_history()

    def _page_diagnostics(self):
        c = self.palette
        page = self.pages["Diagnostics"]
        page.pack(fill="both", expand=True)
        tk.Label(page, text="Diagnostics", bg=c["bg"], fg=c["ink"], font=("Segoe UI", 22, "bold")).pack(anchor="w")
        tk.Label(page, text="Local runtime information. No diagnostic bundle is uploaded.", bg=c["bg"], fg=c["muted"],
                 font=("Segoe UI", 10)).pack(anchor="w", pady=(4, 15))
        card = self._card(page, "RUNTIME", "Environment")
        details = [
            ("Application", f"Live2Motion {APP_VERSION}"),
            ("Python", sys.version.split()[0]),
            ("Platform", platform.system() + " " + platform.release() + " · " + platform.machine()),
            ("FFmpeg", self._module_status("imageio_ffmpeg")),
            ("Pillow", self._module_status("PIL")),
            ("HEIF decoder", self._module_status("pillow_heif")),
            ("Conversion worker", "Built in" if getattr(sys, "frozen", False) else ("Found" if SCRIPT.is_file() else "Missing")),
        ]
        for label,value in details:
            row=tk.Frame(card,bg=c["card"]); row.pack(fill="x",pady=7)
            tk.Label(row,text=label,bg=c["card"],fg=c["muted"],font=("Segoe UI",9,"bold"),width=18,anchor="w").pack(side="left")
            tk.Label(row,text=value,bg=c["card"],fg=c["ink"],font=("Segoe UI",9),anchor="w").pack(side="left",fill="x",expand=True)
        tk.Label(card,text="This first UI pass reports runtime availability; full media self-tests and diagnostics export remain planned.",
                 bg=c["card"],fg=c["muted"],font=("Segoe UI",8),wraplength=820,justify="left").pack(anchor="w",pady=(10,0))

    def _page_settings(self):
        c = self.palette
        page = self.pages["Settings"]
        page.pack(fill="both", expand=True)
        tk.Label(page, text="Settings", bg=c["bg"], fg=c["ink"], font=("Segoe UI", 22, "bold")).pack(anchor="w")
        tk.Label(page, text="A single permanent Obsidian Champagne theme. Preferences are saved locally.",
                 bg=c["bg"], fg=c["muted"], font=("Segoe UI", 10)).pack(anchor="w", pady=(4, 15))
        appearance = self._card(page, "APPEARANCE", "Obsidian Champagne")
        tk.Label(appearance,text="Pure black canvas · Charcoal cards · Champagne gold · Warm ivory typography",
                 bg=c["card"],fg=c["mint"],font=("Segoe UI",10)).pack(anchor="w")
        files = self._card(page, "FILE SAFETY", "Original handling")
        tk.Checkbutton(files,text="Archive originals only after verified conversion",variable=self.archive_originals,
                       bg=c["card"],fg=c["ink"],activebackground=c["card"],selectcolor=c["soft"],font=("Segoe UI",10),
                       relief="flat").pack(anchor="w")
        tk.Label(files,text="Failed and unmatched pairs remain in the source folder. Keep a separate backup until device testing is complete.",
                 bg=c["card"],fg=c["muted"],font=("Segoe UI",9),wraplength=820,justify="left").pack(anchor="w",pady=(4,0))
        self._button(page,"Save preferences",self._save).pack(anchor="w",pady=(12,0))

    def _apply_native_titlebar_theme(self):
        if os.name != "nt":
            return
        try:
            from ctypes import wintypes
            api = ctypes.WinDLL("dwmapi")
            fn = api.DwmSetWindowAttribute
            fn.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            fn.restype = wintypes.HRESULT
            hwnd = wintypes.HWND(self.winfo_id())
            dark = ctypes.c_int(1)
            for attr in (20, 19):
                try:
                    fn(hwnd, attr, ctypes.byref(dark), ctypes.sizeof(dark))
                except Exception:
                    pass
            def colorref(value):
                v=value.lstrip("#")
                r,g,b=(int(v[i:i+2],16) for i in (0,2,4))
                return r | (g<<8) | (b<<16)
            for attr,value in ((35,self.palette["card"]),(36,self.palette["ink"]),(34,self.palette["accent"])):
                try:
                    color=ctypes.c_int(colorref(value))
                    fn(hwnd,attr,ctypes.byref(color),ctypes.sizeof(color))
                except Exception:
                    pass
        except Exception:
            pass

    def show_page(self, page):
        self.current_page = page
        self.page_heading.configure(text="Activity" if page == "Queue" else page)
        for key,button in self.nav_buttons.items():
            active=key==page
            button.configure(bg=self.palette["soft"] if active else self.palette["card"],
                             fg=self.palette["mint"] if active else self.palette["muted"])
        for frame in self.pages.values():
            frame.pack_forget()
        self.pages[page].pack(fill="both",expand=True)
        if page == "Queue":
            self._refresh_report()
            self._populate_queue()
        elif page == "Overview":
            self._refresh_report()
            self._render_overview_metrics()

    def _module_status(self, module):
        try:
            imported=__import__(module)
            return getattr(imported,"__version__","Available")
        except Exception:
            return "Not available in this runtime"

    def _refresh_report(self):
        self.report_records=[]
        out=self.output_path.get().strip()
        if not out:
            return
        path=Path(out)/"conversion_report.csv"
        if not path.is_file():
            return
        try:
            with path.open("r",newline="",encoding="utf-8-sig") as stream:
                self.report_records=list(csv.DictReader(stream))
        except (OSError,csv.Error,UnicodeError):
            self.report_records=[]

    def _report_counts(self):
        pairs=[r for r in self.report_records if r.get("type")=="pair"]
        planned=sum(r.get("status")=="planned" for r in pairs)
        complete=sum(r.get("status") in ("converted","converted_with_warning","already_converted") for r in pairs)
        issues=sum(r.get("status") in ("failed","archive_failed","archive_warning","unmatched") or r.get("type") in ("unmatched_photo","unmatched_video") for r in self.report_records)
        return {"pairs":len(pairs),"planned":planned,"complete":complete,"issues":issues}

    def _populate_queue(self):
        if not self.queue_table or not self.queue_table.winfo_exists():
            return
        self.queue_table.delete(*self.queue_table.get_children())
        self.queue_rows={}
        flt=self.queue_filter.get()
        for i,r in enumerate(self.report_records):
            status=r.get("status","")
            label,tag,group=STATUS_TEXT.get(status,(status,"planned",""))
            if flt not in ("All",group): continue
            photo=r.get("photo",""); video=r.get("video","")
            if r.get("type")=="unmatched_photo": details="No matching .MOV video"
            elif r.get("type")=="unmatched_video": details="No matching photo"
            elif status in ("converted","already_converted"): details="HDR kept" if r.get("image_mode")=="ULTRA_HDR" else ""
            elif status=="converted_with_warning": details=" ".join(x for x in (r.get("hdr_warning"),r.get("video_warning")) if x)
            elif status=="planned": details=""
            else: details=r.get("message","")
            iid=str(i)
            self.queue_table.insert("","end",iid=iid,values=(Path(photo or video).name,label,details),tags=(tag,))
            self.queue_rows[iid]=r
        self.queue_detail.configure(text="Select a photo to see its full details." if self.report_records else "Nothing converted yet.")

    def _queue_selection(self,_event=None):
        selected=self.queue_table.selection() if self.queue_table else ()
        if not selected: return
        r=self.queue_rows.get(selected[0],{})
        self.queue_detail.configure(text="Photo: " + (r.get("photo") or "—") + "\nVideo: " + (r.get("video") or "—") +
                                    "\nOutput: " + (r.get("output") or "—") + "\nStatus: " + r.get("status","unknown") +
                                    " · " + r.get("message",""))

    def _render_history(self):
        if not getattr(self,"history_table",None): return
        self.history_table.delete(*self.history_table.get_children())
        for item in reversed(self.history[-30:]):
            self.history_table.insert("","end",values=(item.get("date",""),item.get("kind",""),item.get("result",""),item.get("source","")))

    def _record_history(self,kind,result):
        self.history.append({"date":datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
                             "kind":kind,"result":str(result)[:300],"source":self.input_path.get()[:140]})
        self.history=self.history[-30:]
        self._save()
        self._render_history()
        if hasattr(self,"overview_recent"):
            self.overview_recent.configure(text=str(result))

    def _card(self, parent, eyebrow, title):
        c = self.palette
        card = tk.Frame(parent, bg=c["card"], padx=24, pady=16,
                        highlightthickness=1, highlightbackground=c["line"])
        card.pack(fill="x", pady=(12, 0))
        tk.Label(card, text=eyebrow, bg=c["card"], fg=c["accent"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(card, text=title, bg=c["card"], fg=c["ink"],
                 font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(3, 8))
        return card

    def _button(self, parent, text, command, secondary=False, state="normal"):
        c = self.palette
        bg = c["soft"] if secondary else c["accent"]
        fg = c["ink"] if secondary else "#15120D"
        return tk.Button(parent, text=text, command=command, state=state,
                         bg=bg, fg=fg, activebackground=c["mint"], activeforeground="#15120D",
                         disabledforeground="#9BA8AE", relief="flat", bd=0, highlightthickness=0,
                         padx=20, pady=9, cursor="hand2", font=("Segoe UI", 9, "bold"))

    # ---- helpers
    def pick_input(self):
        p = filedialog.askdirectory(title="Choose your iPhone photos folder")
        if p:
            self.input_path.set(p)
            self.output_path.set(str(Path(p).parent / (Path(p).name + "_MotionPhotos")))
            self._save()
            self._refresh_report()
            self._render_overview_metrics()

    def pick_output(self):
        p = filedialog.askdirectory(title="Choose where to save the converted photos")
        if p:
            self.output_path.set(p)
            self._save()
            self._refresh_report()
            self._render_overview_metrics()
            self._populate_queue()

    def write_log(self, text):
        self.log_lines.append(str(text))
        self.log_lines = self.log_lines[-1200:]
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_running(self, running):
        if getattr(self, "run_btn", None):
            self.run_btn.configure(state="disabled" if running else "normal")
        if getattr(self, "check_btn", None):
            self.check_btn.configure(state="disabled" if running else "normal")
        if getattr(self, "cancel_btn", None):
            self.cancel_btn.configure(state="normal" if running else "disabled")
        if getattr(self, "queue_cancel_btn", None):
            self.queue_cancel_btn.configure(state="normal" if running else "disabled")
        self.top_status.configure(text="●  RUNNING" if running else "●  READY",
                                  fg=self.palette["warning"] if running else "#75B895")

    def set_progress(self, done, total):
        self.bar.configure(value=100.0 * done / max(total, 1))
        self.status.set(f"{done:,} of {total:,} photos")

    # ---- run / cancel
    def start(self, check_only=False):
        run_dry = check_only
        self.current_run_dry_run = run_dry
        folder = Path(self.input_path.get())
        out = Path(self.output_path.get())
        if not folder.is_dir():
            messagebox.showerror("Choose a folder", "Choose the folder that holds your iPhone photos first.")
            return
        if not self.output_path.get().strip() or out.resolve() == folder.resolve():
            out = folder.parent / (folder.name + "_MotionPhotos")
            self.output_path.set(str(out))
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Output folder error", f"Could not create output folder:\n{out}\n\n{e}")
            return

        if not getattr(sys, "frozen", False) and not SCRIPT.exists():
            messagebox.showerror("Script missing", f"Put live2motion.py in the same folder as this file.\n\n{SCRIPT}")
            return
        try:
            workers = int(self.workers.get())
            if workers < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid workers", "Workers must be a whole number of 1 or more.")
            return

        self._save()
        worker_args = [str(folder), "-o", str(out), "-j", str(workers), "--gui"]
        if self.archive_originals.get():
            worker_args.append("--archive-originals")
        if run_dry:
            worker_args.append("--dry-run")
        if getattr(sys, "frozen", False):
            # Re-enter the bundled EXE in worker mode; its entry point dispatches
            # this request to live2motion.main().
            cmd = [sys.executable, "--l2m-worker", *worker_args]
        else:
            cmd = [sys.executable, str(SCRIPT), *worker_args]
        if self.samsung.get():
            cmd.append("--samsung")
        if self.preserve_hdr.get():
            cmd.append("--preserve-hdr")

        self.cancelled = False
        self.bar.configure(value=0)
        self.show_page("Queue")
        self.status.set("Checking..." if run_dry else "Starting...")
        self.set_running(True)
        self.write_log("\n$ " + " ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n")
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")

        def worker():
            summary = ""
            code = -1

            def handle_line(line):
                nonlocal summary
                if line.startswith("PROGRESS "):
                    try:
                        _, i, n = line.split()
                        self.after(0, self.set_progress, int(i), int(n))
                    except ValueError:
                        self.after(0, self.write_log, line)
                    return
                if line.startswith(("Finished:", "Dry run:", "No matching")):
                    summary = line.strip()
                self.after(0, self.write_log, line)

            try:
                if getattr(sys, "frozen", False):
                    # Windowed frozen builds have no console streams. Tail a temporary
                    # log file so progress still appears live in the GUI.
                    log_path = Path(tempfile.gettempdir()) / f"live2motion-{os.getpid()}-{threading.get_ident()}.log"
                    log_path.touch(exist_ok=True)
                    worker_env = dict(env, LIVE2MOTION_WORKER_LOG=str(log_path))
                    self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                 stderr=subprocess.DEVNULL, env=worker_env,
                                                 creationflags=NO_WINDOW)
                    with open(log_path, "r", encoding="utf-8", errors="replace") as log:
                        while self.proc.poll() is None:
                            line = log.readline()
                            if line:
                                handle_line(line)
                            else:
                                time.sleep(0.08)
                        for line in log:
                            handle_line(line)
                    code = self.proc.wait()
                    try:
                        log_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                else:
                    self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                                 encoding="utf-8", errors="replace", bufsize=1, env=env,
                                                 creationflags=NO_WINDOW)
                    for line in self.proc.stdout:
                        handle_line(line)
                    code = self.proc.wait()
            except Exception as e:
                self.after(0, messagebox.showerror, "Launch failed", str(e))
            finally:
                self.proc = None
                self.after(0, self.done, code, summary)

        threading.Thread(target=worker, daemon=True).start()

    def done(self, code, summary):
        self.set_running(False)
        self._refresh_report()
        kind = "Scan" if self.current_run_dry_run else "Conversion"
        self._record_history(kind, summary or ("Finished" if code == 0 else f"Exit code {code}"))
        self._populate_queue()
        self._render_overview_metrics()
        if self.cancelled:
            self.status.set("Cancelled. Run again to resume - finished files are skipped.")
            self.write_log("\nCancelled.\n")
            return
        result = describe_result(summary) if summary else ""
        if code == 0:
            self.bar.configure(value=100)
        if code != 0 and not summary:
            self.status.set("Stopped by a problem. Open the technical log for details.")
            messagebox.showwarning("Not finished", "The conversion stopped before it finished. "
                                   "Your originals are safe. The technical log on this page has the details.")
            return
        self.status.set(result.replace("\n", "  "))
        if self.current_run_dry_run or summary.startswith("No matching"):
            messagebox.showinfo("Folder checked", result + "\n\nNothing was converted or moved.")
        elif messagebox.askyesno("Finished" if code == 0 else "Finished with problems",
                                 result + "\n\nOpen the converted photos now?",
                                 icon="info" if code == 0 else "warning"):
            self.open_output()

    def cancel(self):
        p = self.proc
        if not p:
            return
        self.cancelled = True
        self.status.set("Cancelling...")
        try:
            if os.name == "nt":      # also stop the worker processes
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
            else:
                p.terminate()
        except Exception:
            pass

    def on_close(self):
        if self.proc and not messagebox.askyesno("Quit", "A conversion is running. Stop it and quit?"):
            return
        self.cancel()
        self._save()
        self.destroy()

    def open_output(self):
        p = Path(self.output_path.get().strip()) / "Motion_Photos"
        if not self.output_path.get().strip() or not p.is_dir():
            messagebox.showinfo("Nothing converted yet", "Convert some photos first. They will be saved here:\n\n" + str(p))
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(p))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p)])
        except Exception as e:
            messagebox.showerror("Could not open folder", str(e))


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
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            result = subprocess.run([ffmpeg, "-version"], check=True, capture_output=True,
                                    text=True, errors="replace", creationflags=NO_WINDOW)
            test_log.write_text("SELF-TEST OK\nFFmpeg: " + ffmpeg + "\n" + result.stdout[:1200],
                                encoding="utf-8")
            sys.exit(0)
        except Exception:
            test_log.write_text(traceback.format_exc(), encoding="utf-8")
            sys.exit(1)
    else:
        App().mainloop()
