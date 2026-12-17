"""Character reference views: 3-role sheets, shot-aware auto pick, legacy role tags.

Planning never queues GPU work. Text audit of roles does not guarantee render identity.
"""
from __future__ import annotations

import re
from typing import Any

# Canonical view roles for character / creature sheets (new generations).
VIEW_ROLES = ("front_full", "back_full", "face_close")
VIEW_PREF_AUTO = "auto"
VIEW_PREFS = (VIEW_PREF_AUTO, "face_close", "front_full", "back_full")

# Prompt phrases used when generating independent H3-Image / Qwen views.
VIEW_PROMPTS: dict[str, str] = {
    "front_full": "front full-body view",
    "back_full": "rear full-body view",
    "face_close": "front face portrait",
}

# Human-readable reference_role strings stored on image rows (prompt catalogue).
ROLE_LOCK: dict[str, str] = {
    "front_full": "front full-body appearance lock — wardrobe and proportions; not a filmed frame",
    "back_full": "rear full-body appearance lock — back of costume and silhouette; not a filmed frame",
    "face_close": "face close-up identity lock — head and shoulders only; not a filmed frame",
}

_FACE = re.compile(
    r"\b(close[-\s]?up|closeup|ecu|extreme close|face|portrait|headshot|baş\s*çekim|"
    r"yüz|yakın|yüz\s*yakın|yüzü)\b",
    re.I,
)
_BACK = re.compile(
    r"\b(rear|from behind|behind|back view|over.?the.?shoulder|ots|arkadan|sırt|"
    r"arka\s*görün|arkası)\b",
    re.I,
)
_WIDE = re.compile(
    r"\b(wide|full\s*body|full.?shot|long\s*shot|establishing|wide\s*shot|"
    r"medium\s*wide|cowboy|tam\s*boy|geniş|bel\s*plan|göğüs|waist|medium|"
    r"mid[-\s]?shot|bust|chest)\b",
    re.I,
)
_SIDE = re.compile(
    r"\b(profile|side|three[-\s]?quarter|¾|3/4|yan|profil|üç\s*çeyrek)\b",
    re.I,
)


def character_view_plan() -> list[tuple[str, str]]:
    """One still per new character/creature sheet. Extra angles multiply video references."""
    return [("front_full", VIEW_PROMPTS["front_full"])]


def reference_view_phrases(kind: str) -> tuple[list[str], str]:
    """Drop-in replacement shape for qwen_still.reference_view_plan."""
    if kind in ("character", "creature"):
        views = [VIEW_PROMPTS["front_full"]]
        identity = (
            "identity, face, hair, body proportions, clothing and accessories"
            if kind == "character"
            else "anatomy, markings, colors and proportions"
        )
        return views, identity
    if kind == "vehicle":
        return (
            ["front view", "rear view", "right side view", "left side view"],
            "geometry, paint, wheels, proportions and mechanical details",
        )
    return (
        ["wide establishing view", "left viewpoint", "right viewpoint", "reverse viewpoint"],
        "architecture, materials, objects and spatial layout",
    )


def view_count(kind: str) -> int:
    if kind in ("character", "creature"):
        return 1
    if kind in ("vehicle", "location"):
        return 4
    return 3


def classify_view(image: dict[str, Any] | None) -> str | None:
    """Infer front_full / back_full / face_close from stored tags or filenames."""
    if not isinstance(image, dict):
        return None
    explicit = str(image.get("view_role") or image.get("sheet_role") or "").strip().casefold()
    if explicit in VIEW_ROLES:
        return explicit
    blob = " ".join(
        str(image.get(k) or "")
        for k in ("view_role", "sheet_role", "reference_role", "role", "name", "file")
    ).casefold()
    if re.search(r"face_close|portrait|headshot|face\s*close|yakın\s*yüz|yüz\s*yakın", blob):
        return "face_close"
    if re.search(r"back_full|rear|back\s*full|arkadan|arka\s*tam", blob):
        return "back_full"
    if re.search(r"front_full|front\s*full|full[-\s]?body|ön\s*tam|tam\s*boy", blob):
        return "front_full"
    # Legacy triptych order: portrait, front, back
    name = str(image.get("name") or "").casefold()
    if name.endswith("1") or "portrait" in name:
        return "face_close"
    if "back" in name or name.endswith("3"):
        return "back_full"
    if "front" in name or name.endswith("2"):
        return "front_full"
    return None


