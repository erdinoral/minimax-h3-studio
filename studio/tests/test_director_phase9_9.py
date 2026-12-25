"""Phase 9.9 regression: duration-plan shot ids, chapter scope, and Continuum limits."""
from __future__ import annotations

import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="h3-phase9-9-"))
os.environ["H3_STUDIO_TEST"] = "1"
os.environ["H3_STUDIO_ROOT"] = str(ROOT)
os.environ["H3_STUDIO_DATA"] = str(ROOT / "data")
os.environ["H3_STUDIO_GALLERY"] = str(ROOT / "gallery")
os.environ["H3_COMFY_INPUT"] = str(ROOT / "input")
os.environ["H3_COMFY_OUTPUT"] = str(ROOT / "output")
os.environ["H3_STUDIO_TMP"] = str(ROOT / "tmp")
os.environ["H3_MODEL_ROOT"] = str(ROOT / "models")
os.environ["H3_STUDIO_LOGS"] = str(ROOT / "logs")
os.environ["COMFY_URL"] = "http://127.0.0.1:8794"
os.environ.pop("H3_DIRECTOR_LOCAL", None)

STUDIO = Path(__file__).resolve().parents[1]
if str(STUDIO) not in sys.path:
    sys.path.insert(0, str(STUDIO))

from lib.test_isolation import require_isolated_paths

require_isolated_paths()

from fastapi.testclient import TestClient

import server
from lib import cinema
from lib import director_scope


def shot(shot_id, text, *, chapter, duration=5, mode="t2v", selected_job="", dialogue="", bindings=None):
    row = {
        "id": shot_id,
        "text": text,
        "mode": mode,
        "durationSec": duration,
        "chapter": chapter,
        "structured": {"action": text, "dialogue": dialogue, "location": chapter, "camera": ""},
    }
    if selected_job:
        row["selected_job"] = selected_job
    if bindings:
        row["bindings"] = bindings
    return row


def two_chapter_film(**overrides):
    lib = {
        "film_id": "film-99",
        "title": "Phase 9.9",
        "quality": "768",
        "duration": 5,
        "continuum_grouping": "chapter",
        "chapters": ["A", "B"],
        "shots": [
            shot("k9", "Ada A bolumunde bekler.", chapter="A", selected_job="job-a", dialogue="Bekle.",
                 bindings=[{"role": "character", "name": "Ada", "asset_id": "ada"}]),
            shot("z2", "Yagmur B bolumunde baslar.", chapter="B", selected_job="job-b"),
        ],
    }
    lib.update(overrides)
    return lib


