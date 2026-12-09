"""Handmade step-by-step build planner: schema, craft templates, audit, Continuum transfer.

Applies only when production purpose is handmade. Planning never queues GPU jobs.
Text audit cannot guarantee rendered anatomy or physics.
"""
from __future__ import annotations

import copy
import json
import re
import time
import uuid
from typing import Any

SCHEMA = "h3-build-plan/v1"
CONTINUUM_MAX_SECTIONS = 16
MAX_PLAN_STAGES = 64
SCOPE_NOTE = (
    "v1 verified craft templates: blown-glass pitcher (raw glass → anneal → pour test) "
    "and wood city carving (blank → carve cavities → finish). Other crafts need review; "
    "do not claim verified process accuracy without a matching template."
)
DISCLAIMER = (
    "Text and structural audit check the plan only. They do not prove that a rendered "
    "video will show correct anatomy, contact physics or material behavior."
)
# Shot / section fields that keep build-planner linkage through cinema save/load.
BUILD_SHOT_KEYS = (
    "build_stage_id",
    "planned_start_state",
    "planned_end_state",
    "actual_end_state",
    "actual_end_accepted",
    "actual_end_accepted_at",
    "build_part_index",
    "build_part_count",
)

# Critical stage inventory keys used by structural audit (not 1:1 with every card).
TEMPLATES: dict[str, dict[str, Any]] = {
    "glass_pitcher": {
        "id": "glass_pitcher",
        "category": "glass_blowing",
        "labels": ("glass", "cam", "pitcher", "sürahi", "surahi", "blown", "üfleme", "amber", "kehribar"),
        "product": "single-handled blown-glass pitcher",
        "starting_material": "ready-to-melt blowing glass / clear cullet (not a preformed vessel)",
        "target_result": "annealed pitcher that holds and pours water without leaking",
        "sources": [
            "Corning Museum of Glass — small cup with two handles process (gather, transfer, mouth, handles, anneal)",
            "Corning Museum of Glass — pitcher object reference for spout and handle attachment",
            "studio/skills/h3-studio-production/references/craft-process.md (handmade raw-to-finished)",
        ],
        "critical_stages": [
            {"id": "prep", "title": "Prepare raw glass", "keywords": ("cullet", "raw glass", "ham cam", "prepare")},
            {"id": "melt", "title": "Melt / furnace heat with time cut", "keywords": ("melt", "furnace", "erit", "fırın", "heat")},
            {"id": "gather", "title": "Gather molten glass on blowpipe", "keywords": ("gather", "blowpipe", "çubuk", "topak", "gob")},
            {"id": "body", "title": "Form body / balloon", "keywords": ("body", "balloon", "gövde", "blow", "üfle", "marver")},
            {"id": "transfer", "title": "Punty transfer / free the mouth", "keywords": ("punty", "transfer", "aktar", "break", "ayır")},
            {"id": "mouth", "title": "Open and finish mouth / spout", "keywords": ("mouth", "spout", "ağız", "lip", "dudak")},
            {"id": "handle", "title": "Attach handle (both joints)", "keywords": ("handle", "sap", "attach", "bağla", "joint")},
            {"id": "anneal", "title": "Anneal / cool with time cut", "keywords": ("anneal", "tavla", "cool", "soğut", "lehr")},
            {"id": "finish", "title": "Retrieve cooled pitcher and pour test", "keywords": ("pour", "water", "su", "finish", "retrieve", "çıkar")},
        ],
    },
    "wood_city": {
        "id": "wood_city",
        "category": "wood_carving",
        "labels": ("wood", "ahşap", "city", "şehir", "sehir", "carve", "oy", "miniature", "maket"),
        "product": "carved wooden miniature city block",
        "starting_material": "solid wood blank (no pre-carved cavities)",
        "target_result": "finished miniature city with carved streets/buildings; removed wood stays gone",
        "sources": [
            "Workshop ASMR wood-carving practice: remove material with visible cuts; cavities do not regrow",
            "studio handmade process contract",
        ],
        "critical_stages": [
            {"id": "blank", "title": "Show solid blank", "keywords": ("blank", "block", "kütük", "ham ahşap", "solid")},
            {"id": "layout", "title": "Mark layout", "keywords": ("mark", "layout", "çiz", "kalıp")},
            {"id": "rough", "title": "Rough out mass", "keywords": ("rough", "remove", "oy", "kes", "chip")},
            {"id": "streets", "title": "Carve street cavities", "keywords": ("street", "cavity", "sokak", "oyuk", "groove")},
            {"id": "buildings", "title": "Define building masses", "keywords": ("building", "bina", "facade", "mass")},
            {"id": "detail", "title": "Detail windows/roofs", "keywords": ("detail", "window", "roof", "pencere")},
            {"id": "sand", "title": "Sand / clean chips", "keywords": ("sand", "zımpara", "clean", "chip")},
            {"id": "finish", "title": "Oil/finish and present", "keywords": ("oil", "finish", "yağ", "present", "göster")},
        ],
        "forbidden_regrowth": True,
    },
}


