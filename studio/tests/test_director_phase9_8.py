"""Phase 9.8 integration: provider calls, free commands, story plans, approved edits.

Fake provider replies and the isolated fake queue are not real model accuracy.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(tempfile.mkdtemp(prefix="h3-phase9-8-"))
os.environ["H3_STUDIO_TEST"] = "1"
os.environ["H3_STUDIO_ROOT"] = str(ROOT)
os.environ["H3_STUDIO_DATA"] = str(ROOT / "data")
os.environ["H3_STUDIO_GALLERY"] = str(ROOT / "gallery")
os.environ["H3_COMFY_INPUT"] = str(ROOT / "input")
os.environ["H3_COMFY_OUTPUT"] = str(ROOT / "output")
os.environ["H3_STUDIO_TMP"] = str(ROOT / "tmp")
os.environ["H3_MODEL_ROOT"] = str(ROOT / "models")
os.environ["H3_STUDIO_LOGS"] = str(ROOT / "logs")
os.environ["COMFY_URL"] = "http://127.0.0.1:8793"
os.environ.pop("H3_DIRECTOR_LOCAL", None)

STUDIO = Path(__file__).resolve().parents[1]
if str(STUDIO) not in sys.path:
    sys.path.insert(0, str(STUDIO))

from lib.test_isolation import require_isolated_paths

require_isolated_paths()

from fastapi.testclient import TestClient

import server
from lib import cinema
from lib import director_plan
from lib import director_scope
from lib.llm_runtime import GpuBusy

UI = (STUDIO / "static" / "director-local.js").read_text(encoding="utf-8")
REPORT: list[dict] = []


def shot(shot_id: str, text: str, *, duration: int = 5, mode: str = "t2v", chapter: str = "Bölüm 1",
         dialogue: str = "", camera: str = "", location: str = "", selected_job: str = "",
         bindings=None) -> dict:
    row = {
        "id": shot_id,
        "text": text,
        "mode": mode,
        "durationSec": duration,
        "chapter": chapter,
        "structured": {
            "dialogue": dialogue,
            "dialogue_lang": "tr" if dialogue else "",
            "camera": camera,
            "location": location,
            "action": text,
            "visible_characters": "Ada",
        },
    }
    if selected_job:
        row["selected_job"] = selected_job
    if bindings:
        row["bindings"] = bindings
    return row


def library(**overrides) -> dict:
    lib = {
        "film_id": "film-a",
        "title": "Phase 9.8",
        "quality": "768",
        "duration": 6,
        "continuum_grouping": "chapter",
        "chapters": ["Bölüm 1", "Bölüm 2"],
        "shots": [
            shot("k9", "Ada kapıyı açar.", dialogue="Kim var orada?", location="koridor",
                 selected_job="job-keep", bindings=[{"role": "character", "name": "Ada", "asset_id": "ada"}]),
            shot("a1", "Ada merdivene bakar.", chapter="Bölüm 1", location="koridor"),
            shot("m3", "Ada basamağa çıkar.", mode="continue", location="koridor"),
            shot("z2", "Yağmur sokağa düşer.", duration=8, chapter="Bölüm 2", location="sokak",
                 camera="eye-level medium shot"),
            shot("b8", "Ada durur.", chapter="Bölüm 2", location="sokak"),
            shot("c4", "Kapı kapanır.", duration=6, chapter="Bölüm 2", location="sokak"),
            shot("q7", "Ada geri döner.", chapter="Bölüm 2", location="sokak", selected_job="job-last"),
        ],
    }
    lib.update(overrides)
    return lib


def valid_plan_reply(source_text: str, dialogue: str = "Kim var orada?") -> str:
    source = {
        "duration": 5,
        "dialogue": dialogue,
        "action": source_text,
        "camera": "",
        "beats": "",
        "important": "",
        "character": "Ada",
        "location": "koridor",
        "audio": "",
        "opening_frame": "",
        "ending_frame": "",
        "visible_characters": "Ada",
        "dialogue_lang": "tr",
        "title": "",
        "mode": "t2v",
        "source_text": source_text,
        "camera_locked": False,
        "single_take": False,
        "reference_ids": [],
    }
    plan = director_plan.local_plan(source_text, task="to_h3", duration=5, source=source, language="tr")
    return json.dumps(plan, ensure_ascii=False)


def record(name: str, real_input, expected, actual) -> None:
    REPORT.append({
        "test": name,
        "input": real_input,
        "expected_job_scope": expected,
        "actual_job_scope": actual,
    })


class Phase98Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def setUp(self):
        server._fake_produce_log.clear()
        saved = self.client.put("/api/cinema", json=library())
        self.assertEqual(saved.status_code, 200, saved.text)
        self.before = self.client.get("/api/cinema").json()

    def cinema(self) -> dict:
        return self.client.get("/api/cinema").json()

    def job_scope(self, lib=None) -> list:
        lib = lib or self.cinema()
        groups = director_scope.job_groups(
            [item for item in (lib.get("shots") or []) if isinstance(item, dict)],
            grouping=str(lib.get("continuum_grouping") or "cuts"),
        )
        return [[str(shot.get("id") or "") for shot in group] for group in groups]


class ProviderCallTests(Phase98Base):
    def preview(self, chat):
        with patch.object(server.llm, "healthy", AsyncMock(return_value=True)), \
             patch.object(server.llm, "resolve_model", AsyncMock(return_value="mock-director")), \
             patch.object(server.llm, "chat", chat):
            return self.client.post("/api/director/plan/preview", json={
                "prompt": "Ada kapıyı açar.",
                "task": "to_h3",
                "shot_id": "k9",
                "module": "director",
                "language": "tr",
                "film_id": "film-a",
            })

    def test_valid_reply_uses_one_provider_call(self):
        reply = valid_plan_reply("Ada kapıyı açar.")
        chat = AsyncMock(return_value=reply)
        response = self.preview(chat)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body.get("ok"), body)
        self.assertEqual(chat.await_count, 1)
        first_messages = chat.await_args_list[0].args[1]
        self.assertEqual(first_messages[0]["role"], "system")
        self.assertIn("Ada kapıyı açar.", first_messages[1]["content"])
        self.assertEqual(self.cinema()["shots"], self.before["shots"])
        record(self.id(), "valid provider reply", self.job_scope(self.before), self.job_scope())

    def test_invalid_then_valid_uses_one_repair_with_real_messages(self):
        good = valid_plan_reply("Ada kapıyı açar.")
        chat = AsyncMock(side_effect=["not-json", good])
        response = self.preview(chat)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json().get("ok"), response.json())
        self.assertEqual(chat.await_count, 2)
        repair = chat.await_args_list[1].args[1]
        blob = json.dumps(repair, ensure_ascii=False)
        self.assertIn("not-json", blob)
        self.assertTrue(any(token in blob for token in ("invalid_json", "validation", "errors", "plan_invalid")))
        self.assertEqual(self.cinema()["film_id"], "film-a")

    def test_two_invalid_replies_stop_after_two_calls_and_do_not_write(self):
        chat = AsyncMock(side_effect=["not-json", "{\"schema\":\"nope\"}"])
        before = copy.deepcopy(self.cinema())
        response = self.preview(chat)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body.get("ok"))
        self.assertEqual(chat.await_count, 2)
        after = self.cinema()
        self.assertEqual(after["shots"], before["shots"])
        self.assertEqual(after.get("duration_plan"), before.get("duration_plan"))

    def test_gpu_busy_and_cancel_do_not_write(self):
        before = copy.deepcopy(self.cinema())
        chat = AsyncMock(side_effect=GpuBusy("GPU busy"))
        response = self.preview(chat)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.cinema()["shots"], before["shots"])
        reply = valid_plan_reply("Ada kapıyı açar.")
        chat = AsyncMock(return_value=reply)
        preview = self.preview(chat).json()
        cancelled = self.client.post("/api/director/plan/cancel", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"],
        })
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(self.cinema()["shots"], before["shots"])


class FreeCommandTests(Phase98Base):
    def preview_ops(self, request: str, **extra):
        payload = {"request": request, "film_id": extra.pop("film_id", "film-a")}
        payload.update(extra)
        with patch.object(server.llm, "healthy", AsyncMock(return_value=False)):
            return self.client.post("/api/director/ops/preview", json=payload)

    def test_limited_parser_declares_supported_commands(self):
        response = self.preview_ops("İkinci çekimi omuz üstüne al, yedinciyi değiştirme")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body.get("parser"), "limited")
        supported = " ".join(body.get("supported_commands") or []).lower()
        self.assertIn("camera", supported)
        self.assertIn("split", supported)
        self.assertNotIn("üçüncü", supported)
        self.assertNotIn("fifth", supported)

    def test_second_shot_over_shoulder_keeps_seventh(self):
        request = "İkinci çekimi omuz üstüne al, yedinciyi değiştirme"
        preview = self.preview_ops(request).json()
        self.assertTrue(preview.get("ok"), preview)
        ops = preview.get("ops") or []
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["shot_id"], "a1")
        self.assertEqual(ops[0]["op"], "set_camera")
        self.assertIn("shoulder", str(ops[0].get("camera") or "").lower())
        protected = preview.get("protected_shot_ids") or []
        self.assertIn("q7", protected)
        applied = self.client.post("/api/director/ops/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"],
        })
        self.assertEqual(applied.status_code, 200, applied.text)
        after = self.cinema()
        camera = after["shots"][1]["structured"]["camera"].lower()
        self.assertIn("shoulder", camera)
        self.assertEqual(after["shots"][6]["id"], "q7")
        self.assertEqual(after["shots"][6]["structured"].get("camera"), self.before["shots"][6]["structured"].get("camera"))
        self.assertEqual(after["shots"][0]["structured"]["dialogue"], "Kim var orada?")
        self.assertEqual(after["shots"][0].get("selected_job"), "job-keep")
        record(self.id(), request, self.job_scope(self.before), self.job_scope(after))

    def test_last_shot_camera_only_overhead(self):
        request = "Son çekimin yalnız kamerasını tepeden yap"
        preview = self.preview_ops(request).json()
        self.assertTrue(preview.get("ok"), preview)
        self.assertEqual(preview["ops"][0]["shot_id"], "q7")
        applied = self.client.post("/api/director/ops/apply", json={
            "token": preview["token"], "film_id": preview["film_id"], "revision": preview["revision"],
        })
        self.assertEqual(applied.status_code, 200, applied.text)
        last = self.cinema()["shots"][-1]
        self.assertTrue(any(word in last["structured"]["camera"].lower() for word in ("overhead", "high", "above")))
        self.assertEqual(last["structured"].get("dialogue") or "", "")
        self.assertEqual(last.get("selected_job"), "job-last")

    def test_split_shot_four_keeps_total_duration(self):
        request = "Split shot 4 into two connected parts without changing total duration"
        preview = self.preview_ops(request).json()
        self.assertTrue(preview.get("ok"), preview)
        self.assertEqual(preview["ops"][0]["shot_id"], "z2")
        self.assertEqual(preview["ops"][0]["parts"], [4, 4])
        applied = self.client.post("/api/director/ops/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"],
        })
        self.assertEqual(applied.status_code, 200, applied.text)
        shots = self.cinema()["shots"]
        parts = [item for item in shots if str(item.get("id") or "").startswith("z2")]
        self.assertEqual(sum(int(item.get("durationSec") or 0) for item in parts), 8)
        self.assertEqual(parts[1]["mode"], "continue")
        self.assertEqual(len(shots), 8)

    def test_invalid_ambiguous_and_partial_requests_are_not_applied(self):
        missing = self.preview_ops("Shot 99 kamerasını tepeden yap").json()
        self.assertFalse(missing.get("ok"))
        self.assertTrue(missing.get("errors"))
        vague = self.preview_ops("Kamerayı omuz üstüne al").json()
        self.assertFalse(vague.get("ok"))
        self.assertTrue(vague.get("question") or "ambiguous" in " ".join(vague.get("errors") or []))
        partial = self.preview_ops("İkinci çekimi omuz üstüne al ve filmi sil").json()
        self.assertFalse(partial.get("ok"))
        before = copy.deepcopy(self.cinema()["shots"])
        if partial.get("token"):
            denied = self.client.post("/api/director/ops/apply", json={
                "token": partial["token"], "film_id": "film-a", "revision": partial.get("revision") or "",
            })
            self.assertEqual(denied.status_code, 409)
        self.assertEqual(self.cinema()["shots"], before)

    def test_selected_and_section_scope_and_written_ordinals(self):
        selected = self.preview_ops(
            "Seçili çekimin kamerasını alçak açı yap",
            selected_shot_id="m3",
        ).json()
        self.assertTrue(selected.get("ok"), selected)
        self.assertEqual(selected["ops"][0]["shot_id"], "m3")
        section = self.preview_ops("Bölüm 2 çekimlerini değiştirme, ikinci çekimi omuz üstüne al").json()
        self.assertTrue(section.get("ok"), section)
        self.assertEqual(section["ops"][0]["shot_id"], "a1")
        for shot_id in ("z2", "b8", "c4", "q7"):
            self.assertIn(shot_id, section.get("protected_shot_ids") or [])

    def test_model_proposed_ids_are_checked_by_the_server(self):
        chat = AsyncMock(return_value=json.dumps({
            "schema": "h3-director-ops-v1",
            "ops": [{"op": "set_camera", "shot_id": "not-this-film", "ordinal": 2, "camera": "overhead"}],
        }))
        with patch.object(server.llm, "healthy", AsyncMock(return_value=True)), \
             patch.object(server.llm, "resolve_model", AsyncMock(return_value="mock-director")), \
             patch.object(server.llm, "chat", chat):
            response = self.client.post("/api/director/ops/preview", json={
                "request": "Make the second shot overhead",
                "film_id": "film-a",
            })
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body.get("ok"))
        self.assertTrue(any("unknown" in str(item) or "mismatch" in str(item) for item in (body.get("errors") or [])))
        self.assertEqual(chat.await_count, 1)

    def test_wrong_film_stale_revision_repeat_approval_and_one_undo(self):
        preview = self.preview_ops("Son çekimin yalnız kamerasını tepeden yap").json()
        self.assertTrue(preview.get("ok"), preview)
        other = self.client.post("/api/director/ops/apply", json={
            "token": preview["token"], "film_id": "film-b", "revision": preview["revision"],
        })
        self.assertEqual(other.status_code, 409)
        changed = library()
        changed["shots"][0]["structured"]["action"] = "Ada kapıyı kapatır."
        changed["shots"][0]["text"] = "Ada kapıyı kapatır."
        self.assertEqual(self.client.put("/api/cinema", json=changed).status_code, 200)
        stale = self.client.post("/api/director/ops/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"],
        })
        self.assertEqual(stale.status_code, 409)
        self.client.put("/api/cinema", json=library())
        preview = self.preview_ops("Son çekimin yalnız kamerasını tepeden yap").json()
        first = self.client.post("/api/director/ops/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"],
        })
        self.assertEqual(first.status_code, 200, first.text)
        second = self.client.post("/api/director/ops/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"],
        })
        self.assertEqual(second.status_code, 409)
        undone = self.client.post("/api/director/plan/undo", json={})
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertEqual(
            self.cinema()["shots"][-1]["structured"].get("camera"),
            self.before["shots"][-1]["structured"].get("camera"),
        )
        again = self.client.post("/api/director/plan/undo", json={})
        self.assertEqual(again.status_code, 400)


class StoryPlanTests(Phase98Base):
    def plan(self, **payload):
        body = {
            "film_id": "film-a",
            "hardware_known": True,
            "hardware_allows_long": False,
        }
        body.update(payload)
        return self.client.post("/api/cinema/duration-plan", json=body)

    def test_ui_reads_project_defaults_and_user_duration(self):
        self.assertNotIn("film_seconds: 30", UI)
        self.assertNotIn("clip_seconds: 5", UI)
        self.assertNotIn('quality: "1088"', UI)
        self.assertNotIn('grouping: "cuts"', UI)
        self.assertIn("director-duration-seconds", UI)
        self.assertIn("quality", UI)
        self.assertIn("continuum_grouping", UI)

    def test_defaults_come_from_the_open_project(self):
        response = self.plan(film_seconds=12, source="template")
        self.assertEqual(response.status_code, 200, response.text)
        plan = response.json()
        self.assertEqual(plan["quality"], "768")
        self.assertEqual(plan["grouping"], "chapter")
        self.assertEqual(plan["requested_clip_seconds"], 6)
        self.assertEqual(plan["source"], "template")
        self.assertFalse(plan.get("story_analyzed"))

    def test_thirty_seconds_three_stories_differ(self):
        locations = self.plan(film_seconds=30, clip_seconds=5, grouping="cuts", source="beats", beats=[
            {"seconds": 5, "location": f"yer-{index}", "event": f"olay-{index}", "time": "gündüz", "continue_move": False}
            for index in range(1, 7)
        ]).json()
        continuous = self.plan(film_seconds=30, clip_seconds=5, grouping="cuts", source="beats", beats=[
            {"seconds": 5, "location": "koridor", "event": "aynı yürüyüş", "time": "gece", "continue_move": index > 1}
            for index in range(1, 7)
        ]).json()
        mixed = self.plan(film_seconds=30, clip_seconds=5, grouping="cuts", source="beats", beats=[
            {"seconds": 5, "location": "koridor", "event": "kapı", "time": "gece", "continue_move": False},
            {"seconds": 5, "location": "koridor", "event": "dönüş", "time": "gece", "continue_move": False},
            {"seconds": 5, "location": "merdiven", "event": "çıkış", "time": "gece", "continue_move": False},
            {"seconds": 5, "location": "merdiven", "event": "çıkış sürer", "time": "gece", "continue_move": True},
            {"seconds": 5, "location": "sokak", "event": "yağmur", "time": "gece", "continue_move": False},
            {"seconds": 5, "location": "sokak", "event": "kapanış", "time": "sabah", "continue_move": False},
        ]).json()
        for plan in (locations, continuous, mixed):
            self.assertTrue(plan.get("ok"), plan)
            self.assertEqual(plan["total_seconds"], 30)
            self.assertEqual(len(plan["sections"]), 6)
            self.assertTrue(plan.get("story_analyzed"))
        self.assertEqual([item["mode"] for item in locations["sections"]], ["t2v"] * 6)
        self.assertEqual(continuous["sections"][0]["mode"], "t2v")
        self.assertTrue(all(item["mode"] == "continue" for item in continuous["sections"][1:]))
        self.assertNotEqual(locations["jobs"], continuous["jobs"])
        self.assertNotEqual(mixed["jobs"], locations["jobs"])
        self.assertNotEqual(mixed["jobs"], continuous["jobs"])
        self.assertEqual(mixed["sections"][3]["mode"], "continue")
        self.assertEqual(mixed["sections"][4]["mode"], "t2v")
        def planned_jobs(plan):
            planned = {item["id"] for item in plan["sections"]}
            return [job for job in plan["jobs"] if planned.intersection(job)]

        loc_ids = [item["id"] for item in locations["sections"]]
        cont_ids = [item["id"] for item in continuous["sections"]]
        mix_ids = [item["id"] for item in mixed["sections"]]
        self.assertEqual([item["plan_label"] for item in locations["sections"]], ["p1", "p2", "p3", "p4", "p5", "p6"])
        self.assertTrue(set(loc_ids).isdisjoint({"k9", "a1", "m3", "z2", "b8", "c4", "q7", "p1"}))
        self.assertEqual(planned_jobs(locations), [[shot_id] for shot_id in loc_ids])
        self.assertEqual(planned_jobs(continuous), [cont_ids])
        self.assertEqual(planned_jobs(mixed), [[mix_ids[0]], [mix_ids[1]], [mix_ids[2], mix_ids[3]], [mix_ids[4]], [mix_ids[5]]])
        record("thirty-locations", "six independent locations", [["p1"], ["p2"], ["p3"], ["p4"], ["p5"], ["p6"]], planned_jobs(locations))
        record("thirty-continuous", "one uninterrupted move", [["p1", "p2", "p3", "p4", "p5", "p6"]], planned_jobs(continuous))
        record("thirty-mixed", "mixed cuts and continues", [["p1"], ["p2"], ["p3", "p4"], ["p5"], ["p6"]], planned_jobs(mixed))

    def test_capacity_and_remainder_for_several_durations(self):
        twelve = self.plan(film_seconds=12, clip_seconds=5, source="template").json()
        self.assertEqual(twelve["total_seconds"], 12)
        self.assertEqual(twelve.get("remainder_seconds"), 0)
        seventeen = self.plan(film_seconds=17, clip_seconds=5, source="template").json()
        self.assertEqual(seventeen["film_seconds"], 17)
        self.assertEqual(seventeen["total_seconds"] + int(seventeen.get("remainder_seconds") or 0), 17)
        self.assertTrue(
            int(seventeen.get("remainder_seconds") or 0) > 0
            or any(int(item.get("seconds") or 0) != 5 for item in seventeen.get("sections") or [])
        )
        self.assertTrue(seventeen.get("ok") or seventeen.get("warnings"))
        forty_five = self.plan(film_seconds=45, clip_seconds=5, source="template").json()
        self.assertEqual(forty_five["total_seconds"], 45)
        sixty = self.plan(film_seconds=60, clip_seconds=5, source="template", quality="1088").json()
        self.assertEqual(sixty["clip_seconds"], 5)
        self.assertEqual(sixty["total_seconds"], 60)
        blocked = self.plan(film_seconds=20, clip_seconds=7, source="template").json()
        self.assertFalse(blocked.get("ok"))
        self.assertEqual(blocked.get("requested_clip_seconds"), 7)
        self.assertNotEqual(blocked.get("clip_seconds"), 5)
        modes = self.plan(
            film_seconds=30, clip_seconds=5, source="beats",
            beats=[{"seconds": 5, "location": "koridor", "event": "yürüyüş", "continue_move": True} for _ in range(6)],
            grouping="cuts",
            user_modes=["t2v", "t2v", "continue", "continue", "t2v", "continue"],
        ).json()
        self.assertEqual([item["mode"] for item in modes["sections"]], ["t2v", "t2v", "continue", "continue", "t2v", "continue"])
        self.assertEqual(modes["linked_groups"], [item["id"] for item in modes["sections"] if item["mode"] == "continue"])

    def test_story_text_without_a_model_is_not_treated_as_analyzed(self):
        with patch.object(server.llm, "healthy", AsyncMock(return_value=False)):
            response = self.plan(
                film_seconds=30,
                clip_seconds=5,
                source="scene",
                story="Ada altı ayrı mekânda yürür.",
            )
        self.assertEqual(response.status_code, 200, response.text)
        plan = response.json()
        self.assertFalse(plan.get("story_analyzed"))
        self.assertIn(plan.get("source"), ("manual", "needs_manual", "template_offered"))
        self.assertTrue(plan.get("manual_planning") or plan.get("template_offered"))
        reasons = " ".join(str(item.get("reason") or "") for item in plan.get("sections") or [])
        self.assertNotIn("same move starts", reasons)


class ApprovedEditTests(Phase98Base):
    def preview_plan(self, **payload):
        body = {
            "film_id": "film-a",
            "film_seconds": 12,
            "clip_seconds": 6,
            "source": "beats",
            "scope": "append",
            "hardware_known": True,
            "hardware_allows_long": True,
            "beats": [
                {"seconds": 6, "location": "teras", "event": "bekleyiş", "time": "akşam", "continue_move": False},
                {"seconds": 6, "location": "teras", "event": "bekleyiş sürer", "time": "akşam", "continue_move": True},
            ],
        }
        body.update(payload)
        response = self.client.post("/api/cinema/duration-plan", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_apply_uses_the_approved_preview_and_preserves_unapproved_work(self):
        before = self.cinema()
        before_scope = self.job_scope(before)
        preview = self.preview_plan()
        self.assertTrue(preview.get("ok"), preview)
        self.assertTrue(preview.get("token"))
        self.assertEqual(preview.get("scope"), "append")
        self.assertIn(preview.get("scope_label") or preview.get("scope"), ("append", preview.get("scope_label")))
        self.assertEqual(self.cinema()["shots"], before["shots"])
        applied = self.client.post("/api/cinema/duration-plan/apply", json={
            "token": preview["token"],
            "film_id": "film-a",
            "revision": preview["revision"],
            "scope": "append",
            "confirm_scope_change": True,
        })
        self.assertEqual(applied.status_code, 200, applied.text)
        self.assertFalse(applied.json().get("produced"))
        after = self.cinema()
        self.assertEqual(len(after["shots"]), len(before["shots"]) + 2)
        for old, new in zip(before["shots"], after["shots"]):
            self.assertEqual(old["id"], new["id"])
            self.assertEqual(old.get("selected_job"), new.get("selected_job"))
            self.assertEqual((old.get("structured") or {}).get("dialogue"), (new.get("structured") or {}).get("dialogue"))
            self.assertEqual(old.get("bindings"), new.get("bindings"))
            self.assertEqual(old.get("chapter"), new.get("chapter"))
        planned = after["shots"][-2:]
        self.assertEqual([item["id"] for item in planned], [item["id"] for item in preview["sections"]])
        self.assertEqual([item.get("durationSec") for item in planned], [item["seconds"] for item in preview["sections"]])
        self.assertEqual(after["duration_plan"]["token"], preview["token"])
        self.assertEqual(after["duration_plan"]["sections"], preview["sections"])
        self.assertEqual(server._fake_produce_log, [])
        log = self.client.get("/api/test/produce-log").json()
        self.assertEqual(log.get("requests"), [])
        produced = self.client.post("/api/cinema/takes/produce", json={
            "film_id": "film-a",
            "shot_id": planned[0]["id"],
            "request_id": "phase98-once",
            "count": 1,
        })
        self.assertEqual(produced.status_code, 200, produced.text)
        queued = self.client.get("/api/test/produce-log").json()["requests"]
        self.assertEqual(len(queued), 1)
        again = self.client.post("/api/cinema/takes/produce", json={
            "film_id": "film-a",
            "shot_id": planned[0]["id"],
            "request_id": "phase98-once",
            "count": 1,
        })
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(len(self.client.get("/api/test/produce-log").json()["requests"]), 1)
        record(self.id(), "append 12s terrace plan", before_scope, self.job_scope(after))

    def test_replace_selected_scope_is_visible_and_keeps_other_shots(self):
        preview = self.preview_plan(scope="replace_selected", selected_shot_ids=["b8", "c4"])
        self.assertEqual(preview.get("scope"), "replace_selected")
        self.assertTrue(preview.get("scope_label"))
        applied = self.client.post("/api/cinema/duration-plan/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"], "scope": "replace_selected",
            "confirm_scope_change": True,
        })
        self.assertEqual(applied.status_code, 200, applied.text)
        after = self.cinema()
        ids = [item["id"] for item in after["shots"]]
        self.assertIn("k9", ids)
        self.assertIn("q7", ids)
        self.assertNotIn("b8", ids)
        self.assertNotIn("c4", ids)
        kept = next(item for item in after["shots"] if item["id"] == "q7")
        self.assertEqual(kept.get("selected_job"), "job-last")

    def test_save_open_keeps_timeline_and_production_preview_aligned(self):
        preview = self.preview_plan()
        applied = self.client.post("/api/cinema/duration-plan/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"], "scope": "append",
            "confirm_scope_change": True,
        })
        self.assertEqual(applied.status_code, 200, applied.text)
        saved = self.cinema()
        cinema.save(saved)
        opened = cinema.load()
        timeline = [(item["id"], int(item.get("durationSec") or 0), item.get("mode")) for item in opened["shots"]]
        production = director_scope.job_groups(opened["shots"], grouping=opened.get("continuum_grouping") or "cuts")
        production_ids = [[shot["id"] for shot in group] for group in production]
        self.assertEqual(production_ids, opened["duration_plan"]["jobs"])
        planned_ids = [item["id"] for item in opened["duration_plan"]["sections"]]
        planned_seconds = [item["seconds"] for item in opened["duration_plan"]["sections"]]
        by_id = {item["id"]: item for item in opened["shots"]}
        self.assertEqual([by_id[shot_id]["durationSec"] for shot_id in planned_ids], planned_seconds)
        self.assertEqual(timeline[-2:], list(zip(planned_ids, planned_seconds, [item["mode"] for item in opened["duration_plan"]["sections"]])))

    def test_changed_film_double_apply_and_scope_mismatch_are_rejected(self):
        preview = self.preview_plan()
        changed = library()
        changed["shots"][2]["structured"]["camera"] = "changed camera"
        changed["shots"][2]["text"] = "Ada durur."
        self.client.put("/api/cinema", json=changed)
        stale = self.client.post("/api/cinema/duration-plan/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"], "scope": "append",
        })
        self.assertEqual(stale.status_code, 409)
        self.client.put("/api/cinema", json=library())
        preview = self.preview_plan()
        mismatch = self.client.post("/api/cinema/duration-plan/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"], "scope": "replace_selected",
        })
        self.assertEqual(mismatch.status_code, 409)
        first = self.client.post("/api/cinema/duration-plan/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"], "scope": "append",
            "confirm_scope_change": True,
        })
        self.assertEqual(first.status_code, 200, first.text)
        second = self.client.post("/api/cinema/duration-plan/apply", json={
            "token": preview["token"], "film_id": "film-a", "revision": preview["revision"], "scope": "append",
            "confirm_scope_change": True,
        })
        self.assertEqual(second.status_code, 409)
        self.assertEqual(len(self.cinema()["shots"]), 9)
        undone = self.client.post("/api/director/plan/undo", json={})
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertEqual(len(self.cinema()["shots"]), 7)


def tearDownModule():
    out = ROOT / "phase9-8-report.json"
    out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
