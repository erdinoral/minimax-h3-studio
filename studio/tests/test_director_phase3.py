import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.lib import cinema, director_phase3, film_rules


def _film():
    return {
        "film_id": "phase3",
        "duration": 5,
        "audio": {"mode": "film"},
        "film_rules": {"visual_language": "ink lines"},
        "characters": [{
            "id": "hero",
            "kind": "character",
            "name": "Swordsman",
            "image": "missing-hero.png",
        }],
        "shots": [
            {
                "id": "open",
                "mode": "t2v",
                "durationSec": 5,
                "text": "Swordsman walks the yard.",
                "structured": {"character": "Swordsman", "dialogue": "Stay here."},
                "selected_job": "take-a",
                "entry_state": {"hero": {"wardrobe": "coat"}},
            },
            {
                "id": "turn",
                "mode": "continue",
                "durationSec": 5,
                "text": "Swordsman turns.",
                "structured": {"character": "Swordsman"},
                "selected_job": "chain-a",
            },
            {
                "id": "leave",
                "mode": "continue",
                "durationSec": 5,
                "text": "Swordsman leaves.",
                "structured": {"character": "Swordsman"},
            },
            {
                "id": "cut",
                "mode": "t2v",
                "durationSec": 5,
                "text": "The yard is empty. NO DIALOGUE",
                "production_prompt": "NO DIALOGUE",
                "structured": {"dialogue": "Wait."},
            },
        ],
    }


