"""Optional film rules, identity/state continuity, and production-prompt compile.

Old projects without these fields keep their previous prompt behaviour.
Manual JSON import and the Cinema planner share this module.
"""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from . import physical_choreography
from . import scene_continuity

RULE_FIELDS = (
    "visual_language",
    "lighting",
    "world_physics",
    "camera_axis",
    "performance",
    "sound",
    "audience",
)
STATE_FIELDS = ("wardrobe", "damage", "held", "constraint", "gaze", "screen")
MANAGED_BEGIN = "[H3 FILM DIRECTION]"
MANAGED_END = "[/H3 FILM DIRECTION]"
PROMPT_BUDGET = 32768

_MANAGED = re.compile(
    re.escape(MANAGED_BEGIN) + r".*?" + re.escape(MANAGED_END),
    re.S,
)
_DIALOGUE_TAG = re.compile(r"<d>\s*(.*?)\s*</d>", re.I | re.S)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_PHYSICAL = re.compile(
    r"\b(hit|strike|cut|wound|injur|fall|grab|throw|kick|punch|slash|"
    r"yaralan|vur|kes|düş|tut|fırlat)\w*\b",
    re.I,
)


class FilmDirectionError(ValueError):
    """Production prompt cannot be sent as-is."""


def empty_rules() -> dict[str, str]:
    return {key: "" for key in RULE_FIELDS}


def clean_rules(raw: Any) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    return {key: str(src.get(key) or "").strip() for key in RULE_FIELDS}


def rules_active(rules: Any) -> bool:
    cleaned = clean_rules(rules)
    return any(cleaned.values())


def clean_identities(raw: Any, characters: list[Any] | None = None, *, synthesize: bool = True) -> list[dict[str, str]]:
    rows = raw if isinstance(raw, list) else []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        ident = str(item.get("id") or "").strip()
        if not name and not ident:
            continue
        key = ident or name.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "id": ident,
            "name": name,
            "face": str(item.get("face") or item.get("notes") or "").strip(),
        })
    if out or not synthesize:
        return out
    for asset in characters or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        if not name:
            continue
        out.append({
            "id": str(asset.get("id") or "").strip(),
            "name": name,
            "face": str(asset.get("notes") or "").strip(),
        })
    return out


def stored_identities(lib: dict[str, Any]) -> list[dict[str, str]]:
    """Keep an explicit identity list, including an empty one. Synthesize only when the field is absent."""
    if "identities" in lib and isinstance(lib.get("identities"), list):
        return clean_identities(lib.get("identities"), None, synthesize=False)
    return clean_identities(None, lib.get("characters") or [])


