import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    import live2motion_window as gui
except ModuleNotFoundError as exc:      # some Linux Pythons come without tkinter
    if exc.name not in ("tkinter", "_tkinter", "PIL.ImageTk"):
        raise
    raise unittest.SkipTest("tkinter is not installed")
import live2motion_workflow


class SettingsUpgradeTests(unittest.TestCase):
    def test_older_settings_get_hdr_on_once_and_samsung_dropped(self):
        saved = {"settings_version": 4, "samsung": True, "preserve_hdr": False,
                 "archive_originals": True, "input": "D:/Photos"}
        gui.upgrade_settings(saved)
        self.assertEqual(saved, {"settings_version": 5, "preserve_hdr": True,
                                 "archive_originals": True, "input": "D:/Photos"})

        saved.update(samsung=True, preserve_hdr=False)      # a later choice is respected
        gui.upgrade_settings(saved)
        self.assertNotIn("samsung", saved)
        self.assertFalse(saved["preserve_hdr"])


def result(status, **extra):
    return {"photo": "a.HEIC", "status": status, "message": "", "output": "out.jpg", "image_mode": "", **extra}


class WordingTests(unittest.TestCase):
    def test_a_good_run(self):
        self.assertEqual(gui.describe_outcome([result("converted")] * 12, 12), ("12 photos converted", ""))
        self.assertEqual(gui.describe_outcome([result("converted", image_mode="ULTRA_HDR")], 1),
                         ("1 photo converted", "All in HDR."))

    def test_every_problem_is_mentioned(self):
        headline, detail = gui.describe_outcome(
            [result("converted", image_mode="ULTRA_HDR"), result("already_converted"), result("failed"),
             result("converted_with_warning", hdr_warning="no gain map"), result("archive_failed")], 5)
        self.assertEqual(headline, "3 photos converted")
        for part in ("1 in HDR.", "1 photo could not keep HDR.", "1 already done earlier.",
                     "1 could not be converted.", "1 original could not be moved."):
            self.assertIn(part, detail)

    def test_unfinished_and_empty_runs(self):
        self.assertEqual(gui.describe_outcome([result("converted")], 9)[0], "Stopped at 1 of 9")
        self.assertEqual(gui.describe_outcome([result("failed")], 1)[0], "1 photo could not be converted")
        self.assertEqual(gui.describe_outcome([result("already_converted")] * 2, 2)[0], "Everything is already converted")

    def test_time_left(self):
        self.assertEqual(gui.describe_time_left(10, 10, 15), "A few seconds left")
        self.assertEqual(gui.describe_time_left(60, 10, 50), "About 4 minutes left")
        self.assertEqual(gui.describe_time_left(60, 10, 1210), "About 2 hours left")

    def test_best_photo_results(self):
        self.assertEqual(gui.describe_picks("dp", 3, True)[0], "3 photos would make a good DP")
        self.assertEqual(gui.describe_picks("post", 1, True)[0], "1 photo worth posting")
        self.assertIn("This is the closest.", gui.describe_picks("dp", 1, False)[1])
        self.assertIn("2 photos could not be opened.", gui.describe_picks("post", 0, False, 2)[1])


class WorkerResultTests(unittest.TestCase):
    def run_worker(self, *flags):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "in"
            source.mkdir()
            for name in ("a.JPG", "a.MOV"):
                (source / name).write_bytes(b"not media")
            output = io.StringIO()
            argv = ["live2motion", str(source), "-o", str(Path(temp) / "out"), "-j", "1", *flags]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(output), \
                    contextlib.suppress(SystemExit):
                live2motion_workflow.main()
            return [json.loads(line[7:]) for line in output.getvalue().splitlines() if line.startswith("RESULT ")]

    def test_the_window_hears_about_each_photo(self):
        results = self.run_worker("--gui")
        self.assertEqual([(Path(r["photo"]).name, r["status"]) for r in results], [("a.JPG", "failed")])
        self.assertTrue(gui.problem_in(results[0]))

    def test_the_command_line_stays_quiet(self):
        self.assertEqual(self.run_worker(), [])


if __name__ == "__main__":
    unittest.main()