def _new_id(prefix: str = "s") -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def match_template(idea: str, category_hint: str = "") -> dict[str, Any] | None:
    text = f"{category_hint} {idea}".casefold()
    best, score = None, 0
    for tmpl in TEMPLATES.values():
        hits = sum(1 for label in tmpl["labels"] if label in text)
        if hits > score:
            best, score = tmpl, hits
    return best if score else None


def empty_stage(**overrides: Any) -> dict[str, Any]:
    row = {
        "id": _new_id(),
        "title": "",
        "critical": True,
        "template_stage_ids": [],
        "start_state": "",
        "action": "",
        "left_hand": "steady workpiece or idle clear of tools",
        "right_hand": "primary tool contact",
        "tool": "",
        "contact_point": "",
        "end_state": "",
        "sound": "",
        "duration_sec": 5,
        "depends_on": None,
        "transfers_to_next": "",
        "wait_cut": None,
        "planned_start_state": "",
        "planned_end_state": "",
        "actual_end_state": "",
        "actual_end_accepted": False,
        "actual_end_accepted_at": None,
        "prompt": "",
        "warnings": [],
    }
    row.update(overrides)
    if not row["planned_start_state"]:
        row["planned_start_state"] = row["start_state"]
    if not row["planned_end_state"]:
        row["planned_end_state"] = row["end_state"]
    return row


def seed_from_template(tmpl: dict[str, Any], *, clip: int, idea: str) -> dict[str, Any]:
    stages = []
    prev = None
    for crit in tmpl["critical_stages"]:
        wait = None
        if crit["id"] in {"melt", "anneal"}:
            wait = {"label": crit["title"], "reason": "real heat/cool time cannot be faked as instant"}
        stage = empty_stage(
            title=crit["title"],
            template_stage_ids=[crit["id"]],
            start_state=f"Before: {crit['title'].lower()}",
            action=f"Perform {crit['title'].lower()} as one visible operation on the workpiece.",
            end_state=f"After: {crit['title'].lower()} completed; material advanced.",
            transfers_to_next=f"Next inherits post-{crit['id']} material state",
            tool="craft-appropriate hand tool",
            contact_point="tool meets material at the working face",
            sound="diegetic tool/material contact only",
            duration_sec=clip,
            depends_on=prev,
            wait_cut=wait,
            prompt="",
        )
        stages.append(stage)
        prev = stage["id"]
    return {
        "schema": SCHEMA,
        "product": tmpl["product"],
        "category": tmpl["category"],
        "template_id": tmpl["id"],
        "idea": idea.strip(),
        "starting_material": tmpl["starting_material"],
        "target_result": tmpl["target_result"],
        "clip_seconds": clip,
        "total_seconds_requested": clip * len(stages),
        "shared_context": (
            "Static only: one artisan, adult hands only (max one left + one right), "
            "same workbench/lighting, same material identity. No future tools, no finished product geometry."
        ),
        "stages": stages,
        "uncertainties": [],
        "sources": list(tmpl.get("sources") or []),
        "scope_note": SCOPE_NOTE,
        "disclaimer": DISCLAIMER,
        "audit": {"ok": True, "issues": [], "pass": "structural"},
    }