class Phase99Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def setUp(self):
        server._fake_produce_log.clear()
        server._jobs.clear()
        saved = self.client.put("/api/cinema", json=two_chapter_film())
        self.assertEqual(saved.status_code, 200, saved.text)

    def cinema(self):
        return self.client.get("/api/cinema").json()

    def ids(self, lib=None):
        lib = lib or self.cinema()
        return [(item.get("id"), item.get("chapter"), item.get("durationSec"), item.get("mode")) for item in lib.get("shots") or []]

    def preview(self, **payload):
        body = {
            "film_id": "film-99",
            "film_seconds": 10,
            "clip_seconds": 5,
            "source": "template",
            "hardware_known": False,
            "scope": "append",
        }
        body.update(payload)
        response = self.client.post("/api/cinema/duration-plan", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def apply(self, preview, **extra):
        body = {
            "token": preview["token"],
            "film_id": preview.get("film_id") or "film-99",
            "revision": preview["revision"],
            "scope": preview.get("scope") or "append",
        }
        body.update(extra)
        return self.client.post("/api/cinema/duration-plan/apply", json=body)

    def test_replace_keeps_selected_chapter_and_position(self):
        before = self.ids()
        preview = self.preview(scope="replace_selected", selected_shot_ids=["k9"])
        self.assertTrue(preview.get("ok"), preview)
        applied = self.apply(preview, confirm_scope_change=True)
        self.assertEqual(applied.status_code, 200, applied.text)
        after = self.cinema()
        replaced = [item for item in after["shots"] if item.get("chapter") == "A"]
        self.assertEqual(len(replaced), 2)
        self.assertTrue(all(item.get("chapter") == "A" for item in after["shots"][:2]))
        self.assertEqual(after["shots"][-1]["id"], "z2")
        self.assertEqual(after["shots"][-1]["chapter"], "B")
        self.assertNotIn("k9", [item["id"] for item in after["shots"]])
        self.assertEqual(before[0][1], "A")

    def test_second_append_does_not_reuse_plan_ids(self):
        first = self.preview(scope="replace_selected", selected_shot_ids=["k9"])
        self.assertEqual(self.apply(first, confirm_scope_change=True).status_code, 200)
        second = self.preview(scope="append")
        self.assertTrue(second.get("ok"), second)
        self.assertEqual(self.apply(second, confirm_scope_change=True).status_code, 200)
        ids = [item["id"] for item in self.cinema()["shots"]]
        self.assertEqual(len(ids), len(set(ids)), ids)
        self.assertNotEqual(ids, ["p1", "p2", "z2", "p1", "p2"])

    def test_preview_ids_are_unique_and_kept_on_apply(self):
        preview = self.preview(scope="append", target_chapter="B")
        self.assertTrue(preview.get("ok"), preview)
        plan_ids = [item["id"] for item in preview["sections"]]
        self.assertEqual(len(plan_ids), len(set(plan_ids)))
        existing = {item["id"] for item in self.cinema()["shots"]}
        self.assertTrue(existing.isdisjoint(plan_ids))
        self.assertEqual(preview.get("target_chapter"), "B")
        self.assertEqual(self.apply(preview, confirm_scope_change=True).status_code, 200)
        after_ids = [item["id"] for item in self.cinema()["shots"]]
        for plan_id in plan_ids:
            self.assertIn(plan_id, after_ids)
        self.assertEqual(preview.get("jobs"), self.cinema()["duration_plan"]["jobs"])

    def test_existing_project_ids_are_not_renamed(self):
        lib = two_chapter_film()
        lib["shots"][0]["id"] = "p1"
        self.client.put("/api/cinema", json=lib)
        preview = self.preview(scope="append")
        self.assertTrue(preview.get("ok"), preview)
        self.assertEqual(self.cinema()["shots"][0]["id"], "p1")
        plan_ids = [item["id"] for item in preview["sections"]]
        self.assertNotIn("p1", plan_ids)
        applied = self.apply(preview, confirm_scope_change=True)
        self.assertEqual(applied.status_code, 200, applied.text)
        self.assertEqual(self.cinema()["shots"][0]["id"], "p1")

    def test_unsafe_replace_scopes_are_rejected(self):
        disjoint = self.preview(scope="replace_selected", selected_shot_ids=["k9", "z2"])
        self.assertFalse(disjoint.get("ok"), disjoint)
        self.assertTrue(disjoint.get("errors"))
        lib = two_chapter_film()
        lib["shots"].insert(1, shot("m3", "Ada devam eder.", chapter="A", mode="continue"))
        self.client.put("/api/cinema", json=lib)
        partial = self.preview(scope="replace_selected", selected_shot_ids=["m3"])
        self.assertFalse(partial.get("ok"), partial)
        self.assertTrue(any("linked" in str(item) or "group" in str(item) for item in partial.get("errors") or []))

    def test_chapter_join_requires_visible_scope_and_confirmation(self):
        preview = self.preview(scope="append", target_chapter="B")
        self.assertTrue(preview.get("affected_existing_shot_ids") or preview.get("scope_change"))
        denied = self.apply(preview)
        self.assertEqual(denied.status_code, 409, denied.text)
        self.assertEqual([item["id"] for item in self.cinema()["shots"]], ["k9", "z2"])
        preview = self.preview(scope="append", target_chapter="B")
        accepted = self.apply(preview, confirm_scope_change=True)
        self.assertEqual(accepted.status_code, 200, accepted.text)

    def test_limits_are_reported_separately_and_hardware_stays_uncertain(self):
        preview = self.preview(
            film_seconds=30,
            clip_seconds=5,
            grouping="chapter",
            source="beats",
            beats=[{"seconds": 5, "location": "koridor", "event": "yuruyus", "continue_move": index > 0} for index in range(6)],
        )
        self.assertTrue(preview.get("ok"), preview)
        self.assertEqual(preview.get("piece_seconds"), 5)
        self.assertEqual(preview.get("total_seconds"), 30)
        self.assertTrue(preview.get("job_seconds"))
        self.assertEqual(preview.get("job_pack"), 16)
        self.assertGreaterEqual(preview.get("job_count") or 0, 1)
        self.assertEqual(len(preview["sections"]), 6)
        self.assertEqual([item["seconds"] for item in preview["sections"]], [5, 5, 5, 5, 5, 5])
        self.assertEqual(preview.get("jobs"), preview.get("continuum_scene_ids"))
        self.assertTrue(any("unknown" in str(item).lower() or "guarantee" in str(item).lower() for item in preview.get("warnings") or []))
        self.assertFalse(preview.get("hardware_certain"))

    def test_three_appends_replace_save_undo_and_fake_queue_keep_target_ids(self):
        before = copy.deepcopy(self.cinema())
        chapters_before = [(item["id"], item["chapter"]) for item in before["shots"]]
        for chapter in ("B", "B", "A"):
            preview = self.preview(scope="append", target_chapter=chapter)
            self.assertTrue(preview.get("ok"), preview)
            applied = self.apply(preview, confirm_scope_change=True)
            self.assertEqual(applied.status_code, 200, applied.text)
        after_appends = self.cinema()
        ids = [item["id"] for item in after_appends["shots"]]
        self.assertEqual(len(ids), len(set(ids)), ids)
        self.assertEqual(after_appends["shots"][0]["id"], "k9")
        self.assertEqual(after_appends["shots"][0].get("selected_job"), "job-a")

        middle = next(item for item in after_appends["shots"] if item.get("chapter") == "B" and item["id"] != "z2")
        partial = self.preview(scope="replace_selected", selected_shot_ids=[middle["id"]], film_seconds=10, clip_seconds=5)
        self.assertFalse(partial.get("ok"), partial)
        self.assertIn("partial_linked_group", partial.get("errors") or [])
        middle_index = next(index for index, item in enumerate(after_appends["shots"]) if item["id"] == middle["id"])
        linked = [after_appends["shots"][middle_index]["id"], after_appends["shots"][middle_index + 1]["id"]]
        preview = self.preview(scope="replace_selected", selected_shot_ids=linked, film_seconds=10, clip_seconds=5)
        self.assertTrue(preview.get("ok"), preview)
        self.assertEqual(self.apply(preview, confirm_scope_change=True).status_code, 200)
        replaced = self.cinema()
        self.assertNotIn(middle["id"], [item["id"] for item in replaced["shots"]])
        for shot_id in linked:
            self.assertNotIn(shot_id, [item["id"] for item in replaced["shots"]])
        new_ids = [item["id"] for item in preview["sections"]]
        for plan_id in new_ids:
            match = next(item for item in replaced["shots"] if item["id"] == plan_id)
            self.assertEqual(match.get("chapter"), "B")

        cinema.save(replaced)
        opened = cinema.load()
        self.assertEqual(
            [(item["id"], item.get("chapter"), item.get("durationSec")) for item in opened["shots"]],
            [(item["id"], item.get("chapter"), item.get("durationSec")) for item in replaced["shots"]],
        )
        groups = director_scope.job_groups(opened["shots"], grouping=opened.get("continuum_grouping") or "cuts")
        self.assertEqual([[shot["id"] for shot in group] for group in groups], opened["duration_plan"]["jobs"])

        target = new_ids[0]
        kept_job = next(item.get("selected_job") for item in opened["shots"] if item["id"] == "z2")
        produced = self.client.post("/api/cinema/takes/produce", json={
            "film_id": "film-99",
            "shot_id": target,
            "request_id": "phase99-target",
            "count": 1,
        })
        self.assertEqual(produced.status_code, 200, produced.text)
        log = self.client.get("/api/test/produce-log").json()["requests"]
        self.assertEqual(len(log), 1)
        self.assertIn(target, log[0].get("scene_ids") or [])
        self.assertNotIn("k9", log[0].get("scene_ids") or [])
        self.assertEqual(next(item.get("selected_job") for item in self.cinema()["shots"] if item["id"] == "z2"), kept_job)
        self.assertLessEqual(int(log[0].get("loaded_seconds") or log[0].get("chunk_seconds") or 0), 5)
        self.assertNotEqual(int(log[0].get("loaded_seconds") or 0), 30)

        undone = self.client.post("/api/director/plan/undo", json={})
        self.assertEqual(undone.status_code, 200, undone.text)
        restored_ids = [item["id"] for item in self.cinema()["shots"]]
        for shot_id in linked:
            self.assertIn(shot_id, restored_ids)
        self.assertEqual(chapters_before[0], ("k9", "A"))

    def test_six_by_five_chain_keeps_internal_pieces(self):
        preview = self.preview(
            film_seconds=30,
            clip_seconds=5,
            grouping="chapter",
            source="beats",
            scope="replace_selected",
            selected_shot_ids=["k9", "z2"],
            beats=[{"seconds": 5, "location": "koridor", "event": "yuruyus", "continue_move": index > 0} for index in range(6)],
        )
        # Replacing both chapters is multi-chapter and must be refused rather than silently remapped.
        self.assertFalse(preview.get("ok"), preview)
        solo = two_chapter_film()
        solo["shots"] = [shot("k9", "Tek bolum.", chapter="A")]
        solo["chapters"] = ["A"]
        self.client.put("/api/cinema", json=solo)
        preview = self.preview(
            film_seconds=30,
            clip_seconds=5,
            grouping="chapter",
            source="beats",
            scope="replace_selected",
            selected_shot_ids=["k9"],
            beats=[{"seconds": 5, "location": "koridor", "event": "yuruyus", "continue_move": index > 0} for index in range(6)],
        )
        self.assertTrue(preview.get("ok"), preview)
        self.assertEqual([item["seconds"] for item in preview["sections"]], [5, 5, 5, 5, 5, 5])
        self.assertEqual(preview.get("job_count"), 1)
        self.assertEqual(self.apply(preview, confirm_scope_change=True).status_code, 200)
        shots = self.cinema()["shots"]
        self.assertEqual(len(shots), 6)
        self.assertEqual([item.get("durationSec") for item in shots], [5, 5, 5, 5, 5, 5])
        produced = self.client.post("/api/cinema/takes/produce", json={
            "film_id": "film-99",
            "shot_id": shots[0]["id"],
            "request_id": "phase99-chain",
            "count": 1,
        })
        self.assertEqual(produced.status_code, 200, produced.text)
        log = self.client.get("/api/test/produce-log").json()["requests"][-1]
        self.assertEqual(log.get("scene_ids"), [item["id"] for item in shots])
        self.assertEqual(int(log.get("chunk_seconds") or 0), 5)
        self.assertEqual(int(log.get("loaded_seconds") or 0), 5)
        self.assertEqual(int(log.get("combined_seconds") or 0), 30)
        self.assertEqual(int(log.get("chunk_count") or 0), 6)


if __name__ == "__main__":
    unittest.main()
