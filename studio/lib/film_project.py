"""Explicit shot references and portable film outlines. No runtime data is changed here."""
from __future__ import annotations
import copy
import hashlib
import json
import re
import uuid

KINDS = ("characters", "creatures", "vehicles", "locations")


def clean_shot(raw):
    out = {k: str(raw.get(k) or "") for k in ("chapter", "scene", "selected_job", "approved_signature", "first_frame_name")}
    out["review"] = raw.get("review") if raw.get("review") in ("draft", "producing", "review", "approved") else "draft"
    if raw.get("continuity_stale"):
        out["continuity_stale"] = True
    if "bindings" in raw:
        out["bindings"] = [copy.deepcopy(b) for b in raw.get("bindings", []) if isinstance(b, dict)]
    # Preserve Adım Adım Yapım Planlayıcı linkage through every cinema save/load.
    try:
        from .build_planner import copy_build_fields
        copy_build_fields(raw if isinstance(raw, dict) else {}, out)
    except Exception:
        for key in (
            "build_stage_id", "planned_start_state", "planned_end_state",
            "actual_end_state", "build_part_index", "build_part_count",
        ):
            if raw.get(key) not in (None, ""):
                out[key] = raw.get(key)
        if "actual_end_accepted" in raw:
            out["actual_end_accepted"] = bool(raw.get("actual_end_accepted"))
        if raw.get("actual_end_accepted_at") not in (None, ""):
            out["actual_end_accepted_at"] = raw.get("actual_end_accepted_at")
    return out


def signature(shot):
    data = {k: shot.get(k) for k in ("text", "mode", "bindings", "chapter", "scene", "first_frame_name")}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


_TAKE_STATUSES = ("queued", "running", "done")


def preferred_previous_take(previous, candidates):
    """The take chosen for a shot, or the newest usable clip when none is chosen."""
    if not isinstance(previous, dict):
        previous = {}
    usable = []
    for job in candidates or []:
        if not isinstance(job, dict):
            continue
        if str(job.get("status") or "done") not in _TAKE_STATUSES:
            continue
        usable.append(job)
    usable.sort(key=lambda job: float(job.get("created_at") or job.get("done_at") or 0))
    selected = str(previous.get("selected_job") or "").strip()
    if selected:
        for job in usable:
            if str(job.get("id") or "") == selected:
                return job
    return usable[-1] if usable else None


def resolve(shot, lib, exists, *, check_limit=True):
    """Resolve ONLY explicit selections; snapshots keep historical refs stable."""
    from lib import character_refs
    assets = {str(a.get("id")): {**a, "kind": k[:-1]} for k in KINDS for a in lib.get(k, [])}
    refs, rows, hits, errors = [], [], [], []
    identities = set()
    owners = {}
    reasons = []
    # Shot-aware auto / role prefs narrow bindings before collecting files.
    raw_bindings = [b for b in shot.get("bindings", []) if isinstance(b, dict)]
    narrowed = character_refs.apply_shot_selections(
        raw_bindings, lib, shot, str(shot.get("text") or "")
    ) or raw_bindings
    for binding in narrowed:
        aid = str(binding.get("asset_id") or "")
        asset = assets.get(aid)
        if not asset:
            errors.append("A selected asset is no longer in the project: " + aid)
            continue
        snap = binding.get("snapshot")
        frozen = isinstance(snap, dict) and snap.get("id") == aid
        asset = copy.deepcopy(snap if frozen else asset)
        identity = str(asset.get("identity_id") or aid)
        if identity in identities:
            errors.append("Two looks of the same identity are selected: " + asset.get("name", aid))
        identities.add(identity)
        images = asset.get("images") or ([{"file": asset["image"]}] if asset.get("image") else [])
        if asset.get("kind") in ("character", "creature"):
            images = character_refs.ensure_view_roles(images)
        files = binding.get("files")
        if files is not None and (not isinstance(files, list) or any(not isinstance(f, str) for f in files)):
            errors.append(asset.get("name", aid) + ": invalid image selection")
            continue
        if files is not None:
            missing = set(files) - {im.get("file") for im in images}
            if missing:
                errors.append(asset.get("name", aid) + ": the selected image is not on the card — " + ", ".join(sorted(missing)))
            images = [im for im in images if im.get("file") in files]
        if not images:
            errors.append(asset.get("name", aid) + ": a reference image must be selected")
        parent = asset.get("identity_reference") or assets.get(identity)
        if identity != aid:
            portrait = (parent or {}).get("images") or []
            if not portrait:
                errors.append(asset.get("name", aid) + ": the main identity face reference is missing")
            else:
                images = [{**portrait[0], "reference_role": "face only; identity reference sheet — not the filmed frame; ignore clothing; never show collage panels"},
                          *[{**im, "reference_role": "wardrobe and body appearance only; appearance reference — not the filmed frame; use the separate identity face; never paste sheet layout"} for im in images]]
        hits.append(asset)
        if binding.get("selection_reason") or binding.get("resolved_view_role"):
            reasons.append({
                "asset_id": aid,
                "asset": asset.get("name"),
                "files": [im.get("file") for im in images],
                "view_pref": binding.get("view_pref"),
                "resolved_view_role": binding.get("resolved_view_role"),
                "reason": binding.get("selection_reason"),
            })
        for im in images:
            file = str(im.get("file") or "")
            if not exists(file):
                errors.append(asset.get("name", aid) + ": image not found — " + file)
            if file in owners and owners[file] != aid:
                errors.append("The same image is assigned to different assets: " + file)
            owners[file] = aid
            if file and file not in refs:
                refs.append(file)
                rows.append({**im, "asset": asset})
    budget = character_refs.budget_status(
        len(refs), first_frame=bool(str(shot.get("first_frame_name") or ""))
    )
    if check_limit and not budget["ok"]:
        errors.append(budget["message"] or "At most 9 references can be used in this shot; select fewer.")
    first = str(shot.get("first_frame_name") or "")
    if first and not exists(first):
        errors.append("The approved start frame was not found; upload it again.")
    if check_limit and first and len(refs) > 8:
        errors.append("At most 8 asset references can be used together with a start frame.")
    return {"ref_images": refs, "rows": rows, "hits": hits, "errors": errors,
            "first_frame_name": first,
            "selection_reasons": reasons,
            "reference_selection": character_refs.selection_manifest(rows, reasons=reasons),
            "budget": budget,
            **{"has_" + k[:-1]: any(a.get("kind") == k[:-1] for a in hits) for k in KINDS}}


