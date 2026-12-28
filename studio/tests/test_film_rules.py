import ast
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, Literal, Optional
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from studio.lib import cinema, continuum, director_identity, film_rules

ROOT = Path(__file__).resolve().parents[1]


def _film():
    return {
        "film_id": "film-rules",
        "duration": 5,
        "audio": {"mode": "film"},
        "film_rules": {
            "visual_language": "thin ink lines, flat colour",
            "lighting": "cold blue snow, one warm slit",
            "world_physics": "cloth settles after the body stops",
            "camera_axis": "camera stays on the yard side",
            "performance": "pain stays in the eyes",
            "sound": "wind and cloth, no score",
            "audience": "the red thread is seen only in the finale",
        },
        "audience_reveals": [{
            "fact": "red thread",
            "aliases": ["red thread", "kırmızı iplik"],
            "shot_id": "finale",
        }],
        "characters": [{
            "id": "hero",
            "kind": "character",
            "name": "Swordsman",
            "notes": "narrow dark eyes, pale face",
        }],
        "locations": [{"id": "yard", "kind": "location", "name": "Yard"}],
        "shots": [
            {
                "id": "open",
                "mode": "t2v",
                "durationSec": 5,
                "text": "Swordsman walks the yard. Do not show the red thread.",
                "structured": {
                    "character": "Swordsman",
                    "location": "Yard",
                    "action": "Swordsman walks the yard.",
                    "camera": "low three-quarter",
                    "facing": "right",
                    "audio": "wind over snow",
                    "beats": "\n".join(f"{i}–{i+1} s | walk" for i in range(5)),
                },
            },
            {
                "id": "hurt",
                "mode": "continue",
                "durationSec": 5,
                "text": "Halfway through, the left leg is injured.",
                "state_events": [{
                    "at": 2.5,
                    "character": "Swordsman",
                    "field": "damage",
                    "value": "left leg injured, limps",
                    "ends": "change",
                }],
                "structured": {
                    "character": "Swordsman",
                    "location": "Yard",
                    "action": "The left leg is injured mid-shot, then he limps.",
                    "facing": "right",
                    "audio": "a short cry, then uneven steps",
                },
            },
            {
                "id": "coat",
                "mode": "continue",
                "durationSec": 5,
                "text": "He changes coat and keeps limping.",
                "state_events": [{
                    "at": 1,
                    "character": "Swordsman",
                    "field": "wardrobe",
                    "value": "dark travelling coat",
                    "ends": "change",
                }],
                "structured": {
                    "character": "Swordsman",
                    "location": "Yard",
                    "action": "He changes into a dark travelling coat.",
                    "facing": "right",
                },
            },
            {
                "id": "cut",
                "mode": "t2v",
                "durationSec": 5,
                "text": "A new angle on the same yard.",
                "structured": {
                    "character": "Swordsman",
                    "location": "Yard",
                    "action": "He stops and looks back.",
                    "facing": "left",
                },
            },
            {
                "id": "silent",
                "mode": "t2v",
                "durationSec": 5,
                "text": "He listens.",
                "structured": {
                    "character": "Swordsman",
                    "location": "Yard",
                    "action": "He listens.",
                    "dialogue": "",
                    "audio": "wind and distant boards",
                },
            },
            {
                "id": "line",
                "mode": "t2v",
                "durationSec": 5,
                "text": "He speaks once.",
                "structured": {
                    "character": "Swordsman",
                    "speaker": "Swordsman",
                    "location": "Yard",
                    "action": "He speaks once.",
                    "dialogue": "Stay here.",
                },
            },
            {
                "id": "finale",
                "mode": "t2v",
                "durationSec": 5,
                "text": "A red thread lies on the snow.",
                "reveal": ["red thread"],
                "structured": {
                    "character": "Swordsman",
                    "location": "Yard",
                    "action": "A red thread lies on the snow.",
                },
            },
        ],
    }


class FilmRulesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.patches = [
            patch.object(cinema, "CINEMA_FILE", root / "film.json"),
            patch.object(cinema, "LIBRARY_FILE", root / "library.json"),
            patch.object(cinema, "FILMS_DIR", root / "films"),
            patch.object(cinema, "REFS_DIR", root / "refs"),
            patch.object(cinema, "_archive_film"),
        ]
        for item in self.patches:
            item.start()
        (root / "refs").mkdir()
        (root / "films").mkdir()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def test_injury_wardrobe_and_delete_recompute(self):
        lib = film_rules.apply(_film())
        hurt = next(shot for shot in lib["shots"] if shot["id"] == "hurt")
        coat = next(shot for shot in lib["shots"] if shot["id"] == "coat")
        self.assertEqual(hurt["entry_state"]["hero"]["damage"], "")
        self.assertIn("limps", hurt["exit_state"]["hero"]["damage"])
        self.assertIn("limps", coat["entry_state"]["hero"]["damage"])
        self.assertEqual(coat["exit_state"]["hero"]["wardrobe"], "dark travelling coat")
        self.assertIn("narrow dark eyes", lib["identities"][0]["face"])
        hurt["state_events"] = []
        lib = film_rules.apply(lib)
        coat = next(shot for shot in lib["shots"] if shot["id"] == "coat")
        self.assertEqual(coat["entry_state"]["hero"]["damage"], "")
        self.assertEqual(coat["exit_state"]["hero"]["wardrobe"], "dark travelling coat")

    def test_reorder_disable_and_stale_clip(self):
        lib = film_rules.apply(_film())
        coat = next(shot for shot in lib["shots"] if shot["id"] == "coat")
        coat["selected_job"] = "clip-coat"
        coat["produced_direction_signature"] = coat["direction_signature"]
        shots = lib["shots"]
        hurt = shots.pop(1)
        shots.append(hurt)
        lib["shots"] = shots
        lib = film_rules.apply(lib)
        coat = next(shot for shot in lib["shots"] if shot["id"] == "coat")
        self.assertEqual(coat["entry_state"]["hero"]["damage"], "")
        self.assertTrue(coat.get("stale"))
        self.assertEqual(coat["selected_job"], "clip-coat")

    def test_disabled_shot_does_not_advance_state(self):
        lib = _film()
        next(shot for shot in lib["shots"] if shot["id"] == "hurt")["enabled"] = False
        lib = film_rules.apply(lib)
        coat = next(shot for shot in lib["shots"] if shot["id"] == "coat")
        self.assertEqual(coat["entry_state"]["hero"]["damage"], "")

    def test_active_prompt_reaches_director_request(self):
        lib = film_rules.apply(_film())
        shot = lib["shots"][1]
        prompt = director_identity.prompt_for_shot(shot, lib)
        self.assertIn(film_rules.MANAGED_BEGIN, prompt)
        self.assertIn("limps", prompt)
        self.assertEqual(shot["text"], "Halfway through, the left leg is injured.")

    def test_surprise_stays_out_of_earlier_prompts(self):
        lib = film_rules.apply(_film())
        for shot in lib["shots"]:
            prompt = shot["production_prompt"].casefold()
            if shot["id"] == "finale":
                self.assertIn("red thread", prompt)
            else:
                self.assertNotIn("red thread", prompt)
                self.assertNotIn("kırmızı iplik", prompt)
                self.assertNotIn("do not show", prompt)

    def test_silence_and_one_line_dialogue(self):
        lib = _film()
        lib["audio"] = {"mode": "silent"}
        silent = next(shot for shot in lib["shots"] if shot["id"] == "silent")
        line = next(shot for shot in lib["shots"] if shot["id"] == "line")
        silent_prompt = film_rules.compile_shot_prompt(silent, lib, index=4, silent=True)
        self.assertIn("DIALOGUE: none", silent_prompt)
        self.assertIn("wind and distant boards", silent_prompt)
        self.assertNotIn("Stay here.", silent_prompt)
        line_prompt = film_rules.compile_shot_prompt(line, lib, index=5, silent=False)
        self.assertIn("Stay here.", line_prompt)
        self.assertEqual(line_prompt.count("Stay here."), 1)
        self.assertNotIn("How are you", line_prompt)

    def test_user_text_is_kept_and_reapply_is_stable(self):
        lib = film_rules.apply(_film())
        first = [shot["production_prompt"] for shot in lib["shots"]]
        texts = [shot["text"] for shot in lib["shots"]]
        again = film_rules.apply(lib)
        self.assertEqual([shot["text"] for shot in again["shots"]], texts)
        self.assertEqual([shot["production_prompt"] for shot in again["shots"]], first)
        self.assertEqual(again["shots"][0]["production_prompt"].count(film_rules.MANAGED_BEGIN), 1)

    def test_budget_is_not_silently_cut(self):
        lib = _film()
        with self.assertRaises(film_rules.FilmDirectionError):
            film_rules.compile_shot_prompt(lib["shots"][0], lib, index=0, budget=40)

    def test_missing_reference_is_reported(self):
        lib = _film()
        lib["characters"][0]["images"] = [{"file": "missing-face.png"}]
        lib["characters"][0]["image"] = "missing-face.png"
        lib["shots"][0]["bindings"] = [{"asset_id": "hero"}]
        report = film_rules.review(lib, refs_dir=cinema.REFS_DIR)
        self.assertTrue(any(item["file"] == "missing-face.png" for item in report["missing_files"]))

    def test_old_examples_still_open(self):
        for name in ("h3-cinema-v1.example.json", "h3-cinema-seamless-v1.example.json"):
            payload = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
            result = cinema.import_project_json(payload, new_film=True)
            self.assertTrue(result["cinema"]["shots"])
            self.assertFalse(film_rules.direction_active(result["cinema"]))

    def test_save_open_and_export_import_keep_new_data(self):
        cinema.save(_film())
        loaded = cinema.load()
        self.assertEqual(loaded["film_rules"]["camera_axis"], "camera stays on the yard side")
        self.assertEqual(loaded["shots"][1]["state_events"][0]["field"], "damage")
        exported = cinema.export_project_json()
        self.assertIn("film_rules", exported)
        cinema.import_project_json(exported, new_film=True)
        again = cinema.load()
        self.assertEqual(again["audience_reveals"][0]["fact"], "red thread")
        hurt = next(shot for shot in again["shots"] if shot.get("section_id") == "hurt" or "injured" in (shot.get("text") or ""))
        self.assertTrue(hurt.get("state_events") or again["shots"][1].get("state_events"))

    def test_inactive_prompt_matches_previous_path(self):
        fields = {"character": "Albedo", "action": "Albedo looks up.", "audio": "Rain and footsteps."}
        lib = {
            "characters": [{"id": "albedo", "kind": "character", "name": "Albedo", "voice": "soft"}],
            "locations": [],
        }
        shot = {"structured": fields, "text": cinema.compose_h3_prompt(fields)}
        prompt = director_identity.prompt_for_shot(shot, lib)
        self.assertNotIn(film_rules.MANAGED_BEGIN, prompt)
        self.assertIn("NO DIALOGUE IN THIS SECTION", prompt)


