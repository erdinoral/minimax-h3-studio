"""Shared cinematic craft: second timelines, rule packs, continuity helpers.

Runtime counterpart to skills/shot-coverage + film-direction. Director, Cinema
planner, compose, and rewriter share this module — do not fork the rules.
"""
from __future__ import annotations

import re
from typing import Any, Optional

# ── Condensed packs (task-selected; full MD files are NOT injected every turn) ─

_PACKS: dict[str, str] = {
    "coverage": (
        "Every clip needs five lines: viewpoint (concrete, never bare 'Cinematic'); "
        "subject on left or right third; one local-second row per second of THIS clip "
        "(5s → 0-1, 1-2, 2-3, 3-4, 4-5) each with body motion, camera angle+move, "
        "environment, character state; one dominant camera reaction; end frame. "
        "One second is not a cut. Holds and silence still get rows."
    ),
    "film_direction": (
        "Decide audience knowledge, final frame first, and what stays hidden. "
        "Turn motivation into observable micro-behavior. On cuts match action phase; "
        "on long takes move the camera physically. Carry damage/wetness/props forward. "
        "Solve the whole film clock, then split into supported clip lengths."
    ),
    "physics": (
        "Every meaningful contact has a visible consequence in time order: wind-up, "
        "impact, reaction, environment response, sound. Large and small masses differ. "
        "Broken/wet/dirty states do not reset on the next shot."
    ),
    "camera": (
        "Choose scale and move for story information: establishing, wide, medium, "
        "close-up, ECU, OTS, POV, low/high/dutch, tracking, dolly, push-in, pull-back, "
        "orbit, crane, handheld, locked, rack focus, match cut, cut on action, reaction, "
        "reveal, long take. Honor axis and screen direction. User camera wording wins."
    ),
    "continuity": (
        "Track identity, wardrobe, position, gaze, prop hand, damage, wetness, light, "
        "weather, camera state, and motion phase. Continue never replays the prior action; "
        "opening_frame equals previous ending_frame. New setup = t2v cut. "
        "Carry goal, place, held object, and process result forward unless a cut or time jump says otherwise. "
        "Do not restate these rules inside the shot prompt."
    ),
    "ad_direction": (
        "Cinematic pacing: first two seconds show a subject-specific change; one main event "
        "per clip; cut on a new fact; hold the result. Ad: one claim, product visible early, "
        "one connected use, no invented brand or claim. Product demo: product leads; recognize, "
        "one operation, held changed state. Local contact sound only."
    ),
    "motion": (
        "Edit tempo is cut length and montage rhythm. Actor speed is how fast the body moves. "
        "A fast montage alone is not a reason to run. Keep a run the user explicitly requested. "
        "Each local-second row keeps place, entrance and exit, direction, previous last frame, "
        "trigger, and result. General style or acting notes must not override an explicit scene instruction."
    ),
}

_TASK_PACKS: dict[str, tuple[str, ...]] = {
    "director": ("coverage", "film_direction", "camera", "continuity", "ad_direction", "motion"),
    "planner": ("coverage", "film_direction", "physics", "camera", "continuity", "ad_direction", "motion"),
    "rewrite": ("coverage", "continuity", "motion"),
    "validate": ("coverage", "continuity", "motion"),
    "continuum": ("coverage", "continuity", "camera", "motion"),
}

_BEAT_LINE = re.compile(
    r"^\s*(?P<a>\d+(?:[.,]\d+)?)\s*[–\-—to]+\s*(?P<b>\d+(?:[.,]\d+)?)\s*(?:s(?:ec(?:onds?)?)?)?\s*[|:]?\s*(?P<body>.+?)\s*$",
    re.I,
)
_BEAT_LOOSE = re.compile(
    r"^\s*(?P<a>\d+(?:[.,]\d+)?)\s*(?:s(?:ec)?)?\s*[|:]\s*(?P<body>.+?)\s*$",
    re.I,
)
_SECOND_ROW_IN_PROSE = re.compile(
    r"(?P<a>\d+)\s*[–\-—]\s*(?P<b>\d+)\s*s(?:ec)?\s*[|:]",
    re.I,
)

