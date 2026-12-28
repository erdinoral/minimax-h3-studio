"""Shared Director scope: narrative cuts, queue jobs, camera copies, take plans.

Story cuts and production jobs are different. A Continuum group can hold several
sections in one file. UI and backend both call these helpers so a linked card
and a queued job describe the same span.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from . import continuum

LIBRARY = Path(__file__).resolve().parents[1] / "static" / "prompt-library.json"

FRAMINGS = (
    {
        "id": "close_up",
        "label": "close-up",
        "label_tr": "yakın plan",
        "camera": (
            "close three-quarter with a longer-lens feel, eyes sharp, background soft, "
            "camera a little beside the nose, subject on the left third"
        ),
        "example": "Yüz ve karar anı okunur; eller kadrajda kalmalıysa bu ölçeği seçme.",
        "example_en": "The face and decision read clearly. Skip this scale if both hands must stay visible.",
    },
    {
        "id": "over_shoulder",
        "label": "over-shoulder",
        "label_tr": "omuz üstü",
        "camera": (
            "over the near shoulder, the far face readable across the frame, shallow depth, "
            "camera close but not in a flat profile"
        ),
        "example": "Öndeki omuz ilişkiyi kurar; karşı yüz okunur.",
        "example_en": "The near shoulder sets the relationship; the far face stays readable.",
    },
    {
        "id": "low_three_quarter",
        "label": "low three-quarter",
        "label_tr": "alçak üç çeyrek",
        "camera": (
            "low three-quarter at chest height, looking slightly up, space visible behind the subject, "
            "never square to a wall"
        ),
        "example": "Kamera göğüs hizasının biraz altında, üç çeyrek bakış.",
        "example_en": "Camera sits just below chest height on a three-quarter view.",
    },
    {
        "id": "overhead",
        "label": "overhead",
        "label_tr": "tepeden görünüm",
        "camera": (
            "gentle high angle looking along the room, subject off-center, the floor and nearby props giving depth"
        ),
        "example": "Mekân düzeni ve yerdeki nesneler görünür; yüz ifadesi ikinci planda kalabilir.",
        "example_en": "Room layout and floor props stay visible; facial detail may recede.",
    },
)

MOVEMENTS = (
    {
        "id": "static",
        "library_id": "camera-static",
        "label": "static",
        "label_tr": "sabit",
        "movement": "static",
        "camera": "The camera holds a static shot from a fixed tripod. Framing stays identical.",
        "example": "Kamera yerinden oynamaz; hareketi oyuncu sağlar.",
        "example_en": "The camera stays put; the actor supplies the motion.",
    },
    {
        "id": "push_in",
        "library_id": "camera-push-in",
        "label": "slow push-in",
        "label_tr": "yavaş yaklaşma",
        "movement": "push in",
        "camera": "The camera pushes in slowly toward the subject, physically advancing at a fixed focal length.",
        "example": "Tek baskın hareket: yavaş fiziksel yaklaşma.",
        "example_en": "One dominant move: a slow physical push-in.",
    },
    {
        "id": "follow",
        "library_id": "camera-tracking",
        "label": "follow",
        "label_tr": "takip",
        "movement": "tracking",
        "camera": "The camera tracks the moving subject in parallel at matching speed and steady distance.",
        "example": "Kamera özneyi sabit mesafeden izler.",
        "example_en": "The camera follows at a steady distance.",
    },
)

CAMERA_MARKERS = re.compile(
    r"(camera|kamera|close-up|yakın plan|over[- ]shoulder|omuz üstü|three-quarter|"
    r"overhead|tepeden|push(?:es)? in|dolly|tracking|static shot|locked[- ]off)",
    re.I,
)
BEAT_CAMERA = re.compile(r"(Camera:\s*)([^.]*)(\.?)", re.I)


def chapter_key(shot: dict[str, Any] | None) -> str:
    return str((shot or {}).get("chapter") or "").strip() or "Bölüm 1"


def shot_seconds(shot: dict[str, Any] | None, default: float = 5) -> float:
    try:
        own = float((shot or {}).get("durationSec") or (shot or {}).get("duration") or 0)
    except (TypeError, ValueError):
        own = 0
    if own > 0:
        return own
    try:
        return max(1.0, float(default or 5))
    except (TypeError, ValueError):
        return 5.0


def narrative_groups(shots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Continue chains. Independent cuts stay separate cards."""
    groups: list[dict[str, Any]] = []
    for shot in shots or []:
        if not isinstance(shot, dict):
            continue
        previous = groups[-1] if groups else None
        if (
            not previous
            or str(shot.get("mode") or "") != "continue"
            or chapter_key(shot) != chapter_key(previous["shots"][0])
        ):
            groups.append({"root": None if shot.get("mode") == "continue" else shot.get("id"), "shots": [shot]})
        else:
            previous["shots"].append(shot)
    return groups


