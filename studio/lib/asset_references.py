"""One ordered reference plan shared by Scene and Director."""
from pathlib import Path
import re
from . import character_refs, cinema, film_project


def _fit_automatic_views(rows, automatic_ids, fixed_files, limit):
    """Reduce surplus default angles, retaining every asset and identity role.

    Uploaded refs, authored image selections and Picture indices stay fixed.
    Return rows in their original order so the manifest and prompt agree.
    """
    selected = list(rows)
    while len(selected) > limit:
        groups = {}
        for row in selected:
            asset_id = (row.get("asset") or {}).get("id")
            key = (asset_id, row.get("view_role") or row.get("reference_role", ""))
            groups.setdefault(key, []).append(row)
        candidates = [group for (aid, _), group in groups.items()
                      if aid in automatic_ids and len(group) > 1
                      and any(r["file"] not in fixed_files for r in group)]
        if not candidates:
            break
        group = max(candidates, key=len)
        # Keep the first view and named face/front references when possible.
        removable = [r for r in group[1:] if r["file"] not in fixed_files]
        if not removable:
            removable = [r for r in group if r["file"] not in fixed_files]
        ordinary = [r for r in removable if not re.search(
            r"portrait|face|front|face_close|front_full",
            r["file"] + " " + str(r.get("name", "")) + " " + str(r.get("view_role", "")),
            re.I,
        )]
        selected.remove((ordinary or removable)[-1])
    return selected


def _attach_face_locks(ordered, limit, reasons):
    """Add a card's face still when the shot used the body and a slot remains.

    The full-body view does not carry enough facial detail. A famous name then
    replaces the card. The face still stays a reference, not the opening frame.
    """
    manual = {item.get("asset_id") for item in reasons or [] if item.get("reason") == "manual_files"}
    present = {row.get("file") for row in ordered}
    extra = []
    seen = set()
    for row in ordered:
        asset = row.get("asset") or {}
        asset_id = asset.get("id")
        if asset.get("kind") not in ("character", "creature") or not asset_id or asset_id in seen or asset_id in manual:
            continue
        seen.add(asset_id)
        if any(character_refs.classify_view(item) == "face_close"
               for item in ordered if (item.get("asset") or {}).get("id") == asset_id):
            continue
        face = character_refs.face_lock_image(asset.get("images") or [], row.get("file"), character_refs.classify_view(row) or "")
        if not face or face["file"] in present:
            continue
        if len(ordered) + len(extra) + 1 > limit:
            break
        present.add(face["file"])
        extra.append({**face, "asset": asset})
    return [*ordered, *extra]


def resolve(text, bindings, lib, exists, existing=(), continuation=False, shot=None):
    existing = tuple(existing)
    automatic_ids = set()
    fixed_files = set(existing)
    selection_reasons = []
    reference_selection = None
    budget = None
    if bindings is not None:
        # Apply shot-aware auto/role narrowing before film_project.resolve
        narrowed = character_refs.apply_shot_selections(bindings, lib, shot, text) or bindings
        result = film_project.resolve(
            {**(shot or {}), "bindings": narrowed, "text": text or (shot or {}).get("text") or ""},
            lib, exists, check_limit=False,
        )
        if result["errors"]:
            raise ValueError("; ".join(result["errors"]))
        hits, rows = result["hits"], result["rows"]
        selection_reasons = result.get("selection_reasons") or []
        reference_selection = result.get("reference_selection")
        budget = result.get("budget")
        automatic_ids = {
            b.get("asset_id") for b in narrowed
            if b.get("files") is None or str(b.get("view_pref") or "") in (*character_refs.VIEW_PREFS, "")
        }
        # Only treat multi-file manual picks as fixed (do not protect auto-narrowed singles from budget fit).
        for b in narrowed:
            files = b.get("files") or []
            pref = str(b.get("view_pref") or "")
            if files and pref not in character_refs.VIEW_PREFS and b.get("selection_reason") == "manual_files":
                fixed_files.update(files)
            elif files and pref not in character_refs.VIEW_PREFS and len(files) > 1:
                fixed_files.update(files)
    else:
        hits = cinema.match_prompt(text, lib)
        rows = []
        for asset in hits:
            chosen = character_refs.select_mentioned_images(text, asset, shot)
            if not chosen:
                # Fall back to legacy mention helper for non-character edge cases
                chosen = cinema.mentioned_images(text, asset)
            for im in chosen:
                rows.append({**im, "asset": asset})
        missing = [a.get("name", "Asset") for a in hits if not (
            character_refs.select_mentioned_images(text, a, shot) or cinema.mentioned_images(text, a)
        )]
        if missing:
            raise ValueError("Reference image is missing: " + ", ".join(missing))
        for asset in hits:
            if any(cinema._hit_token(text, im.get("name") or "") for im in asset.get("images", [])):
                fixed_files.update(im["file"] for im in (character_refs.select_mentioned_images(text, asset, shot) or cinema.mentioned_images(text, asset)))
            else:
                automatic_ids.add(asset.get("id"))
    ordered = []
    by_file = {}
    for row in rows:
        previous = by_file.get(row["file"])
        if previous and (previous.get("asset") or {}).get("id") != (row.get("asset") or {}).get("id"):
            raise ValueError("The same image is assigned to different assets: " + row["file"])
        by_file[row["file"]] = row
    seen = set()
    for row in [*(by_file.get(f, {"file": f}) for f in existing), *rows]:
        file = str(row.get("file") or "")
        if not file or file in seen:
            continue
        if Path(file).name != file or "/" in file or "\\" in file or not exists(file):
            raise ValueError("Reference image not found: " + file)
        seen.add(file)
        ordered.append(row)
    limit = 8 if continuation else 9
    if len(ordered) > limit and not re.search(r"<Picture\s+\d+>", text, re.I):
        ordered = _fit_automatic_views(ordered, automatic_ids, fixed_files, limit)
    ordered = _attach_face_locks(ordered, limit, selection_reasons)
    budget = character_refs.budget_status(len(ordered), continuation=continuation)
    if len(ordered) > limit:
        raise ValueError(budget.get("message") or f"At most {limit} references can be used in this shot; select fewer.")
    if any(int(n) < 1 or int(n) > len(ordered) for n in re.findall(r"<Picture\s+(\d+)>", text, re.I)):
        raise ValueError("A Picture number in the prompt is not in the selected reference list")
    reference_selection = character_refs.selection_manifest(ordered, reasons=selection_reasons)
    return {"prompt": text, "rows": ordered, "ref_images": [r["file"] for r in ordered],
            "hits": hits, "lora_id": "", "lora_strength": None,
            "selection_reasons": selection_reasons,
            "reference_selection": reference_selection,
            "budget": {**budget, "count": len(ordered)},
            **{"has_" + k[:-1]: any(a.get("kind") == k[:-1] for a in hits) for k in film_project.KINDS}}