def extract_json(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except (ValueError, TypeError):
        try:
            start = text.index("{")
            data, _ = json.JSONDecoder().raw_decode(text[start:])
            return data if isinstance(data, dict) else None
        except (ValueError, TypeError):
            return None


def normalize_plan(raw: Any, *, idea: str = "", clip: int = 5) -> dict[str, Any]:
    data = extract_json(raw) if not isinstance(raw, dict) else raw
    if not isinstance(data, dict):
        raise ValueError("buildPlan.invalidJson")
    stages_in = data.get("stages")
    if not isinstance(stages_in, list) or not stages_in:
        raise ValueError("buildPlan.noStages")
    clip = max(4, min(15, int(data.get("clip_seconds") or clip or 5)))
    stages = []
    truncated = False
    rows = list(stages_in)
    if len(rows) > MAX_PLAN_STAGES:
        rows = rows[:MAX_PLAN_STAGES]
        truncated = True
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("buildPlan.badStage")
        stage = empty_stage(
            id=str(row.get("id") or _new_id()),
            title=str(row.get("title") or "").strip() or "Stage",
            critical=bool(row.get("critical", True)),
            template_stage_ids=[str(x) for x in (row.get("template_stage_ids") or []) if str(x).strip()],
            start_state=str(row.get("start_state") or row.get("planned_start_state") or "").strip(),
            action=str(row.get("action") or "").strip(),
            left_hand=str(row.get("left_hand") or "").strip() or "steady workpiece",
            right_hand=str(row.get("right_hand") or "").strip() or "primary tool",
            tool=str(row.get("tool") or "").strip(),
            contact_point=str(row.get("contact_point") or "").strip(),
            end_state=str(row.get("end_state") or row.get("planned_end_state") or "").strip(),
            sound=str(row.get("sound") or "").strip(),
            duration_sec=max(4, min(15, int(row.get("duration_sec") or clip))),
            depends_on=row.get("depends_on"),
            transfers_to_next=str(row.get("transfers_to_next") or "").strip(),
            wait_cut=row.get("wait_cut") if isinstance(row.get("wait_cut"), dict) else None,
            planned_start_state=str(row.get("planned_start_state") or row.get("start_state") or "").strip(),
            planned_end_state=str(row.get("planned_end_state") or row.get("end_state") or "").strip(),
            actual_end_state=str(row.get("actual_end_state") or "").strip(),
            actual_end_accepted=bool(row.get("actual_end_accepted")) and bool(str(row.get("actual_end_state") or "").strip()),
            actual_end_accepted_at=row.get("actual_end_accepted_at"),
            prompt=str(row.get("prompt") or "").strip(),
            warnings=[str(w) for w in (row.get("warnings") or []) if str(w).strip()][:12],
        )
        if not stage["action"] or not stage["start_state"] or not stage["end_state"]:
            raise ValueError("buildPlan.incompleteStage")
        stages.append(stage)
    for i, stage in enumerate(stages):
        if i and not stage["depends_on"]:
            stage["depends_on"] = stages[i - 1]["id"]
        if not stage["prompt"]:
            stage["prompt"] = stage_prompt(stage, shared=str(data.get("shared_context") or ""))
    uncertainties = [str(u) for u in (data.get("uncertainties") or []) if str(u).strip()][:20]
    if truncated:
        uncertainties.append(
            f"Plan had more than {MAX_PLAN_STAGES} stages; kept the first {MAX_PLAN_STAGES} and recorded the trim."
        )
    return {
        "schema": SCHEMA,
        "product": str(data.get("product") or "").strip() or "handmade product",
        "category": str(data.get("category") or "unknown").strip() or "unknown",
        "template_id": data.get("template_id") if data.get("template_id") in TEMPLATES else data.get("template_id"),
        "idea": str(data.get("idea") or idea or "").strip(),
        "starting_material": str(data.get("starting_material") or "").strip(),
        "target_result": str(data.get("target_result") or "").strip(),
        "clip_seconds": clip,
        "total_seconds_requested": int(data.get("total_seconds_requested") or sum(s["duration_sec"] for s in stages)),
        "shared_context": str(data.get("shared_context") or "").strip(),
        "stages": stages,
        "uncertainties": uncertainties,
        "sources": [str(s) for s in (data.get("sources") or []) if str(s).strip()][:20],
        "scope_note": str(data.get("scope_note") or SCOPE_NOTE),
        "disclaimer": str(data.get("disclaimer") or DISCLAIMER),
        "audit": data.get("audit") if isinstance(data.get("audit"), dict) else {"ok": True, "issues": []},
    }


def stage_prompt(stage: dict[str, Any], *, shared: str = "") -> str:
    wait = ""
    if isinstance(stage.get("wait_cut"), dict) and stage["wait_cut"].get("label"):
        wait = f" Explicit elapsed-time cut for {stage['wait_cut']['label']}."
    bits = [
        "Handmade workshop ASMR, locked close camera on adult hands and workpiece only.",
        f"Start state: {stage['planned_start_state'] or stage['start_state']}.",
        f"Left hand: {stage['left_hand']}. Right hand: {stage['right_hand']}.",
        f"Tool: {stage['tool'] or 'appropriate hand tool'}. Contact: {stage['contact_point'] or 'tool on material'}.",
        f"One action only: {stage['action']}.",
        f"End state: {stage['planned_end_state'] or stage['end_state']}.{wait}",
        f"Sound: {stage['sound'] or 'diegetic contact only'}. No dialogue, no score.",
        "Do not show a finished product early. Keep at most two adult hands in frame.",
    ]
    # Shared context stays out of the per-stage action text when calling Continuum;
    # callers put invariants in continuum_context.
    return " ".join(bits)


def _blob(stage: dict[str, Any]) -> str:
    return " ".join(
        str(stage.get(k) or "")
        for k in ("title", "action", "start_state", "end_state", "prompt", "transfers_to_next")
    ).casefold()


def structural_audit(plan: dict[str, Any]) -> dict[str, Any]:
    """Deterministic checks. Issues are explainable; plan is not discarded."""
    issues: list[dict[str, Any]] = []
    stages = list(plan.get("stages") or [])

    def add(code: str, message: str, stage_id: str | None = None, severity: str = "warn"):
        issues.append({"code": code, "message": message, "stage_id": stage_id, "severity": severity})

    if not stages:
        add("empty", "Plan has no stages.", severity="error")
        return {"ok": False, "issues": issues, "pass": "structural", "disclaimer": DISCLAIMER}

    # Duplicate non-progressing stages
    seen_end = {}
    for stage in stages:
        key = re.sub(r"\s+", " ", (stage.get("end_state") or "").strip().casefold())
        action = re.sub(r"\s+", " ", (stage.get("action") or "").strip().casefold())
        if key and key in seen_end and action == seen_end[key][1]:
            add(
                "duplicate_state",
                "Repeated stage ends in the same state with the same action; that is not progress.",
                stage["id"],
                "error",
            )
        if key:
            seen_end[key] = (stage["id"], action)
        for hand in ("left_hand", "right_hand"):
            if not str(stage.get(hand) or "").strip():
                add("hand_role", f"Missing {hand.replace('_', ' ')} role.", stage["id"])
        if not str(stage.get("contact_point") or "").strip():
            add("contact", "Missing contact point between tool/hand and material.", stage["id"])

    # Extra-hand heuristic (ignore negated safety phrasing)
    for stage in stages:
        blob = _blob(stage)
        if re.search(
            r"(?<!\bnot )(?<!\bno )(?<!\bnever )(?<!\bavoid )\b(third hand|üçüncü el|three hands|extra hand|four hands)\b",
            blob,
        ):
            add("extra_hand", "Stage text implies more than one left and one right hand.", stage["id"], "error")

    tmpl_id = plan.get("template_id")
    tmpl = TEMPLATES.get(tmpl_id) if tmpl_id else None
    if tmpl:
        covered = set()
        joined = " ".join(_blob(s) for s in stages)
        for crit in tmpl["critical_stages"]:
            hit = any(
                any(kw in _blob(s) for kw in crit["keywords"])
                or crit["id"] in (s.get("template_stage_ids") or [])
                for s in stages
            )
            if hit:
                covered.add(crit["id"])
            else:
                add(
                    "missing_critical",
                    f"Missing critical stage: {crit['title']}.",
                    severity="error",
                )
        if tmpl.get("forbidden_regrowth"):
            if re.search(r"\b(regrow|grow back|yeniden büy|fills back|wood returns)\b", joined):
                add(
                    "regrowth",
                    "Wood carving plan must not regrow material into a carved cavity.",
                    severity="error",
                )
        # Finished product appearing before final stages
        early = stages[:-1]
        for stage in early:
            if re.search(r"\b(finished pitcher|completed product|bitmiş ürün|pour test)\b", _blob(stage)):
                if "finish" not in (stage.get("template_stage_ids") or []):
                    add(
                        "early_finish",
                        "Finished-product presentation appears before late finishing stages.",
                        stage["id"],
                        "error",
                    )

    total = sum(int(s.get("duration_sec") or 0) for s in stages)
    requested = int(plan.get("total_seconds_requested") or total)
    if requested and total > requested * 1.35:
        add(
            "duration_over",
            f"Stage durations total {total}s but requested about {requested}s. "
            "Do not silently drop critical stages; raise duration or simplify the product with the user.",
            severity="warn",
        )
    # Compressing many critical ops into one short card
    for stage in stages:
        if len(stage.get("template_stage_ids") or []) >= 3 and int(stage.get("duration_sec") or 5) <= 5:
            add(
                "stacked_critical",
                "Multiple critical operations stacked into one short shot.",
                stage["id"],
                "error",
            )

    if not plan.get("starting_material"):
        add("start_material", "Starting raw material is not stated.", severity="warn")
    if not plan.get("template_id"):
        add(
            "unverified_craft",
            "No verified craft template matched; treat process order as uncertain.",
            severity="warn",
        )

    # Attach per-stage warnings for UI cards
    by_stage: dict[str, list[str]] = {}
    for issue in issues:
        sid = issue.get("stage_id")
        if sid:
            by_stage.setdefault(sid, []).append(issue["message"])
    for stage in stages:
        stage["warnings"] = list(dict.fromkeys((stage.get("warnings") or []) + by_stage.get(stage["id"], [])))

    fatal = any(i.get("severity") == "error" for i in issues)
    return {
        "ok": not fatal,
        "issues": issues,
        "pass": "structural",
        "disclaimer": DISCLAIMER,
        "covered_template_stages": sorted(covered) if tmpl else [],
    }


def merge_llm_audit(plan: dict[str, Any], payload: Any) -> dict[str, Any]:
    data = extract_json(payload) if not isinstance(payload, dict) else payload
    issues = list((plan.get("audit") or {}).get("issues") or [])
    if isinstance(data, dict):
        for row in data.get("issues") or []:
            if not isinstance(row, dict):
                continue
            msg = str(row.get("message") or "").strip()
            if not msg:
                continue
            sid = row.get("stage_id")
            if sid and not any(s["id"] == sid for s in plan.get("stages") or []):
                sid = None
            issues.append({
                "code": str(row.get("code") or "llm_audit")[:64],
                "message": msg[:500],
                "stage_id": sid,
                "severity": "warn" if row.get("severity") not in ("error", "warn") else row["severity"],
                "source": "llm",
            })
    # Keep previous plan; only annotate
    plan = copy.deepcopy(plan)
    fatal = any(i.get("severity") == "error" for i in issues)
    plan["audit"] = {
        "ok": not fatal,
        "issues": issues[:80],
        "pass": "structural+llm",
        "disclaimer": DISCLAIMER,
    }
    by_stage: dict[str, list[str]] = {}
    for issue in issues:
        if issue.get("stage_id"):
            by_stage.setdefault(issue["stage_id"], []).append(issue["message"])
    for stage in plan["stages"]:
        stage["warnings"] = list(dict.fromkeys((stage.get("warnings") or []) + by_stage.get(stage["id"], [])))[:12]
    return plan


def planning_messages(idea: str, *, clip: int, total_seconds: int, ui_lang: str, template: dict | None) -> list[dict[str, str]]:
    inventory = []
    if template:
        inventory = [{"id": c["id"], "title": c["title"]} for c in template["critical_stages"]]
    system = (
        "You are the Handmade Build Planner inside H3 Studio. Return ONE JSON object only. "
        f"schema={SCHEMA}. Fields: product, category, template_id, starting_material, target_result, "
        "clip_seconds, total_seconds_requested, shared_context, stages[], uncertainties[], sources[]. "
        "Each stage needs: id, title, critical, template_stage_ids, start_state, action, left_hand, right_hand, "
        "tool, contact_point, end_state, sound, duration_sec, depends_on, transfers_to_next, wait_cut|null, prompt. "
        "This is NOT prompt beautification: invent the real process order from raw material to finished product. "
        "One visible critical operation per stage. Carry end_state into the next start_state. "
        "Max one left and one right hand with explicit roles. Shared_context = static invariants only "
        "(no future tools/actions/finished geometry). "
        "If duration is tight, do NOT drop critical stages or stack them into one shot; list them all and note duration pressure in uncertainties. "
        "English for visual fields. "
        f"UI language for uncertainty notes: {ui_lang}. "
        + SCOPE_NOTE
    )
    if template:
        system += f" Use template_id={template['id']} and cover EVERY critical stage id: {json.dumps(inventory, ensure_ascii=False)}."
    else:
        system += " template_id=null; mark uncertainties that process order is unverified."
    user = {
        "idea": idea,
        "clip_seconds": clip,
        "total_seconds_requested": total_seconds,
        "template": {
            "id": template["id"],
            "product": template["product"],
            "starting_material": template["starting_material"],
            "target_result": template["target_result"],
            "critical_stages": inventory,
            "sources": template.get("sources"),
        } if template else None,
        "rules": [
            "opening must be true raw/start material",
            "no finished features before the stage that creates them",
            "show both ends of two-ended joints",
            "waiting needs placement + time cut + retrieval",
        ],
    }
    return [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]


def audit_messages(plan: dict[str, Any], ui_lang: str) -> list[dict[str, str]]:
    system = (
        "You audit a handmade build plan. Return JSON {\"issues\":[{\"stage_id\":id|null,"
        "\"code\":\"missing_critical|duplicate_state|early_finish|hands|duration|regrowth|other\","
        "\"severity\":\"error|warn\",\"message\":\"short note in UI language\"}]}. "
        "Do not rewrite stages. Cite only problems you can justify from the plan text. "
        "If unsure, return {\"issues\":[]}. "
        f"UI language: {ui_lang}. Reminder: {DISCLAIMER}"
    )
    slim = {
        "template_id": plan.get("template_id"),
        "starting_material": plan.get("starting_material"),
        "target_result": plan.get("target_result"),
        "stages": [
            {k: s.get(k) for k in (
                "id", "title", "template_stage_ids", "start_state", "action",
                "left_hand", "right_hand", "end_state", "duration_sec", "wait_cut",
            )}
            for s in plan.get("stages") or []
        ],
        "structural_issues": (plan.get("audit") or {}).get("issues"),
    }
    return [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(slim, ensure_ascii=False)}]


