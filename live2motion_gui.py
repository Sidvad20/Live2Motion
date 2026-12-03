#!/usr/bin/env python3
"""Tkinter GUI for live2motion.py (keep both files in the same folder)."""
import json
import os
import subprocess
import sys
import threading
import tempfile
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

SCRIPT = Path(__file__).with_name("live2motion.py")
SETTINGS = Path.home() / ".live2motion_gui.json"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Live2Motion - iPhone to Android")
        self.geometry("1080x860")
        self.minsize(920, 760)
        self.configure(bg="#172B3A")
        self.palette = {"bg": "#172B3A", "card": "#F0EEE9", "white": "#FFFFFF", "ink": "#203442", "muted": "#667985", "accent": "#5B7C99", "mint": "#A8C7C1", "line": "#D8E2E5", "soft": "#E4ECEB", "warning": "#B87545"}
        s = self._load()
        self.input_path = tk.StringVar(value=s.get("input", ""))
        self.output_path = tk.StringVar(value=s.get("output", str(Path.home() / "motion_photos")))
        self.h264 = tk.BooleanVar(value=s.get("h264", False))
        self.samsung = tk.BooleanVar(value=s.get("samsung", True))
        self.keep_structure = tk.BooleanVar(value=s.get("keep_structure", True))
        self.archive_originals = tk.BooleanVar(value=s.get("archive_originals", True))
        self.dry_run = tk.BooleanVar(value=s.get("dry_run", False))
        self.workers = tk.StringVar(value=str(s.get("workers", min(8, os.cpu_count() or 4))))
        self.proc = None
        self.cancelled = False
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---- settings
    def _load(self):
        try:
            return json.loads(SETTINGS.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save(self):
        try:
            SETTINGS.write_text(json.dumps({
                "input": self.input_path.get(), "output": self.output_path.get(),
                "h264": self.h264.get(), "samsung": self.samsung.get(),
                "keep_structure": self.keep_structure.get(),
                "archive_originals": self.archive_originals.get(), "dry_run": self.dry_run.get(),
                "workers": self.workers.get(),
            }), encoding="utf-8")
        except Exception:
            pass

    # ---- layout
    def _build(self):
        c = self.palette
        outer = tk.Frame(self, bg=c["bg"], padx=34, pady=30)
        outer.pack(fill="both", expand=True)

        # Header: clean, softly layered, liquid-glass inspired styling.
        header = tk.Frame(outer, bg=c["bg"])
        header.pack(fill="x", pady=(0, 26))
        tk.Label(header, text="◉  LIVE2MOTION", bg=c["bg"], fg=c["mint"],
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(header, text="Your memories, in motion.", bg=c["bg"], fg=c["card"],
                 font=("Segoe UI", 32, "bold")).pack(anchor="w", pady=(5, 2))
        tk.Label(header, text="Convert iPhone Live Photos into Android Motion Photos",
                 bg=c["bg"], fg="#B9C9D0", font=("Segoe UI", 12)).pack(anchor="w")

        paths = self._card(outer, "01  ·  FOLDERS", "Choose source and output root")
        tk.Label(paths, text="The output root will contain Motion_Photos and Original_Pairs.",
                 bg=c["card"], fg=c["muted"], font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 4))
        for label, var, cmd in (("INPUT", self.input_path, self.pick_input),
                                ("OUTPUT", self.output_path, self.pick_output)):
            row = tk.Frame(paths, bg=c["card"]); row.pack(fill="x", pady=10)
            tk.Label(row, text=label, width=11, anchor="w", bg=c["card"], fg=c["muted"],
                     font=("Segoe UI", 9, "bold")).pack(side="left")
            ent = tk.Entry(row, textvariable=var, relief="flat", bd=0, bg=c["white"], fg=c["ink"],
                           insertbackground=c["accent"], font=("Segoe UI", 11),
                           highlightthickness=1, highlightbackground=c["line"], highlightcolor=c["accent"])
            ent.pack(side="left", fill="x", expand=True, ipady=12, padx=(8, 14))
            self._button(row, "Browse", cmd, secondary=True).pack(side="right")

        options = self._card(outer, "02  ·  PREFERENCES", "Tune the conversion")
        for text, var in (("Samsung Gallery compatibility  ·  Recommended", self.samsung),
                          ("Keep original sub-folder structure", self.keep_structure),
                          ("Re-encode video to H.264  ·  Use only if clips won't play", self.h264),
                          ("Archive original HEIC + MOV after verified conversion", self.archive_originals),
                          ("Dry run  ·  Scan and report without converting or moving files", self.dry_run)):
            tk.Checkbutton(options, text=text, variable=var, bg=c["card"], fg=c["ink"],
                           activebackground=c["card"], activeforeground=c["ink"], selectcolor=c["soft"],
                           font=("Segoe UI", 10), anchor="w", relief="flat",
                           highlightthickness=0).pack(fill="x", pady=3)
        row = tk.Frame(options, bg=c["card"]); row.pack(fill="x", pady=(9, 0))
        tk.Label(row, text="PARALLEL WORKERS", bg=c["card"], fg=c["muted"],
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        spin = tk.Spinbox(row, from_=1, to=16, width=5, textvariable=self.workers,
                          relief="flat", bg=c["white"], fg=c["ink"], buttonbackground=c["soft"],
                          font=("Segoe UI", 10), highlightthickness=1,
                          highlightbackground=c["line"], highlightcolor=c["accent"])
        spin.pack(side="left", padx=12, ipady=4)
        tk.Label(row, text="More workers = faster conversion, higher system load",
                 bg=c["card"], fg=c["muted"], font=("Segoe UI", 9)).pack(side="left")

        actions = tk.Frame(outer, bg=c["bg"]); actions.pack(fill="x", pady=14)
        self.run_btn = self._button(actions, "▶  Start conversion", self.start)
        self.run_btn.pack(side="left")
        self.cancel_btn = self._button(actions, "Cancel", self.cancel, secondary=True, state="disabled")
        self.cancel_btn.pack(side="left", padx=9)
        self._button(actions, "Open output root ↗", self.open_output, secondary=True).pack(side="right")

        progress_card = tk.Frame(outer, bg=c["bg"]); progress_card.pack(fill="x", pady=(0, 10))
        self.bar = ttk.Progressbar(progress_card, mode="determinate", maximum=100, style="Glass.Horizontal.TProgressbar")
        self.bar.pack(fill="x")
        self.status = tk.StringVar(value="Ready · Select a folder and start when you're set.")
        tk.Label(progress_card, textvariable=self.status, bg=c["bg"], fg=c["mint"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(7, 0))

        log_card = self._card(outer, "03  ·  ACTIVITY", "Live conversion log")
        log_card.pack(fill="both", expand=True)
        self.log = tk.Text(log_card, height=8, wrap="word", state="disabled",
                           bg="#E7ECEC", fg=c["ink"], insertbackground=c["accent"],
                           relief="flat", bd=0, font=("Consolas", 9),
                           padx=10, pady=9, highlightthickness=1,
                           highlightbackground=c["line"], highlightcolor=c["accent"])
        self.log.pack(fill="both", expand=True)
        tk.Label(outer, text="Failed and unmatched files stay in the source folder  ·  Test results on your phone first",
                 bg=c["bg"], fg="#AFC0C8", font=("Segoe UI", 9)).pack(anchor="w", pady=(10, 0))

        style = ttk.Style(self)
        try: style.theme_use("clam")
        except tk.TclError: pass
        style.configure("Glass.Horizontal.TProgressbar", troughcolor="#314653",
                        background=c["mint"], bordercolor="#314653", lightcolor=c["mint"],
                        darkcolor=c["mint"], thickness=10)

    def _card(self, parent, eyebrow, title):
        c = self.palette
        card = tk.Frame(parent, bg=c["card"], padx=24, pady=22,
                        highlightthickness=1, highlightbackground="#78909D")
        card.pack(fill="x", pady=12)
        tk.Label(card, text=eyebrow, bg=c["card"], fg=c["accent"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(card, text=title, bg=c["card"], fg=c["ink"],
                 font=("Segoe UI", 15, "bold")).pack(anchor="w", pady=(5, 14))
        return card

    def _button(self, parent, text, command, secondary=False, state="normal"):
        c = self.palette
        bg = c["soft"] if secondary else c["accent"]
        fg = c["ink"] if secondary else "#FFFFFF"
        return tk.Button(parent, text=text, command=command, state=state,
                         bg=bg, fg=fg, activebackground=c["mint"], activeforeground=c["ink"],
                         disabledforeground="#9BA8AE", relief="flat", bd=0,
                         padx=22, pady=13, cursor="hand2", font=("Segoe UI", 9, "bold"))

    # ---- helpers
    def pick_input(self):
        p = filedialog.askdirectory(title="Select Live Photo folder")
        if p:
            self.input_path.set(p)
            self.output_path.set(str(Path(p).parent / (Path(p).name + "_MotionPhotos")))

    def pick_output(self):
        p = filedialog.askdirectory(title="Select output folder")
        if p:
            self.output_path.set(p)

    def write_log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_running(self, running):
        self.run_btn.configure(state="disabled" if running else "normal")
        self.cancel_btn.configure(state="normal" if running else "disabled")

    def set_progress(self, done, total):
        self.bar.configure(value=100.0 * done / max(total, 1))
        self.status.set(f"{done} of {total} processed")

    # ---- run / cancel
    def start(self):
        folder = Path(self.input_path.get())
        out = Path(self.output_path.get())
        if not folder.is_dir():
            messagebox.showerror("Input required", "Please choose a valid input folder.")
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
        if not self.archive_originals.get():
            worker_args.append("--keep-originals")
        if self.dry_run.get():
            worker_args.append("--dry-run")
        if getattr(sys, "frozen", False):
            # Re-enter the bundled EXE in worker mode; its entry point dispatches
            # this request to live2motion.main().
            cmd = [sys.executable, "--l2m-worker", *worker_args]
        else:
            cmd = [sys.executable, str(SCRIPT), *worker_args]
        if self.h264.get():
            cmd.append("--h264")
        if not self.samsung.get():
            cmd.append("--no-samsung")
        if not self.keep_structure.get():
            cmd.append("--flat")

        self.cancelled = False
        self.bar.configure(value=0)
        self.status.set("Scanning..." if self.dry_run.get() else "Starting...")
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
                if line.startswith(("Finished:", "Dry run:")):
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
        if self.cancelled:
            self.status.set("Cancelled. Run again to resume - finished files are skipped.")
            self.write_log("\nCancelled.\n")
            return
        if code == 0:
            self.bar.configure(value=100)
            self.status.set(summary or "Finished.")
            if self.dry_run.get():
                messagebox.showinfo("Dry run complete", (summary or "Scan complete.") +
                                    "\n\nNo source files were changed. Review conversion_report.csv in the output folder.")
            else:
                messagebox.showinfo("Finished", (summary or "Finished.") +
                                    "\n\nMotion Photos and Original_Pairs are in separate folders. Failed or unmatched files remain in the source folder.")
        else:
            self.status.set("Finished with problems - see the log.")
            messagebox.showwarning("Finished with problems", (summary or "Some conversions failed.") +
                                   "\n\nRun again to retry the failed ones. Details are in unpaired.txt in the output folder.")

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
        p = Path(self.output_path.get())
        p.mkdir(parents=True, exist_ok=True)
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
