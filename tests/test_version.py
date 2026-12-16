import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class VersionTests(unittest.TestCase):
    def test_gui_version_matches_latest_changelog_entry(self):
        gui = (ROOT / "live2motion_gui.py").read_text(encoding="utf-8")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        app_version = re.search(r'^APP_VERSION = "([^"]+)"', gui, re.M).group(1)
        latest = re.search(r"^## (v\S+)", changelog, re.M).group(1)
        self.assertEqual(app_version, latest)


if __name__ == "__main__":
    unittest.main()
