"""Optional local comparison for the Phase 9 director planner.

Does not download models. Fake or missing-model runs are marked pending and are
not reported as real model accuracy.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]
if str(STUDIO) not in sys.path:
    sys.path.insert(0, str(STUDIO))

from lib import director_plan
from lib import embedded_llm

CASES = [
    {"id": "rain-voice", "tr": "Yağmurda arkadan bir ses gelir.", "en": "A voice comes from behind in the rain."},
    {"id": "egg-coffee", "tr": "Yumurta tavaya, kahve fincana gider.", "en": "The egg goes to the pan and the coffee to the cup."},
    {"id": "bell", "tr": "Çan tetiklenmez.", "en": "The bell is not triggered."},
    {"id": "miss-block", "tr": "Darbe ıska geçer, sonra blok gelir.", "en": "The strike misses, then a block follows."},
    {"id": "costume-face", "tr": "Kostüm değişirken yüz aynı kalır.", "en": "The face stays the same while the costume changes."},
    {"id": "foreign-id", "tr": "Yalnız Ada görünür.", "en": "Only Ada is visible."},
    {"id": "silence", "tr": "Sahne sessiz kalır.", "en": "The scene stays silent."},
    {"id": "japanese", "tr": "Ada 「待って」 der.", "en": "Ada says 「待って」."},
    {"id": "camera-only", "tr": "Yalnız kamera açısını değiştir.", "en": "Change only the camera angle."},
    {"id": "follow", "tr": "Kesintisiz takip çekimi.", "en": "One uninterrupted follow shot."},
    {"id": "thirty", "tr": "30 saniyelik karma plan.", "en": "A mixed 30 second plan."},
    {"id": "stale", "tr": "Eski sürüme gelen cevap yazılmasın.", "en": "A reply for an old version must not write."},
]


def installed_comparison_models() -> list[str]:
    ready = []
    for model_id in embedded_llm.COMPARISON_GROUP:
        if embedded_llm.embedded_llm.is_ready(model_id):
            ready.append(model_id)
    return ready


def llama_ready() -> bool:
    try:
        embedded_llm.embedded_llm.ensure_llama_cpp()
    except (embedded_llm.ModelError, RuntimeError, OSError):
        return False
    return True


def blind_samples() -> list[dict]:
    samples = []
    for index, case in enumerate(CASES, start=1):
        samples.append({
            "sample": f"S{index:02d}",
            "language": "tr",
            "prompt": case["tr"],
            "ask": "Rate creativity and Turkish naturalness without seeing the model name.",
        })
    return samples


def fixture_film() -> dict:
    return {
        "film_id": "eval-film",
        "quality": "768",
        "continuum_grouping": "cuts",
        "identities": [{"name": "Ada", "face": "oval face"}],
        "shots": [{
            "id": "s1",
            "text": "Ada waits.",
            "mode": "t2v",
            "durationSec": 5,
            "structured": {"dialogue": "", "visible_characters": "Ada", "camera": ""},
        }],
    }


def score_preview(preview: dict, source: str) -> dict:
    plan = preview.get("plan") or {}
    compiled = str(preview.get("compiled") or "")
    beats = str(plan.get("beats") or "")
    return {
        "json_valid": bool(preview.get("ok")),
        "first_attempt": bool(preview.get("ok")) and not preview.get("repaired"),
        "second_coverage": beats.count("\n") + (1 if beats else 0) >= int(plan.get("duration") or 5),
        "instruction_preserved": source[:24].lower() in (compiled + json.dumps(plan, ensure_ascii=False)).lower() or bool(plan.get("action")),
        "identity_preserved": "Mira" not in compiled,
        "line_preserved": "待って" in source and "待って" in json.dumps(plan, ensure_ascii=False) or "待って" not in source,
        "object_mixup": ("pan" in source.lower() and "cup" in compiled.lower() and "egg" in compiled.lower() and "coffee" not in compiled.lower()),
    }


def run_model_cases(model_id: str, device: str = "gpu") -> list[dict]:
    rows = []
    lib = fixture_film()

    def completer(messages):
        import asyncio

        return asyncio.run(embedded_llm.embedded_llm.chat(
            model_id,
            messages,
            temperature=0.2,
            format_json=True,
            num_predict=1200,
            device=device,
        ))

    for case in CASES:
        if case["id"] in ("thirty", "stale"):
            continue
        for language in ("tr", "en"):
            source = case[language]
            started = time.perf_counter()
            task = "camera" if case["id"] == "camera-only" else "to_h3"
            preview = director_plan.run_planner(
                source,
                task=task,
                lib=lib,
                shot_id="s1",
                completer=completer,
                language=language,
            )
            elapsed = int((time.perf_counter() - started) * 1000)
            row = {
                "model": model_id,
                "case": case["id"],
                "language": language,
                "latency_ms": elapsed,
                "memory": None,
                "planner": "model",
            }
            row.update(score_preview(preview, source))
            if preview.get("token"):
                director_plan.cancel_preview(preview["token"])
            rows.append(row)
    embedded_llm.embedded_llm.unload()
    return rows


def run_rewrite(studio_url: str) -> list[dict]:
    rows = []
    for case in CASES:
        for language in ("tr", "en"):
            source = case[language]
            started = time.perf_counter()
            req = urllib.request.Request(
                studio_url.rstrip("/") + "/api/prompt/rewrite",
                data=json.dumps({"prompt": source, "prompt_rewriter_enabled": True}).encode(),
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as res:
                    data = json.loads(res.read().decode())
                ok = bool(data.get("prompt"))
                detail = ""
            except Exception as exc:
                data = {}
                ok = False
                detail = str(exc)[:180]
            rows.append({
                "model": "current-rewrite",
                "case": case["id"],
                "language": language,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "json_valid": ok,
                "first_attempt": ok,
                "detail": detail,
                "planner": "rewrite",
            })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="")
    parser.add_argument("--studio-url", default="")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--device", choices=["gpu", "cpu"], default="gpu")
    args = parser.parse_args()
    ready = installed_comparison_models()
    report = {
        "started_at": time.time(),
        "requested_device": args.device,
        "comparison_group": list(embedded_llm.COMPARISON_GROUP),
        "installed": ready,
        "llama_cpp": llama_ready(),
        "candidates_not_installed": [item["id"] for item in embedded_llm.CANDIDATE_MODELS],
        "cases": CASES,
        "metrics": [
            "json_valid",
            "first_attempt",
            "second_coverage",
            "instruction_preserved",
            "identity_preserved",
            "line_preserved",
            "object_mixup",
            "latency_ms",
            "memory",
        ],
        "blind_samples": blind_samples(),
        "real_comparison": "pending",
        "note": "This tool does not download models. A pending result is not a model accuracy score.",
        "command": "python studio/tools/director_eval.py --run",
    }
    if not ready or not llama_ready():
        report["real_comparison"] = "pending"
        report["reason"] = "No comparison-group GGUF is installed, or llama-cpp-python is missing. Download and package install are separate explicit actions."
    elif args.run:
        results = []
        for model_id in ready:
            results.extend(run_model_cases(model_id, args.device))
        if args.studio_url:
            results.extend(run_rewrite(args.studio_url))
        report["real_comparison"] = "ran"
        report["results"] = results
    else:
        report["real_comparison"] = "ready_to_run"
        report["reason"] = "Comparison models are installed. Re-run with --run. This command does not download."
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        Path(args.out).with_name("blind-samples.json").write_text(
            json.dumps(blind_samples(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