PRESERVE_REWRITE_KEYS = (
    "beats",
    "opening_frame",
    "ending_frame",
    "reference_subjects",
    "reference_environment",
    "camera_framing",
    "camera_angle",
    "camera_movement",
    "camera_amplitude",
    "camera_speed",
    "camera_target",
    "transition",
    "important",
    "character",
    "location",
    "dialogue",
    "dialogue_lang",
    "speaker",
)


def select_packs(task: str) -> str:
    """Short craft context for an LLM call. Never dump full skill MD files."""
    keys = _TASK_PACKS.get((task or "").strip().lower()) or ("coverage",)
    parts = [f"[{k}] {_PACKS[k]}" for k in keys if k in _PACKS]
    return "CINEMATIC CRAFT (follow exactly):\n" + "\n".join(parts)


def _num(raw: str) -> float:
    return float(str(raw).replace(",", "."))


def parse_beats(text: Any, duration_sec: int = 5) -> list[dict[str, Any]]:
    """Parse multiline beats into {start, end, body} rows (local clip clock)."""
    raw = str(text or "").strip()
    if not raw:
        return []
    rows: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        m = _BEAT_LINE.match(line)
        if m:
            a, b = _num(m.group("a")), _num(m.group("b"))
            if b < a:
                a, b = b, a
            rows.append({"start": a, "end": b, "body": m.group("body").strip()})
            continue
        m2 = _BEAT_LOOSE.match(line)
        if m2:
            a = _num(m2.group("a"))
            rows.append({"start": a, "end": a + 1.0, "body": m2.group("body").strip()})
    return rows


def format_second_rows(rows: list[dict[str, Any]]) -> str:
    lines = []
    for r in rows or []:
        a = r.get("start", 0)
        b = r.get("end", a + 1)
        a_s = str(int(a)) if float(a) == int(a) else str(a)
        b_s = str(int(b)) if float(b) == int(b) else str(b)
        body = str(r.get("body") or "").strip()
        lines.append(f"{a_s}–{b_s} s | {body}")
    return "\n".join(lines)


def expected_second_slots(duration_sec: int) -> list[tuple[int, int]]:
    dur = max(1, int(duration_sec or 5))
    return [(i, i + 1) for i in range(dur)]


def validate_timeline(
    beats: Any,
    duration_sec: int,
    *,
    require_full: bool = True,
) -> dict[str, Any]:
    """Hard checks for gaps/overlaps/duration. Semantic issues are warnings only."""
    dur = max(1, int(duration_sec or 5))
    rows = parse_beats(beats, dur)
    errors: list[str] = []
    warnings: list[str] = []
    if not rows:
        if require_full:
            errors.append("missing_timeline")
        return {
            "ok": not errors,
            "errors": errors,
            "warnings": warnings,
            "rows": [],
            "covered": [],
            "duration": dur,
        }

    covered: list[tuple[float, float]] = []
    for r in rows:
        a, b = float(r["start"]), float(r["end"])
        if b <= a:
            errors.append(f"invalid_span:{a}-{b}")
            continue
        if a < -0.01 or b > dur + 0.05:
            errors.append(f"out_of_range:{a}-{b}")
        covered.append((a, b))
        body = str(r.get("body") or "").strip()
        if len(body) < 8:
            warnings.append(f"thin_row:{a}-{b}")
        if re.search(r"\b(continues?|devam eder)\b", body, re.I) and len(body) < 40:
            warnings.append(f"vague_continue:{a}-{b}")

    covered.sort()
    for i in range(1, len(covered)):
        a0, b0 = covered[i - 1]
        a1, b1 = covered[i]
        if a1 < b0 - 0.05:
            errors.append(f"overlap:{a1}-{b1}")
    if require_full and covered:
        if covered[0][0] > 0.05:
            errors.append("gap_at_start")
        cursor = covered[0][1]
        for a, b in covered[1:]:
            if a > cursor + 0.08:
                errors.append(f"gap:{cursor}-{a}")
            cursor = max(cursor, b)
        if cursor < dur - 0.08:
            errors.append(f"gap_at_end:{cursor}-{dur}")
    elif require_full and not covered:
        errors.append("missing_timeline")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "rows": rows,
        "covered": covered,
        "duration": dur,
    }