def split_stage_parts(
    stages: list[Any] | None,
    *,
    max_per_part: int = CONTINUUM_MAX_SECTIONS,
) -> list[dict[str, Any]]:
    """Split stages into Continuum-sized parts without dropping any stage."""
    rows = [s for s in (stages or []) if isinstance(s, dict)]
    if not rows:
        return []
    max_per_part = max(1, int(max_per_part or CONTINUUM_MAX_SECTIONS))
    chunks: list[list[dict[str, Any]]] = []
    for i in range(0, len(rows), max_per_part):
        chunks.append(rows[i : i + max_per_part])
    part_count = len(chunks)
    parts: list[dict[str, Any]] = []
    for idx, chunk in enumerate(chunks, start=1):
        parts.append({
            "part_index": idx,
            "part_count": part_count,
            "stages": chunk,
            "stage_ids": [str(s.get("id") or "") for s in chunk],
        })
    return parts


def continuum_transfer(plan: dict[str, Any], *, part_index: int | None = None) -> dict[str, Any]:
    """Continuum payload. Plans over 16 stages become explicit parts — never silent trim."""
    stages = [s for s in (plan.get("stages") or []) if isinstance(s, dict)]
    parts_raw = split_stage_parts(stages)
    parts: list[dict[str, Any]] = []
    for part in parts_raw:
        prompts = [str(s.get("prompt") or stage_prompt(s)).strip() for s in part["stages"]]
        parts.append({
            "part_index": part["part_index"],
            "part_count": part["part_count"],
            "continuum_segment_prompts": prompts,
            "stage_ids": part["stage_ids"],
            "note": (
                f"Part {part['part_index']}/{part['part_count']}: "
                f"{len(prompts)} Continuum sections (max {CONTINUUM_MAX_SECTIONS})."
            ),
        })
    active = 1
    if part_index is not None:
        try:
            active = max(1, min(len(parts) or 1, int(part_index)))
        except (TypeError, ValueError):
            active = 1
    active_part = parts[active - 1] if parts else {
        "part_index": 1,
        "part_count": 0,
        "continuum_segment_prompts": [],
        "stage_ids": [],
        "note": "",
    }
    message = ""
    if len(parts) > 1:
        message = (
            f"Plan has {len(stages)} stages; Continuum accepts at most {CONTINUUM_MAX_SECTIONS} "
            f"sections per run. Split into {len(parts)} parts with no stages dropped. "
            f"Showing part {active}/{len(parts)}."
        )
    return {
        "continuum_context": str(plan.get("shared_context") or "").strip(),
        "continuum_segment_prompts": list(active_part.get("continuum_segment_prompts") or []),
        "clip_seconds": int(plan.get("clip_seconds") or 5),
        "stage_ids": [s["id"] for s in stages],
        "active_part_index": active,
        "part_count": len(parts),
        "parts": parts,
        "dropped_stages": False,
        "total_stages": len(stages),
        "message": message,
        "disclaimer": DISCLAIMER,
    }