def queue_pack(quality: Any = "736", native_tail_ready: bool = False, max_chunks: int = 16) -> int:
    """Same host-memory cap the Director queue uses when the native tail is loaded."""
    chunks = max(1, int(max_chunks or 16))
    if not native_tail_ready:
        return chunks
    try:
        level = int(str(quality or "736"))
    except (TypeError, ValueError):
        level = 736
    return min(chunks, 1 if level >= 736 else 2)


def job_groups(
    shots: list[dict[str, Any]],
    *,
    grouping: str = "cuts",
    pack: int = 16,
) -> list[list[dict[str, Any]]]:
    """Queue scope from continuum.director_takes, including empty-text drafts."""
    rows = [shot for shot in shots or [] if isinstance(shot, dict)]
    if not rows:
        return []
    prompts = [str(shot.get("text") or "").strip() or "." for shot in rows]
    grouped = continuum.director_takes(rows, prompts, pack=max(1, int(pack or 16)), grouping=grouping or "cuts")
    return [list(chunk) for chunk, _texts in grouped]


def _ids(shots: list[dict[str, Any]]) -> list[str]:
    return [str(shot.get("id") or "") for shot in shots if str(shot.get("id") or "")]


def covering_job(shot_id: str, jobs: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    hits = []
    for job in jobs or []:
        if str(job.get("status") or "") not in ("done", "queued", "running", "processing", "uploading"):
            continue
        ids = [str(item) for item in (job.get("continuum_scene_ids") or [])]
        if str(job.get("shot_id") or "") == shot_id or shot_id in ids:
            hits.append(job)
    hits.sort(key=lambda job: float(job.get("created_at") or job.get("done_at") or 0))
    done = [job for job in hits if str(job.get("status") or "") == "done"]
    return (done or hits)[-1] if (done or hits) else None


def scope_for_shot(
    lib: dict[str, Any],
    shot_id: str,
    jobs: list[dict[str, Any]] | None = None,
    *,
    grouping: str | None = None,
    pack: int = 16,
    quality: str = "",
    native_tail_ready: bool = False,
) -> dict[str, Any]:
    shots = [item for item in (lib.get("shots") or []) if isinstance(item, dict)]
    grouping = grouping or str(lib.get("continuum_grouping") or "cuts")
    pack = queue_pack(quality or lib.get("quality") or "736", native_tail_ready, pack)
    narrative = next((group["shots"] for group in narrative_groups(shots) if shot_id in _ids(group["shots"])), [])
    planned = next((group for group in job_groups(shots, grouping=grouping, pack=pack) if shot_id in _ids(group)), [])
    selected_id = str(next((item.get("selected_job") or "" for item in shots if str(item.get("id") or "") == shot_id), "") or "")
    selected_job = next((item for item in jobs or [] if str(item.get("id") or "") == selected_id), None)
    selected_ids = [str(item) for item in ((selected_job or {}).get("continuum_scene_ids") or []) if str(item)]
    if selected_job and (str(selected_job.get("shot_id") or "") == shot_id or shot_id in selected_ids):
        job = selected_job
    else:
        job = covering_job(shot_id, jobs)
    job_ids = [str(item) for item in ((job or {}).get("continuum_scene_ids") or []) if str(item)]
    if job and shot_id in job_ids and len(job_ids) > 1:
        queue_ids = job_ids
    elif job and str(job.get("shot_id") or "") == shot_id and not job_ids:
        queue_ids = [shot_id]
    else:
        queue_ids = _ids(planned) or [shot_id]
    last = queue_ids[-1] if queue_ids else shot_id
    last_index = next((i for i, item in enumerate(shots) if str(item.get("id") or "") == last), -1)
    dependents = []
    for later in shots[last_index + 1:]:
        if later.get("enabled") is False:
            continue
        if str(later.get("mode") or "") == "continue":
            dependents.append(str(later.get("id") or ""))
        else:
            break
    numbers = {str(item.get("id") or ""): index + 1 for index, item in enumerate(shots)}
    seconds = sum(shot_seconds(item, lib.get("duration") or 5) for item in shots if str(item.get("id") or "") in set(queue_ids))
    return {
        "shot_id": shot_id,
        "grouping": grouping,
        "narrative_ids": _ids(narrative) or [shot_id],
        "narrative_kind": "linked" if len(narrative) > 1 else "single",
        "job_ids": queue_ids,
        "job_numbers": [numbers.get(item) for item in queue_ids],
        "job_seconds": seconds,
        "job_id": str((job or {}).get("id") or ""),
        "dependents": dependents,
        "target_number": numbers.get(shot_id),
    }


def export_sources(lib: dict[str, Any], jobs: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """One selected source per queue job, in film order. Never export the same file twice."""
    shots = [item for item in (lib.get("shots") or []) if isinstance(item, dict)]
    by_id = {str(job.get("id") or ""): job for job in jobs or [] if job.get("id")}
    sources = []
    seen: set[str] = set()
    for shot in shots:
        selected = str(shot.get("selected_job") or "")
        job = by_id.get(selected) if selected else None
        if not job:
            job = covering_job(str(shot.get("id") or ""), jobs)
        if not job or str(job.get("status") or "done") != "done":
            continue
        job_id = str(job.get("id") or "")
        if not job_id or job_id in seen:
            continue
        seen.add(job_id)
        sources.append(job)
    return sources


def _library_prompt(library_id: str) -> str:
    try:
        rows = json.loads(LIBRARY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    for row in rows if isinstance(rows, list) else []:
        if str(row.get("id") or "") == library_id:
            return str(row.get("prompt") or "")
    return ""


def camera_catalog() -> dict[str, Any]:
    movements = []
    for item in MOVEMENTS:
        library = _library_prompt(item["library_id"])
        movements.append({**item, "library_prompt": library, "reused": bool(library)})
    return {"framings": [dict(item) for item in FRAMINGS], "movements": movements}


def _find(rows: tuple[dict[str, Any], ...], key: str) -> dict[str, Any] | None:
    wanted = str(key or "").strip()
    return next((dict(item) for item in rows if item["id"] == wanted), None)


def compose_camera(framing_id: str, movement_id: str) -> dict[str, Any]:
    framing = _find(FRAMINGS, framing_id) or dict(FRAMINGS[1])
    movement = _find(MOVEMENTS, movement_id) or dict(MOVEMENTS[0])
    camera = framing["camera"] + ". " + movement["camera"]
    return {
        "id": framing["id"] + "+" + movement["id"],
        "framing_id": framing["id"],
        "movement_id": movement["id"],
        "library_id": movement.get("library_id") or "",
        "label": framing["label"] + " · " + movement["label"],
        "label_tr": framing["label_tr"] + " · " + movement["label_tr"],
        "camera": camera,
        "camera_movement": movement["movement"],
        "example": framing["example"],
        "example_en": framing["example_en"],
    }


def camera_conflicts(shot: dict[str, Any], camera: str) -> list[str]:
    text = str(shot.get("text") or "")
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    beats = str(structured.get("beats") or "")
    blob = text + "\n" + beats + "\n" + str(structured.get("camera") or "")
    if not CAMERA_MARKERS.search(blob):
        return []
    current = str(structured.get("camera") or "").strip()
    conflicts = []
    if current and current.casefold() not in camera.casefold() and camera.casefold() not in current.casefold():
        conflicts.append(current)
    if CAMERA_MARKERS.search(text) and not structured.get("camera") and not BEAT_CAMERA.search(beats):
        conflicts.append(text.strip()[:240])
    return conflicts


def rewrite_camera_text(text: str, camera: str, old_camera: str = "") -> tuple[str, bool]:
    """Replace known camera lines on a copy. Unparsed free text stays a conflict."""
    source = str(text or "")
    camera = str(camera or "").strip()
    rewritten = source
    if old_camera and old_camera in rewritten:
        rewritten = rewritten.replace(old_camera, camera)
    if BEAT_CAMERA.search(rewritten):
        rewritten = BEAT_CAMERA.sub(lambda match: match.group(1) + camera + (match.group(3) or "."), rewritten)
    leftover = []
    for line in rewritten.splitlines():
        if CAMERA_MARKERS.search(line) and camera.casefold() not in line.casefold():
            leftover.append(line)
    unresolved = bool(leftover)
    if camera and camera not in rewritten and not unresolved:
        rewritten = (rewritten.rstrip() + "\nCamera: " + camera).strip()
    return rewritten, unresolved


def apply_camera(shot: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """Change camera on a shot copy. Source records stay untouched."""
    copied = copy.deepcopy(shot)
    structured = dict(copied.get("structured") or {})
    camera = str(plan.get("camera") or "")
    old = str((shot.get("structured") or {}).get("camera") or "").strip()
    structured["camera"] = camera
    structured["camera_framing"] = str(plan.get("label") or "")
    structured["camera_movement"] = str(plan.get("camera_movement") or structured.get("camera_movement") or "")
    beats = str(structured.get("beats") or "")
    if beats and BEAT_CAMERA.search(beats):
        structured["beats"] = BEAT_CAMERA.sub(lambda match: match.group(1) + camera + (match.group(3) or "."), beats)
    copied["structured"] = structured
    copied["take_camera"] = camera
    copied["take_camera_id"] = str(plan.get("id") or "")
    copied["take_camera_lock"] = True
    rewritten, unresolved = rewrite_camera_text(str(copied.get("text") or ""), camera, old)
    copied["text"] = rewritten
    copied["take_camera_conflict"] = unresolved
    return copied


def next_take_index(shot: dict[str, Any], jobs: list[dict[str, Any]] | None) -> int:
    highest = 0
    covered = 0
    sid = str(shot.get("id") or "")
    seen: set[str] = set()
    for job in jobs or []:
        ids = [str(item) for item in (job.get("continuum_scene_ids") or [])]
        job_id = str(job.get("id") or "")
        if not job_id or job_id in seen:
            continue
        if str(job.get("shot_id") or "") != sid and sid not in ids:
            continue
        seen.add(job_id)
        covered += 1
        try:
            highest = max(highest, int(job.get("take_index") or 0))
        except (TypeError, ValueError):
            continue
    return max(highest, covered) + 1


def plan_new_take(
    lib: dict[str, Any],
    shot_id: str,
    jobs: list[dict[str, Any]] | None = None,
    *,
    mode: str = "same_angle",
    framing_id: str = "",
    movement_id: str = "",
    count: int = 1,
    quality: str = "",
    grouping: str | None = None,
    vary_seed: bool = False,
    pack: int = 16,
    native_tail_ready: bool = False,
    resolved_text: str = "",
) -> dict[str, Any]:
    shots = [item for item in (lib.get("shots") or []) if isinstance(item, dict)]
    shot = next((item for item in shots if str(item.get("id") or "") == shot_id), None)
    if not shot:
        raise ValueError("Scene not found")
    count = max(1, min(3, int(count or 1)))
    mode = mode if mode in ("same_angle", "camera", "director", "seed_scan") else "same_angle"
    scope = scope_for_shot(
        lib, shot_id, jobs, grouping=grouping, pack=pack,
        quality=quality or str(lib.get("quality") or ""), native_tail_ready=native_tail_ready,
    )
    source = covering_job(shot_id, jobs)
    seed = source.get("seed") if source and source.get("seed") is not None else lib.get("seed")
    try:
        seed = int(seed)
    except (TypeError, ValueError):
        seed = 1
    scan_base = None
    scan = []
    if mode == "seed_scan":
        from . import director_phase2
        stored = None
        if source and source.get("take_scan_base") is not None:
            stored = source.get("take_scan_base")
        elif lib.get("seed_scan_base") is not None:
            stored = lib.get("seed_scan_base")
        scan_base = director_phase2.resolve_scan_base(seed, stored=stored)
        scan = director_phase2.scan_seeds(scan_base, count)
        seed = scan_base
    camera_plan = None
    if mode == "camera":
        camera_plan = compose_camera(framing_id or "over_shoulder", movement_id or "static")
    elif mode == "director":
        from .physical_choreography import DIRECTOR_VARIATIONS
        chosen = DIRECTOR_VARIATIONS[(next_take_index(shot, jobs) - 1) % len(DIRECTOR_VARIATIONS)]
        camera_plan = {"id": chosen["id"], "camera": chosen["camera"], "label": chosen["label"], "camera_movement": ""}
    copies = []
    unit = [item for item in shots if str(item.get("id") or "") in set(scope["job_ids"])]
    for item in unit:
        if camera_plan and str(item.get("id") or "") == shot_id:
            copies.append(apply_camera(item, camera_plan))
        else:
            copied = copy.deepcopy(item)
            if mode in ("same_angle", "seed_scan"):
                copied["take_camera"] = str((item.get("structured") or {}).get("camera") or "")
                copied["take_camera_id"] = str(item.get("take_camera_id") or "")
            copies.append(copied)
    target_copy = next((item for item in copies if str(item.get("id") or "") == shot_id), None)
    if resolved_text and target_copy is not None:
        target_copy["text"] = str(resolved_text)
        target_copy["take_camera_conflict"] = False
    conflicts = []
    if mode == "camera" and target_copy is not None and not resolved_text:
        if target_copy.get("take_camera_conflict"):
            conflicts = camera_conflicts(shot, str((camera_plan or {}).get("camera") or "")) or [str(shot.get("text") or "")[:240]]
    numbers = scope.get("job_numbers") or []
    target = scope.get("target_number")
    job_seconds = int(scope["job_seconds"])
    if len(scope["job_ids"]) > 1:
        span = f"{numbers[0]}–{numbers[-1]}" if numbers and numbers[0] and numbers[-1] else "bağlı grup"
        summary = (
            f"{target}. çekimin açısı değişecek. {span} birlikte {job_seconds} sn üretilecek."
            if mode == "camera"
            else f"{span} birlikte {job_seconds} sn üretilecek."
        )
    else:
        summary = (
            f"{target}. çekimin açısı değişecek. {job_seconds} sn üretilecek."
            if mode == "camera"
            else f"{target}. çekim {job_seconds} sn üretilecek."
        )
    if mode == "seed_scan":
        summary = (
            f"{count} aday, her biri ayrı {job_seconds} sn iş. "
            f"Kurgu süresi {job_seconds} sn kalır. Seed: " + ", ".join(str(item) for item in scan) + "."
        )
    plan = {
        "shot_id": shot_id,
        "mode": mode,
        "count": count,
        "seed": seed,
        "vary_seed": (mode == "same_angle" or bool(vary_seed)) and mode != "seed_scan",
        "quality": quality or str(lib.get("quality") or ""),
        "camera": camera_plan,
        "copies": copies,
        "scope": scope,
        "summary": summary,
        "conflicts": conflicts,
        "source_job": str((source or {}).get("id") or ""),
        "keep_selection": True,
        "auto_select": False,
        "motion_promise": False,
        "dependents": list(scope.get("dependents") or []),
        "edit_seconds": job_seconds,
    }
    if mode == "seed_scan":
        plan["scan_seeds"] = scan
        plan["scan_base"] = scan_base
        plan["job_count"] = count
    return plan


def card_label(
    shots: list[dict[str, Any]],
    group: list[dict[str, Any]],
    *,
    lang: str = "tr",
    default_duration: float = 5,
) -> str:
    numbers = []
    lookup = {str(item.get("id") or ""): index + 1 for index, item in enumerate(shots)}
    for item in group:
        numbers.append(lookup.get(str(item.get("id") or ""), 0))
    numbers = [n for n in numbers if n]
    span = f"{numbers[0]:02d}" if len(numbers) == 1 else f"{numbers[0]:02d}–{numbers[-1]:02d}"
    title = str((group[0].get("structured") or {}).get("title") or group[0].get("scene") or group[0].get("title") or "").strip()
    if not title:
        text = str(group[0].get("text") or "").strip().splitlines()[0] if str(group[0].get("text") or "").strip() else ""
        title = text[:28] or ("Scene" if lang != "tr" else "Sahne")
    seconds = int(sum(shot_seconds(item, default_duration) for item in group))
    if len(group) > 1:
        kind = "Linked take" if lang != "tr" else "Bağlı çekim"
    else:
        kind = "Single scene" if lang != "tr" else "Tek sahne"
    unit = "s" if lang != "tr" else "sn"
    return f"{span} · {title} · {seconds} {unit} · {kind}"
