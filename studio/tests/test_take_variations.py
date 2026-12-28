import unittest

from studio.lib import continuum, director_phase2, director_phase3, film_rules, physical_choreography


def _continuum():
    shots = []
    for index, mode in enumerate(("t2v", "continue", "continue")):
        shots.append({
            "id": f"s{index + 1}",
            "mode": mode,
            "durationSec": 5,
            "text": "Mara ducks as Jin punches.",
            "structured": {
                "character": "Mara, Jin",
                "action": "Mara ducks as Jin punches.",
                "camera": "source camera beside the ropes",
            },
            "physical_events": [{
                "id": f"duck-{index + 1}",
                "start": 0.4,
                "at": 1.6,
                "end": 3.0,
                "actor_id": "jin",
                "target_id": "mara",
                "action": "punch",
                "effector": "right glove",
                "target_area": "head",
                "outcome": "evade",
                "reaction": "Mara bends her knees and lowers her head",
                "recovery": "Mara returns to guard",
                "defense": "Mara bends her knees and lowers her head before the glove arrives",
                "nearest_pass": "the visible gap above her hair",
            }],
        })
    return {
        "film_id": "ring",
        "duration": 5,
        "audio": {"mode": "silent"},
        "film_rules": {"camera_axis": "Mara stays screen left"},
        "characters": [
            {"id": "mara", "kind": "character", "name": "Mara"},
            {"id": "jin", "kind": "character", "name": "Jin"},
        ],
        "shots": shots,
        "take_count": 3,
        "seed": 42,
    }


class TakeVariationTests(unittest.TestCase):
    def test_seed_mode_keeps_prompt_and_changes_seed(self):
        lib = _continuum()
        rows = director_phase2.preview_take_alternatives(lib["shots"], lib, 3, "seed", 42)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["prompts"], rows[1]["prompts"])
        self.assertEqual(rows[1]["prompts"], rows[2]["prompts"])
        self.assertEqual(len({row["seed"] for row in rows}), 3)
        self.assertEqual({row["camera"] for row in rows}, {"source camera beside the ropes"})

    def test_director_mode_changes_camera_and_keeps_seed(self):
        lib = _continuum()
        rows = director_phase2.preview_take_alternatives(lib["shots"], lib, 3, "director", 42)
        self.assertEqual({row["seed"] for row in rows}, {42})
        cameras = [row["camera"] for row in rows]
        self.assertEqual(len(set(cameras)), 3)
        self.assertIn("close controlled follow", cameras[0])
        self.assertIn("dramatic low diagonal", cameras[1])
        self.assertIn("over the near shoulder", cameras[2])
        for row in rows:
            blob = "\n".join(row["prompts"])
            self.assertIn("visible gap above her hair", blob)
            self.assertIn("Mara", blob)
            self.assertNotIn("Stay here", blob)

    def test_fight_camera_sections_differ_when_camera_is_empty(self):
        lib = _continuum()
        for shot in lib["shots"]:
            shot["structured"].pop("camera", None)
        prompts = [
            film_rules.compile_shot_prompt(shot, lib, index=index, silent=True)
            for index, shot in enumerate(lib["shots"])
        ]
        self.assertIn("inside the ropes", prompts[0])
        self.assertIn("over-shoulder", prompts[1])
        self.assertIn("diagonal close shot", prompts[2])
        self.assertNotEqual(prompts[0], prompts[1])

    def test_failed_and_duplicate_jobs_do_not_fill_the_group(self):
        shot = {"id": "s1", "direction_signature": "sig-new"}
        jobs = [
            {"id": "same", "shot_id": "s1", "status": "done", "take_index": 1, "take_signature": "sig-new"},
            {"id": "same", "shot_id": "s1", "status": "done", "take_index": 1, "take_signature": "sig-new"},
            {"id": "bad", "shot_id": "s1", "status": "failed", "take_index": 2},
            {"id": "old", "shot_id": "s1", "status": "done", "take_index": 2, "take_signature": "sig-old"},
            {"id": "cancel", "shot_id": "s1", "status": "cancelled", "take_index": 3},
        ]
        self.assertEqual(director_phase2.missing_take_indices(shot, jobs, 3), [2, 3])

    def test_continuum_selection_covers_the_group(self):
        lib = _continuum()
        director_phase3.select_take(lib, "s2", "job-b")
        self.assertEqual([shot["selected_job"] for shot in lib["shots"]], ["job-b", "job-b", "job-b"])
        director_phase3.undo_edit(lib)
        self.assertEqual([shot.get("selected_job") or "" for shot in lib["shots"]], ["", "", ""])

    def test_three_continuum_alternatives_are_three_fifteen_second_jobs(self):
        lib = _continuum()
        jobs = []
        for mode in ("seed", "director"):
            jobs.clear()
            for take_index in director_phase2.missing_take_indices(lib["shots"][0], jobs, 3):
                copies = director_phase2.variation_shots(lib["shots"], take_index, mode)
                prompts = [shot["text"] for shot in copies]
                groups = continuum.director_takes(copies, prompts, pack=16, grouping="cuts")
                self.assertEqual(len(groups), 1)
                self.assertEqual(len(groups[0][0]), 3)
                jobs.append({
                    "id": f"{mode}-{take_index}",
                    "shot_id": "s1",
                    "continuum_scene_ids": ["s1", "s2", "s3"],
                    "status": "queued",
                    "take_index": take_index,
                    "planned_duration": 15,
                })
            self.assertEqual(len(jobs), 3)
            self.assertEqual({job["planned_duration"] for job in jobs}, {15})
            self.assertEqual(director_phase2.missing_take_indices(lib["shots"][0], jobs, 3), [])

    def test_explicit_camera_is_not_replaced(self):
        lib = _continuum()
        plan = physical_choreography.fight_camera_plan(lib["shots"][0], lib, 0)
        self.assertEqual(plan, "")


if __name__ == "__main__":
    unittest.main()
