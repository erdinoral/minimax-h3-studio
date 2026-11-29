"""HTTP API for handmade step-by-step build planning. Never queues renders."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from lib import build_planner as bp
from lib import cinema

STUDIO_ROOT = Path(__file__).resolve().parent.parent
SAVE_FILE = STUDIO_ROOT / "data" / "build_plans.json"


class PlanBody(BaseModel):
    idea: str = Field(min_length=3, max_length=4000)
    purpose: str = "handmade"
    clip_seconds: int = Field(default=5, ge=4, le=15)
    total_seconds: int = Field(default=120, ge=5, le=600)
    ui_lang: str = "tr"
    model: str | None = None
    category_hint: str = ""
    skip_llm: bool = False


class AuditBody(BaseModel):
    plan: dict[str, Any]
    ui_lang: str = "tr"
    model: str | None = None
    skip_llm: bool = False


class SaveBody(BaseModel):
    key: str = Field(min_length=1, max_length=120)
    plan: dict[str, Any]
    workspace: str = "scene"


class AcceptEndBody(BaseModel):
    stage_id: str = Field(min_length=1, max_length=120)
    actual_end_state: str = Field(min_length=1, max_length=4000)
    accepted: bool = True
    shot_id: str | None = None
    sync_film: bool = True


class GateCheckBody(BaseModel):
    shot_id: str = Field(min_length=1, max_length=120)
    ui_lang: str = "tr"


def _load_store() -> dict[str, Any]:
    if not SAVE_FILE.exists():
        return {}
    try:
        data = json.loads(SAVE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_store(data: dict[str, Any]) -> None:
    SAVE_FILE.parent.mkdir(parents=True, exist_ok=True)
    SAVE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def create_router(llm, *, jobs: Callable[[], list] | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/build-plan")

    async def _chat(model: str | None, messages: list, tokens: int) -> str:
        picked = await asyncio.wait_for(llm.resolve_model(model), timeout=20)
        return await asyncio.wait_for(
            llm.chat(
                picked,
                messages,
                temperature=0.2,
                format_json=True,
                think=False,
                retries=1,
                num_predict=tokens,
            ),
            timeout=120,
        )

    @router.get("/templates")
    def templates():
        return {
            "scope_note": bp.SCOPE_NOTE,
            "disclaimer": bp.DISCLAIMER,
            "templates": [
                {
                    "id": t["id"],
                    "category": t["category"],
                    "product": t["product"],
                    "starting_material": t["starting_material"],
                    "critical_stage_count": len(t["critical_stages"]),
                }
                for t in bp.TEMPLATES.values()
            ],
        }

    @router.post("")
    async def create_plan(body: PlanBody):
        if body.purpose != "handmade":
            raise HTTPException(400, "buildPlan.handmadeOnly")
        # Refuse to run while implying a render; also ignore any busy queue.
        if jobs is not None:
            _ = jobs()  # presence check only — planning must not cancel or enqueue
        idea = body.idea.strip()
        tmpl = bp.match_template(idea, body.category_hint)
        seed = bp.seed_from_template(tmpl, clip=body.clip_seconds, idea=idea) if tmpl else None
        unknown_seed = {
            "product": idea[:120],
            "category": "unknown",
            "template_id": None,
            "starting_material": "state the true starting raw material",
            "target_result": "state the finished object",
            "clip_seconds": body.clip_seconds,
            "total_seconds_requested": body.total_seconds,
            "shared_context": (
                "Static only: one artisan, max one left and one right hand, same bench/light. "
                "No future finished geometry."
            ),
            "stages": [
                bp.empty_stage(
                    title="Define starting material",
                    start_state="Raw starting material on the bench",
                    action="Show and prepare the true starting material only.",
                    end_state="Starting material ready for the first forming step",
                    duration_sec=body.clip_seconds,
                ),
                bp.empty_stage(
                    title="Primary forming (unverified)",
                    start_state="Prepared starting material",
                    action="Perform one visible forming operation; verify craft order before trusting this.",
                    end_state="Material partially formed (unverified process)",
                    duration_sec=body.clip_seconds,
                ),
                bp.empty_stage(
                    title="Finishing / present (unverified)",
                    start_state="Formed workpiece",
                    action="Finish and present only after real preceding stages exist.",
                    end_state="Presented object (process unverified)",
                    duration_sec=body.clip_seconds,
                ),
            ],
            "uncertainties": [
                "No verified craft template matched this idea; process order is uncertain.",
            ],
            "sources": [],
            "idea": idea,
        }
        plan: dict[str, Any]
        used_llm = False
        if body.skip_llm:
            plan = seed if seed is not None else bp.normalize_plan(unknown_seed, idea=idea, clip=body.clip_seconds)
            if seed is not None:
                plan["total_seconds_requested"] = body.total_seconds
        else:
            try:
                raw = await _chat(
                    body.model,
                    bp.planning_messages(
                        idea,
                        clip=body.clip_seconds,
                        total_seconds=body.total_seconds,
                        ui_lang=body.ui_lang,
                        template=tmpl,
                    ),
                    6000,
                )
                plan = bp.normalize_plan(raw, idea=idea, clip=body.clip_seconds)
                if tmpl:
                    plan["template_id"] = plan.get("template_id") or tmpl["id"]
                    plan["sources"] = list(dict.fromkeys((plan.get("sources") or []) + list(tmpl.get("sources") or [])))
                used_llm = True
            except Exception:
                if seed is not None:
                    plan = seed
                    plan["uncertainties"] = list(plan.get("uncertainties") or []) + [
                        "LLM planning failed; showing verified template seed for editing.",
                    ]
                else:
                    plan = bp.normalize_plan(unknown_seed, idea=idea, clip=body.clip_seconds)
                    plan["uncertainties"] = list(plan.get("uncertainties") or []) + [
                        "LLM planning failed; editable unverified skeleton kept.",
                    ]

        plan = bp.ensure_prompts(plan)
        plan["total_seconds_requested"] = body.total_seconds
        plan["audit"] = bp.structural_audit(plan)
        if used_llm and not body.skip_llm:
            try:
                raw_audit = await _chat(
                    body.model,
                    bp.audit_messages(plan, body.ui_lang),
                    2500,
                )
                plan = bp.merge_llm_audit(plan, raw_audit)
            except Exception:
                plan["uncertainties"] = list(plan.get("uncertainties") or []) + [
                    "Second-pass LLM audit skipped after an error; structural audit remains.",
                ]
        return {
            "ok": True,
            "plan": plan,
            "used_llm": used_llm,
            "queued_render": False,
            "disclaimer": bp.DISCLAIMER,
        }

    @router.post("/audit")
    async def audit_plan(body: AuditBody):
        try:
            plan = bp.normalize_plan(body.plan)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        previous = copy_plan_safe(body.plan)
        plan = bp.ensure_prompts(plan)
        plan["audit"] = bp.structural_audit(plan)
        if not body.skip_llm:
            try:
                raw_audit = await _chat(body.model, bp.audit_messages(plan, body.ui_lang), 2500)
                plan = bp.merge_llm_audit(plan, raw_audit)
            except Exception:
                plan["uncertainties"] = list(plan.get("uncertainties") or []) + [
                    "LLM audit unavailable; structural findings only.",
                ]
        # Never drop the caller's stages if normalization somehow emptied them
        if not plan.get("stages") and previous.get("stages"):
            raise HTTPException(400, "buildPlan.preserveFailed")
        return {"ok": True, "plan": plan, "queued_render": False, "disclaimer": bp.DISCLAIMER}

    @router.post("/transfer/scene")
    def transfer_scene(body: dict[str, Any]):
        try:
            plan = bp.normalize_plan(body.get("plan") or body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        plan = bp.ensure_prompts(plan)
        part_index = body.get("part_index")
        transfer = bp.continuum_transfer(plan, part_index=part_index)
        return {"ok": True, "transfer": transfer, "queued_render": False}

    @router.post("/transfer/director")
    def transfer_director(body: dict[str, Any]):
        try:
            plan = bp.normalize_plan(body.get("plan") or body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        plan = bp.ensure_prompts(plan)
        package = bp.director_transfer(plan)
        # Optionally stash on active film without generating
        if body.get("attach_to_film"):
            film = cinema.load()
            film["build_plan"] = plan
            cinema.save(film, preserve_stills=True)
            package["film_id"] = film.get("film_id")
        return {"ok": True, "package": package, "queued_render": False}

    @router.post("/accept-end")
    def accept_end(body: AcceptEndBody):
        """Record user acceptance of a stage's real end state. Never queues renders."""
        film = cinema.load()
        plan = film.get("build_plan") if isinstance(film.get("build_plan"), dict) else None
        if not plan or not plan.get("stages"):
            store = _load_store()
            # Prefer newest saved handmade plan if film has none
            saved = sorted(store.values(), key=lambda x: x.get("updated_at") or 0, reverse=True)
            plan = (saved[0].get("plan") if saved else None) or {}
        try:
            plan = bp.normalize_plan(plan)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        try:
            plan, stage = bp.accept_stage_actual_end(
                plan,
                stage_id=body.stage_id,
                actual_end_state=body.actual_end_state,
                accepted=body.accepted,
            )
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        if body.sync_film:
            film = cinema.load()
            film["build_plan"] = plan
            film["shots"] = bp.apply_acceptance_to_shots(
                film.get("shots") or [],
                stage_id=body.stage_id,
                actual_end_state=body.actual_end_state,
                accepted=body.accepted,
            )
            if body.shot_id:
                for shot in film.get("shots") or []:
                    if str(shot.get("id") or "") == body.shot_id:
                        shot["build_stage_id"] = shot.get("build_stage_id") or body.stage_id
                        shot["actual_end_state"] = str(body.actual_end_state).strip()
                        shot["actual_end_accepted"] = bool(body.accepted)
                        break
            cinema.save(film, preserve_stills=True)
        return {
            "ok": True,
            "queued_render": False,
            "stage": stage,
            "plan": plan,
            "actual_end_accepted": bool(stage.get("actual_end_accepted")),
        }

    @router.post("/continue-gate")
    def continue_gate(body: GateCheckBody):
        film = cinema.load()
        shots = film.get("shots") or []
        index = next((i for i, s in enumerate(shots) if str(s.get("id") or "") == body.shot_id), -1)
        if index < 0:
            raise HTTPException(404, "Scene not found")
        job_list = jobs() if jobs is not None else []
        gate = bp.evaluate_continue_gate(shots=shots, shot_index=index, jobs=job_list)
        detail = bp.gate_http_detail(gate, lang=body.ui_lang) if not gate.get("ok") and not gate.get("skipped") else None
        return {"ok": True, "gate": gate, "blocked": bool(detail), "detail": detail, "queued_render": False}

    @router.get("/saved/{key}")
    def get_saved(key: str):
        store = _load_store()
        item = store.get(key)
        if not item:
            raise HTTPException(404, "buildPlan.notFound")
        return item

    @router.put("/saved")
    def put_saved(body: SaveBody):
        try:
            plan = bp.normalize_plan(body.plan)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        store = _load_store()
        store[body.key] = {
            "key": body.key,
            "workspace": body.workspace,
            "updated_at": time.time(),
            "plan": plan,
        }
        # Cap store size
        if len(store) > 40:
            oldest = sorted(store.items(), key=lambda kv: kv[1].get("updated_at") or 0)
            for k, _ in oldest[: len(store) - 40]:
                store.pop(k, None)
        _save_store(store)
        if body.workspace == "director":
            film = cinema.load()
            film["build_plan"] = plan
            cinema.save(film, preserve_stills=True)
        return {"ok": True, "key": body.key, "queued_render": False}

    return router


def copy_plan_safe(plan: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads(json.dumps(plan))
    except (TypeError, ValueError):
        return {}
