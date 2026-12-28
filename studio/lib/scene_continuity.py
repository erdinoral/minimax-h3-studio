"""Scene and action continuity for Director, planner, rewrite, and film rules.

Tracks carried state between shots and reports warnings. It never rewrites
source text, durations, the edit, or finished takes. Plan text is not treated
as verified video motion.
"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

TRACK_FIELDS = (
    "goal",
    "position",
    "gaze",
    "move_dir",
    "location",
    "object_id",
    "held_hand",
    "object_place",
    "process",
    "quantity",
    "complete",
)

_TIME_JUMP = re.compile(
    r"\b(later|meanwhile|hours? later|the next day|time jump|zaman atlama|daha sonra|ertesi)\b",
    re.I,
)
_CUT = re.compile(r"\b(cut to|new setup|kesme|hard cut)\b", re.I)
_PICKUP = re.compile(r"\b(picks? up|takes?|lifts?|grabs?|holds?|al[ıi]r|kald[ıi]r)\b", re.I)
_PUTDOWN = re.compile(r"\b(sets? down|places?|puts?|leaves?|b[ıi]rak)\b", re.I)
_REPLAY = re.compile(r"\b(starts? again|from the start|once more|replay|yeniden ba[sş]tan)\b", re.I)
_STATIC = re.compile(r"\b(static background|still background|keep the background still|sabit arka plan)\b", re.I)
_HOT = re.compile(r"\b(hot|warm|steaming|s[ıi]cak)\b", re.I)
_AIR = re.compile(r"\b(draft|breeze|airflow|wind|hava ak[ıi][sş]|r[uü]zgar)\b", re.I)
_CURTAIN = re.compile(r"\b(curtain|perde|drape)\b", re.I)
_STEAM_FORCE = re.compile(r"\bsteam from a cold|forced curtain|zorla\b", re.I)
_LEFT = re.compile(r"\b(left|sola|soldan)\b", re.I)
_RIGHT = re.compile(r"\b(right|sa[gğ]a|sa[gğ]dan)\b", re.I)
_REP = re.compile(r"\b(repetition| tekrar|reps?)\b", re.I)
_PHASES = ("start", "loaded", "peak", "return")
_ACTION_CHAIN = re.compile(r"\b(and then|then|and|,)\b", re.I)


def _text(shot: dict[str, Any] | None) -> str:
    row = shot if isinstance(shot, dict) else {}
    structured = row.get("structured") if isinstance(row.get("structured"), dict) else {}
    bits = [
        row.get("text"),
        structured.get("action"),
        structured.get("beats"),
        structured.get("opening_frame"),
        structured.get("ending_frame"),
        structured.get("important"),
        structured.get("location"),
    ]
    return " ".join(str(item or "") for item in bits)


def _field(shot: dict[str, Any], *keys: str) -> str:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    for key in keys:
        for source in (shot, structured):
            value = source.get(key) if isinstance(source, dict) else None
            if value not in (None, ""):
                return str(value).strip()
    return ""


def _seconds(shot: dict[str, Any]) -> int:
    try:
        return max(1, int(shot.get("durationSec") or shot.get("duration") or 5))
    except (TypeError, ValueError):
        return 5


def snapshot(shot: dict[str, Any] | None, carried: dict[str, Any] | None = None) -> dict[str, Any]:
    row = shot if isinstance(shot, dict) else {}
    prior = dict(carried or {})
    text = _text(row)
    state = {key: prior.get(key, "") for key in TRACK_FIELDS}
    state["goal"] = _field(row, "goal", "purpose") or state["goal"] or str((row.get("structured") or {}).get("action") or "")[:80]
    state["location"] = _field(row, "location") or state["location"]
    state["position"] = _field(row, "position", "ending_frame", "opening_frame") or state["position"]
    state["gaze"] = _field(row, "gaze") or state["gaze"]
    if _LEFT.search(text) and not _RIGHT.search(text):
        state["move_dir"] = "left"
    elif _RIGHT.search(text) and not _LEFT.search(text):
        state["move_dir"] = "right"
    else:
        state["move_dir"] = _field(row, "move_dir", "direction") or state["move_dir"]
    state["object_id"] = _field(row, "object_id", "held") or state["object_id"]
    state["held_hand"] = _field(row, "held_hand", "prop_hand") or state["held_hand"]
    explicit_place = _field(row, "object_place")
    if explicit_place:
        state["object_place"] = explicit_place
    elif _PUTDOWN.search(text):
        state["object_place"] = "placed"
        state["held_hand"] = ""
    elif _PICKUP.search(text):
        state["object_place"] = "hand"
    state["process"] = _field(row, "process") or state["process"]
    state["quantity"] = _field(row, "quantity") or state["quantity"]
    complete = _field(row, "complete")
    if complete:
        state["complete"] = complete
    elif state["process"]:
        state["complete"] = state["complete"] or ""
    return state


def _allows_change(shot: dict[str, Any]) -> bool:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    if shot.get("time_jump") or structured.get("time_jump"):
        return True
    mode = str(shot.get("mode") or "t2v").strip().lower()
    text = _text(shot)
    if mode in ("t2v", "new") and (_TIME_JUMP.search(text) or _CUT.search(text) or structured.get("transition") == "cut"):
        return True
    return bool(_TIME_JUMP.search(text))


def track_film(lib: dict[str, Any] | None) -> list[dict[str, Any]]:
    shots = [item for item in ((lib or {}).get("shots") or []) if isinstance(item, dict)]
    rows = []
    carried: dict[str, Any] = {}
    for index, shot in enumerate(shots):
        carry = bool(index) and not _allows_change(shot)
        entry = snapshot(shot, carried if carry else None)
        if carry:
            continue_mode = str(shot.get("mode") or "") == "continue"
            for key in TRACK_FIELDS:
                if carried.get(key) in (None, ""):
                    continue
                if not entry.get(key) or (continue_mode and key in ("location", "position", "object_place", "held_hand", "process")):
                    entry[key] = carried[key]
        exit_state = snapshot({**shot, "structured": {**(shot.get("structured") or {}), "opening_frame": ""}}, entry)
        ending = _field(shot, "ending_frame")
        if ending:
            exit_state["position"] = ending
        rows.append({
            "shot_id": shot.get("id"),
            "index": index,
            "entry": entry,
            "exit": exit_state,
            "time_jump": _allows_change(shot),
        })
        carried = exit_state
    return rows


def ambient_plan(shot: dict[str, Any] | None) -> dict[str, Any]:
    row = shot if isinstance(shot, dict) else {}
    structured = row.get("structured") if isinstance(row.get("structured"), dict) else {}
    text = _text(row) + " " + str(row.get("text") or "")
    static = bool(row.get("static_background") or structured.get("static_background") or _STATIC.search(text))
    light = _field(row, "light_dir", "lighting") or "from the established source"
    motions: list[str] = []
    if static:
        return {"light_dir": light, "motions": [], "static_background": True}
    objects = row.get("objects") or structured.get("objects") or []
    hot = _HOT.search(text) or any(isinstance(item, dict) and item.get("hot") for item in objects)
    if hot:
        motions.append("steam rises from the hot vessel")
    if _CURTAIN.search(text) and _AIR.search(text):
        motions.append("curtain moves with the airflow")
    return {"light_dir": light, "motions": motions[:2], "static_background": False}


def _warn(shot: dict[str, Any], code: str, detail: str, second: int | None = 0, suggest: str = "") -> dict[str, Any]:
    structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
    return {
        "shot_id": shot.get("id"),
        "scene": structured.get("title") or shot.get("scene") or shot.get("id"),
        "second": 0 if second is None else second,
        "code": code,
        "detail": detail,
        "suggest": suggest,
        "video_verified": False,
    }


def review_film(lib: dict[str, Any] | None) -> dict[str, Any]:
    film = lib if isinstance(lib, dict) else {}
    shots = [item for item in (film.get("shots") or []) if isinstance(item, dict)]
    tracked = track_film(film)
    warnings: list[dict[str, Any]] = []
    previous = None
    previous_track = None
    for shot, track in zip(shots, tracked):
        text = _text(shot)
        structured = shot.get("structured") if isinstance(shot.get("structured"), dict) else {}
        duration = _seconds(shot)
        if previous is not None and previous_track is not None and not track["time_jump"]:
            mode = str(shot.get("mode") or "t2v").lower()
            prev_end = str(previous_track["exit"].get("position") or _field(previous, "ending_frame"))
            opening = _field(shot, "opening_frame")
            if mode in ("continue", "devam") and prev_end and opening and prev_end.casefold() != opening.casefold():
                warnings.append(_warn(shot, "continue_opening_mismatch", "Continue opening does not use the previous result.", 0))
            prev_loc = str(previous_track["exit"].get("location") or "")
            loc = str(track["entry"].get("location") or "")
            if mode in ("continue", "devam") and prev_loc and loc and prev_loc.casefold() != loc.casefold():
                warnings.append(_warn(shot, "location_jump", "Location changed without a cut or time jump.", 0))
            prev_place = str(previous_track["exit"].get("object_place") or "")
            place = _field(shot, "object_place") or str(track["entry"].get("object_place") or "")
            if prev_place and place and prev_place != place and not _PICKUP.search(text) and not _PUTDOWN.search(text):
                warnings.append(_warn(
                    shot, "object_moved",
                    "Object place changed without a visible pickup or put-down.",
                    1,
                ))
            if _REPLAY.search(text) or _REPLAY.search(str(structured.get("action") or "")):
                warnings.append(_warn(shot, "replay", "The same action is played again.", 0))
        ending = _field(shot, "ending_frame")
        action = str(structured.get("action") or shot.get("text") or "")
        if action and ending and not any(token in ending.casefold() for token in ("hold", "still", "down", "on ", "free", "visible")):
            if re.search(r"\b(fill|cook|picks?|sets?|walks?|opens?)\b", action, re.I) and not re.search(
                r"\b(full|plated|placed|arrived|open|holds?)\b", ending, re.I
            ):
                warnings.append(_warn(shot, "action_result", "The started action has no visible result.", duration - 1,
                                      "Show the result or add a new shot."))
        beats = str(structured.get("beats") or "")
        load = str(shot.get("text") or action)
        clauses = [part.strip() for part in re.split(r",| and | then ", load, flags=re.I) if part.strip()]
        if duration <= 5 and len(clauses) >= 4:
            warnings.append(_warn(
                shot, "duration_short",
                "The clip is too short for every named action.",
                duration,
                "Add a new shot or an explicit time cut.",
            ))
        reps = structured.get("repetitions") or shot.get("repetitions")
        phases = structured.get("rep_phases") or shot.get("rep_phases") or []
        if reps or _REP.search(text):
            missing = [name for name in _PHASES if name not in [str(item).lower() for item in phases]]
            if missing:
                warnings.append(_warn(
                    shot, "repetition_phase",
                    "Each repetition needs start, loaded motion, peak, and controlled return.",
                    0,
                    "Describe the missing phases; this is plan text, not verified video.",
                ))
        ambient = ambient_plan(shot)
        if ambient["static_background"] and (_STEAM_FORCE.search(text) or (_CURTAIN.search(text) and "forced" in text.casefold())):
            warnings.append(_warn(shot, "forced_ambient", "Background motion was forced against a still-background request.", 0))
        if structured.get("camera_variation") or shot.get("camera_variation"):
            events = list(structured.get("events") or shot.get("events") or [])
            prev_events = []
            if previous is not None:
                prev_structured = previous.get("structured") if isinstance(previous.get("structured"), dict) else {}
                prev_events = list(prev_structured.get("events") or previous.get("events") or [])
            if prev_events and events and events != prev_events:
                warnings.append(_warn(shot, "event_order", "Camera variation changed the event order.", 0))
            prev_place = str((previous_track or {}).get("exit", {}).get("object_place") or "")
            place = _field(shot, "object_place")
            if prev_place and place and prev_place != place:
                warnings.append(_warn(shot, "camera_state", "Camera variation moved an object.", 0))
        previous = shot
        previous_track = track
    return {
        "warnings": warnings,
        "tracked": tracked,
        "video_verified": False,
        "mutated": False,
    }


def pairwise_warnings(prev: dict[str, Any] | None, curr: dict[str, Any] | None, *, mode: str = "t2v") -> list[str]:
    if not prev or not curr:
        return []
    film = {
        "shots": [
            {"id": "prev", "mode": "t2v", "text": "", "durationSec": 5, "structured": dict(prev)},
            {"id": "curr", "mode": mode, "text": str(curr.get("action") or ""), "durationSec": 5, "structured": dict(curr)},
        ]
    }
    return [str(item.get("code") or item.get("detail")) for item in review_film(film)["warnings"]]


def preserve_source(lib: dict[str, Any]) -> dict[str, Any]:
    """Review helper for tests: source records stay identical."""
    return deepcopy(lib)