def director_transfer(plan: dict[str, Any]) -> dict[str, Any]:
    """Cinema-compatible section package; does not invent assets beyond a generic bench."""
    stages = [s for s in (plan.get("stages") or []) if isinstance(s, dict)]
    location = "Workbench"
    parts = split_stage_parts(stages)
    sections: list[dict[str, Any]] = []
    chapters: list[str] = []
    for part in parts:
        chapter = (
            f"Part {part['part_index']}/{part['part_count']}"
            if part["part_count"] > 1
            else "Build"
        )
        if chapter not in chapters:
            chapters.append(chapter)
        for i, stage in enumerate(part["stages"]):
            sections.append({
                "title": stage.get("title") or f"Stage {len(sections) + 1}",
                "location": location,
                "character": "",
                "action": stage.get("action") or "",
                "dialogue": "",
                "dialogue_lang": "English",
                "camera": "locked close on hands and workpiece",
                "visual_style": "photoreal workshop ASMR",
                "audio": stage.get("sound") or "diegetic tool contact",
                "music": "N/A",
                "important": stage.get("transfers_to_next") or "",
                "opening_frame": stage.get("planned_start_state") or stage.get("start_state") or "",
                "ending_frame": stage.get("planned_end_state") or stage.get("end_state") or "",
                # First stage of each Continuum-sized part starts a new take.
                "mode": "t2v" if i == 0 else "continue",
                "chapter": chapter,
                "h3Prompt": stage.get("prompt") or stage_prompt(stage),
                "durationSec": stage.get("duration_sec") or plan.get("clip_seconds") or 5,
                "build_stage_id": stage.get("id"),
                "build_part_index": part["part_index"],
                "build_part_count": part["part_count"],
                "planned_start_state": stage.get("planned_start_state"),
                "planned_end_state": stage.get("planned_end_state"),
                "actual_end_state": stage.get("actual_end_state") or "",
                "actual_end_accepted": bool(stage.get("actual_end_accepted")),
            })
    message = ""
    if len(parts) > 1:
        message = (
            f"Plan has {len(stages)} stages; Continuum limit is {CONTINUUM_MAX_SECTIONS} "
            f"sections. Film shots keep all stages across {len(parts)} parts."
        )
    return {
        "schema": "h3-cinema/v1",
        "title": plan.get("product") or "Handmade build",
        "logline": plan.get("idea") or plan.get("target_result") or "",
        "characters": [],
        "locations": [{"name": location, "notes": "Worn craft workbench, fixed close framing, adult hands only."}],
        "creatures": [],
        "vehicles": [],
        "chapters": chapters,
        "sections": sections,
        "setup": {"purpose": "handmade"},
        "studio_mode": "seamless",
        "build_plan": plan,
        "build_plan_id": plan.get("template_id"),
        "shared_context": plan.get("shared_context"),
        "parts": [
            {
                "part_index": p["part_index"],
                "part_count": p["part_count"],
                "stage_ids": p["stage_ids"],
                "section_count": len(p["stages"]),
            }
            for p in parts
        ],
        "part_count": len(parts),
        "dropped_stages": False,
        "total_stages": len(stages),
        "message": message,
        "disclaimer": DISCLAIMER,
    }


