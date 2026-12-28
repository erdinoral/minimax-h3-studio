import ast
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, Literal, Optional
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from studio.lib import cinema, continuum, director_identity, director_phase2, director_phase3, director_scope, film_rules


def _shot(shot_id, mode, title, text, camera, beats=""):
    return {
        "id": shot_id,
        "mode": mode,
        "chapter": "Bölüm 1",
        "scene": title,
        "durationSec": 5,
        "text": text,
        "structured": {
            "title": title,
            "action": text,
            "camera": camera,
            "beats": beats,
            "dialogue": "",
        },
        "bindings": [],
        "review": "draft",
    }


def _film():
    return {
        "film_id": "takes-film",
        "duration": 5,
        "quality": "480",
        "seed": 42,
        "continuum_grouping": "cuts",
        "audio": {"mode": "silent"},
        "film_rules": {"visual_language": "natural light"},
        "shots": [
            _shot("s1", "t2v", "Kahvaltı", "A woman sits at breakfast. 0–1 s she lifts the cup.", "eye-level medium shot"),
            _shot("s2", "t2v", "Bildirim", "A phone lights up on the table. Camera: eye-level medium shot.", "eye-level medium shot",
                  "0–1 s | The phone lights. Camera: eye-level medium shot."),
            _shot("s3", "continue", "Bildirim", "She reads the notification.", "eye-level medium shot"),
            _shot("s4", "t2v", "Kapı", "She stands and walks to the door.", "wide shot from the hall"),
            _shot("s5", "continue", "Kapı", "She reaches the handle.", "wide shot from the hall"),
            _shot("s6", "continue", "Kapı", "She opens the door.", "wide shot from the hall"),
        ],
    }


def _jobs():
    return [
        {"id": "job-1", "shot_id": "s1", "status": "done", "created_at": 1, "seed": 42, "film_id": "takes-film",
         "continuum_scene_ids": ["s1"], "planned_duration": 5, "take_index": 1},
        {"id": "job-2", "shot_id": "s2", "status": "done", "created_at": 2, "seed": 42, "film_id": "takes-film",
         "continuum_scene_ids": ["s2", "s3"], "planned_duration": 10, "take_index": 1},
        {"id": "job-3", "shot_id": "s4", "status": "done", "created_at": 3, "seed": 42, "film_id": "takes-film",
         "continuum_scene_ids": ["s4", "s5", "s6"], "planned_duration": 15, "take_index": 1},
    ]


