"""Handmade build planner: templates, structural audit, Continuum/Director transfer, no render."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lib import build_planner as bp
from lib import cinema
from lib.build_planner_api import create_router


class FakeLlm:
    def __init__(self, response=None):
        self.response = response or {}
        self.calls = 0

    async def resolve_model(self, _):
        return "test-model"

    async def chat(self, *args, **kwargs):
        self.calls += 1
        return json.dumps(self.response)


def _strip_glass_critical(plan: dict, drop_ids: set[str]) -> dict:
    plan = json.loads(json.dumps(plan))
    plan["stages"] = [
        s for s in plan["stages"]
        if not set(s.get("template_stage_ids") or []) & drop_ids
        and not any(
            any(kw in (s.get("title") or "").casefold() for kw in crit["keywords"])
            for crit in bp.TEMPLATES["glass_pitcher"]["critical_stages"]
            if crit["id"] in drop_ids
        )
    ]
    return plan


class BuildPlannerUnitTests(unittest.TestCase):
    def test_glass_seed_covers_body_transfer_mouth_handle_anneal(self):
        tmpl = bp.TEMPLATES["glass_pitcher"]
        plan = bp.seed_from_template(tmpl, clip=5, idea="Ham camdan sürahi, iki dakika")
        plan = bp.ensure_prompts(plan)
        audit = bp.structural_audit(plan)
        self.assertTrue(audit["ok"], audit["issues"])
        covered = set(audit["covered_template_stages"])
        for need in ("body", "transfer", "mouth", "handle", "anneal"):
            self.assertIn(need, covered)

    def test_glass_missing_critical_flagged(self):
        plan = bp.seed_from_template(bp.TEMPLATES["glass_pitcher"], clip=5, idea="cam sürahi")
        broken = _strip_glass_critical(plan, {"body", "transfer", "mouth", "handle", "anneal"})
        audit = bp.structural_audit(broken)
        codes = {i["code"] for i in audit["issues"]}
        self.assertIn("missing_critical", codes)
        self.assertFalse(audit["ok"])

    def test_wood_regrowth_flagged(self):
        plan = bp.seed_from_template(bp.TEMPLATES["wood_city"], clip=5, idea="ahşap şehir oyması")
        plan["stages"][3]["action"] = "Let the carved street cavity regrow solid wood again."
        audit = bp.structural_audit(plan)
        self.assertTrue(any(i["code"] == "regrowth" for i in audit["issues"]))

    def test_duplicate_non_progress_flagged(self):
        plan = bp.seed_from_template(bp.TEMPLATES["wood_city"], clip=5, idea="wood city")
        dup = json.loads(json.dumps(plan["stages"][2]))
        dup["id"] = "dup999"
        plan["stages"].insert(3, dup)
        audit = bp.structural_audit(plan)
        self.assertTrue(any(i["code"] == "duplicate_state" for i in audit["issues"]))

    def test_continuum_transfer_order_and_static_context(self):
        plan = bp.seed_from_template(bp.TEMPLATES["glass_pitcher"], clip=5, idea="glass pitcher")
        plan = bp.ensure_prompts(plan)
        xfer = bp.continuum_transfer(plan)
        self.assertEqual(len(xfer["continuum_segment_prompts"]), len(plan["stages"]))
        self.assertEqual(xfer["continuum_segment_prompts"][0], plan["stages"][0]["prompt"])
        ctx = xfer["continuum_context"].casefold()
        self.assertIn("static", ctx)
        # Shared context must not leak finished-product geometry / future actions
        self.assertNotIn("annealed pitcher", ctx)
        self.assertNotIn("pour test", ctx)

    def test_director_transfer_keeps_planned_vs_actual(self):
        plan = bp.seed_from_template(bp.TEMPLATES["glass_pitcher"], clip=5, idea="glass")
        plan["stages"][0]["actual_end_state"] = ""
        plan = bp.ensure_prompts(plan)
        pkg = bp.director_transfer(plan)
        self.assertEqual(pkg["setup"]["purpose"], "handmade")
        self.assertEqual(len(pkg["sections"]), len(plan["stages"]))
        first = pkg["sections"][0]
        self.assertEqual(first["planned_start_state"], plan["stages"][0]["planned_start_state"])
        self.assertEqual(first["actual_end_state"], "")
        self.assertIn("build_plan", pkg)

    def test_continuum_parts_keep_all_stages_over_16(self):
        plan = bp.seed_from_template(bp.TEMPLATES["glass_pitcher"], clip=5, idea="glass")
        # Inflate past Continuum's 16-section hard limit without dropping ids.
        while len(plan["stages"]) < 20:
            prev = plan["stages"][-1]
            plan["stages"].append(bp.empty_stage(
                title=f"Extra {len(plan['stages']) + 1}",
                start_state=prev["end_state"],
                action="One more visible forming step",
                end_state=f"Advanced state {len(plan['stages']) + 1}",
                depends_on=prev["id"],
                duration_sec=5,
            ))
        plan = bp.ensure_prompts(plan)
        all_ids = [s["id"] for s in plan["stages"]]
        xfer = bp.continuum_transfer(plan)
        self.assertFalse(xfer["dropped_stages"])
        self.assertEqual(xfer["total_stages"], 20)
        self.assertEqual(xfer["part_count"], 2)
        self.assertEqual(len(xfer["continuum_segment_prompts"]), 16)
        self.assertEqual(len(xfer["parts"][1]["continuum_segment_prompts"]), 4)
        recovered = []
        for part in xfer["parts"]:
            recovered.extend(part["stage_ids"])
        self.assertEqual(recovered, all_ids)
        pkg = bp.director_transfer(plan)
        self.assertEqual(len(pkg["sections"]), 20)
        self.assertEqual(pkg["part_count"], 2)
        self.assertFalse(pkg["dropped_stages"])
        # Part 2 must start as a new take, not silently continue past Continuum max.
        part2 = [s for s in pkg["sections"] if s.get("build_part_index") == 2]
        self.assertEqual(part2[0]["mode"], "t2v")
        self.assertTrue(all(s["mode"] == "continue" for s in part2[1:]))

    def test_continue_gate_requires_complete_and_accepted(self):
        shots = [
            {
                "id": "s1",
                "text": "stage one",
                "mode": "t2v",
                "build_stage_id": "a",
                "actual_end_state": "",
                "actual_end_accepted": False,
            },
            {
                "id": "s2",
                "text": "stage two",
                "mode": "continue",
                "build_stage_id": "b",
            },
            {
                "id": "plain",
                "text": "unrelated continue",
                "mode": "continue",
            },
        ]
        # Non-linked shot is never gated by build planner.
        plain = bp.evaluate_continue_gate(shots=shots, shot_index=2, jobs=[])
        self.assertTrue(plain["skipped"])
        self.assertTrue(plain["ok"])
        # Linked continue blocked: incomplete + missing/unaccepted end.
        blocked = bp.evaluate_continue_gate(shots=shots, shot_index=1, jobs=[])
        self.assertFalse(blocked["ok"])
        codes = {r["code"] for r in blocked["reasons"]}
        self.assertIn("buildPlan.prevNotComplete", codes)
        self.assertIn("buildPlan.prevEndMissing", codes)
        self.assertIn("buildPlan.prevEndNotAccepted", codes)
        detail = bp.gate_http_detail(blocked, lang="tr")
        self.assertEqual(detail["code"], "buildPlan.continueBlocked")
        self.assertIn("teknik", detail["message"].casefold())
        # After done job + accepted actual end, gate opens.
        shots[0]["actual_end_state"] = "Molten gather on pipe, no vessel yet"
        shots[0]["actual_end_accepted"] = True
        jobs = [{"id": "j1", "shot_id": "s1", "status": "done"}]
        opened = bp.evaluate_continue_gate(shots=shots, shot_index=1, jobs=jobs)
        self.assertTrue(opened["ok"])
        self.assertFalse(opened["skipped"])

    def test_accept_stage_actual_end_syncs_flag(self):
        plan = bp.seed_from_template(bp.TEMPLATES["wood_city"], clip=5, idea="wood")
        sid = plan["stages"][0]["id"]
        updated, stage = bp.accept_stage_actual_end(
            plan, stage_id=sid, actual_end_state="Cavity carved clean", accepted=True,
        )
        self.assertTrue(stage["actual_end_accepted"])
        self.assertEqual(updated["stages"][0]["actual_end_state"], "Cavity carved clean")
        shots = bp.apply_acceptance_to_shots(
            [{"id": "x", "build_stage_id": sid, "text": "a"}],
            stage_id=sid,
            actual_end_state="Cavity carved clean",
            accepted=True,
        )
        self.assertTrue(shots[0]["actual_end_accepted"])

    def test_cinema_clean_shot_preserves_build_fields(self):
        cleaned = cinema._clean_shot({
            "text": "Form the gather",
            "mode": "continue",
            "build_stage_id": "stage-9",
            "planned_start_state": "hot glass on pipe",
            "planned_end_state": "balloon formed",
            "actual_end_state": "balloon slightly oval",
            "actual_end_accepted": True,
            "build_part_index": 1,
            "build_part_count": 2,
        }, 1)
        self.assertEqual(cleaned["build_stage_id"], "stage-9")
        self.assertEqual(cleaned["actual_end_state"], "balloon slightly oval")
        self.assertTrue(cleaned["actual_end_accepted"])
        self.assertEqual(cleaned["build_part_index"], 1)
        self.assertEqual(cleaned["build_part_count"], 2)

    def test_match_templates(self):
        self.assertEqual(bp.match_template("Ham camdan sürahi")["id"], "glass_pitcher")
        self.assertEqual(bp.match_template("ahşap şehir oyma")["id"], "wood_city")
        self.assertIsNone(bp.match_template("space opera dogfight"))


class BuildPlannerApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.cinema_file = root / "cinema.json"
        self.save_file = root / "build_plans.json"
        self.cinema_file.write_text(json.dumps({
            "film_id": "filmtest",
            "title": "T",
            "shots": [],
            "setup": {"purpose": "handmade"},
        }), encoding="utf-8")
        self.llm = FakeLlm()
        self.jobs = []
        app = FastAPI()
        app.include_router(create_router(self.llm, jobs=lambda: self.jobs))
        self.client = TestClient(app)

    def test_non_handmade_rejected(self):
        r = self.client.post("/api/build-plan", json={
            "idea": "Ham camdan sürahi",
            "purpose": "short_film",
            "skip_llm": True,
        })
        self.assertEqual(r.status_code, 400)

    def test_prepare_never_queues_render(self):
        with patch.object(bp, "SCOPE_NOTE", bp.SCOPE_NOTE):
            r = self.client.post("/api/build-plan", json={
                "idea": "Ham camdan sürahi, iki dakika",
                "purpose": "handmade",
                "skip_llm": True,
                "total_seconds": 120,
            })
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertFalse(body["queued_render"])
        self.assertFalse(body["used_llm"])
        self.assertEqual(self.llm.calls, 0)
        self.assertEqual(self.jobs, [])
        plan = body["plan"]
        self.assertEqual(plan["template_id"], "glass_pitcher")
        audit = plan["audit"]
        covered = set(audit.get("covered_template_stages") or [])
        for need in ("body", "transfer", "mouth", "handle", "anneal"):
            self.assertIn(need, covered)

    def test_bad_llm_falls_back_and_preserves_editable_plan(self):
        self.llm.response = "NOT JSON {{{"
        r = self.client.post("/api/build-plan", json={
            "idea": "ahşap şehir maketi",
            "purpose": "handmade",
            "skip_llm": False,
        })
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertFalse(body["queued_render"])
        self.assertFalse(body["used_llm"])
        self.assertTrue(body["plan"]["stages"])
        self.assertTrue(any("LLM" in u or "template" in u.lower() for u in body["plan"]["uncertainties"]))

    def test_audit_preserves_plan_on_warn(self):
        seed = bp.seed_from_template(bp.TEMPLATES["wood_city"], clip=5, idea="wood")
        seed["stages"][1]["action"] = seed["stages"][0]["action"]
        seed["stages"][1]["end_state"] = seed["stages"][0]["end_state"]
        before_ids = [s["id"] for s in seed["stages"]]
        r = self.client.post("/api/build-plan/audit", json={"plan": seed, "skip_llm": True})
        self.assertEqual(r.status_code, 200)
        after = r.json()["plan"]
        self.assertEqual([s["id"] for s in after["stages"]], before_ids)
        self.assertFalse(r.json()["queued_render"])

    def test_save_and_reload(self):
        with patch("lib.build_planner_api.SAVE_FILE", self.save_file), \
             patch.object(cinema, "CINEMA_FILE", self.cinema_file), \
             patch.object(cinema, "FILMS_DIR", Path(self._tmp.name) / "films"):
            (Path(self._tmp.name) / "films").mkdir(exist_ok=True)
            plan = bp.seed_from_template(bp.TEMPLATES["glass_pitcher"], clip=5, idea="cam")
            r = self.client.put("/api/build-plan/saved", json={
                "key": "filmtest:handmade",
                "plan": plan,
                "workspace": "director",
            })
            self.assertEqual(r.status_code, 200)
            self.assertFalse(r.json()["queued_render"])
            g = self.client.get("/api/build-plan/saved/filmtest:handmade")
            self.assertEqual(g.status_code, 200)
            self.assertEqual(g.json()["plan"]["template_id"], "glass_pitcher")
            film = json.loads(self.cinema_file.read_text(encoding="utf-8"))
            self.assertEqual(film.get("build_plan", {}).get("template_id"), "glass_pitcher")

    def test_scene_transfer_ordered_prompts(self):
        plan = bp.ensure_prompts(
            bp.seed_from_template(bp.TEMPLATES["glass_pitcher"], clip=5, idea="cam sürahi")
        )
        r = self.client.post("/api/build-plan/transfer/scene", json={"plan": plan})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["queued_render"])
        prompts = r.json()["transfer"]["continuum_segment_prompts"]
        self.assertEqual(prompts, [s["prompt"] for s in plan["stages"]])

    def test_scene_transfer_parts_over_16(self):
        plan = bp.ensure_prompts(
            bp.seed_from_template(bp.TEMPLATES["glass_pitcher"], clip=5, idea="cam sürahi")
        )
        while len(plan["stages"]) < 18:
            prev = plan["stages"][-1]
            plan["stages"].append(bp.empty_stage(
                title=f"Extra {len(plan['stages']) + 1}",
                start_state=prev["end_state"],
                action="Extra forming step",
                end_state=f"State {len(plan['stages']) + 1}",
                depends_on=prev["id"],
            ))
        plan = bp.ensure_prompts(plan)
        r = self.client.post("/api/build-plan/transfer/scene", json={"plan": plan, "part_index": 2})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertFalse(body["queued_render"])
        xfer = body["transfer"]
        self.assertEqual(xfer["part_count"], 2)
        self.assertEqual(xfer["active_part_index"], 2)
        self.assertFalse(xfer["dropped_stages"])
        self.assertEqual(len(xfer["continuum_segment_prompts"]), 2)
        self.assertEqual(
            sum(len(p["continuum_segment_prompts"]) for p in xfer["parts"]),
            len(plan["stages"]),
        )

    def test_director_transfer_no_render(self):
        with patch.object(cinema, "CINEMA_FILE", self.cinema_file), \
             patch.object(cinema, "FILMS_DIR", Path(self._tmp.name) / "films"):
            (Path(self._tmp.name) / "films").mkdir(exist_ok=True)
            plan = bp.ensure_prompts(
                bp.seed_from_template(bp.TEMPLATES["wood_city"], clip=5, idea="ahşap")
            )
            r = self.client.post("/api/build-plan/transfer/director", json={
                "plan": plan,
                "attach_to_film": True,
            })
            self.assertEqual(r.status_code, 200)
            self.assertFalse(r.json()["queued_render"])
            self.assertEqual(len(r.json()["package"]["sections"]), len(plan["stages"]))
            film = json.loads(self.cinema_file.read_text(encoding="utf-8"))
            self.assertEqual(film["build_plan"]["template_id"], "wood_city")

    def test_accept_end_and_continue_gate_api(self):
        with patch.object(cinema, "CINEMA_FILE", self.cinema_file), \
             patch.object(cinema, "FILMS_DIR", Path(self._tmp.name) / "films"):
            (Path(self._tmp.name) / "films").mkdir(exist_ok=True)
            plan = bp.ensure_prompts(
                bp.seed_from_template(bp.TEMPLATES["wood_city"], clip=5, idea="ahşap")
            )
            film = json.loads(self.cinema_file.read_text(encoding="utf-8"))
            film["build_plan"] = plan
            film["shots"] = [
                {
                    "id": "shot-a",
                    "text": "first",
                    "mode": "t2v",
                    "build_stage_id": plan["stages"][0]["id"],
                    "actual_end_state": "",
                    "actual_end_accepted": False,
                },
                {
                    "id": "shot-b",
                    "text": "second",
                    "mode": "continue",
                    "build_stage_id": plan["stages"][1]["id"],
                },
            ]
            self.cinema_file.write_text(json.dumps(film), encoding="utf-8")
            gate = self.client.post("/api/build-plan/continue-gate", json={"shot_id": "shot-b", "ui_lang": "tr"})
            self.assertEqual(gate.status_code, 200)
            self.assertTrue(gate.json()["blocked"])
            accept = self.client.post("/api/build-plan/accept-end", json={
                "stage_id": plan["stages"][0]["id"],
                "actual_end_state": "Blank face squared and marked",
                "accepted": True,
            })
            self.assertEqual(accept.status_code, 200)
            self.assertFalse(accept.json()["queued_render"])
            self.assertTrue(accept.json()["actual_end_accepted"])
            saved = json.loads(self.cinema_file.read_text(encoding="utf-8"))
            self.assertTrue(saved["shots"][0]["actual_end_accepted"])
            # Still blocked until a done job exists for the previous shot.
            self.jobs.append({"id": "job-a", "shot_id": "shot-a", "status": "done"})
            gate2 = self.client.post("/api/build-plan/continue-gate", json={"shot_id": "shot-b"})
            self.assertEqual(gate2.status_code, 200)
            self.assertFalse(gate2.json()["blocked"])


class BuildPlannerUiPresenceTests(unittest.TestCase):
    def test_index_has_separate_prepare_and_panels(self):
        html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("build-planner-panel-scene", html)
        self.assertIn("build-planner-panel-director", html)
        self.assertIn("data-bp-prepare", html)
        self.assertIn("build-planner.js", html)
        self.assertIn('id="btn-generate"', html)
        # Prepare is not the generate CTA
        self.assertNotIn('data-bp-prepare" id="btn-generate"', html)


if __name__ == "__main__":
    unittest.main()