def scaffold_second_rows(
    duration_sec: int,
    *,
    beat: str = "",
    action: str = "",
    camera: str = "",
    opening: str = "",
    ending: str = "",
) -> str:
    """Deterministic local-second scaffold for Director/AI repair (not creative invent)."""
    dur = max(1, int(duration_sec or 5))
    core = (beat or action or "the subject holds presence; micro-motion and light progress").strip()
    cam = (camera or "camera holds the established framing").strip()
    open_bit = (opening or "").strip()
    end_bit = (ending or "").strip()
    rows = []
    for i in range(dur):
        a, b = i, i + 1
        if i == 0 and open_bit:
            body = (
                f"{open_bit}. {core}. {cam}. Environment and character state held; "
                f"no invented cut."
            )
        elif i == dur - 1 and end_bit:
            body = (
                f"{core}. {cam}. Arrive at end state: {end_bit}. "
                f"Identity, wardrobe, props and damage unchanged unless stated."
            )
        else:
            body = (
                f"{core}. {cam}. Body/hands/gaze advance slightly; environment persists; "
                f"character state carries forward."
            )
        rows.append({"start": a, "end": b, "body": body[:420]})
    return format_second_rows(rows)


def prose_has_second_rows(text: Any, duration_sec: int = 5) -> bool:
    raw = str(text or "")
    hits = list(_SECOND_ROW_IN_PROSE.finditer(raw))
    if len(hits) >= max(2, min(3, int(duration_sec or 5) // 2)):
        return True
    return validate_timeline(raw, duration_sec, require_full=False)["rows"].__len__() >= max(
        2, int(duration_sec or 5) // 2
    )


def ensure_second_timeline(
    structured: dict[str, Any] | None,
    duration_sec: int,
    *,
    repair: bool = True,
) -> dict[str, Any]:
    """Ensure structured['beats'] covers each local second. Mutates a copy."""
    out = dict(structured or {})
    dur = max(1, int(duration_sec or out.get("duration") or 5))
    check = validate_timeline(out.get("beats"), dur, require_full=True)
    if check["ok"]:
        out["beats"] = format_second_rows(check["rows"])
        out["_timeline"] = check
        return out
    if not repair:
        out["_timeline"] = check
        return out
    # Prefer extracting rows from action/h3 prose before scaffolding
    for src in (out.get("beats"), out.get("action"), out.get("h3Prompt"), out.get("text")):
        alt = validate_timeline(src, dur, require_full=True)
        if alt["ok"]:
            out["beats"] = format_second_rows(alt["rows"])
            out["_timeline"] = alt
            return out
    out["beats"] = scaffold_second_rows(
        dur,
        beat=str(out.get("beat") or ""),
        action=str(out.get("action") or ""),
        camera=str(out.get("camera") or ""),
        opening=str(out.get("opening_frame") or ""),
        ending=str(out.get("ending_frame") or ""),
    )
    out["_timeline"] = validate_timeline(out["beats"], dur, require_full=True)
    out["_timeline_repaired"] = True
    return out


def beats_for_compose(beats: Any) -> str:
    """Newline second rows for H3 multimodal body (do not join with semicolons)."""
    rows = parse_beats(beats)
    if rows:
        return format_second_rows(rows)
    # Keep author text if it already looks like second rows
    text = str(beats or "").strip()
    return text


def fold_scene_plan(plan: dict[str, Any] | None) -> dict[str, str]:
    """Fold planning-layer keys into existing author fields (no new model API keys)."""
    p = plan if isinstance(plan, dict) else {}
    out: dict[str, str] = {}
    important_bits: list[str] = []
    if p.get("global_rules"):
        important_bits.append("Global rules: " + str(p["global_rules"]).strip())
    if p.get("physics"):
        important_bits.append("Physics: " + str(p["physics"]).strip())
    if p.get("active_references"):
        refs = p["active_references"]
        if isinstance(refs, dict):
            if refs.get("characters") or refs.get("subjects"):
                out["reference_subjects"] = str(
                    refs.get("characters") or refs.get("subjects")
                ).strip()
            if refs.get("location") or refs.get("environment"):
                out["reference_environment"] = str(
                    refs.get("location") or refs.get("environment")
                ).strip()
            take = refs.get("take") or refs.get("use")
            leave = refs.get("leave") or refs.get("ignore")
            if take or leave:
                important_bits.append(
                    "Reference duties — take: "
                    + str(take or "").strip()
                    + "; leave: "
                    + str(leave or "").strip()
                )
    acting = p.get("acting")
    if isinstance(acting, dict) and any(acting.values()):
        important_bits.append(
            "Acting: "
            + ", ".join(f"{k}={v}" for k, v in acting.items() if str(v).strip())
        )
    if p.get("end_frame") or p.get("ending_frame"):
        out["ending_frame"] = str(p.get("end_frame") or p.get("ending_frame")).strip()
    if p.get("opening_frame"):
        out["opening_frame"] = str(p["opening_frame"]).strip()
    cam = p.get("camera")
    if isinstance(cam, dict):
        if cam.get("framing") or cam.get("shot_size"):
            out["camera_framing"] = str(cam.get("framing") or cam.get("shot_size")).strip()
        if cam.get("angle"):
            out["camera_angle"] = str(cam["angle"]).strip()
        if cam.get("movement") or cam.get("move"):
            out["camera_movement"] = str(cam.get("movement") or cam.get("move")).strip()
        bits = [str(cam.get(k)).strip() for k in ("lens", "height", "position", "dof") if cam.get(k)]
        if bits:
            out["camera"] = "; ".join(bits)
    elif isinstance(cam, str) and cam.strip():
        out["camera"] = cam.strip()
    sound = p.get("sound") or p.get("audio")
    if isinstance(sound, dict):
        out["audio"] = str(
            sound.get("ambience") or sound.get("diegetic") or sound.get("fx") or ""
        ).strip()
        if sound.get("music"):
            out["music"] = str(sound["music"]).strip()
        if sound.get("dialogue"):
            out["dialogue"] = str(sound["dialogue"]).strip()
    elif isinstance(sound, str) and sound.strip():
        out["audio"] = sound.strip()
    tl = p.get("timeline") or p.get("beats")
    if tl:
        if isinstance(tl, list):
            out["beats"] = format_second_rows(
                [
                    {
                        "start": r.get("start", i),
                        "end": r.get("end", i + 1),
                        "body": r.get("body") or r.get("text") or "",
                    }
                    for i, r in enumerate(tl)
                    if isinstance(r, dict)
                ]
            )
        else:
            out["beats"] = str(tl).strip()
    if p.get("action"):
        out["action"] = str(p["action"]).strip()
    if p.get("scene_context") or p.get("purpose"):
        important_bits.insert(
            0,
            "Scene purpose: " + str(p.get("scene_context") or p.get("purpose")).strip(),
        )
    if important_bits:
        out["important"] = " | ".join(important_bits)[:1200]
    return {k: v for k, v in out.items() if v}


def continuity_snapshot(structured: dict[str, Any] | None) -> dict[str, str]:
    s = structured if isinstance(structured, dict) else {}
    return {
        "character": str(s.get("character") or "").strip(),
        "location": str(s.get("location") or "").strip(),
        "opening_frame": str(s.get("opening_frame") or "").strip(),
        "ending_frame": str(s.get("ending_frame") or "").strip(),
        "important": str(s.get("important") or "").strip(),
        "prop_hand": _extract_prop_hand(str(s.get("important") or "") + " " + str(s.get("action") or "")),
        "damage": _extract_damage(str(s.get("important") or "") + " " + str(s.get("ending_frame") or "")),
    }


def _extract_prop_hand(text: str) -> str:
    m = re.search(
        r"(right|left)\s+hand[^.]*?(holding|gripping|with)\s+([^.;]+)",
        text,
        re.I,
    )
    return m.group(0).strip()[:120] if m else ""


def _extract_damage(text: str) -> str:
    m = re.search(
        r"\b(blood|bruise|wet|torn|broken|cracked|dirt(?:y)?|scar)[^.]*",
        text,
        re.I,
    )
    return m.group(0).strip()[:120] if m else ""


def continuity_warnings(
    prev: dict[str, Any] | None,
    curr: dict[str, Any] | None,
    *,
    mode: str = "t2v",
) -> list[str]:
    """Semantic warnings only — never presented as hard facts."""
    warnings: list[str] = []
    a = continuity_snapshot(prev)
    b = continuity_snapshot(curr)
    if not prev:
        return warnings
    mode_l = (mode or "").strip().lower()
    if mode_l in ("continue", "devam", "i2v", "last_frame"):
        if a["ending_frame"] and b["opening_frame"] and a["ending_frame"].casefold() != b["opening_frame"].casefold():
            warnings.append("continue_opening_mismatch")
        if a["location"] and b["location"] and a["location"].casefold() != b["location"].casefold():
            warnings.append("continue_location_change")
        action = str((curr or {}).get("action") or "")
        if re.search(r"\b(starts? again|begins? anew|once more from the start)\b", action, re.I):
            warnings.append("continue_replays_action")
    if a["damage"] and not b["damage"]:
        # Heuristic: damage mentioned before, absent after
        if a["damage"].casefold() not in (
            str((curr or {}).get("important") or "")
            + str((curr or {}).get("ending_frame") or "")
            + str((curr or {}).get("action") or "")
        ).casefold():
            warnings.append("possible_damage_reset")
    if a["prop_hand"] and b["prop_hand"] and a["prop_hand"].casefold() != b["prop_hand"].casefold():
        warnings.append("prop_hand_changed")
    try:
        from . import scene_continuity
        for code in scene_continuity.pairwise_warnings(prev, curr, mode=mode):
            if code not in warnings:
                warnings.append(code)
    except Exception:
        pass
    return warnings


_RUN = re.compile(r"\b(runs?|running|sprint(?:s|ing)?|koş(?:ar|uyor|mak)?)\b", re.I)
_MONTAGE = re.compile(r"\b(fast montage|hızlı montaj|quick cuts?|rapid edit)\b", re.I)
_CALM = re.compile(r"\b(calm(?:ly)?|walk(?:s|ing)?|sakin|yürü(?:r|yor)?|normal steps?)\b", re.I)
_PLACE = re.compile(r"\b(place|room|hall|corridor|adjacent|inside|outside|door|mek[aâ]n|kapı|oda)\b", re.I)
_ENTRY = re.compile(r"\b(enter|enters|exit|exits|opens?|closes?|steps?|gir(?:er|iş)|çık(?:ar|ış))\b", re.I)
_DIRECTION = re.compile(r"\b(left|right|toward|towards|sol|sağ)\b", re.I)
_TRIGGER = re.compile(r"\b(after|then|as|because|trigger|cue|sonra|çünkü)\b", re.I)
_RESULT = re.compile(r"\b(closes?|starts?|opens?|result|hold|kapan|başlar)\b", re.I)


def motion_conflicts(source: Any, rewritten: Any, request: Any = "") -> dict[str, Any]:
    """Flag a rewrite that turns a calm action into a run just because the edit is fast."""
    before = str(source or "")
    after = str(rewritten or "")
    asked = str(request or before)
    conflicts: list[str] = []
    asked_run = bool(_RUN.search(asked))
    after_run = bool(_RUN.search(after))
    montage_reason = bool(_MONTAGE.search(after))
    calm_source = bool(_CALM.search(before) or _CALM.search(asked))
    if after_run and not asked_run and (montage_reason or calm_source):
        conflicts.append("Edit tempo does not change actor speed: a fast montage is not a reason to run.")
    if asked_run and not after_run and _RUN.search(asked):
        conflicts.append("The requested run was dropped.")
    style_override = re.search(r"\b(always run|high energy acting|frantic performance)\b", after, re.I)
    explicit = re.search(r"\b(calm(?:ly)?|slowly|do not run|koşma)\b", asked, re.I)
    if style_override and explicit and not asked_run:
        conflicts.append("A general acting note overrode the explicit scene instruction.")
    return {"ok": not conflicts, "conflicts": conflicts}


def continuity_rows_ok(rows: Any) -> dict[str, Any]:
    text = str(rows or "")
    missing = []
    if not _PLACE.search(text):
        missing.append("place")
    if not _ENTRY.search(text):
        missing.append("entry_exit")
    if not _DIRECTION.search(text):
        missing.append("direction")
    if not _TRIGGER.search(text):
        missing.append("trigger")
    if not _RESULT.search(text):
        missing.append("result")
    return {"ok": not missing, "missing": missing}


def event_order_conflicts(angles: list[dict[str, Any]] | None) -> list[str]:
    rows = [item for item in (angles or []) if isinstance(item, dict)]
    if len(rows) < 2:
        return []
    baseline = [str(item) for item in (rows[0].get("events") or [])]
    conflicts = []
    for index, row in enumerate(rows[1:], start=2):
        events = [str(item) for item in (row.get("events") or [])]
        if events != baseline:
            conflicts.append(f"angle {index} changes the event order")
    return conflicts


def timeline_integrity(before: dict[str, Any] | None, after: dict[str, Any] | None, duration_sec: int) -> dict[str, Any]:
    """Compare rewrite seed vs result for critical timeline/identity loss."""
    b0 = before if isinstance(before, dict) else {}
    b1 = after if isinstance(after, dict) else {}
    lost: list[str] = []
    for key in PRESERVE_REWRITE_KEYS:
        old = str(b0.get(key) or "").strip()
        new = str(b1.get(key) or "").strip()
        if old and not new:
            lost.append(key)
    dur = max(1, int(duration_sec or 5))
    old_tl = validate_timeline(b0.get("beats"), dur, require_full=False)
    new_tl = validate_timeline(b1.get("beats"), dur, require_full=False)
    if old_tl["rows"] and (not new_tl["rows"] or len(new_tl["rows"]) < len(old_tl["rows"]) // 2):
        lost.append("beats_rows")
    return {"ok": not lost, "lost": lost, "before_rows": len(old_tl["rows"]), "after_rows": len(new_tl["rows"])}


def inject_second_rows_into_h3_prompt(prompt: str, beats: str, duration_sec: int = 5) -> str:
    """If h3Prompt lacks second rows, append formatted beats (Director path)."""
    text = str(prompt or "").strip()
    if not text:
        return text
    if prose_has_second_rows(text, duration_sec):
        return text
    rows = beats_for_compose(beats)
    if not rows:
        return text
    # Prefer inserting before overall_soundscape if present
    marker = "overall_soundscape:"
    low = text.lower()
    idx = low.find(marker)
    block = "\n" + rows + "\n"
    if idx >= 0:
        return text[:idx].rstrip() + block + text[idx:]
    return text.rstrip() + "\n" + rows


def director_system_craft_addendum() -> str:
    return (
        "\n\n## Runtime cinematic craft\n"
        "Studio applies cinematic_craft on FAZ B / commit: every clip must contain "
        "one local-second row per second of clipDurationSec inside the SCENE body "
        "(and Cinema structured.beats). Do not write a single 'Across 0–Ns' paragraph "
        "instead of second rows. Continue chains never replay prior action.\n"
        + select_packs("director")
    )


def extract_beats_from_h3_prompt(prompt: str, duration_sec: int = 5) -> str:
    """Pull 0–1 s | … lines out of an h3 prompt if present."""
    text = str(prompt or "")
    lines = []
    for line in text.splitlines():
        if _BEAT_LINE.match(line.strip()) or _BEAT_LOOSE.match(line.strip()):
            lines.append(line.strip())
    if lines:
        return "\n".join(lines)
    # Also accept inline "0–1 s | … 1–2 s | …" in one paragraph
    parts = re.split(r"(?=(?:\d+)\s*[–\-—]\s*(?:\d+)\s*s)", text)
    recovered = []
    for part in parts:
        m = _BEAT_LINE.match(part.strip()[:500])
        if m:
            recovered.append(
                f"{m.group('a')}–{m.group('b')} s | {m.group('body').strip()[:400]}"
            )
    if recovered:
        return "\n".join(recovered)
    return ""