class FakeContinuumProducer(unittest.IsolatedAsyncioTestCase):
    def environment(self):
        tree = ast.parse((Path(__file__).parents[1] / "server.py").read_text(encoding="utf-8"))
        names = {"BatchBody", "CinemaProduceBody", "_queue_director_chains",
                 "_cinema_previous_clip", "_cinema_shot_already_produced"}
        nodes = [n for n in tree.body if getattr(n, "name", "") in names]
        calls = []

        async def seamless(**kw):
            calls.append(("continuum", kw))
            return {"jobs": [dict(
                id="cont-" + str(len(calls)),
                mode="continuum",
                status="queued",
                shot_id=kw["parsed"][0]["id"],
                continuum_scene_ids=[s["id"] for s in kw["parsed"]],
                planned_duration=kw["body"].duration * len(kw["parsed"]),
                gallery=False,
            )]}

        async def capabilities():
            return {"continuum_ready": True, "native_tail_ready": True}

        ns = dict(
            BaseModel=BaseModel, Field=Field, field_validator=field_validator,
            Any=Any, Optional=Optional, Literal=Literal, HTTPException=HTTPException,
            continuum=continuum, _queue_cinema_seamless=seamless,
            workflow_capabilities=capabilities, _sage_mode=lambda b: "disabled",
            _clip_record=lambda id: {"id": id, "director_root_id": "old-root"},
            _save_jobs=lambda: None, _jobs=[], _gallery=[],
        )
        ns["normalize_quality"] = lambda value: value
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "director-chains", "exec"), ns)
        return ns, calls

    async def queue(self, shots):
        ns, calls = self.environment()
        result = await ns["_queue_director_chains"](
            body=ns["CinemaProduceBody"](quality="480", steps=18, duration=5),
            parsed=shots,
            prompts=[shot["id"] for shot in shots],
            lib={"film_id": "film", "shots": shots},
            audio={}, cinema_batch="batch", silent=False, purpose="short_film",
            reference_plans=[{"hits": [], "ref_images": []} for _ in shots],
            parent_job_ids=[None] * len(shots),
        )
        return calls, result

    async def test_three_by_five_is_one_fifteen_second_result(self):
        shots = [
            dict(id="a", mode="t2v", text="A"),
            dict(id="b", mode="continue", text="B"),
            dict(id="c", mode="continue", text="C"),
        ]
        calls, result = await self.queue(shots)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(result["jobs"]), 1)
        self.assertEqual(result["jobs"][0]["planned_duration"], 15)
        self.assertEqual(result["jobs"][0]["continuum_scene_ids"], ["a", "b", "c"])
        self.assertFalse(result["jobs"][0].get("gallery"))

    async def test_two_by_five_is_one_ten_second_result_and_later_cut_is_independent(self):
        shots = [
            dict(id="a", mode="t2v", text="A"),
            dict(id="b", mode="continue", text="B"),
            dict(id="c", mode="t2v", text="C"),
            dict(id="d", mode="continue", text="D"),
        ]
        calls, result = await self.queue(shots)
        self.assertEqual(len(result["jobs"]), 2)
        self.assertEqual(result["jobs"][0]["planned_duration"], 10)
        self.assertEqual(result["jobs"][0]["continuum_scene_ids"], ["a", "b"])
        self.assertEqual(result["jobs"][1]["continuum_scene_ids"], ["c", "d"])
        self.assertNotEqual(result["jobs"][0]["id"], result["jobs"][1]["id"])
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