class DirectorTakesTests(unittest.TestCase):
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
        self.lib = _film()
        for shot, job in (("s1", "job-1"), ("s2", "job-2"), ("s3", "job-2"), ("s4", "job-3"), ("s5", "job-3"), ("s6", "job-3")):
            next(item for item in self.lib["shots"] if item["id"] == shot)["selected_job"] = job

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.tmp.cleanup()

    def test_card_labels_keep_single_and_linked_kinds_apart(self):
        shots = self.lib["shots"]
        groups = director_scope.narrative_groups(shots)
        self.assertEqual([len(group["shots"]) for group in groups], [1, 2, 3])
        self.assertEqual(
            director_scope.card_label(shots, groups[0]["shots"]),
            "01 · Kahvaltı · 5 sn · Tek sahne",
        )
        self.assertEqual(
            director_scope.card_label(shots, groups[1]["shots"]),
            "02–03 · Bildirim · 10 sn · Bağlı çekim",
        )
        self.assertNotIn("Continuum", director_scope.card_label(shots, groups[0]["shots"]))

    def test_cuts_and_chapter_job_scope_differ_from_story_cards(self):
        shots = self.lib["shots"]
        cuts = director_scope.job_groups(shots, grouping="cuts", pack=16)
        chapter = director_scope.job_groups(shots, grouping="chapter", pack=16)
        self.assertEqual([[shot["id"] for shot in group] for group in cuts], [["s1"], ["s2", "s3"], ["s4", "s5", "s6"]])
        self.assertEqual([[shot["id"] for shot in group] for group in chapter], [["s1", "s2", "s3", "s4", "s5", "s6"]])
        scope = director_scope.scope_for_shot(self.lib, "s3", _jobs(), grouping="cuts", pack=16)
        self.assertEqual(scope["narrative_ids"], ["s2", "s3"])
        self.assertEqual(scope["job_ids"], ["s2", "s3"])
        self.assertEqual(scope["job_seconds"], 10)
        jobs = _jobs() + [{
            "id": "job-2b", "shot_id": "s2", "status": "done", "created_at": 9, "film_id": "takes-film",
            "continuum_scene_ids": ["s2", "s3"], "planned_duration": 10,
        }]
        self.assertEqual(director_scope.scope_for_shot(self.lib, "s3", jobs, grouping="cuts", pack=16)["job_id"], "job-2")

    def test_export_uses_three_unique_sources_and_thirty_seconds(self):
        sources = director_scope.export_sources(self.lib, _jobs())
        self.assertEqual([job["id"] for job in sources], ["job-1", "job-2", "job-3"])
        self.assertEqual(sum(float(job["planned_duration"]) for job in sources), 30)

    def test_chapter_scope_covers_independent_cuts_in_one_job(self):
        lib = _film()
        lib["continuum_grouping"] = "chapter"
        jobs = [{
            "id": "chapter-job", "shot_id": "s1", "status": "done", "created_at": 1, "film_id": "takes-film",
            "continuum_scene_ids": ["s1", "s2", "s3", "s4", "s5", "s6"], "planned_duration": 30,
        }]
        scope = director_scope.scope_for_shot(lib, "s4", jobs, grouping="chapter", pack=16)
        self.assertEqual(scope["narrative_ids"], ["s4", "s5", "s6"])
        self.assertEqual(scope["job_ids"], ["s1", "s2", "s3", "s4", "s5", "s6"])
        for shot in lib["shots"]:
            shot["selected_job"] = "chapter-job"
        self.assertEqual([job["id"] for job in director_scope.export_sources(lib, jobs)], ["chapter-job"])

    def test_new_over_shoulder_changes_only_the_target_copy(self):
        before = json.dumps(self.lib, sort_keys=True)
        plan = director_scope.plan_new_take(
            self.lib, "s6", _jobs(), mode="camera", framing_id="over_shoulder", movement_id="static",
            count=1, quality="480", grouping="cuts",
        )
        self.assertEqual(json.dumps(self.lib, sort_keys=True), before)
        self.assertEqual(plan["scope"]["job_ids"], ["s4", "s5", "s6"])
        self.assertIn("6. çekimin açısı değişecek", plan["summary"])
        self.assertIn("4–6 birlikte 15 sn", plan["summary"])
        copies = {item["id"]: item for item in plan["copies"]}
        self.assertEqual(copies["s5"]["structured"]["camera"], "wide shot from the hall")
        self.assertEqual(copies["s5"]["text"], "She reaches the handle.")
        self.assertIn("over the near shoulder", copies["s6"]["structured"]["camera"])
        self.assertTrue(copies["s6"]["take_camera_lock"])
        self.assertEqual(plan["seed"], 42)
        self.assertFalse(plan["vary_seed"])
        self.assertFalse(plan["auto_select"])
        prompt = director_identity.prompt_for_shot(copies["s6"], {**self.lib, "shots": [
            copies.get(shot["id"], shot) for shot in self.lib["shots"]
        ]}, silent=True)
        self.assertIn("over the near shoulder", prompt)
        self.assertNotIn("wide shot from the hall", prompt)
        previous = director_identity.prompt_for_shot(copies["s5"], {**self.lib, "shots": [
            copies.get(shot["id"], shot) for shot in self.lib["shots"]
        ]}, silent=True)
        self.assertIn("wide shot from the hall", previous)
        self.assertIn("She reaches the handle.", previous)

    def test_existing_three_takes_do_not_block_one_new_angle(self):
        jobs = _jobs() + [
            {"id": "job-3b", "shot_id": "s4", "status": "done", "created_at": 4, "film_id": "takes-film",
             "continuum_scene_ids": ["s4", "s5", "s6"], "take_index": 2},
            {"id": "job-3c", "shot_id": "s4", "status": "done", "created_at": 5, "film_id": "takes-film",
             "continuum_scene_ids": ["s4", "s5", "s6"], "take_index": 3},
        ]
        self.assertEqual(director_scope.next_take_index(self.lib["shots"][5], jobs), 4)
        plan = director_scope.plan_new_take(self.lib, "s6", jobs, mode="camera", framing_id="close_up", count=1)
        self.assertEqual(plan["count"], 1)

    def test_camera_catalog_reuses_library_movement(self):
        catalog = director_scope.camera_catalog()
        self.assertEqual([item["id"] for item in catalog["framings"]], [
            "close_up", "over_shoulder", "low_three_quarter", "overhead",
        ])
        self.assertTrue(all(item["reused"] for item in catalog["movements"]))
        self.assertIn("static", catalog["movements"][0]["library_prompt"].lower() + catalog["movements"][0]["camera"].lower())

    def test_unparsed_camera_text_stays_a_conflict_until_edited(self):
        shot = self.lib["shots"][1]
        shot["text"] = "She looks down. The camera stays in a locked close-up from the left."
        shot["structured"]["camera"] = ""
        shot["structured"]["beats"] = ""
        plan = director_scope.plan_new_take(
            self.lib, "s2", _jobs(), mode="camera", framing_id="overhead", movement_id="follow",
        )
        self.assertTrue(plan["conflicts"])
        resolved = director_scope.plan_new_take(
            self.lib, "s2", _jobs(), mode="camera", framing_id="overhead", movement_id="follow",
            resolved_text="She looks down. Camera: gentle high angle looking along the room.",
        )
        self.assertEqual(resolved["conflicts"], [])
        self.assertIn("gentle high angle", resolved["copies"][0]["text"])

    def test_locked_camera_survives_general_director_variation(self):
        plan = director_scope.plan_new_take(
            self.lib, "s6", _jobs(), mode="camera", framing_id="over_shoulder", movement_id="push_in",
        )
        varied = director_phase2.variation_shots(plan["copies"], 2, "director", target_id="s6")
        target = next(item for item in varied if item["id"] == "s6")
        self.assertIn("over the near shoulder", target["structured"]["camera"])
        self.assertNotEqual(target["structured"]["camera"], director_phase2.variation_shots(
            self.lib["shots"], 2, "director", target_id="s6"
        )[-1]["structured"]["camera"])

    def test_select_rejects_wrong_film_missing_file_and_unfinished_job(self):
        jobs = _jobs() + [
            {"id": "job-wait", "shot_id": "s1", "status": "queued", "created_at": 9, "film_id": "takes-film"},
            {"id": "job-gap", "shot_id": "s1", "status": "done", "created_at": 10, "film_id": "takes-film"},
            {"id": "other", "shot_id": "s1", "status": "done", "created_at": 11, "film_id": "other-film"},
        ]
        with self.assertRaises(ValueError):
            director_phase3.select_take(self.lib, "s1", "job-wait", jobs=jobs, film_id="takes-film", file_ready=lambda _id: True)
        with self.assertRaises(ValueError):
            director_phase3.select_take(self.lib, "s1", "job-gap", jobs=jobs, film_id="takes-film", file_ready=lambda job_id: job_id != "job-gap")
        with self.assertRaises(ValueError):
            director_phase3.select_take(self.lib, "s1", "other", jobs=jobs, film_id="takes-film", file_ready=lambda _id: True)
        with self.assertRaises(ValueError):
            director_phase3.select_take(self.lib, "s1", "job-1", jobs=jobs, film_id="wrong", file_ready=lambda _id: True)

    def test_preview_selection_stays_until_use_then_undo_and_continue_source(self):
        jobs = _jobs() + [{
            "id": "job-3b", "shot_id": "s4", "status": "done", "created_at": 8, "seed": 42, "film_id": "takes-film",
            "continuum_scene_ids": ["s4", "s5", "s6"], "planned_duration": 15, "take_index": 2,
            "take_camera_id": "over_shoulder+static",
        }]
        compared = director_phase3.compare_takes(self.lib["shots"][5], jobs, film_id="takes-film", file_ready=lambda _id: True)
        self.assertEqual(compared["takes"][0]["letter"], "A")
        self.assertTrue(compared["takes"][0]["selected"])
        self.assertEqual(self.lib["shots"][5]["selected_job"], "job-3")
        self.assertEqual([job["id"] for job in director_scope.export_sources(self.lib, jobs)], ["job-1", "job-2", "job-3"])
        director_phase3.select_take(self.lib, "s6", "job-3b", jobs=jobs, film_id="takes-film", file_ready=lambda _id: True)
        self.assertEqual([shot["selected_job"] for shot in self.lib["shots"][3:]], ["job-3b", "job-3b", "job-3b"])
        cinema.save(self.lib)
        reopened = cinema.load()
        self.assertEqual(reopened["shots"][5]["selected_job"], "job-3b")
        director_phase3.undo_edit(reopened)
        self.assertEqual(reopened["shots"][5]["selected_job"], "job-3")
        self.assertEqual(director_phase2.selected_continue_source(reopened["shots"][5], jobs), "job-3")

    def test_compare_lists_unfinished_and_missing_without_selecting_them(self):
        jobs = _jobs() + [
            {"id": "job-run", "shot_id": "s1", "status": "running", "created_at": 6, "film_id": "takes-film"},
            {"id": "job-miss", "shot_id": "s1", "status": "done", "created_at": 7, "film_id": "takes-film"},
        ]
        compared = director_phase3.compare_takes(
            self.lib["shots"][0], jobs, film_id="takes-film",
            file_ready=lambda job_id: job_id != "job-miss",
        )
        by_id = {take["id"]: take for take in compared["takes"]}
        self.assertFalse(by_id["job-run"]["selectable"])
        self.assertTrue(by_id["job-miss"]["missing_file"])
        self.assertFalse(by_id["job-miss"]["selectable"])
        self.assertEqual(by_id["job-miss"]["url"], "")

    def test_old_project_without_jobs_still_selects_by_id(self):
        lib = {"film_id": "old", "shots": [{"id": "open", "mode": "t2v", "selected_job": "take-a", "text": "Open."}]}
        director_phase3.select_take(lib, "open", "take-b")
        self.assertEqual(lib["shots"][0]["selected_job"], "take-b")

    def test_source_text_survives_compiled_prompt_save(self):
        shot = self.lib["shots"][0]
        shot["text"] = "A woman sits at breakfast."
        shot["source_text"] = "A woman sits at breakfast."
        cinema.save(self.lib)
        saved = cinema.load()["shots"][0]
        self.assertEqual(saved["source_text"], "A woman sits at breakfast.")
        self.assertIn("integrated_multimodal_description", saved["text"])
        self.assertNotEqual(saved["production_prompt"], saved["source_text"])
        self.assertIn("A woman sits at breakfast.", saved["production_prompt"])

    def test_empty_compare_has_no_takes(self):
        compared = director_phase3.compare_takes(self.lib["shots"][0], [], film_id="takes-film")
        self.assertEqual(compared["takes"], [])

    def test_fake_queue_new_angle_is_one_combined_job(self):
        plan = director_scope.plan_new_take(
            self.lib, "s6", _jobs(), mode="camera", framing_id="over_shoulder", movement_id="static",
            quality="480", grouping="cuts",
        )
        copies = plan["copies"]
        prompts = [
            director_identity.prompt_for_shot(item, {**self.lib, "shots": [
                next((copy for copy in copies if copy["id"] == shot["id"]), shot) for shot in self.lib["shots"]
            ]}, silent=True)
            for item in copies
        ]
        tree = ast.parse((Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8"))
        names = {"BatchBody", "CinemaProduceBody", "_queue_director_chains",
                 "_cinema_previous_clip", "_cinema_shot_already_produced"}
        nodes = [node for node in tree.body if getattr(node, "name", "") in names]
        calls = []

        async def seamless(**kw):
            calls.append(kw)
            return {"jobs": [dict(
                id="alt-" + str(len(calls)),
                mode="continuum",
                status="queued",
                shot_id=kw["parsed"][0]["id"],
                continuum_scene_ids=[shot["id"] for shot in kw["parsed"]],
                planned_duration=kw["body"].duration * len(kw["parsed"]),
                prompt=kw["prompts"][-1],
            )]}

        async def capabilities():
            return {"continuum_ready": True, "native_tail_ready": False}

        ns = dict(
            BaseModel=BaseModel, Field=Field, field_validator=field_validator,
            Any=Any, Optional=Optional, Literal=Literal, HTTPException=HTTPException,
            continuum=continuum, _queue_cinema_seamless=seamless,
            workflow_capabilities=capabilities, _sage_mode=lambda body: "disabled",
            _clip_record=lambda job_id: {"id": job_id, "director_root_id": "job-3"},
            _save_jobs=lambda: None, _jobs=[], _gallery=[],
        )
        ns["normalize_quality"] = lambda value: value
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "director-chains", "exec"), ns)
        body = ns["CinemaProduceBody"](
            quality="480", steps=18, duration=5, seamless=True, seamless_backend="continuum",
            continuum_grouping="cuts",
        )
        result = asyncio.run(ns["_queue_director_chains"](
            body=body, parsed=copies, prompts=prompts, lib=self.lib, audio={},
            cinema_batch="take", silent=True, purpose="short_film",
            reference_plans=[{"hits": [], "ref_images": []} for _ in copies],
            parent_job_ids=[None, None, None],
        ))
        self.assertEqual(len(result["jobs"]), 1)
        self.assertEqual(result["jobs"][0]["continuum_scene_ids"], ["s4", "s5", "s6"])
        self.assertEqual(result["jobs"][0]["planned_duration"], 15)
        self.assertIn("over the near shoulder", prompts[-1])
        self.assertNotIn("wide shot from the hall", prompts[-1])
        self.assertIn("wide shot from the hall", prompts[1])
        self.assertEqual(self.lib["shots"][5]["selected_job"], "job-3")

    def test_native_tail_pack_splits_a_three_section_plan_at_low_quality_cap(self):
        shots = self.lib["shots"][3:]
        packed = director_scope.job_groups(shots, grouping="cuts", pack=director_scope.queue_pack("480", True, 16))
        self.assertEqual([[shot["id"] for shot in group] for group in packed], [["s4", "s5"], ["s6"]])
        wide = director_scope.job_groups(shots, grouping="cuts", pack=director_scope.queue_pack("480", False, 16))
        self.assertEqual([[shot["id"] for shot in group] for group in wide], [["s4", "s5", "s6"]])


if __name__ == "__main__":
    unittest.main()
