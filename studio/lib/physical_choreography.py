"""Optional per-shot physical events for Director choreography.

Empty events leave the previous production prompt unchanged. Lasting results
are derived here and applied through the existing state calculation. This
module writes observable prompt lines; it does not verify rendered physics.
"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

OUTCOMES = ("hit", "block", "parry", "miss", "evade")
OUTCOME_ALIASES = {
    "hit": "hit",
    "isabet": "hit",
    "block": "block",
    "blok": "block",
    "parry": "parry",
    "savusturma": "parry",
    "savuşturma": "parry",
    "miss": "miss",
    "iska": "miss",
    "ıska": "miss",
    "evade": "evade",
    "dodge": "evade",
    "kacis": "evade",
    "kaçış": "evade",
}
DROP_ACTIONS = ("drop", "release", "set_down", "let_go", "throw", "bırak", "birak")
PICK_ACTIONS = ("pickup", "pick_up", "grab", "take", "hold", "al", "tut")
IMPACT_WORDS = re.compile(
    r"\b(hit|strike|impact|wound|injur|recoil|knock|shoulder hit|darbe|isabet|yaralan)\w*\b",
    re.I,
)
LIMB_WORDS = re.compile(
    r"\b(left|right|sol|sağ|sag)\b.{0,24}\b(hand|arm|leg|foot|el|kol|bacak|ayak)\b|"
    r"\b(hand|arm|leg|foot|el|kol|bacak|ayak)\b",
    re.I,
)
UNUSABLE = re.compile(r"\b(unusable|bound|injured|broken|limp|kullanılamaz|yaralı|bağlı)\b", re.I)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any) -> str:
    return str(value or "").strip()


def clean_physical_events(raw: Any) -> list[dict[str, Any]]:
    rows = raw if isinstance(raw, list) else []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(rows):
        if not isinstance(item, dict):
            continue
        action = _text(item.get("action"))
        actor = _text(item.get("actor_id") or item.get("actor"))
        ident = _text(item.get("id"))
        if not action and not actor and not ident:
            continue
        ident = ident or f"event-{index + 1}"
        if ident in seen:
            ident = f"{ident}-{index + 1}"
        seen.add(ident)
        outcome = OUTCOME_ALIASES.get(_text(item.get("outcome")).casefold(), _text(item.get("outcome")).casefold())
        start = _num(item.get("start"), 0.0)
        at = _num(item.get("at"), start)
        end = _num(item.get("end"), at)
        row = {
            "id": ident,
            "start": start,
            "at": at,
            "end": end,
            "trigger": _text(item.get("trigger")),
            "actor_id": actor,
            "target_id": _text(item.get("target_id") or item.get("target")),
            "action": action,
            "effector": _text(item.get("effector")),
            "target_area": _text(item.get("target_area")),
            "outcome": outcome,
            "contact_surface": _text(item.get("contact_surface")),
            "direction": _text(item.get("direction")),
            "reaction": _text(item.get("reaction")),
            "recovery": _text(item.get("recovery")),
            "environment": _text(item.get("environment")),
            "support": _text(item.get("support") or item.get("support_foot")),
            "held": _text(item.get("held") or item.get("object")),
            "result_damage": _text(item.get("result_damage")),
            "start_position": _text(item.get("start_position")),
            "path": _text(item.get("path")),
            "nearest_pass": _text(item.get("nearest_pass")),
            "defense": _text(item.get("defense")),
            "enabled": item.get("enabled") is not False,
        }
        out.append(row)
    out.sort(key=lambda row: (row["start"], row["at"], row["id"]))
    return out


def unique_event_ids(lib: dict[str, Any]) -> None:
    seen: set[str] = set()
    for shot in lib.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        events = clean_physical_events(shot.get("physical_events"))
        for index, event in enumerate(events):
            ident = event["id"]
            if ident in seen:
                ident = f"{shot.get('id') or 'shot'}-{ident}-{index + 1}"
                event["id"] = ident
            seen.add(ident)
        if events:
            shot["physical_events"] = events
        else:
            shot.pop("physical_events", None)


def library_has_physical(lib: dict[str, Any]) -> bool:
    for shot in lib.get("shots") or []:
        if isinstance(shot, dict) and clean_physical_events(shot.get("physical_events")):
            return True
    return False


def remint_event_ids(events: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    copied = []
    for index, event in enumerate(clean_physical_events(events)):
        row = dict(event)
        row["id"] = f"{prefix}-{index + 1}"
        copied.append(row)
    return copied


def known_ids(lib: dict[str, Any], shot: dict[str, Any] | None = None) -> dict[str, str]:
    found: dict[str, str] = {}
    for group in ("characters", "creatures", "vehicles", "locations"):
        for asset in lib.get(group) or []:
            if not isinstance(asset, dict):
                continue
            name = _text(asset.get("name"))
            ident = _text(asset.get("id")) or name
            if ident:
                found[ident.casefold()] = name or ident
            if name:
                found[name.casefold()] = name
    local = []
    if isinstance(shot, dict):
        local = shot.get("local_objects") or shot.get("objects") or []
    if isinstance(local, list):
        for item in local:
            if isinstance(item, dict):
                ident = _text(item.get("id") or item.get("name"))
                name = _text(item.get("name") or item.get("id"))
            else:
                ident = _text(item)
                name = ident
            if ident:
                found[ident.casefold()] = name or ident
    return found


def _resolve(token: str, catalog: dict[str, str]) -> str:
    if not token:
        return ""
    return catalog.get(token.casefold(), "")


def _shot_duration(shot: dict[str, Any], default: float) -> float:
    try:
        return float(shot.get("durationSec") or shot.get("duration") or default or 5)
    except (TypeError, ValueError):
        return float(default or 5)


def _hand_key(effector: str) -> str:
    blob = effector.casefold()
    side = "left" if re.search(r"\b(left|sol)\b", blob) else "right" if re.search(r"\b(right|sağ|sag)\b", blob) else ""
    if "hand" in blob or "el" in blob or side:
        return side or "hand"
    return ""


def _held_name(event: dict[str, Any]) -> str:
    if event.get("held"):
        return event["held"]
    effector = event.get("effector") or ""
    match = re.search(r"holding\s+(.+)$", effector, re.I)
    if match:
        return match.group(1).strip()
    return ""


def derived_state_changes(event: dict[str, Any]) -> list[dict[str, str]]:
    if not event.get("enabled", True):
        return []
    action = (event.get("action") or "").casefold()
    changes = []
    held = _held_name(event)
    if any(token in action for token in DROP_ACTIONS) and (held or event.get("target_id")):
        changes.append({
            "character": event.get("actor_id") or "",
            "field": "held",
            "value": "",
            "ends": "reset",
        })
    elif any(token in action for token in PICK_ACTIONS) and held:
        changes.append({
            "character": event.get("actor_id") or "",
            "field": "held",
            "value": held,
            "ends": "change",
        })
    if event.get("result_damage") and event.get("outcome") == "hit" and event.get("target_id"):
        changes.append({
            "character": event["target_id"],
            "field": "damage",
            "value": event["result_damage"],
            "ends": "change",
        })
    return [row for row in changes if row["character"]]


def carry_into_shot(lib: dict[str, Any], index: int) -> list[dict[str, Any]]:
    shots = [shot for shot in (lib.get("shots") or []) if isinstance(shot, dict)]
    if index <= 0 or index >= len(shots):
        return []
    shot = shots[index]
    if shot.get("mode") != "continue" or shot.get("enabled") is False:
        return []
    start = index
    while start > 0 and shots[start].get("mode") == "continue":
        start -= 1
    default = float(lib.get("duration") or 5)
    elapsed = 0.0
    for cursor in range(start, index):
        if shots[cursor].get("enabled") is False:
            return []
        elapsed += _shot_duration(shots[cursor], default)
    carried = []
    origin = 0.0
    for cursor in range(start, index):
        previous = shots[cursor]
        for event in clean_physical_events(previous.get("physical_events")):
            if not event.get("enabled", True):
                continue
            abs_end = origin + event["end"]
            abs_at = origin + event["at"]
            if abs_end <= elapsed + 1e-6 and abs_at <= elapsed + 1e-6:
                continue
            carried.append({
                **event,
                "carry": True,
                "start": origin + event["start"] - elapsed,
                "at": abs_at - elapsed,
                "end": abs_end - elapsed,
                "source_id": event["id"],
            })
        origin += _shot_duration(previous, default)
    return carried


def shot_events(lib: dict[str, Any], index: int) -> list[dict[str, Any]]:
    shots = [shot for shot in (lib.get("shots") or []) if isinstance(shot, dict)]
    if index < 0 or index >= len(shots):
        return []
    shot = shots[index]
    if shot.get("enabled") is False:
        return []
    own = [event for event in clean_physical_events(shot.get("physical_events")) if event.get("enabled", True)]
    return carry_into_shot(lib, index) + own


def _issue(level: str, shot: dict[str, Any], second: float, detail: str) -> dict[str, Any]:
    return {
        "level": level,
        "kind": "physical",
        "shot_id": shot.get("id"),
        "second": round(float(second), 3),
        "detail": detail,
    }


def validate_library(lib: dict[str, Any], states: list[dict[str, Any]] | None = None) -> dict[str, list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    shots = [shot for shot in (lib.get("shots") or []) if isinstance(shot, dict)]
    default = float(lib.get("duration") or 5)
    state_by_id = {row.get("id"): row for row in (states or [])}
    held_now: dict[tuple[str, str], str] = {}
    for index, shot in enumerate(shots):
        if shot.get("enabled") is False:
            continue
        catalog = known_ids(lib, shot)
        duration = _shot_duration(shot, default)
        next_continue = index + 1 < len(shots) and shots[index + 1].get("mode") == "continue"
        events = [event for event in clean_physical_events(shot.get("physical_events")) if event.get("enabled", True)]
        entry = (state_by_id.get(str(shot.get("id") or "")) or {}).get("entry_state") or {}
        windows: list[tuple[str, str, float, float, str]] = []
        for event in events:
            label = event["id"]
            if not (event["start"] <= event["at"] <= event["end"]):
                errors.append(_issue("error", shot, event["at"], f"{label}: start, contact and end must stay in order"))
            if event["start"] < -1e-6 or event["at"] < -1e-6:
                errors.append(_issue("error", shot, event["at"], f"{label}: time is before this section"))
            overflow = event["end"] > duration + 1e-6 or event["at"] > duration + 1e-6
            if overflow and not next_continue:
                errors.append(_issue("error", shot, event["at"], f"{label}: time exceeds this section"))
            if not event["actor_id"] or not event["action"]:
                errors.append(_issue("error", shot, event["at"], f"{label}: actor and action are required"))
            elif event["actor_id"] and not _resolve(event["actor_id"], catalog):
                errors.append(_issue("error", shot, event["at"], f"{label}: unknown actor {event['actor_id']}"))
            if event["target_id"] and not _resolve(event["target_id"], catalog):
                errors.append(_issue("error", shot, event["at"], f"{label}: unknown target {event['target_id']}"))
            outcome = event.get("outcome") or ""
            if outcome and outcome not in OUTCOMES:
                errors.append(_issue("error", shot, event["at"], f"{label}: unknown outcome {outcome}"))
            blob = " ".join([event.get("reaction") or "", event.get("environment") or "", event.get("contact_surface") or "", event.get("result_damage") or ""])
            if outcome in ("miss", "evade") and (event.get("contact_surface") or IMPACT_WORDS.search(blob) or event.get("result_damage")):
                errors.append(_issue("error", shot, event["at"], f"{label}: a miss or evade cannot keep an impact result"))
            if outcome == "block" and not event.get("contact_surface"):
                warnings.append(_issue("warning", shot, event["at"], f"{label}: block needs the defending surface"))
            if outcome == "hit" and event.get("contact_surface") and event.get("target_area") and event["contact_surface"].casefold() == event["target_area"].casefold():
                warnings.append(_issue("warning", shot, event["at"], f"{label}: contact surface repeats the intended target"))
            actor_state = entry.get(event["actor_id"]) or entry.get(_resolve(event["actor_id"], catalog)) or {}
            limb_blob = " ".join(str(actor_state.get(field) or "") for field in ("damage", "constraint"))
            if event.get("effector") and limb_blob and UNUSABLE.search(limb_blob):
                effector_limb = LIMB_WORDS.search(event["effector"])
                if effector_limb and effector_limb.group(0).casefold() in limb_blob.casefold():
                    errors.append(_issue("error", shot, event["at"], f"{label}: effector limb is not usable"))
            hand = _hand_key(event.get("effector") or "")
            held = _held_name(event)
            if hand and held:
                key = (event["actor_id"], hand)
                previous = held_now.get(key)
                if previous and previous.casefold() != held.casefold() and not any(token in (event.get("action") or "").casefold() for token in DROP_ACTIONS):
                    errors.append(_issue("error", shot, event["start"], f"{label}: {hand} hand already holds {previous}"))
                windows.append((event["actor_id"], hand, event["start"], event["end"], held))
                if any(token in (event.get("action") or "").casefold() for token in DROP_ACTIONS):
                    held_now.pop(key, None)
                else:
                    held_now[key] = held
            if (event["end"] - event["start"]) < 0.35 and re.search(r"\b(heavy|slow|ağır|agir)\b", (event.get("action") or "") + " " + (event.get("trigger") or ""), re.I):
                warnings.append(_issue("warning", shot, event["start"], f"{label}: heavy action has little time"))
            if not event.get("reaction"):
                warnings.append(_issue("warning", shot, event["at"], f"{label}: reaction is empty"))
            handwritten = " ".join([
                str((shot.get("structured") or {}).get("action") or "") if isinstance(shot.get("structured"), dict) else "",
                str((shot.get("structured") or {}).get("beats") or "") if isinstance(shot.get("structured"), dict) else "",
                str(shot.get("text") or ""),
            ])
            second_rows = [
                line for line in handwritten.splitlines()
                if re.match(rf"\s*{int(event['at'])}\b", line)
            ]
            conflict_blob = " ".join(second_rows) or handwritten
            if outcome in ("miss", "evade") and IMPACT_WORDS.search(conflict_blob):
                warnings.append(_issue(
                    "warning", shot, event["at"],
                    f"{label}: handwritten motion conflicts with a {outcome} at this second",
                ))
            if outcome == "hit" and re.search(r"\b(miss|evade|passes clear|ıska|kaçış)\b", conflict_blob, re.I):
                warnings.append(_issue(
                    "warning", shot, event["at"],
                    f"{label}: handwritten motion conflicts with a hit at this second",
                ))
            for change in derived_state_changes(event):
                for manual in shot.get("state_events") or []:
                    if not isinstance(manual, dict):
                        continue
                    if _text(manual.get("character") or manual.get("character_id")).casefold() != change["character"].casefold():
                        continue
                    if _text(manual.get("field")).casefold() != change["field"]:
                        continue
                    manual_at = _num(manual.get("at"), 0.0)
                    if manual_at + 1e-6 < event["at"]:
                        continue
                    manual_value = "" if _text(manual.get("ends")).casefold() == "reset" else _text(manual.get("value"))
                    if manual_value.casefold() != change["value"].casefold():
                        warnings.append(_issue(
                            "warning",
                            shot,
                            event["at"],
                            f"{label}: manual {change['field']} conflicts with the physical result",
                        ))
        for i, left in enumerate(windows):
            for right in windows[i + 1:]:
                if left[0] == right[0] and left[1] == right[1] and left[4].casefold() != right[4].casefold():
                    if left[2] < right[3] and right[2] < left[3]:
                        errors.append(_issue("error", shot, max(left[2], right[2]), f"{left[1]} hand holds two objects at once"))
    return {"errors": errors, "warnings": warnings}


def _name(token: str, catalog: dict[str, str]) -> str:
    return _resolve(token, catalog) or token or "the actor"


def event_lines(event: dict[str, Any], catalog: dict[str, str], *, duration: float, carry: bool = False) -> list[tuple[float, str]]:
    actor = _name(event.get("actor_id") or "", catalog)
    target = _name(event.get("target_id") or "", catalog) if event.get("target_id") else ""
    effector = event.get("effector") or "the acting limb"
    direction = f" Direction: {event['direction']}." if event.get("direction") else ""
    support = f" Support: {event['support']}." if event.get("support") else ""
    lines: list[tuple[float, str]] = []
    local_start = event["start"]
    local_at = event["at"]
    local_end = event["end"]
    if carry or local_start < 0:
        phase = "recovery" if local_at < 0 else "contact" if local_start < 0 <= local_at else "preparation"
        lines.append((0.0, (
            f"CONTINUE {event.get('source_id') or event['id']}: open in the {phase} already underway. "
            f"Keep {actor}'s support, direction and held object. Do not restart the action."
            f"{direction}{support}"
        )))
    start_pos = f" Start: {event['start_position']}." if event.get("start_position") else ""
    path = f" Path: {event['path']}." if event.get("path") else ""
    if 0 <= local_start < duration:
        trigger = event.get("trigger") or f"{actor} begins {event.get('action') or 'the action'}"
        defense = ""
        if event.get("outcome") == "evade":
            spoken = event.get("defense") or (
                f"{target or 'The target'} starts the defense before the approach arrives."
            )
            defense = " " + spoken.rstrip(".") + "."
        lines.append((local_start, (
            f"{local_start:g}s PREP: {trigger}. {actor} uses {effector}"
            + (f" toward {target}" if target else "")
            + f".{direction}{support}{start_pos}{path}{defense} The action is still preparing."
        )))
    if 0 <= local_at < duration:
        outcome = event.get("outcome") or ""
        intended = event.get("target_area") or "the intended target"
        surface = event.get("contact_surface") or ""
        nearest = event.get("nearest_pass") or ""
        if outcome == "hit":
            contact = f"{actor}'s {effector} lands on {target or 'the target'} at {intended}."
            sound = "A short contact sound matches the visible hit."
        elif outcome == "block":
            guard = surface or "the guard"
            contact = (
                f"{actor} aims toward {intended}. The contact surface is {guard}. "
                f"Load transfers into {guard}. The body stays clear."
            )
            sound = "The sound is the guard taking the load."
        elif outcome == "parry":
            guard = surface or "the defending edge"
            contact = (
                f"{actor}'s {effector} is turned aside on {guard}. {intended} stays clear. "
                "The path changes direction after that contact."
            )
            sound = "A brief deflection sound only."
        elif outcome == "evade":
            gap = nearest or f"the visible gap beside {intended}"
            contact = (
                f"{target or 'The target'} leaves the line before the pass. "
                f"{actor}'s {effector} passes through {gap}. "
                f"{intended} stays clear. Nothing is struck."
            )
            sound = "Only cloth, breath and the ground are heard."
        elif outcome == "miss":
            gap = nearest or f"outside {intended}"
            contact = (
                f"{actor}'s {effector} travels {gap} and misses {target or 'the target'}. "
                "The target does not have to move. Nothing is struck."
            )
            sound = "Only the swing, cloth and the ground are heard."
        else:
            held = _held_name(event)
            contact = f"{actor} completes {event.get('action') or 'the action'} with {effector}."
            if surface:
                contact += f" The acting surface is {surface}."
            if target:
                contact += f" The other party is {target}."
            if held and any(token in (event.get("action") or "").casefold() for token in DROP_ACTIONS):
                contact += f" {held} leaves the hand and stays where it is released."
            sound = event.get("environment") or "The visible result stays with the action."
        reaction = event.get("reaction") or ""
        if outcome in ("miss", "evade") and IMPACT_WORDS.search(reaction):
            reaction = ""
        if outcome == "hit":
            react = f" After contact, weight transfers and {reaction}." if reaction else " After contact, weight transfers into the target."
        elif outcome in ("miss", "evade"):
            react = f" {reaction}." if reaction and not IMPACT_WORDS.search(reaction) else ""
        else:
            react = f" Reaction: {reaction}." if reaction else ""
        if event.get("outcome") in ("miss", "evade"):
            phase = "PASS"
        elif not event.get("outcome"):
            phase = "RESULT"
        else:
            phase = "CONTACT"
        lines.append((local_at, f"{local_at:g}s {phase}: {contact} {sound}{react}{direction}{path}"))
    if 0 <= local_end <= duration + 1e-6 and local_end >= 0:
        recovery = (event.get("recovery") or f"{actor} recovers balance").rstrip(".")
        environment = f" Environment: {event['environment']}." if event.get("environment") else ""
        lines.append((local_end, f"{local_end:g}s RECOVER: {recovery}.{environment}"))
    elif local_end > duration:
        lines.append((max(0.0, duration - 0.01), (
            f"END OF SECTION: {event.get('action') or 'the action'} is still unfinished. "
            f"Hold the current phase, support and held object for the continuation."
        )))
    return lines


FIGHT_OUTCOMES = {"hit", "block", "parry", "miss", "evade"}
FIGHT_SECTION_PLANS = (
    "CAMERA PLAN: camera inside the ropes, low three-quarter, chest height, looking along the punch line. "
    "Main move: slow approach. Visible information: the gap where the glove passes over the head. "
    "Ropes do not cover that gap. End frame: the same low three-quarter after the pass.",
    "CAMERA PLAN: slightly high over-shoulder, camera just above the near shoulder, looking down toward the block surface. "
    "Main move: slow approach to the guard. Visible information: the block surface. "
    "The shoulder does not cover the contact. End frame: the guard still between the bodies.",
    "CAMERA PLAN: diagonal close shot of the torso contact, camera off the axis at chest height, looking across the contact. "
    "Main move: pull back with the reaction. Visible information: torso contact, then the recovery. "
    "Ropes and the shoulder stay clear of the contact. End frame: both fighters recovered on the same axis.",
)
DIRECTOR_VARIATIONS = (
    {
        "id": "follow",
        "label": "close controlled follow",
        "camera": (
            "close controlled follow, camera just beside the subject at eye height, looking along the action, "
            "one slow tracking move, subject on the left third, no shake, end frame holds the same close follow"
        ),
    },
    {
        "id": "low_diagonal",
        "label": "dramatic low diagonal",
        "camera": (
            "dramatic low diagonal framing, camera near the ground on the subject's front-left, looking up across the diagonal, "
            "one slow push, subject off center, no shake, end frame keeps the low diagonal"
        ),
    },
    {
        "id": "over_shoulder",
        "label": "over-shoulder view",
        "camera": (
            "over the near shoulder, camera slightly above the eye line behind the nearer actor, looking toward the far face, "
            "one small settle, far face readable, no shake, end frame holds the over-shoulder view"
        ),
    },
)


def explicit_camera(shot: dict[str, Any]) -> str:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    camera = _text(structured.get("camera") or structured.get("camera_framing"))
    if camera:
        return camera
    text = _text(shot.get("text"))
    match = re.search(r"(?im)^(?:camera|kamera)\s*:\s*(.+)$", text)
    return match.group(1).strip() if match else ""


def fight_group_index(lib: dict[str, Any], index: int) -> int:
    shots = [shot for shot in (lib.get("shots") or []) if isinstance(shot, dict)]
    if index < 0 or index >= len(shots):
        return 0
    start = index
    while start > 0 and shots[start].get("mode") == "continue":
        start -= 1
    return index - start


def fight_camera_plan(shot: dict[str, Any], lib: dict[str, Any], index: int) -> str:
    if explicit_camera(shot):
        return ""
    events = [event for event in shot_events(lib, index) if event.get("outcome") in FIGHT_OUTCOMES]
    if not events:
        return ""
    slot = fight_group_index(lib, index)
    plan = FIGHT_SECTION_PLANS[slot % len(FIGHT_SECTION_PLANS)]
    if shot.get("mode") == "continue":
        plan += " The camera travels on one physical path from the previous end frame. Do not cut."
    else:
        plan += " This is a new setup. Keep axis, hand, screen direction and the current action phase."
    return plan


def camera_note(shot: dict[str, Any], events: list[dict[str, Any]]) -> str:
    if not events:
        return ""
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    camera = _text(structured.get("camera") or structured.get("camera_framing"))
    held = f" Keep the chosen camera: {camera}." if camera else ""
    continuous = shot.get("mode") == "continue"
    path = " The camera follows one physical path." if continuous else " On a cut, keep the same action phase and axis."
    outcomes = {event.get("outcome") for event in events}
    if outcomes & {"miss", "evade"} and not (outcomes & {"hit", "block", "parry"}):
        middle = "show the nearest pass from a side that keeps both bodies readable"
    else:
        middle = "show contact from a side that separates the bodies"
    return (
        "CAMERA READ: keep preparation readable, " + middle + ", and hold the reaction." + path + held
    )


def merge_second_rows(rows: list[str], timed: list[tuple[float, str]], duration: float) -> list[str]:
    if not timed:
        return rows
    parsed: list[tuple[float, str]] = []
    for row in rows:
        match = re.match(r"\s*(\d+(?:\.\d+)?)", row)
        start = float(match.group(1)) if match else 0.0
        parsed.append((start, row))
    extras: dict[int, list[str]] = {}
    loose: list[str] = []
    for moment, text in sorted(timed, key=lambda item: item[0]):
        placed = False
        for index, (start, _row) in enumerate(parsed):
            nxt = parsed[index + 1][0] if index + 1 < len(parsed) else duration + 0.001
            if start - 1e-6 <= moment < nxt:
                extras.setdefault(index, []).append(text)
                placed = True
                break
        if not placed:
            loose.append(text)
    merged = []
    for index, (_start, row) in enumerate(parsed):
        extra = extras.get(index) or []
        merged.append(row if not extra else row + " " + " ".join(extra))
    merged.extend(loose)
    return merged


def prompt_bundle(lib: dict[str, Any], index: int, shot: dict[str, Any]) -> dict[str, Any]:
    events = shot_events(lib, index)
    catalog = known_ids(lib, shot)
    duration = _shot_duration(shot, float(lib.get("duration") or 5))
    timed: list[tuple[float, str]] = []
    for event in events:
        timed.extend(event_lines(event, catalog, duration=duration, carry=bool(event.get("carry"))))
    return {
        "events": events,
        "timed": timed,
        "camera": camera_note(shot, events),
        "active": bool(events),
    }
