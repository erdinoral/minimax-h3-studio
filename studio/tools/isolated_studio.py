"""Start an isolated Studio process for UI tests. Refuses to boot if paths are not isolated."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]
ROOT = STUDIO.parent
if str(STUDIO) not in sys.path:
    sys.path.insert(0, str(STUDIO))


def _shot(shot_id: str, text: str, mode: str, chapter: str, selected: str, seconds: int = 5) -> dict:
    return {
        "id": shot_id,
        "text": text,
        "mode": mode,
        "chapter": chapter,
        "scene": text.split(".")[0],
        "durationSec": seconds,
        "selected_job": selected,
        "review": "review",
        "structured": {"title": text.split(".")[0], "camera": "eye-level medium shot", "dialogue": ""},
    }


def seed(root: Path) -> None:
    data = root / "data"
    gallery = root / "gallery"
    tmp = root / "tmp"
    for folder in (data, data / "refs", gallery, root / "input", root / "output", tmp, root / "models" / "loras", root / "logs"):
        folder.mkdir(parents=True, exist_ok=True)
    shots = [
        _shot("s1", "A courier waits under a station clock. She checks the platform sign.", "t2v", "Bölüm 1", "job-a", 5),
        _shot("s2", "She steps onto the train and grips the rail as the doors close.", "continue", "Bölüm 1", "job-a", 5),
        _shot("s3", "A porter lifts a crate beside the open carriage door.", "t2v", "Bölüm 1", "job-b", 4),
        _shot("s4", "Rain hits the platform roof while the train pulls away.", "t2v", "Bölüm 2", "job-c", 6),
    ]
    cinema = {
        "film_id": "film-phase8",
        "title": "Phase 8 fixture",
        "script": "",
        "shots": shots,
        "chapters": ["Bölüm 1", "Bölüm 2"],
        "duration": 5,
        "quality": "480",
        "steps": 6,
        "seed": 11,
        "continuum_grouping": "cuts",
        "characters": [],
        "locations": [],
        "creatures": [],
        "vehicles": [],
        "audio": {"mode": "silent"},
        "edit_history": {},
    }
    refs = data / "refs"
    refs.mkdir(parents=True, exist_ok=True)
    cinema["characters"] = [
        {"id": "char-mira", "name": "Mira", "trigger": "Mira", "notes": "Station courier", "images": [{"file": "mira.png"}, {"file": "mira-side.png"}]},
        {"id": "char-deniz", "name": "Deniz", "trigger": "Deniz", "notes": "Platform porter", "images": [{"file": "deniz.png"}]},
    ]
    (data / "cinema.json").write_text(json.dumps(cinema, ensure_ascii=False, indent=2), encoding="utf-8")
    ffmpeg = "ffmpeg"
    for name, color in (("mira.png", "0x3d6f9c"), ("mira-side.png", "0x2c5278"), ("deniz.png", "0x8a5a32")):
        subprocess.run(
            [ffmpeg, "-y", "-f", "lavfi", "-i", f"color=c={color}:s=240x320", "-frames:v", "1", str(refs / name)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    jobs = []
    clips = (
        ("job-a", ["s1", "s2"], 10, "0x1f6f8b", 1, ""),
        ("job-b", ["s3"], 4, "0x8a4b1f", 1, ""),
        ("job-c", ["s4"], 6, "0x3d6b3a", 1, ""),
        ("job-alt", ["s1"], 5, "0x6b3d8a", 2, "close_up+static"),
        ("job-alt2", ["s1"], 5, "0x8a3d4f", 3, "over_shoulder+static"),
        ("job-alt3", ["s1"], 5, "0x3d5a8a", 4, "low_three_quarter+static"),
    )
    for job_id, scene_ids, seconds, color, take_index, camera_id in clips:
        path = gallery / f"{job_id}.mp4"
        label = job_id.replace("job-", "")
        draw = f"drawtext=text='{label} %{{pts\\:hms}}':x=24:y=24:fontsize=28:fontcolor=white:box=1:boxcolor=black@0.45"
        made = subprocess.run(
            [ffmpeg, "-y", "-f", "lavfi", "-i", f"color=c={color}:s=640x360:d={seconds}", "-vf", draw, "-pix_fmt", "yuv420p", str(path)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if made.returncode != 0:
            subprocess.run(
                [ffmpeg, "-y", "-f", "lavfi", "-i", f"color=c={color}:s=640x360:d={seconds}", "-pix_fmt", "yuv420p", str(path)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        jobs.append({
            "id": job_id,
            "status": "done",
            "film_id": "film-phase8",
            "shot_id": scene_ids[0],
            "continuum_scene_ids": scene_ids,
            "continuum_grouping": "cuts",
            "continuum_chunk_seconds": seconds,
            "duration": seconds,
            "planned_duration": seconds,
            "seed": 11,
            "quality": "480",
            "local_path": str(path),
            "url": f"/api/gallery/{job_id}/video",
            "take_section_id": scene_ids[0],
            "take_index": take_index,
            "take_camera_id": camera_id,
            "created_at": take_index,
        })
    shots[0]["selected_job"] = "job-a"
    (data / "cinema.json").write_text(json.dumps(cinema, ensure_ascii=False, indent=2), encoding="utf-8")
    (data / "jobs.json").write_text(json.dumps(jobs, indent=2), encoding="utf-8")
    (data / "gallery.json").write_text(json.dumps([
        {"id": job["id"], "status": "done", "film_id": "film-phase8", "local_path": job["local_path"], "url": job["url"]}
        for job in jobs
    ], indent=2), encoding="utf-8")


def main() -> None:
    port = int(os.environ.get("STUDIO_PORT") or "8791")
    root = Path(os.environ.get("H3_STUDIO_ROOT") or tempfile.mkdtemp(prefix="h3-phase8-"))
    os.environ["H3_STUDIO_TEST"] = "1"
    os.environ["H3_STUDIO_ROOT"] = str(root)
    os.environ["H3_STUDIO_DATA"] = str(root / "data")
    os.environ["H3_STUDIO_GALLERY"] = str(root / "gallery")
    os.environ["H3_COMFY_INPUT"] = str(root / "input")
    os.environ["H3_COMFY_OUTPUT"] = str(root / "output")
    os.environ["H3_STUDIO_TMP"] = str(root / "tmp")
    os.environ["H3_MODEL_ROOT"] = str(root / "models")
    os.environ["H3_STUDIO_LOGS"] = str(root / "logs")
    os.environ["COMFY_URL"] = os.environ.get("COMFY_URL") or "http://127.0.0.1:8792"
    os.environ["OLLAMA_URL"] = "http://127.0.0.1:8793"
    os.environ["STUDIO_HOST"] = "127.0.0.1"
    os.environ["STUDIO_PORT"] = str(port)
    from lib.test_isolation import require_isolated_paths
    require_isolated_paths()
    if not (root / "data" / "cinema.json").is_file():
        seed(root)
    print(f"isolated root {root}", flush=True)
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    os.chdir(STUDIO)
    main()
