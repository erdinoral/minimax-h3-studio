"""Director Phase 3: timed notes, contact sheets, take compare, regen plan, history, QC.

Review tools do not queue video by themselves. Old films without these fields
keep empty notes, no contact sheets, and an empty edit history.
Second-level regeneration is unsupported unless a caller proves the model can do it.
"""
from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Any

CONTACT_INTERVALS = (0.5, 1.0, 2.0)
HISTORY_LIMIT = 40
VISUAL_CHECKS = (
    ("identity", "Character identity across sampled frames"),
    ("costume", "Costume continuity across sampled frames"),
    ("motion", "Motion and contact continuity"),
    ("anatomy", "Anatomy and object contact"),
)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def clean_interval(value: Any) -> float:
    interval = _num(value, 1.0)
    return min(CONTACT_INTERVALS, key=lambda item: abs(item - interval))


def clean_note(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("text") or "").strip()
    if not text:
        return None
    start = max(0.0, _num(raw.get("start"), 0.0))
    end = _num(raw.get("end"), start)
    if end < start:
        end = start
    return {
        "id": str(raw.get("id") or uuid.uuid4().hex[:10]),
        "shot_id": str(raw.get("shot_id") or ""),
        "job_id": str(raw.get("job_id") or ""),
        "start": round(start, 3),
        "end": round(end, 3),
        "text": text[:2000],
        "created_at": _num(raw.get("created_at"), time.time()),
    }


def clean_notes(raw: Any) -> list[dict[str, Any]]:
    notes = []
    for item in raw or []:
        note = clean_note(item)
        if note:
            notes.append(note)
    notes.sort(key=lambda item: (item["start"], item["created_at"]))
    return notes


