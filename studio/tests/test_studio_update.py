"""Studio update-number compare for the player thank-you banner."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lib import studio_update


class StudioUpdateTests(unittest.TestCase):
    def test_compare_marks_older_installs(self):
        local = {"number": 1, "label_tr": "Güncelleme var", "label_en": "Update available"}
        remote = {"number": 3, "label_tr": "Güncelleme var", "label_en": "Update available"}
        info = studio_update.compare(local, remote)
        self.assertTrue(info["update_available"])
        self.assertEqual(info["local_number"], 1)
        self.assertEqual(info["latest_number"], 3)
        self.assertEqual(info["label_tr"], "Güncelleme var")

    def test_same_or_newer_local_is_quiet(self):
        local = {"number": 4, "label_tr": "Güncelleme var", "label_en": "Update available"}
        self.assertFalse(studio_update.compare(local, {"number": 4})["update_available"])
        self.assertFalse(studio_update.compare(local, {"number": 2})["update_available"])
        self.assertFalse(studio_update.compare(local, None)["update_available"])

    def test_manifest_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "update_manifest.json"
            path.write_text(json.dumps({
                "number": 7,
                "label_tr": "Güncelleme var",
                "label_en": "Update available",
            }), encoding="utf-8")
            with patch.object(studio_update, "MANIFEST_PATH", path):
                local = studio_update.local_manifest()
            self.assertEqual(local["number"], 7)

    def test_parse_remote_rejects_bad_payloads(self):
        self.assertIsNone(studio_update.parse_remote_payload("not-json"))
        self.assertIsNone(studio_update.parse_remote_payload({"number": 0}))
        self.assertEqual(studio_update.parse_remote_payload('{"number":2}')["number"], 2)


if __name__ == "__main__":
    unittest.main()