def freeze(shot, lib):
    assets = {str(a.get("id")): {**a, "kind": k[:-1]} for k in KINDS for a in lib.get(k, [])}
    for b in shot.get("bindings", []):
        a = assets.get(str(b.get("asset_id")))
        if a and a.get("images") and not b.get("snapshot"):
            b["snapshot"] = copy.deepcopy(a)
            parent = assets.get(str(a.get("identity_id")))
            if parent and parent.get("id") != a.get("id"):
                b["snapshot"]["identity_reference"] = copy.deepcopy(parent)
    return shot


def continuity(shots):
    out = copy.deepcopy(shots)
    prev = None
    for s in out:
        if "bindings" in s:
            key = lambda x: sorted((str(b.get("asset_id")), tuple(b.get("files") or [])) for b in x.get("bindings", []))
            changed = prev is None or "bindings" not in prev or key(s) != key(prev) or s.get("chapter") != prev.get("chapter") or s.get("scene") != prev.get("scene")
            if changed and s.get("mode") == "continue":
                s["mode"] = "t2v"
                s["continuity_note"] = "The reference, look or scene changed; a new shot will be used."
        prev = s
    return out


def parse_markdown(text):
    """Parse an outline as data, never execute document instructions."""
    assets = {k: [] for k in KINDS}
    section, chapter, current = "", "Bölüm 1", None
    shots = []
    title = "Imported film"
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        if re.match(r"###\s+(Characters|Karakterler)", line, re.I): section = "characters"
        elif re.match(r"###\s+(Places|Locations|Mekanlar|Mekânlar)", line, re.I): section = "locations"
        elif re.match(r"###\s+(Creatures|Yaratıklar)", line, re.I): section = "creatures"
        elif re.match(r"###\s+(PART|BÖLÜM)\s+\d+", line, re.I):
            chapter, section = line.lstrip("# ").strip(), ""
        m = re.match(r"\s*[*-]\s+\*\*(.+?)\*\*\s*[—–-]\s*(.+)", line)
        if section and m:
            name, notes = m.groups()
            kind = "creatures" if section == "characters" and re.search(r"\bdragon\b", notes, re.I) else section
            assets[kind].append({"id": uuid.uuid4().hex, "name": name, "notes": notes, "kind": kind[:-1], "images": []})
        m = re.match(r"\s*[*-]\s+\*\*(?:Shot|Çekim)\s+(\d+)\*\*", line, re.I)
        if m:
            current = {"id": uuid.uuid4().hex, "chapter": chapter, "scene": "", "text": "", "mode": "t2v", "bindings": [], "review": "draft", "_names": []}
            shots.append(current)
        m = re.match(r"\s*[*-]\s+(mode|cast|place|action):\s*(.*)", line, re.I)
        if current is not None and m:
            key, value = m.groups()
            if key.lower() == "mode": current["mode"] = "continue" if value == "continue" else "t2v"
            elif key.lower() == "action": current["text"] = value
            else:
                current["_names"].extend(n.strip() for n in value.split(",") if n.strip() not in ("—", "-"))
                if key.lower() == "place": current["scene"] = value
    by_name = {a["name"].casefold(): a for k in KINDS for a in assets[k]}
    warnings = []
    for a in assets["characters"]:
        # Link an explicitly stated shared identity; do not merge unrelated names.
        m = re.search(r"Same face/identity as (.+?)\.", a["notes"], re.I)
        parent = by_name.get(m.group(1).casefold()) if m else None
        a["identity_id"] = parent["id"] if parent else a["id"]
        a["appearance"] = a["name"] if parent else "Ana görünüm"
    for s in shots:
        for name in s.pop("_names"):
            a = by_name.get(name.casefold())
            if a: s["bindings"].append({"asset_id": a["id"]})
            else: warnings.append("Card not found: " + name)
    if not shots: raise ValueError("No shots found. Expected **Shot 1** with mode/cast/place/action fields.")
    return {"title": title, **assets, "shots": shots, "warnings": list(dict.fromkeys(warnings))}