def fit_continuum_views(plans, shots, limit=9):
    """Fit a shared take's slots without removing a section's selected asset."""
    unique = {row["file"]: row for plan in plans for row in plan.get("rows", [])}
    if len(unique) <= limit:
        return plans
    fixed = set()
    for plan, shot in zip(plans, shots):
        first_by_role = {}
        for row in plan.get("rows", []):
            key = ((row.get("asset") or {}).get("id"), row.get("reference_role", ""))
            first_by_role.setdefault(key, row["file"])
        fixed.update(first_by_role.values())
        fixed.update(name for binding in shot.get("bindings") or [] for name in binding.get("files") or [])
        if re.search(r"<Picture\s+\d+>|@R\d+\b", shot.get("text") or "", re.I):
            fixed.update(plan.get("ref_images") or [])
    removable = [name for name in reversed(unique) if name not in fixed]
    drop = set(removable[:len(unique) - limit])
    return [{**plan,
             "rows": [row for row in plan.get("rows", []) if row["file"] not in drop],
             "ref_images": [name for name in plan.get("ref_images", []) if name not in drop]}
            for plan in plans]


def prompt(text, rows, start_index=0, *, new_scene=False):
    if start_index:
        text = re.sub(r"<Picture\s+(\d+)>", lambda m: f"<Picture {int(m[1]) + start_index}>", text, flags=re.I)
    if new_scene:
        from .comfy import enhance_ref_prompt
        # Present the filmed scene before the reference catalogue. Otherwise a
        # long list of portraits can become the model's opening composition.
        text = enhance_ref_prompt(text, n_images=len(rows), role="asset_new")
        catalogue = cinema.annotate_prompt("", [], rows, start_index=start_index)
        return text + "\n\nAPPEARANCE REFERENCE ASSIGNMENTS (not filmed frames):\n" + catalogue
    return cinema.annotate_prompt(text, [], rows, start_index=start_index)


async def materialize(rows, refs_dir, input_dir, upload):
    """Restore canonical source files into Comfy before building the graph."""
    result = []
    for row in rows:
        source_name = row.get("source_file") or row["file"]
        if Path(source_name).name != source_name or "/" in source_name or "\\" in source_name:
            raise ValueError("Invalid reference file")
        source = Path(refs_dir) / source_name
        if source.is_file():
            uploaded = await upload(source, source_name)
        elif (Path(input_dir) / source_name).is_file():
            uploaded = source_name
        else:
            raise ValueError("A queued reference image can no longer be found: " + source_name)
        result.append({**row, "source_file": source_name, "file": uploaded})
    return result
