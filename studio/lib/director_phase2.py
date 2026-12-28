"""Director Phase 2: reference pack, numbered sheet, pilot gate, take count.

Planning and gates do not queue GPU work by themselves. Old films without
these fields keep take count 1, separate references, and no pilot hold.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

CHARACTER_ROLES = (
    ("front_full", "full-body identity and proportions; not a filmed frame"),
    ("face_front", "front face identity lock; ignore pose and background"),
    ("face_45", "three-quarter face identity lock; ignore pose and background"),
    ("face_profile", "profile face identity lock; ignore pose and background"),
    ("costume", "wardrobe materials and cut only; face comes from the identity views"),
    ("accessory", "prop or accessory shape only; not a filmed frame"),
)
LOCATION_ROLES = (
    ("location", "place geometry and materials; empty of people"),
    ("light", "lighting direction and colour only; not a filmed frame"),
)
TAKE_MIN = 1
TAKE_MAX = 3
PILOT_SECONDS = (5, 10, 15, 20, 30, 45, 60)
SEED_MAX = 2147483646
SCAN_STEP = 1000


def clean_take_count(value: Any) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        count = 1
    return max(TAKE_MIN, min(TAKE_MAX, count or 1))


def clean_take_mode(value: Any) -> str:
    return "director" if str(value or "").strip().lower() == "director" else "seed"


def take_seed(base: int, take_index: int, mode: str, vary_seed: bool = False) -> int:
    seed = int(base) if int(base) >= 0 else 1
    if mode == "director" and not vary_seed:
        return seed
    if take_index <= 1:
        return seed
    return (seed + (take_index - 1) * 10007) % 2147483646


def resolve_scan_base(seed: Any, stored: Any = None) -> int:
    """Resolve a scan base once. A stored value wins; random is never redrawn."""
    if stored is not None and str(stored).strip() != "":
        try:
            value = int(stored)
        except (TypeError, ValueError) as exc:
            raise ValueError("Stored scan seed is not an integer") from exc
        if value < 0 or value > SEED_MAX:
            raise ValueError("Stored scan seed is outside the allowed range")
        return value
    try:
        value = int(seed)
    except (TypeError, ValueError):
        value = -1
    if value >= 0:
        if value > SEED_MAX:
            raise ValueError("Seed is outside the allowed range")
        return value
    import random
    return random.randint(0, SEED_MAX - (SCAN_STEP * 2))


def scan_seeds(base: int, count: int = 3) -> list[int]:
    """Seed Hunter calculators: S, S+1000, S+2000. Overflow is an error."""
    start = int(base)
    n = max(1, min(TAKE_MAX, int(count or 1)))
    seeds = []
    for index in range(n):
        value = start + (index * SCAN_STEP)
        if value < 0 or value > SEED_MAX:
            raise ValueError("Seed scan exceeds the allowed range")
        seeds.append(value)
    return seeds


def variation_shots(
    shots: list[dict[str, Any]],
    take_index: int,
    mode: str,
    *,
    camera_plan: dict[str, Any] | None = None,
    target_id: str | None = None,
) -> list[dict[str, Any]]:
    from copy import deepcopy
    from .physical_choreography import DIRECTOR_VARIATIONS
    copies = deepcopy(shots)
    plan = camera_plan
    if plan is None and mode == "director":
        plan = DIRECTOR_VARIATIONS[(max(1, take_index) - 1) % len(DIRECTOR_VARIATIONS)]
    if not plan:
        return copies
    for shot in copies:
        if target_id and str(shot.get("id") or "") != str(target_id):
            continue
        if shot.get("take_camera_lock") and not camera_plan:
            continue
        structured = dict(shot.get("structured") or {})
        structured["camera"] = plan["camera"]
        if plan.get("camera_movement"):
            structured["camera_movement"] = plan["camera_movement"]
        shot["structured"] = structured
        shot["take_camera"] = plan["camera"]
        shot["take_camera_id"] = plan.get("id") or ""
        if camera_plan:
            shot["take_camera_lock"] = True
    return copies


def preview_take_alternatives(shots: list[dict[str, Any]], lib: dict[str, Any], take_count: int, mode: str, seed: int, vary_seed: bool = False) -> list[dict[str, Any]]:
    from .director_identity import prompt_for_shot
    rows = []
    for take_index in range(1, clean_take_count(take_count) + 1):
        copies = variation_shots(shots, take_index, mode)
        prompts = []
        for shot in copies:
            try:
                prompts.append(prompt_for_shot(shot, lib, silent=str((lib.get("audio") or {}).get("mode") or "") == "silent"))
            except Exception:
                prompts.append(str(shot.get("text") or ""))
        camera = ""
        if mode == "director":
            camera = str((copies[0].get("structured") or {}).get("camera") or "")
        elif copies:
            camera = str((copies[0].get("structured") or {}).get("camera") or "")
        rows.append({
            "take_index": take_index,
            "take_mode": mode,
            "seed": take_seed(seed, take_index, mode, vary_seed),
            "camera": camera,
            "prompts": prompts,
            "differences": "camera plan" if mode == "director" and take_index > 1 else ("seed" if take_index > 1 else "source"),
        })
    return rows


def clean_reference_mode(value: Any) -> str:
    return "sheet" if str(value or "").strip().lower() == "sheet" else "separate"


def clean_pilot(raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    try:
        seconds = int(src.get("seconds") or 0)
    except (TypeError, ValueError):
        seconds = 0
    if seconds and seconds not in PILOT_SECONDS:
        seconds = min(PILOT_SECONDS, key=lambda item: abs(item - seconds))
    status = str(src.get("status") or "idle").strip().lower()
    if status not in ("idle", "running", "awaiting_approval", "approved"):
        status = "idle"
    if not seconds:
        status = "idle"
    return {
        "seconds": seconds,
        "status": status,
        "approved": bool(src.get("approved")) or status == "approved",
    }


def clean_director_refs(raw: Any) -> list[dict[str, str]]:
    rows = raw if isinstance(raw, list) else []
    out = []
    seen = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or item.get("view_role") or "").strip()
        file = str(item.get("file") or item.get("image") or "").strip()
        if not role or role in seen:
            continue
        seen.add(role)
        out.append({
            "role": role,
            "file": Path(file).name if file else "",
            "reference_role": str(item.get("reference_role") or role).strip(),
        })
    return out


def phase2_active(lib: dict[str, Any]) -> bool:
    if lib.get("director_refs_enabled"):
        return True
    if clean_reference_mode(lib.get("reference_mode")) == "sheet":
        return True
    for group in ("characters", "creatures", "vehicles", "locations"):
        for asset in lib.get(group) or []:
            if isinstance(asset, dict) and asset.get("director_refs"):
                return True
    return False


def apply_film_fields(lib: dict[str, Any]) -> dict[str, Any]:
    lib["take_count"] = clean_take_count(lib.get("take_count"))
    lib["take_mode"] = clean_take_mode(lib.get("take_mode"))
    lib["take_vary_seed"] = bool(lib.get("take_vary_seed"))
    lib["reference_mode"] = clean_reference_mode(lib.get("reference_mode"))
    lib["pilot"] = clean_pilot(lib.get("pilot"))
    lib["director_refs_enabled"] = bool(lib.get("director_refs_enabled"))
    for group in ("characters", "creatures", "vehicles", "locations"):
        for asset in lib.get(group) or []:
            if isinstance(asset, dict) and "director_refs" in asset:
                asset["director_refs"] = clean_director_refs(asset.get("director_refs"))
    return lib


def _notes(asset: dict[str, Any]) -> str:
    return str(asset.get("notes") or asset.get("name") or "").strip()


def reference_jobs_for_asset(asset: dict[str, Any], kind: str, *, style: str = "") -> list[dict[str, str]]:
    """H3 Image prompts for the director reference pack. Does not queue."""
    name = str(asset.get("name") or kind).strip() or kind
    notes = _notes(asset)
    look = f" Visual craft: {style}." if style else ""
    face_lock = (
        "IDENTITY LOCK: keep the same face as the approved identity still — "
        "same eyes, nose, mouth, age, skin and hair. Do not invent a new face. "
    )
    jobs = []
    if kind in ("character", "creature"):
        prompts = {
            "front_full": (
                f"Locked full-body production still of {name}. Front standing pose, head to toe, "
                f"seamless grey studio, no text, no collage. Appearance: {notes}.{look}"
            ),
            "face_front": (
                f"Front face portrait of {name}, head and shoulders, eyes readable, grey studio, no text. "
                f"{face_lock}Appearance: {notes}.{look}"
            ),
            "face_45": (
                f"45-degree three-quarter face portrait of {name}, head and shoulders, grey studio, no text. "
                f"{face_lock}Appearance: {notes}.{look}"
            ),
            "face_profile": (
                f"Exact profile portrait of {name}, head and shoulders, grey studio, no text. "
                f"{face_lock}Appearance: {notes}.{look}"
            ),
            "costume": (
                f"Costume reference for {name}: the clothing only, front view, no new face, grey studio, no text. "
                f"{face_lock}Wardrobe: {notes}.{look}"
            ),
            "accessory": (
                f"Accessory reference for {name}: the named prop or accessory alone on grey, no person required, no text. "
                f"Details: {notes}.{look}"
            ),
        }
        roles = CHARACTER_ROLES
    elif kind == "location":
        prompts = {
            "location": (
                f"Empty location plate of {name}. Wide establishing view, no people, no text. "
                f"Place: {notes}.{look}"
            ),
            "light": (
                f"Lighting reference for {name}: same place, show light direction and colour, no people, no text. "
                f"Place: {notes}.{look}"
            ),
        }
        roles = LOCATION_ROLES
    else:
        return []
    existing = {row["role"]: row for row in clean_director_refs(asset.get("director_refs"))}
    for role, purpose in roles:
        current = existing.get(role) or {}
        jobs.append({
            "asset_id": str(asset.get("id") or ""),
            "name": name,
            "kind": kind,
            "role": role,
            "purpose": purpose,
            "prompt": prompts[role],
            "file": current.get("file") or "",
            "missing": not bool(current.get("file")),
        })
    return jobs


def plan_references(lib: dict[str, Any]) -> dict[str, Any]:
    jobs = []
    for kind, key in (
        ("character", "characters"),
        ("creature", "creatures"),
        ("location", "locations"),
    ):
        for asset in lib.get(key) or []:
            if isinstance(asset, dict) and str(asset.get("name") or "").strip():
                jobs.extend(reference_jobs_for_asset(asset, kind, style=str((lib.get("setup") or {}).get("style") or "")))
    return {
        "enabled": bool(lib.get("director_refs_enabled")),
        "mode": clean_reference_mode(lib.get("reference_mode")),
        "sheet_as_first_frame": False,
        "jobs": jobs,
        "missing": [job for job in jobs if job["missing"]],
    }


def identity_source(asset: dict[str, Any]) -> str:
    refs = {row["role"]: row["file"] for row in clean_director_refs(asset.get("director_refs")) if row.get("file")}
    for role in ("face_front", "face_45", "front_full"):
        if refs.get(role):
            return refs[role]
    return str(asset.get("source_ref") or asset.get("image") or "").strip()


def record_director_ref(asset: dict[str, Any], role: str, file: str) -> dict[str, Any]:
    refs = [row for row in clean_director_refs(asset.get("director_refs")) if row["role"] != role]
    purpose = dict((*CHARACTER_ROLES, *LOCATION_ROLES)).get(role, role)
    refs.append({"role": role, "file": Path(file).name, "reference_role": purpose})
    asset["director_refs"] = refs
    return asset


def _bound_ids(shot: dict[str, Any]) -> set[str]:
    return {
        str(item.get("asset_id") or "")
        for item in (shot.get("bindings") or [])
        if isinstance(item, dict) and item.get("asset_id")
    }


def shot_reference_rows(shot: dict[str, Any], lib: dict[str, Any]) -> list[dict[str, str]]:
    from .film_rules import scene_scope
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    scope = scene_scope(shot, lib)
    visible = {name.casefold() for name in scope.get("visible_names") or []}
    bound = _bound_ids(shot)
    location = str(structured.get("location") or "").strip().casefold()
    rows = []
    for asset in [*(lib.get("characters") or []), *(lib.get("creatures") or [])]:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        aid = str(asset.get("id") or "")
        intentional = bool(bound and aid in bound)
        if bound and aid not in bound:
            continue
        if name.casefold() not in visible and not intentional:
            continue
        refs = clean_director_refs(asset.get("director_refs"))
        if not refs and asset.get("image"):
            refs = [{"role": "front_full", "file": str(asset.get("image")), "reference_role": "identity"}]
        wardrobe_changed = False
        state = (shot.get("entry_state") or {}).get(str(asset.get("id") or "")) or {}
        if isinstance(state, dict) and state.get("wardrobe"):
            wardrobe_changed = True
        for ref in refs:
            role = ref["role"]
            purpose = dict(CHARACTER_ROLES).get(role, role)
            if role.startswith("face") or role == "front_full":
                purpose = "face and body identity; keep this face even if the costume changed"
            if wardrobe_changed and role == "costume":
                purpose = "current wardrobe only; do not replace the face identity"
            rows.append({
                "name": name,
                "role": role,
                "purpose": purpose,
                "file": ref.get("file") or "",
            })
    for asset in lib.get("locations") or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        aid = str(asset.get("id") or "")
        if bound and aid not in bound:
            continue
        if location and name.casefold() != location:
            continue
        if not location and not bound:
            blob = str(shot.get("text") or "")
            if name and name.casefold() not in blob.casefold():
                continue
        refs = clean_director_refs(asset.get("director_refs"))
        if not refs and asset.get("image"):
            refs = [{"role": "location", "file": str(asset.get("image")), "reference_role": "place"}]
        for ref in refs:
            rows.append({
                "name": name,
                "role": ref["role"],
                "purpose": dict(LOCATION_ROLES).get(ref["role"], ref["role"]),
                "file": ref.get("file") or "",
            })
    return rows


def prompt_reference_block(shot: dict[str, Any], lib: dict[str, Any]) -> str:
    if not phase2_active(lib):
        return ""
    rows = shot_reference_rows(shot, lib)
    if not rows:
        return ""
    mode = clean_reference_mode(lib.get("reference_mode"))
    lines = []
    if mode == "sheet":
        lines.append(
            "REFERENCE SHEET: numbered design panels only. Do not open the film on the sheet. "
            "The sheet is not the first frame. After the design lock, the shot is full-frame."
        )
        for index, row in enumerate(rows, 1):
            lines.append(f"PANEL {index}: {row['name']} / {row['role']} — {row['purpose']}.")
    else:
        lines.append("REFERENCES:")
        for row in rows:
            lines.append(f"- {row['name']} as {row['role']}: {row['purpose']}.")
    return "\n".join(lines)


def compose_numbered_sheet(rows: list[dict[str, str]], dest: Path, refs_dir: Path) -> dict[str, Any]:
    """Build a numbered contact sheet from existing stills. Never assigns it as a first frame."""
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise ValueError("Pillow is required to compose a reference sheet") from exc
    panels = []
    for row in rows:
        file = str(row.get("file") or "")
        path = refs_dir / Path(file).name
        if not file or not path.is_file():
            continue
        panels.append((row, path))
    if not panels:
        raise ValueError("No reference stills are available for the sheet")
    tile_w, tile_h = 320, 320
    cols = min(3, len(panels))
    rows_n = (len(panels) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tile_w, rows_n * tile_h), (18, 16, 14))
    draw = ImageDraw.Draw(sheet)
    for index, (row, path) in enumerate(panels):
        with Image.open(path) as image:
            tile = image.convert("RGB")
            tile.thumbnail((tile_w - 16, tile_h - 36))
            x = (index % cols) * tile_w + 8
            y = (index // cols) * tile_h + 24
            sheet.paste(tile, (x, y))
        draw.text(((index % cols) * tile_w + 8, (index // cols) * tile_h + 4), str(index + 1), fill=(245, 240, 232))
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest, "PNG")
    return {
        "file": dest.name,
        "panels": [
            {"panel": index, "name": row["name"], "role": row["role"], "purpose": row["purpose"]}
            for index, (row, _) in enumerate(panels, 1)
        ],
        "first_frame": False,
    }


def _shot_seconds(shot: dict[str, Any], default: int) -> int:
    try:
        return max(1, int(shot.get("durationSec") or shot.get("duration") or default or 5))
    except (TypeError, ValueError):
        return max(1, int(default or 5))


def pilot_shot_ids(lib: dict[str, Any]) -> list[str]:
    pilot = clean_pilot(lib.get("pilot"))
    if not pilot["seconds"]:
        return []
    default = int(lib.get("duration") or 5)
    total = 0
    ids = []
    for shot in lib.get("shots") or []:
        if not isinstance(shot, dict) or shot.get("enabled") is False:
            continue
        if not str(shot.get("text") or "").strip():
            continue
        ids.append(str(shot.get("id") or ""))
        total += _shot_seconds(shot, default)
        if total >= pilot["seconds"]:
            break
    return [item for item in ids if item]


def _job_scene_ids(job: dict[str, Any]) -> set[str]:
    ids = set()
    sid = str(job.get("shot_id") or "")
    if sid:
        ids.add(sid)
    for item in job.get("continuum_scene_ids") or []:
        if item:
            ids.add(str(item))
    return ids


def pilot_gate(lib: dict[str, Any], shots: list[dict[str, Any]], jobs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    pilot = clean_pilot(lib.get("pilot"))
    if not pilot["seconds"] or pilot["approved"]:
        return {"hold": False, "busy": False, "shots": shots, "pilot_ids": [], "status": pilot["status"]}
    pilot_ids = set(pilot_shot_ids(lib))
    done: set[str] = set()
    busy: set[str] = set()
    for job in jobs or []:
        status = str(job.get("status") or "").lower()
        covered = _job_scene_ids(job)
        if status == "done":
            done.update(covered)
        elif status in ("queued", "running", "processing", "uploading"):
            busy.update(covered)
    pending_pilot = [shot for shot in shots if str(shot.get("id") or "") in pilot_ids]
    ready = [
        shot for shot in pending_pilot
        if str(shot.get("id") or "") not in done and str(shot.get("id") or "") not in busy
    ]
    if ready:
        return {"hold": False, "busy": False, "shots": ready, "pilot_ids": list(pilot_ids), "status": "running"}
    pilot_busy = any(item in busy for item in pilot_ids)
    pilot_done = bool(pilot_ids) and all(item in done for item in pilot_ids)
    if pilot_busy or (pending_pilot and any(str(shot.get("id") or "") in busy for shot in pending_pilot)):
        return {
            "hold": False,
            "busy": True,
            "shots": [],
            "pilot_ids": list(pilot_ids),
            "status": "running",
            "message": "Pilot is still rendering.",
        }
    if not pilot_done:
        return {
            "hold": False,
            "busy": True,
            "shots": [],
            "pilot_ids": list(pilot_ids),
            "status": "running",
            "message": "Finish the pilot scenes before the remaining scenes.",
        }
    if pilot_done:
        return {
            "hold": True,
            "busy": False,
            "shots": [],
            "pilot_ids": list(pilot_ids),
            "status": "awaiting_approval",
            "message": "Pilot finished. Approve it before the remaining scenes.",
        }
    return {"hold": False, "busy": False, "shots": shots, "pilot_ids": list(pilot_ids), "status": pilot["status"]}


def pilot_blocks_shot(lib: dict[str, Any], shot: dict[str, Any], jobs: list[dict[str, Any]] | None = None) -> str:
    pilot = clean_pilot(lib.get("pilot"))
    if not pilot["seconds"] or pilot["approved"]:
        return ""
    gate = pilot_gate(lib, [item for item in (lib.get("shots") or []) if isinstance(item, dict)], jobs)
    sid = str(shot.get("id") or "")
    if gate.get("hold"):
        return str(gate.get("message") or "Pilot finished. Approve it before the remaining scenes.")
    if sid and sid not in set(gate.get("pilot_ids") or []) and gate.get("status") == "running":
        return "Finish and approve the pilot before the remaining scenes."
    return ""


def approve_pilot(lib: dict[str, Any]) -> dict[str, Any]:
    pilot = clean_pilot(lib.get("pilot"))
    if not pilot["seconds"]:
        raise ValueError("No pilot duration is selected")
    pilot["status"] = "approved"
    pilot["approved"] = True
    lib["pilot"] = pilot
    return lib


def _job_covers_shot(job: dict[str, Any], shot_id: str) -> bool:
    return str(job.get("shot_id") or "") == shot_id or shot_id in (job.get("continuum_scene_ids") or [])


def current_take_jobs(shot: dict[str, Any], jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sid = str(shot.get("id") or "")
    signature = str(shot.get("direction_signature") or "")
    seen: set[str] = set()
    found = []
    for job in jobs or []:
        status = str(job.get("status") or "").lower()
        if status not in ("done", "queued", "running"):
            continue
        job_id = str(job.get("id") or "")
        if not job_id or job_id in seen:
            continue
        if not _job_covers_shot(job, sid):
            continue
        if job.get("stale") is True:
            continue
        job_sig = str(job.get("take_signature") or "")
        if signature and job_sig and job_sig != signature:
            continue
        seen.add(job_id)
        found.append(job)
    return found


def missing_take_indices(shot: dict[str, Any], jobs: list[dict[str, Any]], take_count: int) -> list[int]:
    have = set()
    unnumbered = 0
    for job in current_take_jobs(shot, jobs):
        try:
            index = int(job.get("take_index") or 0)
        except (TypeError, ValueError):
            index = 0
        if index >= 1:
            have.add(index)
        else:
            unnumbered += 1
    for index in range(1, unnumbered + 1):
        if index not in have:
            have.add(index)
    return [index for index in range(1, clean_take_count(take_count) + 1) if index not in have]


def takes_needed(shot: dict[str, Any], jobs: list[dict[str, Any]], take_count: int) -> int:
    return len(missing_take_indices(shot, jobs, take_count))


def selected_continue_source(previous: dict[str, Any], jobs: list[dict[str, Any]]) -> str:
    from .film_project import preferred_previous_take
    job = preferred_previous_take(previous, jobs)
    return str((job or {}).get("id") or "")


def merge_production_refs(
    shot: dict[str, Any],
    lib: dict[str, Any],
    plan: dict[str, Any],
    refs_dir: Path,
) -> dict[str, Any]:
    """Add scene-specific director refs. A numbered sheet is never the first frame."""
    out = dict(plan or {})
    out["sheet_as_first_frame"] = False
    if not phase2_active(lib):
        return out
    rows = [row for row in shot_reference_rows(shot, lib) if row.get("file")]
    refs = [str(item) for item in (out.get("ref_images") or []) if item]
    if clean_reference_mode(lib.get("reference_mode")) == "sheet" and rows:
        dest = Path(refs_dir) / f"h3_refsheet_{shot.get('id') or 'shot'}.png"
        try:
            composed = compose_numbered_sheet(rows, dest, Path(refs_dir))
            if composed["file"] not in refs:
                refs.append(composed["file"])
        except ValueError:
            pass
        for row in rows:
            if str(row.get("role") or "").startswith("face") and row["file"] not in refs:
                refs.append(row["file"])
    else:
        for row in rows:
            if row["file"] not in refs:
                refs.append(row["file"])
    limit = 8 if str(shot.get("first_frame_name") or "") else 9
    # Keep face locks if the budget is tight.
    faces = [row["file"] for row in rows if str(row.get("role") or "").startswith("face")]
    kept = []
    for file in [*faces, *refs]:
        if file and file not in kept:
            kept.append(file)
    out["ref_images"] = kept[:limit]
    if str(shot.get("first_frame_name") or "").startswith("h3_refsheet_"):
        out["first_frame_blocked"] = True
    return out
