"""Phase 9 local director acceptance. Fake replies are not real model accuracy."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="h3-phase9-"))
os.environ["H3_STUDIO_TEST"] = "1"
os.environ["H3_STUDIO_ROOT"] = str(ROOT)
os.environ["H3_STUDIO_DATA"] = str(ROOT / "data")
os.environ["H3_STUDIO_GALLERY"] = str(ROOT / "gallery")
os.environ["H3_COMFY_INPUT"] = str(ROOT / "input")
os.environ["H3_COMFY_OUTPUT"] = str(ROOT / "output")
os.environ["H3_STUDIO_TMP"] = str(ROOT / "tmp")
os.environ["H3_MODEL_ROOT"] = str(ROOT / "models")
os.environ["H3_STUDIO_LOGS"] = str(ROOT / "logs")
os.environ["COMFY_URL"] = "http://127.0.0.1:8792"
os.environ["H3_DIRECTOR_LOCAL"] = "1"

STUDIO = Path(__file__).resolve().parents[1]
if str(STUDIO) not in sys.path:
    sys.path.insert(0, str(STUDIO))

from lib.test_isolation import require_isolated_paths

require_isolated_paths()

from lib import director_knowledge
from lib import director_plan
from lib import embedded_llm
from lib.llm_runtime import GpuBusy, GpuGate


def film(**overrides):
    lib = {
        "film_id": "film-a",
        "quality": "1088",
        "continuum_grouping": "cuts",
        "identities": [{"name": "Ada", "face": "oval face"}],
        "audience_reveals": [{"shot_id": "s4", "note": "the locked drawer is empty"}],
        "shots": [
            {
                "id": "s1",
                "text": "Yağmurda Ada arkadan gelen sesi duyar. \"Kim var orada?\"",
                "mode": "t2v",
                "durationSec": 5,
                "structured": {
                    "dialogue": "Kim var orada?",
                    "dialogue_lang": "tr",
                    "camera": "",
                    "visible_characters": "Ada",
                    "location": "rain street",
                    "action": "Ada turns toward a voice behind her",
                },
            },
            {
                "id": "s2",
                "text": "Yumurta tavaya, kahve fincana gider.",
                "mode": "t2v",
                "durationSec": 5,
                "structured": {"dialogue": "", "visible_characters": "Ada", "action": "egg to pan, coffee to cup"},
            },
            {
                "id": "s3",
                "text": "Çan tetiklenmez. Darbe ıska geçer, sonra blok gelir.",
                "mode": "t2v",
                "durationSec": 5,
                "structured": {"dialogue": "", "visible_characters": "Ada"},
            },
            {
                "id": "s4",
                "text": "Kostüm değişir, yüz aynı kalır.",
                "mode": "continue",
                "durationSec": 5,
                "structured": {"dialogue": "", "visible_characters": "Ada", "important": "blue coat"},
            },
            {
                "id": "s5",
                "text": "Sessiz takip. No dialogue.",
                "mode": "t2v",
                "durationSec": 8,
                "structured": {"dialogue": "", "visible_characters": "", "camera": "eye-level medium shot"},
            },
        ],
    }
    lib.update(overrides)
    return lib


class Phase9EmbeddedTests(unittest.TestCase):
    def setUp(self):
        self.models = ROOT / "data" / "llm"
        self.models.mkdir(parents=True, exist_ok=True)
        self.llm = embedded_llm.EmbeddedLlm(self.models)

    def test_catalog_ids_and_candidates_stay_separate(self):
        self.assertEqual(
            self.llm.model_ids(),
            ["qwen3-1.7b-q4_k_m", "qwen3-4b-q4_k_m", "qwen3-8b-q4_k_m"],
        )
        self.assertEqual(embedded_llm.COMPARISON_GROUP, ("qwen3-4b-q4_k_m", "qwen3-8b-q4_k_m"))
        for item in embedded_llm.public_candidates():
            self.assertFalse(item["installable"])
            self.assertFalse(item["recommended_default"])
            self.assertNotIn(item["id"], embedded_llm.EMBEDDED_CATALOG)
        gemma = next(item for item in embedded_llm.CANDIDATE_MODELS if item["id"] == "gemma-4-e4b")
        self.assertEqual(gemma["params_kind"], "total_unverified")

    def test_unknown_id_does_not_select_another_file(self):
        with self.assertRaises(embedded_llm.ModelError) as caught:
            self.llm.path_for("not-a-model")
        self.assertEqual(caught.exception.code, "unknown_model")
        self.assertFalse(self.llm.is_ready("not-a-model"))
        with self.assertRaises(embedded_llm.ModelError):
            self.llm.start_download("qwen3-4b-instruct-2507")

    def test_ensure_model_does_not_download(self):
        with self.assertRaises(embedded_llm.ModelError) as caught:
            self.llm.ensure_model("qwen3-4b-q4_k_m")
        self.assertEqual(caught.exception.code, "missing_model")
        self.assertFalse((self.models / "Qwen3-4B-Q4_K_M.gguf").exists())

    def test_offline_installed_file_is_ready_without_network(self):
        path = self.models / "Qwen3-4B-Q4_K_M.gguf"
        path.write_bytes(b"GGUF" + b"0" * 1_000_100)
        self.assertTrue(self.llm.is_ready("qwen3-4b-q4_k_m"))
        self.assertEqual(self.llm.ensure_model("qwen3-4b-q4_k_m"), path)
        status = self.llm.file_status("qwen3-4b-q4_k_m")
        self.assertEqual(status["bytes"], path.stat().st_size)
        self.assertTrue(status["installed"])

    def test_corrupt_file_is_reported(self):
        path = self.models / "Qwen3-8B-Q4_K_M.gguf"
        path.write_bytes(b"nope")
        status = self.llm.file_status("qwen3-8b-q4_k_m")
        self.assertTrue(status["corrupt"])
        with self.assertRaises(embedded_llm.ModelError) as caught:
            self.llm.ensure_model("qwen3-8b-q4_k_m")
        self.assertEqual(caught.exception.code, "corrupt_model")

    def test_test_mode_refuses_real_download(self):
        with self.assertRaises(embedded_llm.ModelError) as caught:
            self.llm.start_download("qwen3-4b-q4_k_m")
        self.assertEqual(caught.exception.code, "test_no_download")

    def test_fake_download_can_be_cancelled(self):
        started = {"n": 0}

        def downloader(meta, dest, cancelled, progress):
            started["n"] += 1
            for _ in range(20):
                if cancelled():
                    raise embedded_llm.ModelError("Download cancelled.", code="cancelled")
                time.sleep(0.01)
            dest.write_bytes(b"GGUF" + b"1" * 1_000_100)
            return dest

        self.llm.set_downloader(downloader)
        self.llm.start_download("qwen3-1.7b-q4_k_m")
        self.llm.cancel_download()
        for _ in range(50):
            if self.llm.download_status().get("state") in ("cancelled", "error", "done"):
                break
            time.sleep(0.02)
        self.assertEqual(self.llm.download_status().get("state"), "cancelled")
        self.assertEqual(started["n"], 1)

    def test_models_dir_follows_isolated_data(self):
        self.assertTrue(str(embedded_llm.llm_dir()).startswith(str(ROOT)))


class Phase9GpuTests(unittest.TestCase):
    def test_gpu_request_waits_or_cancels_while_video_is_busy(self):
        gate = GpuGate()
        gate.set_video_active(True)
        with self.assertRaises(GpuBusy):
            gate.acquire_llm("gpu", wait=False)
        self.assertEqual(gate.acquire_llm("cpu", wait=False), "cpu")
        gate.request_cancel()
        with self.assertRaises(GpuBusy):
            gate.acquire_llm("gpu", wait=True, timeout=1)
        gate.set_video_active(False)
        gate.clear_cancel()
        self.assertEqual(gate.acquire_llm("gpu", wait=False), "gpu")
        gate.release_llm("gpu")
        self.assertEqual(gate.snapshot()["llm_holders"], 0)

    def test_lock_releases_after_timeout(self):
        gate = GpuGate()
        gate.set_video_active(True)
        with self.assertRaises(GpuBusy):
            gate.acquire_llm("gpu", wait=True, timeout=0.2)
        self.assertEqual(gate.snapshot()["llm_holders"], 0)


class Phase9PlannerTests(unittest.TestCase):
    def test_rules_are_versioned_and_budgeted(self):
        compiled = director_knowledge.compile_rules("camera", module="director")
        self.assertEqual(compiled["source_version"], director_knowledge.SOURCE_VERSION)
        self.assertIn("camera", compiled["rule_ids"])
        self.assertTrue(compiled["chars"] <= 1400)
        self.assertNotIn("studio/skills", director_knowledge.rules_prompt(compiled))

    def test_scope_hides_later_surprise_and_foreign_identity(self):
        lib = film()
        lib["other_film_identity"] = "Mira from film-b"
        context = director_plan.scoped_context(lib, shot_id="s1")
        blob = json.dumps(context, ensure_ascii=False)
        self.assertNotIn("locked drawer", blob)
        self.assertNotIn("Mira", blob)
        self.assertNotIn("api_key", blob)
        self.assertEqual(context["visible_characters"], ["Ada"])
        empty = director_plan.scoped_context(lib, shot_id="s5")
        self.assertEqual(empty["visible_characters"], [])

    def test_camera_only_keeps_dialogue_seconds_and_costume(self):
        lib = film()
        preview = director_plan.run_planner(
            lib["shots"][0]["text"],
            task="camera",
            lib=lib,
            shot_id="s1",
            language="tr",
        )
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["plan"]["dialogue"], "Kim var orada?")
        self.assertEqual(preview["language"], "tr")
        self.assertIn("Kim var orada?", preview["compiled"])
        applied = director_plan.apply_preview(preview["token"], lib, film_id="film-a", revision=preview["revision"])
        shot = applied["library"]["shots"][0]
        self.assertEqual(shot["structured"]["dialogue"], "Kim var orada?")
        self.assertEqual(shot.get("seed"), lib["shots"][0].get("seed"))

    def test_silent_scene_does_not_gain_a_line(self):
        lib = film()
        preview = director_plan.run_planner(lib["shots"][4]["text"], task="cinematic", lib=lib, shot_id="s5", language="tr")
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["plan"]["dialogue"], "")

    def test_japanese_line_survives_english_compile(self):
        lib = film()
        lib["shots"][0]["text"] = "Ada looks back and says 「待って」"
        lib["shots"][0]["structured"]["dialogue"] = "待って"
        lib["shots"][0]["structured"]["dialogue_lang"] = "ja"
        preview = director_plan.run_planner(lib["shots"][0]["text"], task="to_h3", lib=lib, shot_id="s1", language="tr")
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["plan"]["dialogue"], "待って")
        self.assertIn("待って", json.dumps(preview["plan"], ensure_ascii=False))

    def test_broken_json_gets_one_repair_then_keeps_source(self):
        calls = {"n": 0}

        def completer(messages):
            calls["n"] += 1
            return "not json"

        lib = film()
        before = lib["shots"][0]["text"]
        result = director_plan.run_planner(before, task="to_h3", lib=lib, shot_id="s1", completer=completer)
        self.assertEqual(calls["n"], 2)
        self.assertFalse(result["ok"])
        self.assertTrue(result["unchanged"])
        self.assertEqual(lib["shots"][0]["text"], before)

    def test_thinking_text_is_rejected(self):
        with self.assertRaises(ValueError):
            director_plan.parse_model_plan("<think>secret</think>{\"schema\":\"h3-director-plan-v1\"}")

    def test_stale_revision_and_double_apply(self):
        lib = film()
        preview = director_plan.run_planner(lib["shots"][1]["text"], task="physics", lib=lib, shot_id="s2")
        changed = film()
        changed["shots"][1]["text"] = "changed"
        with self.assertRaises(ValueError):
            director_plan.apply_preview(preview["token"], changed, film_id="film-a", revision=preview["revision"])
        preview = director_plan.run_planner(lib["shots"][1]["text"], task="physics", lib=lib, shot_id="s2")
        director_plan.apply_preview(preview["token"], lib, film_id="film-a", revision=preview["revision"])
        with self.assertRaises(ValueError):
            director_plan.apply_preview(preview["token"], lib, film_id="film-a", revision=preview["revision"])

    def test_wrong_film_does_not_apply(self):
        lib = film()
        preview = director_plan.run_planner(lib["shots"][0]["text"], task="to_h3", lib=lib, shot_id="s1")
        other = film(film_id="film-b")
        with self.assertRaises(ValueError):
            director_plan.apply_preview(preview["token"], other, film_id="film-b", revision=preview["revision"])

    def test_consistency_runs_without_a_model(self):
        lib = film()
        lib["shots"][1]["durationSec"] = 7
        lib["shots"][1]["structured"]["beats"] = "0-2 | gap\n3-5 | overlap"
        report = director_plan.consistency_report(lib)
        codes = {item["code"] for item in report["errors"]}
        self.assertIn("unsupported_duration", codes)
        self.assertFalse(report["model_required"])
        self.assertTrue(any(item["code"] == "image_not_inspected" for item in report["warnings"]))
        suggestion = report["suggestions"][0]
        self.assertTrue(director_plan.suggestion_valid(suggestion, lib["shots"][0]["text"]))
        self.assertFalse(director_plan.suggestion_valid(suggestion, "changed text"))
        self.assertFalse(suggestion["visual_defect_claimed"])

    def test_ops_bind_ordinals_and_reject_unauthorized(self):
        lib = film()
        preview = director_plan.preview_ops(
            lib,
            "Üçüncü çekimi alçak açıdan başlat. Beşinciyi toplam süreyi koruyarak iki bağlı parçaya ayır.",
        )
        self.assertEqual(preview["ops"][0]["shot_id"], "s3")
        self.assertEqual(preview["ops"][1]["shot_id"], "s5")
        self.assertEqual(preview["ops"][1]["parts"], [4, 4])
        self.assertEqual(preview["ops"][1]["total"], 8)
        bad = director_plan.preview_ops(lib, "", [{"op": "delete_film", "ordinal": 1}])
        self.assertFalse(bad["ok"])
        self.assertIn("unauthorized_op", bad["errors"])
        short = film()
        short["shots"][4]["durationSec"] = 5
        blocked = director_plan.preview_ops(short, "Beşinciyi iki bağlı parçaya ayır.")
        self.assertIn("unsupported_split_duration", blocked["errors"])
        self.assertTrue(blocked["ops"][0].get("options"))

    def test_ops_apply_is_one_undo_step(self):
        lib = film()
        preview = director_plan.preview_ops(
            lib,
            "Start the third shot from a low angle. Split the fifth into two linked parts and keep the total duration.",
        )
        applied = director_plan.apply_ops(preview["token"], lib, film_id="film-a", revision=preview["revision"])
        self.assertEqual(applied["library"]["shots"][2]["structured"]["camera_angle"], "low")
        self.assertEqual(len(applied["library"]["shots"]), 6)
        restored = director_plan.undo_last(applied["library"])
        self.assertEqual(len(restored["shots"]), 5)

    def test_thirty_second_plan_and_job_scope(self):
        mixed_beats = [
            {"seconds": 5, "location": "koridor", "event": "kapı", "time": "gece", "continue_move": False},
            {"seconds": 5, "location": "koridor", "event": "dönüş", "time": "gece", "continue_move": False},
            {"seconds": 5, "location": "merdiven", "event": "çıkış", "time": "gece", "continue_move": False},
            {"seconds": 5, "location": "merdiven", "event": "çıkış sürer", "time": "gece", "continue_move": True},
            {"seconds": 5, "location": "sokak", "event": "yağmur", "time": "gece", "continue_move": False},
            {"seconds": 5, "location": "sokak", "event": "kapanış", "time": "sabah", "continue_move": False},
        ]
        plan = director_plan.duration_plan(
            film_seconds=30,
            clip_seconds=10,
            quality="1088",
            grouping="cuts",
            hardware_known=False,
            beats=mixed_beats,
            source="beats",
            story_analyzed=True,
        )
        self.assertEqual(plan["clip_seconds"], 5)
        self.assertEqual([item["seconds"] for item in plan["sections"]], [5, 5, 5, 5, 5, 5])
        self.assertEqual(plan["total_seconds"], 30)
        self.assertEqual(plan["job_count"], 5)
        self.assertEqual(plan["jobs"][2], ["p3", "p4"])
        self.assertEqual(plan["continuum_scene_ids"], plan["jobs"])
        self.assertFalse(plan["dialogue_added"])
        self.assertTrue(any("unknown" in item.lower() or "guarantee" in item.lower() for item in plan["warnings"]))
        chapter = director_plan.duration_plan(
            film_seconds=30, clip_seconds=5, quality="768", grouping="chapter",
            hardware_known=True, hardware_allows_long=True,
            beats=mixed_beats, source="beats", story_analyzed=True,
        )
        self.assertEqual(chapter["jobs"][0], ["p1", "p2", "p3", "p4", "p5", "p6"])
        self.assertEqual(chapter["continuum_scene_ids"][0], ["p1", "p2", "p3", "p4", "p5", "p6"])
        self.assertEqual(chapter["job_count"], 1)
        self.assertFalse(chapter["produce"])

    def test_concat_fails_when_a_piece_is_missing(self):
        with self.assertRaises(FileNotFoundError):
            director_plan.concat_selected([str(ROOT / "missing.mp4")], str(ROOT / "out.mp4"))


class Phase9ConcatMediaTests(unittest.TestCase):
    def test_selected_clips_keep_order_and_duration(self):
        ffmpeg = __import__("shutil").which("ffmpeg")
        ffprobe = __import__("shutil").which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.skipTest("ffmpeg is required for the local concat check")
        clips = []
        for index, freq in enumerate((440, 660, 880), start=1):
            path = ROOT / f"tone-{index}.mp4"
            subprocess.run(
                [
                    ffmpeg, "-y",
                    "-f", "lavfi", "-i", f"color=c=teal:s=320x180:d=1",
                    "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=1",
                    "-shortest", "-pix_fmt", "yuv420p", str(path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            clips.append(str(path))
        out = ROOT / "joined.mp4"
        result = director_plan.concat_selected(clips + [clips[0]], str(out))
        self.assertEqual(result["count"], 3)
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(out)],
            check=True,
            capture_output=True,
            text=True,
        )
        duration = float(json.loads(probe.stdout)["format"]["duration"])
        self.assertGreater(duration, 2.6)
        self.assertLess(duration, 3.6)
        wav = ROOT / "joined.wav"
        subprocess.run(
            [ffmpeg, "-y", "-i", str(out), "-ac", "1", "-ar", "16000", str(wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        import wave

        with wave.open(str(wav), "rb") as handle:
            rate = handle.getframerate()
            frames = handle.readframes(handle.getnframes())
        samples = memoryview(frames).cast("h")
        peaks = []
        for second in range(3):
            chunk = samples[second * rate:(second + 1) * rate]
            crossings = 0
            for index in range(1, len(chunk)):
                if (chunk[index - 1] >= 0) != (chunk[index] >= 0):
                    crossings += 1
            peaks.append(crossings / 2.0)
        self.assertLess(peaks[0], peaks[1])
        self.assertLess(peaks[1], peaks[2])


PAIRED_CASES = [
    ("rain-voice", "Yağmurda arkadan bir ses gelir.", "A voice comes from behind in the rain."),
    ("egg-coffee", "Yumurta tavaya, kahve fincana gider.", "The egg goes to the pan and the coffee to the cup."),
    ("bell", "Çan tetiklenmez.", "The bell is not triggered."),
    ("miss-block", "Darbe ıska geçer, sonra blok gelir.", "The strike misses, then a block follows."),
    ("costume-face", "Kostüm değişirken yüz aynı kalır.", "The face stays the same while the costume changes."),
    ("foreign-id", "Yalnız Ada görünür.", "Only Ada is visible."),
    ("silence", "Sahne sessiz kalır.", "The scene stays silent."),
    ("japanese", "Ada 「待って」 der.", "Ada says 「待って」."),
    ("camera-only", "Yalnız kamera açısını değiştir.", "Change only the camera angle."),
    ("follow", "Kesintisiz takip çekimi.", "One uninterrupted follow shot."),
    ("thirty", "30 saniyelik karma plan.", "A mixed 30 second plan."),
    ("stale", "Eski sürüme gelen cevap yazılmasın.", "A reply for an old version must not write."),
]


class Phase9PairedCaseTests(unittest.TestCase):
    def test_twelve_paired_cases_exist(self):
        self.assertGreaterEqual(len(PAIRED_CASES), 12)
        lib = film()
        for case_id, tr, en in PAIRED_CASES:
            for text, language in ((tr, "tr"), (en, "en")):
                if case_id == "thirty":
                    plan = director_plan.duration_plan(film_seconds=30, clip_seconds=5, quality="1088", grouping="cuts")
                    self.assertEqual(plan["total_seconds"], 30)
                    continue
                if case_id == "stale":
                    preview = director_plan.run_planner(text, task="to_h3", lib=lib, shot_id="s1", language=language)
                    stale = film()
                    stale["shots"][0]["text"] = "later edit"
                    with self.assertRaises(ValueError):
                        director_plan.apply_preview(preview["token"], stale, film_id="film-a", revision=preview["revision"])
                    continue
                task = "camera" if case_id == "camera-only" else "to_h3"
                shot_id = "s2" if case_id in ("egg-coffee", "silence") else "s3" if case_id in ("bell", "miss-block") else "s4" if case_id == "costume-face" else "s5" if case_id == "follow" else "s1"
                preview = director_plan.run_planner(text, task=task, lib=lib, shot_id=shot_id, language=language)
                self.assertTrue(preview["ok"], case_id)
                blob = (preview["compiled"] + json.dumps(preview["plan"], ensure_ascii=False)).lower()
                if case_id == "silence":
                    self.assertEqual(preview["plan"]["dialogue"], "")
                if case_id == "japanese":
                    self.assertIn("待って", json.dumps(preview["plan"], ensure_ascii=False) + preview["source_text"])
                if case_id == "follow":
                    self.assertNotEqual(preview["plan"].get("mode"), "cut")
                if case_id == "camera-only":
                    self.assertEqual(preview["plan"]["dialogue"], lib["shots"][0]["structured"]["dialogue"])
                    self.assertEqual(preview["seed"], lib["shots"][0].get("seed"))
                if case_id == "egg-coffee" and language == "tr":
                    self.assertIn("yumurta", blob)
                    self.assertIn("kahve", blob)
                if case_id == "egg-coffee" and language == "en":
                    self.assertIn("egg", blob)
                    self.assertIn("coffee", blob)
                if case_id == "bell":
                    self.assertNotIn("rings", blob)
                    self.assertNotIn("çalar", blob)
                if case_id == "foreign-id":
                    context = director_plan.scoped_context(lib, shot_id="s1")
                    self.assertEqual(context["visible_characters"], ["Ada"])
                    self.assertNotIn("Mira", json.dumps(context, ensure_ascii=False))
                director_plan.cancel_preview(preview["token"])


if __name__ == "__main__":
    unittest.main()
