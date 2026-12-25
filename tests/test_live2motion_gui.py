import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    import live2motion_gui as gui
except ModuleNotFoundError as exc:      # some Linux Pythons come without tkinter
    if exc.name not in ("tkinter", "_tkinter"):
        raise
    raise unittest.SkipTest("tkinter is not installed")
import live2motion_workflow


class SettingsUpgradeTests(unittest.TestCase):
    def test_older_settings_get_hdr_on_and_samsung_off_once(self):
        saved = {"settings_version": 4, "samsung": True, "preserve_hdr": False,
                 "archive_originals": True, "input": "D:/Photos"}
        gui.upgrade_settings(saved)
        self.assertEqual(saved, {"settings_version": 5, "samsung": False, "preserve_hdr": True,
                                 "archive_originals": True, "input": "D:/Photos"})

        saved.update(samsung=True, preserve_hdr=False)      # a later choice is respected
        gui.upgrade_settings(saved)
        self.assertTrue(saved["samsung"])
        self.assertFalse(saved["preserve_hdr"])


class WordingTests(unittest.TestCase):
    def test_finished_message_lists_only_what_happened(self):
        self.assertEqual(gui.describe_result(
            "Finished: 12 converted, 0 already complete, 0 failed, 0 original pairs archived, "
            "0 archive warnings, 0 unmatched files."), "12 photos converted.")

    def test_finished_message_reports_every_problem(self):
        text = gui.describe_result(
            "Finished: 1 converted, 3 already complete, 2 failed, 0 original pairs archived, "
            "4 archive warnings, 5 unmatched files. HDR: 6 kept, 7 saved as SDR, 8 had no HDR in the photo.")
        for part in ("1 photo converted.", "3 already converted", "2 could not be converted",
                     "4 originals", "5 files skipped", "HDR kept in 6.", "could not be kept in 7."):
            self.assertIn(part, text)

    def test_worker_summaries_are_understood(self):
        """The wording is parsed, so check it against what the worker really prints."""
        def check(names):
            with tempfile.TemporaryDirectory() as temp:
                source = Path(temp) / "in"
                source.mkdir()
                for name in names:
                    (source / name).touch()
                output = io.StringIO()
                argv = ["live2motion", str(source), "-o", str(Path(temp) / "out"), "--dry-run"]
                with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
                    live2motion_workflow.main()
                return gui.describe_result(output.getvalue().splitlines()[-1])

        self.assertEqual(check(["a.HEIC", "a.MOV", "b.HEIC"]),
                         "1 photo ready to convert.\n1 file skipped (no matching photo or video).")
        self.assertIn("No Live Photos found", check(["b.HEIC"]))

    def test_folder_note(self):
        self.assertEqual(gui.describe_folder(1, 0, 0), "1 Live Photo found.")
        self.assertIn("3 other files will be skipped", gui.describe_folder(1200, 2, 1))
        self.assertTrue(gui.describe_folder(1200, 0, 0).startswith("1,200 Live Photos"))


if __name__ == "__main__":
    unittest.main()
