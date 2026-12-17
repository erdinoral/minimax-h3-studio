import unittest
from pathlib import Path


class ComfyBootPathTests(unittest.TestCase):
    def test_app_stays_ahead_of_studio_so_comfy_imports_its_own_server(self):
        text = (Path(__file__).resolve().parents[2] / "comfy_boot.py").read_text(encoding="utf-8")
        studio = text.index('sys.path.insert(0, str(app_dir.parent / "studio"))')
        app = text.index("sys.path.insert(0, str(app_dir))")
        # insert(0) puts the last call at the front. App must be inserted after Studio.
        self.assertLess(studio, app)