def ensure_view_roles(images: list[Any]) -> list[dict[str, Any]]:
    """Tag images with view_role / reference_role without deleting any stills."""
    out: list[dict[str, Any]] = []
    used: set[str] = set()
    for raw in images or []:
        if isinstance(raw, str) and raw.strip():
            row: dict[str, Any] = {"file": raw.strip()}
        elif isinstance(raw, dict) and (raw.get("file") or raw.get("image")):
            row = dict(raw)
            if not row.get("file"):
                row["file"] = row.get("image")
        else:
            continue
        role = classify_view(row)
        if role and role not in used:
            row["view_role"] = role
            row.setdefault("reference_role", ROLE_LOCK[role])
            used.add(role)
        elif role:
            row["view_role"] = role
            row.setdefault("reference_role", ROLE_LOCK[role])
        out.append(row)
    # Assign remaining canonical roles to untagged rows in order (legacy 5-packs).
    leftover = [r for r in VIEW_ROLES if r not in used]
    for row in out:
        if row.get("view_role"):
            continue
        if not leftover:
            break
        role = leftover.pop(0)
        row["view_role"] = role
        row.setdefault("reference_role", ROLE_LOCK[role])
        used.add(role)
    return out


# Legacy triptych split order: portrait, front, back
TRIPTYCH_ROLES = ("face_close", "front_full", "back_full")


