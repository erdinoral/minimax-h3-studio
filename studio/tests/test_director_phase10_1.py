"""Phase 10.1 seed scan and optional Euler + Beta 57.

Isolated fake Comfy jobs only. Graph checks use built node dictionaries,
not a live render.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="h3-phase10-1-"))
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
from lib import comfy
from lib import director_phase2
from lib import director_scope

UI_JS = (STUDIO / "static" / "film-workspace.js").read_text(encoding="utf-8")
INDEX = (STUDIO / "static" / "index.html").read_text(encoding="utf-8")


def _shot(shot_id: str, text: str, *, mode: str = "t2v", selected: str = "", duration: int = 5) -> dict:
    row = {
        "id": shot_id,
        "text": text,
        "mode": mode,
        "durationSec": duration,
        "chapter": "Bölüm 1",
        "structured": {
            "title": text[:24],
            "action": text,
            "camera": "eye-level medium shot",
            "location": "kitchen",
            "dialogue": "",
        },
    }
    if selected:
        row["selected_job"] = selected
    return row


def library(**overrides) -> dict:
    lib = {
        "film_id": "film-10-1",
        "title": "Phase 10.1",
        "quality": "480",
        "duration": 5,
        "seed": 42,
        "steps": 6,
        "continuum_grouping": "cuts",
        "audio": {"mode": "silent"},
        "shots": [
            _shot("s1", "Ada fills the cup.", selected="job-src"),
            _shot("s2", "Ada sets the cup down.", mode="continue", selected="job-src"),
            _shot("s3", "Ada eats at the table.", mode="continue", selected="job-later"),
        ],
    }
    lib.update(overrides)
    return lib


def source_job(**overrides) -> dict:
    job = {
        "id": "job-src",
        "status": "done",
        "film_id": "film-10-1",
        "shot_id": "s1",
        "continuum_scene_ids": ["s1", "s2"],
        "continuum_chunk_seconds": 5,
        "planned_duration": 10,
        "seed": 42,
        "steps": 6,
        "sampler": "lcm",
        "scheduler": "simple",
        "lora_id": "pika-flex-ref2va",
        "lora_name": "pika.safetensors",
        "lora_strength": 0.8,
        "lora_strengths": {"pika.safetensors": 0.8},
        "prompt": "LOCKED PROMPT kitchen cup",
        "h3_models": {"unet": "ref2va"},
        "acceleration_settings": {"spectrum": True},
        "quality": "480",
        "created_at": 1,
        "take_index": 1,
    }
    job.update(overrides)
    return job


class SeedMathTests(unittest.TestCase):
    def test_old_seed_variation_stays_plus_10007(self):
        self.assertEqual(director_phase2.take_seed(42, 1, "seed", True), 42)
        self.assertEqual(director_phase2.take_seed(42, 2, "seed", True), 42 + 10007)
        self.assertEqual(director_phase2.take_seed(42, 3, "seed", True), 42 + 20014)

    def test_scan_seeds_are_s_plus_1000_and_2000(self):
        seeds = director_phase2.scan_seeds(42, 3)
        self.assertEqual(seeds, [42, 1042, 2042])
        self.assertEqual(len(set(seeds)), 3)

    def test_scan_range_overflow_is_not_silently_changed(self):
        with self.assertRaises(ValueError):
            director_phase2.scan_seeds(2147483646, 3)

    def test_random_scan_seed_is_resolved_once(self):
        first = director_phase2.resolve_scan_base(-1, stored=None)
        self.assertGreaterEqual(first, 0)
        self.assertLessEqual(first + 2000, director_phase2.SEED_MAX)
        again = director_phase2.resolve_scan_base(-1, stored=first)
        self.assertEqual(again, first)


class PlanScanTests(unittest.TestCase):
    def setUp(self):
        self.lib = library()
        self.jobs = [source_job(), {
            "id": "job-later", "status": "done", "film_id": "film-10-1", "shot_id": "s3",
            "seed": 7, "created_at": 2,
        }]

    def test_default_same_angle_plan_is_unchanged(self):
        plan = director_scope.plan_new_take(self.lib, "s1", self.jobs, mode="same_angle", count=3)
        self.assertEqual(plan["mode"], "same_angle")
        self.assertTrue(plan["vary_seed"])
        self.assertEqual(plan["seed"], 42)
        self.assertNotIn("scan_seeds", plan)

    def test_seed_scan_locks_prompt_and_lists_three_jobs(self):
        before = json.dumps(self.lib, sort_keys=True)
        plan = director_scope.plan_new_take(self.lib, "s1", self.jobs, mode="seed_scan", count=3)
        self.assertEqual(json.dumps(self.lib, sort_keys=True), before)
        self.assertEqual(plan["mode"], "seed_scan")
        self.assertFalse(plan["vary_seed"])
        self.assertEqual(plan["scan_seeds"], [42, 1042, 2042])
        self.assertEqual(plan["scope"]["job_seconds"], 10)
        self.assertEqual(plan["edit_seconds"], 10)
        self.assertEqual(plan["job_count"], 3)
        self.assertIn("3", plan["summary"])
        self.assertIn("10", plan["summary"])
        self.assertFalse(plan["auto_select"])
        copies = {item["id"]: item for item in plan["copies"]}
        self.assertEqual(copies["s1"]["text"], "Ada fills the cup.")
        self.assertEqual(copies["s1"]["structured"]["camera"], "eye-level medium shot")
        self.assertEqual(plan["dependents"], ["s3"])

    def test_one_candidate_scan_keeps_base_seed(self):
        plan = director_scope.plan_new_take(self.lib, "s1", self.jobs, mode="seed_scan", count=1)
        self.assertEqual(plan["scan_seeds"], [42])
        self.assertEqual(plan["count"], 1)


class GraphBeta57Tests(unittest.TestCase):
    def test_default_graph_keeps_basic_scheduler(self):
        graph = comfy.build_t2v_prompt(text="hold", seed=42, steps=6, sampler="lcm", scheduler="simple")
        self.assertEqual(graph["9"]["class_type"], "BasicScheduler")
        self.assertEqual(graph["9"]["inputs"]["scheduler"], "simple")
        self.assertEqual(graph["17"]["inputs"]["sampler_name"], "lcm")
        self.assertEqual(graph["14"]["inputs"]["sigmas"], ["9", 0])

    def test_standard_beta_is_not_beta57(self):
        graph = comfy.build_t2v_prompt(text="hold", seed=42, steps=6, sampler="euler", scheduler="beta")
        self.assertEqual(graph["9"]["class_type"], "BasicScheduler")
        self.assertEqual(graph["9"]["inputs"]["scheduler"], "beta")
        self.assertNotEqual(graph["9"].get("inputs", {}).get("alpha"), 0.5)

    def test_beta57_uses_builtin_node_and_keeps_model_link(self):
        graph = comfy.build_t2v_prompt(text="hold", seed=42, steps=6, sampler="euler", scheduler="simple")
        model = list(graph["9"]["inputs"]["model"])
        patched = comfy.apply_beta57(graph, steps=6)
        node = patched["9"]
        self.assertEqual(node["class_type"], "BetaSamplingScheduler")
        self.assertEqual(node["inputs"]["alpha"], 0.5)
        self.assertEqual(node["inputs"]["beta"], 0.7)
        self.assertEqual(node["inputs"]["steps"], 6)
        self.assertEqual(node["inputs"]["model"], model)
        self.assertNotIn("denoise", node["inputs"])
        self.assertEqual(patched["17"]["inputs"]["sampler_name"], "euler")
        self.assertEqual(patched["14"]["inputs"]["sigmas"], ["9", 0])
        self.assertEqual(patched["15"]["inputs"]["noise_seed"], 42)

    def test_incompatible_sigmas_raise_instead_of_falling_back(self):
        graph = comfy.build_t2v_prompt(text="hold", seed=1, steps=8, sampler="euler", scheduler="simple")
        graph = comfy.apply_lora(graph, "custom_node_hyperflow_8step_v1.0_comfyui_pruned.safetensors", 1.0)
        self.assertNotEqual(graph["14"]["inputs"]["sigmas"], ["9", 0])
        with self.assertRaises(ValueError) as caught:
            comfy.apply_beta57(graph, steps=8)
        self.assertIn("sigmas", str(caught.exception).lower())
        self.assertEqual(graph["9"]["class_type"], "BasicScheduler")

    def _graph_without_seed(self, graph):
        copied = copy.deepcopy(graph)
        for node in copied.values():
            inputs = node.get("inputs") or {}
            if "noise_seed" in inputs:
                inputs["noise_seed"] = 0
        return copied

    def test_scan_graphs_differ_only_by_seed(self):
        seeds = director_phase2.scan_seeds(42, 3)
        self.assertEqual(seeds, [42, 1042, 2042])
        t2v = [
            comfy.build_t2v_prompt(
                text="LOCKED PROMPT kitchen cup", seed=seed, steps=6, sampler="lcm",
                scheduler="simple", lora_name="pika.safetensors", lora_strength=0.8,
            )
            for seed in seeds
        ]
        self.assertEqual([graph["15"]["inputs"]["noise_seed"] for graph in t2v], seeds)
        base = self._graph_without_seed(t2v[0])
        for graph in t2v[1:]:
            self.assertEqual(self._graph_without_seed(graph), base)
        ref = [
            comfy.build_ref2va_prompt(
                text="LOCKED PROMPT kitchen cup", ref_image_names=["cup.png"],
                seed=seed, steps=6, sampler="lcm", scheduler="simple",
                lora_name="pika.safetensors", lora_strength=0.8,
            )
            for seed in seeds
        ]
        self.assertEqual([graph["15"]["inputs"]["noise_seed"] for graph in ref], seeds)
        ref_base = self._graph_without_seed(ref[0])
        for graph in ref[1:]:
            self.assertEqual(self._graph_without_seed(graph), ref_base)

    def test_multishot_beta57_raises_instead_of_falling_back(self):
        with self.assertRaises(ValueError) as caught:
            comfy.build_multishot_prompt(script="hold", seed=1, steps=6, sampler="euler", scheduler="beta57")
        self.assertIn("sigmas", str(caught.exception).lower())


class IsolatedProduceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def setUp(self):
        server._fake_produce_log.clear()
        sample = ROOT / "gallery" / "job-src.mp4"
        sample.write_bytes(server._FAKE_MP4)
        later = ROOT / "gallery" / "job-later.mp4"
        later.write_bytes(server._FAKE_MP4)
        server._jobs[:] = [source_job(local_path=str(sample)), {
            "id": "job-later", "status": "done", "film_id": "film-10-1", "shot_id": "s3",
            "seed": 7, "created_at": 2, "local_path": str(later),
        }]
        saved = self.client.put("/api/cinema", json=library())
        self.assertEqual(saved.status_code, 200, saved.text)

    def produce(self, **body):
        payload = {
            "film_id": "film-10-1",
            "shot_id": "s1",
            "mode": "seed_scan",
            "count": 3,
            "request_id": body.pop("request_id", "scan-1"),
        }
        payload.update(body)
        return self.client.post("/api/cinema/takes/produce", json=payload)

    def test_three_scan_jobs_differ_only_by_seed_and_id(self):
        planned = self.client.post("/api/cinema/takes/plan", json={
            "film_id": "film-10-1", "shot_id": "s1", "mode": "seed_scan", "count": 3,
        })
        self.assertEqual(planned.status_code, 200, planned.text)
        plan = planned.json()
        self.assertEqual(plan["scan_seeds"], [42, 1042, 2042])
        self.assertEqual(plan["scope"]["job_seconds"], 10)
        produced = self.produce()
        self.assertEqual(produced.status_code, 200, produced.text)
        jobs = produced.json()["jobs"]
        self.assertEqual(len(jobs), 3)
        seeds = [job["seed"] for job in jobs]
        self.assertEqual(seeds, [42, 1042, 2042])
        self.assertEqual(len({job["id"] for job in jobs}), 3)
        for job in jobs:
            self.assertEqual(job.get("steps"), 6)
            self.assertEqual(job.get("sampler"), "lcm")
            self.assertEqual(job.get("scheduler"), "simple")
            self.assertEqual(job.get("lora_name"), "pika.safetensors")
            self.assertEqual(job.get("lora_strengths"), {"pika.safetensors": 0.8})
            self.assertEqual(job.get("prompt") or "LOCKED PROMPT kitchen cup", "LOCKED PROMPT kitchen cup")
        cinema = self.client.get("/api/cinema").json()
        self.assertEqual(cinema["shots"][0]["selected_job"], "job-src")
        self.assertEqual(sum(int(item.get("durationSec") or 0) for item in cinema["shots"][:2]), 10)

    def test_retry_does_not_duplicate_and_failure_keeps_prior_candidates(self):
        first = self.produce(request_id="scan-once")
        self.assertEqual(first.status_code, 200, first.text)
        ids = [job["id"] for job in first.json()["jobs"]]
        again = self.produce(request_id="scan-once")
        self.assertEqual([job["id"] for job in again.json()["jobs"]], ids)
        self.assertEqual(len(self.client.get("/api/test/produce-log").json()["requests"]), 3)
        self.client.post("/api/test/fail-next")
        failed = self.produce(request_id="scan-fail", count=1)
        self.assertGreaterEqual(failed.status_code, 400)
        kept = [job for job in server._jobs if job.get("id") in ids]
        self.assertEqual(len(kept), 3)
        self.assertEqual([job["seed"] for job in kept], [42, 1042, 2042])

    def test_select_one_candidate_is_reversible_and_marks_dependents(self):
        produced = self.produce(request_id="scan-select")
        jobs = produced.json()["jobs"]
        chosen = jobs[1]["id"]
        selected = self.client.post("/api/cinema/takes/select", json={
            "film_id": "film-10-1", "shot_id": "s1", "job_id": chosen,
        })
        self.assertEqual(selected.status_code, 200, selected.text)
        after = selected.json()
        self.assertEqual(after["shots"][0]["selected_job"], chosen)
        self.assertEqual(after["shots"][1]["selected_job"], chosen)
        self.assertTrue(after["shots"][2].get("continuity_stale"))
        restored = self.client.post("/api/cinema/takes/select", json={
            "film_id": "film-10-1", "shot_id": "s1", "job_id": "job-src",
        })
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertEqual(restored.json()["shots"][0]["selected_job"], "job-src")
        export = director_scope.export_sources(restored.json(), server._jobs)
        self.assertEqual([job["id"] for job in export], ["job-src", "job-later"])

    def test_old_film_without_scan_fields_still_opens(self):
        old = {
            "film_id": "old-film",
            "title": "Old",
            "duration": 5,
            "shots": [_shot("old-1", "A person waits.", selected="job-old")],
        }
        from lib import cinema as cinema_mod
        cinema_mod.save(old)
        loaded = self.client.get("/api/cinema").json()
        self.assertEqual(loaded["shots"][0]["id"], "old-1")
        self.assertIn("A person waits.", loaded["shots"][0]["text"])
        self.assertNotIn("seed_scan", loaded)
        plan = director_scope.plan_new_take(loaded, "old-1", [], mode="same_angle", count=1)
        self.assertEqual(plan["mode"], "same_angle")
        cinema_mod.save(library())

    def test_beta57_is_recorded_only_when_requested(self):
        produced = self.produce(request_id="scan-beta", count=1, expert_beta57=True)
        self.assertEqual(produced.status_code, 200, produced.text)
        job = produced.json()["jobs"][0]
        self.assertEqual(job.get("sampler"), "euler")
        self.assertEqual(job.get("scheduler"), "beta57")
        self.assertEqual(job.get("steps"), 6)
        self.assertEqual(job.get("lora_name"), "pika.safetensors")
        again = self.client.post("/api/cinema/takes/reproduce", json={
            "film_id": "film-10-1", "shot_id": "s1", "job_id": job["id"], "request_id": "repro-1",
        })
        self.assertEqual(again.status_code, 200, again.text)
        repro = again.json()["jobs"][0]
        self.assertEqual(repro.get("seed"), job.get("seed"))
        self.assertEqual(repro.get("scheduler"), "beta57")
        self.assertEqual(repro.get("sampler"), "euler")
        cinema = self.client.get("/api/cinema").json()
        self.assertNotEqual(cinema.get("scheduler"), "beta57")
        self.assertNotIn("er_sde", json.dumps(cinema))


class UiContractTests(unittest.TestCase):
    def test_new_take_menu_offers_seed_scan_without_removing_old_modes(self):
        self.assertIn('data-new-mode="same_angle"', UI_JS)
        self.assertIn('data-new-mode="camera"', UI_JS)
        self.assertIn('data-new-mode="director"', UI_JS)
        self.assertIn('data-new-mode="seed_scan"', UI_JS)
        self.assertIn("director.seedScan", UI_JS)
        self.assertIn("data-take-reproduce", UI_JS)
        self.assertIn("expert_beta57", UI_JS)
        self.assertIn("cinema-beta57", INDEX)
        self.assertNotIn('id="scheduler"><option>beta57', INDEX.replace(" ", ""))