def clean_contact(raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    frames = []
    for item in src.get("frames") or []:
        if not isinstance(item, dict):
            continue
        file = Path(str(item.get("file") or "")).name
        if not file:
            continue
        frames.append({"t": round(max(0.0, _num(item.get("t"))), 3), "file": file})
    return {
        "job_id": str(src.get("job_id") or ""),
        "shot_id": str(src.get("shot_id") or ""),
        "interval": clean_interval(src.get("interval") or 1),
        "frames": frames,
        "created_at": _num(src.get("created_at"), 0),
    }


def clean_history(raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}

    def rows(key: str) -> list[dict[str, Any]]:
        out = []
        for item in src.get(key) or []:
            if not isinstance(item, dict):
                continue
            selected = item.get("selected") if isinstance(item.get("selected"), dict) else {}
            out.append({
                "at": _num(item.get("at"), 0),
                "selected": {str(k): str(v) for k, v in selected.items() if k and v},
            })
        return out[-HISTORY_LIMIT:]

    current = src.get("current") if isinstance(src.get("current"), dict) else {}
    return {
        "past": rows("past"),
        "future": rows("future"),
        "current": {str(k): str(v) for k, v in current.items() if k and v},
    }


def clean_marks(raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    return {
        "shot_id": str(src.get("shot_id") or ""),
        "unit_ids": [str(item) for item in (src.get("unit_ids") or []) if str(item)],
        "dependents": [str(item) for item in (src.get("dependents") or []) if str(item)],
    }


def apply_film_fields(lib: dict[str, Any]) -> dict[str, Any]:
    lib["director_notes"] = clean_notes(lib.get("director_notes"))
    sheets = lib.get("contact_sheets") if isinstance(lib.get("contact_sheets"), dict) else {}
    lib["contact_sheets"] = {
        str(key): clean_contact(value) for key, value in sheets.items() if key
    }
    lib["edit_history"] = clean_history(lib.get("edit_history"))
    if lib.get("regional_marks"):
        lib["regional_marks"] = clean_marks(lib.get("regional_marks"))
    return lib


def add_note(lib: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    note = clean_note(raw)
    if not note:
        raise ValueError("Note text is required")
    notes = clean_notes(lib.get("director_notes"))
    notes.append(note)
    lib["director_notes"] = clean_notes(notes)
    return note


def delete_note(lib: dict[str, Any], note_id: str) -> list[dict[str, Any]]:
    notes = [note for note in clean_notes(lib.get("director_notes")) if note["id"] != str(note_id or "")]
    lib["director_notes"] = notes
    return notes


def frame_times(duration: float, interval: float) -> list[float]:
    step = clean_interval(interval)
    total = max(0.0, float(duration or 0))
    times = []
    t = 0.0
    while t <= total + 1e-6:
        times.append(round(t, 3))
        t += step
    if times and times[-1] < total - 0.05:
        times.append(round(total, 3))
    return times or [0.0]


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise ValueError("ffmpeg is unavailable")
    return exe


def probe_duration(video: Path) -> float:
    probe = shutil.which("ffprobe")
    if not probe or not video.is_file():
        return 0.0
    result = subprocess.run(
        [probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=False,
    )
    return max(0.0, _num((result.stdout or "").strip(), 0.0))


def extract_contact_frames(video: Path, dest_dir: Path, interval: float, *, stem: str) -> dict[str, Any]:
    """Sample frames from an existing clip. Does not copy or regenerate the video."""
    if not video.is_file():
        raise ValueError("Video file was not found")
    dest_dir.mkdir(parents=True, exist_ok=True)
    duration = probe_duration(video)
    frames = []
    for index, moment in enumerate(frame_times(duration or 0.0, interval)):
        dest = dest_dir / f"{stem}_{index:03d}.jpg"
        result = subprocess.run(
            [_ffmpeg(), "-hide_banner", "-y", "-ss", f"{moment:.3f}", "-i", str(video),
             "-frames:v", "1", "-q:v", "3", str(dest)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode != 0 or not dest.is_file():
            continue
        frames.append({"t": moment, "file": dest.name})
    if not frames:
        raise ValueError("No contact frames could be extracted")
    return {
        "job_id": stem,
        "interval": clean_interval(interval),
        "frames": frames,
        "duration": duration,
        "created_at": time.time(),
    }


def jobs_for_shot(shot: dict[str, Any], jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sid = str(shot.get("id") or "")
    hits = []
    seen: set[str] = set()
    for job in jobs or []:
        status = str(job.get("status") or "done")
        if status not in ("done", "queued", "running", "processing", "uploading", "error", "failed", "cancelled", "canceled"):
            continue
        job_id = str(job.get("id") or "")
        if not job_id or job_id in seen:
            continue
        if str(job.get("shot_id") or "") == sid or sid in (job.get("continuum_scene_ids") or []):
            seen.add(job_id)
            hits.append(job)
    hits.sort(key=lambda job: _num(job.get("created_at") or job.get("done_at")))
    return hits


def _take_letter(index: int) -> str:
    return chr(ord("A") + max(0, index))


def compare_takes(
    shot: dict[str, Any],
    jobs: list[dict[str, Any]],
    *,
    film_id: str = "",
    file_ready=None,
) -> dict[str, Any]:
    takes = []
    selected = str(shot.get("selected_job") or "")
    rows = jobs_for_shot(shot, jobs)
    if film_id:
        rows = [job for job in rows if not job.get("film_id") or str(job.get("film_id")) == str(film_id)]
    for index, job in enumerate(rows):
        status = str(job.get("status") or "done")
        job_id = str(job.get("id") or "")
        ready = status == "done"
        missing = False
        if ready and callable(file_ready):
            ready = bool(file_ready(job_id))
            missing = not ready
        duration = job.get("planned_duration") or job.get("duration") or job.get("video_duration") or 0
        takes.append({
            "id": job_id,
            "url": f"/api/gallery/{job_id}/video" if status == "done" and not missing else "",
            "thumb": f"/api/gallery/{job_id}/video" if status == "done" and not missing else "",
            "seed": job.get("seed"),
            "take_index": job.get("take_index") or (index + 1),
            "letter": _take_letter(index),
            "take_mode": job.get("take_mode") or "seed",
            "camera": job.get("take_camera") or "",
            "camera_id": job.get("take_camera_id") or "",
            "section_id": job.get("take_section_id") or shot.get("id"),
            "source_job": job.get("take_source_job") or "",
            "prompt": job.get("prompt") or "",
            "status": status,
            "duration": duration,
            "missing_file": missing,
            "selectable": status == "done" and not missing,
            "selected": selected == job_id,
            "original": index == 0 or int(job.get("take_index") or 1) == 1,
            "continuum_scene_ids": list(job.get("continuum_scene_ids") or []),
            "film_id": job.get("film_id") or film_id,
        })
    unit = list((takes[0].get("continuum_scene_ids") if takes else []) or [])
    return {
        "shot_id": shot.get("id"),
        "film_id": film_id,
        "takes": takes,
        "sync": True,
        "unit_ids": unit,
        "selected_job": selected,
    }


def selection_snapshot(lib: dict[str, Any]) -> dict[str, str]:
    selected = {}
    for shot in lib.get("shots") or []:
        if isinstance(shot, dict) and shot.get("id") and shot.get("selected_job"):
            selected[str(shot["id"])] = str(shot["selected_job"])
    return selected


def push_history(lib: dict[str, Any]) -> dict[str, Any]:
    history = clean_history(lib.get("edit_history"))
    history["past"].append({"at": time.time(), "selected": selection_snapshot(lib)})
    history["past"] = history["past"][-HISTORY_LIMIT:]
    history["future"] = []
    history["current"] = selection_snapshot(lib)
    lib["edit_history"] = history
    return history


def apply_selection(lib: dict[str, Any], selected: dict[str, str]) -> dict[str, Any]:
    for shot in lib.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        sid = str(shot.get("id") or "")
        if sid in selected:
            shot["selected_job"] = selected[sid]
        elif sid:
            shot["selected_job"] = ""
    return lib


def select_take(
    lib: dict[str, Any],
    shot_id: str,
    job_id: str,
    *,
    jobs: list[dict[str, Any]] | None = None,
    film_id: str = "",
    file_ready=None,
) -> dict[str, Any]:
    if film_id and str(lib.get("film_id") or "") != str(film_id):
        raise ValueError("The film changed; refresh the page.")
    shot = next((item for item in lib.get("shots") or [] if str(item.get("id") or "") == shot_id), None)
    if not shot:
        raise ValueError("Scene not found")
    chosen = str(job_id or "")
    if jobs is not None:
        job = next((item for item in jobs if str(item.get("id") or "") == chosen), None)
        if not job:
            raise ValueError("Take not found")
        if film_id and job.get("film_id") and str(job.get("film_id")) != str(film_id):
            raise ValueError("Take belongs to another film")
        covers = str(job.get("shot_id") or "") == shot_id or shot_id in (job.get("continuum_scene_ids") or [])
        if not covers:
            raise ValueError("Take does not belong to this scene")
        if str(job.get("status") or "") != "done":
            raise ValueError("Unfinished takes cannot be selected")
        if callable(file_ready) and not file_ready(chosen):
            raise ValueError("Take file is missing")
        unit_ids = [str(item) for item in (job.get("continuum_scene_ids") or []) if str(item)]
    else:
        unit_ids = []
    push_history(lib)
    members = unit_ids or _continuum_unit([item for item in lib.get("shots") or [] if isinstance(item, dict)], shot_id)
    for member_id in members:
        member = next((item for item in lib.get("shots") or [] if str(item.get("id") or "") == member_id), None)
        if member:
            member["selected_job"] = chosen
    shots = [item for item in lib.get("shots") or [] if isinstance(item, dict)]
    last = members[-1] if members else shot_id
    last_index = next((i for i, item in enumerate(shots) if str(item.get("id") or "") == last), -1)
    for later in shots[last_index + 1:]:
        if later.get("enabled") is False:
            continue
        if str(later.get("mode") or "") == "continue":
            later["continuity_stale"] = True
        else:
            break
    history = clean_history(lib.get("edit_history"))
    history["current"] = selection_snapshot(lib)
    lib["edit_history"] = history
    return lib


def record_selection_change(lib: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    """Keep take history when the selected cut changes outside the review modal."""
    prev = previous if isinstance(previous, dict) else {}
    before = selection_snapshot(prev)
    after = selection_snapshot(lib)
    if before == after:
        return clean_history(lib.get("edit_history"))
    prev_history = clean_history(prev.get("edit_history"))
    new_history = clean_history(lib.get("edit_history"))
    if new_history != prev_history:
        lib["edit_history"] = new_history
        return new_history
    prev_history["past"].append({"at": time.time(), "selected": before})
    prev_history["past"] = prev_history["past"][-HISTORY_LIMIT:]
    prev_history["future"] = []
    prev_history["current"] = after
    lib["edit_history"] = prev_history
    return prev_history


def undo_edit(lib: dict[str, Any]) -> dict[str, Any]:
    history = clean_history(lib.get("edit_history"))
    if not history["past"]:
        raise ValueError("Nothing to undo")
    history["future"].append({"at": time.time(), "selected": selection_snapshot(lib)})
    previous = history["past"].pop()
    apply_selection(lib, previous.get("selected") or {})
    history["current"] = selection_snapshot(lib)
    lib["edit_history"] = history
    return lib


def redo_edit(lib: dict[str, Any]) -> dict[str, Any]:
    history = clean_history(lib.get("edit_history"))
    if not history["future"]:
        raise ValueError("Nothing to redo")
    history["past"].append({"at": time.time(), "selected": selection_snapshot(lib)})
    nxt = history["future"].pop()
    apply_selection(lib, nxt.get("selected") or {})
    history["current"] = selection_snapshot(lib)
    lib["edit_history"] = history
    return lib


def _continuum_unit(shots: list[dict[str, Any]], shot_id: str) -> list[str]:
    index = next((i for i, item in enumerate(shots) if str(item.get("id") or "") == shot_id), -1)
    if index < 0:
        return [shot_id]
    start = index
    while start > 0 and str(shots[start].get("mode") or "") == "continue":
        start -= 1
    end = start
    while end + 1 < len(shots) and str(shots[end + 1].get("mode") or "") == "continue":
        end += 1
    ids = [str(item.get("id") or "") for item in shots[start:end + 1] if str(item.get("id") or "")]
    return ids or [shot_id]


def mark_dependents(lib: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    marks = {
        "shot_id": str(plan.get("shot_id") or ""),
        "unit_ids": list(plan.get("unit_ids") or []),
        "dependents": list(plan.get("dependents") or []),
    }
    lib["regional_marks"] = marks
    dependent = set(marks["dependents"])
    for shot in lib.get("shots") or []:
        if isinstance(shot, dict) and str(shot.get("id") or "") in dependent:
            shot["continuity_stale"] = True
    return marks


def covering_job(shot_id: str, jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
    hits = [
        job for job in jobs or []
        if str(job.get("status") or "") == "done"
        and (str(job.get("shot_id") or "") == shot_id or shot_id in (job.get("continuum_scene_ids") or []))
    ]
    hits.sort(key=lambda job: _num(job.get("created_at") or job.get("done_at")))
    return hits[-1] if hits else None


def regional_plan(
    lib: dict[str, Any],
    shot_id: str,
    jobs: list[dict[str, Any]],
    *,
    second_level: bool = False,
) -> dict[str, Any]:
    shots = [item for item in (lib.get("shots") or []) if isinstance(item, dict)]
    shot = next((item for item in shots if str(item.get("id") or "") == shot_id), None)
    if not shot:
        raise ValueError("Scene not found")
    job = covering_job(shot_id, jobs)
    job_ids = [str(item) for item in ((job or {}).get("continuum_scene_ids") or []) if str(item)]
    if job and shot_id in job_ids and len(job_ids) > 1:
        unit_ids = job_ids
    elif job and (str(job.get("shot_id") or "") == shot_id or shot_id in job_ids) and str(shot.get("mode") or "") != "continue":
        unit_ids = job_ids or [shot_id]
    else:
        unit_ids = _continuum_unit(shots, shot_id)
    index = next((i for i, item in enumerate(shots) if str(item.get("id") or "") == shot_id), -1)
    last_unit = unit_ids[-1] if unit_ids else shot_id
    last_index = next((i for i, item in enumerate(shots) if str(item.get("id") or "") == last_unit), index)
    dependents = []
    for later in shots[last_index + 1:]:
        if later.get("enabled") is False:
            continue
        if str(later.get("mode") or "") == "continue":
            dependents.append(str(later.get("id") or ""))
        else:
            break
    previous = None
    root_index = next((i for i, item in enumerate(shots) if str(item.get("id") or "") == (unit_ids[0] if unit_ids else shot_id)), index)
    if root_index > 0:
        previous = next((item for item in reversed(shots[:root_index]) if str(item.get("text") or "").strip()), None)
    return {
        "shot_id": shot_id,
        "unit": "continuum" if len(unit_ids) > 1 else "shot",
        "unit_ids": unit_ids,
        "job_id": str((job or {}).get("id") or ""),
        "previous_id": str((previous or {}).get("id") or ""),
        "dependents": dependents,
        "keep_previous": True,
        "keep_next_continuity": True,
        "second_level_supported": bool(second_level),
        "second_level_requested": False,
        "requires_confirm": True,
        "queued": False,
        "message": (
            "Regenerate the whole Continuum unit. Second-level replacement is not supported."
            if len(unit_ids) > 1
            else "Regenerate this scene only. Second-level replacement is not supported."
        ),
    }


def confirm_regional(plan: dict[str, Any], *, confirm: bool, start: Any = None, end: Any = None) -> dict[str, Any]:
    out = dict(plan)
    if start is not None or end is not None:
        if not plan.get("second_level_supported"):
            raise ValueError("Second-level regeneration is not supported for this model")
        out["second_level_requested"] = True
        out["start"] = _num(start)
        out["end"] = _num(end, out["start"])
    if not confirm:
        out["queued"] = False
        out["requires_confirm"] = True
        return out
    out["requires_confirm"] = False
    out["queued"] = False
    out["approved_to_queue"] = True
    return out


def _dialogue_bits(shot: dict[str, Any]) -> list[str]:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    bits = []
    dialogue = str(structured.get("dialogue") or "").strip()
    if dialogue:
        bits.append(dialogue)
    text = str(shot.get("text") or "")
    if "<d>" in text.lower():
        bits.append("tagged")
    return bits


def quality_review(
    lib: dict[str, Any],
    jobs: list[dict[str, Any]] | None = None,
    *,
    refs_dir: Path | None = None,
) -> dict[str, Any]:
    from . import director_phase2, film_rules

    original_shots = {
        str(item.get("id") or ""): item
        for item in (lib.get("shots") or [])
        if isinstance(item, dict)
    }
    working = deepcopy(lib)
    film_rules.apply(working, refs_dir=refs_dir)
    issues: list[dict[str, Any]] = []
    shots = [item for item in (working.get("shots") or []) if isinstance(item, dict)]
    default_duration = int(working.get("duration") or 5)
    seen: set[tuple[str, str]] = set()

    for shot in shots:
        refs = film_rules.references_for_shot(shot, working, refs_dir)
        for ref in refs:
            for file in ref.get("missing") or []:
                issues.append({
                    "kind": "missing_reference",
                    "shot_id": shot.get("id"),
                    "detail": f"{ref.get('name')}: {file}",
                })
        if director_phase2.phase2_active(working):
            for row in director_phase2.shot_reference_rows(shot, working):
                file = str(row.get("file") or "")
                if not file:
                    issues.append({
                        "kind": "missing_reference",
                        "shot_id": shot.get("id"),
                        "detail": f"{row.get('name')} / {row.get('role')}",
                    })
                elif refs_dir is not None and not (Path(refs_dir) / Path(file).name).is_file() and not Path(file).is_file():
                    issues.append({
                        "kind": "missing_reference",
                        "shot_id": shot.get("id"),
                        "detail": f"{row.get('name')} / {row.get('role')}: {file}",
                    })

    states = {row["id"]: row for row in film_rules.compute_states(working)}
    previous = None
    for shot in shots:
        if shot.get("enabled") is False:
            continue
        row = states.get(str(shot.get("id") or ""))
        original = original_shots.get(str(shot.get("id") or "")) or {}
        stored = original.get("entry_state") if isinstance(original.get("entry_state"), dict) else None
        if stored and row and stored != row.get("entry_state"):
            issues.append({
                "kind": "state_mismatch",
                "shot_id": shot.get("id"),
                "detail": "Stored entry state does not match the computed continuity state",
            })
        if previous and str(shot.get("mode") or "") == "continue" and row:
            prev_row = states.get(str(previous.get("id") or ""))
            if prev_row and row.get("entry_state") != prev_row.get("exit_state"):
                issues.append({
                    "kind": "state_mismatch",
                    "shot_id": shot.get("id"),
                    "detail": "Continue scene does not carry the previous exit state",
                })
        previous = shot

    jobs = jobs or []
    for shot in shots:
        if shot.get("enabled") is False or not str(shot.get("text") or "").strip():
            continue
        expected = film_rules._shot_duration(shot, default_duration) if hasattr(film_rules, "_shot_duration") else default_duration
        job = covering_job(str(shot.get("id") or ""), jobs)
        if not job:
            continue
        planned = _num(job.get("planned_duration") or job.get("duration"), 0)
        scenes = [str(item) for item in (job.get("continuum_scene_ids") or [])]
        if scenes:
            total = 0.0
            for sid in scenes:
                match = next((item for item in shots if str(item.get("id") or "") == sid), None)
                total += film_rules._shot_duration(match or {}, default_duration) if match and hasattr(film_rules, "_shot_duration") else default_duration
            key = ("duration_mismatch", str(job.get("id") or ""))
            if planned and abs(planned - total) > 0.6 and key not in seen:
                seen.add(key)
                issues.append({
                    "kind": "duration_mismatch",
                    "shot_id": shot.get("id"),
                    "detail": f"Continuum duration {planned:g}s does not match section total {total:g}s",
                })
            if str(shot.get("mode") or "") == "continue":
                index = next((i for i, item in enumerate(shots) if item.get("id") == shot.get("id")), 0)
                prev = next((item for item in reversed(shots[:index]) if str(item.get("text") or "").strip()), None)
                if prev and str(prev.get("id") or "") not in scenes:
                    issues.append({
                        "kind": "continuum_mismatch",
                        "shot_id": shot.get("id"),
                        "detail": "Continue scene is not in the same Continuum unit as the previous scene",
                    })
        elif planned and abs(planned - float(expected)) > 0.6:
            issues.append({
                "kind": "duration_mismatch",
                "shot_id": shot.get("id"),
                "detail": f"Clip duration {planned:g}s does not match scene duration {expected:g}s",
            })

    silent = str((working.get("audio") or {}).get("mode") or "") == "silent"
    for shot in shots:
        structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
        dialogue = str(structured.get("dialogue") or "").strip()
        text = str(shot.get("text") or "")
        prompt = str(shot.get("production_prompt") or text)
        if silent and (dialogue or "<d>" in text.lower()):
            issues.append({
                "kind": "dialogue_conflict",
                "shot_id": shot.get("id"),
                "detail": "Silent film still contains dialogue",
            })
        if dialogue and dialogue not in text:
            issues.append({
                "kind": "dialogue_conflict",
                "shot_id": shot.get("id"),
                "detail": "Structured dialogue is missing from the scene text",
            })
        if "NO DIALOGUE" in prompt and (dialogue or "<d>" in text.lower()):
            issues.append({
                "kind": "prompt_conflict",
                "shot_id": shot.get("id"),
                "detail": "Prompt forbids dialogue while the scene still has spoken lines",
            })

    from . import physical_choreography
    checks = physical_choreography.validate_library(working, film_rules.compute_states(working))
    for item in checks["errors"] + checks["warnings"]:
        issues.append({
            "kind": "physical_error" if item.get("level") == "error" else "physical_warning",
            "shot_id": item.get("shot_id"),
            "second": item.get("second"),
            "detail": item.get("detail"),
        })

    visual = [
        {"id": key, "label": label, "status": "not_run", "detail": "Visual analysis was not performed"}
        for key, label in VISUAL_CHECKS
    ]
    return {
        "issues": issues,
        "visual_checks": visual,
        "visual_analysis_ran": False,
        "notes": len(clean_notes(working.get("director_notes"))),
    }