def tag_generated_views(
    uploaded: list[dict[str, Any]],
    kind: str,
    *,
    order: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """Apply ordered view_role tags to freshly generated sheet stills."""
    if kind not in ("character", "creature"):
        return list(uploaded or [])
    roles = order or VIEW_ROLES
    out = []
    for i, row in enumerate(uploaded or []):
        item = dict(row)
        if i < len(roles):
            role = roles[i]
            item["view_role"] = role
            item["reference_role"] = ROLE_LOCK.get(role, ROLE_LOCK["front_full"])
            item.setdefault("name", role)
        out.append(item)
    return out


def shot_context(shot: dict[str, Any] | None = None, text: str = "") -> dict[str, str]:
    """Collect framing / facing / cast from structured fields first, then free text."""
    shot = shot if isinstance(shot, dict) else {}
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    framing = " ".join(
        str(structured.get(k) or shot.get(k) or "")
        for k in ("camera_framing", "shot_scale", "camera")
    )
    angle = " ".join(
        str(structured.get(k) or shot.get(k) or "")
        for k in ("camera_angle", "facing", "camera")
    )
    visible = " ".join(
        str(structured.get(k) or shot.get(k) or "")
        for k in ("visible_characters", "character", "reference_subjects")
    )
    body = " ".join(x for x in (framing, angle, visible, text, shot.get("text") or "") if x)
    return {
        "framing": framing.strip(),
        "angle": angle.strip(),
        "visible": visible.strip(),
        "blob": body.strip(),
    }


def choose_view_role(ctx: dict[str, str], preference: str = VIEW_PREF_AUTO) -> str:
    pref = str(preference or VIEW_PREF_AUTO).strip().casefold()
    if pref in VIEW_ROLES:
        return pref
    blob = ctx.get("blob") or ""
    framing = ctx.get("framing") or blob
    angle = ctx.get("angle") or blob
    if _FACE.search(framing) and not _WIDE.search(framing):
        return "face_close"
    if _BACK.search(angle) or _BACK.search(blob):
        return "back_full"
    if _SIDE.search(angle) or _SIDE.search(blob):
        # Side / three-quarter: face for tight, body for wider
        if _FACE.search(framing):
            return "face_close"
        return "front_full"
    if _WIDE.search(framing) or _WIDE.search(blob):
        return "front_full"
    if _FACE.search(blob):
        return "face_close"
    return "front_full"


def pick_image_for_role(
    images: list[dict[str, Any]],
    role: str,
    *,
    fallback: bool = True,
) -> tuple[dict[str, Any] | None, str]:
    """Return (image, reason). Controlled fallback when the preferred role is missing."""
    tagged = ensure_view_roles(list(images or []))
    if not tagged:
        return None, "no_images"
    by_role = {classify_view(im) or "": im for im in tagged}
    if role in by_role and by_role[role].get("file"):
        return by_role[role], f"role:{role}"
    if not fallback:
        return None, f"missing:{role}"
    # Fallback order depends on requested role
    order = {
        "face_close": ("face_close", "front_full", "back_full"),
        "front_full": ("front_full", "face_close", "back_full"),
        "back_full": ("back_full", "front_full", "face_close"),
    }.get(role, VIEW_ROLES)
    for cand in order:
        im = by_role.get(cand)
        if im and im.get("file"):
            return im, f"fallback:{cand}_for_{role}"
    return tagged[0], f"fallback:first_for_{role}"


def face_lock_image(images: list[dict[str, Any]], primary_file: str, role: str) -> dict[str, Any] | None:
    """A separate face still, when the shot's main view is not already the face."""
    if role == "face_close" or not primary_file:
        return None
    face, _reason = pick_image_for_role(ensure_view_roles(images), "face_close", fallback=False)
    if not face or face.get("file") in (None, "", primary_file):
        return None
    return face


def character_visible(asset: dict[str, Any], ctx: dict[str, str], *, bindings_explicit: bool) -> bool:
    """If visible_characters / cast is set, drop characters not listed. Explicit bindings stay."""
    if bindings_explicit:
        return True
    visible = (ctx.get("visible") or "").strip()
    if not visible:
        return True
    name = str(asset.get("name") or "").strip()
    trigger = str(asset.get("trigger") or "").strip()
    if not name and not trigger:
        return True
    # Require a name token when cast list looks intentional (comma / multi-word).
    blob = visible.casefold()
    for token in (name, trigger):
        if token and token.casefold() in blob:
            return True
    # Single vague cast line without names → keep
    if "," not in visible and len(visible.split()) <= 2 and not re.search(r"[A-ZÇĞİÖŞÜ]", visible[1:] if visible else ""):
        return True
    return False


def narrow_binding(
    binding: dict[str, Any],
    asset: dict[str, Any],
    ctx: dict[str, str],
) -> dict[str, Any]:
    """Resolve one character binding to a single file unless the user fixed files."""
    out = dict(binding)
    kind = str(asset.get("kind") or "").strip()
    images = [im for im in (asset.get("images") or []) if isinstance(im, dict) and im.get("file")]
    pref = str(out.get("view_pref") or out.get("reference_select") or "").strip().casefold()
    files = out.get("files")

    # Manual multi/single file list wins (do not silently drop user picks).
    if isinstance(files, list) and files and pref not in VIEW_ROLES and pref != VIEW_PREF_AUTO:
        # Explicit file checkboxes without a role pref
        out["selection_reason"] = "manual_files"
        out["resolved_view_role"] = classify_view(next((im for im in images if im["file"] in files), None))
        return out

    if pref in VIEW_ROLES or pref == VIEW_PREF_AUTO or files is None:
        if kind not in ("character", "creature"):
            # Non-character: keep first image only when auto
            if files is None and images:
                out["files"] = [images[0]["file"]]
                out["view_pref"] = VIEW_PREF_AUTO
                out["selection_reason"] = "auto_first_non_character"
            return out
        if pref not in VIEW_ROLES:
            role = "front_full"
            reason_prefix = "single_sheet"
        else:
            role = pref
            reason_prefix = ""
        picked, reason = pick_image_for_role(images, role, fallback=True)
        if reason_prefix:
            reason = reason_prefix
        if picked and picked.get("file"):
            out["files"] = [picked["file"]]
            out["view_pref"] = pref if pref in VIEW_PREFS else VIEW_PREF_AUTO
            out["resolved_view_role"] = classify_view(picked) or role
            out["selection_reason"] = reason
            out["requested_view_role"] = role
        return out

    return out


def apply_shot_selections(
    bindings: list[dict[str, Any]] | None,
    lib: dict[str, Any],
    shot: dict[str, Any] | None = None,
    text: str = "",
) -> list[dict[str, Any]] | None:
    """Return bindings with auto/role narrowing applied. None stays None (name match path)."""
    if bindings is None:
        return None
    assets = {
        str(a.get("id")): {**a, "kind": k[:-1]}
        for k in ("characters", "creatures", "vehicles", "locations")
        for a in (lib.get(k) or [])
        if isinstance(a, dict) and a.get("id")
    }
    ctx = shot_context(shot, text)
    out: list[dict[str, Any]] = []
    for binding in bindings:
        if not isinstance(binding, dict):
            continue
        aid = str(binding.get("asset_id") or "")
        asset = assets.get(aid)
        if not asset:
            out.append(dict(binding))
            continue
        # Snapshots keep historical images for reproduce
        snap = binding.get("snapshot")
        if isinstance(snap, dict) and snap.get("images"):
            asset = {**asset, **snap, "kind": asset.get("kind")}
        if asset.get("kind") == "character" and not character_visible(
            asset, ctx, bindings_explicit=True
        ):
            # Bound characters stay even if cast list omits them — user chose the card.
            pass
        out.append(narrow_binding(binding, asset, ctx))
    return out


def select_mentioned_images(text: str, asset: dict[str, Any], shot: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Name-match path: one view per character/creature by default."""
    imgs = ensure_view_roles([x for x in (asset.get("images") or []) if isinstance(x, dict) and x.get("file")])
    if not imgs:
        return []
    kind = str(asset.get("kind") or "")
    ctx = shot_context(shot, text)
    if kind in ("character", "creature"):
        if not character_visible(asset, ctx, bindings_explicit=False):
            return []
        picked, _ = pick_image_for_role(imgs, "front_full", fallback=True)
        return [picked] if picked else []
    # Non-character: if a specific image name is mentioned keep those; else first only
    specific = [im for im in imgs if im.get("name") and str(im["name"]).casefold() in text.casefold()]
    if specific:
        return specific
    return imgs[:1]


def selection_manifest(rows: list[dict[str, Any]], *, reasons: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Compact record for jobs / previews."""
    return {
        "ref_files": [r.get("file") for r in rows if r.get("file")],
        "roles": [
            {
                "file": r.get("file"),
                "view_role": r.get("view_role") or classify_view(r),
                "asset": (r.get("asset") or {}).get("name"),
                "asset_id": (r.get("asset") or {}).get("id"),
            }
            for r in rows
        ],
        "reasons": reasons or [],
        "count": len(rows),
    }


def budget_status(count: int, *, continuation: bool = False, first_frame: bool = False) -> dict[str, Any]:
    limit = 8 if (continuation or first_frame) else 9
    return {
        "count": count,
        "limit": limit,
        "ok": count <= limit,
        "over_by": max(0, count - limit),
        "message": (
            None
            if count <= limit
            else (
                f"Reference budget exceeded: {count}/{limit}. "
                "Remove unused character angles, locations or objects before generating. "
                "Draft resolution does not reduce reference encoder load."
            )
        ),
    }