class DirectorPhase3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.refs = root / "refs"
        self.refs.mkdir()
        self.patches = [
            patch.object(cinema, "CINEMA_FILE", root / "film.json"),
            patch.object(cinema, "LIBRARY_FILE", root / "library.json"),
            patch.object(cinema, "FILMS_DIR", root / "films"),
            patch.object(cinema, "REFS_DIR", self.refs),
            patch.object(cinema, "_archive_film"),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.tmp.cleanup()

    def test_notes_seek_range_and_persist(self):
        lib = _film()
        note = director_phase3.add_note(lib, {
            "shot_id": "open",
            "job_id": "take-a",
            "start": 1.2,
            "end": 2.4,
            "text": "Coat slips",
        })
        self.assertEqual(note["start"], 1.2)
        self.assertEqual(note["end"], 2.4)
        cinema.save(lib)
        loaded = cinema.load()
        self.assertEqual(loaded["director_notes"][0]["text"], "Coat slips")
        self.assertEqual(loaded["director_notes"][0]["start"], 1.2)

    def test_contact_intervals_and_frame_seek_times(self):
        self.assertEqual(director_phase3.clean_interval(0.4), 0.5)
        self.assertEqual(director_phase3.clean_interval(1.2), 1.0)
        self.assertEqual(director_phase3.clean_interval(2), 2.0)
        self.assertEqual(director_phase3.frame_times(2, 1), [0.0, 1.0, 2.0])
        self.assertEqual(director_phase3.frame_times(1, 0.5), [0.0, 0.5, 1.0])

    def test_contact_sheet_reads_existing_video_without_copying_it(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg unavailable")
        video = Path(self.tmp.name) / "clip.mp4"
        made = __import__("subprocess").run(
            [shutil.which("ffmpeg"), "-hide_banner", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=1",
             "-pix_fmt", "yuv420p", str(video)],
            capture_output=True, text=True, check=False,
        )
        if made.returncode != 0 or not video.is_file():
            self.skipTest("could not make a review clip")
        before = video.read_bytes()
        sheet = director_phase3.extract_contact_frames(video, self.refs, 0.5, stem="contact_review")
        self.assertGreaterEqual(len(sheet["frames"]), 2)
        self.assertEqual(sheet["frames"][0]["t"], 0.0)
        self.assertTrue((self.refs / sheet["frames"][0]["file"]).is_file())
        self.assertEqual(video.read_bytes(), before)
        self.assertFalse(any(path.suffix == ".mp4" for path in self.refs.iterdir()))

    def test_take_compare_select_undo_redo_keeps_file_refs(self):
        lib = _film()
        jobs = [
            {"id": "take-a", "shot_id": "open", "status": "done", "created_at": 1, "seed": 1},
            {"id": "take-b", "shot_id": "open", "status": "done", "created_at": 2, "seed": 2},
        ]
        compared = director_phase3.compare_takes(lib["shots"][0], jobs)
        self.assertTrue(compared["sync"])
        self.assertEqual([take["url"] for take in compared["takes"]], [
            "/api/gallery/take-a/video",
            "/api/gallery/take-b/video",
        ])
        cinema.save(lib)
        director_phase3.select_take(lib, "open", "take-b")
        cinema.save(lib)
        self.assertEqual(cinema.load()["shots"][0]["selected_job"], "take-b")
        history = cinema.load()["edit_history"]
        self.assertEqual(history["past"][-1]["selected"]["open"], "take-a")
        undone = cinema.load()
        director_phase3.undo_edit(undone)
        cinema.save(undone)
        self.assertEqual(cinema.load()["shots"][0]["selected_job"], "take-a")
        redone = cinema.load()
        director_phase3.redo_edit(redone)
        cinema.save(redone)
        self.assertEqual(cinema.load()["shots"][0]["selected_job"], "take-b")
        self.assertNotIn("mp4", json.dumps(cinema.load()["edit_history"]))

    def test_workspace_take_change_records_history(self):
        cinema.save(_film())
        changed = cinema.load()
        changed["shots"][0]["selected_job"] = "take-b"
        cinema.save(changed)
        loaded = cinema.load()
        self.assertEqual(loaded["shots"][0]["selected_job"], "take-b")
        self.assertEqual(loaded["edit_history"]["past"][-1]["selected"]["open"], "take-a")

    def test_regional_unit_is_continuum_and_needs_confirm(self):
        lib = _film()
        jobs = [{
            "id": "chain-a",
            "shot_id": "open",
            "status": "done",
            "continuum_scene_ids": ["open", "turn", "leave"],
            "planned_duration": 15,
        }]
        plan = director_phase3.regional_plan(lib, "turn", jobs)
        self.assertEqual(plan["unit"], "continuum")
        self.assertEqual(plan["unit_ids"], ["open", "turn", "leave"])
        self.assertEqual(plan["dependents"], [])
        self.assertFalse(plan["second_level_supported"])
        self.assertTrue(plan["keep_previous"])
        held = director_phase3.confirm_regional(plan, confirm=False)
        self.assertFalse(held["queued"])
        self.assertTrue(held["requires_confirm"])
        with self.assertRaises(ValueError):
            director_phase3.confirm_regional(plan, confirm=True, start=1, end=2)
        approved = director_phase3.confirm_regional(plan, confirm=True)
        self.assertTrue(approved["approved_to_queue"])
        self.assertFalse(approved["queued"])

    def test_later_continue_is_marked_dependent(self):
        lib = _film()
        jobs = [{
            "id": "chain-a",
            "shot_id": "open",
            "status": "done",
            "continuum_scene_ids": ["open", "turn"],
            "planned_duration": 10,
        }]
        plan = director_phase3.regional_plan(lib, "turn", jobs)
        self.assertEqual(plan["unit_ids"], ["open", "turn"])
        self.assertEqual(plan["dependents"], ["leave"])
        director_phase3.mark_dependents(lib, plan)
        self.assertTrue(lib["shots"][2]["continuity_stale"])
        lone = director_phase3.regional_plan(lib, "open", [{
            "id": "take-a", "shot_id": "open", "status": "done", "planned_duration": 5,
        }])
        self.assertEqual(lone["unit_ids"], ["open"])
        self.assertEqual(lone["dependents"], ["turn", "leave"])

    def test_quality_keeps_visual_checks_unrun(self):
        lib = _film()
        jobs = [{
            "id": "chain-a",
            "shot_id": "turn",
            "status": "done",
            "continuum_scene_ids": ["turn"],
            "planned_duration": 9,
        }]
        report = director_phase3.quality_review(lib, jobs, refs_dir=self.refs)
        kinds = {item["kind"] for item in report["issues"]}
        self.assertIn("missing_reference", kinds)
        self.assertIn("state_mismatch", kinds)
        self.assertIn("duration_mismatch", kinds)
        self.assertIn("continuum_mismatch", kinds)
        self.assertIn("dialogue_conflict", kinds)
        self.assertIn("prompt_conflict", kinds)
        self.assertFalse(report["visual_analysis_ran"])
        self.assertTrue(all(item["status"] == "not_run" for item in report["visual_checks"]))

    def test_old_project_loads_without_phase3_fields(self):
        cinema.CINEMA_FILE.write_text(json.dumps({
            "film_id": "old",
            "title": "Old",
            "shots": [{"id": "one", "text": "A quiet yard.", "mode": "t2v"}],
        }), encoding="utf-8")
        loaded = cinema.load()
        self.assertEqual(loaded["director_notes"], [])
        self.assertEqual(loaded["contact_sheets"], {})
        self.assertEqual(loaded["edit_history"]["past"], [])
        self.assertFalse(film_rules.direction_active(loaded))

    def test_export_keeps_review_fields(self):
        lib = _film()
        director_phase3.add_note(lib, {"text": "Hold", "start": 0, "end": 1})
        cinema.save(lib)
        exported = cinema.export_project_json()
        self.assertEqual(exported["director_notes"][0]["text"], "Hold")


if __name__ == "__main__":
    unittest.main()
