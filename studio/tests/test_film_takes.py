"""Selected takes stay the continue parent."""
import unittest

from lib.film_project import preferred_previous_take


class PreferredPreviousTakeTest(unittest.TestCase):
    def test_selected_take_wins_over_a_newer_clip(self):
        previous = {"id": "shot-a", "selected_job": "take-old"}
        candidates = [
            {"id": "take-old", "status": "done", "created_at": 10},
            {"id": "take-new", "status": "done", "created_at": 20},
        ]
        self.assertEqual(preferred_previous_take(previous, candidates)["id"], "take-old")

    def test_newest_when_nothing_is_selected(self):
        previous = {"id": "shot-a"}
        candidates = [
            {"id": "take-old", "status": "done", "created_at": 10},
            {"id": "take-new", "status": "done", "created_at": 20},
        ]
        self.assertEqual(preferred_previous_take(previous, candidates)["id"], "take-new")

    def test_missing_selection_falls_back_and_skips_failed(self):
        previous = {"id": "shot-a", "selected_job": "gone"}
        candidates = [
            {"id": "failed", "status": "error", "created_at": 30},
            {"id": "queued", "status": "queued", "created_at": 15},
            {"id": "done", "status": "done", "created_at": 5},
        ]
        self.assertEqual(preferred_previous_take(previous, candidates)["id"], "queued")

    def test_empty(self):
        self.assertIsNone(preferred_previous_take({}, []))
        self.assertIsNone(preferred_previous_take(None, [{"id": "x", "status": "error"}]))


if __name__ == "__main__":
    unittest.main()