def _split_names(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    return [part.strip() for part in re.split(r"[,;/]", str(raw or "")) if part.strip()]


def original_user_text(shot: dict[str, Any]) -> str:
    """Author text only. Compiled IDENTITY blocks are not a source of names."""
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    parts = [strip_managed(str(shot.get("text") or ""))]
    for key in ("action", "beats", "dialogue", "character", "visible_characters", "speaker", "location"):
        value = structured.get(key)
        if isinstance(value, list):
            parts.extend(str(item) for item in value)
        elif value:
            parts.append(str(value))
    return "\n".join(part for part in parts if str(part).strip())


def full_name_in(text: str, name: str) -> bool:
    token = str(name or "").strip()
    if len(token) < 2:
        return False
    return re.search(r"(?<!\w)" + re.escape(token) + r"(?!\w)", text or "", flags=re.I) is not None


def _card_maps(lib: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_id: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    for group in ("characters", "creatures"):
        for asset in lib.get(group) or []:
            if not isinstance(asset, dict):
                continue
            ident = str(asset.get("id") or "").strip()
            name = str(asset.get("name") or "").strip()
            if ident:
                by_id[ident] = asset
            if name:
                by_name[name.casefold()] = asset
    return by_id, by_name


def _non_face_names(shot: dict[str, Any], lib: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for asset in lib.get("locations") or []:
        if isinstance(asset, dict) and str(asset.get("name") or "").strip():
            names.add(str(asset.get("name")).strip().casefold())
    local = shot.get("local_objects") or shot.get("objects") or []
    if isinstance(local, list):
        for item in local:
            if isinstance(item, dict):
                label = str(item.get("name") or item.get("id") or "").strip()
            else:
                label = str(item or "").strip()
            if label:
                names.add(label.casefold())
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    location = str(structured.get("location") or "").strip()
    if location:
        names.add(location.casefold())
    return names


def film_text_blob(lib: dict[str, Any]) -> str:
    parts = [str(lib.get("script") or ""), str(lib.get("role_script") or "")]
    for shot in lib.get("shots") or []:
        if isinstance(shot, dict):
            parts.append(original_user_text(shot))
    return "\n".join(parts)


def belonging_identities(lib: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Identities that belong to this film, plus stored records excluded from compilation."""
    by_id, by_name = _card_maps(lib)
    blob = film_text_blob(lib)
    kept: list[dict[str, str]] = []
    excluded: list[dict[str, str]] = []
    for ident in stored_identities(lib):
        name = str(ident.get("name") or "").strip()
        ident_id = str(ident.get("id") or "").strip()
        on_card = (ident_id and ident_id in by_id) or (name and name.casefold() in by_name)
        named = bool(name) and full_name_in(blob, name)
        if on_card or named:
            kept.append(ident)
        else:
            excluded.append({
                **ident,
                "reason": "not on this film's cards and not named in the original user text",
            })
    return kept, excluded


def scene_scope(shot: dict[str, Any], lib: dict[str, Any]) -> dict[str, Any]:
    """One visible-cast resolver for faces, state, references and the production prompt."""
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    belonging, film_excluded = belonging_identities(lib)
    blocked = _non_face_names(shot, lib)
    speaker = str(structured.get("speaker") or "").strip()
    bound_ids = {
        str(item.get("asset_id") or "")
        for item in (shot.get("bindings") or [])
        if isinstance(item, dict) and item.get("asset_id")
    } if isinstance(shot.get("bindings"), list) else set()
    by_id, by_name = _card_maps(lib)
    mode = "uncertain"
    names: list[str] = []
    if "visible_characters" in structured:
        names = _split_names(structured.get("visible_characters"))
        mode = "explicit_empty" if not names else "explicit_visible"
    elif isinstance(shot.get("bindings"), list) and shot.get("bindings") is not None and bound_ids:
        mode = "explicit_selection"
        for asset_id in bound_ids:
            asset = by_id.get(asset_id)
            if asset and str(asset.get("name") or "").strip():
                names.append(str(asset.get("name")).strip())
    elif str(structured.get("character") or "").strip():
        mode = "explicit_selection"
        names = _split_names(structured.get("character"))
    else:
        blob = original_user_text(shot)
        inferred = []
        for ident in belonging:
            name = str(ident.get("name") or "").strip()
            if name and full_name_in(blob, name):
                inferred.append(name)
        if not inferred:
            for asset in [*(lib.get("characters") or []), *(lib.get("creatures") or [])]:
                if not isinstance(asset, dict):
                    continue
                name = str(asset.get("name") or "").strip()
                if name and full_name_in(blob, name):
                    inferred.append(name)
        if inferred:
            mode = "inferred"
            names = list(dict.fromkeys(inferred))
        else:
            mode = "uncertain"
            names = []
    visible = []
    for name in names:
        key = name.casefold()
        if key in blocked:
            continue
        if speaker and key == speaker.casefold() and mode != "explicit_visible" and not full_name_in(
            "\n".join([
                strip_managed(str(shot.get("text") or "")),
                str(structured.get("action") or ""),
                str(structured.get("beats") or ""),
            ]),
            name,
        ):
            continue
        visible.append(name)
    visible_keys = {name.casefold() for name in visible}
    faces = []
    for ident in belonging:
        name = str(ident.get("name") or "").strip()
        if name and name.casefold() in visible_keys:
            faces.append(ident)
    excluded = list(film_excluded)
    for ident in belonging:
        name = str(ident.get("name") or "").strip()
        if name and name.casefold() not in visible_keys:
            excluded.append({
                **ident,
                "reason": "outside this scene's visible cast",
                "shot_id": str(shot.get("id") or ""),
            })
    return {
        "mode": mode,
        "visible_names": visible,
        "faces": faces,
        "bound_ids": bound_ids,
        "excluded": excluded,
        "speaker": speaker,
    }


def identity_cleanup_preview(lib: dict[str, Any]) -> dict[str, Any]:
    _kept, excluded = belonging_identities(lib)
    scenes = []
    for shot in lib.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        scope = scene_scope(shot, lib)
        scene_excluded = [row for row in scope["excluded"] if row.get("shot_id") == str(shot.get("id") or "") or not row.get("shot_id")]
        if scene_excluded:
            scenes.append({
                "shot_id": shot.get("id"),
                "excluded": scene_excluded,
            })
    return {
        "remove": excluded,
        "scenes": scenes,
        "kept": [item.get("name") for item in _kept],
    }


def apply_identity_cleanup(lib: dict[str, Any]) -> dict[str, Any]:
    kept, _excluded = belonging_identities(lib)
    lib["identities"] = kept
    return lib


def clean_reveals(raw: Any) -> list[dict[str, Any]]:
    rows = raw if isinstance(raw, list) else []
    out = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        fact = str(item.get("fact") or "").strip()
        if not fact:
            continue
        aliases = item.get("aliases") if isinstance(item.get("aliases"), list) else []
        names = [fact] + [str(alias).strip() for alias in aliases if str(alias).strip()]
        out.append({
            "fact": fact,
            "aliases": list(dict.fromkeys(names)),
            "shot_id": str(item.get("shot_id") or "").strip(),
            "section_id": str(item.get("section_id") or "").strip(),
            "from_index": item.get("from_index"),
        })
    return out


def clean_events(raw: Any) -> list[dict[str, Any]]:
    rows = raw if isinstance(raw, list) else []
    out = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        field = str(item.get("field") or "").strip().lower()
        if field not in STATE_FIELDS:
            continue
        character = str(item.get("character") or item.get("character_id") or "").strip()
        if not character:
            continue
        try:
            at = float(item.get("at") if item.get("at") is not None else item.get("at_sec") or 0)
        except (TypeError, ValueError):
            at = 0.0
        ends = str(item.get("ends") or "change").strip().lower()
        if ends not in ("change", "reset"):
            ends = "change"
        out.append({
            "at": at,
            "character": character,
            "field": field,
            "value": "" if ends == "reset" else str(item.get("value") or "").strip(),
            "ends": ends,
        })
    out.sort(key=lambda row: (row["at"], row["character"], row["field"]))
    return out


def copy_shot_direction(src: dict[str, Any], dest: dict[str, Any]) -> None:
    events = clean_events(src.get("state_events"))
    if events:
        dest["state_events"] = events
    physical = physical_choreography.clean_physical_events(src.get("physical_events"))
    if physical:
        dest["physical_events"] = physical
    local_objects = src.get("local_objects")
    if isinstance(local_objects, list) and local_objects:
        dest["local_objects"] = deepcopy(local_objects)
    for key in ("withheld", "reveal"):
        values = src.get(key)
        if isinstance(values, list):
            cleaned = [str(item).strip() for item in values if str(item).strip()]
            if cleaned:
                dest[key] = cleaned
    for key in ("produced_direction_signature", "direction_signature"):
        value = str(src.get(key) or "").strip()
        if value:
            dest[key] = value
    if src.get("stale") is True:
        dest["stale"] = True
    for key in ("entry_state", "exit_state"):
        if isinstance(src.get(key), dict):
            dest[key] = deepcopy(src[key])


def direction_active(lib: dict[str, Any]) -> bool:
    if rules_active(lib.get("film_rules")):
        return True
    if clean_reveals(lib.get("audience_reveals")):
        return True
    for shot in lib.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        if clean_events(shot.get("state_events")) or shot.get("withheld") or shot.get("reveal"):
            return True
        if physical_choreography.clean_physical_events(shot.get("physical_events")):
            return True
    return False


def _character_key(name: str, identities: list[dict[str, str]]) -> str:
    needle = name.strip().casefold()
    for item in identities:
        if item.get("id") and item["id"].casefold() == needle:
            return item["id"]
        if item.get("name") and item["name"].casefold() == needle:
            return item.get("id") or item["name"]
    return name.strip()


def _blank_state() -> dict[str, str]:
    return {field: "" for field in STATE_FIELDS}


def _shot_duration(shot: dict[str, Any], default: int) -> float:
    try:
        return float(shot.get("durationSec") or shot.get("duration") or default or 5)
    except (TypeError, ValueError):
        return float(default or 5)


def _visible_names(shot: dict[str, Any], lib: dict[str, Any] | None = None) -> list[str]:
    if lib is not None:
        return list(scene_scope(shot, lib).get("visible_names") or [])
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    if "visible_characters" in structured:
        return _split_names(structured.get("visible_characters"))
    return _split_names(structured.get("character"))


def compute_states(lib: dict[str, Any]) -> list[dict[str, Any]]:
    identities, _excluded = belonging_identities(lib)
    default_duration = int(lib.get("duration") or 5)
    current: dict[str, dict[str, str]] = {}
    for ident in identities:
        key = ident.get("id") or ident.get("name") or ""
        if key:
            current[key] = _blank_state()
    rows = []
    for index, shot in enumerate(lib.get("shots") or []):
        if not isinstance(shot, dict):
            continue
        entry = deepcopy(current)
        events = [] if shot.get("enabled") is False else clean_events(shot.get("state_events"))
        duration = _shot_duration(shot, default_duration)
        timeline: list[tuple[float, int, dict[str, Any]]] = []
        for event in events:
            if event["at"] > duration + 1e-6:
                continue
            timeline.append((event["at"], 0, {"kind": "manual", **event}))
        if shot.get("enabled") is not False:
            for physical in physical_choreography.shot_events(lib, index):
                moment = physical.get("at")
                if moment is None or moment < -1e-6 or moment > duration + 1e-6:
                    moment = physical.get("end")
                if moment is None or moment < -1e-6 or moment > duration + 1e-6:
                    continue
                for change in physical_choreography.derived_state_changes(physical):
                    timeline.append((float(moment), 1, {"kind": "derived", **change}))
        timeline.sort(key=lambda item: (item[0], item[1]))
        for _at, _order, event in timeline:
            key = _character_key(event["character"], identities)
            current.setdefault(key, _blank_state())
            if event["ends"] == "reset":
                current[key][event["field"]] = ""
            else:
                current[key][event["field"]] = event["value"]
        rows.append({
            "index": index,
            "id": str(shot.get("id") or ""),
            "enabled": shot.get("enabled") is not False,
            "mode": "continue" if shot.get("mode") == "continue" else "t2v",
            "entry_state": deepcopy(entry),
            "exit_state": deepcopy(current),
            "events": events,
            "duration": duration,
        })
        if shot.get("enabled") is False:
            current = deepcopy(entry)
            rows[-1]["exit_state"] = deepcopy(entry)
    return rows


def _reveal_index(reveal: dict[str, Any], shots: list[Any]) -> int | None:
    shot_id = reveal.get("shot_id") or ""
    section_id = reveal.get("section_id") or ""
    for index, shot in enumerate(shots):
        if not isinstance(shot, dict):
            continue
        if shot_id and str(shot.get("id") or "") == shot_id:
            return index
        if section_id and str(shot.get("section_id") or shot.get("id") or "") == section_id:
            return index
    raw = reveal.get("from_index")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def withheld_for_shot(lib: dict[str, Any], index: int) -> list[str]:
    shots = [shot for shot in (lib.get("shots") or []) if isinstance(shot, dict)]
    facts: list[str] = []
    for reveal in clean_reveals(lib.get("audience_reveals")):
        start = _reveal_index(reveal, shots)
        if start is None or index < start:
            facts.extend(reveal["aliases"])
    shot = shots[index] if 0 <= index < len(shots) else {}
    for item in shot.get("withheld") or []:
        text = str(item).strip()
        if text:
            facts.append(text)
    # A fact revealed on this shot is allowed here.
    allowed = {str(item).strip().casefold() for item in (shot.get("reveal") or []) if str(item).strip()}
    for reveal in clean_reveals(lib.get("audience_reveals")):
        start = _reveal_index(reveal, shots)
        if start == index:
            allowed.update(alias.casefold() for alias in reveal["aliases"])
    return [fact for fact in dict.fromkeys(facts) if fact.casefold() not in allowed]


def strip_withheld(text: str, facts: list[str]) -> str:
    if not text or not facts:
        return text
    kept = []
    for sentence in _SENTENCE.split(text):
        blob = sentence.casefold()
        if any(fact.casefold() in blob for fact in facts if fact):
            continue
        kept.append(sentence)
    cleaned = " ".join(part.strip() for part in kept if part.strip())
    for fact in facts:
        if fact:
            cleaned = re.sub(re.escape(fact), "", cleaned, flags=re.I)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def strip_managed(text: str) -> str:
    return _MANAGED.sub("", text or "").strip()


def _format_state(
    state: dict[str, dict[str, str]],
    identities: list[dict[str, str]],
    allowed: set[str] | None = None,
) -> str:
    names = {(item.get("id") or item.get("name")): item.get("name") or item.get("id") for item in identities}
    allowed_keys = None
    if allowed is not None:
        allowed_keys = {item.casefold() for item in allowed}
        for item in identities:
            if str(item.get("name") or "").casefold() in allowed_keys or str(item.get("id") or "").casefold() in allowed_keys:
                allowed_keys.add(str(item.get("id") or "").casefold())
                allowed_keys.add(str(item.get("name") or "").casefold())
    lines = []
    for key, fields in state.items():
        label = names.get(key) or key
        if allowed_keys is not None and str(key).casefold() not in allowed_keys and str(label).casefold() not in allowed_keys:
            continue
        bits = [f"{field}: {fields[field]}" for field in STATE_FIELDS if fields.get(field)]
        if bits:
            lines.append(f"{label}: " + "; ".join(bits))
    return " | ".join(lines)


def _second_rows(shot: dict[str, Any], duration: float) -> list[str]:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    beats = str(structured.get("beats") or "")
    rows = [line.strip() for line in beats.splitlines() if line.strip()]
    if rows:
        return rows
    whole = max(1, int(duration))
    action = str(structured.get("action") or shot.get("text") or "The shot holds.").strip()
    camera = str(structured.get("camera") or structured.get("camera_framing") or "the established camera").strip()
    return [
        f"{sec}–{sec + 1} s | {action} Camera: {camera}."
        for sec in range(whole)
    ]


def _axis_note(shot: dict[str, Any], previous: dict[str, Any] | None, rules: dict[str, str]) -> str:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    facing = str(structured.get("facing") or "").strip()
    prev_facing = ""
    if isinstance(previous, dict):
        prev_struct = previous.get("structured") if isinstance(previous.get("structured"), dict) else {}
        prev_facing = str(prev_struct.get("facing") or "").strip()
    bits = []
    if rules.get("camera_axis"):
        bits.append("AXIS: " + rules["camera_axis"])
    if facing and prev_facing and facing.casefold() != prev_facing.casefold():
        bits.append(f"AXIS CHANGE: screen direction moves from {prev_facing} to {facing}. Show the travel; do not flip sides off-screen.")
    elif facing:
        bits.append("SCREEN DIRECTION: " + facing)
    return " ".join(bits)


def _physical_note(shot: dict[str, Any], events: list[dict[str, Any]]) -> str:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    blob = " ".join([
        str(structured.get("action") or ""),
        str(shot.get("text") or ""),
        " ".join(event.get("value") or "" for event in events),
    ])
    if not events and not _PHYSICAL.search(blob):
        return ""
    return (
        "PHYSICAL ACTION: preparation, then contact, then the visible result, then recovery. "
        "Keep the result in the end frame."
    )


def _dialogue_note(shot: dict[str, Any], silent: bool) -> str:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    dialogue = str(structured.get("dialogue") or "").strip()
    speaker = str(structured.get("speaker") or structured.get("character") or "").strip()
    tagged = _DIALOGUE_TAG.findall(str(shot.get("text") or ""))
    if silent or (not dialogue and not tagged):
        audio = str(structured.get("audio") or "").strip()
        ambience = f" Keep ambience: {audio}." if audio else " Keep only non-vocal ambience and Foley."
        return "DIALOGUE: none. Nobody speaks." + ambience
    words = dialogue or " ".join(tagged)
    who = speaker or "the named speaker"
    return f"DIALOGUE: only {who} says exactly: {words}. No other speech."


def references_for_shot(shot: dict[str, Any], lib: dict[str, Any], refs_dir: Path | None = None) -> list[dict[str, Any]]:
    scope = scene_scope(shot, lib)
    visible = {name.casefold() for name in scope.get("visible_names") or []}
    bindings = shot.get("bindings") if isinstance(shot.get("bindings"), list) else None
    bound_ids = {str(item.get("asset_id") or "") for item in (bindings or []) if isinstance(item, dict)}
    rows = []
    groups = (
        ("characters", "identity"),
        ("creatures", "identity"),
        ("vehicles", "identity"),
        ("locations", "place"),
    )
    for group, role in groups:
        for asset in lib.get(group) or []:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "").strip()
            aid = str(asset.get("id") or "")
            intentional = bool(bound_ids and aid in bound_ids)
            if group != "locations" and name.casefold() not in visible and not intentional:
                continue
            if bound_ids and aid not in bound_ids and group == "locations":
                continue
            if group == "locations" and not bound_ids:
                structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
                location = str(structured.get("location") or "").strip()
                blob = original_user_text(shot)
                if location and name.casefold() != location.casefold():
                    continue
                if not location and name and not full_name_in(blob, name):
                    continue
            files = []
            if asset.get("image"):
                files.append(str(asset.get("image")))
            for image in asset.get("images") or []:
                if isinstance(image, str) and image.strip():
                    files.append(image.strip())
                elif isinstance(image, dict):
                    file = str(image.get("file") or image.get("image") or "").strip()
                    if file:
                        files.append(file)
            files = list(dict.fromkeys(files))
            missing = []
            if refs_dir is not None:
                for file in files:
                    path = Path(file)
                    if not path.is_file():
                        path = refs_dir / Path(file).name
                    if not path.is_file():
                        missing.append(file)
            if not files:
                continue
            rows.append({
                "asset_id": aid,
                "name": name,
                "role": role if group != "characters" else "identity",
                "files": files,
                "missing": missing,
            })
    location_name = ""
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    location_name = str(structured.get("location") or "").strip()
    if location_name:
        rows = [
            row for row in rows
            if row["role"] != "place" or row["name"].casefold() == location_name.casefold()
        ]
    return rows


def _signature(payload: dict[str, Any]) -> str:
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def compile_shot_prompt(
    shot: dict[str, Any],
    lib: dict[str, Any],
    *,
    index: int,
    silent: bool = False,
    previous: dict[str, Any] | None = None,
    budget: int = PROMPT_BUDGET,
) -> str:
    user_text = strip_managed(str(shot.get("text") or ""))
    if not direction_active(lib):
        return user_text
    rules = clean_rules(lib.get("film_rules"))
    identities, _excluded = belonging_identities(lib)
    scope = scene_scope(shot, lib)
    states = compute_states(lib)
    state = next((row for row in states if row["index"] == index), None) or {
        "entry_state": {}, "exit_state": {}, "events": [], "duration": _shot_duration(shot, int(lib.get("duration") or 5)),
        "mode": shot.get("mode") or "t2v",
    }
    facts = withheld_for_shot(lib, index)
    visible_text = strip_withheld(user_text, facts)
    lines = [MANAGED_BEGIN]
    if rules_active(rules):
        lines.append("FILM RULES:")
        labels = {
            "visual_language": "LOOK",
            "lighting": "LIGHT",
            "world_physics": "WORLD",
            "camera_axis": "AXIS",
            "performance": "ACTING",
            "sound": "SOUND",
            "audience": "AUDIENCE",
        }
        for key in RULE_FIELDS:
            if rules[key]:
                value = strip_withheld(rules[key], facts)
                if value:
                    lines.append(f"{labels[key]}: {value}")
    identity_bits = []
    allowed = set(scope.get("visible_names") or [])
    for ident in scope.get("faces") or []:
        face = ident.get("face") or ""
        identity_bits.append(f"{ident.get('name')}: stable face/identity" + (f" ({face})" if face else ""))
    if identity_bits:
        lines.append("IDENTITY: " + " | ".join(identity_bits))
    entry = _format_state(state.get("entry_state") or {}, identities, allowed)
    exit_state = _format_state(state.get("exit_state") or {}, identities, allowed)
    if entry:
        lines.append("ENTRY STATE: " + entry)
    if state.get("events"):
        for event in state["events"]:
            lines.append(
                f"EVENT {event['at']:g}s: {event['character']} {event['field']} "
                f"{'reset' if event['ends'] == 'reset' else '-> ' + event['value']}"
            )
    if exit_state:
        lines.append("EXIT STATE: " + exit_state)
    mode = "continue" if shot.get("mode") == "continue" else "t2v"
    if mode == "continue":
        lines.append("TRANSITION: continuous continuation. Open on the previous end frame. Do not replay the previous action.")
    else:
        lines.append("TRANSITION: cut. New camera setup. Carry identity and continuing state; do not reset damage, wardrobe, or held objects.")
    axis = _axis_note(shot, previous, rules)
    if axis:
        lines.append(axis)
    bundle = physical_choreography.prompt_bundle(lib, index, shot)
    physical = "" if bundle["active"] else _physical_note(shot, state.get("events") or [])
    if physical:
        lines.append(physical)
    fight_plan = physical_choreography.fight_camera_plan(shot, lib, index)
    if fight_plan:
        lines.append(fight_plan)
    elif bundle["camera"]:
        lines.append(bundle["camera"])
    world = clean_rules(lib.get("film_rules")).get("world_physics") or ""
    if bundle["active"] and world:
        lines.append("WORLD EXCEPTION: follow the film physics rule when it overrides ordinary contact.")
    lines.append("SECONDS:")
    duration = float(state.get("duration") or 5)
    lines.extend(physical_choreography.merge_second_rows(
        _second_rows(shot, duration),
        bundle["timed"],
        duration,
    ))
    lines.append(_dialogue_note(shot, silent))
    refs = references_for_shot(shot, lib)
    if refs:
        lines.append("REFERENCES: " + "; ".join(
            f"{row['name']} as {row['role']}" for row in refs
        ))
    try:
        from .director_phase2 import prompt_reference_block
        block = prompt_reference_block(shot, lib)
        if block and block not in "\n".join(lines):
            lines.append(block)
    except Exception:
        pass
    lines.append(MANAGED_END)
    managed = "\n".join(lines)
    prompt = (managed + "\n\n" + visible_text).strip()
    if len(prompt) > budget:
        raise FilmDirectionError(
            f"Production prompt is {len(prompt)} characters; budget is {budget}. Shorten the shot or the film rules."
        )
    return prompt


def apply(lib: dict[str, Any], *, refs_dir: Path | None = None) -> dict[str, Any]:
    lib["film_rules"] = clean_rules(lib.get("film_rules"))
    lib["audience_reveals"] = clean_reveals(lib.get("audience_reveals"))
    physical_choreography.unique_event_ids(lib)
    if not direction_active(lib):
        if "identities" in lib and not lib.get("identities"):
            lib["identities"] = []
        elif "identities" not in lib:
            lib.pop("identities", None)
        for shot in lib.get("shots") or []:
            if isinstance(shot, dict):
                shot.pop("entry_state", None)
                shot.pop("exit_state", None)
                shot.pop("stale", None)
                shot.pop("production_prompt", None)
        return lib
    lib["identities"] = stored_identities(lib)
    states = {row["id"] or str(row["index"]): row for row in compute_states(lib)}
    previous = None
    silent = str((lib.get("audio") or {}).get("mode") or "") == "silent"
    for index, shot in enumerate(lib.get("shots") or []):
        if not isinstance(shot, dict):
            continue
        shot["state_events"] = clean_events(shot.get("state_events"))
        physical = physical_choreography.clean_physical_events(shot.get("physical_events"))
        if physical:
            shot["physical_events"] = physical
        else:
            shot.pop("physical_events", None)
        row = states.get(str(shot.get("id") or "")) or states.get(str(index))
        if row:
            shot["entry_state"] = row["entry_state"]
            shot["exit_state"] = row["exit_state"]
        try:
            prompt = compile_shot_prompt(
                shot, lib, index=index, silent=silent, previous=previous,
            )
            shot.pop("direction_error", None)
        except FilmDirectionError as exc:
            prompt = str(shot.get("text") or "")
            shot["direction_error"] = str(exc)
        shot["production_prompt"] = prompt
        signature = _signature({
            "entry": shot.get("entry_state"),
            "exit": shot.get("exit_state"),
            "events": shot.get("state_events"),
            "physical": shot.get("physical_events") or [],
            "carry": physical_choreography.carry_into_shot(lib, index),
            "rules": lib.get("film_rules"),
            "text": shot.get("text"),
            "mode": shot.get("mode"),
            "enabled": shot.get("enabled") is not False,
        })
        previous_signature = str(shot.get("direction_signature") or "")
        produced = str(shot.get("produced_direction_signature") or "")
        if shot.get("selected_job") and not produced:
            shot["produced_direction_signature"] = previous_signature or signature
            produced = shot["produced_direction_signature"]
        shot["direction_signature"] = signature
        if shot.get("selected_job") and produced and produced != signature:
            shot["stale"] = True
        else:
            shot.pop("stale", None)
        shot["direction_references"] = references_for_shot(shot, lib, refs_dir)
        previous = shot
    return lib


def review(lib: dict[str, Any], *, refs_dir: Path | None = None) -> dict[str, Any]:
    working = apply(deepcopy(lib), refs_dir=refs_dir)
    checks = physical_choreography.validate_library(working, compute_states(working))
    shots = []
    missing = []
    for index, shot in enumerate(working.get("shots") or []):
        if not isinstance(shot, dict):
            continue
        refs = shot.get("direction_references") or references_for_shot(shot, working, refs_dir)
        for ref in refs:
            for file in ref.get("missing") or []:
                missing.append({"shot_id": shot.get("id"), "name": ref.get("name"), "file": file})
        shots.append({
            "id": shot.get("id"),
            "index": index,
            "mode": shot.get("mode"),
            "enabled": shot.get("enabled") is not False,
            "entry_state": shot.get("entry_state") or {},
            "exit_state": shot.get("exit_state") or {},
            "events": shot.get("state_events") or [],
            "physical_events": shot.get("physical_events") or [],
            "references": refs,
            "prompt": shot.get("production_prompt") or shot.get("text") or "",
            "stale": bool(shot.get("stale")),
            "error": shot.get("direction_error") or "",
            "user_text": shot.get("text") or "",
            "visible_cast": scene_scope(shot, working).get("visible_names") or [],
            "identity_exclusions": scene_scope(shot, working).get("excluded") or [],
        })
    _kept, film_excluded = belonging_identities(working)
    return {
        "active": direction_active(working),
        "film_rules": clean_rules(working.get("film_rules")),
        "shots": shots,
        "missing_files": missing,
        "physical_errors": checks["errors"],
        "physical_warnings": checks["warnings"],
        "identity_exclusions": film_excluded,
        "identity_cleanup": identity_cleanup_preview(working),
        "scene_continuity": scene_continuity.review_film(working),
    }


def production_prompt(shot: dict[str, Any], lib: dict[str, Any], silent: bool = False) -> str:
    shots = [item for item in (lib.get("shots") or []) if isinstance(item, dict)]
    index = next((i for i, item in enumerate(shots) if item.get("id") == shot.get("id")), 0)
    previous = shots[index - 1] if index else None
    compiled = compile_shot_prompt(shot, lib, index=index, silent=silent, previous=previous)
    if not direction_active(lib):
        return compiled
    checks = physical_choreography.validate_library(lib, compute_states(lib))
    shot_errors = [
        item for item in checks["errors"]
        if str(item.get("shot_id") or "") == str(shot.get("id") or "")
    ]
    if shot_errors:
        raise FilmDirectionError(shot_errors[0]["detail"])
    refs_dir = None
    try:
        from . import cinema
        refs_dir = cinema.REFS_DIR
    except Exception:
        refs_dir = None
    missing = []
    for ref in references_for_shot(shot, lib, refs_dir):
        missing.extend(ref.get("missing") or [])
    if missing:
        raise FilmDirectionError("Missing reference file: " + ", ".join(missing))
    return compiled