def previous_build_linked_shot(shots: list[Any], shot_index: int) -> dict[str, Any] | None:
    if shot_index <= 0 or shot_index >= len(shots):
        return None
    for prev in reversed(shots[:shot_index]):
        if not isinstance(prev, dict):
            continue
        if not str(prev.get("build_stage_id") or "").strip():
            continue
        if not str(prev.get("text") or prev.get("h3Prompt") or "").strip():
            continue
        return prev
    return None


def _job_completes_shot(job: dict[str, Any], shot: dict[str, Any]) -> bool:
    if not isinstance(job, dict) or job.get("status") != "done":
        return False
    sid = str(shot.get("id") or "").strip()
    selected = str(shot.get("selected_job") or "").strip()
    jid = str(job.get("id") or "").strip()
    if selected and jid == selected:
        return True
    if sid and str(job.get("shot_id") or "") == sid:
        return True
    sections = job.get("continuum_scene_ids") or []
    if sid and isinstance(sections, list) and sections and str(sections[-1]) == sid:
        return True
    return False


def previous_shot_technically_complete(prev_shot: dict[str, Any], jobs: list[Any] | None) -> bool:
    return any(_job_completes_shot(j, prev_shot) for j in (jobs or []) if isinstance(j, dict))


def evaluate_continue_gate(
    *,
    shots: list[Any],
    shot_index: int,
    jobs: list[Any] | None = None,
) -> dict[str, Any]:
    """Gate continue / next-part production for build-planner-linked shots only."""
    if shot_index < 0 or shot_index >= len(shots):
        return {"ok": True, "skipped": True, "reasons": []}
    shot = shots[shot_index]
    if not isinstance(shot, dict) or not str(shot.get("build_stage_id") or "").strip():
        return {"ok": True, "skipped": True, "reasons": []}
    prev = previous_build_linked_shot(shots, shot_index)
    if not prev:
        return {"ok": True, "skipped": True, "reasons": []}

    reasons: list[dict[str, str]] = []
    if not previous_shot_technically_complete(prev, jobs):
        reasons.append({
            "code": "buildPlan.prevNotComplete",
            "message": "Previous build-plan stage is not finished yet (no completed clip).",
            "message_tr": "Önceki yapım aşaması teknik olarak bitmedi (tamamlanmış klip yok).",
        })
    if not str(prev.get("actual_end_state") or "").strip():
        reasons.append({
            "code": "buildPlan.prevEndMissing",
            "message": "Previous stage has no recorded actual end state.",
            "message_tr": "Önceki aşamanın gerçek bitiş durumu kaydedilmedi.",
        })
    if not prev.get("actual_end_accepted"):
        reasons.append({
            "code": "buildPlan.prevEndNotAccepted",
            "message": "Previous stage actual end state has not been accepted by the user.",
            "message_tr": "Önceki aşamanın gerçek bitiş durumu kullanıcı tarafından kabul edilmedi.",
        })
    return {
        "ok": not reasons,
        "skipped": False,
        "reasons": reasons,
        "previous_shot_id": str(prev.get("id") or ""),
        "previous_stage_id": str(prev.get("build_stage_id") or ""),
        "shot_id": str(shot.get("id") or ""),
        "stage_id": str(shot.get("build_stage_id") or ""),
    }


def gate_http_detail(gate: dict[str, Any], *, lang: str = "en") -> dict[str, Any]:
    reasons = list(gate.get("reasons") or [])
    first = reasons[0] if reasons else {}
    message = first.get("message_tr") if str(lang or "").startswith("tr") else first.get("message")
    if not message:
        message = first.get("message") or "Build-plan continue blocked."
    return {
        "code": "buildPlan.continueBlocked",
        "message": message,
        "reasons": reasons,
        "previous_shot_id": gate.get("previous_shot_id"),
        "previous_stage_id": gate.get("previous_stage_id"),
        "shot_id": gate.get("shot_id"),
        "stage_id": gate.get("stage_id"),
    }


def accept_stage_actual_end(
    plan: dict[str, Any],
    *,
    stage_id: str,
    actual_end_state: str,
    accepted: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    plan = copy.deepcopy(plan)
    target = None
    for stage in plan.get("stages") or []:
        if str(stage.get("id") or "") != str(stage_id):
            continue
        text = str(actual_end_state or "").strip()
        stage["actual_end_state"] = text
        stage["actual_end_accepted"] = bool(accepted) and bool(text)
        stage["actual_end_accepted_at"] = time.time() if stage["actual_end_accepted"] else None
        target = stage
        break
    if not target:
        raise ValueError("buildPlan.stageNotFound")
    return plan, target


def apply_acceptance_to_shots(
    shots: list[Any],
    *,
    stage_id: str,
    actual_end_state: str,
    accepted: bool,
) -> list[Any]:
    out = []
    for shot in shots or []:
        if not isinstance(shot, dict):
            out.append(shot)
            continue
        row = dict(shot)
        if str(row.get("build_stage_id") or "") == str(stage_id):
            text = str(actual_end_state or "").strip()
            row["actual_end_state"] = text
            row["actual_end_accepted"] = bool(accepted) and bool(text)
            row["actual_end_accepted_at"] = time.time() if row["actual_end_accepted"] else None
        out.append(row)
    return out


def copy_build_fields(src: dict[str, Any], dest: dict[str, Any] | None = None) -> dict[str, Any]:
    out = dest if isinstance(dest, dict) else {}
    for key in BUILD_SHOT_KEYS:
        if key not in src:
            continue
        val = src.get(key)
        if key == "actual_end_accepted":
            out[key] = bool(val)
        elif key in ("build_part_index", "build_part_count") and val not in (None, ""):
            try:
                out[key] = int(val)
            except (TypeError, ValueError):
                pass
        elif key == "actual_end_accepted_at":
            if val not in (None, ""):
                out[key] = val
        elif val not in (None, ""):
            out[key] = str(val).strip() if isinstance(val, str) else val
    return out


def ensure_prompts(plan: dict[str, Any]) -> dict[str, Any]:
    plan = copy.deepcopy(plan)
    shared = plan.get("shared_context") or ""
    for stage in plan.get("stages") or []:
        if not stage.get("prompt"):
            stage["prompt"] = stage_prompt(stage, shared=shared)
    return plan
