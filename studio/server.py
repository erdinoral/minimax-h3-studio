"""H3 Studio — FastAPI front for MiniMax H3 ComfyUI (does not modify Comfy)."""
from __future__ import annotations

import ssl
import hashlib
import asyncio
import atexit
import contextvars
import json
import logging
import math
import os
import re
import shutil
import sys
import time
import uuid
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Optional, Literal

import httpx
import psutil  # Moved from _acquire_single_instance for consistency
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, PrivateAttr, field_validator

# Optional progress sink for /api/director/chat/stream (thinking deltas)
_director_progress: contextvars.ContextVar = contextvars.ContextVar(
    "director_progress", default=None
)

from lib import h3_enhancements, continuum, video_labels, video_upscale, native_continuation, motion_long, face_crop
from lib import swap_bindings as swap_map
from lib import local_quality
from lib import h3_acceleration, render_control, diagnostics
from lib import motionbricks
from lib import sketch
from lib import shot_reproduce
from lib import decode_recovery
from lib import backdrop as chroma_backdrop
from lib.comfy import (
    ComfyClient,
    build_t2v_prompt,
    build_ref2va_prompt,
    apply_beta57,
    add_h3_first_frame_guide,
    build_multishot_prompt,
    detect_sage_mode,
    detect_multishot_pack,
    detect_h3_tae,
    detect_vfi_model,
    enhance_ref_prompt,
    enhance_video_ref_prompt,
    MULTISHOT_MAX_SHOTS,
)
from lib import look_sheets
from lib import h3_models, optional_models
from lib import lora_access
from lib import model_storage
from lib import model_downloads
from lib.lora_guidance import guidance, guidance_block, save_guidance
from lib import qwen_still
from lib import h3_image
from lib.loras import (
    LORAS_DIR,
    apply_selected_triggers,
    dest_for,
    file_ready,
    valid_safetensors,
    verify_download,
    filename_from_url,
    find_spec,
    is_h3_lora_name,
    is_still_lora,
    public_list,
    spec_ready,
    still_catalog_spec,
)
from lib.director import (
    normalize_style,
    style_craft_line,
    apply_audio_policy,
    apply_directives_to_outline,
    apply_shot_patches,
    build_scene_placeholder_shot,
    camera_for_outline_index,
    diversify_outline_cameras,
    ensure_dialogue_in_h3_prompt,
    ensure_camera_in_h3_prompt,
    ensure_shot_count_sync,
    extract_json_object,
    fallback_director_reply,
    format_brief_board,
    format_cinema_board,
    infer_duration_and_shots,
    is_thin_template_prompt,
    merge_session_directives,
    normalize_shot_outline,
    outline_link,
    scene_format_addendum,
    scene_format_from_text,
    scene_format_question,
    opening_message,
    outline_generation_user_prompt,
    PLAN_MODE_ADDENDUM,
    CINEMA_STUDIO_ADDENDUM,
    ready_shots_reply,
    score_h3_prompt,
    single_shot_user_prompt,
    skeleton_brief_from_text,
    system_prompt,
    ui_lang_addendum,
    ui_lang_name,
    normalize_ui_lang,
    validate_brief,
    _clean_shot,
    force_continue_chain,
    expected_shot_count,
    infer_continue_chain_intent,
    MIN_H3_PROMPT_CHARS,
)
from lib.frames import duration_to_length, extract_audio, extract_audio_tail, extract_last_frame, resize_image, strip_audio, trim_short_clip
from lib.music import (
    build_song_director_seed,
    concat_and_mux,
    concat_keep_audio,
    concat_keep_audio_mix_score,
    load_meta,
    probe_energy_timeline,
    save_upload,
    stamp_shots_with_timeline,
    suggested_sections,
    update_meta,
)
from lib.llm import LlmRouter
from lib.notify import NotifyService
from lib.ollama import OllamaClient
from lib import slog
from lib import cinema
from lib import cinema_planner
from lib import story_memory
from lib import cinematic_craft
from lib import asset_references
from lib import director_identity
from lib import film_rules
from lib import director_phase2
from lib import director_phase3
from lib import director_scope
from lib import director_plan
from lib import embedded_llm as embedded_llm_mod
from lib.llm_runtime import GpuBusy, gpu_gate
from lib import donors as donor_roll
from lib import studio_update

ROOT = Path(__file__).resolve().parent
_TEST_ISOLATION = None
if os.environ.get("H3_STUDIO_TEST") == "1":
    from lib.test_isolation import require_isolated_paths
    _TEST_ISOLATION = require_isolated_paths()
DATA = Path(_TEST_ISOLATION["data"]) if _TEST_ISOLATION else (Path(os.environ["H3_STUDIO_DATA"]) if os.environ.get("H3_STUDIO_DATA") else ROOT / "data")
CLIPS = DATA / "clips"
FRAMES = DATA / "frames"
GALLERY = Path(_TEST_ISOLATION["gallery"]) if _TEST_ISOLATION else DATA / "gallery"
REFS = DATA / "refs"
REF_VIDEOS = DATA / "ref_videos"
REF_AUDIOS = DATA / "ref_audio"
MUSIC = DATA / "music"
CINEMA_FINALS = DATA / "cinema_finals"
COMFY_ROOT = Path(_TEST_ISOLATION["models"]).parent if _TEST_ISOLATION else ROOT.parent / "app"
COMFY_OUTPUT = Path(_TEST_ISOLATION["output"]) if _TEST_ISOLATION else COMFY_ROOT / "output"
COMFY_INPUT = Path(_TEST_ISOLATION["input"]) if _TEST_ISOLATION else COMFY_ROOT / "input"
ALLOWED_DURATIONS = (2, 3, 4, 5, 6, 8, 10, 15)
LOGS = Path(_TEST_ISOLATION["logs"]) if _TEST_ISOLATION else ROOT / "logs"
if _TEST_ISOLATION:
    tempfile.tempdir = str(_TEST_ISOLATION["tmp"])
JOBS_FILE = DATA / "jobs.json"
GALLERY_FILE = DATA / "gallery.json"
REFS_META_FILE = DATA / "refs_meta.json"
SESSIONS_FILE = DATA / "director_sessions.json"
LLM_SETTINGS_FILE = DATA / "llm_settings.json"
NOTIFY_SETTINGS_FILE = DATA / "notify_settings.json"
PRODUCTION_FILE = DATA / "production.json"
CINEMA_FILE = DATA / "cinema.json"
STATIC = ROOT / "static"


def _slug_clip(text: str, *, max_len: int = 36) -> str:
    """ASCII-ish slug from prompt / title for download filenames."""
    t = (text or "").strip().lower()
    t = re.sub(r"[^\w\s\-]+", "", t, flags=re.UNICODE)
    t = re.sub(r"[\s_]+", "-", t).strip("-")
    if not t:
        return "clip"
    return t[:max_len].rstrip("-") or "clip"


def video_download_name(meta: Optional[dict] = None, *, item_id: str = "") -> str:
    """Unique download filename — never generic 'video.mp4'."""
    m = meta if isinstance(meta, dict) else {}
    jid = str(m.get("id") or item_id or "").strip() or uuid.uuid4().hex[:8]
    short = jid.replace("-", "")[:8]
    prompt = str(m.get("prompt") or m.get("title") or m.get("logline") or "").strip()
    # Prefer first meaningful line / outline title vibe
    first = ""
    for line in prompt.splitlines():
        line = line.strip()
        if len(line) >= 8 and not line.lower().startswith("continue directly"):
            first = line
            break
    if not first:
        first = prompt[:80]
    slug = _slug_clip(first)
    bi = m.get("batch_index")
    shot = ""
    try:
        if bi is not None and int(bi) > 0:
            shot = f"_s{int(bi):02d}"
    except (TypeError, ValueError):
        shot = ""
    purpose = str(m.get("purpose") or "").strip().lower().replace(" ", "-")
    pur = f"_{purpose}" if purpose and purpose not in ("short_film", "auto", "") else ""
    return f"h3{pur}_{slug}{shot}_{short}.mp4"


def _video_file_response(
    path: Path,
    *,
    meta: Optional[dict] = None,
    item_id: str = "",
    download: bool = False,
) -> FileResponse:
    name = video_download_name(meta, item_id=item_id or (meta or {}).get("id") or "")
    if download:
        return FileResponse(
            path,
            media_type="video/mp4",
            filename=name,
            content_disposition_type="attachment",
        )
    # Inline for <video src> — still expose a real filename for Save As
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=name,
        content_disposition_type="inline",
    )


def _prompt_optimize_instruction(enabled: bool) -> str:
    """Extra system guidance when the user opts into LLM prompt polishing (not a LoRA)."""
    if not enabled:
        return ""
    return (
        "\n\nPROMPT OPTIMIZE: Edit the draft into H3 Studio author fields, then the "
        "official three-block H3 prompt: integrated_multimodal_description / "
        "overall_soundscape / non_diegetic_music. Keep names, wardrobe, location, "
        "camera, <d>[Lang]…</d> dialogue, silent/audio intent, opening_frame, "
        "ending_frame, beats (second-by-second rows), reference_subjects, "
        "reference_environment, and camera_* fields. Never delete or collapse "
        "local-second timeline rows. No commentary."
    )


def _seed_scene_structured(raw: str) -> dict[str, str]:
    parsed = cinema.parse_h3_prompt(raw)
    if cinema._has_author_fields(parsed):
        if not str(parsed.get("beats") or "").strip():
            extracted = cinematic_craft.extract_beats_from_h3_prompt(raw)
            if extracted:
                parsed["beats"] = extracted
        return parsed
    seeded = cinema._clean_structured({})
    seeded["action"] = (raw or "").strip()
    extracted = cinematic_craft.extract_beats_from_h3_prompt(raw)
    if extracted:
        seeded["beats"] = extracted
    return seeded


def _structured_from_rewrite_payload(raw: Any, seed: dict[str, str]) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    if isinstance(src.get("structured"), dict):
        src = src["structured"]
    merged = cinema._clean_structured(seed)
    for key in cinema._STRUCTURED_KEYS:
        val = src.get(key)
        if val is None:
            continue
        text = str(val).strip()
        if text:
            merged[key] = text
    # Never drop protected continuity/timeline fields when the model omits them.
    for key in cinematic_craft.PRESERVE_REWRITE_KEYS:
        old = str(seed.get(key) or "").strip()
        if old and not str(merged.get(key) or "").strip():
            merged[key] = old
    return merged


async def _rewrite_scene_text(
    raw: str,
    *,
    enabled: bool,
    context: str = "",
    require: bool = False,
    duration: Optional[int] = None,
) -> str:
    """Polish a Sahne draft into H3 Studio fields, then compose the official 3-block prompt."""
    text = (raw or "").strip()
    if not text or not enabled:
        return text
    try:
        model = await llm.resolve_model(None)
    except Exception as e:
        if require:
            raise HTTPException(503, "The Director LLM is not ready — set a model/key in Settings") from e
        return text
    seed = _seed_scene_structured(text)
    dur = int(duration or 5)
    if dur not in (2, 3, 4, 5, 6, 8, 10, 15):
        dur = 5
    preserve_list = ", ".join(cinematic_craft.PRESERVE_REWRITE_KEYS)
    sys = (
        "You are the MiniMax H3 prompt editor for H3 Studio. "
        "Edit the user's draft into our author fields. Do not invent a new story. "
        "Keep character and location names exactly. Visual fields in English. "
        "Dialogue may stay in the spoken language; set dialogue_lang (auto|tr|en|ar|…). "
        "Return ONLY JSON with string fields: "
        "title, location, character, action, dialogue, dialogue_lang, camera, "
        "visual_style, audio, music, important, beats, opening_frame, ending_frame, "
        "reference_subjects, reference_environment, camera_framing, camera_angle, "
        "camera_movement, camera_amplitude, camera_speed, camera_target, transition. "
        "action = this clip only, present tense, visible. "
        "camera = shot size / move. "
        "beats = multiline local-second rows (0–1 s | …) covering the clip; never delete them. "
        f"Never empty these if present in CURRENT FIELDS: {preserve_list}. "
        "visual_style = Live-action, cinematic unless the draft asks otherwise. "
        "audio = diegetic. music = N/A unless the user asked for score. "
        "important = must-lock constraints only. "
        "No markdown, no extra keys, no explanation.\n"
        + cinematic_craft.select_packs("rewrite")
        + _prompt_optimize_instruction(True)
    )
    if context.strip():
        sys += "\n\nCONTEXT:\n" + context.strip()[:2000]
    user = (
        "DRAFT:\n"
        + text[:8000]
        + "\n\nCURRENT FIELDS:\n"
        + json.dumps(seed, ensure_ascii=False)
    )
    try:
        out = await llm.chat(
            model,
            [
                {"role": "system", "content": sys},
                {"role": "user", "content": user},
            ],
            temperature=0.35,
            think=False,
            format_json=True,
            retries=2,
            num_predict=2048,
        )
        payload = extract_json_object(out) or {}
        merged = _structured_from_rewrite_payload(payload, seed)
        if not cinema._has_author_fields(merged) and cinema._looks_like_h3_prompt(out):
            merged = cinema.parse_h3_prompt(out)
        integrity = cinematic_craft.timeline_integrity(seed, merged, dur)
        if not integrity["ok"]:
            slog.warn("prompt rewrite integrity fail", lost=integrity.get("lost"))
            if require:
                # Prefer original over a rewrite that dropped critical timeline/identity.
                return text
            return text
        composed = cinema.compose_h3_prompt(merged)
        if composed:
            return composed
        if cinema._looks_like_h3_prompt(out or ""):
            recovered = cinema.compose_h3_prompt(cinema.parse_h3_prompt(out))
            if recovered:
                return recovered
        if require:
            raise HTTPException(502, "The rewrite did not fit the H3 structure — try again")
        return text
    except HTTPException:
        raise
    except Exception as e:
        slog.warn("prompt rewrite skipped", err=e)
        if require:
            raise HTTPException(502, f"Rewrite error: {e}") from e
        return text

def _normalize_http_url(raw: str, default: str) -> str:
    u = (raw or "").strip() or default
    if not u.startswith(("http://", "https://")):
        u = "http://" + u.lstrip("/")
    return u.rstrip("/")


COMFY_URL = _normalize_http_url(os.environ.get("COMFY_URL") or "", "http://127.0.0.1:8188")
if _TEST_ISOLATION and COMFY_URL.rstrip("/") != str(_TEST_ISOLATION["comfy_url"]).rstrip("/"):
    raise RuntimeError("Isolated Studio refused a Comfy URL that was not verified")
OLLAMA_URL = _normalize_http_url(os.environ.get("OLLAMA_URL") or "", "http://127.0.0.1:11434")
HOST = os.environ.get("STUDIO_HOST", "127.0.0.1")
PORT = int(os.environ.get("STUDIO_PORT", "8787"))


class _QuietSuccessfulGets(logging.Filter):
    """The UI polls jobs/system/health every few seconds; keep failures and writes in the log."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and args[1] == "GET":
            try:
                return int(args[4]) >= 400
            except (TypeError, ValueError):
                return True
        return True


logging.getLogger("uvicorn.access").addFilter(_QuietSuccessfulGets())
# One Studio process per installation — shared jobs.json must not have two queue loops.
LOCK_FILE = DATA / "studio.lock"
_lock_fh = None




def _release_single_instance() -> None:
    global _lock_fh
    if _lock_fh is not None:
        _lock_fh.close()
        _lock_fh = None


def _acquire_single_instance() -> None:
    """Own the data directory across all HTTP ports, before loading queues."""
    global _lock_fh
    from lib.single_instance import acquire

    DATA.mkdir(parents=True, exist_ok=True)
    try:
        _lock_fh = acquire(DATA / "studio.instance.lock")
    except OSError:
        raise RuntimeError(
            f"H3 Studio already owns {DATA}. Use the running Studio; "
            "a second port must not load or overwrite the same queue/gallery."
        ) from None
    atexit.register(_release_single_instance)
    # Keep the diagnostic PID separate from the persistent OS lock file.
    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    print(f"Studio single-instance lock: pid={os.getpid()} data={DATA}", flush=True)

# Base sizes at ~1080p short-edge reference; quality scales short edge.
# H3 requires width/height multiples of 32 (see workflow Resolution Selector).
ASPECT_PRESETS = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "21:9": (2560, 1080),
    "4:3": (1440, 1080),
}

# Official Comfy MiniMax H3 Size Settings Reference (ResolutionSelector, multiple=32).
# Six practical MP tiers; legacy 720/1080 alias to 736/1088.
# Sizes from: total=mp*1024², scale=sqrt(total/(wr*hr)), round to ×32.
H3_QUALITY_SIZES = {
    "16:9": {
        "352": (608, 352),
        "480": (864, 480),
        "608": (1056, 608),
        "736": (1280, 736),
        "768": (1344, 768),
        "1088": (1920, 1088),
    },
    "9:16": {
        "352": (352, 608),
        "480": (480, 864),
        "608": (608, 1056),
        "736": (736, 1280),
        "768": (768, 1344),
        "1088": (1088, 1920),
    },
    "1:1": {
        "352": (448, 448),
        "480": (640, 640),
        "608": (800, 800),
        "736": (960, 960),
        "768": (1024, 1024),
        "1088": (1440, 1440),
    },
    "21:9": {
        "352": (704, 288),
        "480": (992, 416),
        "608": (1216, 512),
        "736": (1472, 640),
        "768": (1536, 672),
        "1088": (2208, 960),
    },
    "4:3": {
        "352": (544, 384),
        "480": (736, 576),
        "608": (928, 672),
        "736": (1120, 832),
        "768": (1184, 864),
        "1088": (1664, 1248),
    },
}

QUALITY_ALIASES = {"720": "736", "1080": "1088"}
QUALITY_KEYS = ("352", "480", "608", "736", "768", "1088")

# Canonical key → short-edge label (16:9); used for fallback scaling
QUALITY_SHORT_EDGE = {
    "352": 352,
    "480": 480,
    "608": 608,
    "736": 736,
    "768": 768,
    "1088": 1088,
    # legacy
    "720": 736,
    "1080": 1088,
}


def normalize_quality(quality: str) -> str:
    q = str(quality or "736").strip()
    q = QUALITY_ALIASES.get(q, q)
    return q if q in QUALITY_KEYS else "736"


def snap32(v: float) -> int:
    """Nearest multiple of 32 (half-up). 720 → 736, matching H3 table."""
    return max(32, int(math.floor(float(v) / 32.0 + 0.5) * 32))


def snap_h3_size(width: int, height: int) -> tuple[int, int]:
    return snap32(width), snap32(height)


def resolve_size(aspect: str, quality: str = "736") -> tuple[int, int]:
    q = normalize_quality(quality)
    preset = H3_QUALITY_SIZES.get(aspect, {}).get(q)
    if preset:
        return preset
    # Legacy alias keys may still sit in the table under canonical form only
    preset = H3_QUALITY_SIZES.get(aspect, {}).get(QUALITY_ALIASES.get(str(quality), q))
    if preset:
        return preset
    base_w, base_h = ASPECT_PRESETS.get(aspect, (1920, 1080))
    target = QUALITY_SHORT_EDGE.get(q, 736)
    short = min(base_w, base_h) or 1
    scale = target / short
    return snap32(base_w * scale), snap32(base_h * scale)


def _normalize_post_pass(raw: Any) -> str:
    v = str(raw or "").strip().lower()
    return v if v in ("upscale", "vfi") else ""


def _lora_fields(body: Any) -> dict[str, Any]:
    raw_name = (getattr(body, "lora_name", None) or "").strip()
    primary_name = raw_name.split("|", 1)[0]
    spec = find_spec(
        lora_id=getattr(body, "lora_id", None) or "",
        file=primary_name,
    )
    if spec and is_still_lora(spec) and not getattr(body, "sheet_job", False):
        return {"lora_id": "", "lora_name": "", "lora_strength": None}
    name = raw_name
    if spec and spec.get("file") and "|" not in name:
        name = spec["file"]
    elif spec and not spec.get("file"):
        name = ""
    strength = getattr(body, "lora_strength", None)
    if strength is None and spec:
        strength = spec.get("strength")
    if not name:
        return {"lora_id": "", "lora_name": "", "lora_strength": None}
    return {
        "lora_id": (spec or {}).get("id") or (getattr(body, "lora_id", None) or ""),
        "lora_name": name,
        "lora_strength": float(strength) if strength is not None else 0.75,
        "lora_strengths": getattr(body, "lora_strengths", {}) or {},
    }


def _sage_mode(src: Any = None) -> str:
    if not h3_acceleration.load_settings().get("sage_enabled", True):
        return "disabled"
    return detect_sage_mode(COMFY_ROOT) or "disabled"


def _with_lora_preset(
    body: Any,
    steps: int,
    sampler: str,
    scheduler: str,
    graph: str = "fl2va",
) -> tuple[int, str, str]:
    """Apply the compatible speed adapter's trained recipe automatically."""
    names = getattr(body, "lora_name", None) or ""
    if not names and getattr(body, "lora_id", None):
        names = (find_spec(lora_id=body.lora_id) or {}).get("file") or ""
    try:
        return h3_enhancements.preset(names, steps, sampler, scheduler, graph)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _graph_for_mode(mode: str) -> str:
    return (
        "ref2va"
        if (mode or "").lower() in ("ref", "face", "v2v", "face_continue", "audio_continue")
        else "fl2va"
    )


def _graph_for_shot(mode: str, body: Any = None) -> str:
    """Motion and other reference shots run on Ref2VA even after Continuum rewrites the mode."""
    graph = _graph_for_mode(mode)
    if graph == "ref2va" or body is None:
        return graph
    if (mode or "").lower() == "continuum" and (
        getattr(body, "ref_videos", None) or getattr(body, "ref_images", None)
        or getattr(body, "continuum_video_follow", False)
    ):
        return "ref2va"
    return graph


MOTION_SWAP_SOURCE_LOCK_ID = "pika-flex-ref2va"


def _lora_names(body: Any) -> list[str]:
    return [name.strip() for name in str(getattr(body, "lora_name", None) or "").split("|") if name.strip()]


def _has_speed_lora(names: list[str]) -> bool:
    for name in names:
        spec = find_spec(file=name) or find_spec(lora_id=name)
        if spec and (spec.get("category") == "speed" or spec.get("preset") and spec.get("steps")):
            return True
    return False


def _with_motion_swap_source_lock(body: Any, mode: str) -> None:
    """Keep Character Swap / Face Swap on the Pika Ref2VA source-lock recipe.

    H3 regenerates the clip from the source video as a reference. The undistilled
    Orta/Kalite sampler can rewrite framing and scene even when the prompt asks
    to preserve them. Draft already uses Pika Flex Ref2VA at 6 steps / lcm, which
    is the recipe that keeps the source shot and only replaces the chosen person.
    Scene Orta stays the 12-step undistilled path; this lock is Motion swap only.
    """
    if (mode or "").strip().lower() != "v2v":
        return
    role = (getattr(body, "v2v_role", None) or "").strip().lower()
    if role not in ("swap", "face_swap"):
        return
    names = _lora_names(body)
    fl2va = find_spec(lora_id="pika-flex-fl2va")
    ref2va = find_spec(lora_id=MOTION_SWAP_SOURCE_LOCK_ID)
    if fl2va and fl2va.get("file") in names and ref2va and ref2va.get("file"):
        names = list(dict.fromkeys(ref2va["file"] if name == fl2va["file"] else name for name in names))
        body.lora_name = "|".join(names)
        strengths = dict(getattr(body, "lora_strengths", None) or {})
        strengths.pop(fl2va["file"], None)
        strengths[ref2va["file"]] = float(ref2va.get("strength") or 1.0)
        body.lora_strengths = strengths
        if (getattr(body, "lora_id", None) or "") in ("", "pika-flex-fl2va"):
            body.lora_id = ref2va.get("id") or MOTION_SWAP_SOURCE_LOCK_ID
            body.lora_strength = strengths[ref2va["file"]]
    if _has_speed_lora(names):
        return
    spec = find_spec(lora_id=MOTION_SWAP_SOURCE_LOCK_ID)
    if not spec or not spec.get("file") or not spec_ready(spec):
        raise HTTPException(
            400,
            "Character Swap and Face Swap need Pika H3 Flex Ref2VA to keep the source video. "
            "Download that adapter and try again.",
        )
    names.append(spec["file"])
    body.lora_name = "|".join(names)
    strengths = dict(getattr(body, "lora_strengths", None) or {})
    strengths[spec["file"]] = float(spec.get("strength") or 1.0)
    body.lora_strengths = strengths
    if not getattr(body, "lora_id", None):
        body.lora_id = spec.get("id") or MOTION_SWAP_SOURCE_LOCK_ID
        body.lora_strength = strengths[spec["file"]]


def _lora_src_for_shot(body: Any, bound: Optional[dict[str, Any]], mode: str):
    """Pick a LoRA that actually applies on this shot's graph."""
    graph = _graph_for_shot(mode, body)

    class LoraSrc:
        lora_id = ""
        lora_name = None
        lora_strength = None
        lora_strengths = {}

    def _ok(spec: Optional[dict[str, Any]]) -> bool:
        if not spec or not spec.get("file"):
            return False
        if is_still_lora(spec) and not getattr(body, "sheet_job", False):
            return False
        graphs = spec.get("graphs") or ["fl2va", "ref2va"]
        if getattr(body, "sheet_job", False) and is_still_lora(spec):
            return True
        return graph in graphs

    src = LoraSrc()
    chosen = {}
    weights = getattr(body, "lora_strengths", {}) or {}

    def _add(spec, strength=None):
        if not _ok(spec) or not spec_ready(spec):
            raise HTTPException(400, {"code": "lora.selectionUnavailable"})
        name = spec["file"]
        if strength is None:
            strength = spec.get("strength")
        if strength is None:
            strength = 0.8
        if name not in chosen:
            chosen[name] = spec
            src.lora_strengths[name] = float(strength)

    requested = list(dict.fromkeys(name.strip() for name in
        str(getattr(body, "lora_name", None) or "").split("|") if name.strip()))
    if not requested and getattr(body, "lora_id", None):
        selected = find_spec(lora_id=body.lora_id)
        if not selected:
            raise HTTPException(400, {"code": "lora.selectionUnavailable"})
        if selected.get("file"):
            requested = [selected["file"]]
    for name in requested:
        spec = find_spec(file=name)
        if not spec or not spec_ready(spec):
            raise HTTPException(400, {"code": "lora.selectionUnavailable"})
        if not _ok(spec) and spec.get("preset"):
            companion = {("lightx2v-fl2v-4step-v12", "ref2va"): "lightx2v-ref2v-4step",
                         ("erosmax-beta1-fl2v-4step", "ref2va"): "lightx2v-ref2v-4step",
                         ("lightx2v-turbo", "ref2va"): "lightx2v-ref2v-4step",
                         ("lightx2v-fl2v-8step", "ref2va"): "ref2v-turbo-8step",
                         ("pika-flex-fl2va", "ref2va"): "pika-flex-ref2va",
                         ("lightx2v-ref2v-4step", "fl2va"): "lightx2v-fl2v-4step-v12",
                         ("ref2v-turbo-8step", "fl2va"): "lightx2v-fl2v-8step",
                         ("pika-flex-ref2va", "fl2va"): "pika-flex-fl2va"}.get((spec.get("id"), graph))
            if companion:
                adapted = find_spec(lora_id=companion)
                if not adapted or not spec_ready(adapted):
                    raise HTTPException(400, "Download the compatible speed adapter: " + companion)
                spec = adapted
                name = spec["file"]
                weights = {**weights, name: spec.get("strength", 1.0)}
        if not _ok(spec):
            # For example, an FL2VA-only turbo cannot run on a Ref2VA shot.
            slog.info("lora skipped", lora=name, graph=graph)
            continue
        _add(spec, weights.get(spec["file"], getattr(body, "lora_strength", None)))
    try:
        h3_enhancements.selected_presets("|".join(chosen), graph)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if len(chosen) > 5:
        raise HTTPException(400, {"code": "lora.stackLimit"})
    if requested and not chosen:
        raise HTTPException(400, {"code": "lora.noCompatibleSelection"})
    if chosen:
        if any(spec.get("required_inputs") for spec in chosen.values()):
            images = list(getattr(body, "ref_images", None) or []) + list((bound or {}).get("ref_images") or [])
            if not getattr(body, "ref_videos", None) or not images:
                raise HTTPException(400, {"code": "lora.swapInputs"})
        primary = next(iter(chosen.values()))
        src.lora_id = primary.get("id") or ""
        src.lora_name = "|".join(chosen)
        src.lora_strength = src.lora_strengths[primary["file"]]
    return src, graph


_SPEAKER_TAG_RE = re.compile(r"\((S\d)\)")


def _scene_audio_reference_lead(text: str) -> str:
    """H3 binds a reference voice to a speaker tag; without a tag keep the generic lead."""
    tag = _SPEAKER_TAG_RE.search(text or "")
    if not tag:
        return "<Audio 1> is the reference for the requested voice, delivery and sound. "
    s = tag.group(1)
    return (f"<Audio 1> is the voice-timbre reference for the speaker ({s}). "
            f"({s}) keeps the same timbre, pitch, accent and delivery as <Audio 1>, "
            f"but speaks only the dialogue written in this prompt, never the words heard in <Audio 1>. ")


def _with_auto_continuation_loras(
    job: dict, name: Optional[str], strength: float | dict[str, float]
) -> tuple[Optional[str], float | dict[str, float]]:
    """Add installed continuity LoRAs (Anti-Burn) to native latent Continue sections only.

    Anti-Burn was trained and measured on masked latent-context continuations; a first
    clip has nothing to burn from, so New clips and last-frame continues are left alone.
    """
    job.pop("auto_continuation_loras", None)
    if not job.get("continuation_source_key"):
        return name, strength
    names = [n for n in (name or "").split("|") if n]
    weights = dict(strength) if isinstance(strength, dict) else {n: float(strength) for n in names}
    added = []
    for spec in public_list():
        auto = spec.get("auto_continuation_strength")
        file = spec.get("file") or ""
        if not auto or not file or not spec.get("ready") or file in names or len(names) >= 5:
            continue
        names.append(file)
        weights[file] = float(auto)
        added.append(file)
    if not added:
        return name, strength
    job["auto_continuation_loras"] = added
    return "|".join(names), weights


LOW_STEP_THRESHOLD = 12


def _has_speed_adapter(lora_name: Optional[str]) -> bool:
    for file in (lora_name or "").split("|"):
        spec = find_spec(file=file) if file else None
        if spec and (spec.get("category") == "speed" or "turbo" in str(spec.get("id") or "")
                     or (spec.get("steps") or 20) < 20):
            return True
    return False


def _low_step_warning(job: dict, effective_lora_name: Optional[str]) -> bool:
    """Undistilled H3 checkpoints need ~20 steps; few steps only work with a speed adapter."""
    try:
        steps = int(job.get("steps") or 0)
    except (TypeError, ValueError):
        return False
    return 0 < steps < LOW_STEP_THRESHOLD and not _has_speed_adapter(effective_lora_name)


def _lora_for_graph(job: dict) -> tuple[Optional[str], float | dict[str, float]]:
    name = (job.get("lora_name") or "").strip()
    if not name:
        return None, 1.0
    mode = (job.get("mode") or "t2v").lower()
    graph = "ref2va" if mode in ("ref", "face", "v2v", "face_continue", "audio_continue") else "fl2va"
    if job.get("scene_audio_file") and job.get("scene_audio_mode") in ("reference", "performance"):
        graph = "ref2va"
    if mode == "continuum" and (job.get("ref_images") or job.get("ref_videos") or job.get("continuum_ref_video")):
        graph = "ref2va"
    usable = []
    for item in name.split("|")[:5]:
        spec = find_spec(file=item)
        graphs = (spec or {}).get("graphs") or ["fl2va", "ref2va"]
        if job.get("sheet_job") and spec and is_still_lora(spec):
            usable.append(item)
        elif graph in graphs:
            usable.append(item)
        else:
            slog.info("lora skipped", lora=item, mode=mode, graph=graph)
    if not usable:
        return None, 1.0
    st = job.get("lora_strength")
    if st is None:
        st = (spec or {}).get("strength") or 0.8
    weights = job.get("lora_strengths") or {}
    if weights:
        return "|".join(usable), {item: float(weights.get(item, st)) for item in usable}
    return "|".join(usable), float(st)


def _voice_refs_from_hits(hits: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for h in hits or []:
        if h.get("kind") != "character":
            continue
        va = str(h.get("voice_audio") or "").strip()
        if not va or va in seen:
            continue
        seen.add(va)
        out.append(va)
        if len(out) >= 3:
            break
    return out


app = FastAPI(title="H3 Studio")
comfy = ComfyClient(COMFY_URL)
ollama = OllamaClient(OLLAMA_URL)
llm = LlmRouter(LLM_SETTINGS_FILE, ollama=ollama)
notifier = NotifyService(NOTIFY_SETTINGS_FILE)


# job queue state
_jobs: list[dict] = []
from lib.review_api import create_router as create_review_router
app.include_router(create_review_router(llm, lambda: _jobs))
from lib.build_planner_api import create_router as create_build_planner_router
app.include_router(create_build_planner_router(llm, jobs=lambda: _jobs))
from lib.music_workspace import SONG_LIMIT_BYTES, create_router as create_music_workspace_router
app.include_router(create_music_workspace_router(DATA))
from lib.music_edit import create_router as create_music_edit_router
app.include_router(create_music_edit_router(DATA, lambda: _jobs))
from lib.game_api import create_router as create_game_router
app.include_router(create_game_router(
    jobs=lambda: _jobs,
    lock=lambda: _lock,
    save_jobs=lambda: _save_jobs(),
    generate=lambda body: generate(body),
    body_cls=lambda **fields: GenerateBody(**fields),
    ensure_video=lambda job: _ensure_job_video(job),
    refs_dirs=lambda: [REFS, COMFY_INPUT],
    out_root=lambda: DATA / "game",
))
_gallery: list[dict] = []
_sessions: dict[str, dict] = {}
_queue_task: Optional[asyncio.Task] = None
_queue_supervisor: Optional[asyncio.Task] = None
_telegram_poll_task: Optional[asyncio.Task] = None
_scratch_cleanup_task: Optional[asyncio.Task] = None
_lora_dl_lock = asyncio.Lock()
_lora_dl_status: dict[str, Any] = {"id": "", "busy": False, "error": None}
_running = False
_lock = asyncio.Lock()
_director_model: Optional[str] = None
_last_llm_free_at = 0.0
_last_comfy_free_at = 0.0
_last_progress_save_at = 0.0


def _ensure_dirs():
    for p in (DATA, CLIPS, FRAMES, GALLERY, REFS, MUSIC, CINEMA_FINALS, STATIC, LOGS):
        p.mkdir(parents=True, exist_ok=True)


def _save_jobs():
    """Atomic write — avoid corrupt jobs.json if process dies mid-save."""
    JOBS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = JOBS_FILE.with_suffix(".tmp")
    data = json.dumps(_jobs, indent=2, ensure_ascii=False)
    tmp.write_text(data, encoding="utf-8")
    tmp.replace(JOBS_FILE)


def _save_jobs_if_known(job: dict) -> None:
    """Persist last-frame fields on a queue job; gallery-only copies stay in gallery."""
    jid = str((job or {}).get("id") or "")
    if not jid:
        return
    known = next((j for j in _jobs if j.get("id") == jid), None)
    if known is not None:
        if known is not job:
            for key in (
                "local_path",
                "last_frame_path",
                "last_frame_url",
                "last_frame_name",
                "last_frame_upload_error",
            ):
                if job.get(key) is not None:
                    known[key] = job[key]
        _save_jobs()
        return
    gal = next((g for g in _gallery if g.get("id") == jid), None)
    if gal is None:
        return
    for key in ("local_path", "last_frame_path", "last_frame_url", "last_frame_name"):
        if job.get(key) is not None:
            gal[key] = job[key]
    _save_gallery()


def _save_gallery():
    """Atomic write for permanent gallery index (survives wipe/clear jobs)."""
    GALLERY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = GALLERY_FILE.with_suffix(".tmp")
    data = json.dumps(_gallery, indent=2, ensure_ascii=False)
    tmp.write_text(data, encoding="utf-8")
    tmp.replace(GALLERY_FILE)


def _load_ref_meta() -> dict[str, dict]:
    try:
        raw = json.loads(REFS_META_FILE.read_text(encoding="utf-8")) if REFS_META_FILE.exists() else {}
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_ref_meta(meta: dict[str, dict]) -> None:
    REFS_META_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = REFS_META_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REFS_META_FILE)


def _set_ref_prompt(filename: str, prompt: str, source: str = "") -> None:
    name = Path(filename).name
    if not name or not prompt.strip():
        return
    meta = _load_ref_meta()
    meta[name] = {"prompt": prompt.strip(), "source": source, "saved_at": time.time()}
    _save_ref_meta(meta)


def _load_gallery():
    global _gallery
    if GALLERY_FILE.exists():
        try:
            raw = json.loads(GALLERY_FILE.read_text(encoding="utf-8"))
            _gallery = raw if isinstance(raw, list) else []
        except Exception:
            _gallery = []
    else:
        _gallery = []

    GALLERY.mkdir(parents=True, exist_ok=True)
    by_id: dict[str, dict] = {}
    for g in _gallery:
        gid = g.get("id")
        if gid:
            by_id[gid] = g

    dirty = False
    # Drop entries whose files are gone; refresh paths/urls
    cleaned: dict[str, dict] = {}
    for gid, g in by_id.items():
        path = Path(g.get("local_path") or "") if g.get("local_path") else GALLERY / f"{gid}.mp4"
        if not path.exists():
            path = GALLERY / f"{gid}.mp4"
        if not path.exists():
            dirty = True
            continue
        if g.get("local_path") != str(path) or g.get("url") != f"/api/gallery/{gid}/video":
            dirty = True
        g["local_path"] = str(path)
        g["url"] = f"/api/gallery/{gid}/video"
        cleaned[gid] = g

    _gallery = list(cleaned.values())
    if dirty or len(_gallery) != len(by_id):
        _save_gallery()


def _unlink_retry(path: Path, attempts: int = 8) -> bool:
    """Delete a file; retry because Windows often locks the gallery <video> source."""
    if not path or str(path) in ("", ".", "None"):
        return True
    try:
        if not path.exists() or not path.is_file():
            return True
    except OSError:
        return True
    last: Exception | None = None
    for i in range(attempts):
        try:
            path.unlink()
            return True
        except Exception as e:
            last = e
            time.sleep(0.12 * (i + 1))
    slog.warn("silinemedi", path=str(path), err=last)
    return False


def _keep_media_ids() -> set[str]:
    keep = {str(g.get("id") or "") for g in _gallery if g.get("id")}
    for j in _jobs:
        jid = str(j.get("id") or "")
        # A timed-out Studio watcher can still have a completed (or live)
        # Comfy output. Preserve every job-linked output until the user
        # explicitly deletes that job; cleanup must never erase recovery data.
        if jid:
            keep.add(jid)
    keep.discard("")
    return keep


def _purge_id_files(item_id: str, extra: Optional[list[Path]] = None) -> None:
    """Remove gallery clip plus Comfy/studio copies for one job id."""
    jid = (item_id or "").strip()
    if not jid:
        return
    paths: list[Path] = [
        GALLERY / f"{jid}.mp4",
        CLIPS / f"{jid}.mp4",
        FRAMES / f"{jid}_last.png",
        FRAMES / f"{jid}_first.png",
        COMFY_INPUT / f"h3_studio_{jid}_last.png",
        COMFY_INPUT / f"h3_studio_{jid}_first.png",
    ]
    if extra:
        paths.extend([p for p in extra if p])
    prefix = jid[:8]
    for folder in (
        COMFY_OUTPUT / "video" / "H3_Studio",
        COMFY_OUTPUT / "video" / "H3_Studio_Ref",
    ):
        if not folder.is_dir():
            continue
        try:
            for p in folder.glob(f"{prefix}*"):
                if p.is_file():
                    paths.append(p)
        except OSError:
            pass
    seen: set[str] = set()
    for p in paths:
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        _unlink_retry(p)


def _sweep_orphaned_media() -> dict[str, int]:
    """Drop Comfy/studio leftovers whose gallery item was already deleted."""
    # An isolated data directory does not own the shared Comfy input/output folders.
    if os.environ.get("H3_STUDIO_DATA") or os.environ.get("H3_STUDIO_TEST") == "1":
        return {"comfy_out": 0, "comfy_in": 0, "gallery_orphan": 0, "mux_tmp": 0}
    keep = _keep_media_ids()
    keep_prefix = {k[:8] for k in keep if len(k) >= 8}
    removed = {"comfy_out": 0, "comfy_in": 0, "gallery_orphan": 0, "mux_tmp": 0}
    for folder_name in ("H3_Studio", "H3_Studio_Ref"):
        folder = COMFY_OUTPUT / "video" / folder_name
        if not folder.is_dir():
            continue
        for p in list(folder.iterdir()):
            if not p.is_file():
                continue
            pref = p.name.split("_", 1)[0]
            if pref not in keep_prefix and _unlink_retry(p):
                removed["comfy_out"] += 1
    if COMFY_INPUT.is_dir():
        for p in list(COMFY_INPUT.iterdir()):
            if not p.is_file():
                continue
            m = re.match(r"h3_studio_([0-9a-f-]{36})_", p.name, re.I)
            if m and m.group(1) not in keep and _unlink_retry(p):
                removed["comfy_in"] += 1
    if GALLERY.is_dir():
        for p in list(GALLERY.glob("*.mp4")):
            if p.stem not in keep and _unlink_retry(p):
                removed["gallery_orphan"] += 1
    for parent in (MUSIC, CINEMA_FINALS):
        if not parent.is_dir():
            continue
        for p in list(parent.iterdir()):
            if p.is_dir() and (
                p.name.startswith("_mux_") or p.name.startswith("_cinema_mux_")
            ):
                try:
                    shutil.rmtree(p, ignore_errors=True)
                    removed["mux_tmp"] += 1
                except Exception as e:
                    slog.warn("mux tmp silinemedi", path=str(p), err=e)
    slog.info("orphan media sweep", **removed)
    return removed


def _find_comfy_video_for_job(job_id: str) -> Optional[Path]:
    """Find a retained H3 output even after ComfyUI history was cleared."""
    prefix = str(job_id or "")[:8]
    if not prefix:
        return None
    matches: list[Path] = []
    for folder_name in ("H3_Studio", "H3_Studio_Ref"):
        folder = COMFY_OUTPUT / "video" / folder_name
        if folder.is_dir():
            matches.extend(p for p in folder.glob(f"{prefix}*.mp4") if p.is_file())
    if not matches:
        return None
    return max(matches, key=lambda p: p.stat().st_mtime)


async def _recover_saved_comfy_video(job: dict, source: Path) -> None:
    """Adopt an existing Comfy output into the job and permanent gallery."""
    dest = CLIPS / f"{job['id']}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != dest.resolve():
        shutil.copy2(source, dest)
    subfolder = "video/H3_Studio_Ref" if "H3_Studio_Ref" in source.parts else "video/H3_Studio"
    job["output"] = {
        "filename": source.name,
        "subfolder": subfolder,
        "type": "output",
        "url": f"/api/clips/{job['id']}/video",
    }
    job["local_path"] = str(dest)
    job["download_name"] = video_download_name(job, item_id=job["id"])
    job["status"] = "done"
    job["progress"] = 100
    job["progress_label"] = "done (Comfy output recovered)"
    job["error"] = None
    job["done_at"] = job.get("done_at") or time.time()
    job.pop("_reattach", None)
    try:
        await _prepare_last_frame(job, upload=True)
    except Exception as e:
        job["last_frame_error"] = str(e)[-300:]
        slog.warn_job(job, "recovered video last frame failed", err=e)
    _archive_job_to_gallery(job)
    slog.info_job(job, "saved Comfy output recovered", file=source.name)


async def _reattach_completed_legacy_cancel(job: dict) -> bool:
    """Repair an old status only from confirmed successful engine history.

    A file alone may be partial. Explicit new cancellations carry provenance
    and must never be silently resumed or reclassified.
    """
    if job.get('status') != 'cancelled' or job.get('cancel_requested_at') or not job.get('prompt_id'):
        return False
    pid = str(job['prompt_id'])
    try:
        entry = (await comfy.history(pid)).get(pid) or {}
        status = entry.get('status') or {}
        if (status.get('completed') is not True or status.get('status_str') != 'success'
                or not comfy.extract_video_meta(entry.get('outputs') or {})):
            return False
    except Exception as exc:
        slog.warn_job(job, 'legacy cancelled output verification failed', err=exc)
        return False
    job.update(status='queued', error=None, _reattach=True,
               progress_label='Comfy output verified — adding to gallery',
               recovered_from_status='cancelled')
    return True


def _mark_user_cancelled(job: dict, source: str) -> None:
    job.update(cancel_stage=job.get('status'), cancel_progress=job.get('progress'))
    job.update(status='cancelled', error='cancelled', progress_label='cancelled',
               cancel_requested_at=time.time(), cancel_source=source,
               render_pause_requested=False, render_paused=False, render_control_ready=False)

def _archive_job_to_gallery(job: dict) -> None:
    """Copy finished clip into permanent gallery. Survives wipe / clear jobs."""
    global _gallery
    jid = job.get("id")
    if not jid or job.get("status") != "done":
        return
    src = Path(job["local_path"]) if job.get("local_path") else CLIPS / f"{jid}.mp4"
    if not src.exists():
        alt = CLIPS / f"{jid}.mp4"
        if alt.exists():
            src = alt
        else:
            return
    GALLERY.mkdir(parents=True, exist_ok=True)
    dest = GALLERY / f"{jid}.mp4"
    try:
        if not dest.exists() or dest.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dest)
    except Exception as e:
        slog.warn("gallery archive copy failed", job=jid[:8], err=e)
        return
    done_at = float(job.get("done_at") or time.time())
    started = job.get("started_at") or job.get("created_at")
    render_sec = None
    try:
        if started is not None:
            render_sec = max(0, int(round(done_at - float(started))))
    except (TypeError, ValueError):
        render_sec = None
    entry = {
        "id": jid,
        "prompt": job.get("prompt") or "",
        "duration": job.get("duration"),
        "width": job.get("width"),
        "height": job.get("height"),
        "mode": job.get("mode") or "t2v",
        "reproduction_snapshot": job.get('reproduction_snapshot') or shot_reproduce.snapshot(job),
        "motion_reproduction_parts": job.get("motion_reproduction_parts"),
        "reproduce_of": job.get("reproduce_of"),
        "silent_audio": bool(job.get('silent_audio')),
        "scene_audio_file": job.get('scene_audio_file'),
        "scene_audio_mode": job.get('scene_audio_mode'),
        "music_video": job.get('music_video'),
        "continuum_driving_audio": job.get('continuum_driving_audio'),
        "seed": job.get("seed"),
        "aspect": job.get("aspect"),
        "quality": job.get("quality"),
        **{key:job.get(key) for key in ("h3_models", "steps", "sampler", "scheduler", "lora_name", "lora_strength", "lora_strengths", "effective_lora_name", "effective_lora_strength", "effective_spectrum", "character_manifest")},
        **{k:job.get(k) for k in ("continuum_run","continuum_prompts","continuum_chunk_seconds","first_frame_name","ref_images","continuum_base_graph","continuum_model_link","continuum_sigma_link","continuum_context","continuum_continuity","continuum_ref_assignments","continuum_reference_size","continuum_resume","continuity_method","native_context_chunks","continuum_ref_video","reference_selection","selection_reasons","reference_budget")},
        **{k:job.get(k) for k in ('continuation_state_key','continuation_state_frames',
                                  'continuation_source_key','continuation_context_frames')},
        "batch_index": job.get("batch_index"),
        "batch_total": job.get("batch_total"),
        "shot_id": job.get("shot_id"),
        "scene_title": job.get("scene_title"),
        "shot_index": job.get("shot_index"),
        "music_id": job.get("music_id"),
        "cinema_batch": job.get("cinema_batch"),
        "score_id": job.get("score_id"),
        "purpose": job.get("purpose"),
        "created_at": job.get("created_at"),
        "started_at": job.get("started_at"),
        "done_at": done_at,
        **{key:job.get(key) for key in ('prompt_id','cancel_requested_at','cancel_source','recovered_from_status','continuum_grouping',
                                      'continue_from','director_root_id','director_parent_id','director_chain_role','film_id','continuum_scene_ids',
                                      'labels_source_id','overlay_labels')},
        "render_sec": render_sec,
        "url": f"/api/gallery/{jid}/video",
        "local_path": str(dest),
        "download_name": video_download_name(job, item_id=jid),
    }
    _gallery = [g for g in _gallery if g.get("id") != jid]
    _gallery.append(entry)
    _save_gallery()
    slog.info("gallery archived", job=jid[:8], path=str(dest))


def _save_jobs_throttled(min_interval: float = 1.0) -> None:
    global _last_progress_save_at
    now = time.time()
    if now - _last_progress_save_at < min_interval:
        return
    _last_progress_save_at = now
    _save_jobs()


def _ensure_queue_loop() -> None:
    """Restart queue worker if it died (CancelledError leak, crash, etc.)."""
    global _queue_task
    if _TEST_ISOLATION:
        return
    if _queue_task is not None and not _queue_task.done():
        return
    reason = "ilk start"
    if _queue_task is not None and _queue_task.done():
        exc = _queue_task.exception() if not _queue_task.cancelled() else "cancelled"
        reason = f"dead worker ({exc})"
    slog.info("starting queue loop", reason=reason)
    _queue_task = asyncio.create_task(_queue_loop(), name="h3-queue-loop")


async def _queue_supervisor_loop() -> None:
    """Keep the queue worker alive for the whole Studio lifetime."""
    while True:
        try:
            _ensure_queue_loop()
        except Exception as e:
            slog.exception("queue supervisor error", e)
        await asyncio.sleep(3)


def _wipe_production_files() -> dict[str, int]:
    """Delete working clips/frames and empty the job list.

    Permanent gallery (data/gallery) is NEVER wiped here — Galeri is the
    long-term archive of every finished video.
    """
    global _jobs
    # Ensure finished clips are in gallery before wiping working copies
    for j in _jobs:
        if j.get("status") == "done":
            try:
                _archive_job_to_gallery(j)
            except Exception as e:
                slog.warn("wipe archive before purge", job=str(j.get("id", ""))[:8], err=e)
    removed = {"clips": 0, "frames": 0, "jobs": len(_jobs)}
    for folder, key in ((CLIPS, "clips"), (FRAMES, "frames")):
        folder.mkdir(parents=True, exist_ok=True)
        for p in folder.iterdir():
            try:
                if p.is_file():
                    p.unlink()
                    removed[key] += 1
            except Exception as e:
                slog.warn("wipe silinemedi", path=str(p), err=e)
    _jobs = []
    _save_jobs()
    slog.warn("production reset (gallery kept)", **removed)
    return removed


def _load_jobs():
    global _jobs
    if JOBS_FILE.exists():
        try:
            _jobs = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
        except Exception:
            _jobs = []


def _save_sessions():
    SESSIONS_FILE.write_text(json.dumps(_sessions, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_sessions():
    global _sessions
    if SESSIONS_FILE.exists():
        try:
            _sessions = json.loads(SESSIONS_FILE.read_text(encoding="utf-8"))
        except Exception:
            _sessions = {}


def _session_removed_names(sess: Optional[dict]) -> set[str]:
    if not isinstance(sess, dict):
        return set()
    out: set[str] = set()
    for key in ("removed_characters", "removed_locations"):
        for raw in sess.get(key) or []:
            n = str(raw or "").strip().lower()
            if n:
                out.add(n)
    return out


def _scrub_brief_removed(brief: Optional[dict], sess: Optional[dict]) -> Optional[dict]:
    """Drop characters/locations the user removed so LLM cannot resurrect them via merge."""
    if not isinstance(brief, dict):
        return brief
    removed = _session_removed_names(sess)
    if not removed:
        return brief
    out = dict(brief)

    def _keep(item: Any) -> bool:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("role") or "").strip().lower()
        else:
            name = str(item or "").strip().lower()
        return bool(name) and name not in removed

    if isinstance(out.get("characters"), list):
        out["characters"] = [c for c in out["characters"] if _keep(c)]
    if isinstance(out.get("locations"), list):
        out["locations"] = [c for c in out["locations"] if _keep(c)]
    return out


def _remember_removed_asset(kind: str, name: str, asset_id: str = "") -> None:
    """Mark name as removed on all director sessions and strip it from briefs."""
    label = str(name or "").strip()
    if not label and not asset_id:
        return
    key = "removed_characters" if kind == "character" else "removed_locations"
    low = label.lower()
    changed = False
    for sess in _sessions.values():
        if not isinstance(sess, dict):
            continue
        bucket = list(sess.get(key) or [])
        if low and low not in {str(x).strip().lower() for x in bucket}:
            bucket.append(label)
            sess[key] = bucket
            changed = True
        if isinstance(sess.get("brief"), dict):
            before = json.dumps(sess["brief"], sort_keys=True, ensure_ascii=False)
            sess["brief"] = _scrub_brief_removed(sess["brief"], sess)
            after = json.dumps(sess["brief"] or {}, sort_keys=True, ensure_ascii=False)
            if before != after:
                changed = True
    if changed:
        _save_sessions()


class MusicVideoJobInfo(BaseModel):
    song_name: str = Field("", max_length=255)
    start_sec: float = Field(0, ge=0)
    duration_sec: float = Field(5, gt=0, le=240)
    audio_file: str = Field(..., max_length=255, pattern=r"^[A-Za-z0-9_.-]+$")
    audio_offset: float = Field(0, ge=0)


class GenerateBody(BaseModel):
    music_video: Optional[MusicVideoJobInfo] = None
    _motion_original_audio: Optional[str] = PrivateAttr(default=None)
    _motion_driving_audio: Optional[str] = PrivateAttr(default=None)
    continuation_method: str = "standard"
    continuum_chunks: int = Field(1, ge=1, le=16)
    continuum_predecode_unload: bool = False
    continuum_segment_prompts: list[str] | None = None
    continuum_context: str = Field("", max_length=8000)
    continuum_continuity: str = "balanced"
    # Spectrum runs cannot save sections, so extendable runs skip Spectrum.
    continuum_extendable: bool = True
    # Motion Transfer through Continuum: the single reference video guides each chunk in turn.
    continuum_video_follow: bool = False
    scene_audio_file: Optional[str] = None
    scene_audio_mode: str = "reference"
    asset_auto_match: bool = False
    asset_bindings: Optional[list[dict[str, Any]]] = None
    asset_film_id: Optional[str] = None
    ref_role: Optional[str] = None
    prompt: str = Field(..., min_length=1)
    duration: int = Field(5, description="2 | 3 | 4 | 5 | 6 | 8 | 10 | 15; 2/3s renders at 4s then trims")
    aspect: str = "16:9"
    quality: str = Field("736", description="352 | 480 | 608 | 736 | 768 | 1088 (aliases: 720->736, 1080->1088)")
    seed: int = -1
    steps: int = 20
    sampler: str = "res_multistep"
    scheduler: str = "simple"
    continue_from_job_id: Optional[str] = None
    first_frame_name: Optional[str] = None
    last_frame_name: Optional[str] = None
    # "t2v" | "continue" | "ref" | "face" | "v2v"
    mode: Optional[str] = None
    # Ref2VA: Comfy upload names (after /api/refs/upload)
    ref_images: Optional[list[str]] = None
    # Ref2VA video names (after /api/refs/upload-video)
    ref_videos: Optional[list[str]] = None
    include_video_audio: bool = True
    # v2v only: "motion" (default), "swap" (replace one named subject) or "face_swap" (replace the main face)
    v2v_role: Optional[str] = None
    # FaceSwap only: place phrase from a scanned source face, such as "person on the left".
    face_lock: Optional[str] = Field(None, max_length=80)
    # Optional multi-target map: [{target_id, target_label, ref_name}]. 0/1 keeps the single-target path.
    swap_bindings: Optional[list[dict[str, Any]]] = None
    # Motion only: uploaded still used as the replacement background. Appended after character refs.
    background_image: Optional[str] = None
    audio_continuity: bool = False
    # match = scale to gen area; max = best identity (face default)
    ref_image_size: Optional[str] = None
    # music video: strip generated audio after download
    silent_audio: bool = False
    purpose: Optional[str] = None
    prompt_rewriter_enabled: bool = False
    lane: Optional[str] = None
    # "green" | "blue": chroma key screen instead of a set
    backdrop: Optional[str] = None
    lora_id: Optional[str] = None
    lora_name: Optional[str] = None
    lora_strength: Optional[float] = None
    lora_strengths: dict[str, float] = Field(default_factory=dict)
    sage_attention: Optional[str] = "auto"
    post_pass: Optional[str] = None
    fast_preview: bool = False
    sheet_job: bool = False
    sheet_spectrum_full: bool = False

    @field_validator("seed", "steps", mode="before")
    @classmethod
    def _coerce_int(cls, v):
        if v is None or v == "" or (isinstance(v, float) and v != v):  # NaN
            return -1
        try:
            return int(v)
        except Exception:
            return -1

    @field_validator("ref_images", "ref_videos", mode="before")
    @classmethod
    def _coerce_refs(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, str):
            return [v]
        if isinstance(v, list):
            return [str(x) for x in v if x]
        return None


class ImageStudioReferenceBody(BaseModel):
    """One H3-Image reference still; steps and negative are accepted but unused (6-step distilled model)."""

    prompt: str = Field(..., min_length=1, max_length=6000)
    aspect: str = "16:9"
    steps: int = Field(30, ge=1, le=80)
    source_image: Optional[str] = None
    negative: str = ""


class MotionTransferLongBody(GenerateBody):
    """Full-length Motion Transfer rendered in short GPU-safe parts."""

    segment_seconds: float = Field(motion_long.SEGMENT_SECONDS, ge=2.0, le=15.0)
    # Timed actions [{start, end?, text}] in reference-video seconds; each part gets its own.
    beats: list[dict[str, Any]] = Field(default_factory=list, max_length=64)
    # "parts": separate jobs joined by ffmpeg; "continuum": one native run that carries motion context across chunks.
    join_method: str = "parts"


class SketchVideoBody(GenerateBody):
    """A hand drawing: H3-Image paints a finished first frame; after approval H3 animates it (I2V)."""

    sketch_name: str = Field(..., min_length=1)
    # What the drawing shows, without the client's style lock (H3-Image gets its own style line).
    sketch_text: str = Field("", max_length=2000)
    sketch_style: Optional[str] = None
    sketch_fidelity: str = "balanced"
    # Accepted from older clients and ignored: the drawing is always H3-Image's Picture 1.
    sketch_method: str = "edit"


class BatchBody(BaseModel):
    asset_auto_match: bool = False
    first_frame_names: Optional[list[Optional[str]]] = None
    asset_bindings: Optional[list[dict[str, Any]]] = None
    shot_bindings: Optional[list[Optional[list[dict[str, Any]]]]] = None
    asset_film_id: Optional[str] = None
    prompts: list[str]
    duration: int = 5
    aspect: str = "16:9"
    quality: str = "736"
    steps: int = 20
    link_continue: bool = True
    # True: first prompt continues from last queued/running/done (append chain)
    append_to_chain: bool = True
    # Explicit parent for a single Director scene; never substitute the global tip.
    continue_from_job_id: Optional[str] = None
    parent_job_ids: Optional[list[Optional[str]]] = None
    seed: int = -1
    music_id: Optional[str] = None
    silent_audio: bool = False
    purpose: Optional[str] = None
    # Face lock across chain (Ref2VA portraits reused on continue)
    ref_images: Optional[list[str]] = None
    ref_image_size: Optional[str] = None
    ref_role: Optional[str] = None  # "face"
    face_lock: bool = True
    sampler: str = "res_multistep"
    scheduler: str = "simple"
    lora_id: Optional[str] = None
    lora_name: Optional[str] = None
    lora_strength: Optional[float] = None
    lora_strengths: dict[str, float] = Field(default_factory=dict)
    sage_attention: Optional[str] = "auto"
    # Parallel to prompts: "t2v" | "continue". When set, first/continue is per shot.
    modes: Optional[list[str]] = None
    # Cinema film score is mixed later — do NOT set music_id (that silences dialogue).
    cinema_batch: Optional[str] = None
    score_id: Optional[str] = None
    lane: Optional[str] = None
    prompt_rewriter_enabled: bool = False
    post_pass: Optional[str] = None
    # Continue shots resume from the parent's saved latent AV tail instead of its last frame.
    native_continue: bool = False
    backdrop: Optional[str] = None


class CinemaProduceBody(BaseModel):
    shots: Optional[list[Any]] = None
    script: Optional[str] = None
    shot_modes: Optional[list[str]] = None
    setup: Optional[dict[str, Any]] = None
    duration: int = 5
    aspect: str = "16:9"
    quality: str = "736"
    steps: int = 20
    seed: int = -1
    silent_audio: bool = False
    purpose: Optional[str] = None
    sampler: str = "res_multistep"
    scheduler: str = "simple"
    lora_id: Optional[str] = None
    lora_name: Optional[str] = None
    lora_strength: Optional[float] = None
    lora_strengths: dict[str, float] = Field(default_factory=dict)
    sage_attention: Optional[str] = "auto"
    link_continue: bool = True
    append_to_chain: bool = False
    audio: Optional[dict[str, Any]] = None
    seamless: bool = False
    seamless_backend: str = 'continuum'
    continuum_max_chunks: int = Field(default=16, ge=1, le=16)
    continuum_grouping: Literal['cuts', 'chapter'] = 'cuts'
    continuum_reference_size: Literal['Match Output', 'Max Identity'] = 'Match Output'
    # First queue missing character/creature/vehicle/location sheets; scenes start after they finish
    prepare_sheets: bool = True
    # If true, queue sheets even when the card already has a still
    force_sheets: bool = False
    # Card stills: "image_studio" = H3-Image, "minimax" = last frame of a short H3 video.
    image_provider: str = "image_studio"
    post_pass: Optional[str] = None
    take_count: Optional[int] = None
    take_mode: Optional[str] = None
    take_vary_seed: Optional[bool] = None

    @field_validator("seed", "steps", mode="before")
    @classmethod
    def _coerce_int(cls, v):
        if v is None or v == "" or (isinstance(v, float) and v != v):
            return -1
        try:
            return int(v)
        except Exception:
            return -1


class CinemaSingleProduceBody(BaseModel):
    shot_id: str
    duration: int = 5
    aspect: str = "16:9"
    quality: str = "736"
    steps: int = 20
    seed: int = -1
    silent_audio: bool = False
    purpose: Optional[str] = None
    sampler: str = "res_multistep"
    scheduler: str = "simple"
    lora_id: Optional[str] = None
    lora_name: Optional[str] = None
    lora_strength: Optional[float] = None
    lora_strengths: dict[str, float] = Field(default_factory=dict)
    sage_attention: Optional[str] = "auto"
    post_pass: Optional[str] = None
    # Card stills: "image_studio" = H3-Image, "minimax" = last frame of a short H3 video.
    image_provider: str = "image_studio"
    take_count: Optional[int] = None
    take_mode: Optional[str] = None
    take_vary_seed: Optional[bool] = None


class StoryboardBody(BaseModel):
    """N keyframe images → N-1 FL2VA clips (img_i first, img_{i+1} last)."""
    image_names: list[str] = Field(..., min_length=2)
    prompts: Optional[list[str]] = None
    shared_prompt: str = ""
    duration: int = 5
    aspect: str = "16:9"
    quality: str = "736"
    steps: int = 20
    seed: int = -1
    silent_audio: bool = False
    purpose: Optional[str] = None
    sampler: str = "res_multistep"
    scheduler: str = "simple"
    lora_id: Optional[str] = None
    lora_name: Optional[str] = None
    lora_strength: Optional[float] = None
    lora_strengths: dict[str, float] = Field(default_factory=dict)

    @field_validator("seed", "steps", mode="before")
    @classmethod
    def _coerce_int(cls, v):
        if v is None or v == "" or (isinstance(v, float) and v != v):
            return -1
        try:
            return int(v)
        except Exception:
            return -1

    @field_validator("image_names", "prompts", mode="before")
    @classmethod
    def _coerce_list(cls, v):
        if v is None or v == "":
            return None if v == "" else v
        if isinstance(v, str):
            return [v]
        if isinstance(v, list):
            return [str(x) for x in v if x]
        return None


class DirectorChatBody(BaseModel):
    expected_film_id: Optional[str] = None
    lora_names: list[str] = Field(default_factory=list, max_length=5)
    session_id: Optional[str] = None
    message: str = ""
    model: Optional[str] = None
    purpose: Optional[str] = None
    visual_style: Optional[str] = None
    silent_audio: Optional[bool] = None
    clip_duration: Optional[int] = None
    cinema_studio: Optional[bool] = None
    ui_lang: Optional[str] = None
    plan_mode: Optional[bool] = None
    prompt_rewriter_enabled: bool = False


class DirectorCommitBody(BaseModel):
    session_id: str
    queue: bool = False
    link_continue: Optional[bool] = None
    append_to_chain: bool = True
    quality: str = "736"
    aspect: Optional[str] = None
    silent_audio: Optional[bool] = None
    purpose: Optional[str] = None
    clip_duration: Optional[int] = None
    steps: Optional[int] = None
    sampler: Optional[str] = None
    scheduler: Optional[str] = None
    lora_id: Optional[str] = None
    lora_name: Optional[str] = None
    lora_strength: Optional[float] = None
    lora_strengths: dict[str, float] = Field(default_factory=dict)
    post_pass: Optional[str] = None
    prompt_rewriter_enabled: bool = False
    sage_attention: Optional[str] = "auto"


class DirectorRewriteShotsBody(BaseModel):
    session_id: str
    force: bool = False


class PromptRewriteBody(BaseModel):
    lora_names: list[str] = Field(default_factory=list, max_length=5)
    prompt: str = Field(..., min_length=1)
    context: Optional[str] = None
    prompt_rewriter_enabled: bool = True


def _looks_like_finished_plan(text: str) -> bool:
    """Heuristic: model wrote a plan / truncated ready JSON but chat didn't mark ready."""
    if not text:
        return False
    t = text.lower()
    keys = (
        "expectedshotcount",
        '"ready": true',
        '"ready":true',
        '"phase": "outline"',
        '"phase":"outline"',
        "shotoutline",
        "scene-style",
        "h3prompt",
        "shot 1",
        "shot akışı",
        "proje onay",
        "continue zinciri",
        "robotic angel",
    )
    hits = sum(1 for k in keys if k in t)
    return hits >= 2 or ("expectedshotcount" in t and "characters" in t)


async def _brief_from_director_text(
    content: str,
    *,
    model: str,
    sess: dict,
    expand: bool = True,
) -> Optional[dict]:
    """Parse / salvage / skeleton + expand shots from a director reply."""
    parsed = extract_json_object(content)
    brief_src = None
    if parsed:
        if isinstance(parsed.get("brief"), dict):
            brief_src = parsed["brief"]
            # Carry phase / outline flags from outer envelope
            if parsed.get("phase") and not brief_src.get("phase"):
                brief_src["phase"] = parsed.get("phase")
        elif isinstance(parsed.get("shots"), list) or parsed.get("expectedShotCount"):
            brief_src = parsed
        elif isinstance(parsed.get("shotOutline"), list):
            brief_src = parsed
    if not isinstance(brief_src, dict) or (
        not (brief_src.get("shots") or [])
        and not brief_src.get("expectedShotCount")
        and not brief_src.get("characters")
        and not (brief_src.get("shotOutline") or [])
    ):
        brief_src = skeleton_brief_from_text(content)
    if not isinstance(brief_src, dict):
        return None
    if sess.get("clip_duration") in ALLOWED_DURATIONS:
        brief_src["clipDurationSec"] = int(sess["clip_duration"])
    if sess.get("purpose"):
        brief_src["purpose"] = sess["purpose"]
    if sess.get("visual_style"):
        brief_src["visualStyle"] = sess["visual_style"]
    if sess.get("silent_audio") or (brief_src.get("purpose") or "").lower() in (
        "music_video",
        "music-video",
    ):
        brief_src["silentAudio"] = True
    brief = _apply_session_timing(validate_brief(brief_src), sess)
    brief = merge_session_directives(brief, sess)
    if sess.get("scene_format") == "single":
        brief["expectedShotCount"] = 1
        brief["totalDurationSec"] = int(brief.get("clipDurationSec") or 5)
        brief["shots"] = (brief.get("shots") or [])[:1]
        if isinstance(brief.get("shotOutline"), list):
            brief["shotOutline"] = brief["shotOutline"][:1]
    need = brief.get("expectedShotCount") or 0
    have = len(brief.get("shots") or [])
    outline = normalize_shot_outline(brief)
    # FAZ A only (outline, no full shots yet) OR incomplete shots → FAZ B fill
    if expand and need and (have < need or (outline and have == 0)):
        brief = await _expand_brief_shots(brief, model)
    elif expand and need and have >= need:
        # Quality-upgrade thin shots still using outline when present
        thin = sum(
            1
            for s in (brief.get("shots") or [])
            if isinstance(s, dict)
            and len(str(s.get("h3Prompt") or "")) < MIN_H3_PROMPT_CHARS
        )
        if thin:
            brief = await _expand_brief_shots(brief, model)
        else:
            brief = ensure_shot_count_sync(brief)
    else:
        brief = ensure_shot_count_sync(brief)
    return brief if brief.get("shots") else None


def _apply_session_timing(brief: dict, sess: Optional[dict] = None) -> dict:
    """Lock expectedShotCount from duration / user text ('12 shot', '1 dakika')."""
    brief = dict(brief)
    clip = int(
        (sess or {}).get("clip_duration")
        or brief.get("clipDurationSec")
        or 5
    )
    if clip not in ALLOWED_DURATIONS:
        clip = 5
    brief["clipDurationSec"] = clip
    brief = validate_brief(brief)
    # Only user chat — last_raw JSON contains aspect "16:9" which used to become 969s.
    blob_parts: list[str] = []
    if sess:
        for m in sess.get("messages") or []:
            if m.get("role") == "user" and m.get("content"):
                blob_parts.append(str(m["content"]))
    blob = "\n".join(blob_parts)
    total_inf, need_inf = infer_duration_and_shots(
        blob,
        clip_sec=clip,
        default_total=None,
    )
    # Explicit shot count from user ("5 shotlık") beats ceil(total/clip).
    if need_inf:
        brief["expectedShotCount"] = int(need_inf)
        if total_inf:
            brief["totalDurationSec"] = max(int(total_inf), int(need_inf) * clip)
        else:
            brief["totalDurationSec"] = max(
                int(brief.get("totalDurationSec") or 0),
                int(need_inf) * clip,
            )
    elif total_inf:
        brief["totalDurationSec"] = int(total_inf)
        brief["expectedShotCount"] = expected_shot_count(int(total_inf), clip)
    elif brief.get("totalDurationSec"):
        brief["expectedShotCount"] = expected_shot_count(
            int(brief["totalDurationSec"]), clip
        )
    return validate_brief(brief)


def _emit_director_status(text: str) -> None:
    progress = _director_progress.get()
    if not progress:
        return
    try:
        progress({"type": "status", "text": text})
    except Exception:
        pass


async def _generate_shot_outline(brief: dict, model: str) -> dict:
    """FAZ A — ask LLM for title/beat list only (no h3Prompts)."""
    brief = validate_brief(brief)
    need = int(brief.get("expectedShotCount") or 0)
    if not need:
        return brief
    existing = normalize_shot_outline(brief)
    if len(existing) >= need:
        brief["shotOutline"] = existing[:need]
        return brief
    _emit_director_status(f"FAZ A — {need} shot başlığı yazılıyor…")
    messages = [
        {
            "role": "system",
            "content": _director_system_with_lang(_director_ui_lang.get()) + _story_context.get()
            + "\n\nFAZ A only: return shotOutline JSON. No h3Prompt. No chat.",
        },
        {"role": "user", "content": outline_generation_user_prompt(brief)},
    ]
    try:
        content = await asyncio.wait_for(
            llm.chat(
                model,
                messages,
                temperature=0.4,
                format_json=True,
                think=False,
                retries=1,
                num_predict=3072,
                on_progress=_director_progress.get(),
            ),
            timeout=60.0,
        )
    except Exception as e:
        print(f"outline generate fail: {e}", flush=True)
        brief["shotOutline"] = normalize_shot_outline(brief, pad=True)
        return brief
    parsed = extract_json_object(content) or {}
    src = parsed.get("brief") if isinstance(parsed.get("brief"), dict) else parsed
    if isinstance(src, dict):
        for key in ("logline", "characters", "locations", "purpose", "visualStyle"):
            if src.get(key) and not brief.get(key):
                brief[key] = src[key]
        if isinstance(src.get("shotOutline"), list) and src["shotOutline"]:
            brief["shotOutline"] = src["shotOutline"]
    brief = validate_brief(brief)
    outline = normalize_shot_outline(brief, pad=True)
    brief["shotOutline"] = outline
    return brief


async def _write_one_shot_from_outline(
    brief: dict,
    model: str,
    *,
    index: int,
    need: int,
    outline_row: dict,
    prev_shot: Optional[dict],
) -> Optional[dict]:
    """FAZ B — one GOLD STANDARD h3Prompt with quality retries (no thin templates)."""
    dur = int(brief.get("clipDurationSec") or 5)
    silent = bool(brief.get("silentAudio"))
    progress = _director_progress.get()
    feedback = ""
    # 2 attempts max — with Gemini thinking off this is enough; 3× hung streams = UI freeze
    for attempt in range(2):
        user = single_shot_user_prompt(
            brief,
            index=index,
            need=need,
            outline_row=outline_row,
            prev_shot=prev_shot,
        )
        if feedback:
            user += (
                f"\n\nPREVIOUS DRAFT FAILED QA: {feedback}. "
                "Rewrite as a FULL English cinematic SCENE screenplay "
                f"(≥{MIN_H3_PROMPT_CHARS} chars, 8+ short paragraphs). "
                "NO template lines like 'Across 0–5s', 'picture mood only', "
                "'body systems activate', or Turkish outside <d> tags. "
                "Describe concrete scales, scales/claws/wings/eyes, location, light, "
                "micro-actions and camera — not wardrobe boilerplate for creatures."
            )
        messages = [
            {
                "role": "system",
                "content": (
                    _director_system_with_lang(_director_ui_lang.get()) + _story_context.get()
                    + "\n\nFAZ B: write exactly ONE shot JSON. No chat. "
                    f"h3Prompt ≥{MIN_H3_PROMPT_CHARS} chars, English SCENE only. "
                    "Never use filler templates."
                ),
            },
            {"role": "user", "content": user},
        ]
        try:
            content = await asyncio.wait_for(
                llm.chat(
                    model,
                    messages,
                    temperature=0.55 if attempt == 0 else 0.35,
                    format_json=True,
                    think=False,
                    retries=1,
                    num_predict=4096,
                    on_progress=progress,
                ),
                timeout=70.0,
            )
        except asyncio.TimeoutError:
            print(f"shot {index + 1} write timeout attempt={attempt + 1}", flush=True)
            feedback = "llm_timeout"
            continue
        except Exception as e:
            print(f"shot {index + 1} write fail: {e}", flush=True)
            break
        parsed = extract_json_object(content) or {}
        raw_shot = None
        if isinstance(parsed.get("shot"), dict):
            raw_shot = parsed["shot"]
        elif isinstance(parsed.get("shots"), list) and parsed["shots"]:
            raw_shot = parsed["shots"][0]
        elif isinstance(parsed, dict) and parsed.get("h3Prompt"):
            raw_shot = parsed
        if not isinstance(raw_shot, dict):
            feedback = "missing shot object"
            continue
        raw_shot.setdefault("action", outline_row.get("beat") or outline_row.get("title"))
        raw_shot.setdefault("camera", outline_row.get("camera"))
        planned = outline_link(outline_row)
        if index and planned:
            raw_shot["linkToPrev"] = "continue" if planned == "continue" else "standalone"
            section = str(outline_row.get("sectionId") or "").strip()
            if not section and planned == "continue" and prev_shot:
                section = str(prev_shot.get("sectionId") or "").strip()
            if section:
                raw_shot["sectionId"] = section
        # Preserve an explicit LLM link. Missing links mean a new, independent shot.
        if index == 0 or not raw_shot.get("linkToPrev"):
            raw_shot["linkToPrev"] = "standalone"
        raw_shot.pop("_placeholder", None)
        raw_shot.pop("_thin_template", None)
        cleaned = _clean_shot(raw_shot, index, dur, brief=brief, total_shots=need)
        if not cleaned:
            feedback = "empty shot"
            continue
        # Re-apply without thin rebuild overwriting a good LLM body
        body = str(cleaned.get("h3Prompt") or "")
        if is_thin_template_prompt(body) or len(body) < MIN_H3_PROMPT_CHARS:
            # Keep raw LLM body if _clean_shot/build_rich degraded it
            raw_body = str(raw_shot.get("h3Prompt") or "")
            if len(raw_body) >= len(body):
                cleaned["h3Prompt"] = apply_audio_policy(
                    ensure_dialogue_in_h3_prompt(
                        raw_body,
                        cleaned.get("dialogue") or [],
                        silent=silent,
                    ),
                    brief,
                )
        score = score_h3_prompt(
            cleaned.get("h3Prompt") or "",
            index=index,
            silent=silent,
            shot=cleaned,
        )
        if score["ok"]:
            cleaned["_placeholder"] = False
            cleaned["_thin_template"] = False
            cam = str(cleaned.get("camera") or outline_row.get("camera") or "").strip()
            if cam:
                cleaned["h3Prompt"] = ensure_camera_in_h3_prompt(
                    cleaned.get("h3Prompt") or "",
                    cam,
                    force=True,
                )
            return cleaned
        feedback = ",".join(score.get("reasons") or ["weak"])
        print(
            f"shot {index + 1} QA fail attempt={attempt + 1}: {feedback}",
            flush=True,
        )
    return None  # do NOT return thin best — caller must retry or skip


async def _expand_brief_shots(brief: dict, model: str) -> dict:
    """FAZ A outline (if needed) → FAZ B write each shot one-by-one → pad leftovers."""
    brief = validate_brief(brief)
    need = brief.get("expectedShotCount")
    shots = list(brief.get("shots") or [])
    if not need:
        return ensure_shot_count_sync(brief)

    # Keep strong existing shots; rewrite only missing/thin slots
    strong: list[Optional[dict]] = [None] * int(need)
    for i, s in enumerate(shots[: int(need)]):
        if not isinstance(s, dict):
            continue
        body = str(s.get("h3Prompt") or "")
        sc = score_h3_prompt(
            body,
            index=i,
            silent=bool(brief.get("silentAudio")),
            shot=s,
        )
        if sc["ok"]:
            strong[i] = s

    if all(strong) and len(strong) >= int(need):
        brief["shots"] = [s for s in strong if s]
        brief["shotsIncomplete"] = False
        return brief

    outline = normalize_shot_outline(brief)
    directives = brief.get("directorDirectives")
    if outline:
        outline = apply_directives_to_outline(outline, directives, int(need))
        outline = diversify_outline_cameras(outline, directives)
        brief["shotOutline"] = outline
    if len(outline) < int(need):
        brief = await _generate_shot_outline(brief, model)
        outline = normalize_shot_outline(brief, pad=True)
    else:
        brief["shotOutline"] = outline
        outline = normalize_shot_outline(brief, pad=True)

    final: list[dict] = []
    failed = 0
    # Hard wall so chat never hangs forever (12 shots × retries was unbounded)
    deadline = time.monotonic() + max(90.0, min(360.0, float(need) * 25.0))
    for i in range(int(need)):
        if strong[i] is not None:
            final.append(strong[i])  # type: ignore[arg-type]
            continue
        if time.monotonic() > deadline:
            print(
                f"FAZ B deadline — filling remaining shots {i + 1}–{need} as placeholders",
                flush=True,
            )
            _emit_director_status(
                f"FAZ B süre doldu — kalan shot’lar placeholder ({i + 1}/{need})"
            )
            for j in range(i, int(need)):
                if strong[j] is not None:
                    final.append(strong[j])  # type: ignore[arg-type]
                else:
                    failed += 1
                    ph = build_scene_placeholder_shot(
                        index=j, total=int(need), brief=brief
                    )
                    ph["_placeholder"] = True
                    ph["_thin_template"] = True
                    final.append(ph)
            break
        row = outline[i] if i < len(outline) else {
            "index": i + 1,
            "title": f"Beat {i + 1}",
            "beat": brief.get("logline") or f"Shot {i + 1}",
            "camera": camera_for_outline_index(i, directives=directives),
        }
        _emit_director_status(
            f"FAZ B — shot {i + 1}/{need} SCENE yazılıyor… ({row.get('title') or ''})"
        )
        prev = final[-1] if final else None
        written = await _write_one_shot_from_outline(
            brief,
            model,
            index=i,
            need=int(need),
            outline_row=row,
            prev_shot=prev,
        )
        if written and score_h3_prompt(
            written.get("h3Prompt") or "",
            index=i,
            silent=bool(brief.get("silentAudio")),
            shot=written,
        )["ok"]:
            final.append(written)
        else:
            failed += 1
            # Last resort placeholder — marked thin so UI/cinema can reject
            ph = build_scene_placeholder_shot(index=i, total=int(need), brief=brief)
            ph["_placeholder"] = True
            ph["_thin_template"] = True
            final.append(ph)

    brief["shots"] = force_continue_chain(final[: int(need)], brief)
    brief["expectedShotCount"] = int(need)
    brief["shotOutline"] = outline[: int(need)]
    brief["shotsIncomplete"] = failed > 0
    brief["thinShotCount"] = failed
    # Do NOT run ensure_shot_count_sync here — it rebuilds thin templates over good SCENEs
    return validate_brief(brief)

async def _announce_url_when_listening() -> None:
    # Pinokio opens the UI the moment it sees this line; uvicorn binds only after
    # startup() returns, so wait until the port actually accepts connections.
    for _ in range(1200):
        try:
            _, writer = await asyncio.open_connection(HOST, PORT)
            writer.close()
            break
        except OSError:
            await asyncio.sleep(0.1)
    print(f"http://{HOST}:{PORT}", flush=True)
    print(f"H3 Studio http://{HOST}:{PORT}", flush=True)


_announce_task: asyncio.Task | None = None
# One id per real Studio process start; browser uses it for one-shot welcome splash.
_STARTUP_SESSION_ID = uuid.uuid4().hex


async def _startup_housekeeping() -> None:
    """Gallery backfill, orphan sweep and LLM probe — not required to open the UI."""
    global _director_model
    for j in list(_jobs):
        if j.get("status") == "done":
            try:
                _archive_job_to_gallery(j)
            except Exception as e:
                slog.warn("startup gallery backfill", job=str(j.get("id", ""))[:8], err=e)
    try:
        _sweep_orphaned_media()
    except Exception as e:
        slog.warn("orphan media sweep failed", err=e)
    try:
        probe = await llm.probe()
        _director_model = probe.get("default_model")
        slog.info(
            "llm ok",
            provider=probe.get("provider"),
            model=_director_model,
            online=probe.get("online"),
            detail=probe.get("detail"),
        )
    except Exception as e:
        _director_model = None
        slog.warn("llm probe fail", err=e)


@app.on_event("startup")
async def startup():
    global _announce_task
    _acquire_single_instance()
    _ensure_dirs()
    slog.setup(LOGS)
    # The bare http:// line is the first one Pinokio start.js captures with
    # /(http:\/\/[0-9.:]+)/ — do NOT log COMFY_URL as http://… in this process.
    _announce_task = asyncio.create_task(_announce_url_when_listening(), name="h3-announce-url")
    slog.info(
        "studio startup",
        host=HOST,
        port=PORT,
        comfy=COMFY_URL.replace("https://", "").replace("http://", ""),
        pid=os.getpid(),
    )
    _load_jobs()
    _load_gallery()
    _load_sessions()
    _recover_motion_flags(_jobs)
    if _TEST_ISOLATION:
        slog.info("isolated test mode", data=str(DATA), gallery=str(GALLERY), comfy=COMFY_URL)
        slog.info("studio ready", url=f"{HOST}:{PORT}")
        return
    # Resume: keep prompt_id if Comfy still has it; otherwise re-queue cleanly.
    live_pids: set[str] = set()
    try:
        q = await comfy.queue_status()
        for item in (q.get("queue_running") or []) + (q.get("queue_pending") or []):
            if isinstance(item, (list, tuple)) and len(item) >= 2 and isinstance(item[1], str):
                live_pids.add(item[1])
        slog.info("comfy queue peek", running=len(q.get("queue_running") or []), pending=len(q.get("queue_pending") or []))
    except Exception as e:
        # Comfy is often still booting. The full traceback stays in the log file.
        # Printing it here contains "Error:" and Pinokio then kills this shell.
        slog.warn("comfy not reachable yet", kind=type(e).__name__)
        slog.exception("startup Comfy queue peek failed", e, console=False)
    for j in _jobs:
        pid = j.get("prompt_id")
        if await _reattach_completed_legacy_cancel(j):
            slog.info_job(j, 'startup recover confirmed completed output')
        elif pid and pid in live_pids and not j.get('cancel_requested_at'):
            # Orphaned watch — Studio died/false-error while Comfy still generating
            j["status"] = "queued"
            j["progress_label"] = "Still running in Comfy — reconnecting"
            j["error"] = None
            j["_reattach"] = True
            slog.info_job(j, "startup reattach", prompt=str(pid)[:8])
        elif (
            pid
            and j.get("status") == "error"
            and str(j.get("error") or "").startswith("timeout")
        ):
            # An old watchdog can time out while Comfy keeps working. If the
            # result landed meanwhile, queue it once more only to download and
            # archive that existing output — never render it again.
            try:
                hist = await comfy.history(str(pid))
                entry = hist.get(str(pid)) or {}
                video_meta = comfy.extract_video_meta(entry.get("outputs") or {})
                if video_meta:
                    j["status"] = "queued"
                    j["progress_label"] = "Comfy output found — adding to gallery"
                    j["error"] = None
                    j["_reattach"] = True
                    slog.info_job(j, "startup recover completed timeout", prompt=str(pid)[:8])
            except Exception as e:
                slog.warn_job(j, "startup timeout recovery skipped", err=e)
            if j.get("status") == "error":
                # Comfy may clear its history after a restart. Its SaveVideo
                # file is still named with the Studio job id, so recover it
                # from disk instead of rendering the same clip again.
                saved = _find_comfy_video_for_job(str(j.get("id") or ""))
                if saved:
                    try:
                        await _recover_saved_comfy_video(j, saved)
                    except Exception as e:
                        slog.warn_job(j, "startup saved video recovery skipped", err=e)
        elif j.get("status") in ("queued", "running"):
            j["status"] = "queued"
            j["progress_label"] = "queued (again)"
            j.pop("prompt_id", None)
            j.pop("_reattach", None)
            slog.info_job(j, "startup requeue")
    _save_jobs()
    slog.info("jobs loaded", count=len(_jobs))
    global _queue_task, _queue_supervisor, _director_model
    _director_model = None
    _ensure_queue_loop()
    if _queue_supervisor is None or _queue_supervisor.done():
        _queue_supervisor = asyncio.create_task(
            _queue_supervisor_loop(), name="h3-queue-supervisor"
        )
    # Housekeeping after the listening URL is free to announce — UI opens ready
    # for queue/Comfy; gallery/LLM finish in the background.
    asyncio.create_task(_startup_housekeeping(), name="h3-startup-housekeeping")
    slog.info("studio ready", url=f"{HOST}:{PORT}")
    notifier.set_quality_handler(_queue_phone_render)
    global _telegram_poll_task
    if _telegram_poll_task is None or _telegram_poll_task.done():
        _telegram_poll_task = asyncio.create_task(notifier.poll_callbacks(), name="h3-telegram-poll")
    global _scratch_cleanup_task
    if _scratch_cleanup_task is None or _scratch_cleanup_task.done():
        from lib import scratch_cleanup
        _scratch_cleanup_task = asyncio.create_task(
            scratch_cleanup.run(COMFY_URL,
                lambda: any(j.get("status") in ("queued", "running") for j in _jobs), slog),
            name="h3-scratch-cleanup")


@app.on_event("shutdown")
async def shutdown():
    global _queue_task, _queue_supervisor, _telegram_poll_task
    slog.info("studio shutdown", pid=os.getpid())
    for label, task in (("queue", _queue_task), ("supervisor", _queue_supervisor), ("telegram", _telegram_poll_task), ("scratch cleanup", _scratch_cleanup_task)):
        if task is None or task.done():
            continue
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception as e:
            slog.warn("shutdown task", which=label, err=e)
    _release_single_instance()


@app.get("/api/donors")
async def get_donors():
    """Public thank-you roll. Empty names → UI hides the ticker."""
    roll = await donor_roll.list_donors()
    try:
        roll["update"] = await studio_update.status()
    except Exception:
        roll["update"] = None
    return roll


@app.get("/api/studio-update")
async def get_studio_update(force: bool = False):
    """Compare local update number with the published main-branch manifest."""
    return await studio_update.status(force=bool(force))


class H3AccelerationBody(BaseModel):
    spectrum_enabled: Optional[bool] = None
    spectrum_preset: Optional[Literal["light", "balanced", "strong", "custom"]] = None
    spectrum_blend_weight: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    sparse_enabled: Optional[bool] = None
    sage_enabled: Optional[bool] = None
    low_vram_enabled: Optional[bool] = None
    low_vram_profile: Optional[Literal["balanced", "low_vram", "minimum_vram", "maximum_speed", "custom"]] = None
    low_vram_prefetch: Optional[Literal["keep", "disable"]] = None


@app.get("/api/h3-acceleration")
async def get_h3_acceleration():
    settings = h3_acceleration.load_settings(DATA / "h3_acceleration.json")
    installed = (COMFY_ROOT / "custom_nodes" / "ComfyUI-Spectrum-MiniMax-H3" / "__init__.py").is_file()
    low_vram_installed = (COMFY_ROOT / "custom_nodes" / "ComfyUI-MiniMaxH3-LowVRAM" / "__init__.py").is_file()
    return {**settings, "spectrum_installed": installed,
            "low_vram_installed": low_vram_installed,
            "sage_available": detect_sage_mode(COMFY_ROOT) is not None,
            "spectrum_presets": [{"id": key, "blend_weight": value} for key, value in h3_acceleration.PRESETS.items()],
            "low_vram_profiles": list(h3_acceleration.LOW_VRAM_PROFILES)}


@app.post("/api/h3-acceleration")
async def set_h3_acceleration(body: H3AccelerationBody):
    path = DATA / "h3_acceleration.json"
    changes = body.model_dump(exclude_none=True)
    settings = h3_acceleration.update_settings(h3_acceleration.load_settings(path), changes)
    required = []
    if settings["spectrum_enabled"]:
        required.append(("SpectrumApplyMiniMaxH3", "Spectrum"))
    if settings["sparse_enabled"]:
        required.append(("BlockSparseAttention", "Sol-Attn"))
    if settings.get("low_vram_enabled"):
        required.append(("MiniMaxH3LowVRAM", "Low VRAM"))
    for node, label in required:
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(f"{COMFY_URL}/object_info/{node}")
                r.raise_for_status()
                loaded = node in r.json()
        except Exception:
            loaded = False
        if not loaded:
            raise HTTPException(409, f"{label} node is not loaded; restart ComfyUI.")
    h3_acceleration.save_settings(settings, path)
    return await get_h3_acceleration()


@app.get("/api/health")
async def health():
    _ensure_queue_loop()
    ok = await comfy.healthy()
    q_alive = _queue_task is not None and not _queue_task.done()
    update = studio_update.local_manifest()
    return {
        "studio": True,
        "comfy": ok,
        "comfy_url": COMFY_URL,
        "queue_alive": q_alive,
        "queue_busy": _running,
        "continuum_song_audio": True,
        "logs_dir": str(LOGS),
        "update_number": int(update.get("number") or 0),
        "startup_session_id": _STARTUP_SESSION_ID,
    }


@app.get("/api/logs")
async def get_logs(which: str = "latest", lines: int = 200):
    """Tail studio logs for diagnostics. which: latest | studio | errors"""
    name = (which or "latest").strip().lower()
    mapping = {
        "latest": LOGS / "latest.log",
        "studio": LOGS / "studio.log",
        "errors": LOGS / "errors.log",
    }
    path = mapping.get(name)
    if not path:
        raise HTTPException(400, "which: latest | studio | errors")
    n = max(20, min(int(lines or 200), 2000))
    return {
        "file": str(path),
        "which": name,
        "lines": n,
        "text": slog.tail(path, n),
    }


@app.post("/api/logs/clear")
async def clear_logs():
    LOGS.mkdir(parents=True, exist_ok=True)
    for name in ("latest.log", "studio.log", "errors.log"):
        p = LOGS / name
        try:
            p.write_text("", encoding="utf-8")
        except Exception:
            pass
    slog.info("log files cleared")
    return {"ok": True}


class ResetBody(BaseModel):
    # production = jobs+clips+frames; logs optional
    wipe_logs: bool = False


@app.post("/api/reset-production")
async def reset_production(body: ResetBody = ResetBody()):
    """Clean slate for a new batch — jobs, working clips, frames.

    Permanent Galeri archive is kept. Director chat is kept.
    """
    if _running:
        raise HTTPException(400, "cannot reset while rendering — Stop first")
    async with _lock:
        if any(j.get("status") in ("running", "queued") for j in _jobs):
            # Allow wipe anyway if user wants clean restart — cancel first
            for j in _jobs:
                if j.get("status") in ("running", "queued"):
                    _mark_user_cancelled(j, 'reset')
                    j["error"] = "reset"
            try:
                await comfy.interrupt()
            except Exception:
                pass
        removed = _wipe_production_files()
    await _free_comfy_if_idle(reason="reset production")
    if body.wipe_logs:
        await clear_logs()
        removed["logs_wiped"] = True
    removed["gallery_kept"] = len(_gallery)
    return {"ok": True, "removed": removed}


@app.get("/api/system")
async def system_stats():
    """Horizontal status bar metrics (CPU / RAM / GPU / VRAM / disk).

    VRAM must come from nvidia-smi (board-level). Comfy's system_stats
    often reports torch pool free/used and looks almost idle while the GPU
    is actually full — that confused the sysbar.
    """
    vm = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=0.15)
    disk = psutil.disk_usage(str(ROOT.anchor or ROOT))
    out: dict[str, Any] = {
        "cpu_percent": round(cpu, 1),
        "ram_used_gb": round(vm.used / (1024**3), 2),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_percent": round(vm.percent, 1),
        "disk_free_gb": round(disk.free / (1024**3), 1),
        "disk_total_gb": round(disk.total / (1024**3), 1),
        "gpu_name": None,
        "gpu_util": None,
        "vram_used_gb": None,
        "vram_total_gb": None,
        "vram_percent": None,
        "comfy_online": False,
        "sage_mode": detect_sage_mode(COMFY_ROOT),
        "multishot": detect_multishot_pack(COMFY_ROOT),
        "vfi_model": detect_vfi_model(COMFY_ROOT) or "",
    }
    # 1) Accurate board VRAM + util
    try:
        proc = await asyncio.create_subprocess_exec(
            "nvidia-smi",
            "--query-gpu=name,memory.used,memory.total,utilization.gpu",
            "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await proc.communicate()
        line = stdout.decode("utf-8", errors="ignore").strip().split("\n")[0]
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 4:
            out["gpu_name"] = parts[0]
            used = float(parts[1]) / 1024.0
            total = float(parts[2]) / 1024.0
            out["vram_used_gb"] = round(used, 2)
            out["vram_total_gb"] = round(total, 2)
            out["vram_percent"] = round(100.0 * used / total, 1) if total else 0
            out["gpu_util"] = float(parts[3])
    except Exception:
        pass
    # 2) Comfy online + name fallback only (do NOT trust its VRAM numbers)
    try:
        stats = await comfy.system_stats()
        out["comfy_online"] = True
        devices = stats.get("devices") or []
        if devices and not out.get("gpu_name"):
            out["gpu_name"] = (devices[0].get("name") or "").replace("cuda:0 ", "")
        if out.get("vram_used_gb") is None and devices:
            d0 = devices[0]
            total = d0.get("vram_total") or 0
            free = d0.get("vram_free") or 0
            used = max(0, total - free)
            out["vram_total_gb"] = round(total / (1024**3), 2)
            out["vram_used_gb"] = round(used / (1024**3), 2)
            out["vram_percent"] = round(100.0 * used / total, 1) if total else 0
    except Exception:
        pass
    return out


class GalleryDownloadBody(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=1000)


@app.post("/api/gallery-download")
def gallery_download(body: GalleryDownloadBody):
    selected = set(body.ids)
    entries = [g for g in _gallery if not selected or g.get('id') in selected]
    if not entries or (selected and selected != {g.get('id') for g in entries}):
        raise HTTPException(404, 'Selected gallery videos were not found')
    archive = tempfile.SpooledTemporaryFile(max_size=8*1024*1024, mode='w+b')
    try:
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_STORED) as bundle:
            for entry in entries:
                path = GALLERY / f"{entry['id']}.mp4"
                if not path.is_file():
                    raise HTTPException(404, 'A selected gallery video is missing')
                # Stable unique names prevent collisions and user-supplied paths.
                bundle.write(path, f"{_slug_clip(entry.get('scene_title') or entry.get('prompt') or 'video')}_{entry['id']}.mp4")
        archive.seek(0)
    except BaseException:
        archive.close()
        raise
    def stream():
        try:
            while block := archive.read(1024*1024):
                yield block
        finally:
            archive.close()
    return StreamingResponse(stream(), media_type='application/zip',
        headers={'Content-Disposition':'attachment; filename="h3-studio-videos.zip"'})


@app.get('/api/gallery-download')
def gallery_download_link(ids: str = Query('', max_length=50000)):
    return gallery_download(GalleryDownloadBody(ids=[value for value in ids.split(',') if value]))


_queue_paused = False

class QueuePauseBody(BaseModel):
    paused: bool


@app.post('/api/jobs/{job_id}/pause')
async def pause_render(job_id: str, body: QueuePauseBody):
    async with _lock:
        job = next((row for row in _jobs if row['id'] == job_id), None)
        if not job:
            raise HTTPException(404, 'no job')
        token = job.get('render_control_token')
        if job.get('status') != 'running' or not token or not job.get('render_control_ready'):
            raise HTTPException(409, 'This render is not ready to pause yet')
        try:
            result = await render_control.command(COMFY_URL, token, body.paused)
        except httpx.HTTPError as exc:
            raise HTTPException(409, 'The render status changed; refresh and try again') from exc
        if job.get('status') != 'running':
            return job
        job.update(render_pause_requested=result['requested'], render_paused=result['paused'])
        _save_jobs()
        return job


async def _sync_render_pause(job: dict):
    token = job.get('render_control_token')
    if not token:
        return
    async with _lock:
        if job.get('status') != 'running':
            return
        try:
            result = await render_control.command(COMFY_URL, token)
            if result['requested']:
                result = await render_control.command(COMFY_URL, token, True)
            job.update(render_control_ready=True, render_pause_requested=result['requested'], render_paused=result['paused'])
        except httpx.HTTPError:
            job['render_control_ready'] = False
            # Engine lease expires automatically if Studio can no longer renew it.

@app.post('/api/queue/pause')
async def pause_queue(body: QueuePauseBody):
    global _queue_paused
    async with _lock:
        _queue_paused = body.paused
    return {'paused':_queue_paused, 'after_current':True, 'mid_render_pause':False}

# The queue poll does not draw graphs, reproduction records or reference plans.
# Copying them into every list response stalls the click that queues the next clip.
_JOB_LIST_OMIT = frozenset({
    "reproduction_snapshot", "continuum_base_graph", "reference_manifest", "reference_selection",
    "script", "selection_reasons", "continuum_ref_assignments", "motion_reproduction_parts",
})


def _job_list_row(job):
    return {key: value for key, value in job.items() if key not in _JOB_LIST_OMIT and not str(key).startswith("_")}


@app.get("/api/jobs")
async def list_jobs():
    _ensure_queue_loop()
    queue_position = {j["id"]: n for n, j in enumerate(x for x in _jobs if x.get("status") == "queued")}
    jobs = []
    for j in reversed(_jobs[-200:]):
        row = _job_list_row(j)
        if row.get("id") in queue_position:
            row["queue_position"] = queue_position[row["id"]]
        if row.get("status") == "done" and not row.get("download_name"):
            row["download_name"] = video_download_name(row, item_id=str(row.get("id") or ""))
        jobs.append(row)
    return {"jobs": jobs, "queue_paused": _queue_paused,
            "queue_pause_capability": "after_current",
            "pending_produce_error": _pending_produce_error}


@app.get("/api/gallery")
async def list_gallery():
    """All finished videos ever produced (permanent archive, not session jobs)."""
    items = sorted(
        _gallery,
        key=lambda g: float(g.get("done_at") or g.get("created_at") or 0),
        reverse=True,
    )
    out = []
    for g in items:
        row = dict(g)
        if not row.get("download_name"):
            row["download_name"] = video_download_name(row, item_id=str(row.get("id") or ""))
        out.append(row)
    return {"items": out, "count": len(out)}


@app.get("/api/gallery/{item_id}/video")
async def gallery_video(item_id: str, dl: int = Query(0)):
    path = GALLERY / f"{item_id}.mp4"
    entry = next((g for g in _gallery if g.get("id") == item_id), None)
    if not path.exists():
        if entry and entry.get("local_path") and Path(entry["local_path"]).exists():
            path = Path(entry["local_path"])
        else:
            raise HTTPException(404, "no gallery video")
    meta = entry or {"id": item_id}
    return _video_file_response(path, meta=meta, item_id=item_id, download=bool(dl))


@app.delete("/api/gallery/{item_id}")
async def delete_gallery_item(item_id: str):
    """Remove one item from the permanent gallery and delete its files."""
    global _gallery
    entry = next((g for g in _gallery if g.get("id") == item_id), None)
    if not entry:
        raise HTTPException(404, "no gallery record")
    extra = []
    lp = entry.get("local_path")
    if lp:
        extra.append(Path(lp))
    _purge_id_files(item_id, extra)
    _gallery = [g for g in _gallery if g.get("id") != item_id]
    _save_gallery()
    slog.info("gallery deleted", job=item_id[:8])
    return {"ok": True, "id": item_id}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    for j in _jobs:
        if j["id"] == job_id:
            return _job_list_row(j)
    raise HTTPException(404, "no job")


@app.get('/api/jobs/{job_id}/diagnostics')
async def job_diagnostics(job_id: str):
    job = _clip_record(job_id)
    if not job:
        raise HTTPException(404, 'no job')
    entry = None
    if job.get('prompt_id'):
        try:
            entry = (await comfy.history(str(job['prompt_id']))).get(str(job['prompt_id']))
        except Exception:
            pass  # Missing history is unavailable evidence, never success.
    report = diagnostics.render_report(job, entry)
    safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', job_id)[:80]
    return Response(json.dumps(report, ensure_ascii=False, indent=2), media_type='application/json',
                    headers={'Content-Disposition':f'attachment; filename="h3-studio-{safe_id}-diagnostics.json"'})


class QueueMoveBody(BaseModel):
    target_id: str
    place: str = "before"


@app.post("/api/jobs/{job_id}/move")
async def move_queued_job(job_id: str, body: QueueMoveBody):
    """Move one queued job before/after another queued job; the running job keeps its slot."""
    if body.place not in ("before", "after"):
        raise HTTPException(400, "place must be before or after")
    async with _lock:
        queued = [j for j in _jobs if j.get("status") == "queued"]
        job = next((j for j in queued if j["id"] == job_id), None)
        target = next((j for j in queued if j["id"] == body.target_id), None)
        if not job or not target:
            raise HTTPException(409, "Only queued jobs can be moved")
        if job is target:
            return {"ok": True}
        order = [j for j in queued if j is not job]
        order.insert(order.index(target) + (body.place == "after"), job)
        # The queue head waits for its parent, so a continuation placed before
        # its queued parent would stall the whole queue.
        position = {j["id"]: n for n, j in enumerate(order)}
        for j in order:
            parent_id = j.get("continue_from")
            if parent_id in position and position[parent_id] > position[j["id"]]:
                raise HTTPException(409, "A continue clip cannot be moved before the clip it continues")
        slots = iter(order)
        _jobs[:] = [next(slots) if j.get("status") == "queued" else j for j in _jobs]
        _save_jobs()
    slog.info_job(job, "queue moved", target=body.target_id[:8], place=body.place)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str):
    """Cancel one queued job, or stop the one job currently rendering."""
    async with _lock:
        job = next((j for j in _jobs if j["id"] == job_id), None)
        if not job:
            raise HTTPException(404, "no job")
        status = job.get("status")
        if status not in ("queued", "running"):
            raise HTTPException(400, "only queued or rendering jobs can be stopped")
        # A queued job has not reached ComfyUI yet, so it can be cancelled alone.
        if status == "queued":
            _mark_user_cancelled(job, 'job_stop')
            _save_jobs()
            slog.info_job(job, "queued job cancelled")
            return {"ok": True, "id": job_id, "status": "cancelled"}

        # Keep the queue from starting a successor while the engine processes
        # Stop. A completed job must not be overwritten after the HTTP await.
        _mark_user_cancelled(job, 'job_stop')
        _save_jobs()
        try:
            # No prompt id yet means the submission handshake is in flight.
            # queue_job will cancel that exact id as soon as Comfy returns it.
            if job.get('prompt_id'):
                await comfy.cancel_prompt(job['prompt_id'])
        except Exception as e:
            raise HTTPException(500, str(e))
        if job.get('status') != 'cancelled':
            return {'ok': True, 'id': job_id, 'status': job.get('status')}
    slog.info_job(job, "running job cancelled")
    return {"ok": True, "id": job_id, "status": "cancelled"}


async def _free_llm_for_production() -> list[str]:
    """Unload local director models so VRAM is free for Comfy/H3. Ordinary renders do not load a model."""
    global _last_llm_free_at
    try:
        gpu_gate.wait_llm_idle(timeout=180)
    except GpuBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    embedded_loaded = embedded_llm_mod.embedded_llm.loaded()
    if llm.provider() != "ollama" and not embedded_loaded:
        gpu_gate.set_video_active(True)
        return []
    # Avoid unloading Ollama on every continue clip in a batch (wastes 10–30s each)
    if llm.provider() == "ollama" and not embedded_loaded and time.time() - _last_llm_free_at < 120:
        gpu_gate.set_video_active(True)
        return []
    try:
        freed = await llm.unload_for_production()
        if _director_model and _director_model not in freed:
            try:
                await ollama.unload(_director_model)
                freed.append(_director_model)
            except Exception:
                pass
        _last_llm_free_at = time.time()
        if freed:
            slog.info("local llm unloaded for production", models=freed)
        gpu_gate.set_video_active(True)
        return freed
    except Exception as e:
        slog.warn("local llm unload skip", err=e)
        gpu_gate.set_video_active(True)
        return []


def _keeps_loaded_weights(job: dict) -> bool:
    """A continue shot and a later Continuum chunk reuse the weights already on the GPU."""
    mode = str(job.get("mode") or "").strip().lower()
    if mode in ("continue", "devam", "face_continue", "audio_continue"):
        return True
    try:
        return int(job.get("continuum_prefix_chunks") or 0) > 0
    except (TypeError, ValueError):
        return False


async def _free_comfy_if_idle(*, reason: str) -> None:
    """Unload Comfy/H3 models after the last queued clip — not between continue shots."""
    global _last_comfy_free_at
    async with _lock:
        busy = any(j.get("status") in ("queued", "running") for j in _jobs)
    if busy:
        return
    if time.time() - _last_comfy_free_at < 3:
        return
    try:
        ok = await comfy.free_memory()
        _last_comfy_free_at = time.time()
        slog.info("comfy vram emptied after production", ok=ok, reason=reason)
    except Exception as e:
        slog.warn("comfy vram empty skip", err=e, reason=reason)


def _asset_plan(text, bindings, lib, existing=(), continuation=False, film_id=None, shot=None):
    if film_id and str(lib.get("film_id") or "") != film_id:
        raise HTTPException(409, "The asset selection belongs to another film; refresh the references")
    try:
        return asset_references.resolve(text, bindings, lib,
            lambda f: (REFS / f).is_file() or (COMFY_INPUT / f).is_file(),
            existing, continuation, shot=shot)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _scene_asset_bindings(body):
    # A standalone Scene must not inherit a film actor just because its name occurs.
    if body.asset_bindings is not None:
        return body.asset_bindings
    if body.lane == "director" or body.asset_auto_match:
        return None
    return []


class AssetReferencePreviewBody(BaseModel):
    prompt: str = ""
    asset_bindings: Optional[list[dict[str, Any]]] = None
    asset_film_id: Optional[str] = None
    ref_images: list[str] = Field(default_factory=list)
    continuation: bool = False
    first_frame_name: Optional[str] = None
    structured: Optional[dict[str, Any]] = None
    shot: Optional[dict[str, Any]] = None


@app.post("/api/asset-references/preview")
async def asset_reference_preview(body: AssetReferencePreviewBody):
    shot = dict(body.shot or {})
    if body.structured and isinstance(body.structured, dict):
        shot["structured"] = body.structured
    if body.prompt and not shot.get("text"):
        shot["text"] = body.prompt
    plan = _asset_plan(body.prompt, body.asset_bindings, cinema.load(), body.ref_images,
        continuation=body.continuation or bool(body.first_frame_name), film_id=body.asset_film_id,
        shot=shot or None)
    offset = 1 if body.continuation or body.first_frame_name else 0
    return {"references": [{"picture": i + 1 + offset, "file": row["file"],
        "asset": (row.get("asset") or {}).get("name", "User reference"),
        "kind": (row.get("asset") or {}).get("kind", "general"),
        "view_role": row.get("view_role") or row.get("resolved_view_role"),
        "reference_role": row.get("reference_role")}
        for i, row in enumerate(plan["rows"])],
        "prompt": asset_references.prompt(body.prompt, plan["rows"], start_index=offset),
        "first_frame_reserved": bool(offset),
        "budget": plan.get("budget"),
        "reference_selection": plan.get("reference_selection"),
        "selection_reasons": plan.get("selection_reasons") or []}


@app.post("/api/generate")
async def generate(body: GenerateBody):
    if body.duration not in ALLOWED_DURATIONS:
        raise HTTPException(400, f"duration must be one of {ALLOWED_DURATIONS}")
    if str(body.quality) not in QUALITY_SHORT_EDGE:
        raise HTTPException(400, "quality must be 352, 480, 608, 736, 768, or 1088 (aliases: 720, 1080)")
    try:
        swap_map.parse_bindings(body.swap_bindings, body.ref_images or [])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    raw_background = str(body.background_image or "").strip()
    if raw_background:
        background_name = Path(raw_background).name
        if background_name != raw_background:
            raise HTTPException(400, "Background image name is invalid")
        if not any((folder / background_name).is_file() for folder in (COMFY_INPUT, REFS)):
            raise HTTPException(400, "Background image not found; upload the image again")
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running — start it with Start in Pinokio")

    lora_bits = _lora_fields(body)
    body.prompt = cinema.resolve_cinematic_viewpoint(body.prompt)

    if body.prompt_rewriter_enabled:
        if not await llm.healthy():
            raise HTTPException(503, "Prompt rewriting is off — turn on the Director LLM in Settings")
        rewritten = await _rewrite_scene_text(
            body.prompt,
            enabled=True,
            context=f"mode={body.mode or 't2v'}",
            require=True,
        )
        if rewritten and rewritten.strip():
            body.prompt = rewritten.strip()
        body.prompt = cinema.resolve_cinematic_viewpoint(body.prompt)
    body.prompt = chroma_backdrop.apply(body.prompt, body.backdrop)
    if body.continuum_segment_prompts:
        body.continuum_segment_prompts = [
            chroma_backdrop.apply(cinema.resolve_cinematic_viewpoint(p), body.backdrop)
            for p in body.continuum_segment_prompts
        ]

    mode = (body.mode or "").strip().lower()
    reference_plan = None if body.sheet_job else _asset_plan(
        body.prompt, _scene_asset_bindings(body), cinema.load(), body.ref_images or [],
        continuation=bool(body.first_frame_name or mode in ("continue", "devam") or
            (body.continue_from_job_id and mode not in ("t2v", "new", "yeni", "i2v", "image_to_video"))),
        film_id=body.asset_film_id)
    continue_from = body.continue_from_job_id
    first_frame = body.first_frame_name
    if first_frame and (Path(first_frame).name != first_frame or not ((REFS / first_frame).is_file() or (COMFY_INPUT / first_frame).is_file())):
        raise HTTPException(400, "Start frame not found")
    last_frame = body.last_frame_name
    ref_images = list(reference_plan["ref_images"] if reference_plan else (body.ref_images or []))
    ref_videos = list(body.ref_videos or [])
    if body.scene_audio_file:
        from lib.scene_audio import validate_source
        try:
            validate_source(body.scene_audio_file, body.scene_audio_mode, REF_AUDIOS)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if body.sheet_job or body.mode == "multishot":
            raise HTTPException(400, "Scene audio requires a single video clip")
        if body.scene_audio_mode in ("reference", "performance") and len(ref_images) > 8 and (first_frame or continue_from):
            raise HTTPException(400, "The first frame and asset references exceed the image limit")
    ref_image_size = (body.ref_image_size or "").strip().lower() or None
    continue_aspect = None

    # Explicit T2V/I2V ignores accidental continue state from the UI. I2V uses
    # the same FL2VA graph, but requires a starting image by contract.
    if mode in ("t2v", "new", "yeni", "i2v", "image_to_video"):
        continue_from = None
        ref_images = []
        ref_videos = []
        if mode in ("i2v", "image_to_video") and not first_frame:
            raise HTTPException(400, "Select a start image for I2V")
        mode = "t2v"
    elif mode in ("v2v", "video", "video_ref", "motion"):
        mode = "v2v"
        continue_from = None
        first_frame = None
        last_frame = None
        if not ref_videos:
            raise HTTPException(400, "Upload at least 1 motion reference video for Motion Transfer")
        if len(ref_videos) > 3:
            raise HTTPException(400, "At most 3 reference videos")
        if len(ref_images) > 9:
            raise HTTPException(400, "At most 9 reference images")
        # In V2V a supplied picture is the target look/identity, not a loose
        # style hint.  Keep its full reference resolution so motion video does
        # not overpower the requested character replacement.
        ref_image_size = "max" if ref_images else "match"
    elif mode in ("face", "yüz", "yuz", "identity"):
        mode = "face"
        continue_from = None
        first_frame = None
        last_frame = None
        ref_videos = []
        if not ref_images:
            raise HTTPException(400, "Upload at least 1 portrait / face photo for the face reference")
        if len(ref_images) > 9:
            raise HTTPException(400, "At most 9 reference images")
        ref_image_size = ref_image_size or "max"
    elif mode in ("ref", "reference", "ref2va", "referans"):
        mode = "ref"
        continue_from = None
        first_frame = None
        last_frame = None
        if not ref_images and not ref_videos and not (body.scene_audio_file and body.scene_audio_mode in ("reference", "performance")):
            raise HTTPException(400, "Upload at least 1 image or video as a reference")
        if len(ref_images) > 9:
            raise HTTPException(400, "At most 9 reference images")
        if len(ref_videos) > 3:
            raise HTTPException(400, "At most 3 reference videos")
        ref_image_size = ref_image_size or "match"
    elif mode in ("continue", "devam") or continue_from:
        mode = "continue"
        last_frame = None
        ref_videos = []
        # A continue is last-frame I2V.  Never carry a generic/style picture
        # into it: Ref2VA may otherwise literalize that picture as a poster,
        # background person, or picture-in-picture.  Only an explicitly tagged
        # identity reference is allowed to travel with a face-locked chain.
        keep_face = bool(ref_images) and (body.ref_role or "").strip().lower() == "face"
        if not keep_face:
            ref_images = []
        # No explicit parent → append after chain tip (queued/running/done)
        if not continue_from and not first_frame:
            tip = _chain_tip()
            if tip:
                continue_from = tip["id"]
            else:
                raise HTTPException(
                    400, "Nothing to continue from — select a finished/queued video or render one first"
                )
        if continue_from:
            parent = _clip_record(continue_from)
            if not parent:
                raise HTTPException(400, "Source clip for continue not found")
            st = parent.get("status")
            if st in ("error", "cancelled"):
                raise HTTPException(400, "The source clip failed — select another video")
            # Continuations must use the source canvas.  Do this server-side too:
            # a stale browser or an API caller must not turn a portrait chain into
            # a landscape one.  Legacy records can be recovered from dimensions.
            saved_aspect = str(parent.get("aspect") or "").strip()
            if saved_aspect in ASPECT_PRESETS:
                continue_aspect = saved_aspect
            else:
                try:
                    parent_w = float(parent.get("width") or 0)
                    parent_h = float(parent.get("height") or 0)
                    if parent_w > 0 and parent_h > 0:
                        source_ratio = parent_w / parent_h
                        continue_aspect = min(
                            ASPECT_PRESETS,
                            key=lambda aspect: abs(
                                source_ratio
                                - ASPECT_PRESETS[aspect][0] / ASPECT_PRESETS[aspect][1]
                            ),
                        )
                except (TypeError, ValueError, ZeroDivisionError):
                    pass
            # Inherit face lock from parent chain when client didn't send portraits
            if not ref_images:
                inh, inh_sz = _lookup_face_lock(continue_from)
                if inh:
                    ref_images = inh
                    ref_image_size = inh_sz or "max"
            # done / running / queued OK — queue waits until parent finishes
    else:
        mode = "t2v"
        continue_from = None
        ref_images = []
        ref_videos = []

    cinema_bound = reference_plan or cinema.bind_prompt(body.prompt, existing_refs=ref_images)
    if reference_plan:
        ref_images = reference_plan["ref_images"]
        if ref_images and mode == "t2v":
            mode = "face_continue" if first_frame else "ref"
        elif ref_images and mode == "continue":
            mode = "face_continue"
    # The manifest is annotated only after final image ordering is known.

    ref_role = None
    parsed_bindings: list[dict[str, str]] = []
    if mode == "face" and reference_plan and reference_plan["hits"]:
        mode = "ref"
    if mode == "face":
        ref_role = "face"
        ref_image_size = "max" if (ref_image_size or "max") == "max" else "match"
    elif mode in ("ref", "v2v"):
        ref_role = "motion" if mode == "v2v" else "general"
        ref_image_size = "max" if ref_image_size == "max" else "match"
        try:
            parsed_bindings = swap_map.parse_bindings(body.swap_bindings, ref_images)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if mode == "v2v" and (body.v2v_role or "").strip().lower() in ("face_swap", "swap"):
            ref_images = swap_map.ordered_ref_images(parsed_bindings, ref_images)
            if len(parsed_bindings) == 1 and not _face_lock_target(body.face_lock):
                body.face_lock = parsed_bindings[0]["target_label"]
        if mode == "v2v" and (body.v2v_role or "").strip().lower() == "face_swap":
            ref_images = [await _face_swap_reference(name) for name in ref_images]
            parsed_bindings = swap_map.rewrite_ref_names(parsed_bindings, ref_images)
            # A head crop downscaled to the output size loses the facial detail the swap copies.
            ref_image_size = "max"
    elif mode == "continue" and ref_images:
        ref_role = "face"
        ref_image_size = ref_image_size or "max"
        mode = "face_continue"
    elif mode == "continue" and bool(body.audio_continuity):
        # Ref2VA accepts an explicit <Audio 1> reference; plain FL2VA continue does not.
        mode = "audio_continue"

    await _free_llm_for_production()
    if body.fast_preview and not detect_h3_tae(COMFY_ROOT):
        raise HTTPException(
            400,
            "H3 TAE model not found: app/models/vae_approx/taeh3.safetensors",
        )
    if continue_aspect:
        body.aspect = continue_aspect
    swap_role = (body.v2v_role or "").strip().lower() if mode == "v2v" else ""
    if swap_role in ("face_swap", "swap") and ref_videos:
        source = _existing_ref_video_path(ref_videos[0])
        if source is not None:
            body.aspect = await _aspect_locked_to_source(source, swap_role)
    w, h = resolve_size(body.aspect, body.quality)
    seed = body.seed if body.seed >= 0 else int(time.time() * 1000) % (2**53)
    steps = body.steps if body.steps and body.steps > 0 else 20
    sampler = body.sampler or "res_multistep"
    scheduler = body.scheduler or "simple"
    audio_reference = bool(body.scene_audio_file and body.scene_audio_mode in ("reference", "performance"))
    _with_motion_swap_source_lock(body, mode)
    lora_src, graph = _lora_src_for_shot(body, cinema_bound, "ref" if audio_reference else mode)
    steps, sampler, scheduler = _with_lora_preset(
        lora_src, steps, sampler, scheduler, graph=graph
    )
    purpose = (body.purpose or "").strip() or None
    silent = bool(body.silent_audio)
    if body.scene_audio_file:
        silent = body.scene_audio_mode in ("original", "performance")
    prompt_txt = cinema_bound["prompt"] if cinema_bound.get("hits") else body.prompt
    lora_applied = _lora_fields(lora_src)
    background_picture = 0
    background_name = ""
    if mode == "v2v":
        raw_background = str(body.background_image or "").strip()
        background_name = Path(raw_background).name
        if raw_background and background_name != raw_background:
            raise HTTPException(400, "Background image name is invalid")
        if background_name and not any((folder / background_name).is_file() for folder in (COMFY_INPUT, REFS)):
            raise HTTPException(400, "Background image not found; upload the image again")
    if mode == "face":
        prompt_txt = enhance_ref_prompt(
            prompt_txt, n_images=len(ref_images), role="face"
        )
    elif mode in ("ref", "v2v"):
        v2v_role = (body.v2v_role or "").strip().lower() if mode == "v2v" else ""
        swap = v2v_role in ("swap", "face_swap")
        if not swap:
            prompt_txt = enhance_ref_prompt(
                prompt_txt,
                n_images=len(ref_images),
                role=("asset_new" if mode == "ref" and reference_plan and reference_plan["hits"] else
                      "face" if mode == "v2v" and ref_images and not (reference_plan and reference_plan["hits"]) else "general"),
            )
        if mode == "v2v" and background_name:
            if len(ref_images) >= 9:
                raise HTTPException(400, "At most 9 reference images")
            ref_images = list(ref_images) + [background_name]
            background_picture = len(ref_images)
            ref_image_size = "max"
        if ref_videos:
            multi_bindings = parsed_bindings if len(parsed_bindings) >= 2 else None
            prompt_txt = enhance_video_ref_prompt(
                prompt_txt,
                n_videos=len(ref_videos),
                role=v2v_role if swap else "motion",
                n_images=len(ref_images),
                face_target=_face_lock_target(body.face_lock) if v2v_role in ("face_swap", "swap") and not multi_bindings else "",
                swap_bindings=multi_bindings,
                background_picture=background_picture,
            )
    # face_continue: enhance at run time (needs last-frame picture count)
    # Silent → lock; otherwise upgrade bare [English] lines to <d>…</d>
    prompt_txt = apply_audio_policy(
        prompt_txt,
        {
            "purpose": "short_film" if audio_reference else purpose or ("music_video" if silent else "short_film"),
            "silentAudio": silent,
        },
    )
    prompt_txt = apply_selected_triggers(
        prompt_txt, lora_id=lora_applied.get("lora_id") or "",
        file=lora_applied.get("lora_name") or "",
    )
    continuum_data = {}
    if body.continuation_method not in ('standard','continuum'):
        raise HTTPException(400, 'Unknown continuation method')
    if body.continuation_method == 'continuum':
        follow_video = bool(body.continuum_video_follow and mode == "v2v" and len(ref_videos) == 1
                            and not continue_from)
        if follow_video and ref_images:
            prompt_txt = continuum.align_reference_labels(prompt_txt, ref_images, ref_images)
        if body.duration < 4 or body.duration > 15 or (ref_videos and not follow_video):
            raise HTTPException(400, 'Continuum supports 4–15 second chunks; external media is not supported in this first integration')
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                # Full /object_info is several megabytes and can exceed a short timeout after a cancel.
                response = await client.get(f"{COMFY_URL}/object_info/{continuum.SAMPLER}")
                info = response.json() if response.is_success else {}
        except httpx.HTTPError as exc:
            raise HTTPException(503, "ComfyUI did not answer the Continuum check; try Generate again") from exc
        if continuum.SAMPLER not in info:
            raise HTTPException(409, 'Continuum is not loaded; finish the queue and restart Studio/ComfyUI')
        if body.scene_audio_file:
            if body.scene_audio_mode != 'reference' or continue_from:
                raise HTTPException(400, 'Driving song audio requires a new Continuum take in reference mode')
            optional = info[continuum.SAMPLER].get('input', {}).get('optional', {})
            if 'driving_audio' not in optional or 'audio_vae' not in optional:
                raise HTTPException(409, 'Installed Continuum does not support Driving Audio')
        parent = _clip_record(continue_from) if continue_from else None
        if parent and (parent.get('scene_audio_file') or parent.get('continuum_driving_audio')):
            raise HTTPException(409, 'Song-guided Continuum needs a new scene with its next song interval; the original take is preserved')
        native_parent = bool(parent and parent.get('continuation_state_key'))
        if continue_from and not (parent and (parent.get('continuum_run') or native_parent)):
            raise HTTPException(409, 'Source clip has no Continuum run record')
        if parent and continuum.has_spectrum(parent.get('continuum_base_graph') or {}):
            raise HTTPException(409, 'This Continuum video was rendered with Spectrum on, so its sections were not saved and it cannot be extended with Continuum. '
                                     'Continue it with Continuum off (standard continuation), or turn Spectrum off in Settings before making Continuum videos you want to extend. The original is preserved.')
        previous = list(parent.get('continuum_prompts') or []) if parent and not native_parent else []
        context = parent.get('continuum_context', '') if parent else body.continuum_context
        continuity_mode = parent.get('continuum_continuity', 'balanced') if parent else body.continuum_continuity
        if continuity_mode not in ('balanced', 'strong'):
            raise HTTPException(400, 'Unknown Continuum continuity preset')
        new_prompts = body.continuum_segment_prompts
        if new_prompts is None:
            new_prompts = [prompt_txt] * body.continuum_chunks
        try:
            prompts = continuum.extend_prompts(previous, new_prompts, context)
        except ValueError as error:
            raise HTTPException(400, str(error))
        continuum_data = {'continuum_run':parent['continuum_run'] if parent and not native_parent else 'studio_' + uuid.uuid4().hex,
                          'continuum_prompts':prompts, 'continuum_chunk_seconds':body.duration,
                          'continuum_resume':bool(parent and not native_parent),
                          'continuum_context':context, 'continuum_continuity':continuity_mode,
                          'continuum_extendable':bool(body.continuum_extendable),
                          'continuum_prefix_chunks':len(previous)}
        if body.continuum_predecode_unload:
            if 'VRAM_Debug' not in info:
                raise HTTPException(409, 'Pre-VAE unload requires the KJNodes VRAM_Debug node')
            if native_parent:
                raise HTTPException(409, 'Pre-VAE unload is available for full Continuum runs')
            continuum_data['continuum_predecode_unload'] = True
        if follow_video:
            continuum_data['continuum_ref_video'] = ref_videos[0]
            optional = info.get(continuum.SAMPLER, {}).get("input", {}).get("optional", {})
            audio_fields = _motion_continuum_audio(
                body._motion_driving_audio, body._motion_original_audio,
                "driving_audio" in optional and "audio_vae" in optional)
            if audio_fields.get("continuum_driving_audio"):
                silent = False
            continuum_data.update(audio_fields)
        if parent:
            continuum_data.update({key:parent[key] for key in (
                'continuum_base_graph','continuum_model_link','continuum_sigma_link') if key in parent})
            body.duration = int(parent.get('continuum_chunk_seconds') or parent['duration'])
            silent = bool(parent.get('silent_audio'))
            body.aspect = parent.get('aspect') or body.aspect
            body.quality = parent.get('quality') or body.quality
            steps = int(parent['steps'])
            sampler = parent['sampler']
            scheduler = parent['scheduler']
            continuum_data['continuum_chunk_seconds'] = body.duration
            continuum_data['continuum_reference_size'] = parent.get('continuum_reference_size') or 'Match Output'
            continuum_data['h3_models'] = parent['h3_models']
            continuum_data['reference_manifest'] = parent.get('reference_manifest')
            lora_applied = {key: parent.get(key) for key in ('lora_name', 'lora_strength', 'lora_strengths')}
            for key,value in (("seed",parent['seed']), ("width",parent['width']), ("height",parent['height'])):
                if key == 'seed': seed=value
                elif key == 'width': w=value
                else: h=value
            first_frame=None if native_parent else parent.get('first_frame_name')
            ref_images=list(parent.get('ref_images') or [])
            # Rebuild per-chunk refs: keep prior chunk assignments, plan only the new sections.
            old_assign = parent.get('continuum_ref_assignments') or {
                name: list(range(1, len(previous) + 1)) for name in ref_images
            }
            section_bound = []
            for chunk_i in range(1, len(previous) + 1):
                section_bound.append({
                    "ref_images": [name for name in ref_images if chunk_i in (old_assign.get(name) or [])]
                })
            for seg in new_prompts:
                try:
                    seg_plan = _asset_plan(
                        seg, _scene_asset_bindings(body), cinema.load(), [],
                        film_id=body.asset_film_id, shot={"text": seg},
                    )
                except HTTPException:
                    seg_plan = {"ref_images": list(ref_images)}
                section_bound.append(seg_plan)
            try:
                take_refs, ref_assignments = continuum.reference_plan(section_bound)
            except ValueError as error:
                raise HTTPException(400, str(error)) from error
            ref_images = take_refs
            continuum_data['continuum_ref_assignments'] = ref_assignments
            continuum_data['reference_selection'] = {
                "per_chunk": [
                    {"chunk": i + 1, "ref_images": list(b.get("ref_images") or [])}
                    for i, b in enumerate(section_bound)
                ],
                "take_refs": take_refs,
            }
            rows_by_file = {
                r["file"]: r
                for b in section_bound if isinstance(b, dict)
                for r in (b.get("rows") or [])
                if r.get("file")
            }
            continuum_data['reference_manifest'] = [
                rows_by_file.get(f, {"file": f}) for f in take_refs
            ] or continuum_data.get('reference_manifest')
        elif not follow_video:
            # New Continuum take: plan each section independently (do not broadcast all angles).
            section_bound = []
            for seg in new_prompts:
                section_bound.append(_asset_plan(
                    seg, _scene_asset_bindings(body), cinema.load(), body.ref_images or [],
                    film_id=body.asset_film_id, shot={"text": seg},
                ))
            try:
                take_refs, ref_assignments = continuum.reference_plan(section_bound)
            except ValueError as error:
                raise HTTPException(400, str(error)) from error
            ref_images = take_refs
            continuum_data['continuum_ref_assignments'] = ref_assignments
            continuum_data['reference_selection'] = {
                "per_chunk": [
                    {
                        "chunk": i + 1,
                        "ref_images": list(b.get("ref_images") or []),
                        "reasons": b.get("selection_reasons") or [],
                    }
                    for i, b in enumerate(section_bound)
                ],
                "take_refs": take_refs,
            }
            rows_by_file = {
                r["file"]: r
                for b in section_bound
                for r in (b.get("rows") or [])
                if r.get("file")
            }
            continuum_data['reference_manifest'] = [rows_by_file.get(f, {"file": f}) for f in take_refs] or None
            if reference_plan is not None:
                reference_plan = {
                    **reference_plan,
                    "ref_images": take_refs,
                    "rows": continuum_data['reference_manifest'] or reference_plan.get("rows") or [],
                    "reference_selection": continuum_data['reference_selection'],
                }
        mode='continuum'
    job = {
        "id": str(uuid.uuid4()),
        "status": "queued",
        "prompt": prompt_txt,
        "duration": body.duration,
        "aspect": body.aspect,
        "quality": normalize_quality(body.quality),
        "width": w,
        "height": h,
        "seed": seed,
        "steps": steps,
        "sampler": sampler,
        "scheduler": scheduler,
        "refmod_enabled": h3_enhancements.settings()["refmod_enabled"],
        "continue_from": continue_from,
        "first_frame_name": first_frame,
        "last_frame_name": last_frame,
        "ref_images": ref_images,
        "reference_manifest": continuum_data.get("reference_manifest") or (
            reference_plan["rows"] if reference_plan and (
                (body.v2v_role or "").strip().lower() != "face_swap" or reference_plan["hits"]
            ) else None
        ),
        "reference_selection": continuum_data.get("reference_selection") or (
            (reference_plan or {}).get("reference_selection") if reference_plan else None
        ),
        "selection_reasons": (reference_plan or {}).get("selection_reasons") if reference_plan else None,
        "reference_budget": (reference_plan or {}).get("budget") if reference_plan else None,
        "ref_videos": ref_videos,
        "scene_audio_file": body.scene_audio_file,
        "music_video": body.music_video.model_dump() if body.music_video else None,
        "scene_audio_mode": body.scene_audio_mode if body.scene_audio_file else None,
        "include_video_audio": bool(body.include_video_audio),
        "audio_continuity": bool(body.audio_continuity),
        "ref_image_size": ref_image_size,
        "ref_role": ref_role,
        "v2v_role": ((body.v2v_role or "").strip().lower() or None) if mode == "v2v" or ref_videos and mode == "continuum" else None,
        "swap_bindings": parsed_bindings or None,
        "face_lock": _face_lock_target(body.face_lock) or None,
        "background_image": background_name or None,
        "background_picture": background_picture or None,
        "progress": 0,
        "progress_label": "queued",
        "error": None,
        "output": None,
        "created_at": time.time(),
        "mode": mode,
        "silent_audio": silent,
        "purpose": purpose,
        "sage_attention": _sage_mode(body),
        "lane": "director" if (body.lane or "").strip().lower() == "director" else (
            "game" if (body.lane or "").strip().lower() == "game" else (
                "motion" if mode in MOTION_MODES or (body.lane or "").strip().lower() == "motion" else "scene")),
        "prompt_rewritten": bool(body.prompt_rewriter_enabled),
        "h3_models": h3_models.resolve("ref2va" if audio_reference or (mode == 'continuum' and (ref_images or ref_videos)) else h3_models.graph_for_mode(mode)),
        "post_pass": _normalize_post_pass(getattr(body, "post_pass", None)),
        "local_quality_version": local_quality.VERSION,
        "fast_preview": bool(body.fast_preview),
        "sheet_job": bool(getattr(body, "sheet_job", False)),
        "sheet_spectrum_full": bool(body.sheet_job and body.sheet_spectrum_full),
        **continuum_data,
        **lora_applied,
    }
    async with _lock:
        _jobs.append(job)
        _save_jobs()
    slog.info_job(
        job,
        "generate queued",
        size=f"{w}x{h}",
        silent=silent,
        refs=len(ref_images),
        videos=len(ref_videos),
    )
    return job


_FACE_LOCK_WORDS = re.compile(r"^[A-Za-z0-9 ,.'/-]+$")
FACE_LOCKS = DATA / "face_locks"


def _face_lock_target(value: Optional[str]) -> str:
    text = " ".join(str(value or "").split())
    if not text or len(text) > 80 or not _FACE_LOCK_WORDS.fullmatch(text):
        return ""
    return text


class FaceLockBody(BaseModel):
    video: str = Field(..., min_length=1, max_length=240)


@app.post("/api/face-lock/scan")
async def face_lock_scan(body: FaceLockBody):
    """Find the distinct faces in a Motion reference so FaceSwap can lock one of them."""
    source = _ref_video_path(body.video)
    stamp = hashlib.sha256(f"{source}:{source.stat().st_mtime_ns}:{source.stat().st_size}:face-lock-v3".encode()).hexdigest()[:16]
    folder = FACE_LOCKS / stamp
    meta_path = folder / "meta.json"
    if meta_path.is_file():
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    found = await asyncio.to_thread(face_crop.scan_video_faces, source, DATA / "models", folder)
    payload = {
        "video": Path(body.video).name,
        "faces": [{**face, "url": f"/api/face-lock/{stamp}/{face['file']}"} for face in found],
    }
    folder.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(payload), encoding="utf-8")
    return payload


@app.get("/api/face-lock/{stamp}/{filename}")
async def face_lock_preview(stamp: str, filename: str):
    if not re.fullmatch(r"[a-f0-9]{16}", stamp) or not re.fullmatch(r"f\d+\.jpg", filename):
        raise HTTPException(404, "no face")
    path = FACE_LOCKS / stamp / filename
    if not path.is_file():
        raise HTTPException(404, "no face")
    return FileResponse(path, media_type="image/jpeg")


async def _face_swap_reference(name: str) -> str:
    """Head crop of a reference still, so the swap takes the face and not the still's scene."""
    safe = Path(str(name or "")).name
    if safe.endswith("_face.png"):
        return name
    source = next((folder / safe for folder in (COMFY_INPUT, REFS) if safe and (folder / safe).is_file()), None)
    if source is None:
        return name
    out = REFS / f"{Path(safe).stem}_face.png"
    try:
        if not out.is_file():
            if not await asyncio.to_thread(face_crop.crop_main_face, source, out, DATA / "models"):
                return name
        return await comfy.upload_image(out, out.name)
    except Exception as e:
        slog.warn("face swap crop skipped", err=e)
        return name


def _existing_ref_video_path(name: str) -> Optional[Path]:
    safe = Path(str(name or "")).name
    for folder in (COMFY_INPUT, REF_VIDEOS):
        if safe and (folder / safe).is_file():
            return folder / safe
    return None


def _ref_video_path(name: str) -> Path:
    source = _existing_ref_video_path(name)
    if source is None:
        raise HTTPException(400, "Motion reference video not found; upload the video again")
    return source


async def _aspect_locked_to_source(source: Path, role: str) -> str:
    label = "FaceSwap" if role == "face_swap" else "Character Swap"
    try:
        source_info = await asyncio.to_thread(video_labels.probe, source)
        width = float(source_info["width"])
        height = float(source_info["height"])
        if width <= 0 or height <= 0:
            raise ValueError("empty size")
        ratio = width / height
    except (OSError, RuntimeError, ValueError, KeyError, ZeroDivisionError, TypeError) as exc:
        raise HTTPException(400, f"Could not read the source video dimensions for {label}") from exc
    return min(ASPECT_PRESETS, key=lambda key: abs(math.log(ratio / (
        ASPECT_PRESETS[key][0] / ASPECT_PRESETS[key][1]
    ))))


@app.post("/api/motion-transfer/long")
async def motion_transfer_long(body: MotionTransferLongBody):
    """Queue Motion Transfer for the whole reference video, one short part at a time.

    Part N follows slice N of the reference and starts on part N-1's boundary
    frame; when the last part finishes the parts are joined into one clip.
    """
    if not body.ref_videos:
        raise HTTPException(400, "Upload a motion reference video for Motion Transfer")
    if len(body.ref_videos) > 1:
        raise HTTPException(400, "Full-length Motion Transfer works with a single motion video")
    source = _ref_video_path(body.ref_videos[0])
    seconds = await asyncio.to_thread(motion_long.probe_seconds, source)
    if not motion_long.MIN_SECONDS - 0.05 <= seconds <= motion_long.MAX_SECONDS + 0.5:
        raise HTTPException(400, f"Motion video is {seconds:.1f} s — it must be 4–60 s")
    swap_role = (body.v2v_role or "").strip().lower()
    if swap_role in ("face_swap", "swap"):
        body = body.model_copy(update={"aspect": await _aspect_locked_to_source(source, swap_role)})
    if body.join_method not in ("parts", "continuum"):
        raise HTTPException(400, "Unknown Motion Transfer join method")
    try:
        segment = motion_long.segment_choice(body.segment_seconds)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    # More than one part is one Continuum run: each 5 s section keeps the previous
    # section's frames, so the join is not a hard cut.
    windows = motion_long.plan_windows(min(seconds, motion_long.MAX_SECONDS), segment)
    if len(windows) > 1 or body.join_method == "continuum":
        body = body.model_copy(update={"segment_seconds": segment, "join_method": "continuum"})
        return await _motion_transfer_continuum(body, source, seconds)
    long_id = f"mlong-{uuid.uuid4().hex[:10]}"
    slices = []
    try:
        for index, window in enumerate(windows, start=1):
            local = REF_VIDEOS / f"{long_id}_{index}.mp4"
            await asyncio.to_thread(motion_long.slice_reference, source, local,
                                    window["ref_start"], window["ref_seconds"])
            slices.append(await comfy.upload_video(local, local.name))
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc
    seed = body.seed if body.seed >= 0 else int(time.time() * 1000) % (2**53)
    prompts = motion_long.part_prompts(body.prompt, body.beats, windows)
    created = []
    for index, (window, name) in enumerate(zip(windows, slices)):
        part = body.model_copy(deep=True)
        part.prompt = prompts[index]
        part.mode = "v2v"
        part.continuation_method = "standard"
        part.ref_videos = [name]
        part.duration = window["duration"]
        part.seed = seed
        part.continue_from_job_id = None
        job = await generate(part)
        # generate() clears continuation for v2v; link the part before the worker can reach it.
        record = next((j for j in _jobs if j.get("id") == job["id"]), job)
        record.update(
            motion_long_id=long_id, motion_long_index=index + 1, motion_long_total=len(windows),
            motion_long_window=window, motion_long_source=str(source), motion_long_seconds=seconds,
            motion_long_original_audio=bool(body.include_video_audio),
            motion_long_prompt=body.prompt, motion_long_beats=body.beats or None,
            batch_id=long_id, batch_index=index + 1, batch_total=len(windows),
        )
        if created:
            previous = windows[index - 1]
            record["continue_from"] = created[-1]["id"]
            record["motion_long_guide_frame"] = previous["skip"] + previous["frames"] - 1
        created.append(record)
    async with _lock:
        _save_jobs()
    slog.info("motion long queued", id=long_id, seconds=round(seconds, 2), parts=len(created))
    return {**created[0], "jobs": created, "count": len(created),
            "motion_long_id": long_id, "seconds": seconds}


def _motion_continuum_audio(driving: Optional[str], original: Optional[str], supported: bool) -> dict:
    """Prefer the soundtrack as Continuum driving audio.

    A later paste plays the file at 1x across H3's longer frame grid, so the
    mouth walks ahead of the voice. The raw file is only the fallback.
    """
    if driving and supported:
        return {"continuum_driving_audio": driving}
    if original:
        return {"motion_original_audio": original}
    return {}


async def _motion_transfer_continuum(body: MotionTransferLongBody, source: Path, seconds: float) -> dict:
    """Experimental: one Continuum run follows the reference video chunk by chunk.

    Each chunk sees its own interval of the source and the previous chunk's last
    frames as context, instead of a single boundary still.
    """
    try:
        chunk = motion_long.segment_choice(body.segment_seconds)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    # Any length, not only 15 s: enough 5 s sections to keep the whole video.
    covered = min(seconds, motion_long.MAX_SECONDS)
    chunks = motion_long.cover_chunks(covered, chunk)
    local = REF_VIDEOS / f"mcont-{uuid.uuid4().hex[:10]}.mp4"
    try:
        await asyncio.to_thread(motion_long.slice_reference, source, local, 0.0, covered)
        name = await comfy.upload_video(local, local.name)
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc
    run = body.model_copy(deep=True)
    if body.beats:
        # One native run reads one prompt list; keep the timed actions in order inside it.
        run.prompt = motion_long.part_prompts(
            body.prompt, body.beats, [{"start_frame": 0, "frames": chunks * chunk * motion_long.FPS}])[0]
    run.mode = "v2v"
    run.ref_videos = [name]
    run.duration = chunk
    run.continuation_method = "continuum"
    run.continuum_chunks = chunks
    run.continuum_segment_prompts = None
    run.continuum_video_follow = True
    if chunks > 1:
        # The next piece opens on the swapped tail of the piece before it.
        # 22 frames is about 0.9 s, so the third piece re-locks and hitches.
        # 39 frames keeps about 1.6 s of that swapped scene. Each piece stays 5 s.
        run.continuum_continuity = "strong"
        seam = ("The sections are one continuous shot. Cross each section boundary with the same "
                "motion, camera, identity and lighting, and no cut, fade or jump.")
        if seam not in run.prompt:
            run.prompt = f"{run.prompt.rstrip()}\n\n{seam}"
    if body.include_video_audio:
        # Use the job-owned snapshot; removing the uploaded source must not break final audio mux.
        run._motion_original_audio = local.name
        if local.is_file() and await asyncio.to_thread(motion_long.has_audio, local):
            wav = REF_AUDIOS / f"{local.stem}-drive.wav"
            try:
                await asyncio.to_thread(extract_audio, local, wav)
                run._motion_driving_audio = await comfy.upload_audio(wav, wav.name)
            except (OSError, RuntimeError) as exc:
                slog.warn("motion driving audio unavailable", err=exc)
    run.continue_from_job_id = None
    run.lane = "motion"
    job = await generate(run)
    slog.info("motion continuum queued", id=job["id"], seconds=round(seconds, 2), chunks=chunks)
    return {**job, "jobs": [job], "count": 1, "seconds": seconds, "join_method": "continuum"}


_motion_long_locks: dict[str, asyncio.Lock] = {}


def _motion_long_parts(long_id: str) -> list[dict]:
    return sorted((j for j in _jobs if j.get("motion_long_id") == long_id and j.get("mode") != "motion_long"),
                  key=lambda j: int(j.get("motion_long_index") or 0))


def _set_motion_long_merge(long_id: str, state: Optional[str], error: str = "") -> None:
    """Join state lives on every part, so the grouped card reads it from whichever part it has."""
    for job in _motion_long_parts(long_id):
        if state:
            job["motion_long_merge"] = state
        else:
            job.pop("motion_long_merge", None)
        if error:
            job["motion_long_error"] = error
        else:
            job.pop("motion_long_error", None)


def _recover_motion_flags(jobs: list[dict]) -> None:
    """A restart cuts in-flight requests short; their flags must not block a retry."""
    for job in jobs:
        job.pop("sketch_animating", None)
        if job.get("motion_long_merge") == "running":
            job["motion_long_merge"] = "error"
            job["motion_long_error"] = "Studio restarted; try joining again"


async def _assemble_motion_long(long_id: str) -> Optional[dict]:
    # One join per long job: a retry click during an automatic join waits and gets the same clip.
    async with _motion_long_locks.setdefault(long_id, asyncio.Lock()):
        return await _assemble_motion_long_locked(long_id)


async def _assemble_motion_long_locked(long_id: str) -> Optional[dict]:
    parts = _motion_long_parts(long_id)
    if not parts or len(parts) != int(parts[0].get("motion_long_total") or 0):
        return None
    if any(j.get("status") != "done" for j in parts):
        return None
    existing = next((j for j in _jobs if j.get("mode") == "motion_long" and j.get("motion_long_id") == long_id), None)
    if existing:
        return existing
    _set_motion_long_merge(long_id, "running")
    _save_jobs()
    first = parts[0]
    source = Path(first.get("motion_long_source") or "")
    final_id = str(uuid.uuid4())
    out = CLIPS / f"{final_id}.mp4"
    try:
        paths = [await _ensure_job_video(j) for j in parts]
        await asyncio.to_thread(
            motion_long.assemble,
            [(path, int(j["motion_long_window"]["skip"]), int(j["motion_long_window"]["frames"]))
             for path, j in zip(paths, parts)],
            out,
            source if first.get("motion_long_original_audio") else None,
        )
    except Exception as exc:
        _set_motion_long_merge(long_id, "error", str(exc)[-400:])
        _save_jobs()
        raise
    _set_motion_long_merge(long_id, "done")
    frames = sum(int(j["motion_long_window"]["frames"]) for j in parts)
    final = {key: first.get(key) for key in (
        "prompt", "aspect", "quality", "width", "height", "seed", "steps", "sampler", "scheduler",
        "lora_name", "lora_strength", "lora_strengths", "effective_lora_name", "effective_lora_strength",
        "effective_spectrum", "h3_models", "ref_images", "silent_audio", "purpose", "lane", "v2v_role",
        "swap_bindings", "face_lock")}
    final.update(
        id=final_id, mode="motion_long", status="done", progress=100, progress_label="done",
        duration=max(1, round(frames / motion_long.FPS)), video_seconds=frames / motion_long.FPS,
        created_at=first.get("created_at"), started_at=first.get("started_at"), done_at=time.time(),
        local_path=str(out),
        output={"filename": out.name, "subfolder": "", "type": "studio", "url": f"/api/clips/{final_id}/video"},
        motion_long_id=long_id, motion_long_parts=[j["id"] for j in parts],
        motion_long_seconds=first.get("motion_long_seconds"),
        motion_reproduction_parts=[
            {"id": part["id"], "status": "done",
             "reproduction_snapshot": part.get("reproduction_snapshot") or shot_reproduce.snapshot(part)}
            for part in parts
        ],
    )
    if first.get("reproduce_clip_of"):
        final["reproduce_of"] = first["reproduce_clip_of"]
    if first.get("motion_long_prompt"):
        final["prompt"] = first["motion_long_prompt"]
        final["motion_long_beats"] = first.get("motion_long_beats")
    final["download_name"] = video_download_name(final, item_id=final_id)
    async with _lock:
        _jobs.append(final)
        _save_jobs()
    try:
        await _prepare_last_frame(final, upload=False)
    except Exception as e:
        final["last_frame_error"] = str(e)[-300:]
    _archive_job_to_gallery(final)
    slog.info("motion long joined", id=long_id, parts=len(parts), seconds=round(frames / motion_long.FPS, 2))
    return final


async def _maybe_finish_motion_long(job: dict) -> None:
    long_id = job.get("motion_long_id")
    if not long_id or job.get("mode") == "motion_long":
        return
    try:
        final = await _assemble_motion_long(long_id)
    except Exception as e:
        slog.warn_job(job, "motion long join failed", err=e)
        return
    if final:
        await _notify_job(final, "done")


@app.post("/api/motion-transfer/long/{long_id}/assemble")
async def motion_transfer_long_assemble(long_id: str):
    """Retry joining a finished full-length Motion Transfer (e.g. after a restart)."""
    try:
        final = await _assemble_motion_long(long_id)
    except Exception as e:
        raise HTTPException(500, str(e)[-400:]) from e
    if not final:
        raise HTTPException(409, "Cannot join before all parts finish")
    return final


@app.post("/api/motion-transfer/long/{long_id}/resume")
async def motion_transfer_long_resume(long_id: str):
    """Re-queue the failed part and the parts after it; finished parts are never rendered again."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    async with _lock:
        parts = _motion_long_parts(long_id)
        if not parts:
            raise HTTPException(404, "Long Motion job not found")
        if any(j.get("status") in ("queued", "running") for j in parts):
            raise HTTPException(409, "The parts are already queued or rendering")
        failed = [j for j in parts if j.get("status") in ("error", "cancelled")]
        if not failed:
            raise HTTPException(409, "There is no failed part to resume")
        for job in failed:
            _reset_job_for_retry(job)
        _set_motion_long_merge(long_id, None)
        _save_jobs()
    await _free_llm_for_production()
    return {"count": len(failed), "ids": [j["id"] for j in failed]}


def _make_native_continue(job: dict, duration: int) -> None:
    """Turn a last-frame Continue into a one-section Continuum job (same shape as
    Director chains). At run time it resumes from the parent's latent tail when one
    was saved, otherwise Continuum's own last-frame handoff is used."""
    section_refs = list(job.get("ref_images") or [])
    try:
        refs, _ = continuum.reference_plan([{"ref_images": section_refs}])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    text = continuum.align_reference_labels(job["prompt"], section_refs, refs) if refs else job["prompt"]
    job.update(
        mode="continuum", prompt=text, script=text, ref_images=refs,
        ref_image_size=None, ref_role=None,
        continuum_run="studio_" + uuid.uuid4().hex, continuum_prompts=[text],
        continuum_chunk_seconds=duration, continuum_ref_assignments=None,
        continuum_reference_size="Match Output",
        h3_models=h3_models.resolve("ref2va" if refs else "fl2va"),
        continuity_method="last_frame_handoff", native_context_chunks=1,
        planned_duration=duration, chain_normalize=True,
    )
    if not refs:
        job.pop("reference_manifest", None)


@app.post("/api/batch")
async def batch(body: BatchBody):
    if body.duration not in ALLOWED_DURATIONS:
        raise HTTPException(400, f"duration must be one of {ALLOWED_DURATIONS}")
    if str(body.quality) not in QUALITY_SHORT_EDGE:
        raise HTTPException(400, "quality must be 352, 480, 608, 736, 768, or 1088 (aliases: 720, 1080)")
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    await _free_llm_for_production()
    purpose = (body.purpose or "").strip() or None
    lora_bits = _lora_fields(body)
    silent = bool(body.silent_audio) or bool(body.music_id)
    prompts = [cinema.resolve_cinematic_viewpoint(p.strip()) for p in body.prompts if p.strip()]
    if not prompts:
        raise HTTPException(400, "no prompt")
    if body.prompt_rewriter_enabled:
        rewritten_prompts = []
        for i, p in enumerate(prompts):
            rp = await _rewrite_scene_text(
                p,
                enabled=True,
                context=f"batch shot {i + 1}/{len(prompts)}",
                require=True,
            )
            rewritten_prompts.append(cinema.resolve_cinematic_viewpoint((rp or p).strip() or p))
        prompts = rewritten_prompts
    prompts = [chroma_backdrop.apply(p, getattr(body, "backdrop", None)) for p in prompts]
    shot_modes = [str(m or "").strip().lower() for m in (body.modes or [])]
    use_per_shot = bool(shot_modes)
    # Global chain tip = optional; within-batch chain = shots 2+ continue from shot 1…N-1
    intra_batch = len(prompts) > 1
    append_global = bool(body.link_continue) and bool(body.append_to_chain)
    tip = _chain_tip() if append_global else None
    chain_next = intra_batch or append_global
    if body.continue_from_job_id:
        tip = _clip_record(body.continue_from_job_id)
        if not tip or tip.get("status") not in ("queued", "running", "done"):
            raise HTTPException(400, "The selected previous scene clip was not found")
        first_mode = shot_modes[0] if shot_modes else ""
        # Single-shot continue OR multi-shot batch whose first scene is Continue
        # (e.g. chapter produce chaining from the previous chapter's last frame).
        if use_per_shot and first_mode in ("continue", "devam", "i2v", "last_frame"):
            pass
        elif len(prompts) != 1 or not use_per_shot or first_mode != "continue":
            raise HTTPException(400, "A previous clip can only be used in a continue scene")
    elif use_per_shot:
        # Mixed New Video / Continue: do not auto-continue from the global chain tip
        tip = None
        append_global = False
        chain_next = True
    if body.parent_job_ids is not None and len(body.parent_job_ids) != len(prompts):
        raise HTTPException(400, "The previous clip list does not match the number of shots")
    for parent_id in body.parent_job_ids or []:
        if parent_id:
            source = _clip_record(parent_id)
            if not source or source.get("status") not in ("queued", "running", "done"):
                raise HTTPException(400, "The selected previous clip was not found or failed")
    policy = {
        "purpose": purpose or ("music_video" if silent else "short_film"),
        "silentAudio": silent,
    }
    prompts = [apply_audio_policy(p, policy) for p in prompts]
    w, h = resolve_size(body.aspect, body.quality)
    steps = body.steps if body.steps and body.steps > 0 else 20
    sampler = body.sampler or "res_multistep"
    scheduler = body.scheduler or "simple"
    base_steps, base_sampler, base_scheduler = steps, sampler, scheduler
    # Face lock: for mixed New/Continue batches, bind portraits per shot only.
    # Preloading every cast still into face_refs makes each Continue fight the
    # previous last frame (especially after a mid-chapter New hard cut).
    face_refs: list[str] = []
    face_sz = "max"
    if body.face_lock and not use_per_shot:
        if body.ref_images and (body.ref_role or "face") == "face":
            face_refs = [str(x) for x in body.ref_images if x][:9]
            face_sz = body.ref_image_size or "max"
        else:
            inh, inh_sz = _lookup_face_lock(tip["id"] if tip else None)
            if inh:
                face_refs = inh
                face_sz = inh_sz or "max"
    created = []
    parent: Optional[str] = tip["id"] if tip else None
    start_from_tip = bool(parent)
    lib = cinema.load()
    if body.shot_bindings is not None and len(body.shot_bindings) != len(prompts):
        raise HTTPException(400, "The asset selection list does not match the number of shots")
    if body.first_frame_names is not None and len(body.first_frame_names) != len(prompts):
        raise HTTPException(400, "The start frame list does not match the number of shots")
    frame_names = list(body.first_frame_names or [None] * len(prompts))
    for frame in frame_names:
        if frame and (Path(frame).name != frame or not ((REFS / frame).is_file() or (COMFY_INPUT / frame).is_file())):
            raise HTTPException(400, "Start frame not found: " + frame)
    plans = [_asset_plan(text,
        body.shot_bindings[i] if body.shot_bindings is not None else _scene_asset_bindings(body),
        lib, body.ref_images or [],
        continuation=bool(frame_names[i]) or (shot_modes[i] in ("continue", "devam", "i2v", "last_frame") if i < len(shot_modes) else bool(i or tip)),
        film_id=body.asset_film_id) for i, text in enumerate(prompts)]
    native_chain = False
    if getattr(body, "native_continue", False) and 4 <= body.duration <= 15:
        caps = await workflow_capabilities()
        native_chain = bool(caps.get("native_tail_ready") and caps.get("continuum_ready"))
    async with _lock:
        for i, text in enumerate(prompts):
            seed = body.seed if body.seed >= 0 else (int(time.time() * 1000) + i) % (2**53)
            want_continue = False
            if use_per_shot:
                m = shot_modes[i] if i < len(shot_modes) else "t2v"
                want_continue = m in ("continue", "devam", "i2v", "last_frame")
            elif intra_batch and i > 0:
                want_continue = True
            elif append_global and i == 0 and start_from_tip:
                want_continue = True
            explicit_parent = (body.parent_job_ids or [])[i] if i < len(body.parent_job_ids or []) else None
            if explicit_parent and want_continue:
                parent = explicit_parent
            if want_continue and not parent:
                raise HTTPException(400, "Continue needs a previous clip; it was not converted into a new video")
            if want_continue:
                if parent:
                    cont_from = parent
                    mode = "face_continue" if face_refs else "continue"
                else:
                    cont_from = None
                    mode = "face" if face_refs else "t2v"
            else:
                # New video: hard cut. Scene may change. Do not carry the
                # previous clip's last frame or its continuation refs.
                cont_from = None
                parent = None
                face_refs = []
                mode = "t2v"
            bound = plans[i]
            shot_text = bound["prompt"]
            shot_refs = bound["ref_images"]
            if mode in ("continue", "face_continue"):
                mode = "face_continue" if shot_refs else "continue"
            elif shot_refs:
                mode = "face_continue" if frame_names[i] else "ref"
            # Each shot's resolved manifest supplies its references. Do not
            # accumulate another shot's portraits into this selection.
            lora_src, graph = _lora_src_for_shot(body, bound, mode)
            shot_steps, shot_sampler, shot_scheduler = _with_lora_preset(
                lora_src, base_steps, base_sampler, base_scheduler, graph=graph
            )
            shot_lora = _lora_fields(lora_src)
            shot_text = apply_selected_triggers(
                shot_text, lora_id=shot_lora.get("lora_id") or "",
                file=shot_lora.get("lora_name") or "",
            )
            from lib.director_identity import manifest as character_manifest
            job = {
                "id": str(uuid.uuid4()),
                "status": "queued",
                "prompt": shot_text,
                "duration": body.duration,
                "aspect": body.aspect,
                "quality": normalize_quality(body.quality),
                "width": w,
                "height": h,
                "seed": seed,
                "steps": shot_steps,
                "sampler": shot_sampler,
                "scheduler": shot_scheduler,
                "refmod_enabled": h3_enhancements.settings()["refmod_enabled"],
                "progress_label": "queued",
                "continue_from": cont_from,
                "first_frame_name": frame_names[i] if not cont_from else None,
                "ref_images": shot_refs,
                "reference_manifest": bound["rows"],
                "character_manifest": character_manifest(bound),
                "ref_image_size": (
                    "match"
                    if mode in ("continue", "face_continue")
                    else ("max" if shot_refs else None)
                ),
                "ref_role": (
                    "face"
                    if mode in ("face", "face_continue")
                    else ("general" if shot_refs else None)
                ),
                "progress": 0,
                "error": None,
                "output": None,
                "created_at": time.time(),
                "mode": mode,
                "batch_index": i + 1,
                "batch_total": len(prompts),
                "_batch_link_next": True,
                "silent_audio": silent,
                "purpose": purpose,
                "sage_attention": _sage_mode(body),
                "lane": (
                    "director"
                    if (body.lane or "").strip().lower() == "director" or body.cinema_batch
                    else "scene"
                ),
                "film_id": str((lib or {}).get("film_id") or "") if (
                    (body.lane or "").strip().lower() == "director" or body.cinema_batch
                ) else "",
                "h3_models": h3_models.resolve(h3_models.graph_for_mode(mode)),
                "post_pass": _normalize_post_pass(getattr(body, "post_pass", None)),
                "local_quality_version": local_quality.VERSION,
                **shot_lora,
            }
            if cont_from:
                source = _clip_record(cont_from) or next((j for j in created if j["id"] == cont_from), None)
                if source:
                    for field in ("width", "height", "aspect"):
                        if source.get(field): job[field] = source[field]
            if mode == "face" and shot_refs:
                job["prompt"] = enhance_ref_prompt(
                    shot_text, n_images=len(shot_refs), role="face"
                )
                job["prompt"] = apply_audio_policy(job["prompt"], policy)
            elif mode == "ref" and shot_refs:
                job["prompt"] = enhance_ref_prompt(
                    shot_text, n_images=len(shot_refs), role="asset_new" if bound["hits"] else "general"
                )
                job["prompt"] = apply_audio_policy(job["prompt"], policy)
            if body.music_id:
                job["music_id"] = body.music_id
            if body.cinema_batch:
                job["cinema_batch"] = body.cinema_batch
                job["batch_id"] = body.cinema_batch
            if body.score_id:
                job["score_id"] = body.score_id
            if native_chain and cont_from and mode in ("continue", "face_continue"):
                _make_native_continue(job, body.duration)
                source = next((j for j in created if j["id"] == cont_from), None)
                if source and source.get("mode") != "continuum":
                    source["save_continuation_tail"] = True
            created.append(job)
            if chain_next or use_per_shot:
                parent = job["id"]
        _jobs.extend(created)
        _save_jobs()
    slog.info(
        "batch queued",
        count=len(created),
        append_global=append_global,
        intra_batch=intra_batch,
        append_tip=(tip or {}).get("id", "")[:8] if tip else "",
        face_lock=len(face_refs),
        size=f"{w}x{h}",
        duration=body.duration,
        music_id=body.music_id or "",
        silent=silent,
    )
    return {"jobs": created, "count": len(created)}


@app.post("/api/jobs/{job_id}/continue")
async def continue_job(job_id: str, body: GenerateBody):
    body.continue_from_job_id = job_id
    return await generate(body)


@app.post("/api/jobs/{job_id}/retry")
async def retry_job(job_id: str):
    """Re-queue a failed/cancelled job with the same settings."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    async with _lock:
        job = next((j for j in _jobs if j["id"] == job_id), None)
        if not job:
            raise HTTPException(404, "no job")
        if job["status"] not in ("error", "cancelled"):
            raise HTTPException(400, "only error / cancelled jobs can be retried")
        parent_id = job.get("continue_from") if not decode_recovery.available(job) else None
        if parent_id:
            parent = next((j for j in _jobs if j["id"] == parent_id), None)
            if not parent or parent.get("status") != "done":
                raise HTTPException(
                    400,
                    "the previous clip must be done first — retry it first",
                )
        _reset_job_for_retry(job)
        _save_jobs()
    await _free_llm_for_production()
    return job


def _reset_job_for_retry(job: dict) -> None:
    if job.get('mode') == 'continuum':
        if decode_recovery.available(job):
            job['decode_only'] = True
        elif job.get('decode_only'):
            raise HTTPException(409, 'The saved decode checkpoint is missing; no expensive resampling was started.')
        else:
            job['decode_checkpoint_id'] = job['id']
            if not job.get('continue_from') and not job.get('continuum_resume'):
                # Queue saves and full retries are fresh runs, never cached-prefix
                # resumes of Spectrum's mutable model binding.
                for key in ('continuum_base_graph', 'continuum_model_link', 'continuum_sigma_link'):
                    job.pop(key, None)
                job['continuum_run'] = 'studio_' + uuid.uuid4().hex
    job["status"] = "queued"
    job["progress"] = 0
    job["progress_label"] = "queued again"
    job["error"] = None
    job["output"] = None
    job["prompt_id"] = None
    job["local_path"] = None
    if job.get('continue_from') and not job.get('continuum_resume'):
        job["first_frame_name"] = None
    job.pop("comfy_step", None)
    job.pop("comfy_step_max", None)
    job.pop("progress_source", None)
    job.pop("_ws_progress_at", None)
    for key in ('cancel_requested_at', 'cancel_source', 'cancel_stage', 'cancel_progress',
                'recovered_from_status', '_reattach'):
        job.pop(key, None)
    job["retried_at"] = time.time()
    job["retry_count"] = int(job.get("retry_count") or 0) + 1


@app.post("/api/jobs/retry-errors")
async def retry_all_errors():
    """Re-queue every error/cancelled job (parents before children)."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    queued = []
    async with _lock:
        failed = [j for j in _jobs if j["status"] in ("error", "cancelled")]
        # parents (no continue_from) first, then continues
        failed.sort(key=lambda j: (1 if j.get("continue_from") else 0, j.get("created_at") or 0))
        for job in failed:
            parent_id = job.get("continue_from") if not decode_recovery.available(job) else None
            if parent_id:
                parent = next((j for j in _jobs if j["id"] == parent_id), None)
                # parent may itself be getting re-queued in this pass
                if parent and parent.get("status") not in ("done", "queued", "running"):
                    continue
            _reset_job_for_retry(job)
            queued.append(job["id"])
        _save_jobs()
    if queued:
        await _free_llm_for_production()
    return {"count": len(queued), "ids": queued}


def _purge_job_files(job: dict) -> None:
    """Best-effort delete local clip + last-frame for a removed job."""
    for key in ("local_path", "last_frame_path"):
        p = job.get(key)
        if p:
            try:
                Path(p).unlink(missing_ok=True)
            except Exception:
                pass
    jid = job.get("id")
    if jid:
        for p in (CLIPS / f"{jid}.mp4", FRAMES / f"{jid}_last.png"):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str, delete_files: bool = True):
    """Remove one job from history (not while running). Gallery archive kept."""
    global _jobs
    async with _lock:
        job = next((j for j in _jobs if j["id"] == job_id), None)
        if not job:
            raise HTTPException(404, "no job")
        if job.get("status") in ("running", "queued"):
            raise HTTPException(400, "running / queued jobs cannot be deleted — Stop first")
        long_id = job.get("motion_long_id")
        if long_id and job.get("mode") != "motion_long" and job.get("status") == "done":
            siblings = [j for j in _jobs if j.get("motion_long_id") == long_id]
            joined = any(j.get("mode") == "motion_long" for j in siblings)
            pending = any(j.get("status") in ("running", "queued") for j in siblings)
            if pending and not joined:
                raise HTTPException(400, "This is a full-length Motion Transfer part — you can delete it after all parts are joined")
        if job.get("status") == "done":
            try:
                _archive_job_to_gallery(job)
            except Exception as e:
                slog.warn("delete archive before purge", job=job_id[:8], err=e)
        if delete_files:
            _purge_job_files(job)
        _jobs = [j for j in _jobs if j["id"] != job_id]
        _save_jobs()
    return {"ok": True, "id": job_id}


class ClearJobsBody(BaseModel):
    # errors | done | finished | all
    # finished = error+cancelled+done; all = everything except running/queued
    scope: str = "errors"
    delete_files: bool = True
    # Optional: only clear jobs in this lane (scene | director | motion)
    lane: Optional[str] = None


JOB_LANES = ("scene", "director", "motion", "game")
MOTION_MODES = ("v2v", "motion_long")


def _job_lane(job: dict) -> str:
    lane = str(job.get("lane") or "").strip().lower()
    if lane in ("director", "game"):
        return lane
    # Older Motion Transfer records were saved with lane "scene".
    if lane == "motion" or job.get("mode") in MOTION_MODES:
        return "motion"
    if lane == "scene":
        return lane
    if job.get("cinema_batch") or job.get("batch_id"):
        return "director"
    return "scene"


@app.post("/api/jobs/clear")
async def clear_jobs(body: ClearJobsBody):
    """Clear past job records so the list doesn't keep old failures forever."""
    global _jobs
    scope = (body.scope or "errors").strip().lower()
    if scope not in ("errors", "done", "finished", "all"):
        raise HTTPException(400, "scope: errors | done | finished | all")
    lane_filter = (body.lane or "").strip().lower()
    if lane_filter and lane_filter not in JOB_LANES:
        raise HTTPException(400, "lane: scene | director | motion | game")

    def _match(j: dict) -> bool:
        st = j.get("status")
        if st in ("running", "queued"):
            return False
        if lane_filter and _job_lane(j) != lane_filter:
            return False
        if scope == "errors":
            return st in ("error", "cancelled")
        if scope == "done":
            return st == "done"
        if scope == "finished":
            return st in ("error", "cancelled", "done")
        # all finished (same as finished — never wipe active)
        return st in ("error", "cancelled", "done")

    removed_ids: list[str] = []
    async with _lock:
        keep = []
        for j in _jobs:
            if _match(j):
                if j.get("status") == "done":
                    try:
                        _archive_job_to_gallery(j)
                    except Exception as e:
                        slog.warn("clear archive before purge", job=str(j.get("id", ""))[:8], err=e)
                if body.delete_files:
                    _purge_job_files(j)
                removed_ids.append(j["id"])
            else:
                keep.append(j)
        _jobs = keep
        _save_jobs()
    return {"removed": len(removed_ids), "ids": removed_ids, "scope": scope}


@app.post("/api/interrupt")
async def interrupt(cancel_queued: bool = False):
    """Stop the running Comfy job. Queued batch stays unless cancel_queued=true."""
    cancelled = []
    async with _lock:
        targets = [j for j in _jobs if j.get('status') == 'running'
                   or (cancel_queued and j.get('status') == 'queued')]
        if any(j.get('status') == 'running' for j in targets):
            try:
                await comfy.interrupt()
            except Exception as e:
                raise HTTPException(500, str(e))
        for j in targets:
            if j.get('status') in ('queued', 'running'):
                _mark_user_cancelled(j, 'queue_stop' if cancel_queued else 'stop')
                cancelled.append(j["id"])
        _save_jobs()
    return {"ok": True, "cancelled": cancelled, "cancel_queued": cancel_queued}


QUEUE_SAVES = DATA / "queue_saves"
_QUEUE_SAVE_DROP_KEYS = (
    "prompt_id", "local_path", "last_frame_path", "started_at", "done_at",
    "effective_lora_name", "effective_lora_strength", "effective_spectrum",
    "render_pause_requested", "render_paused", "render_control_token", "render_control_ready",
    "comfy_step", "comfy_step_max", "progress_source", "_ws_progress_at",
    "continuum_chunk", "continuum_chunk_total", "_continuum_last_step", "_continuum_step_max",
    "cancel_requested_at", "cancel_source", "cancel_stage", "cancel_progress",
    "recovered_from_status", "_reattach", "queue_position",
)
_QUEUE_SAVE_LINK_KEYS = ("continue_from", "director_root_id", "director_parent_id")


def _queue_save_entry(job: dict) -> dict:
    entry = {k: v for k, v in job.items() if k not in _QUEUE_SAVE_DROP_KEYS}
    entry.update(status="queued", progress=0, progress_label=None, output=None, error=None)
    if entry.get("continue_from") and not entry.get("continuum_resume"):
        entry["first_frame_name"] = None
    return entry


def _queue_save_path(save_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{12}", save_id or ""):
        raise HTTPException(404, "no record")
    return QUEUE_SAVES / f"{save_id}.json"


class QueueSaveBody(BaseModel):
    name: str = ""
    lane: Optional[str] = None


@app.get("/api/queue/saves")
async def list_queue_saves():
    saves = []
    for path in QUEUE_SAVES.glob("*.json") if QUEUE_SAVES.exists() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            slog.warn("queue save unreadable", path=path.name, err=e)
            continue
        saves.append({"id": data.get("id"), "name": data.get("name"),
                      "created_at": data.get("created_at"), "count": len(data.get("jobs") or [])})
    saves.sort(key=lambda s: float(s.get("created_at") or 0), reverse=True)
    return {"saves": saves}


@app.post("/api/queue/saves")
async def save_queue(body: QueueSaveBody):
    """Move the queue into a named save; the running clip is stopped and saved to render from scratch."""
    lane = (body.lane or "").strip().lower()
    if lane and lane not in JOB_LANES:
        raise HTTPException(400, "lane: scene | director | motion | game")
    async with _lock:
        picked = [j for j in _jobs if j.get("status") in ("running", "queued")
                  and (not lane or _job_lane(j) == lane)]
        if not picked:
            raise HTTPException(400, "No job to save")
        running = [j for j in picked if j.get("status") == "running"]
        if running:
            try:
                await comfy.interrupt()
            except Exception as e:
                raise HTTPException(500, str(e))
            # A clip that finished during the interrupt is done; saving it would render it twice.
            running = [j for j in running if j.get("status") == "running"]
            for j in running:
                _mark_user_cancelled(j, "queue_save")
        queued = [j for j in picked if j.get("status") == "queued"]
        save_id = uuid.uuid4().hex[:12]
        name = body.name.strip()[:80] or time.strftime("Queue %d.%m %H:%M")
        payload = {"id": save_id, "name": name, "created_at": time.time(),
                   "jobs": [_queue_save_entry(j) for j in running + queued]}
        QUEUE_SAVES.mkdir(parents=True, exist_ok=True)
        tmp = QUEUE_SAVES / f"{save_id}.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(QUEUE_SAVES / f"{save_id}.json")
        queued_ids = {j["id"] for j in queued}
        _jobs[:] = [j for j in _jobs if j["id"] not in queued_ids]
        _save_jobs()
    slog.info("queue saved", save=save_id, count=len(payload["jobs"]), stopped=len(running))
    return {"id": save_id, "name": name, "count": len(payload["jobs"]), "stopped": len(running)}


@app.post("/api/queue/saves/{save_id}/load")
async def load_queue_save(save_id: str):
    """Append a saved queue behind the current one, in its saved order, then drop the save."""
    path = _queue_save_path(save_id)
    if not path.exists():
        raise HTTPException(404, "no record")
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = [e for e in data.get("jobs") or [] if isinstance(e, dict)]
    if not entries:
        raise HTTPException(400, "The record is empty")
    async with _lock:
        new_ids = {e["id"]: str(uuid.uuid4()) for e in entries if e.get("id")}
        now = time.time()
        restored = []
        for n, entry in enumerate(entries):
            job = dict(entry)
            job["id"] = new_ids.get(entry.get("id")) or str(uuid.uuid4())
            for key in _QUEUE_SAVE_LINK_KEYS:
                if job.get(key) in new_ids:
                    job[key] = new_ids[job[key]]
            _reset_job_for_retry(job)
            job.update(status="queued", progress=0, progress_label="queued from record",
                       created_at=now + n / 1000, restored_from_save=save_id)
            restored.append(job)
        _jobs.extend(restored)
        _save_jobs()
        path.unlink(missing_ok=True)
    slog.info("queue save loaded", save=save_id, count=len(restored))
    await _free_llm_for_production()
    return {"ok": True, "count": len(restored), "name": data.get("name")}


@app.delete("/api/queue/saves/{save_id}")
async def delete_queue_save(save_id: str):
    path = _queue_save_path(save_id)
    if not path.exists():
        raise HTTPException(404, "no record")
    path.unlink()
    return {"ok": True, "id": save_id}


@app.get("/api/clips/{job_id}/video")
async def clip_video(job_id: str, dl: int = Query(0)):
    for j in _jobs:
        if j["id"] == job_id and j.get("local_path"):
            p = Path(j["local_path"])
            if p.exists():
                return _video_file_response(p, meta=j, item_id=job_id, download=bool(dl))
    # Fall back to permanent gallery if working clip was wiped
    gal = GALLERY / f"{job_id}.mp4"
    if gal.exists():
        entry = next((g for g in _gallery if g.get("id") == job_id), None)
        return _video_file_response(
            gal, meta=entry or {"id": job_id}, item_id=job_id, download=bool(dl)
        )
    raise HTTPException(404, "no video")


@app.post("/api/audio-sync/prepare")
async def prepare_sync_audio(file: UploadFile = File(...), seconds: int = Form(8)):
    from lib.audio_prepare import LENGTHS, prepare_audio
    if seconds not in LENGTHS:
        raise HTTPException(400, "Choose 5, 6, 8, 10 or 15 seconds.")
    batch = str(uuid.uuid4())
    folder = DATA / "prepared_audio" / batch
    folder.mkdir(parents=True)
    ext = Path(file.filename or "audio.wav").suffix.lower()
    if ext not in (".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg"):
        shutil.rmtree(folder)
        raise HTTPException(400, "Choose a WAV, MP3, FLAC, M4A, AAC or OGG recording.")
    source = folder / ("original" + ext)
    try:
        size = 0
        with source.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 256 * 1024 * 1024:
                    raise HTTPException(413, "Recording is too large (maximum 256 MB).")
                output.write(chunk)
        if not size:
            raise HTTPException(400, "The recording is empty.")
        manifest = await asyncio.to_thread(prepare_audio, source, folder, seconds,
                                          Path(file.filename or "recording").name)
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(400, str(exc))
    manifest["id"] = batch
    manifest["zip_url"] = f"/api/audio-sync/prepared/{batch}/prepared-audio.zip"
    for segment in manifest["segments"]:
        segment["url"] = f"/api/audio-sync/prepared/{batch}/{segment['name']}"
    return manifest


@app.get("/api/voice/catalog")
async def voice_catalog():
    from lib import voice_studio
    return await asyncio.to_thread(voice_studio.catalog)


@app.get("/api/voice/library")
async def voice_library():
    from lib import voice_studio
    return {"clips": voice_studio.list_clips(DATA), "presets": voice_studio.list_presets(DATA)}


@app.post("/api/voice/presets")
async def voice_save_preset(payload: dict):
    from lib import voice_studio
    try:
        return voice_studio.save_preset(DATA, payload or {})
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.delete("/api/voice/presets/{preset_id}")
async def voice_delete_preset(preset_id: str):
    from lib import voice_studio
    voice_studio.delete_preset(DATA, preset_id)
    return {"ok": True}


@app.get("/api/voice/library/{clip_id}/audio")
async def voice_clip_audio(clip_id: str):
    from lib import voice_studio
    try:
        path = voice_studio.clip_file(DATA, clip_id, "audio")
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, media_type="audio/wav", filename=path.name)


@app.get("/api/voice/library/{clip_id}/video")
async def voice_clip_video(clip_id: str):
    from lib import voice_studio
    try:
        path = voice_studio.clip_file(DATA, clip_id, "video")
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, media_type="video/mp4", filename=path.name)


@app.delete("/api/voice/library/{clip_id}")
async def voice_delete_clip(clip_id: str):
    from lib import voice_studio
    try:
        voice_studio.delete_clip(DATA, clip_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


@app.post("/api/voice/speak")
async def voice_speak(payload: dict):
    from lib import voice_studio
    text = str((payload or {}).get("text") or "").strip()
    if not text or len(text) > 4000:
        raise HTTPException(400, "Write 1 to 4000 characters for the narrator.")
    voice = str(payload.get("voice") or "").strip()
    engine = str(payload.get("engine") or "edge").strip().lower()
    if engine not in ("edge", "rvc"):
        raise HTTPException(400, "Choose Edge TTS or RVC.")
    if not voice:
        raise HTTPException(400, "Choose a narrator voice.")
    try:
        rate = float(payload.get("rate") or 1)
        pitch = int(payload.get("pitch") or 0)
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, "Rate and pitch must be numbers.") from exc
    if not 0.6 <= rate <= 1.4 or not -12 <= pitch <= 12:
        raise HTTPException(400, "Rate must be 0.6–1.4 and pitch −12–12.")
    work = Path(tempfile.mkdtemp(prefix="h3-voice-", dir=str(DATA)))
    try:
        wav = await asyncio.to_thread(
            voice_studio.speak_to_wav, text, voice, rate, engine,
            str(payload.get("rvc_voice") or ""), pitch, work,
        )
        clip = voice_studio.remember_clip(DATA, wav, {
            "name": str(payload.get("name") or text[:48]),
            "language": str(payload.get("language") or ""),
            "engine": engine,
            "voice": payload.get("rvc_voice") or voice,
        })
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, str(exc)[:400]) from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return clip


@app.post("/api/voice/convert")
async def voice_convert(
    file: UploadFile = File(...),
    rvc_voice: str = Form(...),
    pitch: int = Form(0),
    name: str = Form(""),
):
    from lib import voice_studio
    if not -12 <= int(pitch) <= 12:
        raise HTTPException(400, "Pitch must be between −12 and 12.")
    suffix = Path(file.filename or "source.wav").suffix.lower()
    if suffix not in voice_studio.AUDIO_EXT | voice_studio.VIDEO_EXT:
        raise HTTPException(400, "Choose an audio or video file.")
    work = Path(tempfile.mkdtemp(prefix="h3-voice-", dir=str(DATA)))
    source = work / ("source" + suffix)
    try:
        size = 0
        with source.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 256 * 1024 * 1024:
                    raise HTTPException(413, "The file is too large (maximum 256 MB).")
                output.write(chunk)
        if not size:
            raise HTTPException(400, "The file is empty.")
        wav = await asyncio.to_thread(voice_studio.convert_to_wav, source, rvc_voice, int(pitch), work)
        video = None
        if suffix in voice_studio.VIDEO_EXT:
            video = work / "voiced.mp4"
            await asyncio.to_thread(voice_studio.mux_video, source, wav, video)
        clip = voice_studio.remember_clip(DATA, wav, {
            "name": (name or Path(file.filename or "voice").stem)[:120],
            "engine": "rvc",
            "voice": rvc_voice,
            "video": video,
            "kind": "video" if video else "audio",
        })
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, str(exc)[:400]) from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return clip


@app.post("/api/voice/library/{clip_id}/attach")
async def voice_attach_clip(clip_id: str):
    """Copy a saved voice into the Scene audio store so other workspaces can use it."""
    from lib import voice_studio
    try:
        source = voice_studio.clip_file(DATA, clip_id, "audio")
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running — audio cannot be attached")
    rid = str(uuid.uuid4())[:12]
    local_name = f"h3_voice_{rid}.wav"
    REF_AUDIOS.mkdir(parents=True, exist_ok=True)
    dest = REF_AUDIOS / local_name
    shutil.copy2(source, dest)
    try:
        comfy_name = await comfy.upload_audio(dest, local_name)
    except Exception as exc:
        raise HTTPException(502, f"Comfy audio upload error: {exc}") from exc
    return {
        "id": rid,
        "name": comfy_name,
        "filename": local_name,
        "url": f"/api/ref-audio/{local_name}",
        "bytes": dest.stat().st_size,
        "kind": "audio",
        "clip_id": clip_id,
    }


@app.get("/api/audio-sync/prepared/{batch}/{name}")
async def prepared_sync_file(batch: str, name: str):
    try:
        uuid.UUID(batch)
    except ValueError:
        raise HTTPException(404, "Audio batch not found.")
    if not (re.fullmatch(r"clip-\d{3,4}\.wav", name) or name == "prepared-audio.zip"):
        raise HTTPException(404, "Audio file not found.")
    path = DATA / "prepared_audio" / batch / name
    if not path.is_file():
        raise HTTPException(404, "Audio file not found.")
    return FileResponse(path, media_type="application/zip" if name.endswith(".zip") else "audio/wav",
                        filename=name)


@app.post("/api/audio-sync/clips/{job_id}/save")
async def save_audio_sync_clip(job_id: str):
    """Save a completed clip to the locally configured export folder."""
    try:
        uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(400, "Invalid clip ID")
    settings = DATA / "audio_sync_settings.json"
    try:
        folder = Path(json.loads(settings.read_text(encoding="utf-8"))["download_folder"])
    except (OSError, ValueError, KeyError):
        raise HTTPException(400, "Audio Sync's save folder has not been configured.")
    if not folder.is_absolute() or not folder.is_dir():
        raise HTTPException(400, "The configured save folder is unavailable.")
    job = next((j for j in _jobs if j["id"] == job_id), None)
    source = Path(job["local_path"]) if job and job.get("local_path") else GALLERY / f"{job_id}.mp4"
    if not source.is_file():
        source = GALLERY / f"{job_id}.mp4"
    if not source.is_file() or (job and job.get("status") != "done"):
        raise HTTPException(404, "The finished clip is not available.")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", str((job or {}).get("download_name") or f"audio-sync-{job_id}.mp4"))
    if not name.lower().endswith(".mp4"):
        name += ".mp4"
    def save():
        for suffix in range(1000):
            target = folder / (name if suffix == 0 else f"{Path(name).stem}-{suffix}.mp4")
            try:
                handle = target.open("xb")
            except FileExistsError:
                continue
            try:
                with handle, source.open("rb") as incoming:
                    shutil.copyfileobj(incoming, handle)
            except Exception:
                target.unlink(missing_ok=True)
                raise
            return str(target)
        raise OSError("Too many copies of this clip already exist.")
    try:
        saved = await asyncio.to_thread(save)
    except OSError as exc:
        raise HTTPException(500, f"Could not save the clip: {exc}")
    return {"ok": True, "path": saved}


async def _import_reference_bytes(raw: bytes, filename: str = "ref.png") -> dict:
    """Put a trusted image into H3's reference store and Comfy input folder."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running — references cannot be uploaded")
    if not raw:
        raise HTTPException(400, "empty file")
    if len(raw) > 40 * 1024 * 1024:
        raise HTTPException(400, "file is too large (max 40 MB)")
    orig = Path(filename or "ref.png").name
    ext = orig.rsplit(".", 1)[-1].lower() if "." in orig else "png"
    if ext not in ("png", "jpg", "jpeg", "webp", "bmp"):
        ext = "png"
    rid = str(uuid.uuid4())[:12]
    local_name = f"h3_ref_{rid}.{ext}"
    REFS.mkdir(parents=True, exist_ok=True)
    dest = REFS / local_name
    dest.write_bytes(raw)
    try:
        comfy_name = await comfy.upload_image(dest, local_name)
    except Exception as e:
        raise HTTPException(502, f"Comfy upload error: {e}") from e
    return {
        "id": rid,
        "name": comfy_name,
        "filename": local_name,
        "url": f"/api/refs/{local_name}",
        "bytes": len(raw),
    }


@app.post("/api/refs/upload")
async def upload_ref(file: UploadFile = File(...)):
    """Upload a reference image to Studio + Comfy input folder."""
    return await _import_reference_bytes(await file.read(), file.filename or "ref.png")


# Scene's quick reference stills; they run outside the job list, so status counts them here.
_reference_stills: list[dict] = []


@app.get("/api/image-studio/status")
async def image_studio_status():
    """H3-Image availability plus the Studio stills rendering or waiting."""
    missing = h3_image.missing_models(COMFY_ROOT)
    stills = [j for j in [*_jobs, *_reference_stills]
              if j.get("mode") in ("qwen_sheet", "qwen_frame", "sketch_frame", "image_reference")]
    active = [j for j in stills if j.get("status") == "running"]
    return {
        "available": not missing and await comfy.healthy(),
        "missing": missing,
        "running": len(active),
        "queued": sum(j.get("status") == "queued" for j in stills),
        "progress_label": str(active[0].get("progress_label") or "") if active else "",
    }


@app.post("/api/image-studio/reference")
async def create_image_studio_reference(body: ImageStudioReferenceBody):
    """Draw one H3-Image still in Studio's ComfyUI, then add it as an H3 Ref2VA reference."""
    missing = h3_image.missing_models(COMFY_ROOT)
    if missing:
        raise _still_missing_error(missing)
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running — start it with Start in Pinokio")
    prompt = body.prompt.strip()
    seed = uuid.uuid4().int % (2**32)
    if body.source_image:
        name = Path(body.source_image).name
        source = next((p for p in (REFS / name, COMFY_INPUT / name) if p.is_file()), None)
        if source is None:
            raise HTTPException(400, "Source reference image not found")
        reference = await comfy.upload_image(source, source.name)
        graph = _build_still("build_storyboard_frame", prompt=f"A new image based on <Picture 1>: {prompt}",
                             ref_images=[reference], aspect=body.aspect, seed=seed)
    else:
        graph = _build_still("build_graph", prompt=prompt, aspect=body.aspect, seed=seed, prefix="H3_Studio_Reference")
    job = {"id": uuid.uuid4().hex, "mode": "image_reference", "status": "running"}
    _reference_stills.append(job)
    try:
        still = await _run_qwen_still(job, graph, label=f"{h3_image.LABEL} is drawing the reference")
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        _reference_stills.remove(job)
    result = await _import_reference_bytes(still.read_bytes(), f"h3_image_{job['id'][:12]}.png")
    _set_ref_prompt(result.get("filename") or "", prompt, "h3-image")
    result["source"] = "h3-image"
    return result


@app.post("/api/refs/upload-video")
async def upload_ref_video(file: UploadFile = File(...), start: Optional[float] = Form(None),
                           end: Optional[float] = Form(None)):
    """Upload a reference video to Studio + Comfy input/ for LoadVideo."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running — video cannot be uploaded")
    trimming = start is not None or end is not None
    # A selection is cut down to ≤60 s on the server, so long source files are fine.
    limit_mb = 4096 if trimming else 200
    orig = Path(file.filename or "ref.mp4").name
    ext = orig.rsplit(".", 1)[-1].lower() if "." in orig else "mp4"
    if ext not in ("mp4", "webm", "mov", "mkv"):
        ext = "mp4"
    rid = str(uuid.uuid4())[:12]
    local_name = f"h3_vid_{rid}.{ext}"
    REF_VIDEOS.mkdir(parents=True, exist_ok=True)
    dest = REF_VIDEOS / local_name
    size = 0
    with dest.open("wb") as out:
        while chunk := await file.read(8 * 1024 * 1024):
            size += len(chunk)
            if size > limit_mb * 1024 * 1024:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(400, f"video is too large (max {limit_mb} MB)"
                                    + ("" if trimming else " — select a section of long videos"))
            out.write(chunk)
    if not size:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "empty file")
    source_name = local_name
    if trimming:
        from lib.media_trim import trim_reference
        local_name = f"h3_vid_{rid}_trim.mp4"
        source = dest
        try:
            dest = await asyncio.to_thread(trim_reference, source, REF_VIDEOS / local_name, "video", start, end, 60.0)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, "Reference trim failed") from exc
        finally:
            if size > 200 * 1024 * 1024:
                source.unlink(missing_ok=True)
                source_name = None
    try:
        comfy_name = await comfy.upload_video(dest, local_name)
    except Exception as e:
        raise HTTPException(502, f"Comfy video upload error: {e}") from e
    width = height = None
    try:
        source_info = await asyncio.to_thread(video_labels.probe, dest)
        width = int(source_info.get("width") or 0) or None
        height = int(source_info.get("height") or 0) or None
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        width = height = None
    return {
        "id": rid,
        "name": comfy_name,
        "filename": local_name,
        "url": f"/api/ref-videos/{local_name}",
        "bytes": size,
        "kind": "video",
        "width": width,
        "height": height,
        "source_filename": source_name,
        "trim": {"start": start, "end": end} if start is not None else None,
    }


@app.get("/motionbricks/{path:path}")
async def motionbricks_file(path: str):
    """Serve the MotionBricks Playground runtime from Studio's origin so the Motion tab can drive it."""
    try:
        cached = await motionbricks.ensure_file(path, DATA / "motionbricks")
    except FileNotFoundError:
        raise HTTPException(404, "not found") from None
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"MotionBricks could not be downloaded: {exc}") from exc
    return FileResponse(cached, media_type=motionbricks.media_type(path))


@app.post("/api/motionbricks/take")
async def motionbricks_take(file: UploadFile = File(...)):
    """Turn a recorded robot take (concatenated JPEG frames at 24 fps) into a Motion Transfer reference video.

    Encoding is local (ffmpeg); ComfyUI is only needed later to render, so a take is never lost to a
    closed Comfy: the file is placed straight into Comfy's input folder, where LoadVideo reads it.
    """
    rid = str(uuid.uuid4())[:12]
    REF_VIDEOS.mkdir(parents=True, exist_ok=True)
    frames = REF_VIDEOS / f"h3_robot_{rid}.mjpeg"
    local_name = f"h3_robot_{rid}.mp4"
    dest = REF_VIDEOS / local_name
    size = 0
    try:
        with frames.open("wb") as out:
            while chunk := await file.read(8 * 1024 * 1024):
                size += len(chunk)
                if size > 600 * 1024 * 1024:
                    raise HTTPException(400, "robot recording is too large (max 600 MB)")
                out.write(chunk)
        if not size:
            raise HTTPException(400, "empty record")
        try:
            seconds = await asyncio.to_thread(motionbricks.encode_take, frames, dest)
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
    finally:
        frames.unlink(missing_ok=True)
    if not motionbricks.MIN_SECONDS - 0.05 <= seconds <= motionbricks.MAX_SECONDS + 0.05:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, f"Robot recording is {seconds:.1f} s; it must be 4–30 s")
    comfy_name = local_name
    if await comfy.healthy():
        try:
            comfy_name = await comfy.upload_video(dest, local_name)
        except Exception as e:
            slog.warn("robot take comfy upload failed; copying into input", err=e)
            comfy_name = ""
    if not comfy_name or not (COMFY_INPUT / comfy_name).is_file():
        try:
            COMFY_INPUT.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, COMFY_INPUT / local_name)
            comfy_name = local_name
        except OSError as e:
            raise HTTPException(500, f"The robot recording could not be copied to the Comfy input folder: {e}") from e
    return {
        "id": rid,
        "name": comfy_name,
        "filename": local_name,
        "url": f"/api/ref-videos/{local_name}",
        "bytes": dest.stat().st_size,
        "kind": "video",
        "seconds": seconds,
        "source": "motionbricks",
    }


@app.post("/api/refs/upload-audio")
async def upload_ref_audio(file: UploadFile = File(...), start: Optional[float] = Form(None),
                           end: Optional[float] = Form(None)):
    """Upload a voice clip to Studio + Comfy input/ for LoadAudio / Multishot voice_ref."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running — audio cannot be uploaded")
    raw = await file.read(SONG_LIMIT_BYTES + 1)
    if not raw:
        raise HTTPException(400, "empty file")
    if len(raw) > SONG_LIMIT_BYTES:
        raise HTTPException(400, "audio is too large (max 200 MB)")
    orig = Path(file.filename or "voice.wav").name
    ext = orig.rsplit(".", 1)[-1].lower() if "." in orig else "wav"
    if ext not in ("wav", "mp3", "flac", "ogg", "m4a", "aac"):
        ext = "wav"
    rid = str(uuid.uuid4())[:12]
    local_name = f"h3_voice_{rid}.{ext}"
    REF_AUDIOS.mkdir(parents=True, exist_ok=True)
    dest = REF_AUDIOS / local_name
    dest.write_bytes(raw)
    source_name = local_name
    if start is not None or end is not None:
        from lib.media_trim import trim_reference
        local_name = f"h3_voice_{rid}_trim.wav"
        try:
            dest = await asyncio.to_thread(trim_reference, dest, REF_AUDIOS / local_name, "audio", start, end)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, "Reference trim failed") from exc
    try:
        comfy_name = await comfy.upload_audio(dest, local_name)
    except Exception as e:
        raise HTTPException(502, f"Comfy audio upload error: {e}") from e
    return {
        "id": rid,
        "name": comfy_name,
        "filename": local_name,
        "url": f"/api/ref-audio/{local_name}",
        "bytes": len(raw),
        "kind": "audio",
        "source_filename": source_name,
        "trim": {"start": start, "end": end} if start is not None else None,
    }


@app.get("/api/ref-audio/{filename}")
async def get_ref_audio(filename: str):
    name = Path(filename).name
    path = REF_AUDIOS / name
    if not path.exists():
        raise HTTPException(404, "no audio")
    return FileResponse(path)


@app.get("/api/ref-videos/{filename}")
async def get_ref_video(filename: str):
    name = Path(filename).name
    path = REF_VIDEOS / name
    if not path.exists():
        raise HTTPException(404, "no video")
    return FileResponse(path, media_type="video/mp4")


@app.get("/api/refs")
async def list_refs():
    """Images available to H3, newest first, for the photo gallery."""
    image_exts = {".png", ".jpg", ".jpeg", ".webp"}
    meta = _load_ref_meta()
    items = []
    for path in REFS.iterdir() if REFS.exists() else []:
        if not path.is_file() or path.suffix.lower() not in image_exts:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        items.append({
            "name": path.name,
            "url": f"/api/refs/{path.name}",
            "created_at": stat.st_mtime,
            "bytes": stat.st_size,
            "prompt": str((meta.get(path.name) or {}).get("prompt") or ""),
            "source": str((meta.get(path.name) or {}).get("source") or ""),
        })
    items.sort(key=lambda item: float(item["created_at"]), reverse=True)
    return {"items": items, "count": len(items)}


@app.delete("/api/refs/{filename}")
async def delete_ref(filename: str):
    """Delete an uploaded reference image from Studio and Comfy input."""
    name = Path(filename).name
    removed = False
    for path in (REFS / name, COMFY_INPUT / name):
        if path.exists():
            removed = _unlink_retry(path) or removed
    if not removed:
        raise HTTPException(404, "no image")
    match = re.fullmatch(r"(h3_sheet_[a-f0-9]{12})_(?:portrait|front|back)\.png", name)
    if match:
        source_name = match.group(1) + ".png"
        owners = cinema.load()
        library = cinema.load_library()
        source_in_use = any(
            source_name == str(im.get("file") or "")
            for collection in (owners, library)
            for kind in ("characters", "locations", "creatures", "vehicles")
            for asset in (collection.get(kind) or [])
            for im in (asset.get("images") or [])
            if isinstance(im, dict)
        )
        if not source_in_use:
            _unlink_retry(REFS / source_name)
    meta = _load_ref_meta()
    if meta.pop(name, None) is not None:
        _save_ref_meta(meta)
    slog.info("reference image deleted", filename=name)
    return {"ok": True, "filename": name}


@app.delete("/api/ref-videos/{filename}")
async def delete_ref_video(filename: str):
    """Delete an uploaded reference video from Studio and Comfy input."""
    name = Path(filename).name
    removed = False
    for path in (REF_VIDEOS / name, COMFY_INPUT / name):
        if path.exists():
            removed = _unlink_retry(path) or removed
    if not removed:
        raise HTTPException(404, "no video")
    slog.info("reference video deleted", filename=name)
    return {"ok": True, "filename": name}


@app.get("/api/cinema")
async def cinema_get():
    return cinema.load()


@app.get("/api/cinema/direction-review")
async def cinema_direction_review():
    return film_rules.review(cinema.load(), refs_dir=cinema.REFS_DIR)


@app.get("/api/cinema/identity-cleanup")
async def cinema_identity_cleanup_preview():
    return film_rules.identity_cleanup_preview(cinema.load())


@app.post("/api/cinema/identity-cleanup")
async def cinema_identity_cleanup(body: dict[str, Any]):
    if not (body or {}).get("confirm"):
        raise HTTPException(400, "Identity cleanup needs confirmation")
    lib = cinema.load()
    film_rules.apply_identity_cleanup(lib)
    return cinema.save(lib)


@app.get("/api/cinema/reference-plan")
async def cinema_reference_plan():
    return director_phase2.plan_references(cinema.load())


@app.post("/api/cinema/pilot/approve")
async def cinema_pilot_approve():
    lib = cinema.load()
    try:
        director_phase2.approve_pilot(lib)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cinema.save(lib)


@app.post("/api/cinema/generate-director-refs")
async def cinema_generate_director_refs():
    """Queue missing H3 Image director refs. Does not replace existing card stills."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    lib = cinema.load()
    lib["director_refs_enabled"] = True
    cinema.save(lib)
    plan = director_phase2.plan_references(cinema.load())
    queued = []
    for job in plan.get("missing") or []:
        kind = job.get("kind") or "character"
        _, key = cinema.asset_kind_key(kind)
        asset = next((item for item in cinema.load().get(key) or [] if str(item.get("id") or "") == job.get("asset_id")), None)
        if not asset:
            continue
        if any(
            str(item.get("sheet_asset_id") or "") == job.get("asset_id")
            and str(item.get("director_role") or (item.get("qwen_sheet_args") or {}).get("director_role") or "") == job.get("role")
            and str(item.get("status") or "") in ("queued", "running")
            for item in _jobs
        ):
            continue
        ref_image = director_phase2.identity_source(asset) if kind in ("character", "creature") else (asset.get("source_ref") or asset.get("image") or None)
        try:
            result = await cinema_generate_sheet(CinemaSheetBody(
                kind=kind,
                name=str(asset.get("name") or job.get("name") or ""),
                notes=str(asset.get("notes") or ""),
                asset_id=str(asset.get("id") or "") or None,
                quality=str(lib.get("quality") or "736"),
                steps=int(lib.get("steps") or 18),
                style=(lib.get("setup") or {}).get("style"),
                ref_image=ref_image or None,
                production_method="qwen",
                director_role=job.get("role"),
                prompt_override=job.get("prompt"),
            ))
            queued.append({
                "asset_id": job.get("asset_id"),
                "role": job.get("role"),
                "job_id": (result.get("job") or {}).get("id"),
            })
        except Exception as exc:
            slog.warn("director ref queue failed", role=job.get("role"), err=exc)
    return {"ok": True, "queued": queued, "missing": len(plan.get("missing") or []), "sheet_as_first_frame": False}


@app.post("/api/cinema/reference-sheet")
async def cinema_reference_sheet(body: dict[str, Any]):
    lib = cinema.load()
    shot_id = str((body or {}).get("shot_id") or "")
    shot = next((item for item in lib.get("shots") or [] if str(item.get("id") or "") == shot_id), None)
    if not shot:
        raise HTTPException(404, "Scene not found")
    rows = [row for row in director_phase2.shot_reference_rows(shot, lib) if row.get("file")]
    dest = cinema.REFS_DIR / f"h3_refsheet_{shot_id}.png"
    try:
        composed = director_phase2.compose_numbered_sheet(rows, dest, cinema.REFS_DIR)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    composed["first_frame"] = False
    return composed


def _phase3_jobs() -> list[dict[str, Any]]:
    live_ids = {str(job.get("id") or "") for job in _jobs}
    return [*_jobs, *(item for item in _gallery if str(item.get("id") or "") not in live_ids)]


def _phase3_video_path(job_id: str) -> Path:
    for job in _jobs:
        if str(job.get("id") or "") == job_id and job.get("local_path"):
            path = Path(job["local_path"])
            if path.is_file():
                return path
    gallery = GALLERY / f"{job_id}.mp4"
    if gallery.is_file():
        return gallery
    entry = next((item for item in _gallery if str(item.get("id") or "") == job_id), None)
    if entry and entry.get("local_path") and Path(entry["local_path"]).is_file():
        return Path(entry["local_path"])
    raise HTTPException(404, "Video was not found")


@app.get("/api/cinema/review")
async def cinema_phase3_review():
    lib = cinema.load()
    return {
        "notes": lib.get("director_notes") or [],
        "contact_sheets": lib.get("contact_sheets") or {},
        "edit_history": lib.get("edit_history") or {},
        "quality": director_phase3.quality_review(lib, _phase3_jobs(), refs_dir=cinema.REFS_DIR),
    }


@app.post("/api/cinema/notes")
async def cinema_add_note(body: dict[str, Any]):
    lib = cinema.load()
    try:
        note = director_phase3.add_note(lib, body or {})
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    cinema.save(lib)
    return {"ok": True, "note": note, "notes": cinema.load().get("director_notes") or []}


@app.post("/api/cinema/contact-sheet")
async def cinema_contact_sheet(body: dict[str, Any]):
    job_id = str((body or {}).get("job_id") or "")
    shot_id = str((body or {}).get("shot_id") or "")
    interval = director_phase3.clean_interval((body or {}).get("interval") or 1)
    if not job_id:
        raise HTTPException(400, "A finished clip is required")
    video = _phase3_video_path(job_id)
    dest = cinema.REFS_DIR
    try:
        sheet = director_phase3.extract_contact_frames(video, dest, interval, stem=f"contact_{job_id[:12]}")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    sheet["job_id"] = job_id
    sheet["shot_id"] = shot_id
    lib = cinema.load()
    sheets = dict(lib.get("contact_sheets") or {})
    sheets[job_id] = director_phase3.clean_contact(sheet)
    lib["contact_sheets"] = sheets
    cinema.save(lib)
    return sheet


def _take_file_ready(job_id: str) -> bool:
    try:
        return _phase3_video_path(job_id).is_file()
    except HTTPException:
        return False


async def _director_scope_kwargs(lib: dict[str, Any], quality: str = "") -> dict[str, Any]:
    try:
        capabilities = await workflow_capabilities()
    except Exception:
        capabilities = {}
    return {
        "quality": quality or str(lib.get("quality") or ""),
        "native_tail_ready": bool(capabilities.get("native_tail_ready")),
        "pack": int(capabilities.get("continuum_max_chunks") or 16),
    }


@app.get("/api/cinema/takes/{shot_id}")
async def cinema_compare_takes(shot_id: str, film_id: str = ""):
    lib = cinema.load()
    if film_id and str(lib.get("film_id") or "") != str(film_id):
        raise HTTPException(409, "The film changed; refresh the page.")
    shot = next((item for item in lib.get("shots") or [] if str(item.get("id") or "") == shot_id), None)
    if not shot:
        raise HTTPException(404, "Scene not found")
    payload = director_phase3.compare_takes(
        shot, _phase3_jobs(), film_id=str(lib.get("film_id") or ""), file_ready=_take_file_ready,
    )
    payload["scope"] = director_scope.scope_for_shot(
        lib, shot_id, _phase3_jobs(), **(await _director_scope_kwargs(lib)),
    )
    return payload


@app.post("/api/cinema/takes/select")
async def cinema_select_take(body: dict[str, Any]):
    lib = cinema.load()
    try:
        director_phase3.select_take(
            lib,
            str((body or {}).get("shot_id") or ""),
            str((body or {}).get("job_id") or ""),
            jobs=_phase3_jobs(),
            film_id=str((body or {}).get("film_id") or lib.get("film_id") or ""),
            file_ready=_take_file_ready,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cinema.save(lib)


@app.get("/api/cinema/camera-presets")
async def cinema_camera_presets():
    return director_scope.camera_catalog()


@app.post("/api/cinema/takes/plan")
async def cinema_plan_take(body: dict[str, Any]):
    lib = cinema.load()
    film_id = str((body or {}).get("film_id") or "")
    if film_id and str(lib.get("film_id") or "") != film_id:
        raise HTTPException(409, "The film changed; refresh the page.")
    try:
        scope_kw = await _director_scope_kwargs(lib, str((body or {}).get("quality") or ""))
        plan = director_scope.plan_new_take(
            lib,
            str((body or {}).get("shot_id") or ""),
            _phase3_jobs(),
            mode=str((body or {}).get("mode") or "same_angle"),
            framing_id=str((body or {}).get("framing_id") or ""),
            movement_id=str((body or {}).get("movement_id") or ""),
            count=int((body or {}).get("count") or 1),
            quality=str((body or {}).get("quality") or lib.get("quality") or ""),
            grouping=str((body or {}).get("grouping") or lib.get("continuum_grouping") or "cuts"),
            vary_seed=bool((body or {}).get("vary_seed")),
            pack=scope_kw["pack"],
            native_tail_ready=scope_kw["native_tail_ready"],
            resolved_text=str((body or {}).get("resolved_text") or ""),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    copies = plan.pop("copies", None) or []
    target = next((item for item in copies if str(item.get("id") or "") == str(plan.get("shot_id") or "")), None)
    if target:
        plan["preview_text"] = str(target.get("text") or "")
    return plan


_take_requests: dict[str, dict[str, Any]] = {}
_take_inflight: set[str] = set()
_fake_fail_next = False
_fake_produce_log: list[dict[str, Any]] = []

# 1x1 silent mp4, enough for the gallery player in isolated UI tests.
_FAKE_MP4 = bytes.fromhex(
    "0000001c6674797069736f6d0000020069736f6d69736f32617663316d703431"
    "0000000866726565000002f46d6f6f760000006c6d7668640000000000000000"
    "00000000000003e8000003e80001000001000000000000000000000001000000"
    "0000000000000000000000010000000000000000000000000000400000000000"
    "000000000000000000000000000000000000000000000002000000187472616b"
    "0000005c746b68640000000700000000000000000000000100000000000003e8"
    "0000000000000000000000000100000000000100000000000000000000000001"
    "0000000000000000000000004000000000000000000000000000002465647473"
    "0000001c656c73740000000000000001000003e80000000000010000000001b4"
    "6d646961000000206d64686400000000000000000000000000003e8000003e80"
    "55c400000000002d68646c720000000000000000766964650000000000000000"
    "00000000566964656f48616e646c657200000001246d696e6600000014766d68"
    "640000000100000000000000002464696e660000001c64726566000000000000"
    "00010000000c75726c2000000001000001147374626c00000084737473640000"
    "0000000000010000007461766331000000000000000100000000000000000000"
    "000000000000014000f000480000004800000000000000010000000000000000"
    "0000000000000000000000000000000000000018ffff00000026617663430142"
    "c01effe1000d6764001eacd940a02ff9610001000468ebef2001000467684200"
    "1e965201000468ce3c8000000014737474730000000000000001000000010000"
    "040000000014737473730000000000000001000000010000001c737473630000"
    "000000000001000000010000000100000001000000147374736f000000000000"
    "000100000030000001b46d6461740000000209"
)


def _fake_take_job(*, copies, shot_id, film_id, grouping, duration, quality, seed, cinema_batch) -> dict[str, Any]:
    global _fake_fail_next
    if not _TEST_ISOLATION:
        raise HTTPException(404, "Not found")
    if _fake_fail_next:
        _fake_fail_next = False
        raise HTTPException(502, "Fake producer failed")
    job_id = "fake" + uuid.uuid4().hex[:10]
    path = GALLERY / f"{job_id}.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    sample = Path(_TEST_ISOLATION["tmp"]) / "sample.mp4"
    path.write_bytes(sample.read_bytes() if sample.is_file() else _FAKE_MP4)
    scene_ids = [str(item.get("id") or "") for item in copies if str(item.get("id") or "")]
    piece_seconds = []
    for item in copies:
        try:
            piece_seconds.append(int(item.get("durationSec") or item.get("duration") or duration or 0))
        except (TypeError, ValueError):
            piece_seconds.append(int(duration or 0))
    chunk_seconds = piece_seconds[0] if piece_seconds else int(duration or 0)
    loaded_seconds = max(piece_seconds) if piece_seconds else int(duration or 0)
    combined_seconds = sum(piece_seconds) if piece_seconds else int(duration or 0)
    job = {
        "id": job_id,
        "status": "done",
        "progress": 100,
        "film_id": film_id,
        "shot_id": shot_id,
        "cinema_batch": cinema_batch,
        "continuum_scene_ids": scene_ids,
        "continuum_grouping": grouping if grouping in ("cuts", "chapter") else "cuts",
        "continuum_chunk_seconds": chunk_seconds,
        "quality": quality,
        "seed": seed,
        "local_path": str(path),
        "url": f"/api/gallery/{job_id}/video",
        "created_at": time.time(),
        "done_at": time.time(),
        "fake": True,
    }
    _jobs.append(job)
    _gallery.append({
        "id": job_id,
        "status": "done",
        "film_id": film_id,
        "local_path": str(path),
        "url": job["url"],
        "created_at": job["created_at"],
    })
    _save_gallery()
    _fake_produce_log.append({
        "job_id": job_id,
        "shot_id": shot_id,
        "scene_ids": scene_ids,
        "grouping": job["continuum_grouping"],
        "seed": seed,
        "chunk_seconds": chunk_seconds,
        "loaded_seconds": loaded_seconds,
        "combined_seconds": combined_seconds,
        "chunk_count": len(scene_ids),
    })
    return {"jobs": [job]}


@app.post("/api/test/fail-next")
async def test_fail_next():
    global _fake_fail_next
    if not _TEST_ISOLATION:
        raise HTTPException(404, "Not found")
    _fake_fail_next = True
    return {"ok": True}


@app.get("/api/test/produce-log")
async def test_produce_log():
    if not _TEST_ISOLATION:
        raise HTTPException(404, "Not found")
    return {"requests": list(_fake_produce_log), "isolation": {
        "data": str(DATA), "gallery": str(GALLERY), "input": str(COMFY_INPUT),
        "output": str(COMFY_OUTPUT), "comfy": COMFY_URL,
    }}


@app.post("/api/test/job")
async def test_job_create(body: dict[str, Any]):
    """Isolated-only job used to walk queued → running → done without Comfy."""
    if not _TEST_ISOLATION:
        raise HTTPException(404, "Not found")
    job_id = str((body or {}).get("id") or ("fake" + uuid.uuid4().hex[:10]))
    scene_ids = [str(item) for item in ((body or {}).get("continuum_scene_ids") or []) if str(item)]
    shot_id = str((body or {}).get("shot_id") or (scene_ids[0] if scene_ids else ""))
    if shot_id and shot_id not in scene_ids:
        scene_ids = [shot_id, *scene_ids]
    path = GALLERY / f"{job_id}.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    sample = Path(_TEST_ISOLATION["tmp"]) / "sample.mp4"
    path.write_bytes(sample.read_bytes() if sample.is_file() else _FAKE_MP4)
    job = {
        "id": job_id,
        "status": str((body or {}).get("status") or "queued"),
        "progress": 0,
        "film_id": str((body or {}).get("film_id") or ""),
        "shot_id": shot_id,
        "cinema_batch": str((body or {}).get("cinema_batch") or "testbatch"),
        "continuum_scene_ids": scene_ids or ([shot_id] if shot_id else []),
        "continuum_grouping": "cuts",
        "continuum_chunk_seconds": int((body or {}).get("continuum_chunk_seconds") or 5),
        "duration": float((body or {}).get("duration") or 5),
        "quality": "480",
        "seed": 1,
        "local_path": str(path),
        "url": f"/api/gallery/{job_id}/video",
        "created_at": time.time(),
        "fake": True,
        "lane": "director",
    }
    _jobs.append(job)
    return _job_list_row(job)


@app.post("/api/test/job/{job_id}")
async def test_job_status(job_id: str, body: dict[str, Any]):
    if not _TEST_ISOLATION:
        raise HTTPException(404, "Not found")
    job = next((item for item in _jobs if item.get("id") == job_id), None)
    if not job:
        raise HTTPException(404, "no job")
    status = str((body or {}).get("status") or job.get("status") or "queued")
    job["status"] = status
    job["progress"] = 100 if status == "done" else int((body or {}).get("progress") or job.get("progress") or 0)
    if status == "done":
        job["done_at"] = time.time()
        if not any(item.get("id") == job_id for item in _gallery):
            _gallery.append({
                "id": job_id,
                "status": "done",
                "film_id": job.get("film_id") or "",
                "local_path": job.get("local_path") or "",
                "url": job.get("url") or f"/api/gallery/{job_id}/video",
                "created_at": job.get("created_at"),
                "done_at": job["done_at"],
            })
            _save_gallery()
    return _job_list_row(job)


@app.post("/api/cinema/takes/produce")
async def cinema_produce_take(body: dict[str, Any]):
    """Queue only the selected scene's new alternatives. Does not change the edit selection."""
    lib = cinema.load()
    film_id = str((body or {}).get("film_id") or "")
    if not film_id or str(lib.get("film_id") or "") != film_id:
        raise HTTPException(409, "The film changed; refresh the page.")
    request_id = str((body or {}).get("request_id") or "").strip()
    if request_id and request_id in _take_requests:
        return _take_requests[request_id]
    shot_id = str((body or {}).get("shot_id") or "")
    inflight_key = film_id + ":" + shot_id
    if inflight_key in _take_inflight:
        raise HTTPException(409, "This take request is already queued.")
    _take_inflight.add(inflight_key)
    try:
        return await _cinema_produce_take_locked(body, lib, film_id, shot_id, request_id)
    finally:
        _take_inflight.discard(inflight_key)


async def _cinema_produce_take_locked(body, lib, film_id, shot_id, request_id):
    try:
        scope_kw = await _director_scope_kwargs(lib, str((body or {}).get("quality") or ""))
        plan = director_scope.plan_new_take(
            lib,
            shot_id,
            _phase3_jobs(),
            mode=str((body or {}).get("mode") or "same_angle"),
            framing_id=str((body or {}).get("framing_id") or ""),
            movement_id=str((body or {}).get("movement_id") or ""),
            count=int((body or {}).get("count") or 1),
            quality=str((body or {}).get("quality") or lib.get("quality") or ""),
            grouping=str((body or {}).get("grouping") or lib.get("continuum_grouping") or "cuts"),
            vary_seed=bool((body or {}).get("vary_seed")),
            pack=scope_kw["pack"],
            native_tail_ready=scope_kw["native_tail_ready"],
            resolved_text=str((body or {}).get("resolved_text") or ""),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if plan.get("conflicts") and not str((body or {}).get("resolved_text") or "").strip():
        raise HTTPException(409, "Camera conflict needs an edited preview.")
    source = next((job for job in _phase3_jobs() if str(job.get("id") or "") == plan.get("source_job")), None)
    silent = str((lib.get("audio") or {}).get("mode") or "") == "silent"
    start_index = director_scope.next_take_index(
        next(item for item in lib.get("shots") or [] if str(item.get("id") or "") == shot_id),
        _phase3_jobs(),
    )
    queued_jobs: list[dict[str, Any]] = []
    cinema_batch = str(uuid.uuid4())[:8]
    duration = int((source or {}).get("continuum_chunk_seconds") or lib.get("duration") or 5)
    quality = str((body or {}).get("quality") or (source or {}).get("quality") or lib.get("quality") or "480")
    grouping = str((body or {}).get("grouping") or lib.get("continuum_grouping") or "cuts")
    candidate_errors: list[dict[str, Any]] = []
    for offset in range(plan["count"]):
      try:
        copies = [dict(item) for item in plan["copies"]]
        if plan["mode"] == "director":
            copies = director_phase2.variation_shots(copies, start_index + offset, "director", target_id=shot_id)
        try:
            prompts = [director_identity.prompt_for_shot(item, lib, silent) for item in copies]
        except film_rules.FilmDirectionError as exc:
            raise HTTPException(400, str(exc)) from exc
        seed = int(plan["seed"] if plan["seed"] is not None else 1)
        if (body or {}).get("force_seed") is not None:
            seed = int((body or {}).get("force_seed"))
        elif plan.get("mode") == "seed_scan":
            scan = list(plan.get("scan_seeds") or [])
            if offset >= len(scan):
                raise HTTPException(400, "Seed scan candidate is missing")
            seed = int(scan[offset])
        elif plan["vary_seed"]:
            seed = director_phase2.take_seed(seed, start_index + offset, "seed", True)
        produce_body = CinemaProduceBody(
            shots=copies,
            duration=duration,
            aspect=str((source or {}).get("aspect") or lib.get("aspect") or "16:9"),
            quality=quality,
            steps=int((source or {}).get("steps") or 20),
            seed=seed,
            silent_audio=silent,
            seamless=True,
            seamless_backend="continuum",
            continuum_grouping=grouping if grouping in ("cuts", "chapter") else "cuts",
            take_count=1,
        )
        parent_ids = []
        full = lib.get("shots") or []
        for item in copies:
            parent = None
            if item.get("mode") == "continue":
                index = next((n for n, row in enumerate(full) if row.get("id") == item.get("id")), -1)
                previous = next((row for row in reversed(full[:max(index, 0)]) if str(row.get("text") or "").strip()), None)
                if previous:
                    parent = str(previous.get("selected_job") or "") or None
            parent_ids.append(parent)
        identity_plans = [director_phase2.merge_production_refs(
            item, lib, _asset_plan(prompt, item.get("bindings"), lib, shot=item), cinema.REFS_DIR
        ) for prompt, item in zip(prompts, copies)]
        if _TEST_ISOLATION:
            queued = _fake_take_job(
                copies=copies, shot_id=shot_id, film_id=film_id, grouping=grouping,
                duration=duration, quality=quality, seed=seed, cinema_batch=cinema_batch,
            )
        else:
            queued = await _queue_director_chains(
                body=produce_body, parsed=copies, prompts=prompts, lib=lib, audio=lib.get("audio") or {},
                cinema_batch=cinema_batch, silent=silent, purpose="short_film",
                reference_plans=identity_plans, parent_job_ids=parent_ids,
            )
        camera = ""
        camera_id = ""
        target = next((item for item in copies if str(item.get("id") or "") == shot_id), copies[0] if copies else {})
        camera = str(target.get("take_camera") or ((target.get("structured") or {}).get("camera") or ""))
        camera_id = str(target.get("take_camera_id") or "")
        for job in queued.get("jobs") or []:
            job["take_index"] = start_index + offset
            job["take_mode"] = plan["mode"]
            job["take_camera"] = camera
            job["take_camera_id"] = camera_id
            job["take_section_id"] = shot_id
            job["take_source_job"] = plan.get("source_job") or ""
            job["seed"] = seed
            job["film_id"] = film_id
            if source:
                for key in ("lora_id", "lora_name", "lora_strength", "lora_strengths", "sampler", "scheduler",
                            "sage_attention", "post_pass", "h3_models", "acceleration_settings", "steps",
                            "prompt", "aspect", "silent_audio"):
                    if source.get(key) not in (None, "", []):
                        job[key] = source.get(key)
            if plan.get("mode") == "seed_scan":
                job["take_scan_base"] = plan.get("scan_base")
                job["take_scan_seeds"] = list(plan.get("scan_seeds") or [])
            if bool((body or {}).get("expert_beta57")):
                job["sampler"] = "euler"
                job["scheduler"] = "beta57"
                job["expert_beta57"] = True
            queued_jobs.append(job)
      except HTTPException as exc:
        candidate_errors.append({"index": offset, "detail": str(exc.detail)})
        if not queued_jobs:
            raise
        break
      except Exception as exc:
        candidate_errors.append({"index": offset, "detail": str(exc)})
        if not queued_jobs:
            raise HTTPException(502, str(exc)) from exc
        break
    if queued_jobs:
        _save_jobs()
    if plan.get("mode") == "seed_scan" and plan.get("scan_base") is not None:
        lib["seed_scan_base"] = plan.get("scan_base")
        cinema.save(lib)
    result = {
        "ok": not candidate_errors,
        "jobs": queued_jobs,
        "count": len(queued_jobs),
        "plan": {key: plan[key] for key in plan if key != "copies"},
        "selected_job": next((item.get("selected_job") for item in lib.get("shots") or [] if item.get("id") == shot_id), ""),
        "auto_selected": False,
        "candidate_errors": candidate_errors,
    }
    if request_id:
        _take_requests[request_id] = result
    return result


@app.post("/api/cinema/takes/reproduce")
async def cinema_reproduce_take(body: dict[str, Any]):
    """Requeue one recorded take with the same seed and locked settings. Does not change the edit."""
    lib = cinema.load()
    film_id = str((body or {}).get("film_id") or "")
    if not film_id or str(lib.get("film_id") or "") != film_id:
        raise HTTPException(409, "The film changed; refresh the page.")
    request_id = str((body or {}).get("request_id") or "").strip()
    if request_id and request_id in _take_requests:
        return _take_requests[request_id]
    job_id = str((body or {}).get("job_id") or "")
    source = next((job for job in _phase3_jobs() if str(job.get("id") or "") == job_id), None)
    if not source:
        raise HTTPException(404, "Take not found")
    shot_id = str((body or {}).get("shot_id") or source.get("take_section_id") or source.get("shot_id") or "")
    nested = {
        "film_id": film_id,
        "shot_id": shot_id,
        "mode": "seed_scan" if source.get("take_mode") == "seed_scan" else str(source.get("take_mode") or "same_angle"),
        "count": 1,
        "quality": source.get("quality") or lib.get("quality") or "",
        "grouping": source.get("continuum_grouping") or lib.get("continuum_grouping") or "cuts",
        "request_id": "",
        "expert_beta57": bool(source.get("expert_beta57") or source.get("scheduler") == "beta57"),
        "resolved_text": "",
        "force_seed": source.get("seed"),
    }
    inflight_key = film_id + ":" + shot_id + ":repro:" + job_id
    if inflight_key in _take_inflight:
        raise HTTPException(409, "This take request is already queued.")
    _take_inflight.add(inflight_key)
    try:
        result = await _cinema_produce_take_locked(nested, lib, film_id, shot_id, "")
        for job in result.get("jobs") or []:
            job["seed"] = source.get("seed")
            for key in ("steps", "sampler", "scheduler", "lora_id", "lora_name", "lora_strength", "lora_strengths",
                        "prompt", "h3_models", "acceleration_settings", "expert_beta57"):
                if source.get(key) not in (None, "", []):
                    job[key] = source.get(key)
            job["take_reproduced_from"] = job_id
        if result.get("jobs"):
            _save_jobs()
        if request_id:
            _take_requests[request_id] = result
        return result
    finally:
        _take_inflight.discard(inflight_key)


@app.post("/api/cinema/history/undo")
async def cinema_history_undo():
    lib = cinema.load()
    try:
        director_phase3.undo_edit(lib)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cinema.save(lib)


@app.post("/api/cinema/history/redo")
async def cinema_history_redo():
    lib = cinema.load()
    try:
        director_phase3.redo_edit(lib)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cinema.save(lib)


@app.post("/api/cinema/regional-plan")
async def cinema_regional_plan(body: dict[str, Any]):
    lib = cinema.load()
    try:
        plan = director_phase3.regional_plan(lib, str((body or {}).get("shot_id") or ""), _phase3_jobs())
        plan = director_phase3.confirm_regional(
            plan,
            confirm=bool((body or {}).get("confirm")),
            start=(body or {}).get("start"),
            end=(body or {}).get("end"),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    plan["queued"] = False
    if not bool((body or {}).get("confirm")):
        return plan
    if not bool((body or {}).get("queue")):
        return plan
    shots = [
        shot for shot in (lib.get("shots") or [])
        if str(shot.get("id") or "") in set(plan.get("unit_ids") or [])
    ]
    if not shots:
        raise HTTPException(400, "No production unit to regenerate")
    director_phase3.mark_dependents(lib, plan)
    cinema.save(lib)
    seamless = cinema._clean_studio_mode(lib.get("studio_mode")) == "seamless"
    queued = await cinema_produce(CinemaProduceBody(
        shots=shots,
        setup=lib.get("setup") or {},
        audio=lib.get("audio") or {},
        duration=int(lib.get("duration") or 5),
        quality=str(lib.get("quality") or "736"),
        steps=int(lib.get("steps") or 20),
        seed=int(lib.get("seed") if lib.get("seed") is not None else -1),
        silent_audio=str((lib.get("audio") or {}).get("mode") or "") == "silent",
        link_continue=True,
        seamless=seamless,
        seamless_backend="continuum",
        prepare_sheets=False,
        image_provider=str(lib.get("image_provider") or "minimax"),
        take_count=1,
    ))
    plan["queued"] = True
    plan["kept_previous_takes"] = True
    plan["result"] = queued
    return plan


@app.get("/api/cinema/quality-review")
async def cinema_quality_review():
    return director_phase3.quality_review(cinema.load(), _phase3_jobs(), refs_dir=cinema.REFS_DIR)


@app.put("/api/cinema")
async def cinema_put(body: dict[str, Any]):
    try:
        return cinema.save_from_client(body or {})
    except cinema.CinemaConflict as exc:
        raise HTTPException(409, exc.payload) from exc


class CinemaIngestBody(BaseModel):
    text: str = ""
    model: Optional[str] = None
    duration: Optional[int] = None
    prompt_rewriter_enabled: bool = False


@app.get("/api/prompt-rewriter/status")
async def prompt_rewriter_status():
    """Status for LLM prompt optimize (legacy path name kept for the UI)."""
    ok = False
    try:
        ok = bool(await llm.healthy())
    except Exception:
        ok = False
    return {
        "available": ok,
        "runtime": "llm" if ok else "unavailable",
    }


@app.post("/api/prompt/rewrite")
async def prompt_rewrite(body: PromptRewriteBody):
    """Rewrite a Sahne prompt without queueing (LLM instruction polish)."""
    raw = (body.prompt or "").strip()
    if not raw:
        raise HTTPException(400, "no prompt")
    if not body.prompt_rewriter_enabled:
        return {"prompt": raw, "rewritten": False}
    if not await llm.healthy():
        raise HTTPException(503, "The Director LLM is not ready — set a model/key in Settings")
    out = await _rewrite_scene_text(
        raw,
        enabled=True,
        context=(body.context or "") + guidance_block(body.lora_names),
        require=True,
        duration=body.duration,
    )
    kept_original = out.strip() == raw
    motion = cinematic_craft.motion_conflicts(raw, out, request=raw)
    return {
        "prompt": out,
        "rewritten": not kept_original,
        "integrity_kept_original": kept_original and bool(raw),
        "motion_conflicts": motion.get("conflicts") or [],
    }


class DirectorPlanPreviewBody(BaseModel):
    prompt: str = ""
    task: str = "to_h3"
    shot_id: str = ""
    module: str = "scene"
    language: str = ""
    film_id: str = ""


class DirectorPlanApplyBody(BaseModel):
    token: str
    film_id: str = ""
    revision: str = ""


class DirectorOpsBody(BaseModel):
    request: str = ""
    film_id: str = ""
    ops: Optional[list[dict[str, Any]]] = None
    selected_shot_id: str = ""


class DurationPlanBody(BaseModel):
    film_seconds: Optional[int] = None
    clip_seconds: Optional[int] = None
    quality: str = ""
    grouping: str = ""
    hardware_known: bool = False
    hardware_allows_long: bool = False
    film_id: str = ""
    source: str = ""
    story: str = ""
    beats: Optional[list[dict[str, Any]]] = None
    user_modes: Optional[list[str]] = None
    scope: str = "append"
    selected_shot_ids: Optional[list[str]] = None
    target_chapter: str = ""


class DurationPlanApplyBody(BaseModel):
    token: str
    film_id: str = ""
    revision: str = ""
    scope: str = ""
    confirm_scope_change: bool = False


class ConcatSelectedBody(BaseModel):
    job_ids: list[str] = Field(default_factory=list)
    film_id: str = ""


@app.post("/api/director/plan/preview")
async def director_plan_preview(body: DirectorPlanPreviewBody):
    lib = cinema.load()
    if body.film_id and str(lib.get("film_id") or "") != body.film_id:
        raise HTTPException(409, "Film changed before the plan was built")
    shot_id = body.shot_id
    source = (body.prompt or "").strip()
    if not source and shot_id:
        shot = next((item for item in (lib.get("shots") or []) if str(item.get("id") or "") == shot_id), None)
        source = str((shot or {}).get("text") or "")
    if body.task == "consistency":
        report = director_plan.consistency_report(lib)
        report["stage"] = "awaiting_approval"
        return report
    if not source:
        raise HTTPException(400, "no prompt")
    if not await llm.healthy():
        raise HTTPException(503, "The Director LLM is not ready — set a model in Settings")
    try:
        model = await llm.resolve_model(None)

        async def completer(messages):
            return await llm.chat(
                model, messages, temperature=0.2, format_json=True, think=False, retries=1, num_predict=1200,
            )

        preview = await director_plan.arun_planner(
            source,
            task=body.task or "to_h3",
            lib=lib,
            shot_id=shot_id,
            module=body.module,
            completer=completer,
            language=body.language,
        )
    except GpuBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    preview["stage"] = "awaiting_approval" if preview.get("ok") else "plan_invalid"
    preview["planner"] = "model"
    return preview


@app.post("/api/director/plan/apply")
async def director_plan_apply(body: DirectorPlanApplyBody):
    lib = cinema.load()
    try:
        result = director_plan.apply_preview(body.token, lib, film_id=body.film_id or str(lib.get("film_id") or ""), revision=body.revision)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    saved = cinema.save(result["library"])
    return {"ok": True, "film_id": saved.get("film_id"), "undo": True}


@app.post("/api/director/plan/cancel")
async def director_plan_cancel(body: DirectorPlanApplyBody):
    return director_plan.cancel_preview(body.token)


@app.post("/api/director/plan/undo")
async def director_plan_undo():
    lib = cinema.load()
    try:
        restored = director_plan.undo_last(lib)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cinema.save(restored)


@app.post("/api/director/consistency")
async def director_consistency():
    return director_plan.consistency_report(cinema.load())


@app.post("/api/director/ops/preview")
async def director_ops_preview(body: DirectorOpsBody):
    lib = cinema.load()
    if body.film_id and body.film_id != str(lib.get("film_id") or ""):
        raise HTTPException(409, "Film changed")
    proposed = body.ops
    if proposed:
        for item in proposed:
            if str(item.get("op") or "") not in director_plan.ALLOWED_OPS:
                raise HTTPException(403, "unauthorized_op")
        return director_plan.preview_ops(
            lib, body.request, proposed, selected_shot_id=body.selected_shot_id, parser="proposed",
        )
    healthy = False
    try:
        healthy = bool(await llm.healthy())
    except Exception:
        healthy = False
    if not healthy:
        return director_plan.preview_ops(lib, body.request, None, selected_shot_id=body.selected_shot_id, parser="limited")
    try:
        model = await llm.resolve_model(None)
        messages = director_plan.build_ops_messages(body.request, lib, selected_shot_id=body.selected_shot_id)
        raw = await llm.chat(model, messages, temperature=0.1, format_json=True, think=False, retries=1, num_predict=800)
        try:
            parsed_reply = director_plan.parse_ops_reply(raw)
            parsed = {
                "ops": parsed_reply.get("ops") or [],
                "protected_shot_ids": parsed_reply.get("protected_shot_ids") or [],
                "errors": [],
                "question": parsed_reply.get("question") or "",
            }
            if parsed_reply.get("question") and not parsed["ops"]:
                parsed["errors"] = ["ambiguous_target"]
        except ValueError as exc:
            repair = director_plan.repair_plan_messages(messages, raw, [str(exc)])
            raw = await llm.chat(model, repair, temperature=0.1, format_json=True, think=False, retries=1, num_predict=800)
            try:
                parsed_reply = director_plan.parse_ops_reply(raw)
                parsed = {
                    "ops": parsed_reply.get("ops") or [],
                    "protected_shot_ids": parsed_reply.get("protected_shot_ids") or [],
                    "errors": [],
                    "question": parsed_reply.get("question") or "",
                }
            except ValueError as repair_exc:
                parsed = {"ops": [], "protected_shot_ids": [], "errors": [str(repair_exc)], "question": ""}
    except GpuBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    return director_plan.preview_ops(
        lib, body.request, None, selected_shot_id=body.selected_shot_id, parsed=parsed, parser="model",
    )


@app.post("/api/director/ops/apply")
async def director_ops_apply(body: DirectorPlanApplyBody):
    lib = cinema.load()
    try:
        result = director_plan.apply_ops(body.token, lib, film_id=body.film_id or str(lib.get("film_id") or ""), revision=body.revision)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    saved = cinema.save(result["library"])
    return {"ok": True, "film_id": saved.get("film_id"), "shots": len(saved.get("shots") or []), "undo": True}


def _duration_refs(lib: dict[str, Any]) -> list[str]:
    refs = []
    for shot in lib.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        for item in shot.get("bindings") or []:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("role") or "").strip()
                if name and name not in refs:
                    refs.append(name)
    return refs


def _project_film_seconds(lib: dict[str, Any]) -> int:
    total = 0
    for shot in lib.get("shots") or []:
        if isinstance(shot, dict):
            total += director_plan._shot_seconds(shot)
    return total or int(lib.get("duration") or 5)


@app.post("/api/cinema/duration-plan")
async def cinema_duration_plan(body: DurationPlanBody):
    lib = cinema.load()
    if body.film_id and body.film_id != str(lib.get("film_id") or ""):
        raise HTTPException(409, "Film changed")
    film_seconds = int(body.film_seconds or _project_film_seconds(lib))
    clip_seconds = int(body.clip_seconds or lib.get("duration") or 5)
    quality = body.quality or str(lib.get("quality") or "768")
    grouping = body.grouping or str(lib.get("continuum_grouping") or "cuts")
    source = (body.source or "").strip() or ("plan" if lib.get("shots") else "scene")
    beats = body.beats
    story_analyzed = False
    if source == "beats" and beats:
        story_analyzed = True
    elif source == "plan":
        beats = director_plan.beats_from_plan(lib)
        story_analyzed = bool(beats)
        source = "plan"
    elif source == "scene":
        story = (body.story or str(lib.get("script") or "")).strip()
        healthy = False
        try:
            healthy = bool(await llm.healthy())
        except Exception:
            healthy = False
        if story and not healthy:
            return {
                "ok": False,
                "source": "needs_manual",
                "story_analyzed": False,
                "manual_planning": True,
                "template_offered": True,
                "film_seconds": film_seconds,
                "clip_seconds": clip_seconds,
                "requested_clip_seconds": clip_seconds,
                "quality": quality,
                "grouping": grouping,
                "sections": [],
                "warnings": ["No model is available, so the story was not analyzed. Plan by hand or use the time template."],
                "produce": False,
                "film_id": lib.get("film_id"),
                "revision": director_plan.film_revision(lib),
            }
        if story and healthy:
            try:
                model = await llm.resolve_model(None)
                messages = [
                    {"role": "system", "content": "Return JSON only: {\"beats\":[{\"seconds\":5,\"location\":\"\",\"event\":\"\",\"time\":\"\",\"continue_move\":false}]}. Do not invent unsupported durations."},
                    {"role": "user", "content": json.dumps({"story": story, "film_seconds": film_seconds, "clip_seconds": clip_seconds}, ensure_ascii=False)},
                ]
                raw = await llm.chat(model, messages, temperature=0.2, format_json=True, think=False, retries=1, num_predict=800)
                parsed = director_plan.parse_model_plan(raw)
                beats = parsed.get("beats") if isinstance(parsed.get("beats"), list) else []
                story_analyzed = bool(beats)
            except GpuBusy as exc:
                raise HTTPException(409, str(exc)) from exc
            except Exception:
                beats = []
                story_analyzed = False
        if not story_analyzed:
            source = "needs_manual"
    plan = director_plan.duration_plan(
        film_seconds=film_seconds,
        clip_seconds=clip_seconds,
        quality=quality,
        grouping=grouping,
        hardware_known=body.hardware_known,
        hardware_allows_long=body.hardware_allows_long,
        user_modes=body.user_modes,
        references=_duration_refs(lib),
        beats=beats,
        source="beats" if story_analyzed and source == "beats" else source,
        story_analyzed=story_analyzed and source in ("beats", "scene", "plan"),
    )
    if source == "plan":
        plan["source"] = "plan"
        plan["story_analyzed"] = False
    scope_kw = await _director_scope_kwargs(lib, quality)
    pack = director_scope.queue_pack(quality, scope_kw["native_tail_ready"], scope_kw["pack"])
    preview = director_plan.preview_duration_plan(
        lib,
        plan,
        scope=body.scope or "append",
        selected_shot_ids=body.selected_shot_ids,
        target_chapter=body.target_chapter,
        pack=pack,
    )
    preview["film_id"] = lib.get("film_id")
    preview["revision"] = director_plan.film_revision(lib)
    return preview


@app.post("/api/cinema/duration-plan/apply")
async def cinema_duration_plan_apply(body: DurationPlanApplyBody):
    lib = cinema.load()
    try:
        result = director_plan.apply_duration_plan(
            body.token,
            lib,
            film_id=body.film_id or str(lib.get("film_id") or ""),
            revision=body.revision,
            scope=body.scope,
            confirm_scope_change=bool(body.confirm_scope_change),
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    saved = cinema.save(result["library"])
    return {"ok": True, "film_id": saved.get("film_id"), "plan": saved.get("duration_plan"), "produced": False, "undo": True}


@app.post("/api/cinema/concat-selected")
async def cinema_concat_selected(body: ConcatSelectedBody):
    lib = cinema.load()
    if body.film_id and body.film_id != str(lib.get("film_id") or ""):
        raise HTTPException(409, "Film changed")
    jobs = {str(job.get("id") or ""): job for job in _jobs}
    paths = []
    for job_id in body.job_ids:
        job = jobs.get(job_id)
        if not job or str(job.get("status") or "") != "done":
            raise HTTPException(400, f"missing or failed clip: {job_id}")
        path = Path(str(job.get("local_path") or ""))
        if not path.is_file():
            raise HTTPException(400, f"missing clip file: {job_id}")
        paths.append(str(path))
    CINEMA_FINALS.mkdir(parents=True, exist_ok=True)
    out = CINEMA_FINALS / f"{lib.get('film_id') or 'film'}_selected.mp4"
    try:
        result = await asyncio.to_thread(director_plan.concat_selected, paths, str(out))
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc
    return result


class TimelineValidateBody(BaseModel):
    beats: str = ""
    duration: int = 5
    action: str = ""
    opening_frame: str = ""
    ending_frame: str = ""
    mode: str = "t2v"
    prev_ending_frame: str = ""
    prev_location: str = ""
    location: str = ""
    character: str = ""
    important: str = ""
    repair: bool = False


@app.post("/api/cinema/validate-timeline")
async def cinema_validate_timeline(body: TimelineValidateBody):
    """Hard timeline checks + optional semantic continuity warnings (not facts)."""
    dur = int(body.duration or 5)
    if dur not in (2, 3, 4, 5, 6, 8, 10, 15):
        dur = 5
    structured = {
        "beats": body.beats,
        "action": body.action,
        "opening_frame": body.opening_frame,
        "ending_frame": body.ending_frame,
        "location": body.location,
        "character": body.character,
        "important": body.important,
    }
    check = cinematic_craft.validate_timeline(body.beats, dur, require_full=True)
    repaired = None
    if body.repair and not check["ok"]:
        ensured = cinematic_craft.ensure_second_timeline(structured, dur, repair=True)
        repaired = str(ensured.get("beats") or "")
        check = cinematic_craft.validate_timeline(repaired, dur, require_full=True)
        structured["beats"] = repaired
    warnings = list(check.get("warnings") or [])
    if body.prev_ending_frame or body.prev_location:
        warnings.extend(
            cinematic_craft.continuity_warnings(
                {
                    "ending_frame": body.prev_ending_frame,
                    "location": body.prev_location,
                    "important": "",
                    "action": "",
                },
                structured,
                mode=body.mode,
            )
        )
    return {
        "ok": bool(check.get("ok")),
        "errors": check.get("errors") or [],
        "warnings": warnings,
        "duration": dur,
        "beats": repaired if repaired is not None else body.beats,
        "repaired": repaired is not None,
        "rows": check.get("rows") or [],
    }


class BeatRewriteBody(BaseModel):
    beats: str = ""
    duration: int = 5
    second_index: int = 0
    context: str = ""
    action: str = ""
    camera: str = ""


@app.post("/api/cinema/rewrite-beat")
async def cinema_rewrite_beat(body: BeatRewriteBody):
    """Rewrite a single local-second row; does not rewrite the whole prompt."""
    dur = int(body.duration or 5)
    if dur not in (2, 3, 4, 5, 6, 8, 10, 15):
        dur = 5
    idx = max(0, min(dur - 1, int(body.second_index or 0)))
    rows = cinematic_craft.parse_beats(body.beats, dur)
    by_start = {int(r["start"]): r for r in rows if float(r["start"]) == int(r["start"])}
    if not await llm.healthy():
        # Deterministic local repair without LLM
        scaffold = cinematic_craft.parse_beats(
            cinematic_craft.scaffold_second_rows(
                dur, beat=body.action, action=body.action, camera=body.camera
            ),
            dur,
        )
        for r in scaffold:
            by_start.setdefault(int(r["start"]), r)
        if idx in by_start or scaffold:
            target = next((r for r in scaffold if int(r["start"]) == idx), None)
            if target:
                by_start[idx] = target
        ordered = [by_start[i] for i in range(dur) if i in by_start]
        return {"beats": cinematic_craft.format_second_rows(ordered), "second_index": idx, "llm": False}
    model = await llm.resolve_model(None)
    current = by_start.get(idx, {"start": idx, "end": idx + 1, "body": ""})
    sys = (
        "Rewrite ONLY this one local-second film row for MiniMax H3. "
        "Return JSON {\"body\": \"...\"} with one English sentence cluster covering "
        "body motion, camera angle+move, environment, character state, and sound for "
        f"seconds {idx}–{idx + 1} only. Do not invent a new story or change other seconds."
    )
    user = json.dumps(
        {
            "second": f"{idx}-{idx + 1}",
            "current_body": current.get("body"),
            "action_summary": body.action,
            "camera": body.camera,
            "context": (body.context or "")[:1500],
            "full_beats": body.beats[:4000],
        },
        ensure_ascii=False,
    )
    raw = await llm.chat(
        model,
        [{"role": "system", "content": sys}, {"role": "user", "content": user}],
        temperature=0.35,
        think=False,
        format_json=True,
        retries=1,
        num_predict=512,
    )
    payload = extract_json_object(raw) or {}
    body_txt = str(payload.get("body") or "").strip()
    if not body_txt:
        raise HTTPException(502, "Beat rewrite returned empty body")
    by_start[idx] = {"start": idx, "end": idx + 1, "body": body_txt}
    for i in range(dur):
        by_start.setdefault(i, {"start": i, "end": i + 1, "body": f"Hold established state at {i}–{i + 1}s."})
    ordered = [by_start[i] for i in range(dur)]
    return {"beats": cinematic_craft.format_second_rows(ordered), "second_index": idx, "llm": True}


@app.post("/api/cinema/ingest")
async def cinema_ingest(body: CinemaIngestBody):
    """Paste a role/screenplay → LLM fills cinema characters, locations, shots."""
    raw = (body.text or "").strip()
    if len(raw) < 40:
        raise HTTPException(400, "The role text is too short — paste a script with scenes / characters")
    if not await llm.healthy():
        raise HTTPException(503, "The Director LLM is not ready — add a key in Settings (top right)")
    model = await llm.resolve_model(body.model or _director_model)
    clip = int(body.duration or cinema.load().get("duration") or 5)
    if clip not in (4, 5, 6, 8, 10, 15):
        clip = 5
    sys_msg = (
        "You turn a pasted screenplay / role text into a production bible for MiniMax H3. "
        "Reply with JSON only. Schema:\n"
        '{"title":"","logline":"","characters":[{"name":"","notes":"look/wardrobe","voice":"speaking voice"}],'
        '"locations":[{"name":"","notes":"set/time/light"}],'
        '"shots":[{"text":"cinematic SCENE paragraph naming characters and locations","mode":"t2v"|"continue"}]}\n'
        "Rules: keep character names short and unique (Arthur, not The Young Knight). "
        f"Each shot is one {clip}s H3 clip. First shot mode t2v, later shots continue "
        f"ONLY when the same cinema character name carries over; cutaway / new cast → t2v. "
        f"When a character appears, write their cinema card name verbatim.\n"
        "Shot text must mention character and location names exactly as in characters[]. "
        "20–40 shots max. No markdown."
    ) + _prompt_optimize_instruction(body.prompt_rewriter_enabled)
    user_msg = f"Rol metni / senaryo:\n\n{raw[:24000]}"
    try:
        reply = await llm.chat(
            model,
            [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.4,
            format_json=True,
            num_predict=8192,
        )
    except Exception as e:
        raise HTTPException(502, f"Director LLM error ({llm.provider()}): {e}") from e
    parsed = extract_json_object(reply) or {}
    brief = parsed.get("brief") if isinstance(parsed.get("brief"), dict) else parsed
    if not isinstance(brief, dict):
        brief = {}
    if not brief.get("shots") and not brief.get("characters"):
        brief = {
            "title": "",
            "characters": [],
            "locations": [],
            "shots": [{"text": t, "mode": "t2v" if i == 0 else "continue"} for i, t in enumerate(cinema.split_shots(raw))],
        }
    out = cinema.apply_ingest(brief, raw)
    slog.info(
        "cinema ingest",
        chars=len(out.get("characters") or []),
        locs=len(out.get("locations") or []),
        shots=len(out.get("shots") or []),
    )
    return {"ok": True, "cinema": out}


class CinemaGenerateShotsBody(BaseModel):
    model: Optional[str] = None
    duration: Optional[int] = None
    shot_count: Optional[int] = None
    logline: Optional[str] = None
    prompt_rewriter_enabled: bool = False


class CinemaDirectorBody(BaseModel):
    """Studio-native director: FAZ A outline → FAZ B per-shot SCENE → cinema.shots."""
    model: Optional[str] = None
    duration: Optional[int] = None
    shot_count: Optional[int] = None
    total_seconds: Optional[int] = None
    logline: Optional[str] = None
    prompt_rewriter_enabled: bool = False
    stream: bool = True
    lora_names: list[str] = Field(default_factory=list, max_length=5)
    ui_lang: Optional[str] = None


def _brief_from_cinema_board(
    lib: dict,
    *,
    clip: int,
    shot_count: int,
    total_seconds: Optional[int] = None,
    logline: str = "",
) -> dict:
    """Map cinema cards → FilmBrief seed for two-phase director."""
    chars = []
    for c in lib.get("characters") or []:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or "").strip()
        if not name:
            continue
        desc = str(c.get("notes") or c.get("description") or c.get("card") or "").strip()
        chars.append({"name": name, "description": desc or "consistent look and wardrobe"})
    locs = []
    for loc in lib.get("locations") or []:
        if not isinstance(loc, dict):
            continue
        name = str(loc.get("name") or "").strip()
        if not name:
            continue
        desc = str(loc.get("notes") or loc.get("description") or "").strip()
        locs.append({"name": name, "description": desc or "consistent set lighting"})
    setup = lib.get("setup") if isinstance(lib.get("setup"), dict) else {}
    purpose = str(setup.get("purpose") or lib.get("purpose") or "short_film").strip()
    if purpose in ("auto", ""):
        purpose = "short_film"
    style = str(setup.get("style") or lib.get("visualStyle") or "realistic").strip()
    if style in ("auto", ""):
        style = "realistic"
    silent = bool(
        (lib.get("audio") or {}).get("mode") == "silent"
        or purpose in ("music_video", "music-video")
    )
    ll = (
        logline
        or str(lib.get("logline") or "").strip()
        or str(lib.get("title") or "").strip()
        or "Cinema studio film from locked cast and locations."
    )
    need = max(1, int(shot_count))
    total = int(total_seconds) if total_seconds else need * clip
    brief = {
        "purpose": purpose,
        "visualStyle": style,
        "clipDurationSec": clip,
        "aspect": "16:9",
        "logline": ll,
        "totalDurationSec": total,
        "expectedShotCount": need,
        "characters": chars,
        "locations": locs,
        "shots": [],
        "shotOutline": [],
        "silentAudio": silent,
    }
    role = str(lib.get("role_script") or lib.get("script") or "").strip()
    if role and len(role) > 40:
        brief["roleHint"] = role[:6000]
    return validate_brief(brief)


async def _cinema_director_run(body: CinemaDirectorBody, on_status=None) -> dict:
    """Run FAZ A + FAZ B against cinema board; write full SCENE shots into cinema.json."""
    lib = cinema.load()
    chars = [
        c
        for c in (lib.get("characters") or [])
        if isinstance(c, dict) and str(c.get("name") or "").strip()
    ]
    locs = [
        c
        for c in (lib.get("locations") or [])
        if isinstance(c, dict) and str(c.get("name") or "").strip()
    ]
    role = str(lib.get("role_script") or "").strip()
    if not chars and not locs and len(role) < 40:
        raise HTTPException(
            400,
            "Add a character/location card or paste a role text first",
        )
    if not await llm.healthy():
        raise HTTPException(503, "The Director LLM is not ready — add a key in Settings (top right)")
    model = await llm.resolve_model(body.model or _director_model)
    clip = int(body.duration or lib.get("duration") or 5)
    if clip not in ALLOWED_DURATIONS:
        clip = 5
    n = int(body.shot_count or 0)
    if n < 1:
        if body.total_seconds:
            n = expected_shot_count(int(body.total_seconds), clip)
        else:
            n = max(4, min(24, 6 + len(chars) * 2))
    n = max(1, min(40, n))

    def _status(text: str) -> None:
        if on_status:
            try:
                on_status({"type": "status", "text": text})
            except Exception:
                pass
        _emit_director_status(text)

    _status(f"Stüdyo yönetmeni — {n} shot iskeleti hazırlanıyor…")
    brief = _brief_from_cinema_board(
        lib,
        clip=clip,
        shot_count=n,
        total_seconds=body.total_seconds,
        logline=str(body.logline or "").strip(),
    )
    brief["lora_names"] = body.lora_names
    # If no cast yet but role text exists, seed characters via outline LLM
    if not brief.get("characters") and role:
        brief["logline"] = brief.get("logline") or role[:240]

    # Temporarily bind progress sink for FAZ B status lines
    token = None
    if on_status:
        token = _director_progress.set(on_status)
    lang_token = _director_ui_lang.set(normalize_ui_lang(getattr(body, "ui_lang", None)))
    try:
        brief = await _expand_brief_shots(brief, model)
    finally:
        _director_ui_lang.reset(lang_token)
        if token is not None:
            _director_progress.reset(token)

    if not brief.get("shots"):
        raise HTTPException(502, "The Director could not produce shots")

    thin = int(brief.get("thinShotCount") or 0)
    shots = brief.get("shots") or []
    thin_real = sum(
        1
        for i, s in enumerate(shots)
        if isinstance(s, dict)
        and not score_h3_prompt(
            s.get("h3Prompt") or "",
            index=i,
            silent=bool(brief.get("silentAudio")),
            shot=s,
        )["ok"]
    )
    if thin_real > max(1, len(shots) // 3):
        raise HTTPException(
            502,
            f"Director quality gate: {thin_real}/{len(shots)} shots stayed generic/weak. "
            "Use a stronger LLM and try again (Settings → model) — thin filler is not queued.",
        )

    out = cinema.ingest_from_director_brief(brief, role_script=role)
    if brief.get("shotOutline"):
        data = cinema.load()
        data["shotOutline"] = brief["shotOutline"]
        out = cinema.save(data)
    slog.info(
        "cinema director",
        shots=len(out.get("shots") or []),
        outline=len(brief.get("shotOutline") or []),
        chars=len(out.get("characters") or []),
    )
    return {
        "ok": True,
        "cinema": out,
        "brief": brief,
        "shot_count": len(out.get("shots") or []),
        "outline": brief.get("shotOutline") or [],
    }


@app.post("/api/cinema/director")
async def cinema_director(body: CinemaDirectorBody):
    """One-click studio director: outline → per-shot SCENE → fill cinema shot list."""
    if body.stream:
        q: asyncio.Queue = asyncio.Queue()

        def on_progress(ev: dict[str, Any]) -> None:
            try:
                q.put_nowait(ev if isinstance(ev, dict) else {"type": "status", "text": str(ev)})
            except Exception:
                pass

        async def produce() -> None:
            try:
                result = await _cinema_director_run(body, on_status=on_progress)
                await q.put({"type": "result", "data": result})
            except HTTPException as e:
                await q.put(
                    {"type": "error", "detail": e.detail, "status": e.status_code}
                )
            except Exception as e:
                await q.put({"type": "error", "detail": str(e)})
            finally:
                await q.put(None)

        async def event_gen():
            task = asyncio.create_task(produce())
            yield (
                "data: "
                + json.dumps(
                    {"type": "status", "text": "Stüdyo yönetmeni başlıyor…"},
                    ensure_ascii=False,
                )
                + "\n\n"
            )
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    yield (
                        "data: "
                        + json.dumps({"type": "heartbeat", "t": int(time.time())})
                        + "\n\n"
                    )
                    if task.done():
                        while not q.empty():
                            ev = q.get_nowait()
                            if ev is None:
                                break
                            yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
                        break
                    continue
                if ev is None:
                    break
                yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
            try:
                await task
            except Exception:
                pass

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    return await _cinema_director_run(body)


@app.post("/api/cinema/generate-shots")
async def cinema_generate_shots(body: CinemaGenerateShotsBody):
    """LLM writes shot list from existing cinema cast/locations only (studio production)."""
    lib = cinema.load()
    chars = [c for c in (lib.get("characters") or []) if isinstance(c, dict) and str(c.get("name") or "").strip()]
    locs = [c for c in (lib.get("locations") or []) if isinstance(c, dict) and str(c.get("name") or "").strip()]
    if not chars and not locs:
        raise HTTPException(400, "Add a character or location card first")
    if not await llm.healthy():
        raise HTTPException(503, "The Director LLM is not ready — add a key in Settings (top right)")
    model = await llm.resolve_model(body.model or _director_model)
    clip = int(body.duration or lib.get("duration") or 5)
    if clip not in (4, 5, 6, 8, 10, 15):
        clip = 5
    n = int(body.shot_count or 0)
    if n < 1:
        n = max(4, min(24, 6 + len(chars) * 2))
    n = max(2, min(40, n))
    removed: set[str] = set()
    for sess in (_sessions or {}).values():
        removed |= _session_removed_names(sess)
    board = format_cinema_board(lib, full=True)
    sys_msg = (
        "You are MiniMax H3 Cinema Studio shot writer. "
        "Read the studio board and write ONLY a shot list. Reply with JSON only:\n"
        '{"shots":[{"text":"cinematic SCENE paragraph","sectionId":"scene-1","mode":"t2v"|"continue"}]}\n'
        f"Each shot is one {clip}s clip. Group uninterrupted beats with one sectionId: the first is t2v and later shots are continue. "
        f"A new location, time, or action starts a new sectionId with t2v; the same character alone never makes it continue. "
        "A camera angle change is t2v; continue means the same shot keeps rolling and its text describes how the same camera move goes on. "
        "Use 1-3 continue shots after each t2v, and never put cuts or a montage inside one shot. "
        f"Use cinema character names exactly as on the board.\n"
        f"Write exactly {n} shots. "
        "Use character and location names EXACTLY as on the board. "
        "Do not invent new characters or locations. Do not modify cast cards. No markdown."
    ) + _prompt_optimize_instruction(body.prompt_rewriter_enabled)
    if removed:
        sys_msg += (
            "\nDo not use these removed names: " + ", ".join(sorted(removed)) + "."
        )
    user_bits = [board or "(empty board)"]
    title = str(lib.get("title") or "").strip()
    logline = str(body.logline or "").strip()
    if title:
        user_bits.insert(0, f"Film title: {title}")
    if logline:
        user_bits.insert(0, f"Logline / brief: {logline}")
    role = str(lib.get("role_script") or lib.get("script") or "").strip()
    if role and len(role) > 40:
        user_bits.append("Optional role text (tone only; cast board wins):\n" + role[:8000])
    try:
        reply = await llm.chat(
            model,
            [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": "\n\n".join(user_bits)},
            ],
            temperature=0.45,
            format_json=True,
            num_predict=8192,
        )
    except Exception as e:
        raise HTTPException(502, f"Director LLM error ({llm.provider()}): {e}") from e
    parsed = extract_json_object(reply) or {}
    raw_shots = parsed.get("shots") if isinstance(parsed, dict) else None
    if not isinstance(raw_shots, list) or not raw_shots:
        raise HTTPException(502, "The LLM did not return a shot list")
    new_shots: list[dict[str, Any]] = []
    for i, item in enumerate(raw_shots[:n]):
        if isinstance(item, dict):
            text = str(item.get("text") or item.get("h3Prompt") or item.get("prompt") or "").strip()
            mode = str(item.get("mode") or "t2v").lower()
        else:
            text = str(item or "").strip()
            mode = "t2v"
        if not text:
            continue
        if mode not in ("continue", "devam", "i2v", "last_frame"):
            mode = "t2v"
        else:
            mode = "continue"
        if not new_shots:
            mode = "t2v"
        section_id = str(item.get("sectionId") or item.get("section_id") or "").strip() if isinstance(item, dict) else ""
        new_shots.append({"id": str(uuid.uuid4())[:8], "text": text, "mode": mode, "section_id": section_id})
    if not new_shots:
        raise HTTPException(502, "No valid shot")
    # Normalize the model output into explicit section chains. A new section never
    # inherits the prior section's last frame, even if the same cast is present.
    previous_section = ""
    section_number = 0
    for i, shot in enumerate(new_shots):
        requested = str(shot.get("mode") or "").strip().lower() == "continue"
        section_id = str(shot.get("section_id") or "").strip()
        if not section_id:
            if i and requested and previous_section:
                section_id = previous_section
            else:
                section_number += 1
                section_id = f"scene-{section_number}"
        same_section = bool(i and section_id == previous_section)
        shot["section_id"] = section_id
        shot["mode"] = "continue" if same_section and requested else "t2v"
        previous_section = section_id
    lib["shots"] = new_shots
    lib["script"] = "\n\n---\n\n".join(s["text"] for s in new_shots)
    lib["duration"] = clip
    cinema.save(lib)
    slog.info("cinema generate-shots", shots=len(new_shots), chars=len(chars), locs=len(locs))
    return {"ok": True, "cinema": lib, "shot_count": len(new_shots)}


@app.post("/api/cinema/character")
async def cinema_add_character(body: dict[str, Any]):
    return cinema.upsert_asset("character", body or {})


@app.patch("/api/cinema/character/{asset_id}")
async def cinema_patch_character(asset_id: str, body: dict[str, Any]):
    updated = cinema.update_asset("character", asset_id, body or {})
    if not updated:
        raise HTTPException(404, "no character")
    return updated


@app.delete("/api/cinema/character/{asset_id}")
async def cinema_del_character(asset_id: str):
    data = cinema.load()
    found = next((x for x in (data.get("characters") or []) if str(x.get("id") or "") == str(asset_id)), None)
    name = str((found or {}).get("name") or "").strip()
    if not cinema.delete_asset("character", asset_id):
        raise HTTPException(404, "no character")
    _remember_removed_asset("character", name, asset_id)
    return {"ok": True, "id": asset_id}


@app.post("/api/cinema/location")
async def cinema_add_location(body: dict[str, Any]):
    return cinema.upsert_asset("location", body or {})


@app.patch("/api/cinema/location/{asset_id}")
async def cinema_patch_location(asset_id: str, body: dict[str, Any]):
    updated = cinema.update_asset("location", asset_id, body or {})
    if not updated:
        raise HTTPException(404, "no location")
    return updated


@app.delete("/api/cinema/location/{asset_id}")
async def cinema_del_location(asset_id: str):
    data = cinema.load()
    found = next((x for x in (data.get("locations") or []) if str(x.get("id") or "") == str(asset_id)), None)
    name = str((found or {}).get("name") or "").strip()
    if not cinema.delete_asset("location", asset_id):
        raise HTTPException(404, "no location")
    _remember_removed_asset("location", name, asset_id)
    return {"ok": True, "id": asset_id}


class CinemaMuxBody(BaseModel):
    batch_id: Optional[str] = None
    score_id: Optional[str] = None
    score_volume: Optional[float] = None
    job_ids: Optional[list[str]] = None
    level_audio: bool = True
    color_match: bool = True


class ClipsConcatBody(BaseModel):
    job_ids: list[str] = Field(..., min_length=2)
    batch_id: Optional[str] = None
    title: Optional[str] = None
    level_audio: bool = True
    color_match: bool = True

    @field_validator("job_ids", mode="before")
    @classmethod
    def _coerce_job_ids(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        return []


def _job_record(job_id: str) -> Optional[dict]:
    jid = (job_id or "").strip()
    if not jid:
        return None
    for j in _jobs:
        if str(j.get("id") or "") == jid:
            return j
    for g in _gallery:
        if str(g.get("id") or "") == jid:
            return g
    return None


async def _paths_for_job_ids(job_ids: list[str]) -> list[Path]:
    ids = [str(x).strip() for x in (job_ids or []) if str(x).strip()]
    if len(ids) < 2:
        raise HTTPException(400, "select at least 2 clips")
    paths: list[Path] = []
    for jid in ids:
        rec = _job_record(jid)
        if not rec:
            raise HTTPException(404, f"clip not found: {jid[:8]}")
        st = str(rec.get("status") or "done").lower()
        if st in ("queued", "running"):
            raise HTTPException(400, f"clip is still rendering: {jid[:8]}")
        if st in ("error", "cancelled"):
            raise HTTPException(400, f"clip failed: {jid[:8]}")
        try:
            paths.append(await _ensure_job_video(rec))
        except Exception:
            gal = GALLERY / f"{jid}.mp4"
            if not gal.exists():
                raise HTTPException(400, f"clip video missing: {jid[:8]}")
            paths.append(gal)
    return paths


def _cinema_batch_items(batch_id: str) -> list[dict]:
    bid = (batch_id or "").strip()
    if not bid:
        return []
    seen: set[str] = set()
    items: list[dict] = []
    for src in (_jobs, _gallery):
        for j in src:
            jid = str(j.get("id") or "")
            if not jid or jid in seen:
                continue
            if str(j.get("cinema_batch") or "") != bid:
                continue
            seen.add(jid)
            items.append(j)
    items.sort(
        key=lambda j: (
            int(j.get("batch_index") or 0),
            float(j.get("created_at") or j.get("done_at") or 0),
        )
    )
    return items


async def _cinema_clip_paths(batch_id: str) -> list[Path]:
    items = _cinema_batch_items(batch_id)
    if not items:
        raise HTTPException(404, "no clips belong to this film")
    pending = [j for j in items if j.get("status") in ("queued", "running")]
    if pending:
        raise HTTPException(
            400, f"{len(pending)} shots are still rendering — join when they finish"
        )
    paths: list[Path] = []
    for j in items:
        if j.get("status") in ("error", "cancelled", "queued", "running"):
            continue
        jid = str(j.get("id") or "")
        rec = _clip_record(jid) or dict(j)
        rec["id"] = jid
        try:
            paths.append(await _ensure_job_video(rec))
        except Exception:
            gal = GALLERY / f"{jid}.mp4"
            if not gal.exists():
                raise HTTPException(400, f"clip video missing: {jid[:8]}")
            paths.append(gal)
    if not paths:
        raise HTTPException(400, "no finished clips to join")
    return paths


async def _mix_cinema_batch(
    batch_id: str,
    score_id: str,
    score_volume: float = 0.16,
    *,
    level_audio: bool = True,
    color_match: bool = True,
) -> dict:
    try:
        meta = load_meta(MUSIC, score_id)
    except FileNotFoundError:
        raise HTTPException(404, "film music file is missing — upload it again")
    audio_path = Path(meta.get("path") or "")
    if not audio_path.exists():
        raise HTTPException(404, "film music file is missing — upload it again")
    paths = await _cinema_clip_paths(batch_id)
    CINEMA_FINALS.mkdir(parents=True, exist_ok=True)
    out = CINEMA_FINALS / f"{batch_id}_final.mp4"
    report: dict = {}
    await asyncio.to_thread(
        concat_keep_audio_mix_score,
        video_paths=paths,
        audio_path=audio_path,
        out_path=out,
        score_volume=score_volume,
        level_audio=level_audio,
        color_match=color_match,
        report=report,
    )
    return {
        "ok": True,
        "batch_id": batch_id,
        "clips": len(paths),
        "final_url": f"/api/cinema/final/{batch_id}",
        "polish": report,
    }


async def _maybe_auto_mux_cinema(job: dict) -> None:
    bid = str(job.get("cinema_batch") or "").strip()
    if not bid:
        return
    items = _cinema_batch_items(bid)
    if not items or any(j.get("status") in ("queued", "running") for j in items):
        return
    if not any(j.get("status") == "done" for j in items):
        return
    lib = cinema.load()
    audio = cinema._clean_audio(lib.get("audio"))
    if str(audio.get("auto_muxed") or "") == bid:
        return
    score = str(audio.get("score_id") or job.get("score_id") or "").strip()
    if not score:
        return
    result = await _mix_cinema_batch(bid, score)
    audio["auto_muxed"] = bid
    audio["last_batch"] = bid
    lib["audio"] = audio
    cinema.save(lib)
    slog.info("cinema auto mux", batch=bid, clips=result.get("clips"))


async def _queue_cinema_seamless(
    *,
    body: CinemaProduceBody,
    parsed: list[dict],
    prompts: list[str],
    lib: dict,
    audio: dict,
    cinema_batch: str,
    silent: bool,
    purpose: str,
    reference_plans: Optional[list[dict]] = None,
    parent_job_ids: Optional[list[Optional[str]]] = None,
) -> dict:
    """Queue native Multishot or Continuum takes with scoped scene references."""
    use_continuum = body.seamless_backend == 'continuum'
    if body.seamless_backend not in ('multishot', 'continuum'):
        raise HTTPException(400, 'Unknown seamless backend')
    if use_continuum and (body.duration < 4 or body.duration > 15):
        raise HTTPException(400, 'Continuum requires 4–15 second chunks')
    if use_continuum and not (await workflow_capabilities())['continuum_ready']:
        raise HTTPException(409, 'Continuum is not loaded')
    if not use_continuum and not detect_multishot_pack(COMFY_ROOT):
        raise HTTPException(
            400,
            "H3 Multishot package is missing — Pinokio: Download Models → H3 Multishot, then Stop → Start",
        )
    if not parsed:
        raise HTTPException(400, "No script / shots")
    pack = body.continuum_max_chunks if use_continuum else max(1, int(MULTISHOT_MAX_SHOTS))
    grouping = getattr(body, 'continuum_grouping', 'cuts')
    chunks = (continuum.director_takes(parsed, prompts, pack=pack, grouping=grouping) if use_continuum
              else cinema.group_seamless_takes(parsed, prompts, pack=pack))
    take_total = len(chunks)
    w, h = resolve_size(body.aspect, body.quality)
    steps = body.steps if body.steps and body.steps > 0 else 20
    sampler = body.sampler or "res_multistep"
    scheduler = body.scheduler or "simple"
    jobs: list[dict] = []
    base_seed = body.seed if body.seed >= 0 else int(time.time() * 1000) % (2**53)
    shot_offset = 0
    for take_i, (chunk_parsed, chunk_prompts) in enumerate(chunks, start=1):
        texts: list[str] = []
        bound_hits: list[dict] = []
        for local_i, text in enumerate(chunk_prompts):
            bound = (reference_plans[shot_offset + local_i] if use_continuum and reference_plans else cinema.bind_prompt(
                text,
                existing_refs=[],
                lib=lib,
                lora_id=getattr(body, "lora_id", None) or "",
            ))
            texts.append(bound["prompt"] if bound.get("hits") else text)
            bound_hits.append(bound)
        if use_continuum and reference_plans:
            bound_hits = asset_references.fit_continuum_views(bound_hits, chunk_parsed)
        merged_hits = {"hits": []}
        for b in bound_hits:
            merged_hits["hits"].extend(b.get("hits") or [])
        take_refs, ref_assignments, take_manifest = [], {}, None
        if use_continuum:
            try:
                take_refs, ref_assignments = continuum.reference_plan(bound_hits)
            except ValueError as error:
                raise HTTPException(400, str(error))
            # Sections need "<Picture N> is <asset>" lines; bare images let two actors swap looks.
            rows_by_file = {r['file']: r for b in bound_hits for r in (b.get('rows') or []) if r.get('file')}
            take_manifest = [rows_by_file.get(f, {'file': f}) for f in take_refs] or None
        reference_mode = 'ref' if take_refs else 't2v'
        lora_src, _graph = _lora_src_for_shot(body, merged_hits, reference_mode)
        take_steps, take_sampler, take_scheduler = _with_lora_preset(
            lora_src, steps, sampler, scheduler, graph="ref2va" if take_refs else "fl2va"
        )
        lora_bits = _lora_fields(lora_src)
        texts = [apply_selected_triggers(t,
            lora_id=lora_bits.get("lora_id") or "",
            file=lora_bits.get("lora_name") or "") for t in texts]
        if take_refs:
            texts = [continuum.align_reference_labels(text, bound.get("ref_images") or [], take_refs) for text,bound in zip(texts,bound_hits)]
        chapter_sequence = use_continuum and grouping == 'chapter'
        ignored_guides = []
        if chapter_sequence:
            ignored_guides = [s.get('id') for s in chunk_parsed[1:] if s.get('first_frame_name')]
            texts = [(
                f'CHAPTER SECTION {i+1}/{len(texts)}. Advance to this section action in story order. '
                + ('The starting image is used only at the beginning of section 1. No separate starting image is supplied at this section boundary. '
                   if i else '') + '\n\n' + text
            ) for i, text in enumerate(texts)]
        script = "\n---\n".join(texts)
        seed = (base_seed + take_i - 1) if body.seed >= 0 else (base_seed + take_i - 1) % (2**53)
        take_title = str((chunk_parsed[0] or {}).get("take_title") or "").strip()
        if take_total == 1:
            label = f"queued · seamless · {take_title}" if take_title else "queued · seamless chain"
        else:
            core = f"{take_title} · " if take_title else ""
            label = f"queued · {core}take {take_i}/{take_total}"
        job = {
            "id": str(uuid.uuid4()),
            "status": "queued",
            "prompt": script,
            "script": script,
            "duration": body.duration,
            "aspect": body.aspect,
            "quality": normalize_quality(body.quality),
            "width": w,
            "height": h,
            "seed": seed,
            "steps": take_steps,
            "sampler": take_sampler,
            "scheduler": take_scheduler,
            "progress_label": label,
            "continue_from": None,
            "first_frame_name": chunk_parsed[0].get("first_frame_name") or None,
            "ref_images": take_refs,
            "progress": 0,
            "error": None,
            "output": None,
            "created_at": time.time(),
            "mode": "continuum" if use_continuum else "multishot",
            **({'continuum_run':'studio_' + uuid.uuid4().hex,
                'continuum_prompts':texts, 'continuum_chunk_seconds':body.duration,
                'continuum_ref_assignments':ref_assignments,
                'reference_manifest':take_manifest,
                'reference_selection':{
                    'per_chunk':[
                        {
                            'chunk': i + 1,
                            'shot_id': (chunk_parsed[i] or {}).get('id'),
                            'ref_images': list((bound_hits[i] or {}).get('ref_images') or []),
                            'reasons': (bound_hits[i] or {}).get('selection_reasons') or [],
                        }
                        for i in range(len(chunk_parsed))
                    ],
                    'take_refs': take_refs,
                    'assignments': ref_assignments,
                },
                'continuum_reference_size':getattr(body, 'continuum_reference_size', 'Match Output'),
                'h3_models':h3_models.resolve('ref2va' if take_refs else 'fl2va')} if use_continuum else {}),
            "batch_index": take_i,
            "batch_total": take_total,
            "shot_count": len(chunk_parsed),
            "silent_audio": silent,
            "purpose": purpose,
            "sage_attention": _sage_mode(body),
            "cinema_batch": cinema_batch,
            "batch_id": cinema_batch,
            "lane": "director",
            "film_id": str((lib or {}).get("film_id") or ""),
            "post_pass": _normalize_post_pass(getattr(body, "post_pass", None)),
            "local_quality_version": local_quality.VERSION,
            "voice_refs": _voice_refs_from_hits(merged_hits.get("hits") or []),
            "chain_normalize": True,
            "shot_id": (chunk_parsed[0] or {}).get("id") if chunk_parsed else None,
            "scene_title": ' / '.join(str((s.get('structured') or {}).get('title') or s.get('title') or f"Scene {shot_offset+i+1}") for i,s in enumerate(chunk_parsed)),
            "shot_index": shot_offset + 1,
            "take_title": take_title,
            **_lora_fields(lora_src),
        }
        if use_continuum:
            job['continuum_scene_ids'] = [s.get('id') for s in chunk_parsed]
            job['continuum_grouping'] = grouping
            job['continuum_ignored_guides'] = ignored_guides
            job['planned_duration'] = body.duration * len(texts)
            continuing_chapter = (chapter_sequence and take_i > 1 and
                                  (chunk_parsed[0].get('chapter') or 'Bölüm 1') == (chunks[take_i-2][0][-1].get('chapter') or 'Bölüm 1'))
            if continuing_chapter:
                if chunk_parsed[0].get('first_frame_name'):
                    job['continuum_ignored_guides'].insert(0, chunk_parsed[0].get('id'))
                job['first_frame_name'] = None
                job['continue_from'] = jobs[-1]['id']
            elif chunk_parsed[0].get('mode') == 'continue':
                parent = (parent_job_ids or [])[shot_offset:shot_offset + 1]
                job['continue_from'] = (parent[0] if parent else None) or (jobs[-1]['id'] if jobs else None)
                if not job['continue_from']:
                    raise HTTPException(400, 'Continuum continuation needs the previous scene clip; produce it first')
            job['continuity_method'] = ('last_frame_handoff' if job.get('continue_from')
                                        else 'first_frame' if job.get('first_frame_name') else 'new_shot')
            job['native_context_chunks'] = len(texts)
        if audio.get("score_id"):
            job["score_id"] = audio.get("score_id")
        jobs.append(job)
        shot_offset += len(chunk_parsed)
    async with _lock:
        _jobs.extend(jobs)
        _save_jobs()
    slog.info(
        "cinema seamless queued",
        shots=len(parsed),
        takes=take_total,
        pack=pack,
        batch=cinema_batch,
        size=f"{w}x{h}",
        duration=body.duration,
    )
    return {"jobs": jobs, "count": len(jobs), "takes": take_total}


async def _queue_director_chains(*, body, parsed, prompts, lib, audio, cinema_batch,
                                 silent, purpose, reference_plans, parent_job_ids):
    """Queue Director Continuum groups as native grouped runs.

    A root t2v scene plus its following continue scenes must behave like Scene
    Continuum: one native run, one final grouped output, unless the 16-section
    cap forces a split. The old path queued the root separately and then queued
    only the child continue scenes as Continuum, which produced 5 + 10 second
    outputs for a 3 x 5 second Director chain instead of one 15 second run.
    """
    groups = continuum.director_takes(
        parsed,
        prompts,
        pack=body.continuum_max_chunks,
        grouping=getattr(body, 'continuum_grouping', 'cuts'),
    )
    capabilities = await workflow_capabilities()
    # Bound decoded host-memory use as well as sampler VRAM.
    pack = min(body.continuum_max_chunks, 1 if int(normalize_quality(body.quality)) >= 736 else 2) if capabilities.get('native_tail_ready') else body.continuum_max_chunks
    if groups and groups[0][0] and groups[0][0][0].get('mode') == 'continue' and not (parent_job_ids and parent_job_ids[0]):
        raise HTTPException(400, 'Continue needs its previous scene clip')
    if any(group_shots and group_shots[0].get('mode') == 'continue' for group_shots, _ in groups):
        initial_parent = _clip_record(parent_job_ids[0]) if parent_job_ids and parent_job_ids[0] else None
        if not capabilities.get('native_tail_ready') and (
                any(group_shots and group_shots[0].get('mode') != 'continue' for group_shots, _ in groups)
                or (initial_parent or {}).get('continuation_state_key')):
            raise HTTPException(409, 'The native continuation bridge is not loaded. Run the optional Film Tools install and restart Studio/ComfyUI.')
        if not 4 <= body.duration <= 15:
            raise HTTPException(400, 'Continuum requires 4–15 second sections')
        if not capabilities['continuum_ready']:
            raise HTTPException(409, 'Continuum is not loaded')
        for group_shots, _ in groups:
            if not group_shots or group_shots[0].get('mode') != 'continue':
                continue
            start_index = next((i for i, shot in enumerate(parsed) if shot.get('id') == group_shots[0].get('id')), -1)
            plans = reference_plans[start_index:start_index + len(group_shots)] if start_index >= 0 else []
            if any(s.get('first_frame_name') for s in group_shots):
                raise HTTPException(400, 'Continue uses its parent clip; put separate starting images on New scenes')
            # Fail before queuing any root, rather than leave a partial chain.
            for start in range(0, len(plans), pack):
                try:
                    continuum.reference_plan(plans[start:start + pack])
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from exc
    jobs = []
    scene_order = {s.get('id'): i + 1 for i, s in enumerate(lib.get('shots') or [])}
    for scenes, texts in groups:
        if not scenes:
            continue
        offset = next((i for i, shot in enumerate(parsed) if shot.get('id') == scenes[0].get('id')), 0)
        first_mode = str((scenes[0] or {}).get('mode') or 't2v')
        if any(str(s.get('mode') or '') == 'continue' and s.get('first_frame_name') for s in scenes):
            raise HTTPException(400, 'Continue uses its parent clip; put separate starting images on New scenes')
        group_parent = (parent_job_ids or [None])[offset] if first_mode == 'continue' else None
        if first_mode == 'continue' and not group_parent:
            raise HTTPException(400, 'Continue needs its previous scene clip')
        parent = _clip_record(group_parent) if group_parent else None
        root_id = (
            (parent.get('director_root_id') or group_parent) if parent else None
        )
        queued = await _queue_cinema_seamless(
            body=body.model_copy(update={'seamless_backend': 'continuum', 'continuum_max_chunks': pack}),
            parsed=scenes,
            prompts=texts,
            lib=lib,
            audio=audio,
            cinema_batch=cinema_batch,
            silent=silent,
            purpose=purpose,
            reference_plans=reference_plans[offset:offset + len(scenes)],
            parent_job_ids=[group_parent] + [None] * (len(scenes) - 1),
        )
        group_jobs = queued['jobs']
        if not group_jobs:
            continue
        if root_id is None:
            root_id = group_jobs[0]['id']
        for idx, job in enumerate(group_jobs):
            job.update(
                director_root_id=root_id,
                director_parent_id=(None if idx == 0 and first_mode != 'continue' else root_id),
                director_chain_role=('new' if idx == 0 and first_mode != 'continue' else 'continue'),
                save_continuation_tail=bool(capabilities.get('native_tail_ready') and body.duration >= 4),
                film_id=lib.get('film_id'),
            )
            job['shot_index'] = scene_order.get(job.get('shot_id'), job.get('shot_index') or (offset + 1))
        jobs.extend(group_jobs)
    for index, job in enumerate(jobs, 1):
        job.update(batch_index=index, batch_total=len(jobs))
    _save_jobs()
    return {'jobs': jobs, 'count': len(jobs)}


def _brief_shot_modes(shots: list[dict]) -> list[str]:
    modes: list[str] = []
    for i, s in enumerate(shots or []):
        if not isinstance(s, dict):
            modes.append("t2v")
            continue
        link = str(s.get("linkToPrev") or "").strip().lower()
        if not link:
            link = "standalone"
        modes.append("continue" if link == "continue" else "t2v")
    return modes


def _brief_to_cinema_shots(shots: list[dict]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i, s in enumerate(shots or []):
        if not isinstance(s, dict):
            continue
        if s.get("enabled") is False:
            continue
        text = str(
            s.get("h3Prompt") or s.get("text") or s.get("prompt") or s.get("action") or ""
        ).strip()
        if not text:
            continue
        link = str(s.get("linkToPrev") or "").strip().lower()
        if not link:
            link = "standalone"
        mode = "continue" if link == "continue" else "t2v"
        row: dict[str, Any] = {"text": text, "mode": mode}
        if s.get("sectionId"):
            row["section_id"] = s.get("sectionId")
        if s.get("id"):
            row["id"] = s.get("id")
        out.append(row)
    return out



@app.post("/api/cinema/creature")
async def cinema_add_creature(body: dict[str, Any]):
    return cinema.upsert_asset("creature", body or {})


@app.patch("/api/cinema/creature/{asset_id}")
async def cinema_patch_creature(asset_id: str, body: dict[str, Any]):
    updated = cinema.update_asset("creature", asset_id, body or {})
    if not updated:
        raise HTTPException(404, "no creature")
    return updated


@app.post("/api/cinema/vehicle")
async def cinema_add_vehicle(body: dict[str, Any]):
    return cinema.upsert_asset("vehicle", body or {})


@app.patch("/api/cinema/vehicle/{asset_id}")
async def cinema_patch_vehicle(asset_id: str, body: dict[str, Any]):
    updated = cinema.update_asset("vehicle", asset_id, body or {})
    if not updated:
        raise HTTPException(404, "no vehicle")
    return updated


@app.delete("/api/cinema/vehicle/{asset_id}")
async def cinema_del_vehicle(asset_id: str):
    data = cinema.load()
    found = next((x for x in (data.get("vehicles") or []) if str(x.get("id") or "") == str(asset_id)), None)
    name = str((found or {}).get("name") or "")
    if not cinema.delete_asset("vehicle", asset_id):
        raise HTTPException(404, "no vehicle")
    _remember_removed_asset("vehicle", name, asset_id)
    return {"ok": True}


@app.delete("/api/cinema/asset-image/{kind}/{asset_id}/{filename}")
async def cinema_delete_asset_image(kind: str, asset_id: str, filename: str):
    """Remove one still, never the card; keep shared files used by other cards."""
    try:
        kind, key = cinema.asset_kind_key(kind)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    name = Path(filename).name
    if not name or name != filename:
        raise HTTPException(400, "Invalid image name")
    film = cinema.load()
    card = next((x for x in film.get(key) or [] if str(x.get("id") or "") == asset_id), None)
    if not card:
        raise HTTPException(404, "Card not found")
    old_images = list(card.get("images") or [])
    images = [x for x in old_images if not (isinstance(x, dict) and str(x.get("file") or "") == name)]
    if len(images) == len(old_images) and str(card.get("image") or "") != name:
        raise HTTPException(404, "The image is not on this card")
    updated = cinema.update_asset(kind, asset_id, {
        "images": images, "image": str((images[0] or {}).get("file") or "") if images else "",
        "url": str((images[0] or {}).get("url") or "") if images else "",
    })
    library_id = str(card.get("library_id") or asset_id)
    if library_id:
        library = cinema.load_library()
        linked = next((x for x in library.get(key) or [] if str(x.get("id") or "") == library_id), None)
        if linked:
            linked_images = [x for x in (linked.get("images") or []) if not (isinstance(x, dict) and str(x.get("file") or "") == name)]
            linked["images"] = linked_images
            linked["image"] = str((linked_images[0] or {}).get("file") or "") if linked_images else ""
            linked["url"] = str((linked_images[0] or {}).get("url") or "") if linked_images else ""
            cinema.save_library(library)
    film = cinema.load()
    library = cinema.load_library()
    still_used = any(
        name == str(im.get("file") or "") or name == str(asset.get("image") or "")
        for collection in (film, library)
        for group in ("characters", "locations", "creatures", "vehicles")
        for asset in (collection.get(group) or [])
        for im in ((asset.get("images") or []) or [{}])
        if isinstance(im, dict)
    )
    file_deleted = False
    if not still_used:
        for path in (REFS / name, COMFY_INPUT / name):
            if path.is_file():
                file_deleted = _unlink_retry(path) or file_deleted
        match = re.fullmatch(r"(h3_sheet_[a-f0-9]{12})_(?:portrait|front|back)\.png", name)
        if match:
            _unlink_retry(REFS / (match.group(1) + ".png"))
    return {"ok": True, "asset": updated, "file_deleted": file_deleted}


@app.delete("/api/cinema/creature/{asset_id}")
async def cinema_del_creature(asset_id: str):
    data = cinema.load()
    found = next((x for x in (data.get("creatures") or []) if str(x.get("id") or "") == str(asset_id)), None)
    name = str((found or {}).get("name") or "").strip()
    if not cinema.delete_asset("creature", asset_id):
        raise HTTPException(404, "no creature")
    _remember_removed_asset("creature", name, asset_id)
    return {"ok": True, "id": asset_id}


@app.get("/api/cinema/library")
async def cinema_library_get(kind: Optional[str] = None):
    """Global character/location/creature/vehicle library (persists across films)."""
    k = (kind or "").strip().lower()
    if k in ("character", "location", "creature", "vehicle"):
        return {"ok": True, **cinema.list_library(k)}
    return {"ok": True, **cinema.list_library()}


@app.post('/api/cinema/library/sync')
async def cinema_library_sync():
    """Register assets from all films in the single shared library."""
    return {'ok': True, **cinema.sync_shared_library()}


class CinemaLibrarySaveBody(BaseModel):
    kind: str = "character"
    asset_id: str = Field(..., min_length=1)


class CinemaLibraryPullBody(BaseModel):
    kind: str = "character"
    library_id: str = Field(..., min_length=1)


@app.post("/api/cinema/library/save")
async def cinema_library_save(body: CinemaLibrarySaveBody):
    kind, _ = cinema.asset_kind_key(body.kind)
    try:
        saved = cinema.save_film_asset_to_library(kind, body.asset_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    return {"ok": True, "asset": saved, "kind": kind, "library": cinema.list_library(kind)}


@app.post("/api/cinema/library/pull")
async def cinema_library_pull(body: CinemaLibraryPullBody):
    kind, _ = cinema.asset_kind_key(body.kind)
    try:
        asset = cinema.pull_library_to_film(kind, body.library_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    return {"ok": True, "asset": asset, "kind": kind, "cinema": cinema.load()}


@app.delete("/api/cinema/library/{kind}/{asset_id}")
async def cinema_library_delete(kind: str, asset_id: str):
    k, _ = cinema.asset_kind_key(kind)
    if not cinema.delete_library_asset(k, asset_id):
        raise HTTPException(404, "not in library")
    return {"ok": True, "id": asset_id, "kind": k}



class CinemaSheetBody(BaseModel):
    kind: str = "character"  # character | location | creature | vehicle
    name: str = Field(..., min_length=1)
    notes: str = ""
    asset_id: Optional[str] = None
    duration: int = 5
    quality: str = "736"
    steps: int = 18
    aspect: str = "16:9"
    style: Optional[str] = None
    seed: int = -1
    # Optional Comfy upload name(s) from /api/refs/upload
    ref_image: Optional[str] = None
    ref_images: Optional[list[str]] = None
    # Ignored when production_method is sent; "minimax" = H3 video still.
    image_provider: str = "image_studio"
    # Accepted from older clients and ignored: Look Sheets is no longer offered.
    sheet_method: str = "standard"
    # "h3" = last frame of a short H3 video; "qwen" (and older "sheet") = H3-Image.
    production_method: Optional[str] = None
    director_role: Optional[str] = None
    prompt_override: Optional[str] = None

    @field_validator("ref_images", mode="before")
    @classmethod
    def _sheet_refs(cls, v: Any) -> Optional[list[str]]:
        if v is None or v == "":
            return None
        if isinstance(v, str):
            return [v] if v.strip() else None
        if isinstance(v, list):
            out = [str(x).strip() for x in v if str(x).strip()]
            return out[:3] or None
        return None


async def _attach_look_sheet_views(job: dict, kind: str, aid: str) -> None:
    from lib import character_refs
    _, key = cinema.asset_kind_key(kind)
    lib = cinema.load()
    if job.get("film_id") and str(job["film_id"]) != str(lib.get("film_id") or ""):
        raise ValueError("The film changed; Look Sheets was not attached to another film")
    found = next((x for x in lib.get(key, []) if str(x.get("id")) == aid), None)
    if not found:
        raise ValueError("Look Sheets asset was deleted")
    views = job.get("sheet_view_outputs") or []
    if len(views) != look_sheets.view_count(kind):
        raise ValueError("Look Sheets did not return all requested views")
    old = list(found.get("images") or [])
    auto_only = not old or all(str(im.get("file") or "").startswith("h3_sheet_") for im in old)
    if not auto_only and len(old) + len(views) > cinema.MAX_ASSET_IMAGES:
        raise ValueError("Not enough image slots to attach Look Sheets")
    rid = str(uuid.uuid4())[:12]
    uploaded = []
    REFS.mkdir(parents=True, exist_ok=True)
    for index, meta in enumerate(views):
        dest = REFS / f"h3_sheet_{rid}_view{index + 1}.png"
        await comfy.download_view(meta["filename"], meta.get("subfolder") or "", meta.get("type") or "output", dest)
        filename = await comfy.upload_image(dest, dest.name)
        uploaded.append({"file": filename, "url": f"/api/refs/{filename}"})
    uploaded = character_refs.tag_generated_views(uploaded, kind)
    overview = job.get("sheet_overview_outputs") or []
    if overview:
        meta = overview[0]
        dest = REFS / f"h3_sheet_{rid}.png"
        await comfy.download_view(meta["filename"], meta.get("subfolder") or "", meta.get("type") or "output", dest)
        found["sheet_overview"] = dest.name
        job["sheet_overview_url"] = f"/api/refs/{dest.name}"
    found["images"] = uploaded if auto_only else (uploaded + old)
    # Update only an existing card; a deleted card must never be resurrected.
    if not cinema.update_asset(kind, aid, found):
        raise ValueError("Look Sheets asset was deleted")
    job["sheet_still_url"] = uploaded[0]["url"]
    job["sheet_still_urls"] = [im["url"] for im in uploaded]
    job["sheet_attached"] = True


async def _maybe_attach_sheet_still(job: dict) -> None:
    """After a sheet generate job finishes, keep only the last-frame still; discard video."""
    aid = str(job.get("sheet_asset_id") or "").strip()
    if not aid:
        return
    kind = "location" if str(job.get("sheet_kind") or "") == "location" else (
        "creature" if str(job.get("sheet_kind") or "") == "creature" else (
            "vehicle" if str(job.get("sheet_kind") or "") == "vehicle" else "character"
        )
    )
    if job.get("sheet_method") == "look_sheets":
        await _attach_look_sheet_views(job, kind, aid)
    else:
        try:
            if not job.get("last_frame_path"):
                await _prepare_last_frame(job, upload=True)
        except Exception as e:
            slog.warn_job(job, "sheet last frame prep", err=e)
            return
        src = Path(job.get("last_frame_path") or "")
        if not src.is_file():
            slog.warn_job(job, "sheet still missing frame file")
            return
        lib = cinema.load()
        _, key = cinema.asset_kind_key(kind)
        found = next((x for x in lib.get(key) or [] if str(x.get("id")) == aid), None)
        if not found:
            slog.warn_job(job, "sheet asset missing", asset=aid[:8])
            return
        images = list(found.get("images") or [])
        auto_only = (not images) or all(
            str((im.get("file") if isinstance(im, dict) else im) or "").startswith("h3_sheet_")
            for im in images
        )
        if len(images) >= cinema.MAX_ASSET_IMAGES and not auto_only:
            slog.warn_job(job, "sheet asset image cap")
            return
        rid = str(uuid.uuid4())[:12]
        dest = REFS / f"h3_sheet_{rid}.png"
        REFS.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        panel_paths = [dest]
        if kind == "vehicle":
            try:
                panel_paths = cinema.split_vehicle_still(dest, REFS, f"h3_sheet_{rid}")
            except Exception as e:
                slog.warn_job(job, "sheet still split", err=e)
                panel_paths = [dest]
        uploaded: list[dict] = []
        for part in panel_paths:
            try:
                comfy_name = await comfy.upload_image(part, part.name)
            except Exception as e:
                slog.warn_job(job, "sheet still comfy upload", err=e)
                return
            uploaded.append({"file": comfy_name, "url": f"/api/refs/{comfy_name}"})
        if not uploaded:
            return
        images = uploaded if auto_only else (uploaded + images)
        found["images"] = images[: cinema.MAX_ASSET_IMAGES]
        cinema.upsert_asset(kind, found)
        job["sheet_still_url"] = uploaded[0]["url"]
        job["sheet_still_urls"] = [row["url"] for row in uploaded]
        job["sheet_attached"] = True
    # Ephemeral sheet: drop the video — only the still matters for refs
    if job.get("sheet_ephemeral") is not False:
        for key_path in ("local_path",):
            p = Path(job.get(key_path) or "")
            if p.is_file():
                try:
                    p.unlink()
                except OSError as e:
                    slog.warn_job(job, "sheet video unlink", err=e)
        clip_fallback = CLIPS / f"{job.get('id')}.mp4"
        if clip_fallback.is_file():
            try:
                clip_fallback.unlink()
            except OSError:
                pass
        gal = GALLERY / f"{job.get('id')}.mp4"
        if gal.is_file():
            try:
                gal.unlink()
            except OSError:
                pass
        # Drop gallery entry if archived earlier
        global _gallery
        jid = str(job.get("id") or "")
        if jid:
            _gallery[:] = [g for g in _gallery if str(g.get("id")) != jid]
            try:
                _save_gallery()
            except Exception:
                pass
        job["output"] = None
        job["local_path"] = None
        job["download_name"] = None
        job["discarded_video"] = True
        job["progress_label"] = "still ready · video deleted"
    _save_jobs()
    slog.info_job(job, "sheet still attached", kind=kind, asset=aid[:8])


@app.post("/api/cinema/generate-sheet")
async def cinema_generate_sheet(body: CinemaSheetBody):
    """Queue a card still: H3-Image, or the last frame of a short silent H3 video."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    try:
        method = body.production_method
        if method is None:
            method = "h3" if body.image_provider in ("minimax", "look_sheets") else "qwen"
        if method not in ("h3", "qwen", "sheet"):
            raise ValueError("Unknown asset production method")
        if method == "h3" and (body.kind or "character") != "character":
            return await _queue_cinema_sheet_job(
                kind=body.kind or "character", name=body.name, notes=body.notes or "",
                asset_id=body.asset_id, quality=body.quality, aspect=body.aspect or "16:9",
                style=body.style, seed=body.seed if body.seed is not None else -1,
                ref_image=body.ref_image, ref_images=body.ref_images,
            )
        return await _queue_cinema_qwen_sheet_job(
            kind=body.kind or "character", name=body.name, notes=body.notes or "",
            asset_id=body.asset_id, quality=body.quality, steps=body.steps,
            aspect=body.aspect or "16:9", style=body.style,
            ref_image=body.ref_image or next(iter(body.ref_images or []), None),
            director_role=body.director_role, prompt_override=body.prompt_override,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)[:300]) from e


def _build_still(builder: str, **kwargs) -> dict:
    """Every Studio still is drawn by H3-Image with whichever H3 text encoder is installed."""
    return getattr(h3_image, builder)(clip_name=h3_image.text_encoder(COMFY_ROOT), **kwargs)


def _still_missing(*, available_models=()) -> list[str]:
    return h3_image.missing_models(COMFY_ROOT, available_models=available_models)


def _still_missing_error(missing: list[str]) -> HTTPException:
    return HTTPException(503, "H3 ComfyUI image models are missing: " + ", ".join(missing)
                         + ". Download H3-Image from Pinokio's Download Models menu.")


async def _queue_cinema_qwen_sheet_job(**kwargs) -> dict[str, Any]:
    """Put a still in H3's ordinary FIFO queue so it appears in Production List."""
    kind, key = cinema.asset_kind_key(kwargs.get("kind") or "character")
    actor = next((a for a in cinema.load().get(key, [])
                  if kwargs.get("asset_id") and a.get("id") == kwargs["asset_id"]), None)
    if kwargs.get("ref_image") and actor and not kwargs.get("director_role"):
        images = actor.get("images") or []
        auto_only = not images or all(str(im.get("file") or "").startswith("h3_sheet_") for im in images)
        if not auto_only and len(images) + look_sheets.view_count(kind) > cinema.MAX_ASSET_IMAGES:
            raise HTTPException(400, "Not enough image slots for reference views; remove existing card images first")
    name = str(kwargs.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Card name is required")
    available = []
    if kwargs.get("ref_image"):
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{comfy.base_url}/object_info/UNETLoader")
            available = response.json().get("UNETLoader", {}).get("input", {}).get("required", {}).get("unet_name", [[]])[0]
    missing = _still_missing(available_models=available)
    if missing:
        raise _still_missing_error(missing)
    job = {
        "id": uuid.uuid4().hex,
        "mode": "qwen_sheet",
        "lane": "director",
        "film_id": str(cinema.load().get("film_id") or ""),
        "status": "queued",
        "progress": 0,
        "progress_label": f"{h3_image.LABEL} image queued",
        "prompt": f"{h3_image.LABEL} image · {name}",
        "created_at": time.time(),
        "image_provider": "image_studio",
        "sheet_kind": kind,
        "sheet_name": name,
        "sheet_asset_id": kwargs.get("asset_id"),
        "qwen_sheet_args": kwargs,
    }
    async with _lock:
        _jobs.append(job)
        _save_jobs()
    _ensure_queue_loop()
    return {"job": job, "kind": kind, "image_provider": "image_studio", "queued": True}


class CinemaShotFrameBody(BaseModel):
    shot_id: str = Field(..., min_length=1)
    text: Optional[str] = None
    structured: Optional[dict[str, Any]] = None
    title: Optional[str] = None
    aspect: str = "16:9"


@app.post("/api/cinema/shot-frame")
async def cinema_shot_frame(body: CinemaShotFrameBody):
    """Queue a storyboard frame for one Director shot (approve it to use as first frame)."""
    lib = cinema.load()
    stored = next((s for s in lib.get("shots") or [] if str(s.get("id") or "") == body.shot_id), None) or {}
    shot = {**stored, **({"text": body.text} if body.text is not None else {}),
            **({"structured": body.structured} if body.structured is not None else {})}
    if not str(shot.get("text") or "").strip():
        raise HTTPException(400, "The scene text is empty")
    refs = cinema.storyboard_frame_refs(str(shot.get("text") or ""), lib)
    available = []
    if refs:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{comfy.base_url}/object_info/UNETLoader")
            available = response.json().get("UNETLoader", {}).get("input", {}).get("required", {}).get("unet_name", [[]])[0]
    missing = _still_missing(available_models=available)
    if missing:
        raise _still_missing_error(missing)
    setup = lib.get("setup") or {}
    style = setup.get("style") if setup.get("style") not in (None, "", "auto") else "realistic"
    labels = setup.get("purpose") == "explainer"
    prompt = cinema.storyboard_frame_prompt(shot, refs, style_craft_line(normalize_style(style)), allow_text=labels)
    title = (body.title or "").strip() or str((shot.get("structured") or {}).get("title") or "").strip()
    job = {
        "id": uuid.uuid4().hex,
        "mode": "qwen_frame",
        "lane": "director",
        "film_id": str(lib.get("film_id") or ""),
        "status": "queued",
        "progress": 0,
        "progress_label": "Frame queued",
        "prompt": prompt,
        "scene_title": "Frame · " + (title or body.shot_id[:8]),
        "created_at": time.time(),
        "frame_shot_id": body.shot_id,
        "frame_args": {"prompt": prompt, "refs": [r["file"] for r in refs], "aspect": body.aspect,
                       "negative": cinema.STORYBOARD_FRAME_NEGATIVE_LABELS if labels else cinema.STORYBOARD_FRAME_NEGATIVE},
    }
    async with _lock:
        _jobs.append(job)
        _save_jobs()
    _ensure_queue_loop()
    return {"job": job, "refs": refs}


async def _run_shot_frame(job: dict) -> None:
    args = job.get("frame_args") or {}
    refs = []
    for name in args.get("refs") or []:
        name = Path(str(name)).name
        if (COMFY_INPUT / name).is_file():
            refs.append(name)
        elif (REFS / name).is_file():
            refs.append(await comfy.upload_image(REFS / name, name))
    graph = _build_still(
        "build_storyboard_frame", prompt=str(args.get("prompt") or ""), negative=str(args.get("negative") or cinema.STORYBOARD_FRAME_NEGATIVE),
        ref_images=refs, aspect=str(args.get("aspect") or "16:9"), steps=24,
        seed=uuid.uuid4().int % (2**32))
    source = await _run_qwen_still(job, graph)
    if source is None:
        return
    REFS.mkdir(parents=True, exist_ok=True)
    dest = REFS / f"h3_frame_{uuid.uuid4().hex[:12]}.png"
    shutil.copy2(source, dest)
    comfy_name = Path(await comfy.upload_image(dest, dest.name)).name
    if comfy_name != dest.name:
        shutil.copy2(dest, REFS / comfy_name)
    job["frame_name"] = comfy_name
    job["frame_url"] = f"/api/refs/{comfy_name}"
    job["status"] = "done"
    job["progress"] = 100
    job["progress_label"] = "frame ready"
    job["done_at"] = time.time()
    _save_jobs()
    slog.info_job(job, "shot frame ready", shot=str(job.get("frame_shot_id") or "")[:8])


async def _run_qwen_still(job: dict, graph: dict, *, label: str = "",
                          span: tuple[int, int] = (0, 100)) -> Optional[Path]:
    """Queue (or reattach to) a one-image still graph; return its output file, None if cancelled."""
    label = label or f"{h3_image.LABEL} is drawing the frame"
    prompt_id = str(job.get("prompt_id") or "") if job.get("_reattach") else ""
    job.pop("_reattach", None)
    if not prompt_id:
        prompt_id = await comfy.queue_prompt(graph)
    lo, hi = span
    job["prompt_id"] = prompt_id
    job["progress"] = max(1, lo)
    job["progress_label"] = label
    _save_jobs()
    stop_ws = asyncio.Event()

    async def _on_progress(pct: int, text: str, meta: Optional[dict] = None):
        if job.get("status") != "running":
            return
        job["progress"] = max(1, min(99, lo + int(pct) * (hi - lo) // 100))
        job["progress_label"] = f"{label} · {text}" if text else label
        _save_jobs_throttled(0.8)

    ws_task = asyncio.create_task(comfy.watch_prompt(prompt_id, _on_progress, stop_event=stop_ws))
    source = None
    try:
        deadline = time.monotonic() + 30 * 60
        while time.monotonic() < deadline and source is None:
            if job.get("status") == "cancelled":
                return None
            await asyncio.sleep(1.5)
            history = (await comfy.history(prompt_id)).get(prompt_id) or {}
            if (history.get("status") or {}).get("status_str") == "error":
                raise RuntimeError("The image render failed in ComfyUI")
            images = ((history.get("outputs") or {}).get("70") or {}).get("images") or []
            if images:
                info = images[0]
                candidate = (COMFY_OUTPUT / Path(str(info.get("subfolder") or "")) /
                             Path(str(info.get("filename") or "")).name).resolve()
                if not candidate.is_relative_to(COMFY_OUTPUT.resolve()) or not candidate.is_file():
                    raise RuntimeError("Image output not found")
                source = candidate
    finally:
        stop_ws.set()
        ws_task.cancel()
    if source is None:
        raise RuntimeError("The image render did not finish within 30 minutes")
    return source


async def _sketch_edit_missing() -> list[str]:
    """Files the drawing reference needs; Comfy's own UNET list counts (extra model paths)."""
    available = []
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{comfy.base_url}/object_info/UNETLoader")
            available = response.json().get("UNETLoader", {}).get("input", {}).get("required", {}).get("unet_name", [[]])[0]
    except Exception:
        available = []
    return _still_missing(available_models=available)


@app.get("/api/sketch/capabilities")
async def sketch_capabilities():
    missing = await _sketch_edit_missing()
    return {"methods": {"edit": {"available": not missing, "missing": missing, "model": h3_image.EDIT_MODEL}},
            "default": "edit"}


async def _require_sketch_models() -> None:
    missing = await _sketch_edit_missing()
    if missing:
        raise HTTPException(503, {
            "code": "sketch.editMissing", "missing": missing,
            "message": ("Drawing a frame needs H3-Image, which was not found: " + ", ".join(missing)
                        + ". Download H3-Image from Pinokio's Download Models menu."),
        })


def _sketch_args(*, source: str, text: str, style: str, fidelity: str, aspect: str) -> dict:
    """H3-Image always reads the drawing as Picture 1: at 6 distilled steps a partial
    denoise either keeps the strokes or moves the subjects, so img2img is not offered."""
    style_line = style_craft_line(normalize_style(style)) if style else ""
    return {"source": source, "text": text, "style": style, "fidelity": fidelity, "method": "edit",
            "prompt": sketch.edit_prompt(text, style_line, fidelity), "aspect": qwen_still.closest_aspect(aspect)}


def _sketch_title(text: str) -> str:
    return "Drawing · " + (text[:40] or "kare")


@app.post("/api/sketch/frame")
@app.post("/api/sketch/video")
async def sketch_frame(body: SketchVideoBody):
    """Queue a drawing → H3-Image still. The still waits for approval; only then H3 animates it."""
    name = Path(body.sketch_name).name
    if name != body.sketch_name or not any((d / name).is_file() for d in (REFS, COMFY_INPUT)):
        raise HTTPException(400, "Drawing not found; send it again")
    if body.duration not in ALLOWED_DURATIONS:
        raise HTTPException(400, f"duration must be one of {ALLOWED_DURATIONS}")
    if str(body.quality) not in QUALITY_SHORT_EDGE:
        raise HTTPException(400, "quality must be 352, 480, 608, 736, 768, or 1088 (aliases: 720, 1080)")
    await _require_sketch_models()
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running — start it with Start in Pinokio")
    style = (body.sketch_style or "").strip()
    text = body.sketch_text.strip()
    video = body.model_dump(exclude={"sketch_name", "sketch_text", "sketch_style", "sketch_fidelity", "sketch_method"})
    video.update(mode="i2v", lane="motion", ref_images=None, ref_videos=None,
                 continue_from_job_id=None, first_frame_name=None, last_frame_name=None)
    job = {
        "id": uuid.uuid4().hex,
        "mode": "sketch_frame",
        "lane": "motion",
        "status": "queued",
        "progress": 0,
        "progress_label": "Drawing queued",
        "prompt": body.prompt,
        "scene_title": _sketch_title(text),
        "created_at": time.time(),
        "aspect": body.aspect,
        "duration": body.duration,
        "sketch_state": "framing",
        "sketch_args": _sketch_args(source=name, text=text, style=style, fidelity=body.sketch_fidelity,
                                    aspect=body.aspect),
        "video_body": video,
    }
    async with _lock:
        _jobs.append(job)
        _save_jobs()
    _ensure_queue_loop()
    return job


class SketchAnimateBody(BaseModel):
    prompt: Optional[str] = Field(None, max_length=8000)


class SketchRegenerateBody(BaseModel):
    sketch_text: Optional[str] = Field(None, max_length=2000)
    prompt: Optional[str] = Field(None, max_length=8000)
    sketch_method: Optional[str] = None
    sketch_fidelity: Optional[str] = None


def _sketch_job(job_id: str) -> dict:
    job = next((j for j in _jobs if j.get("id") == job_id and j.get("mode") == "sketch_frame"), None)
    if not job:
        raise HTTPException(404, "Drawing frame not found")
    return job


@app.post("/api/sketch/{job_id}/animate")
async def sketch_animate(job_id: str, body: SketchAnimateBody):
    """Approve a finished still and queue its H3 I2V clip — once per still, however often it is sent."""
    async with _lock:
        job = _sketch_job(job_id)
        child_id = job.get("video_job_id")
        if child_id:
            child = next((j for j in _jobs if j.get("id") == child_id), None)
            return {"duplicate": True, "sketch": job, "job": child or {"id": child_id}}
        if job.get("status") != "done" or not job.get("frame_name"):
            raise HTTPException(409, "The frame is not ready yet")
        if job.get("sketch_animating"):
            raise HTTPException(409, "This frame is already being animated")
        job["sketch_animating"] = True
        video = dict(job.get("video_body") or {})
        if body.prompt and body.prompt.strip():
            video["prompt"] = body.prompt.strip()
    try:
        child = await generate(GenerateBody(**{**video, "first_frame_name": job["frame_name"]}))
    except HTTPException:
        job.pop("sketch_animating", None)
        raise
    except Exception as exc:
        job.pop("sketch_animating", None)
        raise HTTPException(500, f"The video could not be queued: {exc}") from exc
    async with _lock:
        job.pop("sketch_animating", None)
        job["video_job_id"] = child["id"]
        job["sketch_state"] = "approved"
        job["progress_label"] = "frame approved · video queued"
        if video.get("prompt"):
            job["prompt"] = video["prompt"]
        _save_jobs()
    slog.info_job(job, "sketch frame approved", video=str(child["id"])[:8])
    return {"duplicate": False, "sketch": job, "job": child}


@app.post("/api/sketch/{job_id}/regenerate")
async def sketch_regenerate(job_id: str, body: SketchRegenerateBody):
    """Paint the still again (new seed, optionally new description). An approved still stays as it is."""
    async with _lock:
        job = _sketch_job(job_id)
        if job.get("status") in ("queued", "running"):
            raise HTTPException(409, "The frame is already rendering")
        args = dict(job.get("sketch_args") or {})
    text = (body.sketch_text if body.sketch_text is not None else args.get("text") or "").strip()
    fidelity = body.sketch_fidelity or args.get("fidelity") or "balanced"
    await _require_sketch_models()
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running — start it with Start in Pinokio")
    new_args = _sketch_args(source=str(args.get("source") or ""), text=text, style=str(args.get("style") or ""),
                            fidelity=fidelity, aspect=str(args.get("aspect") or job.get("aspect") or "16:9"))
    async with _lock:
        if job.get("video_job_id"):
            # Approved stills feed a video; a retake becomes a new card next to it.
            target = {key: job.get(key) for key in ("lane", "aspect", "duration", "prompt")}
            target.update(id=uuid.uuid4().hex, mode="sketch_frame", created_at=time.time(),
                          video_body=dict(job.get("video_body") or {}))
            _jobs.append(target)
        else:
            target = job
            if job.get("frame_url"):
                target.setdefault("sketch_frames", []).append(job["frame_url"])
            for key in ("frame_name", "frame_url", "error", "prompt_id", "sketch_stage", "sketch_layout_name",
                        "done_at", "started_at"):
                target.pop(key, None)
        target.update(status="queued", progress=0, progress_label="frame queued again", sketch_state="framing",
                      sketch_args=new_args, scene_title=_sketch_title(text))
        if body.prompt and body.prompt.strip():
            target["prompt"] = body.prompt.strip()
            target["video_body"] = {**(target.get("video_body") or {}), "prompt": target["prompt"]}
        _save_jobs()
    _ensure_queue_loop()
    return target


async def _run_sketch_frame(job: dict) -> None:
    args = job.get("sketch_args") or {}
    aspect = str(args.get("aspect") or "16:9")
    width, height = h3_image.SIZES[qwen_still.closest_aspect(aspect)]
    seed = uuid.uuid4().int % (2**32)
    if job.get("_reattach"):
        reference = f"h3_sketchref_{job['id'][:12]}.png"
    else:
        missing = await _sketch_edit_missing()
        if missing:
            raise RuntimeError("H3-Image not found: " + ", ".join(missing)
                               + " — download it from Pinokio's Download Models menu")
        name = Path(str(args.get("source") or "")).name
        source = next((d / name for d in (REFS, COMFY_INPUT) if name and (d / name).is_file()), None)
        if source is None:
            raise RuntimeError("Drawing file not found")
        prepared = REFS / f"h3_sketchref_{job['id'][:12]}.png"
        await asyncio.to_thread(sketch.prepare_reference, source, prepared, width, height)
        reference = await comfy.upload_image(prepared, prepared.name)
    job["sketch_stage"] = "edit"
    still = await _run_qwen_still(
        job, _build_still("build_sketch_edit", prompt=str(args.get("prompt") or ""), negative=sketch.NEGATIVE,
                          reference=reference, aspect=aspect, steps=sketch.EDIT_STEPS, seed=seed),
        label=f"{h3_image.LABEL} is interpreting the drawing", span=(0, 100))
    if still is None:
        return
    await _finish_sketch_frame(job, still)


async def _finish_sketch_frame(job: dict, still: Path) -> None:
    dest = REFS / f"h3_sketch_{uuid.uuid4().hex[:12]}.png"
    shutil.copy2(still, dest)
    frame = Path(await comfy.upload_image(dest, dest.name)).name
    if frame != dest.name:
        shutil.copy2(dest, REFS / frame)
    job["frame_name"] = frame
    job["frame_url"] = f"/api/refs/{frame}"
    job["status"] = "done"
    job["progress"] = 100
    job["progress_label"] = "frame ready · awaiting approval"
    job["sketch_state"] = "awaiting_approval"
    job["done_at"] = time.time()
    _save_jobs()
    slog.info_job(job, "sketch frame ready", method=(job.get("sketch_args") or {}).get("method"))


async def _generate_cinema_image_studio_sheet(
    *, kind: str, name: str, notes: str = "", asset_id: Optional[str] = None,
    quality: str = "736", steps: int = 20, aspect: str = "16:9",
    style: Optional[str] = None, ref_image: Optional[str] = None,
    job: Optional[dict] = None, director_role: Optional[str] = None,
    prompt_override: Optional[str] = None,
) -> dict[str, Any]:
    """Make a still in H3's own ComfyUI, then attach it to the Director card."""
    kind, key = cinema.asset_kind_key(kind)
    name = (name or "").strip()
    if not name:
        raise HTTPException(400, "Card name is required")
    lib = cinema.load()
    previous = next((x for x in lib.get(key) or [] if asset_id and str(x.get("id") or "") == str(asset_id)), None)
    setup = lib.get("setup") or {}
    style_key = normalize_style(style or setup.get("style") or "realistic")
    style_line = style_craft_line(style_key)
    prompt = str(prompt_override or "").strip() or cinema.sheet_prompt_for_kind(
        kind, name, notes, style_line=style_line, has_ref=bool(ref_image),
    )
    negative = cinema.qwen_sheet_negative(kind, notes)
    image_steps = 20 if normalize_quality(quality) in ("352", "480") or steps <= 12 else 30
    available = []
    if ref_image:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{comfy.base_url}/object_info/UNETLoader")
            available = response.json().get("UNETLoader", {}).get("input", {}).get("required", {}).get("unet_name", [[]])[0]
    missing = _still_missing(available_models=available)
    if missing:
        raise _still_missing_error(missing)
    if not await comfy.healthy():
        raise HTTPException(503, "H3 ComfyUI is not running")
    model_label = h3_image.LABEL
    source_name = ""
    if ref_image:
        ref_name = Path(ref_image).name
        ref_path = next((p for p in (REFS / ref_name, COMFY_INPUT / ref_name) if p.is_file()), None)
        if not ref_path:
            raise HTTPException(400, "Source reference image not found")
        source_name = await comfy.upload_image(ref_path, f"h3_qwen_source_{uuid.uuid4().hex[:12]}.png")
    separate_views = (not director_role) and (bool(source_name) or kind in ("character", "creature"))
    if separate_views:
        w, h = resolve_size("9:16" if kind in ("character", "creature") else aspect, normalize_quality(quality))
        graph = _build_still("build_reference_views", kind=kind, notes=notes, style_line=style_line,
            source_image=source_name, steps=image_steps, seed=uuid.uuid4().int % (2**32), width=w, height=h)
    else:
        graph = _build_still("build_graph", prompt=prompt, negative=negative,
            aspect="9:16" if director_role and kind in ("character", "creature") else ("16:9" if kind != "location" else aspect),
            steps=image_steps, seed=uuid.uuid4().int % (2**32),
            source_image=source_name if director_role else "")
    try:
        prompt_id = str(job.get("prompt_id") or "") if job and job.get("_reattach") else ""
        if not prompt_id:
            prompt_id = await comfy.queue_prompt(graph)
        if job:
            job["prompt_id"] = prompt_id
            job["progress"] = 1
            job["progress_label"] = f"{model_label} is running in ComfyUI"
            _save_jobs()
        deadline = time.monotonic() + 45 * 60
        source = None
        stop_ws = asyncio.Event()
        view_progress = {"completed": 0, "last_step": 0}
        async def _on_progress(pct: int, label: str, meta: Optional[dict] = None):
            if not job or job.get("status") != "running":
                return
            if separate_views:
                views = look_sheets.view_count(kind)
                anchor = not bool(source_name) and views > 1
                count = views + int(anchor)
                if meta and meta.get("comfy_step") is not None:
                    step = meta["comfy_step"]
                    if step < view_progress["last_step"]:
                        view_progress["completed"] = min(count - 1, view_progress["completed"] + 1)
                    view_progress["last_step"] = step
                    pct = 100 * (view_progress["completed"] + step / max(1, meta.get("comfy_step_max", image_steps))) / count
                    job["progress"] = max(1, min(99, int(pct)))
                    stage = ("identity anchor" if anchor and view_progress["completed"] == 0 else
                             f"view {view_progress['completed'] + (0 if anchor else 1)}/{views}")
                    job["progress_label"] = f"{model_label} · {stage} · {label}"
            else:
                job["progress"] = max(1, min(99, int(pct)))
                job["progress_label"] = label
            job["progress_source"] = "ws"
            if meta:
                job.update({k: meta[k] for k in ("comfy_step", "comfy_step_max") if k in meta})
            _save_jobs_throttled(0.8)
        ws_task = asyncio.create_task(comfy.watch_prompt(prompt_id, _on_progress, stop_event=stop_ws)) if job else None
        try:
            while time.monotonic() < deadline:
                if job and job.get("status") == "cancelled":
                    raise HTTPException(409, "The image render was stopped")
                await asyncio.sleep(1.5)
                history = (await comfy.history(prompt_id)).get(prompt_id) or {}
                status = history.get("status") or {}
                if status.get("status_str") == "error":
                    raise HTTPException(502, "The image render failed in ComfyUI")
                outputs = history.get("outputs") or {}
                images = (outputs.get("70") or {}).get("images") or []
                if separate_views:
                    view_meta = [row for node_id in graph if node_id.startswith("70_")
                                 for row in (outputs.get(node_id) or {}).get("images", [])]
                    images = view_meta if len(view_meta) == look_sheets.view_count(kind) else []
                if images:
                    info = images[0]
                    filename = Path(str(info.get("filename") or "")).name
                    subfolder = Path(str(info.get("subfolder") or ""))
                    candidate = (COMFY_OUTPUT / subfolder / filename).resolve()
                    if not candidate.is_relative_to(COMFY_OUTPUT.resolve()) or not candidate.is_file():
                        raise HTTPException(502, "Image output not found")
                    source = candidate
                    break
        finally:
            stop_ws.set()
            if ws_task is not None:
                ws_task.cancel()
        if source is None:
            raise HTTPException(504, "The image render did not finish within 45 minutes")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"H3 ComfyUI image render failed: {exc}") from exc
    REFS.mkdir(parents=True, exist_ok=True)
    sheet_source = REFS / f"h3_sheet_{uuid.uuid4().hex[:12]}.png"
    shutil.copy2(source, sheet_source)
    paths = [sheet_source]
    if separate_views:
        paths = []
        for index, meta in enumerate(view_meta):
            dest = REFS / f"{sheet_source.stem}_view{index + 1}.png"
            await comfy.download_view(meta["filename"], meta.get("subfolder") or "", meta.get("type") or "output", dest)
            paths.append(dest)
    elif kind == "vehicle":
        paths = cinema.split_vehicle_still(sheet_source, REFS, sheet_source.stem)
    uploaded = []
    for path in paths:
        comfy_name = await comfy.upload_image(path, path.name)
        uploaded.append({"file": comfy_name, "url": f"/api/refs/{path.name}"})
    from lib import character_refs
    if kind in ("character", "creature"):
        uploaded = character_refs.tag_generated_views(
            uploaded,
            kind,
            order=None if separate_views else character_refs.TRIPTYCH_ROLES,
        )
    if sheet_source not in paths:
        _unlink_retry(sheet_source)
    if job and job.get("film_id") and str(job["film_id"]) != str(cinema.load().get("film_id") or ""):
        raise HTTPException(409, "Film changed during image generation")
    if asset_id:
        previous = next((a for a in cinema.load().get(key, []) if str(a.get("id")) == str(asset_id)), None)
        if previous is None:
            raise HTTPException(404, "Asset was deleted during image generation")
    if director_role and asset_id and uploaded:
        previous = previous or {}
        director_phase2.record_director_ref(previous, str(director_role), uploaded[0]["file"])
        asset = cinema.update_asset(kind, str(asset_id), {"director_refs": previous.get("director_refs")})
        if job:
            job["sheet_still_url"] = uploaded[0]["url"]
            job["director_role"] = director_role
        return {"asset": asset, "kind": kind, "prompt": prompt, "image_provider": "image_studio", "prompt_id": prompt_id, "director_role": director_role}
    old_images = list((previous or {}).get("images") or [])
    auto_only = not old_images or all(
        str((x.get("file") if isinstance(x, dict) else x) or "").startswith("h3_sheet_")
        for x in old_images
    )
    if source_name and not auto_only and len(old_images) + len(uploaded) > cinema.MAX_ASSET_IMAGES:
        raise HTTPException(409, "Not enough image slots to attach reference views")
    # Keep prior user stills; new sheet replaces only when the card was auto-generated.
    merged = uploaded if auto_only else (uploaded + old_images)[:cinema.MAX_ASSET_IMAGES]
    asset = cinema.upsert_asset(kind, {
        **(previous or {}), **({"id": asset_id} if asset_id else {}),
        "name": name, "notes": notes,
        "images": merged,
        **({"source_ref": ref_image} if ref_image else {}),
    })
    return {"asset": asset, "kind": kind, "prompt": prompt, "image_provider": "image_studio", "prompt_id": prompt_id}


async def _queue_cinema_sheet_job(
    *,
    kind: str,
    name: str,
    notes: str = "",
    asset_id: Optional[str] = None,
    quality: str = "736",
    aspect: str = "16:9",
    style: Optional[str] = None,
    seed: int = -1,
    ref_image: Optional[str] = None,
    ref_images: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Queue a silent 4 s H3 clip whose last frame becomes the card still; the video is deleted."""
    kind_raw = str(kind or "character").lower()
    kind, _ = cinema.asset_kind_key(kind_raw)
    name = (name or "").strip()
    if not name:
        raise ValueError("name is required")
    notes = (notes or "").strip()
    style_key = normalize_style(style) if style else "realistic"
    if not style:
        lib0 = cinema.load()
        setup = lib0.get("setup") if isinstance(lib0.get("setup"), dict) else {}
        style_key = normalize_style(setup.get("style") or "realistic")
    style_line = style_craft_line(style_key)
    refs: list[str] = []
    if ref_images:
        refs.extend(str(x) for x in ref_images if str(x).strip())
    one = (ref_image or "").strip()
    if one and one not in refs:
        refs.insert(0, one)
    refs = refs[:3]
    has_ref = bool(refs)
    prompt = cinema.sheet_prompt_for_kind(
        kind, name, notes, style_line=style_line, has_ref=has_ref,
    )
    previous_asset = next(
        (x for x in (cinema.load().get(cinema.asset_kind_key(kind)[1]) or [])
         if asset_id and str(x.get("id") or "") == str(asset_id)),
        None,
    )
    asset_payload: dict[str, Any] = {
        **(previous_asset or {}),
        "name": name,
        "notes": notes,
        "sheet_method": "standard",
    }
    if asset_id:
        asset_payload["id"] = asset_id
    if has_ref:
        asset_payload["source_ref"] = refs[0]
    asset = cinema.upsert_asset(kind, asset_payload)
    quality_n = normalize_quality(quality or "736")
    # Minimax asset capture uses one predictable draft preset regardless of the
    # active Director video-step control; only the final still is retained.
    steps_n = 20
    # An asset only needs a representative final still. Four seconds is the
    # shortest native H3 video render supported by the temporal frame grid.
    dur = 4
    gen_kwargs: dict[str, Any] = {
        "prompt": prompt,
        "duration": dur,
        "aspect": "16:9" if kind != "location" else (aspect or "16:9"),
        "quality": quality_n,
        "seed": seed if seed is not None else -1,
        "steps": steps_n,
        "silent_audio": True,
        "purpose": "short_film",
        "lane": "director",
        "prompt_rewriter_enabled": False,
        "sheet_job": True,
        "sheet_spectrum_full": True,
    }
    still = still_catalog_spec()
    if still and spec_ready(still):
        gen_kwargs["lora_id"] = still.get("id") or ""
        gen_kwargs["lora_name"] = still.get("file") or ""
        gen_kwargs["lora_strength"] = still.get("strength") or 1.0
    if has_ref:
        if kind == "character":
            gen_kwargs["mode"] = "face"
            gen_kwargs["ref_images"] = refs
            gen_kwargs["ref_image_size"] = "max"
        else:
            gen_kwargs["mode"] = "ref"
            gen_kwargs["ref_images"] = refs
            gen_kwargs["ref_image_size"] = "match"
        gen_kwargs["skip_cinema_assets"] = True
    else:
        gen_kwargs["skip_cinema_assets"] = True
    job = await generate(GenerateBody(**gen_kwargs))
    jid = str(job.get("id") or "")
    for j in _jobs:
        if str(j.get("id")) == jid:
            j["sheet_asset_id"] = asset.get("id")
            j["sheet_kind"] = kind
            j["sheet_method"] = "standard"
            j["sheet_name"] = name
            j["sheet_ephemeral"] = True
            j["sheet_has_ref"] = has_ref
            j["frame_length"] = duration_to_length(dur)
            j["duration"] = dur
            j["lane"] = "director"
            j["film_id"] = str(cinema.load().get("film_id") or "")
            ref_bit = (
                " +face" if has_ref and kind == "character" else (" +location" if has_ref else "")
            )
            j["progress_label"] = f"sheet{ref_bit} · {quality_n}p/{steps_n} → still"
            job = j
            break
    _save_jobs()
    return {
        "job": job,
        "asset": asset,
        "prompt": prompt,
        "kind": kind,
        "ref_images": refs,
    }


def _asset_needs_sheet(asset: Any, *, force: bool = False) -> bool:
    if not isinstance(asset, dict):
        return False
    if not str(asset.get("name") or "").strip():
        return False
    if force:
        return True
    images = asset.get("images")
    if isinstance(images, list) and any(
        isinstance(x, dict) and str(x.get("file") or x.get("url") or "").strip() for x in images
    ):
        return False
    if str(asset.get("image") or "").strip():
        return False
    return True


def _norm_asset_name(name: Any) -> str:
    return str(name or "").strip().lower()


def _sheet_name_allow(
    kind: str,
    asset: dict[str, Any],
    only_names: Optional[dict[str, Any]] = None,
) -> bool:
    """If only_names is set, require asset name (or call alias) to be listed for that kind."""
    if not only_names:
        return True
    bucket = only_names.get(kind) or only_names.get(
        {"character": "characters", "location": "locations", "creature": "creatures", "vehicle": "vehicles"}.get(kind, "")
    )
    if bucket is None:
        return True
    allowed = {_norm_asset_name(x) for x in (bucket or []) if str(x or "").strip()}
    if not allowed:
        return False
    names = {_norm_asset_name(asset.get("name"))}
    for alias in asset.get("calls") or asset.get("aliases") or []:
        n = _norm_asset_name(alias)
        if n:
            names.add(n)
    return bool(names & allowed)


def _mentioned_sheet_names(
    cine: dict[str, Any], shots: Optional[list[Any]] = None
) -> dict[str, list[str]]:
    """Names from shot prompts / character call fields that map to cast cards."""
    rows = shots if isinstance(shots, list) else (cine.get("shots") or [])
    texts: list[str] = []
    for s in rows:
        if not isinstance(s, dict):
            continue
        if s.get("enabled") is False:
            continue
        bits = [str(s.get("text") or "")]
        structured = s.get("structured") if isinstance(s.get("structured"), dict) else {}
        for key in ("character", "location", "action", "title"):
            bits.append(str(structured.get(key) or ""))
        blob = "\n".join(x for x in bits if x.strip())
        if blob.strip():
            texts.append(blob)
    hits: dict[str, set[str]] = {
        "character": set(),
        "creature": set(),
        "vehicle": set(),
        "location": set(),
    }
    for blob in texts:
        for asset in cinema.match_prompt(blob, cine):
            kind = str(asset.get("kind") or "")
            name = _norm_asset_name(asset.get("name"))
            if kind in hits and name:
                hits[kind].add(name)
    return {k: sorted(v) for k, v in hits.items()}


async def _queue_sheets_for_cinema(
    cine: dict[str, Any],
    *,
    kinds: Optional[list[str]] = None,
    force: bool = False,
    only_names: Optional[dict[str, Any]] = None,
    mentioned_only: bool = False,
) -> list[dict[str, Any]]:
    """Queue Görsel oluştur for cast that still lack stills.

    Skips assets that already have stills (unless force).
    only_names limits to those names (e.g. newly imported cast).
    mentioned_only limits to assets named in scene prompts / call lists.
    """
    if not await comfy.healthy():
        return []
    want = {cinema.asset_kind_key(k)[0] for k in (kinds or ["character", "location", "creature", "vehicle"])}
    name_filter = dict(only_names or {})
    if mentioned_only:
        mentioned = _mentioned_sheet_names(cine)
        for kind, names in mentioned.items():
            prev = {_norm_asset_name(x) for x in (name_filter.get(kind) or []) if str(x or "").strip()}
            if prev:
                name_filter[kind] = sorted(prev & set(names))
            else:
                name_filter[kind] = names
        if not any(name_filter.get(k) for k in ("character", "creature", "vehicle", "location")):
            return []
    queued: list[dict[str, Any]] = []
    setup = cine.get("setup") if isinstance(cine.get("setup"), dict) else {}
    style = setup.get("style") if setup.get("style") not in (None, "", "auto") else None
    quality = str(cine.get("quality") or "736")
    try:
        steps = int(cine.get("steps") or 18)
    except (TypeError, ValueError):
        steps = 18
    try:
        duration = int(cine.get("duration") or 5)
    except (TypeError, ValueError):
        duration = 5
    for kind, key in (
        ("character", "characters"),
        ("creature", "creatures"),
        ("vehicle", "vehicles"),
        ("location", "locations"),
    ):
        if kind not in want:
            continue
        for asset in cine.get(key) or []:
            if not isinstance(asset, dict):
                continue
            if not _sheet_name_allow(kind, asset, name_filter if name_filter else None):
                continue
            if not _asset_needs_sheet(asset, force=force):
                continue
            aid = str(asset.get("id") or "")
            if aid and any(
                str(j.get("sheet_asset_id") or "") == aid
                and str(j.get("status") or "") in ("queued", "running")
                for j in _jobs
            ):
                continue
            try:
                result = await cinema_generate_sheet(CinemaSheetBody(
                    kind=kind,
                    name=str(asset.get("name") or ""),
                    notes=str(asset.get("notes") or ""),
                    asset_id=str(asset.get("id") or "") or None,
                    duration=duration,
                    quality=quality,
                    steps=steps,
                    style=style,
                    ref_image=asset.get("source_ref") or None,
                    production_method="h3" if cine.get("image_provider") in ("minimax", "look_sheets") else "qwen",
                ))
                queued.append(
                    {
                        "kind": kind,
                        "name": result.get("asset", {}).get("name") or asset.get("name"),
                        "asset_id": (result.get("asset") or {}).get("id"),
                        "job_id": (result.get("job") or {}).get("id"),
                    }
                )
            except Exception as e:
                slog.warn("import sheet queue failed", kind=kind, name=asset.get("name"), err=e)
    return queued


_pending_produce_error: Optional[dict[str, Any]] = None


async def _maybe_continue_pending_produce() -> None:
    """After character/creature/location sheets finish, queue the waiting scene clips."""
    global _pending_produce_error
    lib = cinema.load()
    pend = lib.get("pending_produce")
    if not isinstance(pend, dict):
        return
    ids = [str(x) for x in (pend.get("sheet_job_ids") or []) if x]
    if not ids:
        lib["pending_produce"] = None
        cinema.save(lib)
        return
    jobs = [j for j in _jobs if str(j.get("id") or "") in set(ids)]
    if any(str(j.get("status") or "") in ("queued", "running") for j in jobs):
        return
    payload = pend.get("payload") if isinstance(pend.get("payload"), dict) else {}
    lib["pending_produce"] = None
    cinema.save(lib)
    if not payload:
        return
    payload["prepare_sheets"] = False
    try:
        queued = await cinema_produce(CinemaProduceBody(**payload))
        _pending_produce_error = None
        slog.info(
            "cinema pending produce scenes",
            count=queued.get("count") if isinstance(queued, dict) else None,
            batch=queued.get("cinema_batch") if isinstance(queued, dict) else None,
        )
    except Exception as e:
        detail = e.detail if isinstance(e, HTTPException) else str(e)
        _pending_produce_error = {"id": uuid.uuid4().hex[:8], "detail": detail, "at": time.time()}
        slog.warn("cinema pending produce failed", err=e)


def _cinema_previous_clip(shots: list[dict], shot_id: str) -> Optional[str]:
    index = next((i for i, s in enumerate(shots) if str(s.get("id") or "") == shot_id), -1)
    previous = next((s for s in reversed(shots[:max(index, 0)]) if str(s.get("text") or "").strip()), None)
    if not previous:
        return None
    live_ids = {str(j.get("id") or "") for j in _jobs}
    candidates = [j for j in [*_jobs, *(g for g in _gallery if str(g.get("id") or "") not in live_ids)]
                  if (j.get("shot_id") == previous.get("id") or previous.get('id') in (j.get('continuum_scene_ids') or []))
                  and j.get("status", "done") in ("queued", "running", "done")]
    from lib.film_project import preferred_previous_take
    job = preferred_previous_take(previous, candidates)
    if not job:
        return None
    sections = job.get('continuum_scene_ids') or []
    if sections and sections[-1] != previous.get('id'):
        raise HTTPException(409, 'The previous scene is in the middle of a Continuum sequence. Render this continue group again together; the last frame of the sequence cannot stand in for a middle scene.')
    return str(job["id"])


def _build_plan_job_records() -> list:
    """Live + gallery jobs for build-planner continue gates."""
    live_ids = {str(j.get("id") or "") for j in _jobs}
    return [*_jobs, *(g for g in _gallery if str(g.get("id") or "") not in live_ids)]


def _enforce_build_plan_continue_gate(shots: list, shot_index: int, *, ui_lang: str = "en") -> None:
    """Block produce paths for plan-linked shots until prior stage is done + accepted."""
    from lib import build_planner as bp
    gate = bp.evaluate_continue_gate(
        shots=shots,
        shot_index=shot_index,
        jobs=_build_plan_job_records(),
    )
    if gate.get("ok") or gate.get("skipped"):
        return
    raise HTTPException(409, bp.gate_http_detail(gate, lang=ui_lang))


@app.post("/api/cinema/produce-one")
async def cinema_produce_one(body: CinemaSingleProduceBody):
    """Queue one stored Director shot without replacing the film's shot list."""
    lib = cinema.load()
    shots = lib.get("shots") or []
    index = next((i for i, s in enumerate(shots) if str(s.get("id") or "") == body.shot_id), -1)
    if index < 0:
        raise HTTPException(404, "Scene not found")
    shot = shots[index]
    try:
        shot = director_identity.prepare_shot(shot, lib)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not str(shot.get("text") or "").strip():
        raise HTTPException(400, "Fill in the scene text first")
    blocked = director_phase2.pilot_blocks_shot(lib, shot, [*_jobs, *_gallery])
    if blocked:
        raise HTTPException(409, blocked)
    # Build-planner-linked shots cannot bypass prior-stage acceptance via produce-one.
    _enforce_build_plan_continue_gate(shots, index)
    if body.image_provider == "image_studio":
        setup = lib.get("setup") or {}
        style = setup.get("style") if setup.get("style") not in (None, "", "auto") else None
        for asset in cinema.match_prompt(str(shot["text"]), lib):
            kind = str(asset.get("kind") or "")
            if kind not in ("character", "creature", "vehicle", "location") or not _asset_needs_sheet(asset):
                continue
            await _generate_cinema_image_studio_sheet(
                kind=kind, name=str(asset.get("name") or ""), notes=str(asset.get("notes") or ""),
                asset_id=asset.get("id"), quality=body.quality, steps=body.steps,
                aspect=body.aspect, style=style,
            )
        lib = cinema.load()
    mode = "continue" if shot.get("mode") == "continue" else "t2v"
    parent_id = None
    if mode == "continue":
        parent_id = _cinema_previous_clip(shots, body.shot_id)
        if not parent_id:
            raise HTTPException(400, "The previous scene has no clip; render that first")
    audio = cinema._clean_audio(lib.get("audio"))
    silent = audio.get("mode") == "silent" or body.silent_audio
    head = "\n\n".join(x for x in (
        cinema.setup_preamble(lib.get("setup") or {}),
        "" if silent else cinema.film_audio_preamble(audio),
        "" if silent else cinema.cast_voice_bible(lib),
    ) if x)
    try:
        prompt = director_identity.prompt_for_shot(shot, {**lib,"audio":audio},silent)
    except film_rules.FilmDirectionError as exc:
        raise HTTPException(400, str(exc)) from exc
    refs = []
    batch_id = str(uuid.uuid4())[:8]
    native_tail_ready = (await workflow_capabilities()).get('native_tail_ready', False)
    if mode == 'continue':
        chain_body = CinemaProduceBody(**body.model_dump(exclude={'shot_id'}), prepare_sheets=False)
        return await _queue_director_chains(
            body=chain_body, parsed=[shot], prompts=[prompt], lib=lib, audio=audio,
            cinema_batch=batch_id, silent=silent, purpose=body.purpose or 'short_film',
            reference_plans=[director_phase2.merge_production_refs(
                shot, lib, _asset_plan(prompt, shot.get('bindings'), lib, shot=shot), cinema.REFS_DIR
            )],
            parent_job_ids=[parent_id])
    if director_phase2.phase2_active(lib):
        plan = director_phase2.merge_production_refs(
            shot, lib, _asset_plan(prompt, shot.get("bindings"), lib, shot=shot), cinema.REFS_DIR
        )
        refs = list(plan.get("ref_images") or [])
    queued = await batch(BatchBody(
        prompts=[prompt], modes=[mode], continue_from_job_id=parent_id,
        shot_bindings=[shot.get("bindings")], first_frame_names=[shot.get("first_frame_name") or None],
        link_continue=False, append_to_chain=False,
        duration=body.duration, aspect=body.aspect, quality=body.quality,
        steps=body.steps, seed=body.seed, silent_audio=silent,
        purpose=body.purpose, sampler=body.sampler, scheduler=body.scheduler,
        ref_images=refs or None, ref_role="face" if refs else None,
        lora_id=body.lora_id, lora_name=body.lora_name,
        lora_strength=body.lora_strength, lora_strengths=body.lora_strengths, sage_attention=body.sage_attention,
        post_pass=body.post_pass, cinema_batch=batch_id,
        score_id=audio.get("score_id") or None, lane="director",
    ))
    for job in queued.get("jobs") or []:
        job.update(director_root_id=job['id'], director_parent_id=None, director_chain_role='new')
        job['save_continuation_tail'] = native_tail_ready and body.duration >= 4
        job["shot_id"] = body.shot_id
        job["scene_title"] = str((shot.get("structured") or {}).get("title") or shot.get("title") or f"Scene {index + 1}").strip()
        job["shot_index"] = index + 1
    if queued.get("jobs"):
        _save_jobs()
    return queued


async def _clone_recorded_clip(source: dict) -> dict:
    recorded = source.get("reproduction_snapshot") or source
    if not recorded.get("acceleration_settings") or not recorded.get("h3_models"):
        try:
            history = await comfy.history(source["prompt_id"]) if source.get("prompt_id") else {}
            record = history.get(source.get("prompt_id"), {})
            recorded = shot_reproduce.recover_settings(recorded, (record.get("prompt") or [None, None, {}])[2])
        except (OSError, ValueError, KeyError, IndexError, httpx.HTTPError):
            pass
    try:
        job = shot_reproduce.clone({**source, "reproduction_snapshot": recorded}, single_scene=False)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    images = [*(job.get("ref_images") or []), job.get("first_frame_name"), job.get("last_frame_name")]
    images += [row.get("source_file") or row.get("file") for row in job.get("reference_manifest") or []]
    if any(name and not ((REFS / name).is_file() or (COMFY_INPUT / name).is_file()) for name in images):
        raise HTTPException(409, "A saved reference image is missing. Restore it before repeating this video.")
    for name in [*(job.get("ref_videos") or []), job.get("continuum_ref_video"), job.get("motion_original_audio")]:
        if name:
            _ref_video_path(name)
    if job.get("scene_audio_file") and not (REF_AUDIOS / job["scene_audio_file"]).is_file():
        raise HTTPException(409, "The saved audio file is missing.")
    if job.get("motion_long_original_audio") and not Path(job.get("motion_long_source") or "").is_file():
        raise HTTPException(409, "The original Motion Transfer video is missing.")
    if job.get("continue_from"):
        parent = _clip_record(job["continue_from"])
        if not parent or parent.get("status", "done") != "done":
            raise HTTPException(409, "The recorded previous clip must be available before repeating this video.")
    return job


@app.post("/api/clips/{clip_id}/reproduce")
async def reproduce_clip(clip_id: str):
    """Repeat a recorded clip or its complete Motion Transfer group with fresh output IDs."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    async with _lock:
        source = _clip_record(clip_id)
        if not source:
            raise HTTPException(404, "Video record not found")
        duplicate = next((job for job in _jobs if job.get("status") in ("queued", "running")
                          and (job.get("reproduce_of") == clip_id or job.get("reproduce_clip_of") == clip_id)), None)
        if duplicate:
            return {"job": duplicate, "already_queued": True}
        if source.get("mode") == "motion_long":
            recorded = source.get("reproduction_snapshot") or source
            parts = source.get("motion_reproduction_parts") or [
                _clip_record(part_id) for part_id in recorded.get("motion_long_parts") or []
            ]
            if not parts or any(part is None for part in parts):
                raise HTTPException(409, "The original Motion Transfer part records are missing.")
            jobs = [await _clone_recorded_clip(part) for part in parts]
            long_id = "mlong-" + uuid.uuid4().hex[:10]
            remap = {part["id"]: job["id"] for part, job in zip(parts, jobs)}
            for index, job in enumerate(jobs, start=1):
                job.update(motion_long_id=long_id, batch_id=long_id, motion_long_index=index,
                           motion_long_total=len(jobs), batch_index=index, batch_total=len(jobs),
                           reproduce_clip_of=clip_id)
                if job.get("continue_from") in remap:
                    job["continue_from"] = remap[job["continue_from"]]
        else:
            jobs = [await _clone_recorded_clip(source)]
            # Repeating a displayed part renders that part alone.
            for key in list(jobs[0]):
                if key.startswith("motion_long_"):
                    jobs[0].pop(key)
        _jobs.extend(jobs)
        _save_jobs()
    return {"job": jobs[0], "count": len(jobs), "already_queued": False}


def _job_aspect(job: dict) -> str:
    aspect = str(job.get("aspect") or "").strip()
    if aspect in ASPECT_PRESETS:
        return aspect
    width, height = int(job.get("width") or 0), int(job.get("height") or 0)
    if width and height:
        return min(ASPECT_PRESETS, key=lambda name: abs((ASPECT_PRESETS[name][0] / ASPECT_PRESETS[name][1]) - (width / height)))
    return "16:9"


def _phone_accelerators(job: dict) -> None:
    current = job.get("acceleration_settings") if isinstance(job.get("acceleration_settings"), dict) else {}
    job["acceleration_settings"] = h3_acceleration.clean_settings({
        **current,
        "spectrum_enabled": True,
        "sparse_enabled": True,
        "sage_enabled": True,
    })
    if job.get("mode") == "continuum" or job.get("continuation_method") == "continuum":
        job["continuum_extendable"] = False


def _drop_speed_lora(job: dict) -> None:
    blob = " ".join(str(job.get(key) or "") for key in ("lora_id", "lora_name", "effective_lora_name")).lower()
    if not any(name in blob for name in ("pika", "turbo", "hyperflow")):
        return
    for key in ("lora_id", "lora_name", "lora_strength", "lora_strengths", "effective_lora_name", "effective_lora_strength"):
        job.pop(key, None)
    job["sampler"] = "res_multistep"
    job["scheduler"] = "simple"


async def _queue_phone_render(clip_id: str, action: str = "h3k") -> str:
    """Phone buttons: Orta 768/20, Kaliteli 1088/20 with accelerators, or the same settings again."""
    if not await comfy.healthy():
        return "Comfy kapalı. Studio açıkken tekrar dene."
    quality = {"h3m": "768", "h3k": "1088", "h3q": "1088"}.get(action)
    async with _lock:
        source = _clip_record(clip_id)
        if not source:
            return "Bu video kaydı bulunamadı."
        if any(job.get("status") in ("queued", "running") and job.get("reproduce_of") == clip_id for job in _jobs):
            return "Bu klibin yeni üretimi zaten sırada."
        try:
            job = await _clone_recorded_clip(source)
        except HTTPException as exc:
            return str(exc.detail)[:180]
        aspect = _job_aspect(job)
        if quality:
            width, height = resolve_size(aspect, quality)
            job.update(quality=quality, steps=20, aspect=aspect, width=width, height=height,
                       progress_label=f"{quality}p · 20 steps queued")
            _drop_speed_lora(job)
            _phone_accelerators(job)
            label = "Orta" if quality == "768" else "Kaliteli"
            note = f"{label} sıraya alındı · {quality}p · 20 adım · {aspect} · {width}×{height} · hızlandırıcılar açık"
        else:
            label_quality = job.get("quality") or "?"
            note = f"Aynı ayarla sıraya alındı · {label_quality}p · {job.get('steps')} adım · {aspect}"
            job["progress_label"] = "queued again with the same settings"
        _jobs.append(job)
        _save_jobs()
    return note


class CinemaReproduceBody(BaseModel):
    shot_id: str
    source_job_id: Optional[str] = None
    expected_film_id: str


@app.post('/api/cinema/reproduce-one')
async def cinema_reproduce_one(body: CinemaReproduceBody):
    """Clone exactly one stored render; current card/model/ref selections are ignored."""
    if not await comfy.healthy():
        raise HTTPException(503, 'ComfyUI is not running')
    async with _lock:
        lib = cinema.load()
        if lib.get('film_id') != body.expected_film_id:
            raise HTTPException(409, 'The film changed; refresh the page.')
        if not any(s.get('id') == body.shot_id for s in lib.get('shots') or []):
            raise HTTPException(404, 'Scene not found')
        candidates = {j['id']: j for j in [*_gallery, *_jobs]
                      if j.get('film_id') == body.expected_film_id
                      and (j.get('shot_id') == body.shot_id or body.shot_id in (j.get('continuum_scene_ids') or []))}
        source = (candidates.get(body.source_job_id) if body.source_job_id else
                  max(candidates.values(), key=lambda j: float(j.get('created_at') or 0), default=None))
        if not source:
            raise HTTPException(404, 'This scene has no previous render record. Render it first with Render scene.')
        duplicate = next((j for j in _jobs if j.get('reproduce_of') == source['id']
                          and j.get('status') in ('queued', 'running')), None)
        if duplicate:
            return {'job': duplicate, 'already_queued': True}
        recorded = source.get('reproduction_snapshot') or source
        if not recorded.get('acceleration_settings') or not recorded.get('h3_models'):
            try:
                history = await comfy.history(source.get('prompt_id')) if source.get('prompt_id') else {}
                record = history.get(source.get('prompt_id'), {})
                recovered = shot_reproduce.recover_settings(recorded, (record.get('prompt') or [None, None, {}])[2])
                source = {**source, 'reproduction_snapshot': recovered}
            except (OSError, ValueError, KeyError, IndexError, httpx.HTTPError):
                pass  # clone() explains missing provenance; never guess current settings.
        try:
            job = shot_reproduce.clone(source)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if job.get('continue_from'):
            parent = _clip_record(job['continue_from'])
            if not parent or parent.get('status') != 'done':
                raise HTTPException(409, 'The saved previous clip is not ready; the continue link will not be changed.')
        files = [*(job.get('ref_images') or []), job.get('first_frame_name'), job.get('last_frame_name')]
        if any(f and not ((REFS / f).is_file() or (COMFY_INPUT / f).is_file()) for f in files):
            raise HTTPException(409, 'The saved reference image was not found; nothing was rendered with a different reference.')
        _jobs.append(job)
        _save_jobs()
    return {'job': job, 'already_queued': False}


def _cinema_shot_already_produced(
    shot: Any,
    *,
    shot_index: int | None = None,
    last_batch: str = "",
) -> bool:
    """True if this shot already has a finished or in-flight video job."""
    if not isinstance(shot, dict):
        return False
    sid = str(shot.get("id") or "").strip()
    batch = str(last_batch or "").strip()
    idx = int(shot_index or 0)

    def _busy(j: dict[str, Any]) -> bool:
        st = str(j.get("status") or "").lower()
        return st in ("done", "queued", "running")

    for j in _jobs:
        if not isinstance(j, dict) or not _busy(j):
            continue
        if sid and (str(j.get("shot_id") or "") == sid or sid in (j.get('continuum_scene_ids') or [])):
            return True
        if (
            batch
            and idx > 0
            and str(j.get("cinema_batch") or "") == batch
            and str(j.get("mode") or "").lower() != "multishot"
            and int(j.get("shot_index") or j.get("batch_index") or 0) == idx
        ):
            return True
    if batch and sid:
        # Seamless Multishot covering the whole last batch counts as done for every shot
        for j in _jobs:
            if not isinstance(j, dict) or not _busy(j):
                continue
            if (
                str(j.get("cinema_batch") or "") == batch
                and str(j.get("mode") or "").lower() == "multishot"
                and str(j.get("status") or "").lower() == "done"
            ):
                return True
    return False


def _latest_job_for_shot_id(shot_id: str) -> Optional[dict[str, Any]]:
    """Newest queued/running/done job tagged with this cinema shot id."""
    sid = str(shot_id or "").strip()
    if not sid:
        return None
    hits = [
        j
        for j in _jobs
        if isinstance(j, dict)
        and (str(j.get("shot_id") or "") == sid or sid in (j.get('continuum_scene_ids') or []))
        and str(j.get("status") or "").lower() in ("done", "queued", "running")
    ]
    if not hits:
        return None
    hits.sort(key=lambda j: float(j.get("created_at") or 0))
    return hits[-1]


def _cinema_previous_continue_parent(
    lib: dict[str, Any], first_shot: dict[str, Any]
) -> Optional[str]:
    """Job id of the previous film scene — used to start a chapter Continue chain."""
    fid = str((first_shot or {}).get("id") or "").strip()
    if not fid:
        return None
    full = [s for s in (lib.get("shots") or []) if isinstance(s, dict)]
    idx = next((i for i, s in enumerate(full) if str(s.get("id") or "") == fid), -1)
    if idx <= 0:
        return None
    for prev in reversed(full[:idx]):
        if not str(prev.get("text") or "").strip():
            continue
        live_ids = {str(j.get("id") or "") for j in _jobs}
        candidates = [j for j in [*_jobs, *(g for g in _gallery if str(g.get("id") or "") not in live_ids)]
                      if (j.get("shot_id") == prev.get("id") or prev.get("id") in (j.get("continuum_scene_ids") or []))
                      and j.get("status", "done") in ("queued", "running", "done")]
        chosen = director_phase2.selected_continue_source(prev, candidates)
        if chosen:
            return chosen
    return None


def _merge_produce_shots_into_lib(
    existing: list[Any], incoming: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Update shots from produce payload without dropping empty / disabled cards."""
    by_id = {
        str(s.get("id") or ""): s
        for s in (incoming or [])
        if isinstance(s, dict) and str(s.get("id") or "").strip()
    }
    existing_by_id = {
        str(s.get("id") or ""): s
        for s in (existing or [])
        if isinstance(s, dict) and str(s.get("id") or "").strip()
    }
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in existing or []:
        if not isinstance(raw, dict):
            continue
        sid = str(raw.get("id") or "").strip()
        if sid and sid in by_id:
            row = dict(by_id[sid])
            # Produce payload often omits chapter — keep the stored chapter
            if not str(row.get("chapter") or "").strip():
                prev_ch = str(raw.get("chapter") or "").strip()
                if prev_ch:
                    row["chapter"] = prev_ch
            merged.append(row)
            seen.add(sid)
        else:
            merged.append(raw)
            if sid:
                seen.add(sid)
    for s in incoming or []:
        sid = str(s.get("id") or "").strip()
        if sid and sid not in seen:
            row = dict(s)
            if not str(row.get("chapter") or "").strip():
                prev = existing_by_id.get(sid) or {}
                prev_ch = str(prev.get("chapter") or "").strip()
                if prev_ch:
                    row["chapter"] = prev_ch
            merged.append(row)
            seen.add(sid)
        elif not sid:
            merged.append(s)
    return merged


class CinemaLintBody(BaseModel):
    shots: Optional[list[Any]] = None
    duration: Optional[float] = None


@app.post("/api/cinema/lint")
async def cinema_lint(body: CinemaLintBody):
    """Pre-production prompt check — nothing is queued."""
    lib = cinema.load()
    raw = body.shots if body.shots is not None else (lib.get("shots") or [])
    shots = [
        s for s in (cinema._clean_shot(x, i) for i, x in enumerate(raw))
        if s.get("enabled", True)
    ]
    duration = body.duration or lib.get("duration") or 5
    return cinema.lint_shots(shots, lib, duration=float(duration))


def _film_failed_jobs(lib: dict) -> tuple[list[dict], int]:
    """Latest failed job per active-film shot that has no done/in-flight clip."""
    film_shots = {
        str(s.get("id") or ""): s
        for s in (lib.get("shots") or [])
        if isinstance(s, dict) and str(s.get("id") or "")
    }
    open_ids = {
        sid for sid, s in film_shots.items()
        if str(s.get("text") or "").strip()
        and s.get("enabled", True)
        and not _cinema_shot_already_produced(s)
    }
    picked: dict[str, dict] = {}
    covered: set[str] = set()
    failed = [j for j in _jobs if str(j.get("status") or "") in ("error", "cancelled")]
    failed.sort(key=lambda j: float(j.get("created_at") or 0), reverse=True)
    for j in failed:
        ids = [str(j.get("shot_id") or "")] + [str(x) for x in (j.get("continuum_scene_ids") or [])]
        hit = {x for x in ids if x in open_ids and x not in covered}
        if not hit:
            continue
        covered.update(hit)
        picked[str(j.get("id"))] = j
    return list(picked.values()), len(open_ids - covered)


@app.post("/api/cinema/redo-failed")
async def cinema_redo_failed():
    """Re-queue failed/cancelled clips of the active film with their original settings."""
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    lib = cinema.load()
    queued: list[str] = []
    skipped: list[str] = []
    async with _lock:
        jobs, never_made = _film_failed_jobs(lib)
        jobs.sort(key=lambda j: (1 if j.get("continue_from") else 0, j.get("created_at") or 0))
        for job in jobs:
            parent_id = job.get("continue_from")
            if parent_id:
                parent = next((j for j in _jobs if j["id"] == parent_id), None)
                if parent and parent.get("status") not in ("done", "queued", "running"):
                    skipped.append(job["id"])
                    continue
            _reset_job_for_retry(job)
            queued.append(job["id"])
        if queued:
            _save_jobs()
    if queued:
        await _free_llm_for_production()
    slog.info("cinema redo failed", queued=len(queued), skipped=len(skipped))
    return {"count": len(queued), "ids": queued, "skipped": skipped, "never_made": never_made}


@app.post("/api/cinema/produce")
async def cinema_produce(body: CinemaProduceBody):
    """Queue cinema shots; each shot is New Video (t2v) or Continue (last-frame)."""
    # Reject invalid scene requests before creating assets or deferred production.
    parsed = cinema.normalize_produce_shots(body.shots, body.script or "", body.shot_modes)
    if not parsed:
        raise HTTPException(400, "No script / shots")
    if len(parsed) > 80:
        raise HTTPException(400, "En fazla 80 shot")
    if body.prepare_sheets and (not body.seamless or body.seamless_backend == 'continuum'):
        lib0 = cinema.load()
        already = lib0.get("pending_produce")
        if isinstance(already, dict) and already.get("sheet_job_ids"):
            return {
                "ok": True,
                "phase": "sheets",
                "pending_scenes": True,
                "count": 0,
                "sheets_queued": [],
                "message": "The images are already queued — scenes start when they finish",
            }
        if body.setup:
            lib0["setup"] = cinema._clean_setup(body.setup)
        if body.audio is not None:
            lib0["audio"] = cinema._clean_audio(body.audio)
        lib0["duration"] = body.duration
        lib0["quality"] = normalize_quality(body.quality)
        lib0["steps"] = body.steps if body.steps and body.steps > 0 else 20
        cinema.save(lib0)
        sheets = await _queue_sheets_for_cinema(
            {**cinema.load(), "image_provider": body.image_provider},
            force=bool(body.force_sheets),
            mentioned_only=not bool(body.force_sheets),
        )
        if cinema.load().get("director_refs_enabled"):
            try:
                extra = await cinema_generate_director_refs()
                sheets.extend(extra.get("queued") or [])
            except HTTPException:
                pass
        if sheets:
            lib0 = cinema.load()
            payload = body.model_dump()
            payload["prepare_sheets"] = False
            lib0["pending_produce"] = {
                "sheet_job_ids": [s.get("job_id") for s in sheets if s.get("job_id")],
                "payload": payload,
                "created_at": time.time(),
            }
            cinema.save(lib0)
            return {
                "ok": True,
                "phase": "sheets",
                "pending_scenes": True,
                "count": 0,
                "sheets_queued": sheets,
            }
    lib = cinema.load()
    if body.setup:
        lib["setup"] = cinema._clean_setup(body.setup)
    try:
        parsed = [director_identity.prepare_shot(shot,lib) for shot in parsed]
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audio = cinema._clean_audio(body.audio if body.audio is not None else lib.get("audio"))
    lib["audio"] = audio
    # Keep empty / disabled scene cards; only refresh texts from produce payload
    lib["shots"] = _merge_produce_shots_into_lib(lib.get("shots") or [], parsed)
    lib["script"] = "\n\n---\n\n".join(s["text"] for s in parsed if s.get("text"))
    lib["duration"] = body.duration
    lib["quality"] = normalize_quality(body.quality)
    lib["steps"] = body.steps if body.steps and body.steps > 0 else 20
    look = cinema.setup_preamble(lib.get("setup") or {})
    purpose = (body.purpose or "").strip()
    setup_purpose = str((lib.get("setup") or {}).get("purpose") or "").strip()
    if setup_purpose and setup_purpose not in ("auto", ""):
        purpose = setup_purpose
    lora_bits = _lora_fields(body)
    silent = audio.get("mode") == "silent" or bool(body.silent_audio)
    if audio.get("mode") == "film":
        silent = False
    elif audio.get("mode") == "silent":
        silent = True
    cinema_batch = str(uuid.uuid4())[:8]
    lib["audio"] = audio
    cinema.save(lib)
    head = "\n\n".join(
        x
        for x in (
            look,
            "" if silent else cinema.film_audio_preamble(audio),
            "" if silent else cinema.cast_voice_bible(lib),
        )
        if x
    )
    # Cutaway / no cast overlap with previous shot → t2v (avoid wrong last-frame drift)
    parsed = cinema.apply_reentry_modes(parsed, lib)
    lib["shots"] = _merge_produce_shots_into_lib(lib.get("shots") or [], parsed)
    cinema.save(lib)

    take_count = director_phase2.clean_take_count(
        body.take_count if body.take_count is not None else lib.get("take_count")
    )
    take_mode = director_phase2.clean_take_mode(
        body.take_mode if body.take_mode is not None else lib.get("take_mode")
    )
    take_vary_seed = bool(
        body.take_vary_seed if body.take_vary_seed is not None else lib.get("take_vary_seed")
    )
    lib["take_count"] = take_count
    lib["take_mode"] = take_mode
    lib["take_vary_seed"] = take_vary_seed
    gate = director_phase2.pilot_gate(lib, parsed, [*_jobs, *_gallery])
    if gate.get("status") == "running":
        lib["pilot"] = {**director_phase2.clean_pilot(lib.get("pilot")), "status": "running"}
    if gate.get("busy"):
        cinema.save(lib)
        return {
            "ok": True,
            "phase": "pilot_running",
            "count": 0,
            "pilot_ids": gate.get("pilot_ids") or [],
            "message": gate.get("message") or "Pilot is still rendering.",
            "jobs": [],
        }
    if gate.get("hold"):
        lib["pilot"] = {**director_phase2.clean_pilot(lib.get("pilot")), "status": "awaiting_approval"}
        cinema.save(lib)
        return {
            "ok": True,
            "phase": "pilot_review",
            "count": 0,
            "pilot_ids": gate.get("pilot_ids") or [],
            "message": gate.get("message") or "Pilot finished. Approve it before the remaining scenes.",
            "jobs": [],
        }
    if gate.get("pilot_ids"):
        parsed = list(gate.get("shots") or [])
    cinema.save(lib)

    # Skip scenes that already have the requested number of takes
    last_batch = str(audio.get("last_batch") or "")
    skipped_done: list[dict[str, Any]] = []
    to_queue: list[dict[str, Any]] = []
    full_ids = [str(s.get("id") or "") for s in (lib.get("shots") or [])]
    live_jobs = [*_jobs, *_gallery]
    for i, s in enumerate(parsed):
        sid = str(s.get("id") or "")
        full_idx = (full_ids.index(sid) + 1) if sid and sid in full_ids else i + 1
        if take_count <= 1 and _cinema_shot_already_produced(s, shot_index=full_idx, last_batch=last_batch):
            skipped_done.append(s)
        elif take_count > 1 and not director_phase2.missing_take_indices(s, live_jobs, take_count):
            skipped_done.append(s)
        else:
            to_queue.append(s)
    if not to_queue:
        return {
            "ok": True,
            "count": 0,
            "skipped_done": len(skipped_done),
            "cinema_batch": last_batch,
            "message": "All scenes are already rendered — only missing ones are queued",
            "jobs": [],
        }

    want_seamless = bool(body.seamless)
    # Partial re-run cannot use a full Multishot pack
    if want_seamless and skipped_done:
        want_seamless = False

    missing_indices = []
    if take_count > 1 and to_queue:
        missing_indices = director_phase2.missing_take_indices(to_queue[0], live_jobs, take_count)
        first_take = missing_indices[0] if missing_indices else 1
        to_queue = director_phase2.variation_shots(to_queue, first_take, take_mode)
        base_seed = body.seed if body.seed >= 0 else int(time.time()) % 1000000
        body.seed = director_phase2.take_seed(base_seed, first_take, take_mode, take_vary_seed)
    else:
        first_take = 1
        base_seed = body.seed
    try:
        prompts = [director_identity.prompt_for_shot(s, lib, silent) for s in to_queue]
    except film_rules.FilmDirectionError as exc:
        raise HTTPException(400, str(exc)) from exc
    modes = [s["mode"] for s in to_queue]
    parent_job_ids = []
    full_shots = lib.get("shots") or []
    # Build-planner continue gate: cannot skip via batch produce.
    for shot in to_queue:
        idx = next((n for n, s in enumerate(full_shots) if s.get("id") == shot.get("id")), -1)
        if idx >= 0:
            _enforce_build_plan_continue_gate(full_shots, idx)
    for i, shot in enumerate(to_queue):
        parent_id = None
        if shot.get("mode") == "continue":
            index = next((n for n, s in enumerate(full_shots) if s.get("id") == shot.get("id")), -1)
            previous = next((s for s in reversed(full_shots[:max(index, 0)]) if str(s.get("text") or "").strip()), None)
            within_batch = i > 0 and previous and previous.get("id") == to_queue[i-1].get("id")
            if not within_batch:
                parent_id = _cinema_previous_clip(full_shots, str(shot.get("id") or ""))
                if not parent_id:
                    raise HTTPException(400, "The continue scene has no previous clip; render that first")
        parent_job_ids.append(parent_id)

    # Face-lock refs: only character portraits named in the shots.
    # Location plates must not kill Multishot — they are not face lock.
    cast_refs: list[str] = []
    for p in prompts:
        for f in cinema.bound_character_portraits(p, lib):
            if f not in cast_refs:
                cast_refs.append(f)
    cast_refs = cast_refs[:9]
    still_lock = bool(cast_refs)
    identity_plans = [director_phase2.merge_production_refs(
        shot, lib, _asset_plan(p, shot.get("bindings"), lib, shot=shot), cinema.REFS_DIR
    ) for p, shot in zip(prompts, to_queue)]
    if any((shot.get("first_frame_name") and not (want_seamless and body.seamless_backend == "continuum" and shot.get("mode") == "t2v")) or (plan["ref_images"] and body.seamless_backend != "continuum")
           for shot, plan in zip(to_queue, identity_plans)):
        want_seamless = False
    if want_seamless and still_lock and body.seamless_backend != "continuum":
        want_seamless = False
    if want_seamless and body.seamless_backend == 'continuum' and not any(parent_job_ids):
        invalid_guide = any(s.get("mode") == "continue" and s.get("first_frame_name") for s in to_queue)
        if invalid_guide:
            raise HTTPException(400, "Continue uses its parent clip; put separate starting images on New scenes")
        queued = await _queue_cinema_seamless(
            body=body, parsed=to_queue, prompts=prompts, lib=lib, audio=audio,
            cinema_batch=cinema_batch, silent=silent, purpose=purpose or 'short_film',
            reference_plans=identity_plans, parent_job_ids=parent_job_ids)
    elif body.seamless_backend == 'continuum':
        queued = await _queue_director_chains(
            body=body, parsed=to_queue, prompts=prompts, lib=lib, audio=audio,
            cinema_batch=cinema_batch, silent=silent, purpose=purpose or 'short_film',
            reference_plans=identity_plans, parent_job_ids=parent_job_ids)
    elif want_seamless:
        queued = await _queue_cinema_seamless(
            body=body,
            parsed=to_queue,
            prompts=prompts,
            lib=lib,
            audio=audio,
            cinema_batch=cinema_batch,
            silent=silent,
            purpose=purpose or "short_film",
            reference_plans=identity_plans,
            parent_job_ids=parent_job_ids,
        )
    else:
        bb = BatchBody(
            prompts=prompts,
            modes=modes,
            shot_bindings=[s.get("bindings") for s in to_queue],
            first_frame_names=[s.get("first_frame_name") or None for s in to_queue],
            duration=body.duration,
            aspect=body.aspect,
            quality=body.quality,
            steps=body.steps if body.steps and body.steps > 0 else 20,
            sampler=body.sampler,
            scheduler=body.scheduler,
            link_continue=False,
            append_to_chain=False,
            continue_from_job_id=parent_job_ids[0] if parent_job_ids else None,
            parent_job_ids=parent_job_ids,
            seed=body.seed,
            silent_audio=silent,
            purpose=purpose or "short_film",
            face_lock=True,
            # Per-shot character/vehicle bind in batch — do not flood Continues
            # with every cast still from the chapter (breaks last-frame after New).
            ref_images=None,
            ref_role=None,
            ref_image_size=None,
            lora_id=body.lora_id,
            lora_name=body.lora_name,
            lora_strength=body.lora_strength, lora_strengths=body.lora_strengths,
            sage_attention=_sage_mode(body),
            post_pass=body.post_pass,
            cinema_batch=cinema_batch,
            score_id=audio.get("score_id") or None,
            lane="director",
        )
        queued = await batch(bb)
    for i, job in enumerate(queued.get("jobs") or []):
        job["take_index"] = first_take
        job["take_mode"] = take_mode
        job["take_camera"] = str((to_queue[0].get("take_camera") if to_queue else "") or ((to_queue[0].get("structured") or {}).get("camera") if to_queue else "") or "")
        job["take_signature"] = str((to_queue[0].get("direction_signature") if to_queue else "") or "")
        if body.seed >= 0:
            job["seed"] = body.seed
        if job.get('director_chain_role') or (job.get("mode") or "").lower() in ("multishot", "continuum"):
            continue
        if i < len(to_queue):
            job["shot_id"] = to_queue[i].get("id")
            scene = to_queue[i]
            job["scene_title"] = str((scene.get("structured") or {}).get("title") or scene.get("title") or scene.get("name") or f"Scene {i + 1}").strip()
            # Preserve original scene number in the full film list
            full_ids = [str(s.get("id") or "") for s in (lib.get("shots") or [])]
            sid = str(to_queue[i].get("id") or "")
            job["shot_index"] = (full_ids.index(sid) + 1) if sid in full_ids else i + 1
    if take_count > 1 and missing_indices[1:]:
        extra_jobs = []
        for take_index in missing_indices[1:]:
            varied = director_phase2.variation_shots(
                [s for s in (lib.get("shots") or []) if str(s.get("id") or "") in {str(item.get("id") or "") for item in to_queue}],
                take_index,
                take_mode,
            )
            if not varied:
                varied = director_phase2.variation_shots(to_queue, take_index, take_mode)
            try:
                extra_prompts = [director_identity.prompt_for_shot(s, lib, silent) for s in varied]
            except film_rules.FilmDirectionError as exc:
                raise HTTPException(400, str(exc)) from exc
            extra_seed = director_phase2.take_seed(base_seed if base_seed >= 0 else body.seed, take_index, take_mode, take_vary_seed)
            extra_body = body.model_copy(update={"seed": extra_seed})
            extra_plans = [director_phase2.merge_production_refs(
                shot, lib, _asset_plan(prompt, shot.get("bindings"), lib, shot=shot), cinema.REFS_DIR
            ) for prompt, shot in zip(extra_prompts, varied)]
            if want_seamless and body.seamless_backend == "continuum" and not any(parent_job_ids):
                extra = await _queue_cinema_seamless(
                    body=extra_body, parsed=varied, prompts=extra_prompts, lib=lib, audio=audio,
                    cinema_batch=cinema_batch, silent=silent, purpose=purpose or "short_film",
                    reference_plans=extra_plans, parent_job_ids=parent_job_ids)
            elif body.seamless_backend == "continuum":
                extra = await _queue_director_chains(
                    body=extra_body, parsed=varied, prompts=extra_prompts, lib=lib, audio=audio,
                    cinema_batch=cinema_batch, silent=silent, purpose=purpose or "short_film",
                    reference_plans=extra_plans, parent_job_ids=parent_job_ids)
            else:
                extra = await batch(BatchBody(
                    prompts=extra_prompts,
                    modes=[s["mode"] for s in varied],
                    shot_bindings=[s.get("bindings") for s in varied],
                    first_frame_names=[s.get("first_frame_name") or None for s in varied],
                    duration=body.duration,
                    aspect=body.aspect,
                    quality=body.quality,
                    steps=body.steps if body.steps and body.steps > 0 else 20,
                    sampler=body.sampler,
                    scheduler=body.scheduler,
                    link_continue=False,
                    append_to_chain=False,
                    seed=extra_seed,
                    silent_audio=silent,
                    purpose=purpose or "short_film",
                    face_lock=True,
                    cinema_batch=cinema_batch,
                    lane="director",
                ))
            for job in extra.get("jobs") or []:
                job["take_index"] = take_index
                job["take_mode"] = take_mode
                job["take_camera"] = str(varied[0].get("take_camera") or "")
                job["take_signature"] = str((lib.get("shots") or [{}])[0].get("direction_signature") or "")
                job["seed"] = extra_seed
                if not job.get("shot_id") and varied:
                    job["shot_id"] = varied[0].get("id")
                extra_jobs.append(job)
        queued["jobs"] = [*(queued.get("jobs") or []), *extra_jobs]
        queued["count"] = len(queued["jobs"])
        queued["takes"] = len(queued["jobs"])
    if queued.get("jobs"):
        _save_jobs()
    audio["last_batch"] = cinema_batch
    lib["audio"] = audio
    cinema.save(lib)
    queued["cinema_batch"] = cinema_batch
    queued["score_id"] = audio.get("score_id") or ""
    queued["seamless"] = bool(want_seamless)
    queued["takes"] = int(queued.get("takes") or (len(queued.get("jobs") or []) if want_seamless else 0) or 0)
    queued["still_lock"] = still_lock
    queued["skipped_done"] = len(skipped_done)
    queued["preview"] = cinema.produce_preview(lib)
    slog.info(
        "cinema produce",
        shots=len(parsed),
        queued=len(to_queue),
        skipped_done=len(skipped_done),
        count=queued.get("count"),
        batch=cinema_batch,
        seamless=bool(want_seamless),
        still_lock=still_lock,
    )
    return queued


class CinemaProduceFilmBody(BaseModel):
    total_sec: int = 60
    clip_sec: int = 10
    segment_size: int = 6
    segment_index: Optional[int] = None
    advance: bool = False
    reset_plan: bool = True
    auto_concat: bool = True
    shots: Optional[list[Any]] = None
    setup: Optional[dict[str, Any]] = None
    aspect: str = "16:9"
    quality: str = "736"
    steps: int = 20
    seed: int = -1
    silent_audio: bool = False
    purpose: Optional[str] = None
    sampler: str = "res_multistep"
    scheduler: str = "simple"
    lora_id: Optional[str] = None
    lora_name: Optional[str] = None
    lora_strength: Optional[float] = None
    lora_strengths: dict[str, float] = Field(default_factory=dict)
    sage_attention: Optional[str] = "auto"
    link_continue: bool = True
    seamless: bool = False
    brief: Optional[dict[str, Any]] = None
    post_pass: Optional[str] = None

    @field_validator("seed", "steps", mode="before")
    @classmethod
    def _coerce_int_steps(cls, v):
        if v is None or v == "" or (isinstance(v, float) and v != v):
            return -1
        try:
            return int(v)
        except Exception:
            return -1


def _film_plan_segment_jobs(plan: dict, seg_idx: int) -> list[dict]:
    batches = plan.get("segment_batches") or []
    if seg_idx < 0 or seg_idx >= len(batches):
        return []
    bid = str(batches[seg_idx] or "").strip()
    if not bid:
        return []
    out: list[dict] = []
    for j in _jobs:
        if str(j.get("cinema_batch") or "") == bid:
            out.append(j)
    out.sort(key=lambda x: int(x.get("batch_index") or x.get("shot_index") or 0))
    return out


def _segment_jobs_complete(jobs: list[dict]) -> bool:
    if not jobs:
        return False
    return all(str(j.get("status") or "").lower() == "done" for j in jobs)


def _film_plan_status(lib: dict) -> dict[str, Any]:
    plan = lib.get("film_plan")
    if not isinstance(plan, dict) or not plan.get("segments"):
        return {"ok": True, "plan": None}
    plan = cinema._clean_film_plan(plan)
    seg_count = int(plan.get("segment_count") or 0)
    cur = int(plan.get("current_segment") or 0)
    segment_complete = False
    all_complete = True
    segment_jobs: list[dict] = []
    if seg_count > 0 and cur < seg_count:
        segment_jobs = _film_plan_segment_jobs(plan, cur)
        if segment_jobs:
            segment_complete = _segment_jobs_complete(segment_jobs)
        else:
            segment_complete = False
            all_complete = False
    for i in range(seg_count):
        jobs = _film_plan_segment_jobs(plan, i)
        if not jobs or not _segment_jobs_complete(jobs):
            all_complete = False
            break
    return {
        "ok": True,
        "plan": plan,
        "segment_complete": segment_complete,
        "all_complete": all_complete and seg_count > 0,
        "segment_jobs": len(segment_jobs),
        "missing_stills": cinema.characters_missing_stills(lib),
    }


@app.get("/api/cinema/film-plan")
async def cinema_film_plan_get():
    lib = cinema.load()
    return _film_plan_status(lib)


@app.post("/api/cinema/produce-film")
async def cinema_produce_film(body: CinemaProduceFilmBody):
    """Segmented film production: queue one segment at a time with face lock + chain."""
    lib = cinema.load()
    if body.brief:
        cinema.ingest_from_director_brief(body.brief)
        lib = cinema.load()
    clip = int(body.clip_sec or lib.get("duration") or 5)
    if clip not in ALLOWED_DURATIONS:
        clip = 5
    seg_size = max(1, min(8, int(body.segment_size or 6)))
    total = max(clip, int(body.total_sec or 60))
    shots_raw = body.shots if body.shots else lib.get("shots") or []
    shots_clean = _brief_to_cinema_shots(
        [s if isinstance(s, dict) else {"text": str(s)} for s in shots_raw]
    )
    if not shots_clean:
        shots_clean = _brief_to_cinema_shots(
            [dict(s) for s in cinema.normalize_produce_shots(None, lib.get("script") or "")]
        )
    if not shots_clean:
        raise HTTPException(400, "No shots — add a script / Director plan first")
    plan = lib.get("film_plan")
    if body.advance:
        if not isinstance(plan, dict) or not plan.get("segments"):
            raise HTTPException(400, "No film plan — start with Film mode first")
        plan = cinema._clean_film_plan(plan)
    elif body.reset_plan or not isinstance(plan, dict) or not plan.get("segments"):
        plan = cinema.build_film_plan(
            shots_clean,
            total_sec=total,
            clip_sec=clip,
            segment_size=seg_size,
            auto_concat=bool(body.auto_concat),
        )
    else:
        plan = cinema._clean_film_plan(plan)
    seg_count = int(plan.get("segment_count") or 0)
    if seg_count < 1:
        raise HTTPException(400, "No segment")
    seg_idx = (
        int(body.segment_index)
        if body.segment_index is not None
        else int(plan.get("current_segment") or 0)
    )
    if body.advance:
        cur = int(plan.get("current_segment") or 0)
        jobs = _film_plan_segment_jobs(plan, cur)
        if jobs and not _segment_jobs_complete(jobs):
            raise HTTPException(400, "The current segment has not finished yet")
        if cur < seg_count - 1:
            seg_idx = cur + 1
        else:
            seg_idx = cur
    seg_idx = max(0, min(seg_idx, seg_count - 1))
    segment = list((plan.get("segments") or [])[seg_idx])
    if not segment:
        raise HTTPException(400, f"Segment {seg_idx + 1} is empty")
    append_chain = seg_idx > 0
    if append_chain and segment and str(segment[0].get("mode") or "") == "continue":
        first = dict(segment[0])
        txt = str(first.get("text") or "")
        if not txt.lower().startswith("continue directly"):
            first["text"] = "Continue directly from the previous shot.\n\n" + txt
        segment = [first, *segment[1:]]
    cp = CinemaProduceBody(
        shots=segment,
        setup=body.setup or lib.get("setup"),
        audio=lib.get("audio"),
        duration=clip,
        aspect=body.aspect,
        quality=normalize_quality(body.quality),
        steps=body.steps if body.steps > 0 else int(lib.get("steps") or 20),
        seed=body.seed,
        silent_audio=body.silent_audio,
        purpose=body.purpose,
        sampler=body.sampler,
        scheduler=body.scheduler,
        lora_id=body.lora_id,
        lora_name=body.lora_name,
        lora_strength=body.lora_strength, lora_strengths=body.lora_strengths,
        sage_attention=_sage_mode(body),
        link_continue=bool(body.link_continue),
        append_to_chain=append_chain,
        seamless=bool(body.seamless) and seg_count == 1 and len(segment) <= MULTISHOT_MAX_SHOTS,
        post_pass=body.post_pass,
    )
    queued = await cinema_produce(cp)
    batch_id = str(queued.get("cinema_batch") or "")
    job_ids = [str(j.get("id")) for j in (queued.get("jobs") or []) if j.get("id")]
    batches = list(plan.get("segment_batches") or [])
    seg_jobs = list(plan.get("segment_job_ids") or [])
    while len(batches) <= seg_idx:
        batches.append("")
    while len(seg_jobs) <= seg_idx:
        seg_jobs.append([])
    batches[seg_idx] = batch_id
    seg_jobs[seg_idx] = job_ids
    plan["segment_batches"] = batches
    plan["segment_job_ids"] = seg_jobs
    plan["current_segment"] = seg_idx
    plan["clip_sec"] = clip
    plan["total_sec"] = total
    plan["segment_size"] = seg_size
    plan["status"] = "producing"
    lib["film_plan"] = plan
    lib["duration"] = clip
    lib["shots"] = shots_clean
    cinema.save(lib)
    missing = cinema.characters_missing_stills(lib)
    st = _film_plan_status(cinema.load())
    return {
        **queued,
        "film_plan": plan,
        "segment_index": seg_idx,
        "segment_count": seg_count,
        "missing_stills": missing,
        "film_status": st,
    }


@app.post("/api/cinema/film-plan/concat")
async def cinema_film_plan_concat():
    """Join all segment clips in order (film plan job ids)."""
    lib = cinema.load()
    plan = lib.get("film_plan")
    if not isinstance(plan, dict):
        raise HTTPException(400, "No film plan")
    plan = cinema._clean_film_plan(plan)
    ids: list[str] = []
    for row in plan.get("segment_job_ids") or []:
        if isinstance(row, list):
            ids.extend([str(x) for x in row if str(x).strip()])
    if len(ids) < 2:
        raise HTTPException(400, "At least 2 clips are needed to join")
    batch_id = str(uuid.uuid4())[:8]
    result = await clips_concat(ClipsConcatBody(job_ids=ids, batch_id=batch_id))
    plan["concat_done"] = True
    plan["final_batch_id"] = batch_id
    plan["status"] = "concat"
    lib["film_plan"] = plan
    audio = cinema._clean_audio(lib.get("audio"))
    audio["last_batch"] = batch_id
    lib["audio"] = audio
    cinema.save(lib)
    return {**result, "film_plan": plan}


@app.post("/api/cinema/mux")
async def cinema_mux(body: CinemaMuxBody):
    """Keep per-shot dialogue/SFX and mix one uploaded film score underneath."""
    lib = cinema.load()
    audio = cinema._clean_audio(lib.get("audio"))
    batch_id = (body.batch_id or audio.get("last_batch") or "").strip()
    if not batch_id:
        raise HTTPException(400, "no film series — queue it first")
    score_id = (body.score_id or audio.get("score_id") or "").strip()
    if not score_id:
        raise HTTPException(400, "no film music — upload it once")
    vol = 0.16 if body.score_volume is None else float(body.score_volume)
    try:
        result = await _mix_cinema_batch(
            batch_id,
            score_id,
            vol,
            level_audio=body.level_audio,
            color_match=body.color_match,
        )
    except HTTPException:
        raise
    except Exception as e:
        slog.error("cinema mux failed", err=e, batch=batch_id)
        raise HTTPException(500, str(e)[-400:])
    audio["last_batch"] = batch_id
    lib["audio"] = audio
    cinema.save(lib)
    slog.info("cinema mux ok", batch=batch_id, clips=result.get("clips"))
    return result


@app.post("/api/cinema/concat")
async def cinema_concat(body: CinemaMuxBody):
    """Join cinema-batch clips in shot order (keep dialogue)."""
    if body.job_ids and len(body.job_ids) >= 2:
        return await clips_concat(
            ClipsConcatBody(
                job_ids=body.job_ids,
                batch_id=body.batch_id,
                level_audio=body.level_audio,
                color_match=body.color_match,
            )
        )
    lib = cinema.load()
    audio = cinema._clean_audio(lib.get("audio"))
    batch_id = (body.batch_id or audio.get("last_batch") or "").strip()
    if not batch_id:
        raise HTTPException(400, "no film series — queue it first")
    paths = await _cinema_clip_paths(batch_id)
    CINEMA_FINALS.mkdir(parents=True, exist_ok=True)
    out = CINEMA_FINALS / f"{batch_id}_final.mp4"
    report: dict = {}
    try:
        await asyncio.to_thread(
            concat_keep_audio,
            video_paths=paths,
            out_path=out,
            level_audio=body.level_audio,
            color_match=body.color_match,
            report=report,
        )
    except Exception as e:
        raise HTTPException(500, str(e)[-400:])
    lib = cinema.load()
    audio = cinema._clean_audio(lib.get("audio"))
    audio["last_batch"] = batch_id
    lib["audio"] = audio
    cinema.save(lib)
    return {
        "ok": True,
        "batch_id": batch_id,
        "clips": len(paths),
        "final_url": f"/api/cinema/final/{batch_id}",
        "polish": report,
    }


@app.post("/api/clips/concat")
async def clips_concat(body: ClipsConcatBody):
    """Join user-selected finished clips (keeps each clip's audio)."""
    ids = [str(x).strip() for x in (body.job_ids or []) if str(x).strip()]
    if len(ids) < 2:
        raise HTTPException(400, "select at least 2 clips")
    paths = await _paths_for_job_ids(ids)
    batch_id = (body.batch_id or "").strip()
    if not batch_id:
        for jid in ids:
            rec = _job_record(jid) or {}
            bid = str(rec.get("cinema_batch") or "").strip()
            if bid:
                batch_id = bid
                break
    if not batch_id:
        batch_id = str(uuid.uuid4())[:8]
    CINEMA_FINALS.mkdir(parents=True, exist_ok=True)
    out = CINEMA_FINALS / f"{batch_id}_final.mp4"
    report: dict = {}
    try:
        await asyncio.to_thread(
            concat_keep_audio,
            video_paths=paths,
            out_path=out,
            level_audio=body.level_audio,
            color_match=body.color_match,
            report=report,
        )
    except Exception as e:
        raise HTTPException(500, str(e)[-400:])
    lib = cinema.load()
    audio = cinema._clean_audio(lib.get("audio"))
    audio["last_batch"] = batch_id
    if body.title:
        audio["last_merge_title"] = body.title.strip()
    lib["audio"] = audio
    cinema.save(lib)
    slog.info("clips concat ok", batch=batch_id, clips=len(paths), ids=len(ids))
    return {
        "ok": True,
        "batch_id": batch_id,
        "clips": len(paths),
        "job_ids": ids,
        "final_url": f"/api/cinema/final/{batch_id}",
        "polish": report,
    }


@app.get("/api/cinema/films")
async def cinema_films():
    return {"films": cinema.list_films(), "active": cinema.load().get("film_id")}


class CinemaFilmBody(BaseModel):
    action: str = "new"
    id: Optional[str] = None


@app.post("/api/cinema/films")
async def cinema_films_post(body: CinemaFilmBody):
    act = (body.action or "").strip().lower()
    if act == "new":
        return cinema.new_film()
    if act == "switch":
        try:
            return cinema.switch_film(body.id or "")
        except FileNotFoundError:
            raise HTTPException(404, "no film")
    if act == "delete":
        async with _lock:
            fid = str(body.id or "")
            if not re.fullmatch(r"[a-zA-Z0-9_-]+", fid):
                raise HTTPException(400, "Invalid film id")
            related = [j for j in _jobs if str(j.get("film_id") or "") == fid]
            if any(j.get("status") in ("queued", "running") for j in related):
                raise HTTPException(409, "Wait until this film's production is finished before deleting it")
            path = cinema.FILMS_DIR / f"{fid}.json"
            removed = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            result = cinema.delete_film(fid)
            story_memory.path_for(DATA, fid).unlink(missing_ok=True)
            from lib.project_media_cleanup import collect
            cleanup = collect(DATA, removed=[removed, *related], min_age=0)
            if cleanup.get("errors"):
                slog.warn("film media cleanup retained files", errors=cleanup["errors"])
            return result
    raise HTTPException(400, "action: new | switch | delete")


@app.get("/api/cinema/export")
async def cinema_export():
    data = cinema.export_zip()
    title = (cinema.load().get("title") or "film").strip() or "film"
    safe = re.sub(r"[^\w\-]+", "_", title)[:40] or "film"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe}.h3film.zip"'},
    )


@app.get("/api/cinema/export-json")
async def cinema_export_json():
    return cinema.export_project_json()


@app.get("/api/cinema/json-template")
async def cinema_json_template(kind: str = ""):
    """Blank cinema template. kind=seamless → Kesintisiz (max 8); else 12×5s Film."""
    return cinema.project_json_template(kind or "")


class CinemaImportJsonBody(BaseModel):
    payload: Optional[Any] = None
    text: Optional[str] = None
    mode: str = "replace"
    save_to_library: bool = False
    new_film: bool = True
    generate_sheets: bool = False
    keep_stills: bool = True
    redo_characters: bool = False
    chapter: Optional[str] = None
    expected_film_id: Optional[str] = None


@app.post("/api/cinema/import-json")
async def cinema_import_json(body: CinemaImportJsonBody):
    if body.expected_film_id and cinema.load().get("film_id") != body.expected_film_id:
        raise HTTPException(409, "aiDirector.filmChanged")
    raw: Any = body.payload
    if raw is None and body.text:
        try:
            raw = json.loads(body.text)
        except Exception as e:
            raise HTTPException(400, f"JSON parse error: {e}") from e
    if raw is None:
        raise HTTPException(400, "payload or text is required")
    try:
        out = cinema.import_project_json(
            raw,
            mode=body.mode or "replace",
            save_to_library=bool(body.save_to_library),
            new_film=bool(body.new_film),
            keep_stills=bool(body.keep_stills),
            redo_characters=bool(body.redo_characters),
            chapter=str(body.chapter or "").strip() or None,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)[:400]) from e
    except Exception as e:
        raise HTTPException(400, str(e)[:400]) from e
    sheets: list[dict[str, Any]] = []
    if body.generate_sheets:
        try:
            new_assets = out.get("new_assets") if isinstance(out.get("new_assets"), dict) else {}
            only_names = {
                "character": new_assets.get("characters") or [],
                "creature": new_assets.get("creatures") or [],
                "vehicle": new_assets.get("vehicles") or [],
                "location": new_assets.get("locations") or [],
            }
            # New cast only; also require mention in imported / existing scenes
            sheets = await _queue_sheets_for_cinema(
                out.get("cinema") or {},
                only_names=only_names,
                mentioned_only=True,
                force=bool(body.redo_characters),
            )
        except Exception as e:
            slog.warn("cinema import-json sheets", err=e)
        # Reload cinema after sheet upserts
        out["cinema"] = cinema.load()
        out["counts"] = {
            "characters": len(out["cinema"].get("characters") or []),
            "locations": len(out["cinema"].get("locations") or []),
            "creatures": len(out["cinema"].get("creatures") or []),
            "vehicles": len(out["cinema"].get("vehicles") or []),
            "sections": len(out["cinema"].get("shots") or []),
        }
    out["sheets_queued"] = sheets
    slog.info(
        "cinema import-json",
        mode=out.get("mode"),
        chapter=out.get("chapter"),
        counts=out.get("counts"),
        sheets=len(sheets),
    )
    return out


class CinemaAIPlanBody(BaseModel):
    story: str = Field(min_length=1, max_length=24000)
    shot_count: int = Field(default=12, ge=1, le=40)
    film_id: str
    ui_lang: str = "tr"
    model: Optional[str] = None
    continuum: Optional[bool] = None


class StoryMemoryBody(BaseModel):
    film_id: str
    revision: int = Field(ge=0)
    rules: str = Field(max_length=12000)
    events: str = Field(max_length=12000)
    knowledge: str = Field(max_length=12000)
    threads: str = Field(max_length=12000)


def _memory_film(fid):
    film = cinema.load()
    if not fid or film.get("film_id") != fid:
        raise HTTPException(409, "aiDirector.filmChanged")
    return film


@app.get("/api/cinema/story-memory")
async def get_story_memory(film_id: str):
    film = _memory_film(film_id)
    notes = story_memory.read(DATA, film_id)
    return {
        **notes,
        "title": film.get("title"),
        "board": story_memory.scenes(film),
        "draft_proposals": story_memory.suggest_notes(film),
        "conflict_warnings": story_memory.flag_conflicts(notes, film),
    }


@app.put("/api/cinema/story-memory")
async def put_story_memory(body: StoryMemoryBody):
    _memory_film(body.film_id)
    try:
        return story_memory.write(DATA, body.film_id, body.revision, body.model_dump())
    except ValueError as exc:
        raise HTTPException(409, "memory.conflict") from exc


_cinema_ai_plan_lock = asyncio.Lock()


@app.post("/api/cinema/ai-plan")
async def cinema_ai_plan(body: CinemaAIPlanBody):
    if not body.story.strip():
        raise HTTPException(400, "aiDirector.needStory")
    if _cinema_ai_plan_lock.locked():
        raise HTTPException(409, "aiDirector.busy")
    async with _cinema_ai_plan_lock:
        current = cinema.load()
        if current.get("film_id") != body.film_id:
            raise HTTPException(409, "aiDirector.filmChanged")
        if not await llm.healthy():
            raise HTTPException(503, "aiDirector.offline")
        model = await llm.resolve_model(body.model or _director_model)
        clip = int(current.get("duration") or 5)
        continuum_mode = body.continuum if body.continuum is not None else current.get('studio_mode') == 'seamless'
        messages = cinema_planner.planning_messages(current, cinema.project_json_template(),
            body.story.strip(), body.shot_count, clip, body.ui_lang,
            story_memory.context(DATA, current, body.story),
            continuum=continuum_mode)
        try:
            package = await cinema_planner.generate_package(llm, model, messages, current, body.shot_count, continuum=continuum_mode)
        except ValueError as exc:
            raise HTTPException(502, str(exc)) from exc
        except Exception as exc:
            slog.warn("cinema AI director failed", err=str(exc))
            raise HTTPException(502, "aiDirector.failed") from exc
        if cinema.load().get("film_id") != body.film_id:
            raise HTTPException(409, "aiDirector.filmChanged")
        chapters = set(current.get("chapters") or []) | {s.get("chapter") for s in current.get("shots", [])}
        n = 1
        while f"Bölüm {n}" in chapters or f"Chapter {n}" in chapters:
            n += 1
        # Planning returns a validated package. The UI applies it through the same JSON importer.
        return {"ok": True, "payload": package, "film_id": body.film_id, "chapter": f"Bölüm {n}",
                "shot_count": body.shot_count, "duration": clip, "model": model}


@app.post("/api/cinema/import")
async def cinema_import(file: UploadFile = File(...)):
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "empty file")
    name = (file.filename or "").lower()
    # JSON package (.json) — text cast + sections
    if name.endswith(".json") or (raw[:1] in (b"{", b"[") and b"PK" != raw[:2]):
        try:
            payload = json.loads(raw.decode("utf-8-sig"))
        except Exception as e:
            raise HTTPException(400, f"Could not read JSON: {e}") from e
        try:
            out = cinema.import_project_json(payload, mode="replace", new_film=True)
        except Exception as e:
            raise HTTPException(400, str(e)[:300]) from e
        out["cinema"] = cinema.load()
        out["sheets_queued"] = []
        return out
    try:
        return cinema.import_zip(raw)
    except Exception as e:
        raise HTTPException(400, str(e)[:300])


@app.get("/api/cinema/preview")
async def cinema_preview():
    return cinema.produce_preview()


class CinemaStillBody(BaseModel):
    job_id: str
    asset_id: str
    kind: str = "character"


@app.post("/api/cinema/still-from-clip")
async def cinema_still_from_clip(body: CinemaStillBody):
    job = _clip_record(body.job_id) or next(
        (j for j in _gallery if str(j.get("id")) == body.job_id), None
    )
    if not job:
        raise HTTPException(404, "no clip")
    try:
        await _prepare_last_frame(job, upload=True)
    except Exception as e:
        raise HTTPException(400, f"no last frame: {e}")
    src = Path(job.get("last_frame_path") or "")
    if not src.is_file():
        raise HTTPException(400, "last frame file is missing")
    kind = "character" if (body.kind or "character") != "location" else "location"
    lib = cinema.load()
    key = "characters" if kind == "character" else "locations"
    found = next((x for x in lib.get(key) or [] if x.get("id") == body.asset_id), None)
    if not found:
        raise HTTPException(404, "no card")
    images = list(found.get("images") or [])
    if len(images) >= cinema.MAX_ASSET_IMAGES:
        raise HTTPException(400, "At most 5 images per card")
    rid = str(uuid.uuid4())[:12]
    dest = REFS / f"h3_ref_{rid}.png"
    REFS.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    try:
        comfy_name = await comfy.upload_image(dest, dest.name)
    except Exception as e:
        raise HTTPException(502, f"Comfy upload error: {e}") from e
    images.append({"file": comfy_name, "url": f"/api/refs/{comfy_name}"})
    found["images"] = images
    return cinema.upsert_asset(kind, found)


@app.get("/api/cinema/final/{batch_id}")
async def cinema_final(batch_id: str):
    bid = Path(batch_id).name
    path = CINEMA_FINALS / f"{bid}_final.mp4"
    if not path.exists():
        raise HTTPException(404, "no final — mix it into the film first")
    return FileResponse(path, media_type="video/mp4", filename=f"h3_film_{bid}.mp4")


@app.post("/api/storyboard")
async def storyboard(body: StoryboardBody):
    """Queue N-1 FL2VA jobs: first=img[i], last=img[i+1]."""
    if body.duration not in ALLOWED_DURATIONS:
        raise HTTPException(400, f"duration must be one of {ALLOWED_DURATIONS}")
    if str(body.quality) not in QUALITY_SHORT_EDGE:
        raise HTTPException(400, "quality must be 352, 480, 608, 736, 768, or 1088 (aliases: 720, 1080)")
    if not await comfy.healthy():
        raise HTTPException(503, "ComfyUI is not running")
    images = [str(x) for x in (body.image_names or []) if x]
    if len(images) < 2:
        raise HTTPException(400, "At least 2 keyframe images are needed")
    if len(images) > 40:
        raise HTTPException(400, "En fazla 40 keyframe")
    await _free_llm_for_production()
    purpose = (body.purpose or "").strip() or None
    silent = bool(body.silent_audio)
    w, h = resolve_size(body.aspect, body.quality)
    seed_base = body.seed if body.seed >= 0 else int(time.time() * 1000) % (2**53)
    steps = body.steps if body.steps and body.steps > 0 else 20
    sampler = body.sampler or "res_multistep"
    scheduler = body.scheduler or "simple"
    steps, sampler, scheduler = _with_lora_preset(body, steps, sampler, scheduler)
    n_clips = len(images) - 1
    prompts = list(body.prompts or [])
    shared = (body.shared_prompt or "").strip()
    created = []
    batch_id = str(uuid.uuid4())[:8]
    for i in range(n_clips):
        dur_s = float(body.duration)
        align = (
            f"How the reference pictures align with the target video — "
            f"Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; "
            f"Picture 2 (from Shot 1) aligns with the {dur_s:.2f}-second mark of the target video.\n\n"
        )
        piece = (prompts[i] if i < len(prompts) else "").strip() or shared
        if not piece:
            piece = (
                f"[Shot 1] Live-action or matching the style of the keyframes, "
                f"continuous single shot interpolating from Picture 1 to Picture 2. "
                f"One continuous shot, no cuts."
            )
        if "Picture 1" not in piece and "aligns with" not in piece.lower():
            piece = align + piece
        piece = apply_audio_policy(
            piece,
            {
                "purpose": purpose or ("music_video" if silent else "short_film"),
                "silentAudio": silent,
            },
        )
        job = {
            "id": str(uuid.uuid4()),
            "status": "queued",
            "prompt": piece,
            "duration": body.duration,
            "aspect": body.aspect,
            "quality": normalize_quality(body.quality),
            "width": w,
            "height": h,
            "seed": (seed_base + i) % (2**53),
            "steps": steps,
            "sampler": sampler,
            "scheduler": scheduler,
            "continue_from": None,
            "first_frame_name": images[i],
            "last_frame_name": images[i + 1],
            "ref_images": [],
            "ref_videos": [],
            "progress": 0,
            "progress_label": "queued",
            "error": None,
            "output": None,
            "created_at": time.time(),
            "mode": "t2v",
            "silent_audio": silent,
            "purpose": purpose,
            "sage_attention": _sage_mode(body),
            "batch_id": batch_id,
            "batch_index": i + 1,
            "batch_total": n_clips,
            "storyboard": True,
            "h3_models": h3_models.resolve("fl2va"),
            **_lora_fields(body),
        }
        created.append(job)
    async with _lock:
        _jobs.extend(created)
        _save_jobs()
    slog.info(
        "storyboard queued",
        clips=n_clips,
        batch=batch_id,
        duration=body.duration,
    )
    return {"count": len(created), "batch_id": batch_id, "jobs": created}


@app.get("/api/refs/{filename}")
async def get_ref(filename: str):
    name = Path(filename).name
    path = REFS / name
    if not path.exists():
        raise HTTPException(404, "no ref")
    media = "image/png"
    low = name.lower()
    if low.endswith((".jpg", ".jpeg")):
        media = "image/jpeg"
    elif low.endswith(".webp"):
        media = "image/webp"
    return FileResponse(path, media_type=media)


@app.get("/api/clips/{job_id}/last-frame")
async def clip_last_frame(job_id: str):
    job = _clip_record(job_id)
    if not job:
        raise HTTPException(404, "no job")
    p = job.get("last_frame_path")
    if p and Path(p).exists():
        return FileResponse(p, media_type="image/png")
    # lazy build
    try:
        await _prepare_last_frame(job, upload=False)
    except Exception as e:
        raise HTTPException(404, f"no last frame: {e}")
    p2 = job.get("last_frame_path")
    if p2 and Path(p2).exists():
        return FileResponse(p2, media_type="image/png")
    raise HTTPException(404, "no last frame")


@app.post("/api/jobs/{job_id}/prepare-last-frame")
async def prepare_last_frame_api(job_id: str):
    job = _clip_record(job_id)
    if not job:
        raise HTTPException(404, "no job")
    if job.get("status") != "done":
        raise HTTPException(400, "job is not done")
    try:
        await _prepare_last_frame(job, upload=True)
    except Exception as e:
        raise HTTPException(500, str(e))
    return {
        "id": job_id,
        "last_frame_url": job.get("last_frame_url"),
        "last_frame_name": job.get("last_frame_name"),
        "last_frame_path": job.get("last_frame_path"),
    }


@app.get("/api/proxy/view")
async def proxy_view(filename: str, subfolder: str = "", type: str = "output"):
    url = f"{COMFY_URL}/view"
    async with httpx.AsyncClient(timeout=120.0) as c:
        r = await c.get(url, params={"filename": filename, "subfolder": subfolder, "type": type})
        if r.status_code >= 400:
            raise HTTPException(r.status_code, r.text)
        from fastapi.responses import Response

        return Response(content=r.content, media_type=r.headers.get("content-type", "video/mp4"))


# ─── Director LLM (Ollama / LM Studio / llama.cpp / cloud) ───────


class LlmSettingsBody(BaseModel):
    provider: Optional[str] = None
    ollama_base_url: Optional[str] = None
    lmstudio_base_url: Optional[str] = None
    llamacpp_base_url: Optional[str] = None
    openai_api_key: Optional[str] = None
    nvidia_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    grok_api_key: Optional[str] = None
    claude_api_key: Optional[str] = None
    ollama_model: Optional[str] = None
    lmstudio_model: Optional[str] = None
    llamacpp_model: Optional[str] = None
    embedded_model: Optional[str] = None
    embedded_device: Optional[str] = None
    embedded_wait: Optional[bool] = None
    openai_model: Optional[str] = None
    nvidia_model: Optional[str] = None
    gemini_model: Optional[str] = None
    grok_model: Optional[str] = None
    claude_model: Optional[str] = None


@app.get("/api/production")
async def production_get():
    """Saved production-tab snapshot (settings + prompt list). Does not alter job queue."""
    if not PRODUCTION_FILE.exists():
        return {"ok": True, "saved": False, "production": None}
    try:
        raw = json.loads(PRODUCTION_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {"ok": True, "saved": False, "production": None}
        return {"ok": True, "saved": True, "production": raw}
    except Exception as e:
        raise HTTPException(500, f"could not read production: {e}")


@app.post("/api/production")
async def production_save(body: dict[str, Any]):
    """Persist production-tab UI state. Never touches Comfy jobs / gallery."""
    if not isinstance(body, dict):
        raise HTTPException(400, "invalid body")
    snap = dict(body)
    snap["version"] = int(snap.get("version") or 1)
    snap["saved_at"] = time.time()
    # Strip huge / volatile fields
    snap.pop("jobs", None)
    PRODUCTION_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PRODUCTION_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PRODUCTION_FILE)
    slog.info(
        "production saved",
        prompts=len(snap.get("queueItems") or []),
        purpose=snap.get("projectPurpose") or "",
        duration=snap.get("duration"),
    )
    return {"ok": True, "saved": True, "saved_at": snap["saved_at"], "production": snap}


@app.get("/api/llm/settings")
async def llm_settings_get():
    return {"ok": True, **llm.public_settings()}


@app.get("/api/llm/models")
async def llm_models_list(provider: Optional[str] = None, base_url: Optional[str] = None):
    """Models for the given provider. Does not change the saved active provider."""
    data = await llm.list_models_for(provider, base_url=base_url)
    return data


@app.post("/api/llm/settings")
async def llm_settings_set(body: LlmSettingsBody):
    global _director_model
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    cfg = llm.save(patch)
    probe = await llm.probe()
    _director_model = probe.get("default_model")
    slog.info(
        "llm settings saved",
        provider=cfg.get("provider"),
        online=probe.get("online"),
        model=_director_model,
    )
    return {
        "ok": True,
        **llm.public_settings(),
        "online": bool(probe.get("online")),
        "detail": probe.get("detail"),
        "models": probe.get("models") or [],
        "default_model": _director_model,
    }


class EmbeddedModelBody(BaseModel):
    model_id: str = ""
    device: str = ""
    wait: bool = False


@app.get("/api/llm/embedded")
async def llm_embedded_status():
    cfg = llm.load()
    model_id = str(cfg.get("embedded_model") or embedded_llm_mod.DEFAULT_EMBEDDED_MODEL)
    embedded_llm_mod.embedded_llm.device = str(cfg.get("embedded_device") or "gpu")
    probe = await embedded_llm_mod.embedded_llm.probe(model_id if model_id in embedded_llm_mod.EMBEDDED_CATALOG else embedded_llm_mod.DEFAULT_EMBEDDED_MODEL)
    return {
        "ok": True,
        "models": embedded_llm_mod.embedded_llm.public_models(),
        "candidates": embedded_llm_mod.public_candidates(),
        "comparison_group": list(embedded_llm_mod.COMPARISON_GROUP),
        "download": embedded_llm_mod.embedded_llm.download_status(),
        "device": embedded_llm_mod.embedded_llm.device,
        "wait": bool(cfg.get("embedded_wait")),
        "loaded": embedded_llm_mod.embedded_llm.loaded(),
        "gpu": gpu_gate.snapshot(),
        "probe": probe,
        "selected": model_id,
    }


@app.post("/api/llm/embedded/download")
async def llm_embedded_download(body: EmbeddedModelBody):
    try:
        status = embedded_llm_mod.embedded_llm.start_download(body.model_id)
    except embedded_llm_mod.ModelError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "download": status}


@app.post("/api/llm/embedded/cancel")
async def llm_embedded_cancel():
    gpu_gate.request_cancel()
    return {"ok": True, "download": embedded_llm_mod.embedded_llm.cancel_download()}


@app.post("/api/llm/embedded/retry")
async def llm_embedded_retry(body: EmbeddedModelBody):
    return await llm_embedded_download(body)


@app.post("/api/llm/embedded/test")
async def llm_embedded_test(body: EmbeddedModelBody):
    model_id = body.model_id or str(llm.load().get("embedded_model") or "")
    return embedded_llm_mod.embedded_llm.test_connection(model_id)


@app.post("/api/llm/embedded/unload")
async def llm_embedded_unload():
    freed = embedded_llm_mod.embedded_llm.unload()
    return {"ok": True, "freed": freed, "loaded": embedded_llm_mod.embedded_llm.loaded()}


class NotifySettingsBody(BaseModel):
    enabled: Optional[bool] = None
    provider: Optional[str] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_bot_username: Optional[str] = None
    ntfy_server: Optional[str] = None
    ntfy_topic: Optional[str] = None
    on_batch_done: Optional[bool] = None
    on_each_clip: Optional[bool] = None
    on_error: Optional[bool] = None
    akifactory_path: Optional[str] = None


class NotifyImportBody(BaseModel):
    path: Optional[str] = None


class LoraDownloadBody(BaseModel):
    id: str = ""


class LoraImportBody(BaseModel):
    url: str = ""
    filename: Optional[str] = None


class LoraAccessBody(BaseModel):
    civitai_api_key: str = Field(max_length=1000)


@app.get("/api/h3-enhancements")
async def h3_enhancements_get():
    async with httpx.AsyncClient(timeout=5) as client:
        try:
            response = await client.get(f"{COMFY_URL}/object_info")
            nodes = response.json() if response.is_success else {}
        except Exception:
            nodes = {}
    return {**h3_enhancements.settings(),
            "refmod_ready": all(n in nodes for n in ("H3StudioRefMods", "SkebaCachedMiniMaxH3ReferenceToVideo")),
            "hyperflow_ready": "ApplyHyperFlowH3" in nodes}


_capability_cache = {"at": 0.0, "value": None}


@app.get('/api/video-workflows')
async def workflow_capabilities():
    if _TEST_ISOLATION:
        return {"continuum_ready": True, "native_tail_ready": False, "continuum_max_chunks": 16}
    now = time.time()
    cached = _capability_cache.get("value")
    if isinstance(cached, dict) and now - float(_capability_cache.get("at") or 0) < 8:
        return cached
    async with httpx.AsyncClient(timeout=5) as client:
        try:
            response = await client.get(f'{COMFY_URL}/object_info')
            available = response.json() if response.is_success else {}
        except Exception:
            available = {}
    value = {'continuum_ready': all(n in available for n in (
                continuum.SAMPLER, 'H3ContinuumAssembleSeamV35')),
            'native_tail_ready': all(n in available for n in native_continuation.REQUIRED_NODES),
            'continuum_max_chunks':16}
    _capability_cache["at"] = now
    _capability_cache["value"] = value
    return value


class LabelsBody(BaseModel):
    labels: list[dict] = []


@app.post('/api/clips/{clip_id}/labels')
async def label_clip(clip_id: str, body: LabelsBody):
    source = _clip_record(clip_id)
    if not source:
        raise HTTPException(404, 'Clip not found')
    if source.get('status', 'done') != 'done':
        raise HTTPException(409, 'The video render must finish first')
    try:
        video_labels.clean_labels(body.labels)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    src = await _ensure_job_video(source)
    label_id = str(uuid.uuid4())
    out = CLIPS / f'{label_id}.mp4'
    try:
        info = await asyncio.to_thread(video_labels.burn, src, out, body.labels)
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(500, str(exc)[-400:]) from exc
    # Continuation state belongs to the unlabelled source, so it is not copied.
    job = {key: value for key, value in source.items() if key in (
        'prompt', 'aspect', 'quality', 'seed', 'steps', 'sampler', 'scheduler', 'h3_models', 'lora_name',
        'lora_strength', 'lora_strengths', 'effective_lora_name', 'effective_lora_strength', 'effective_spectrum',
        'silent_audio', 'purpose', 'ref_images', 'mode', 'lane', 'scene_title', 'film_id', 'shot_id', 'shot_index')}
    now = time.time()
    job.update(id=label_id, status='done', progress=100, progress_label='done', width=info['width'], height=info['height'],
               duration=max(1, round(info['duration'])) if info['duration'] else source.get('duration'),
               created_at=now, started_at=now, done_at=now, local_path=str(out), error=None,
               output={'filename': out.name, 'subfolder': '', 'type': 'studio', 'url': f'/api/clips/{label_id}/video'},
               labels_source_id=clip_id, overlay_labels=info['labels'])
    job['download_name'] = video_download_name(job, item_id=label_id)
    async with _lock:
        _jobs.append(job)
        _save_jobs()
    _archive_job_to_gallery(job)
    slog.info('clip labels burned', source=clip_id[:8], id=label_id[:8], labels=len(info['labels']))
    return job


class UpscaleBody(BaseModel):
    quality: str = "light"


@app.get("/api/upscale/catalog")
async def upscale_catalog():
    return video_upscale.catalog()


@app.post("/api/clips/{clip_id}/upscale")
async def upscale_clip(clip_id: str, body: UpscaleBody):
    source = _clip_record(clip_id)
    if not source:
        raise HTTPException(404, "Clip not found")
    if source.get("status", "done") != "done":
        raise HTTPException(409, "The video render must finish first")
    try:
        spec = video_upscale.quality_spec(body.quality)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    missing = video_upscale.missing_models(spec["id"])
    if missing:
        raise HTTPException(
            409,
            {
                "code": "upscale.missingModels",
                "files": missing,
                "detail": "Missing upscale models: " + ", ".join(missing),
            },
        )
    src_w = int(source.get("width") or 1280)
    src_h = int(source.get("height") or 720)
    scale = int(spec["scale"])
    now = time.time()
    job = {
        "id": str(uuid.uuid4()),
        "status": "queued",
        "prompt": f"Upscale · {spec['label_en']}",
        "duration": max(1, int(source.get("duration") or 5)),
        "aspect": source.get("aspect") or "16:9",
        "quality": source.get("quality") or "hd",
        "width": src_w * scale,
        "height": src_h * scale,
        "seed": int(source.get("seed") or 0),
        "steps": 1,
        "sampler": "upscale",
        "scheduler": "upscale",
        "progress": 0,
        "progress_label": "queued",
        "error": None,
        "output": None,
        "created_at": now,
        "mode": "upscale",
        "lane": source.get("lane") or "scene",
        "silent_audio": False,
        "purpose": "upscale",
        "upscale_source_id": clip_id,
        "upscale_quality": spec["id"],
        "upscale_models": list(spec["models"]),
        "scene_title": source.get("scene_title"),
        "film_id": source.get("film_id"),
        "shot_id": source.get("shot_id"),
        "shot_index": source.get("shot_index"),
    }
    job["download_name"] = video_download_name(job, item_id=job["id"])
    async with _lock:
        _jobs.append(job)
        _save_jobs()
    _ensure_queue_loop()
    slog.info("clip upscale queued", source=clip_id[:8], id=job["id"][:8], quality=spec["id"])
    return job


@app.post("/api/h3-enhancements")
async def h3_enhancements_set(body: dict[str, Any]):
    if not isinstance(body.get("refmod_enabled"), bool):
        raise HTTPException(400, "refmod_enabled must be a boolean")
    if body["refmod_enabled"] and not (await h3_enhancements_get())["refmod_ready"]:
        raise HTTPException(400, "RefMod tools are not loaded; install Film tools and restart Studio")
    h3_enhancements.save_settings(body["refmod_enabled"])
    return await h3_enhancements_get()


@app.get("/api/loras/access")
async def loras_access_get():
    return {"configured": bool(lora_access.key())}


@app.post("/api/loras/access")
async def loras_access_set(body: LoraAccessBody):
    lora_access.save(body.civitai_api_key)
    return {"configured": bool(lora_access.key())}


@app.get("/api/loras")
async def loras_get():
    return {
        "ok": True,
        "loras": public_list(),
        "download": dict(_lora_dl_status),
    }


@app.get("/api/film-tools")
async def film_tools_get():
    return {"comfy_url": comfy.base_url,
            "look_sheets": (COMFY_ROOT / "custom_nodes" / "ComfyUI-H3LookSheets").is_dir(),
            "native_av": (COMFY_ROOT / "custom_nodes" / "Herrgotts-H3-Infinite-Continuation-Suite").is_dir(),
            "workflows": [p.name for p in (COMFY_ROOT / "user" / "default" / "workflows").glob("H3 Studio *.json")]}


class H3ModelsBody(BaseModel):
    unet: Optional[str] = None
    unet_ref2va: Optional[str] = None
    clip: Optional[str] = None
    vae: Optional[str] = None
    audio_vae: Optional[str] = None
    video_decoder: Optional[str] = None
    reset: bool = False


@app.get("/api/h3-models")
async def h3_models_get():
    cat = h3_models.list_catalog()
    return {
        "ok": True,
        "selected": h3_models.load(),
        "engine": optional_models.engine_status(),
        "defaults": cat["defaults"],
        "options": cat["options"],
        "folders": cat["folders"],
        "resolved": {
            "fl2va": h3_models.resolve("fl2va"),
            "ref2va": h3_models.resolve("ref2va"),
        },
    }


class OptionalModelDownloadBody(BaseModel):
    id: str


class H3EngineBody(BaseModel):
    engine: str


class ModelDeleteBody(BaseModel):
    folder: str
    file: str


def _job_weight_files():
    names=set()
    for job in _jobs:
        if job.get("status") in ("queued","running"):
            names.update((job.get("h3_models") or {}).values())
            names.update(str(job.get("lora_name") or "").split("|"))
    return names


def _selected_weight_files():
    return {Path(name).name for graph in ("fl2va", "ref2va")
            for name in h3_models.resolve(graph).values() if name}


def _protected_weight_files():
    return _selected_weight_files() | _job_weight_files()


def _weight_downloads_busy():
    return _lora_dl_status.get("busy") or model_downloads.busy() or any(m.get("busy") for m in optional_models.catalog())


async def _ensure_weights_idle():
    if any(j.get("status") == "running" for j in _jobs) or _weight_downloads_busy():
        raise HTTPException(409,{"code":"storage.busy"})
    try:
        queue=await comfy.queue_status()
    except Exception:
        raise HTTPException(409,{"code":"storage.queueUnknown"})
    if queue.get("queue_running") or queue.get("queue_pending"):
        raise HTTPException(409,{"code":"storage.busy"})
    if _weight_downloads_busy():
        raise HTTPException(409,{"code":"storage.busy"})


@app.get("/api/models/storage")
async def model_storage_get():
    selected = _selected_weight_files()
    files = model_storage.inventory(h3_models.MODELS_ROOT, selected | _job_weight_files())
    return {"files": [{**file, "selected": file["file"] in selected} for file in files]}


@app.post("/api/models/storage/delete")
async def model_storage_delete(body: ModelDeleteBody):
    async with _lock:
        await _ensure_weights_idle()
        try:
            size=model_storage.remove(h3_models.MODELS_ROOT,body.folder,body.file,_protected_weight_files())
        except FileNotFoundError:
            raise HTTPException(404,{"code":"storage.notFound"})
        except ValueError as exc:
            raise HTTPException(409,{"code":str(exc)})
        except OSError:
            raise HTTPException(409,{"code":"storage.fileBusy"})
    return {"ok":True,"removed_bytes":size}


class ModelDownloadsBody(BaseModel):
    ids: list[str] = []
    all: bool = False


class ModelDownloadDeleteBody(BaseModel):
    id: str


@app.get("/api/models/downloads")
async def model_downloads_get():
    return model_downloads.catalog()


@app.post("/api/models/downloads/install")
async def model_downloads_install(body: ModelDownloadsBody):
    try:
        return model_downloads.enqueue_all() if body.all else model_downloads.enqueue(body.ids)
    except KeyError as exc:
        raise HTTPException(404,{"code":"storage.notFound","id":str(exc.args[0])}) from exc
    except ValueError as exc:
        raise HTTPException(400, {"code": str(exc)}) from exc


@app.post("/api/models/downloads/cancel")
async def model_downloads_cancel():
    return model_downloads.cancel()


@app.post("/api/models/downloads/delete")
async def model_downloads_delete(body: ModelDownloadDeleteBody):
    async with _lock:
        await _ensure_weights_idle()
        try:
            result=model_downloads.remove(body.id, _protected_weight_files())
        except (KeyError, FileNotFoundError):
            raise HTTPException(404,{"code":"storage.notFound"})
        except ValueError as exc:
            raise HTTPException(409,{"code":str(exc)})
        except OSError:
            raise HTTPException(409,{"code":"storage.fileBusy"})
    return {"ok":True,**result}


@app.post("/api/h3-models/engine")
async def h3_engine_set(body: H3EngineBody):
    try:
        return {"ok": True, "engine": optional_models.select_engine(body.engine)}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/h3-models/optional")
async def optional_models_get():
    return {"models": optional_models.catalog()}


@app.post("/api/h3-models/optional/download")
async def optional_models_download(body: OptionalModelDownloadBody):
    try:
        return await optional_models.start(body.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/h3-models")
async def h3_models_set(body: H3ModelsBody):
    if body.reset:
        selected = h3_models.reset()
    else:
        selected = h3_models.save(body.model_dump(exclude={"reset"}))
    return {
        "ok": True,
        "selected": selected,
        "resolved": {
            "fl2va": h3_models.resolve("fl2va"),
            "ref2va": h3_models.resolve("ref2va"),
        },
    }


class LoraGuidanceBody(BaseModel):
    file: str = Field(min_length=1, max_length=250)
    guide: str = Field(default="", max_length=4000)
    triggers: str = Field(default="", max_length=500)


@app.get("/api/loras/guidance")
async def get_lora_guidance(file: str):
    try:
        return guidance(file)
    except (ValueError, OSError) as exc:
        raise HTTPException(400, "loraGuide.failed") from exc


@app.post("/api/loras/guidance")
async def set_lora_guidance(body: LoraGuidanceBody):
    try:
        return save_guidance(body.file, body.guide, body.triggers)
    except (ValueError, OSError) as exc:
        raise HTTPException(400, "loraGuide.failed") from exc


@app.post("/api/loras/download")
async def loras_download(body: LoraDownloadBody):
    spec = find_spec(lora_id=body.id or "")
    if not spec or not spec.get("file") or not spec.get("url"):
        raise HTTPException(400, "unknown LoRA")
    if spec_ready(spec):
        return {"ok": True, "ready": True, "id": spec["id"], "file": spec["file"]}
    if _lora_dl_status.get("busy"):
        return {
            "ok": True,
            "ready": False,
            "busy": True,
            "id": _lora_dl_status.get("id"),
        }
    asyncio.create_task(_download_lora_file(spec))
    return {"ok": True, "ready": False, "busy": True, "id": spec["id"]}


@app.post("/api/loras/upload")
async def loras_upload(file: UploadFile = File(...)):
    orig = Path(file.filename or "lora.safetensors").name
    if not orig.lower().endswith(".safetensors"):
        raise HTTPException(400, "sadece .safetensors")
    if not is_h3_lora_name(orig):
        raise HTTPException(
            400, "SDXL / Pony / Wan / Flux / ClipProj files are not H3 video LoRAs"
        )
    LORAS_DIR.mkdir(parents=True, exist_ok=True)
    dest = LORAS_DIR / orig
    tmp = dest.with_suffix(dest.suffix + ".part")
    size = 0
    try:
        with tmp.open("wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > 4 * 1024 * 1024 * 1024:
                    raise HTTPException(400, "LoRA is too large (max 4 GB)")
                f.write(chunk)
        if not valid_safetensors(tmp):
            raise HTTPException(400, "file is too small / empty")
        tmp.replace(dest)
    except HTTPException:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    except Exception as e:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        raise HTTPException(500, str(e)) from e
    slog.info("lora uploaded", file=orig, bytes=size)
    return {"ok": True, "file": orig, "id": f"file:{orig}", "loras": public_list()}


@app.post("/api/loras/import")
async def loras_import(body: LoraImportBody):
    """Download an H3 .safetensors LoRA from a direct HTTP(S) URL (HF resolve works)."""
    url = (body.url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "an http(s) URL is required")
    name = filename_from_url(url, body.filename or "")
    if not name:
        raise HTTPException(
            400,
            "The file name must end in .safetensors — enter a Hugging Face resolve link or file name",
        )
    if not is_h3_lora_name(name):
        raise HTTPException(
            400, "SDXL / Pony / Wan / Flux / ClipProj files are not H3 video LoRAs"
        )
    if file_ready(name):
        return {"ok": True, "ready": True, "id": f"file:{name}", "file": name, "loras": public_list()}
    if _lora_dl_status.get("busy"):
        return {
            "ok": True,
            "ready": False,
            "busy": True,
            "id": _lora_dl_status.get("id"),
        }
    spec = {
        "id": f"file:{name}",
        "file": name,
        "url": url,
    }
    asyncio.create_task(_download_lora_file(spec))
    return {"ok": True, "ready": False, "busy": True, "id": spec["id"], "file": name}


async def _download_lora_file(spec: dict) -> None:
    async with _lora_dl_lock:
        _lora_dl_status.update({"id": spec["id"], "busy": True, "error": None})
        dest = dest_for(spec)
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            if "civitai.com" in spec["url"] and not lora_access.key():
                raise ValueError("lora.civitaiKey")
            async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=30), verify=ssl.create_default_context()) as c:
                r = await lora_access.open_stream(c, spec["url"])
                try:
                    if r.status_code in (401, 403):
                        await r.aread()
                        raise ValueError("lora.civitaiKey" if "civitai.com" in spec["url"] else f"HTTP {r.status_code}")
                    r.raise_for_status()
                    kind = (r.headers.get("content-type") or "").lower()
                    if "text/html" in kind or "application/json" in kind:
                        await r.aread()
                        raise ValueError("lora.civitaiKey" if "civitai.com" in spec["url"] else "Download was not a model file")
                    with tmp.open("wb") as f:
                        async for chunk in r.aiter_bytes(1024 * 1024):
                            f.write(chunk)
                finally:
                    await r.aclose()
            await asyncio.to_thread(verify_download, tmp, spec)
            tmp.replace(dest)
            slog.info("lora downloaded", file=spec["file"], bytes=dest.stat().st_size)
        except Exception as e:
            _lora_dl_status["error"] = str(e)
            slog.warn("lora download failed", err=e)
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
        finally:
            _lora_dl_status["busy"] = False


@app.get("/api/notify/settings")
async def notify_settings_get():
    return {"ok": True, **notifier.public()}


@app.post("/api/notify/settings")
async def notify_settings_set(body: NotifySettingsBody):
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    cfg = notifier.save(patch)
    slog.info(
        "notify settings saved",
        enabled=cfg.get("enabled"),
        provider=cfg.get("provider"),
        telegram=bool((cfg.get("telegram_bot_token") or "").strip()),
    )
    return {"ok": True, **notifier.public()}


@app.post("/api/notify/import-akifactory")
async def notify_import_akifactory(body: NotifyImportBody = NotifyImportBody()):
    try:
        notifier.import_akifactory((body.path or "").strip())
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except Exception as e:
        raise HTTPException(400, str(e))
    return {"ok": True, **notifier.public()}


@app.post("/api/notify/test")
async def notify_test():
    pub = notifier.public()
    prov = (pub.get("provider") or "telegram").lower()
    if prov == "telegram" and not pub.get("telegram_configured"):
        raise HTTPException(
            400,
            "Telegram is not set up — import from AkiFactory or save a bot token + chat id",
        )
    r = await notifier.send(
        "H3 Studio · test",
        "Telegram notifications work. You will get a message like this when a render finishes.",
        priority=4,
        tags="bell,white_check_mark",
        force=True,
    )
    if not r.get("ok"):
        raise HTTPException(502, r.get("detail") or "notification could not be sent")
    return {"ok": True, **pub, "detail": r.get("detail") or "test sent"}


async def _notify_job(job: dict, event: str) -> None:
    try:
        await notifier.notify_job_event(job, event, jobs=list(_jobs))
    except Exception as e:
        slog.warn("notify failed", err=e)


@app.get("/api/director/status")
async def director_status(lang: Optional[str] = None):
    global _director_model
    probe = await llm.probe()
    online = bool(probe.get("online"))
    models: list[str] = list(probe.get("models") or [])
    default = probe.get("default_model") or _director_model
    if online and default:
        _director_model = default
    detail = probe.get("detail") or ("ok" if online else "offline")
    pub = llm.public_settings()
    return {
        "online": online,
        "provider": probe.get("provider") or pub.get("provider") or "ollama",
        "ollama_url": OLLAMA_URL,
        "models": models,
        "default_model": default,
        "default_model_ok": bool(probe.get("default_model_ok", online)),
        "detail": detail,
        "opening": opening_message(lang),
        "llm": pub,
    }


@app.post("/api/director/session")
async def director_new_session(model: Optional[str] = None, lang: Optional[str] = None):
    sid = str(uuid.uuid4())
    ui = normalize_ui_lang(lang)
    sess = {
        "id": sid,
        "model": model or _director_model,
        "ui_lang": ui,
        "messages": [{"role": "assistant", "content": opening_message(ui)}],
        "brief": None,
        "ready": False,
        "removed_characters": [],
        "removed_locations": [],
        "cinema_studio": False,
        "created_at": time.time(),
    }
    _sessions[sid] = sess
    _save_sessions()
    return {**sess, "session_id": sid}


@app.get("/api/director/sessions")
async def director_list_sessions():
    """List persisted director sessions for the studio UI tabs."""
    items = []
    for sid, sess in sorted(
        _sessions.items(),
        key=lambda x: float(x[1].get("created_at") or 0),
    ):
        msgs = sess.get("messages") or []
        preview = ""
        for m in reversed(msgs):
            if m.get("role") == "user" and (m.get("content") or "").strip():
                preview = str(m["content"]).strip().replace("\n", " ")[:36]
                break
        items.append(
            {
                "id": sid,
                "session_id": sid,
                "title": preview or "Sohbet",
                "messages": msgs,
                "ready": bool(sess.get("ready")),
                "brief": sess.get("brief"),
                "created_at": sess.get("created_at"),
            }
        )
    return {"sessions": items}


@app.delete("/api/director/session/{session_id}")
async def director_delete_session(session_id: str):
    """Delete one director session completely (remove from memory + persist)."""
    global _sessions
    async with _lock:
        if session_id not in _sessions:
            raise HTTPException(404, "No session")
        # Best-effort: remove session and persist
        _sessions.pop(session_id, None)
        _save_sessions()
    slog.info("director session deleted", session=session_id[:8])
    return {"ok": True, "id": session_id}


@app.post("/api/director/chat")
async def director_chat(body: DirectorChatBody):
    return await _director_chat_impl(body)


class DirectorPlanBody(BaseModel):
    session_id: str
    brief: Optional[dict[str, Any]] = None
    shots: Optional[list[Any]] = None
    apply_cinema: bool = False


@app.post("/api/director/plan")
async def director_save_plan(body: DirectorPlanBody):
    """Save edited shot board (Plan mode). Optionally copy prompts into cinema.json."""
    sess = _sessions.get(body.session_id)
    if not sess:
        raise HTTPException(400, "No session")
    brief = dict(sess.get("brief") or {})
    if isinstance(body.brief, dict):
        brief.update(body.brief)
    if body.shots is not None:
        cleaned = []
        clip = int(brief.get("clipDurationSec") or sess.get("clip_duration") or 5)
        raw_shots = list(body.shots)
        for i, raw in enumerate(raw_shots):
            if not isinstance(raw, dict):
                raw = {"h3Prompt": str(raw or "")}
            else:
                raw = dict(raw)
                if not (raw.get("h3Prompt") or "").strip() and (raw.get("text") or raw.get("prompt")):
                    raw["h3Prompt"] = str(raw.get("text") or raw.get("prompt") or "")
                if not (raw.get("action") or "").strip() and raw.get("h3Prompt"):
                    raw["action"] = str(raw.get("h3Prompt") or "")[:180]
            c = _clean_shot(raw, i, clip, brief=brief, total_shots=len(raw_shots))
            if c:
                cleaned.append(c)
        if cleaned:
            brief["shots"] = force_continue_chain(cleaned, brief)
            brief["expectedShotCount"] = len(brief["shots"])
            if not brief.get("clipDurationSec"):
                brief["clipDurationSec"] = clip
            if not brief.get("totalDurationSec"):
                brief["totalDurationSec"] = clip * len(brief["shots"])
    sess["brief"] = brief
    sess["ready"] = bool(brief.get("shots"))
    cinema_out = None
    missing_stills: list[str] = []
    if body.apply_cinema and (brief.get("shots") or []):
        cinema_out = cinema.ingest_from_director_brief(brief)
        missing_stills = cinema.characters_missing_stills(cinema_out)
    _sessions[body.session_id] = sess
    _save_sessions()
    slog.info("director plan saved", session=body.session_id[:8], shots=len(brief.get("shots") or []), cinema=bool(cinema_out))
    return {
        "ok": True,
        "session_id": body.session_id,
        "ready": bool(sess.get("ready")),
        "brief": brief,
        "shot_count": len(brief.get("shots") or []),
        "cinema": cinema_out,
        "missing_stills": missing_stills,
    }


class BibleGenerateBody(BaseModel):
    session_id: Optional[str] = None
    bible: dict[str, Any]
    clip_duration: Optional[int] = None
    purpose: Optional[str] = None
    visual_style: Optional[str] = None
    model: Optional[str] = None
    ui_lang: Optional[str] = None


@app.post("/api/director/bible/generate")
async def director_bible_generate(body: BibleGenerateBody):
    """Build a ProjectBible user turn and run director chat → ready brief."""
    b = body.bible or {}
    chars = b.get("characters") or []
    locs = b.get("locations") or []
    char_lines = []
    for c in chars:
        if isinstance(c, dict):
            char_lines.append(
                f"- {c.get('role') or 'character'}: {c.get('name') or ''} — {c.get('card') or ''}"
            )
        else:
            char_lines.append(f"- {c}")
    loc_lines = []
    for loc in locs:
        if isinstance(loc, dict):
            loc_lines.append(f"- {loc.get('name') or loc.get('card') or loc}")
        else:
            loc_lines.append(f"- {loc}")
    total = int(b.get("totalSeconds") or 30)
    clip = int(body.clip_duration or b.get("clipSeconds") or 5)
    if clip not in ALLOWED_DURATIONS:
        clip = 5
    genre = (body.purpose or b.get("genre") or "short_film").strip()
    style = (body.visual_style or b.get("visualStyle") or "realistic").strip()
    tone = ", ".join(b.get("tone") or []) if isinstance(b.get("tone"), list) else (b.get("tone") or "")
    forbidden = (
        ", ".join(b.get("forbidden") or [])
        if isinstance(b.get("forbidden"), list)
        else (b.get("forbidden") or "")
    )
    msg = (
        "Direktör modu ProjectBible — bundan brief üret (ready: true JSON).\n"
        f"Tür: {genre}\n"
        f"Görsel tarz: {style}\n"
        f"Toplam süre: {total} sn · klip: {clip} sn\n"
        f"Logline: {b.get('logline') or '(yok)'}\n"
        f"Ton: {tone or '(serbest)'}\n"
        f"Yasaklar: {forbidden or 'yok'}\n"
        "Karakterler (shot’lar arası kilitle):\n"
        + ("\n".join(char_lines) if char_lines else "- (belirtilmedi)")
        + "\nLokasyonlar:\n"
        + ("\n".join(loc_lines) if loc_lines else "- (belirtilmedi)")
        + "\n\nTüm shot’lar için sinematik SCENE h3Prompt yaz; "
        "karakter kartlarını birebir tekrarla. JSON brief ver."
    )
    chat_body = DirectorChatBody(
        session_id=body.session_id,
        message=msg,
        model=body.model,
        purpose=genre,
        visual_style=style,
        clip_duration=clip,
        silent_audio=genre in ("music_video", "music-video"),
        ui_lang=body.ui_lang or (_sessions.get(body.session_id) or {}).get("ui_lang"),
    )
    # stash bible on session after chat
    result = await _director_chat_impl(chat_body)
    sid = result.get("session_id") or body.session_id
    if sid and sid in _sessions:
        _sessions[sid]["bible"] = b
        _save_sessions()
    result["bible"] = b
    return result


@app.post("/api/director/chat/stream")
async def director_chat_stream(body: DirectorChatBody):
    """SSE: thinking/status heartbeats, then final result (same payload as /chat)."""
    q: asyncio.Queue = asyncio.Queue()

    def on_progress(ev: dict[str, Any]) -> None:
        try:
            q.put_nowait(ev if isinstance(ev, dict) else {"type": "status", "text": str(ev)})
        except Exception:
            pass

    async def produce() -> None:
        token = _director_progress.set(on_progress)
        try:
            result = await _director_chat_impl(body)
            await q.put({"type": "result", "data": result})
        except HTTPException as e:
            await q.put(
                {
                    "type": "error",
                    "detail": e.detail,
                    "status": e.status_code,
                }
            )
        except Exception as e:
            await q.put({"type": "error", "detail": str(e)})
        finally:
            _director_progress.reset(token)
            await q.put(None)

    async def event_gen():
        task = asyncio.create_task(produce())
        yield (
            "data: "
            + json.dumps(
                {"type": "status", "text": "Yönetmen düşünüyor…"},
                ensure_ascii=False,
            )
            + "\n\n"
        )
        while True:
            try:
                ev = await asyncio.wait_for(q.get(), timeout=1.0)
            except asyncio.TimeoutError:
                yield (
                    "data: "
                    + json.dumps({"type": "heartbeat", "t": int(time.time())})
                    + "\n\n"
                )
                if task.done():
                    # drain leftover
                    while not q.empty():
                        ev = q.get_nowait()
                        if ev is None:
                            break
                        yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
                    break
                continue
            if ev is None:
                break
            yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
        try:
            await task
        except Exception:
            pass

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


_story_context = contextvars.ContextVar("story_context", default="")
_director_ui_lang = contextvars.ContextVar("director_ui_lang", default="tr")


def _director_system_with_lang(ui_lang: Any = None) -> str:
    """Put the UI language rule before and after the Turkish Director prompt."""
    lang_block = ui_lang_addendum(ui_lang).strip()
    base = system_prompt() or ""
    return f"{lang_block}\n\n{base}\n\n{lang_block}"


async def _director_chat_impl(body: DirectorChatBody):
    session = _sessions.get(body.session_id) or {}
    use_film = body.cinema_studio if body.cinema_studio is not None else session.get("cinema_studio")
    film = None
    if use_film:
        film = _memory_film(body.expected_film_id) if body.expected_film_id else cinema.load()
        if session.get("memory_film_id") and session["memory_film_id"] != film.get("film_id"):
            raise HTTPException(409, "memory.session")
    token = _story_context.set(story_memory.context(DATA, film, body.message) if film else "")
    lang_token = _director_ui_lang.set(
        normalize_ui_lang(body.ui_lang or session.get("ui_lang"))
    )
    try:
        return await _director_chat_turn(body, film)
    finally:
        _director_ui_lang.reset(lang_token)
        _story_context.reset(token)


async def _director_chat_turn(body: DirectorChatBody, film):
    if not await llm.healthy():
        prov = llm.provider()
        hints = {
            "openai": "OpenAI API key missing/invalid — add an sk-… key in Settings.",
            "nvidia": "NVIDIA chat was refused — create a new nvapi-… key at build.nvidia.com; the model (e.g. minimaxai/minimax-m3) must be enabled for it.",
            "gemini": "Gemini API key missing/invalid — aistudio.google.com/apikey",
            "grok": "Grok (xAI) API key missing/invalid — console.x.ai",
            "claude": "Claude API key missing/invalid — console.anthropic.com",
            "ollama": "Ollama is not running — run `ollama serve` or choose a cloud LLM in Settings.",
        }
        raise HTTPException(503, hints.get(prov, "The Director LLM is not ready — check Settings."))
    sid = body.session_id
    if not sid or sid not in _sessions:
        created = await director_new_session(body.model, lang=body.ui_lang)
        sid = created["id"]
    sess = _sessions[sid]
    if film:
        sess["memory_film_id"] = film.get("film_id")
    ui_lang = normalize_ui_lang(body.ui_lang or sess.get("ui_lang"))
    sess["ui_lang"] = ui_lang
    _director_ui_lang.set(ui_lang)
    try:
        model = await llm.resolve_model(body.model or sess.get("model") or _director_model)
    except Exception as e:
        raise HTTPException(400, str(e))
    sess["model"] = model

    if body.purpose:
        sess["purpose"] = body.purpose
    if body.visual_style:
        sess["visual_style"] = body.visual_style
    if body.silent_audio is not None:
        sess["silent_audio"] = bool(body.silent_audio)
    elif (sess.get("purpose") or "").lower() in ("music_video", "music-video"):
        sess["silent_audio"] = True
    if body.clip_duration in ALLOWED_DURATIONS:
        sess["clip_duration"] = int(body.clip_duration)
    if body.cinema_studio is not None:
        sess["cinema_studio"] = bool(body.cinema_studio)

    user_msg = (body.message or "").strip()
    if user_msg:
        # Inject selected project mode so the model keeps purpose/audio policy
        purpose = sess.get("purpose")
        style = sess.get("visual_style")
        silent = bool(sess.get("silent_audio"))
        prefix_bits = []
        clip = sess.get("clip_duration")
        if clip in ALLOWED_DURATIONS:
            prefix_bits.append(
                f"clipDurationSec={clip} (her shot TAM {clip}sn; 5sn'ye bölme; "
                f"N=ceil(toplam/{clip}))"
            )
        if purpose:
            prefix_bits.append(f"purpose={purpose}")
        if style:
            prefix_bits.append(f"visualStyle={style}")
        if silent or (purpose or "").lower() in ("music_video", "music-video"):
            prefix_bits.append(
                "silentAudio=true (no dialogue/SFX/generated music — visuals only)"
            )
        if prefix_bits and not user_msg.startswith("[proje:"):
            user_msg = f"[proje: {', '.join(prefix_bits)}]\n{user_msg}"
        if sess.get("cinema_studio") and "[sinema stüdyosu]" not in user_msg.lower():
            user_msg = "[sinema stüdyosu] " + user_msg
        sess["messages"].append({"role": "user", "content": user_msg})
        if isinstance(sess.get("brief"), dict):
            sess["brief"] = merge_session_directives(sess["brief"], sess)
        fmt = scene_format_from_text(body.message or "", clip_sec=int(sess.get("clip_duration") or 5))
        if fmt:
            sess["scene_format"] = fmt
    if not sess.get("scene_format"):
        prior = (sess.get("brief") or {}).get("shots") if isinstance(sess.get("brief"), dict) else None
        if prior:
            sess["scene_format"] = "single" if len(prior) == 1 else "long"

    # Short confirm after a finished plan → finalize previous assistant text (no new LLM wait)
    confirm = re.fullmatch(
        r"(üret(e|ime)?(\s*al)?|tamam|ok|başla|kuyru[gk]a?\s*al|go|start)",
        (body.message or "").strip(),
        flags=re.I,
    )
    plan_mode = bool(body.plan_mode)
    if confirm and not sess.get("ready") and not plan_mode:
        prev = (sess.get("last_raw") or "") + "\n"
        for m in reversed(sess.get("messages") or []):
            if m.get("role") == "assistant" and m.get("content"):
                prev += m["content"] + "\n"
                break
        if _looks_like_finished_plan(prev) or extract_json_object(prev):
            mid = "Senaryo kilitlendi — outline + SCENE’ler shot shot yazılıyor…"
            sess["messages"].append({"role": "assistant", "content": mid})
            _sessions[sid] = sess
            _save_sessions()
            brief = await _brief_from_director_text(
                prev, model=model, sess=sess, expand=True
            )
            if brief and brief.get("shots"):
                n = len(brief["shots"])
                need = brief.get("expectedShotCount") or n
                reply = ready_shots_reply(n, need, ui_lang)
                sess["brief"] = _scrub_brief_removed(brief, sess)
                sess["ready"] = True
                sess["messages"].append({"role": "assistant", "content": reply})
                _sessions[sid] = sess
                _save_sessions()
                return {
                    "session_id": sid,
                    "reply": reply,
                    "ready": True,
                    "brief": sess["brief"],
                    "shot_count": n,
                    "model": model,
                    "messages": sess["messages"],
                    "cinema": None,
                }

    # Ask model; empty answers are retried inside llm.chat, then local fallback
    sys = _director_system_with_lang(ui_lang)
    sys += guidance_block(body.lora_names)
    sys = (sys or "") + _prompt_optimize_instruction(body.prompt_rewriter_enabled)
    if not plan_mode:
        sys += scene_format_addendum(sess.get("scene_format") or "")
    if plan_mode:
        sys = (sys or "") + "\n\n" + PLAN_MODE_ADDENDUM
        if ui_lang != "tr":
            sys += f"\nPlan-mode `reply` must be {ui_lang_name(ui_lang)} (not Turkish)."
    if sess.get("cinema_studio"):
        sys = (sys or "") + "\n\n" + CINEMA_STUDIO_ADDENDUM
        sys += _story_context.get()
        cine_board = format_cinema_board(film or cinema.load(), full=plan_mode)
        if cine_board:
            sys = (sys or "") + "\n\n---\n" + cine_board
    board = format_brief_board(sess.get("brief"), full=plan_mode)
    # Outside cinema studio: never inject cinema.json (prevents deleted-card resurrection).
    # Inside cinema studio: board injected above.
    removed = _session_removed_names(sess)
    if removed:
        sys = (sys or "") + (
            "\n\nREMOVED CHARACTERS/LOCATIONS (do not reintroduce or name these): "
            + ", ".join(sorted(removed))
            + "."
        )
    if board:
        sys = (sys or "") + "\n\n---\n" + board
    history = [{"role": "system", "content": sys}] + sess["messages"][-24:]
    content = ""
    progress = _director_progress.get()
    try:
        content = await llm.chat(
            model,
            history,
            temperature=0.7,
            think=True,
            retries=2,
            num_predict=6144 if plan_mode else 4096,
            on_progress=progress,
        )
    except Exception as e:
        # One soft recovery with a shorter nudge history
        try:
            if progress:
                try:
                    progress({"type": "status", "text": "Yeniden deniyor…"})
                except Exception:
                    pass
            nudge = history + [
                {
                    "role": "user",
                    "content": (
                        f"[system] Retry after error. Write a 2–4 sentence director reply in {ui_lang_name(ui_lang)}; do not leave it empty."
                        if ui_lang != "tr"
                        else (
                            "[sistem] Hata sonrası yeniden dene. "
                            "Türkçe 2–4 cümle yönetmen cevabı yaz; boş bırakma."
                        )
                    ),
                }
            ]
            content = await llm.chat(
                model,
                nudge,
                temperature=0.45,
                think=False,
                retries=2,
                num_predict=2048,
                on_progress=progress,
            )
        except Exception:
            raise HTTPException(502, f"Director LLM error ({llm.provider()}): {e}")

    content = (content or "").strip()
    if not content:
        content = fallback_director_reply(sess, body.message or "")
        print(
            f"[director] empty LLM reply → fallback (model={model})",
            flush=True,
        )

    parsed = extract_json_object(content)
    brief = None
    ready = False
    reply = content
    if parsed and parsed.get("reply"):
        reply = str(parsed["reply"]).strip() or content
    if not (reply or "").strip():
        reply = fallback_director_reply(sess, body.message or "")

    # Auto-finalize only when JSON/brief is present — not on casual chat
    # (false positives were hanging on expand and returning empty to the UI)
    should_finalize = False
    if parsed:
        brief_cand = (
            parsed["brief"]
            if isinstance(parsed.get("brief"), dict)
            else parsed
            if isinstance(parsed.get("shots"), list)
            else None
        )
        if isinstance(brief_cand, dict) and (
            brief_cand.get("shots")
            or brief_cand.get("expectedShotCount")
            or brief_cand.get("characters")
            or brief_cand.get("shotOutline")
            or parsed.get("ready") is True
            or str(parsed.get("phase") or "").lower() == "outline"
        ):
            should_finalize = True
        elif parsed.get("ready") is True:
            should_finalize = True
        elif str(parsed.get("phase") or "").lower() == "outline":
            should_finalize = True
    if not should_finalize and content and (
        (
            re.search(r'"shots"\s*:\s*\[', content)
            and re.search(r'"expectedShotCount"\s*:\s*\d+', content)
        )
        or re.search(r'"shotOutline"\s*:\s*\[', content)
    ):
        should_finalize = True
    format_blocked = should_finalize and not plan_mode and not sess.get("scene_format")
    if format_blocked:
        should_finalize = False

    has_patch = bool(
        parsed
        and (
            isinstance(parsed.get("patch"), dict)
            or (isinstance(parsed.get("patches"), list) and parsed.get("patches"))
        )
    )
    if has_patch and isinstance(sess.get("brief"), dict) and (sess["brief"].get("shots") or []):
        sess["brief"] = merge_session_directives(sess["brief"], sess)
        sess["brief"] = _scrub_brief_removed(apply_shot_patches(sess["brief"], parsed), sess)
        sess["ready"] = True
        ready = True
        brief = sess["brief"]
        n = len(brief.get("shots") or [])
        note = f"Plan güncellendi ({n} shot). Plan sekmesinden oku / düzelt."
        if parsed.get("reply"):
            reply = str(parsed["reply"]).strip() or reply
        if note not in (reply or ""):
            reply = ((reply or "").rstrip() + "\n\n" + note).strip()
    elif should_finalize:
        if _looks_like_finished_plan(content) and (
            not parsed
            or not (
                isinstance(parsed.get("brief"), dict)
                and (parsed["brief"].get("shots") or [])
            )
            and not (isinstance(parsed.get("shots"), list) and parsed.get("shots"))
        ):
            mid = (
                "İskelet alındı — önce shot başlıkları, sonra her SCENE tek tek yazılıyor…"
            )
            sess["messages"].append({"role": "assistant", "content": mid})
            _sessions[sid] = sess
            _save_sessions()
        brief = await _brief_from_director_text(
            content, model=model, sess=sess, expand=True
        )
        if brief and brief.get("shots"):
            n = len(brief["shots"])
            need = brief.get("expectedShotCount") or n
            total = brief.get("totalDurationSec")
            canned = (
                f"{n} shot hazır"
                + (f" / hedef {need}" if need and need != n else "")
                + (f" · {total}sn" if total else "")
            )
            if plan_mode:
                model_reply = str(parsed.get("reply") or "").strip() if parsed else ""
                reply = model_reply or (
                    canned + ".\n\nPlan hazır — shot’ları Plan sekmesinde düzenle; beğeninçe Üretime al."
                )
                if "Plan sekme" not in reply:
                    reply = reply.rstrip() + "\n\nPlan sekmesinden detaylı düzenle."
            else:
                reply = (
                    canned
                    + ".\n\n**Üretime al** — tüm shot’lar continue zinciriyle kuyruğa alınır."
                )
                if brief.get("silentAudio"):
                    reply += "\nSessiz müzik klibi: finalde şarkı mux."
                if brief.get("shotsIncomplete"):
                    reply += f"\nUyarı: {n}/{need} shot."
            ready = True
            sess["brief"] = _scrub_brief_removed(brief, sess)
            sess["ready"] = True
            if brief.get("purpose") == "music_video":
                sess["purpose"] = "music_video"
                sess["silent_audio"] = True
        elif parsed and parsed.get("reply"):
            reply = str(parsed["reply"])
    if format_blocked:
        reply = scene_format_question(ui_lang)

    sess["messages"].append({"role": "assistant", "content": reply})
    sess["last_raw"] = "" if format_blocked else content
    if isinstance(sess.get("brief"), dict):
        sess["brief"] = _scrub_brief_removed(sess["brief"], sess)
    _sessions[sid] = sess
    _save_sessions()
    out_brief = brief or sess.get("brief")
    if isinstance(out_brief, dict):
        out_brief = _scrub_brief_removed(out_brief, sess)
    out_shots = (out_brief or {}).get("shots") or []
    # Keep ready sticky after a finished brief so UI can show shot panel + Üretime al
    # while the user keeps chatting / revising.
    out_ready = bool(ready or (sess.get("ready") and out_shots))
    cinema_out = None
    # Do NOT auto-ingest director brief into cinema.json on every chat reply —
    # that resurrected deleted character cards via name-merge.
    return {
        "session_id": sid,
        "reply": reply,
        "ready": out_ready,
        "brief": out_brief,
        "shot_count": len(out_shots),
        "model": model,
        "messages": sess["messages"],
        "cinema": cinema_out,
    }


class DirectorRecoverBody(BaseModel):
    session_id: str
    text: Optional[str] = None
    expand: bool = True


@app.post("/api/director/recover")
async def director_recover(body: DirectorRecoverBody):
    """Parse brief from pasted/raw text or last model message — force ready for queue."""
    sess = _sessions.get(body.session_id)
    if not sess:
        raise HTTPException(400, "No session")
    lang_token = _director_ui_lang.set(normalize_ui_lang(sess.get("ui_lang")))
    try:
        return await _director_recover_with_lang(body, sess)
    finally:
        _director_ui_lang.reset(lang_token)


async def _director_recover_with_lang(body: DirectorRecoverBody, sess: dict):
    raw = (body.text or "").strip() or (sess.get("last_raw") or "")
    if not raw:
        # fall back: stitch recent assistant messages (truncated JSON often spans one long reply)
        parts = []
        for m in reversed(sess.get("messages") or []):
            if m.get("role") == "assistant" and m.get("content"):
                parts.append(m["content"])
                if len(parts) >= 3:
                    break
        raw = "\n\n".join(reversed(parts))
    if not raw:
        raise HTTPException(400, "No text to parse")
    parsed = extract_json_object(raw)
    brief_src = None
    if parsed:
        brief_src = (
            parsed["brief"] if isinstance(parsed.get("brief"), dict) else parsed
        )
    # Truncated "shots": [ … — rebuild skeleton then expand full SCENE prompts
    if not isinstance(brief_src, dict) or not (
        brief_src.get("shots") or brief_src.get("expectedShotCount") or brief_src.get("characters")
    ):
        brief_src = skeleton_brief_from_text(raw)
    if not isinstance(brief_src, dict):
        raise HTTPException(
            400,
            "No JSON brief found — paste the Director reply or the JSON and try again",
        )
    if sess.get("clip_duration") in ALLOWED_DURATIONS:
        brief_src["clipDurationSec"] = int(sess["clip_duration"])
    if sess.get("purpose"):
        brief_src["purpose"] = sess["purpose"]
    if sess.get("silent_audio") or (brief_src.get("purpose") or "") == "music_video":
        brief_src["silentAudio"] = True
    brief = _apply_session_timing(validate_brief(brief_src), sess)
    model = sess.get("model") or _director_model or "qwen3:8b"
    need = brief.get("expectedShotCount") or 0
    have = len(brief.get("shots") or [])
    if body.expand and need and have < need:
        # Generate missing SCENE h3Prompts via Ollama (may take a few minutes)
        brief = await _expand_brief_shots(brief, model)
    else:
        brief = ensure_shot_count_sync(brief)
    if not brief.get("shots"):
        # Still empty — derive N from duration/clip; never hardcode a magic shot count
        if not brief.get("expectedShotCount"):
            clip = int(brief.get("clipDurationSec") or 5)
            if clip not in ALLOWED_DURATIONS:
                clip = 5
            total = int(brief.get("totalDurationSec") or 0)
            if total <= 0:
                raise HTTPException(
                    400,
                    "No shot count / length — tell the Director the total seconds or ‘N shots’ and try again",
                )
            brief["clipDurationSec"] = clip
            brief["totalDurationSec"] = total
            brief["expectedShotCount"] = expected_shot_count(total, clip)
        if body.expand:
            brief = await _expand_brief_shots(brief, model)
        else:
            brief = ensure_shot_count_sync(brief)
    if not brief.get("shots"):
        raise HTTPException(
            400,
            "The shot list is empty — Ollama could not produce shots. Tell the Director: "
            "a ready brief with total length + clip seconds (e.g. 30 s / 5 s → 6 shots).",
        )
    sess["brief"] = brief
    sess["ready"] = True
    sess["last_raw"] = raw
    if brief.get("purpose") == "music_video":
        sess["silent_audio"] = True
        sess["purpose"] = "music_video"
    n = len(brief["shots"])
    need = brief.get("expectedShotCount") or n
    reply = (
        f"Brief kurtarıldı: {n} shot"
        + (f" / hedef {need}" if need else "")
        + ". **Üretime al** butonuna bas."
    )
    if brief.get("shotsIncomplete"):
        reply += f"\n\nUyarı: hâlâ {n}/{need} — yine de üretime alabilirsin."
    sess["messages"].append({"role": "assistant", "content": reply})
    _sessions[body.session_id] = sess
    _save_sessions()
    return {
        "session_id": body.session_id,
        "ready": True,
        "reply": reply,
        "brief": brief,
        "shot_count": n,
    }


@app.post("/api/director/rewrite-shots")
async def director_rewrite_shots(body: DirectorRewriteShotsBody):
    """Rewrite each brief h3Prompt with LLM prompt optimize."""
    sess = _sessions.get(body.session_id)
    if not sess or not sess.get("brief"):
        raise HTTPException(400, "No brief — finish the conversation with the Director first")
    brief = _scrub_brief_removed(validate_brief(sess["brief"]), sess) or sess["brief"]
    shots = list(brief.get("shots") or [])
    if not shots:
        raise HTTPException(400, "The shot list is empty")
    changed = 0
    for i, shot in enumerate(shots):
        if not isinstance(shot, dict):
            continue
        if shot.get("rewritten_at") and not body.force:
            continue
        raw = str(shot.get("h3Prompt") or shot.get("text") or "").strip()
        if len(raw) < 20:
            continue
        out = await _rewrite_scene_text(
            raw,
            enabled=True,
            context=f"director shot {i + 1}/{len(shots)}",
        )
        cleaned = (out or "").strip()
        if cleaned and cleaned != raw:
            shot["h3Prompt"] = cleaned
            shot["rewritten_at"] = time.time()
            changed += 1
        elif cleaned:
            shot["rewritten_at"] = time.time()
    brief["shots"] = shots
    sess["brief"] = _scrub_brief_removed(brief, sess) or brief
    _save_sessions()
    return {
        "ok": True,
        "brief": sess["brief"],
        "rewritten": changed,
        "shot_count": len(shots),
    }


@app.post("/api/director/commit")
async def director_commit(body: DirectorCommitBody):
    sess = _sessions.get(body.session_id)
    if not sess or not sess.get("brief"):
        raise HTTPException(400, "No brief — finish the conversation with the Director first or use ‘Brief from last reply’")
    model = sess.get("model") or _director_model or "qwen3:8b"
    if body.clip_duration in ALLOWED_DURATIONS:
        sess["clip_duration"] = int(body.clip_duration)
    brief = _apply_session_timing(validate_brief(sess["brief"]), sess)
    # Always fill to N shots (LLM expand + placeholder pad) before queue
    lang_token = _director_ui_lang.set(normalize_ui_lang(sess.get("ui_lang")))
    try:
        if brief.get("expectedShotCount") and len(brief.get("shots") or []) < brief["expectedShotCount"]:
            brief = await _expand_brief_shots(brief, model)
        else:
            brief = ensure_shot_count_sync(brief)
    finally:
        _director_ui_lang.reset(lang_token)
    brief = _scrub_brief_removed(brief, sess) or brief
    sess["brief"] = brief
    _save_sessions()
    shots = brief.get("shots") or []
    if not shots:
        raise HTTPException(400, "The shot list is empty")

    # Infer continue-chain intent from the Director conversation (no UI checkbox).
    chain_intent = infer_continue_chain_intent(sess.get("messages") or [])
    # Explicit API override only when caller sets link_continue; UI no longer sends it.
    link = body.link_continue if body.link_continue is not None else bool(
        chain_intent.get("link_continue", True)
    )
    append_chain = bool(chain_intent.get("append_to_chain", False))
    brief["force_continue"] = bool(link)
    brief["continueChainIntent"] = {
        "link_continue": bool(link),
        "append_to_chain": bool(append_chain),
        "reason": chain_intent.get("reason"),
        "confidence": chain_intent.get("confidence"),
    }
    # Cinema New shots are rebuilt from cast cards, so a cut re-anchors identity.
    # Scene New shots carry no cast references; there a cut would lose it instead.
    brief["max_continue_run"] = 3 if sess.get("cinema_studio") else 0
    if body.purpose:
        brief["purpose"] = body.purpose
        sess["purpose"] = body.purpose
    if body.silent_audio is not None:
        brief["silentAudio"] = bool(body.silent_audio)
        sess["silent_audio"] = bool(body.silent_audio)
    elif sess.get("silent_audio") or (brief.get("purpose") or "").lower() in (
        "music_video",
        "music-video",
    ):
        brief["silentAudio"] = True
    brief = ensure_shot_count_sync(validate_brief(brief))
    # ensure_shot_count_sync will respect brief["force_continue"]; use resulting shots directly
    shots = brief.get("shots") or shots

    # Do NOT auto-rewrite every shot here — that blocks Üretime al for minutes
    # (one LLM call per shot). Use Plan → "Rewriter ile düzenle" explicitly.

    prompts = [s["h3Prompt"] for s in shots if isinstance(s, dict) and s.get("h3Prompt")]

    dur = int(brief.get("clipDurationSec") or shots[0].get("durationSec") or 5)
    if dur not in ALLOWED_DURATIONS:
        dur = 5
    aspect = (body.aspect or "").strip() or brief.get("aspect") or "16:9"
    quality = normalize_quality(body.quality or "736")
    silent = bool(brief.get("silentAudio")) or bool(sess.get("music_id"))
    steps = int(body.steps) if body.steps and int(body.steps) > 0 else 20
    sampler = (body.sampler or "res_multistep").strip() or "res_multistep"
    scheduler = (body.scheduler or "simple").strip() or "simple"
    steps, sampler, scheduler = _with_lora_preset(body, steps, sampler, scheduler)
    lora_bits = _lora_fields(body)

    applied = {
        "prompt": prompts[0] if prompts else "",
        "batch_prompts": "\n\n---\n\n".join(prompts),
        "prompts": prompts,
        "duration": dur,
        "aspect": aspect,
        "quality": quality,
        "steps": steps,
        "sampler": sampler,
        "scheduler": scheduler,
        "purpose": brief.get("purpose"),
        "visualStyle": brief.get("visualStyle"),
        "logline": brief.get("logline"),
        "shot_count": len(shots),
        "expected_shot_count": brief.get("expectedShotCount") or len(shots),
        "total_duration_sec": brief.get("totalDurationSec"),
        "link_continue": bool(link),
        "append_to_chain": bool(append_chain),
        "continue_chain_intent": brief.get("continueChainIntent"),
        "silent_audio": silent,
    }

    music_id = sess.get("music_id")
    if music_id:
        applied["music_id"] = music_id

    # Normal Yönetmen (ana Sahne) → scene lane; Sinema stüdyosu → director lane
    commit_lane = "director" if sess.get("cinema_studio") else "scene"
    applied["lane"] = commit_lane

    queued = None
    missing_stills: list[str] = []
    if body.queue:
        if sess.get("cinema_studio"):
            cinema.ingest_from_director_brief(brief)
            lib = cinema.load()
            missing_stills = cinema.characters_missing_stills(lib)
            cp = CinemaProduceBody(
                shots=_brief_to_cinema_shots(shots),
                setup=lib.get("setup"),
                audio=lib.get("audio"),
                duration=dur,
                aspect=aspect,
                quality=quality,
                steps=steps,
                seed=-1,
                silent_audio=silent,
                purpose=brief.get("purpose"),
                sampler=sampler,
                scheduler=scheduler,
                lora_id=lora_bits.get("lora_id") or None,
                lora_name=lora_bits.get("lora_name") or None,
                lora_strength=lora_bits.get("lora_strength"),
                lora_strengths=lora_bits.get("lora_strengths") or {},
                sage_attention=_sage_mode(body),
                link_continue=bool(link),
                seamless=False,
                post_pass=_normalize_post_pass(body.post_pass),
            )
            queued = await cinema_produce(cp)
        else:
            bb = BatchBody(
                prompts=prompts,
                modes=_brief_shot_modes(shots),
                duration=applied["duration"],
                aspect=aspect,
                quality=quality,
                steps=steps,
                sampler=sampler,
                scheduler=scheduler,
                link_continue=bool(link),
                append_to_chain=bool(append_chain),
                face_lock=True,
                music_id=music_id,
                silent_audio=silent,
                purpose=brief.get("purpose"),
                lora_id=lora_bits.get("lora_id") or None,
                lora_name=lora_bits.get("lora_name") or None,
                lora_strength=lora_bits.get("lora_strength"),
                lora_strengths=lora_bits.get("lora_strengths") or {},
                sage_attention=_sage_mode(body),
                lane=commit_lane,
                post_pass=_normalize_post_pass(body.post_pass),
                native_continue=True,
            )
            queued = await batch(bb)

    return {
        "applied": applied,
        "brief": brief,
        "queued": queued,
        "missing_stills": missing_stills,
        "cinema_studio": bool(sess.get("cinema_studio")),
    }


# ─── Music (additive: upload → analyze → mux; does not alter generate core) ─


class MusicAnalyzeBody(BaseModel):
    music_id: str
    session_id: Optional[str] = None
    lyrics: Optional[str] = None
    lyric_timeline: Optional[list[dict[str, Any]]] = None
    concept: Optional[str] = None
    clip_duration: int = 5
    visual_style: str = "realistic"
    model: Optional[str] = None
    ui_lang: Optional[str] = None
    expand: bool = True


class MusicMuxBody(BaseModel):
    music_id: str
    job_ids: Optional[list[str]] = None


@app.get("/api/music/status")
async def music_status(music_id: Optional[str] = None):
    MUSIC.mkdir(parents=True, exist_ok=True)
    if not music_id:
        return {"ok": True, "music": None}
    try:
        meta = load_meta(MUSIC, music_id)
    except FileNotFoundError:
        raise HTTPException(404, "no song")
    final = MUSIC / f"{music_id}_final.mp4"
    clip_sec = int(meta.get("clipDurationSec") or 5)
    linked = [j for j in _jobs if j.get("music_id") == music_id]
    done_n = sum(1 for j in linked if j.get("status") == "done")
    pending_n = sum(1 for j in linked if j.get("status") in ("queued", "running"))
    return {
        "ok": True,
        "music": {
            "id": meta["id"],
            "filename": meta.get("filename"),
            "durationSec": meta.get("durationSec"),
            "lyrics": meta.get("lyrics") or "",
            "lyricTimeline": meta.get("lyricTimeline") or [],
            "concept": meta.get("concept") or "",
            "sections": suggested_sections(float(meta.get("durationSec") or 0), clip_sec),
            "final_ready": final.exists(),
            "final_url": f"/api/music/{music_id}/final" if final.exists() else None,
            "linked_jobs": len(linked),
            "linked_done": done_n,
            "linked_pending": pending_n,
        },
    }


@app.post("/api/music/upload")
async def music_upload(file: UploadFile = File(...)):
    MUSIC.mkdir(parents=True, exist_ok=True)
    raw = await file.read(SONG_LIMIT_BYTES + 1)
    if not raw or len(raw) < 64:
        raise HTTPException(400, "empty file")
    if len(raw) > SONG_LIMIT_BYTES:
        raise HTTPException(400, "the song cannot exceed 200 MB")
    try:
        meta = save_upload(MUSIC, filename=file.filename or "track.mp3", data=raw)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"upload/probe error: {e}")
    dur = float(meta["durationSec"])
    slog.info("music uploaded", id=meta["id"], dur=dur, name=meta.get("filename"))
    return {
        "music": {
            "id": meta["id"],
            "filename": meta.get("filename"),
            "durationSec": meta.get("durationSec"),
            "sections": suggested_sections(dur, 5),
            "suggestedShots5": max(1, math.ceil(dur / 5)),
            "suggestedShots10": max(1, math.ceil(dur / 10)),
        }
    }


@app.delete("/api/music/{music_id}")
async def music_delete(music_id: str):
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", music_id):
        raise HTTPException(400, "invalid song id")
    MUSIC.mkdir(parents=True, exist_ok=True)
    meta_path = MUSIC / f"{music_id}.json"
    if not meta_path.exists():
        raise HTTPException(404, "no song")
    removed = False
    paths = set(MUSIC.glob(f"{music_id}.*"))
    paths.add(MUSIC / f"{music_id}_final.mp4")
    for path in paths:
        if path.is_file():
            removed = _unlink_retry(path) or removed
    if not removed:
        raise HTTPException(404, "song file is missing")
    slog.info("music deleted", id=music_id)
    return {"ok": True, "id": music_id}


@app.post("/api/music/analyze")
async def music_analyze(body: MusicAnalyzeBody):
    """Build SCENE brief from song duration (+ optional lyrics) via Director LLM → session brief."""
    if not await llm.healthy():
        raise HTTPException(
            503,
            "The Director LLM is not ready — set a Gemini key or install Ollama in Settings.",
        )
    try:
        meta = load_meta(MUSIC, body.music_id)
    except FileNotFoundError:
        raise HTTPException(404, "no song — upload it first")

    clip = body.clip_duration if body.clip_duration in ALLOWED_DURATIONS else 5
    lyrics = (body.lyrics or "").strip()
    concept = (body.concept or "").strip()
    lyric_timeline: list[dict[str, Any]] = []
    for row in (body.lyric_timeline or [])[:120]:
        if not isinstance(row, dict):
            continue
        text = str(row.get("text") or "").strip()[:800]
        if not text:
            continue
        try:
            start = max(0.0, float(row.get("start") or 0))
            end = max(start, float(row.get("end") or start))
        except (TypeError, ValueError):
            continue
        lyric_timeline.append(
            {"start": round(start, 2), "end": round(end, 2), "text": text}
        )
    update_meta(
        MUSIC,
        body.music_id,
        lyrics=lyrics,
        concept=concept,
        lyricTimeline=lyric_timeline,
        clipDurationSec=clip,
    )
    meta = load_meta(MUSIC, body.music_id)
    audio_path = Path(meta.get("path") or "")
    timeline: list = []
    if audio_path.exists():
        try:
            timeline = probe_energy_timeline(
                audio_path,
                duration_sec=float(meta.get("durationSec") or 0),
                clip_sec=clip,
            )
        except Exception as e:
            slog.warn("music energy probe failed", err=str(e))
            timeline = []
    if timeline:
        update_meta(MUSIC, body.music_id, energyTimeline=timeline)
        meta = load_meta(MUSIC, body.music_id)

    sid = body.session_id
    if not sid or sid not in _sessions:
        created = await director_new_session(body.model, lang=body.ui_lang)
        sid = created["id"]
    sess = _sessions[sid]
    ui_lang = normalize_ui_lang(body.ui_lang or sess.get("ui_lang"))
    sess["ui_lang"] = ui_lang
    lang_token = _director_ui_lang.set(ui_lang)
    try:
        model = await llm.resolve_model(body.model or sess.get("model") or _director_model)
    except Exception as e:
        _director_ui_lang.reset(lang_token)
        raise HTTPException(400, str(e))
    sess["model"] = model
    sess["music_id"] = body.music_id

    seed = build_song_director_seed(
        meta=meta,
        clip_sec=clip,
        lyrics=lyrics,
        concept=concept,
        visual_style=body.visual_style or "realistic",
        timeline=timeline,
        lyric_timeline=lyric_timeline,
    )
    sess["messages"].append({"role": "user", "content": seed})
    history = [{"role": "system", "content": _director_system_with_lang(ui_lang)}] + sess["messages"][-24:]
    try:
        content = await llm.chat(
            model,
            history,
            temperature=0.5,
            think=False,
            retries=3,
            num_predict=4096,
        )
    except Exception as e:
        _director_ui_lang.reset(lang_token)
        raise HTTPException(502, f"Director LLM error ({llm.provider()}): {e}")

    content = (content or "").strip()
    if not content:
        content = fallback_director_reply(
            sess,
            "müzik analizi — süreye göre SCENE brief üret",
        )
        print(f"[director/music] empty LLM → fallback (model={model})", flush=True)

    parsed = extract_json_object(content)
    brief = None
    reply = content
    brief_src = None
    if parsed:
        brief_src = (
            parsed["brief"]
            if isinstance(parsed.get("brief"), dict)
            else parsed
            if isinstance(parsed.get("shots"), list)
            else None
        )
        if parsed.get("reply"):
            reply = str(parsed["reply"]).strip() or content
    if not (reply or "").strip():
        reply = fallback_director_reply(sess, "müzik analizi")
    if brief_src:
        brief = validate_brief(brief_src)
        # Force song timing onto brief
        dur_i = int(round(float(meta["durationSec"])))
        brief["purpose"] = "music_video"
        brief["silentAudio"] = True
        brief["visualStyle"] = body.visual_style or brief.get("visualStyle") or "realistic"
        brief["clipDurationSec"] = clip
        brief["totalDurationSec"] = dur_i
        brief["expectedShotCount"] = expected_shot_count(dur_i, clip)
        brief = validate_brief(brief)
        sess["purpose"] = "music_video"
        sess["silent_audio"] = True
        sess["visual_style"] = brief.get("visualStyle")
        if body.expand and brief.get("shotsIncomplete") and brief.get("expectedShotCount"):
            reply = (
                f"{reply}\n\nEksik shot’lar tamamlanıyor "
                f"({len(brief.get('shots') or [])}/{brief['expectedShotCount']})…"
            )
            sess["messages"].append({"role": "assistant", "content": reply})
            _sessions[sid] = sess
            _save_sessions()
            brief = await _expand_brief_shots(brief, model)
        else:
            brief = ensure_shot_count_sync(brief)

        if timeline:
            brief = stamp_shots_with_timeline(brief, timeline)
        brief["force_continue"] = True
        brief["silentAudio"] = True

    if not brief or not brief.get("shots"):
        sess["messages"].append({"role": "assistant", "content": reply})
        sess["last_raw"] = content
        _sessions[sid] = sess
        _save_sessions()
        _director_ui_lang.reset(lang_token)
        raise HTTPException(
            422,
            "Song analysis could not produce a brief — continue in the Director chat or use ‘Brief from last reply’.",
        )

    n = len(brief["shots"])
    need = brief.get("expectedShotCount") or n
    reply = (
        f"Şarkı analizi hazır: {meta.get('filename')} · {meta.get('durationSec')}sn → "
        f"{n} shot (hedef {need}). Görüntü şarkı enerjisine göre yazıldı; lip-sync yok. "
        "**Üretime al** → bitince **Şarkılı final**."
    )
    if brief.get("shotsIncomplete"):
        reply += f"\n\nUyarı: {n}/{need} shot — yine de kuyruğa alabilirsin."
    sess["brief"] = brief
    sess["ready"] = True
    sess["messages"].append({"role": "assistant", "content": reply})
    sess["last_raw"] = content
    _sessions[sid] = sess
    _save_sessions()
    update_meta(MUSIC, body.music_id, lastSessionId=sid, lastShotCount=n)
    slog.info("music analyze ok", music_id=body.music_id, shots=n, need=need)
    _director_ui_lang.reset(lang_token)
    return {
        "session_id": sid,
        "ready": True,
        "reply": reply,
        "brief": brief,
        "shot_count": n,
        "music_id": body.music_id,
        "model": model,
    }


@app.post("/api/music/mux")
async def music_mux(body: MusicMuxBody):
    """Concat done clips for this song and replace audio with the uploaded track."""
    try:
        meta = load_meta(MUSIC, body.music_id)
    except FileNotFoundError:
        raise HTTPException(404, "no song")
    audio = Path(meta["path"])
    if not audio.exists():
        raise HTTPException(404, "song file is missing")

    jobs: list[dict] = []
    if body.job_ids:
        for jid in body.job_ids:
            j = next((x for x in _jobs if x["id"] == jid), None)
            if not j:
                raise HTTPException(400, f"no job: {jid}")
            # Explicit ids must still belong to this song (never mix old batches)
            if j.get("music_id") and j.get("music_id") != body.music_id:
                raise HTTPException(
                    400,
                    f"job {jid[:8]} belongs to another song — old clips are not joined",
                )
            if not j.get("music_id"):
                raise HTTPException(
                    400,
                    f"job {jid[:8]} is not linked to this song — first use Song brief → queue",
                )
            jobs.append(j)
    else:
        # ONLY clips produced for this music_id — never fall back to older gallery jobs
        tagged = [
            j
            for j in _jobs
            if j.get("music_id") == body.music_id and j.get("status") == "done"
        ]
        tagged.sort(key=lambda j: (j.get("batch_index") or 0, j.get("created_at") or 0))
        jobs = tagged
    if not jobs:
        linked_any = [j for j in _jobs if j.get("music_id") == body.music_id]
        pending = [j for j in linked_any if j.get("status") in ("queued", "running")]
        if pending:
            raise HTTPException(
                400,
                f"For this song, {len(pending)} clips are still rendering — press Song final when they finish. "
                "Old gallery clips are not joined.",
            )
        if linked_any:
            raise HTTPException(
                400,
                "No finished clips are linked to this song (they may have failed or been cancelled). "
                "Render again with New script → Queue for production.",
            )
        raise HTTPException(
            400,
            "No new scenes have been rendered for this song yet. "
            "Order: when the script is done, Queue for production → when it finishes, Song final. "
            "Song final does not join old clips.",
        )
    not_done = [j["id"] for j in jobs if j.get("status") != "done"]
    if not_done:
        raise HTTPException(400, f"not finished yet: {', '.join(not_done[:5])}")

    paths: list[Path] = []
    for j in jobs:
        try:
            paths.append(await _ensure_job_video(j))
        except Exception as e:
            raise HTTPException(400, f"clip could not be fetched ({j['id'][:8]}): {e}")

    out = MUSIC / f"{body.music_id}_final.mp4"
    try:
        concat_and_mux(video_paths=paths, audio_path=audio, out_path=out)
    except Exception as e:
        slog.error("music mux failed", err=e, music_id=body.music_id)
        raise HTTPException(500, f"mux error: {e}")

    update_meta(MUSIC, body.music_id, finalPath=str(out), finalAt=time.time())
    slog.info("music mux ok", music_id=body.music_id, clips=len(paths), out=str(out))
    return {
        "ok": True,
        "music_id": body.music_id,
        "clip_count": len(paths),
        "final_url": f"/api/music/{body.music_id}/final",
        "duration_hint_sec": meta.get("durationSec"),
    }


@app.get("/api/music/{music_id}/final")
async def music_final(music_id: str):
    path = MUSIC / f"{music_id}_final.mp4"
    if not path.exists():
        raise HTTPException(404, "no final — mux first")
    return FileResponse(path, media_type="video/mp4", filename=f"h3_music_{music_id[:8]}.mp4")


async def _ensure_job_video(job: dict) -> Path:
    """Return local mp4 path for a job; gallery archive or re-download from Comfy."""
    local = job.get("local_path")
    if local and Path(local).exists():
        return Path(local)
    jid = str(job.get("id") or "")
    dest = CLIPS / f"{jid}.mp4"
    if dest.exists():
        job["local_path"] = str(dest)
        _save_jobs_if_known(job)
        return dest
    gal = GALLERY / f"{jid}.mp4"
    if gal.exists():
        job["local_path"] = str(gal)
        return gal
    entry = next((g for g in _gallery if g.get("id") == jid), None)
    if entry and entry.get("local_path") and Path(entry["local_path"]).exists():
        job["local_path"] = str(entry["local_path"])
        return Path(entry["local_path"])
    out = job.get("output") or {}
    filename = out.get("filename")
    if not filename:
        raise RuntimeError("previous clip video is missing — cannot continue")
    await comfy.download_view(
        filename,
        out.get("subfolder") or "",
        out.get("type") or "output",
        dest,
    )
    job["local_path"] = str(dest)
    _save_jobs_if_known(job)
    return dest


async def _prepare_last_frame(job: dict, *, upload: bool = True) -> Path:
    """Extract last frame when a clip finishes (or on demand). Saves on job."""
    video_path = await _ensure_job_video(job)
    frame_path = FRAMES / f"{job['id']}_last.png"
    if not frame_path.exists() or frame_path.stat().st_size < 100:
        extract_last_frame(video_path, frame_path)
    job["last_frame_path"] = str(frame_path)
    job["last_frame_url"] = f"/api/clips/{job['id']}/last-frame"
    if upload:
        last_err = None
        for attempt in range(4):
            try:
                name = await comfy.upload_image(
                    frame_path, f"h3_studio_{job['id']}_last.png"
                )
                job["last_frame_name"] = name
                job.pop("last_frame_upload_error", None)
                last_err = None
                break
            except Exception as e:
                last_err = e
                await asyncio.sleep(1.2 * (attempt + 1))
        if last_err:
            job["last_frame_upload_error"] = str(last_err)[-240:]
    _save_jobs_if_known(job)
    return frame_path


async def _motion_long_guide_frame(job: dict, parent: dict) -> str:
    """The parent's frame at this part's boundary; its file's last frame lies past the window."""
    video = await _ensure_job_video(parent)
    raw = FRAMES / f"{job['id']}_boundary.png"
    await asyncio.to_thread(motion_long.extract_frame, video, int(job["motion_long_guide_frame"]), raw)
    tw, th = snap_h3_size(int(job.get("width") or parent.get("width") or 1280),
                          int(job.get("height") or parent.get("height") or 736))
    job["width"], job["height"] = tw, th
    sized = FRAMES / f"{job['id']}_first_{tw}x{th}.png"
    resize_image(raw, sized, tw, th)
    name = await comfy.upload_image(sized, f"h3_studio_{job['id']}_first.png")
    job["first_frame_path"] = str(sized)
    return name


async def _motion_long_identity_anchor(job: dict) -> Optional[str]:
    """Head crop from part 1 of a long face swap, shared by every later part.

    Each part starts on the previous part's boundary frame, so small face drift
    compounds; a fixed reference from part 1 keeps all parts on the same face.
    """
    long_id = job.get("motion_long_id")
    if (job.get("v2v_role") != "face_swap" or not long_id
            or int(job.get("motion_long_index") or 0) < 2):
        return None
    if len(job.get("swap_bindings") or []) >= 2:
        # A single crop_main_face from part 1 would lock every later part onto one face.
        return None
    if job.get("identity_anchor"):
        return job["identity_anchor"]
    first = next((j for j in _motion_long_parts(long_id) if int(j.get("motion_long_index") or 0) == 1), None)
    if not first or first.get("status") != "done":
        return None
    out = REFS / f"{long_id}_anchor_face.png"
    try:
        if not out.is_file():
            video = await _ensure_job_video(first)
            window = first.get("motion_long_window") or {}
            skip, frames = int(window.get("skip") or 0), int(window.get("frames") or 0)
            if frames <= 0:
                return None
            for fraction in (0.5, 0.25, 0.75):
                raw = FRAMES / f"{long_id}_anchor_{int(fraction * 100)}.png"
                await asyncio.to_thread(motion_long.extract_frame, video, skip + int(frames * fraction), raw)
                if await asyncio.to_thread(face_crop.crop_main_face, raw, out, DATA / "models"):
                    break
            if not out.is_file():
                return None
        job["identity_anchor"] = await comfy.upload_image(out, out.name)
        return job["identity_anchor"]
    except Exception as e:
        slog.warn_job(job, "identity anchor skipped", err=e)
        return None


async def _resolve_first_frame(job: dict) -> Optional[str]:
    if job.get("first_frame_name"):
        return job["first_frame_name"]
    parent_id = job.get("continue_from")
    if not parent_id:
        return None
    parent = _clip_record(parent_id)
    if not parent or parent.get("status") != "done":
        raise RuntimeError("cannot continue before the previous clip finishes")
    if job.get("motion_long_guide_frame") is not None:
        return await _motion_long_guide_frame(job, parent)

    # Ensure parent last frame file exists (extract if needed)
    try:
        await _prepare_last_frame(parent, upload=False)
    except Exception as e:
        raise RuntimeError(f"could not get the last frame of the previous clip: {e}")

    src = Path(parent.get("last_frame_path") or FRAMES / f"{parent['id']}_last.png")
    if not src.exists():
        raise RuntimeError("previous clip video is missing — cannot continue")

    # CRITICAL: H3 first_frame must match target width/height exactly or Comfy
    # throws latent shape errors (e.g. invalid for input of size 86400).
    tw, th = snap_h3_size(
        int(job.get("width") or parent.get("width") or 1280),
        int(job.get("height") or parent.get("height") or 736),
    )
    job["width"], job["height"] = tw, th
    sized = FRAMES / f"{job['id']}_first_{tw}x{th}.png"
    try:
        resize_image(src, sized, tw, th)
    except Exception as e:
        raise RuntimeError(f"first_frame {tw}x{th} could not be scaled: {e}")

    last_err = None
    for attempt in range(4):
        try:
            name = await comfy.upload_image(sized, f"h3_studio_{job['id']}_first.png")
            job["first_frame_path"] = str(sized)
            return name
        except Exception as e:
            last_err = e
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"last frame could not be uploaded to Comfy: {last_err}")


def _queue_has_prompt(pid: str, items: list) -> bool:
    for item in items or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        # Comfy: [number, prompt_id, prompt, extra, outputs]
        if item[1] == pid:
            return True
        # Rare older shape: prompt_id nested
        if isinstance(item[1], dict) and item[1].get("prompt_id") == pid:
            return True
    return False


def _track_continuum_chunk(job: dict, step: int, step_max: int) -> None:
    """Count Continuum sections from sampler restarts; saved prefix sections are not resampled."""
    total = len(job.get("continuum_prompts") or []) if job.get("continuum_run") else 0
    if total < 2 or step_max < int(job.get("steps") or 1):
        return
    # Some samplers report more ticks than steps (8 steps → 16); lock onto the first sampler run.
    locked = job.setdefault("_continuum_step_max", step_max)
    if step_max != locked:
        return
    last = job.get("_continuum_last_step")
    if last is None or step < last:
        current = job.get("continuum_chunk") or int(job.get("continuum_prefix_chunks") or 0)
        job["continuum_chunk"] = min(total, int(current) + 1)
    job["_continuum_last_step"] = step
    job["continuum_chunk_total"] = total


async def _run_upscale_job(job: dict):
    """Pixel upscale/restore an existing gallery clip through Comfy (no H3 sampling)."""
    job["status"] = "running"
    job["error"] = None
    if not job.get("started_at"):
        job["started_at"] = time.time()
    job["progress"] = 2
    job["progress_label"] = "preparing upscale"
    _save_jobs()
    await _free_llm_for_production()
    source = _clip_record(job.get("upscale_source_id") or "")
    if not source:
        raise RuntimeError("Upscale source clip not found")
    src_path = await _ensure_job_video(source)
    uploaded = await comfy.upload_video(src_path, f"upscale_{job['id'][:8]}{src_path.suffix.lower()}")
    quality = job.get("upscale_quality") or "light"
    missing = video_upscale.missing_models(quality)
    if missing:
        raise RuntimeError("Missing upscale models: " + ", ".join(missing))
    prompt = video_upscale.build_graph(
        video_file=uploaded,
        quality=quality,
        filename_prefix=f"video/H3_Studio_Upscale/{job['id'][:8]}",
    )
    job["progress"] = 10
    job["progress_label"] = "Queued in Comfy"
    _save_jobs()
    await comfy.free_memory()
    prompt_id = await comfy.queue_prompt(prompt)
    job["prompt_id"] = prompt_id
    job["progress"] = 12
    job["progress_label"] = "Comfy is running"
    _save_jobs()
    slog.info_job(job, "upscale queued", prompt=str(prompt_id)[:8], quality=quality)

    stop_ws = asyncio.Event()

    async def _on_prog(pct: int, label: str, meta: Optional[dict] = None):
        if job["status"] == "cancelled":
            return
        job["progress"] = max(0, min(99, int(pct)))
        job["progress_label"] = label or "upscaling"
        job["_ws_progress_at"] = time.time()
        _save_jobs_throttled(0.8)

    ws_task = asyncio.create_task(
        comfy.watch_prompt(prompt_id, _on_prog, stop_event=stop_ws),
        name=f"upscale-ws-{str(prompt_id)[:8]}",
    )
    try:
        while True:
            if job["status"] == "cancelled":
                return
            try:
                hist = await comfy.history(prompt_id)
            except Exception:
                await asyncio.sleep(1)
                continue
            if prompt_id not in hist:
                await asyncio.sleep(1)
                continue
            entry = hist[prompt_id]
            status = entry.get("status") or {}
            status_str = (status.get("status_str") or "").lower()
            if status_str == "error":
                msgs = status.get("messages") or []
                job["status"] = "error"
                job["error"] = comfy.format_execution_error(msgs)
                job["progress_label"] = "error"
                _save_jobs()
                await _notify_job(job, "error")
                return
            outputs = entry.get("outputs") or {}
            video_meta = comfy.extract_video_meta(outputs)
            if not video_meta:
                if status.get("completed") is True or status_str == "success":
                    job["status"] = "error"
                    job["error"] = "no output video (SaveVideo is empty)"
                    job["progress_label"] = "error"
                    _save_jobs()
                    await _notify_job(job, "error")
                    return
                job["progress_label"] = "preparing output"
                _save_jobs_throttled(2.0)
                await asyncio.sleep(1)
                continue
            job["progress"] = 96
            job["progress_label"] = "downloading video"
            _save_jobs()
            dest = CLIPS / f"{job['id']}.mp4"
            await comfy.download_view(
                video_meta["filename"],
                video_meta.get("subfolder") or "",
                video_meta.get("type") or "output",
                dest,
            )
            try:
                info = await asyncio.to_thread(video_labels.probe, dest)
                if info.get("width"):
                    job["width"] = int(info["width"])
                if info.get("height"):
                    job["height"] = int(info["height"])
                if info.get("duration"):
                    job["duration"] = max(1, round(float(info["duration"])))
            except Exception:
                pass
            job["output"] = {
                "filename": video_meta["filename"],
                "subfolder": video_meta.get("subfolder") or "",
                "type": video_meta.get("type") or "output",
                "url": f"/api/clips/{job['id']}/video",
            }
            job["local_path"] = str(dest)
            job["download_name"] = video_download_name(job, item_id=job["id"])
            job["progress"] = 98
            job["progress_label"] = "extracting last frame"
            _save_jobs()
            try:
                await _prepare_last_frame(job, upload=True)
            except Exception as e:
                job["last_frame_error"] = str(e)[-300:]
            job["status"] = "done"
            job["progress"] = 100
            job["progress_label"] = "done"
            job["done_at"] = time.time()
            _save_jobs()
            _archive_job_to_gallery(job)
            await _notify_job(job, "done")
            slog.info_job(job, "upscale done", quality=quality)
            return
    finally:
        stop_ws.set()
        ws_task.cancel()
        try:
            await ws_task
        except (asyncio.CancelledError, Exception):
            pass


async def _run_job(job: dict):
    # Keep future repeats independent of subsequent global acceleration changes.
    job.setdefault('acceleration_settings', h3_acceleration.load_settings())
    with h3_acceleration.render_settings(job['acceleration_settings']):
        return await _run_job_impl(job)


async def _run_job_impl(job: dict):
    if job.get("mode") == "qwen_frame":
        job["status"] = "running"
        job["error"] = None
        job["started_at"] = time.time()
        job["progress_label"] = "Preparing frame"
        _save_jobs()
        await _free_llm_for_production()
        await _run_shot_frame(job)
        return
    if job.get("mode") == "sketch_frame":
        job["status"] = "running"
        job["error"] = None
        job["started_at"] = time.time()
        job["progress_label"] = "Preparing drawing"
        _save_jobs()
        await _free_llm_for_production()
        await _run_sketch_frame(job)
        return
    if job.get("mode") == "qwen_sheet":
        job["status"] = "running"
        job["started_at"] = time.time()
        job["progress_label"] = "Preparing image"
        _save_jobs()
        await _free_llm_for_production()
        result = await _generate_cinema_image_studio_sheet(**(job.get("qwen_sheet_args") or {}), job=job)
        if job.get("status") != "cancelled":
            job["status"] = "done"
            job["progress"] = 100
            job["progress_label"] = "image added to the card"
            job["done_at"] = time.time()
            job["sheet_asset_id"] = (result.get("asset") or {}).get("id")
            job["sheet_attached"] = True
            job["sheet_still_urls"] = [im.get("url") for im in ((result.get("asset") or {}).get("images") or []) if isinstance(im, dict) and im.get("url")]
            _save_jobs()
        await _maybe_continue_pending_produce()
        return
    if (job.get("mode") or "").lower() == "upscale":
        await _run_upscale_job(job)
        return
    job["status"] = "running"
    job["error"] = None
    if not job.get("started_at"):
        job["started_at"] = time.time()
    reattach = bool(job.pop("_reattach", None) and job.get("prompt_id"))
    if reattach:
        job["progress"] = max(int(job.get("progress") or 0), 50)
        job["progress_label"] = "Reconnected to Comfy"
        _save_jobs()
        prompt_id = job["prompt_id"]
        slog.info_job(job, "reattach wait", prompt=str(prompt_id)[:8])
    else:
        job["progress"] = 2
        job["progress_label"] = "preparing"
        _save_jobs()
        await _free_llm_for_production()
        job["progress"] = 5
        job["progress_label"] = "frame / graph"
        _save_jobs()
        first = None
        native_handoff = False
        if not job.get('decode_only') and job.get('mode') == 'continuum' and job.get('continue_from') and not job.get('continuum_resume'):
            native_handoff = native_continuation.prepare(job, _clip_record(job['continue_from']), COMFY_ROOT)
        if not native_handoff and not job.get('decode_only'):
            await continuum.prepare_director_handoff(job, _resolve_first_frame)
        if (job.get("mode") or "").lower() not in ("multishot", "continuum"):
            first = await _resolve_first_frame(job)
            if job.get("mode") == "continue" or job.get("continue_from"):
                if not first:
                    raise RuntimeError(
                        "No last frame to continue from — prepare the last frame of a finished video first"
                    )
                job["first_frame_name"] = first
        # H3 first_frame path hard-fails on non-×32 sizes (e.g. 1280×720).
        w, h = snap_h3_size(int(job.get("width") or 1280), int(job.get("height") or 736))
        if job.get("width") != w or job.get("height") != h:
            job["width"], job["height"] = w, h
            _save_jobs()
        length = duration_to_length(int(job["duration"]))
        if job.get("reference_manifest") and not job.get('decode_only'):
            job["reference_manifest"] = await asset_references.materialize(
                job["reference_manifest"], REFS, COMFY_INPUT, comfy.upload_image)
            job["ref_images"] = [row["file"] for row in job["reference_manifest"]]
            _save_jobs()
        silent = bool(job.get("silent_audio") or job.get("music_id"))
        mode = (job.get("mode") or "t2v").lower()
        face_refs = [
            str(x)
            for x in (job.get("ref_images") or [])
            if x and (job.get("ref_role") == "face" or mode in ("face", "face_continue"))
        ]
        last_frame = job.get("last_frame_name")
        ref_videos = [str(x) for x in (job.get("ref_videos") or []) if x]
        if job.get('reproduce_of'):
            lora_name, lora_strength = job.get('lora_name'), job.get('lora_strength')
        else:
            lora_name, lora_strength = _with_auto_continuation_loras(job, *_lora_for_graph(job))
        job["effective_lora_name"] = lora_name or ""
        job["effective_lora_strength"] = lora_strength
        job["low_step_warning"] = _low_step_warning(job, lora_name)
        if job["low_step_warning"]:
            slog.warn_job(job, "low steps without speed adapter", steps=job.get("steps"))
        models = job.get("h3_models") or h3_models.resolve(h3_models.graph_for_mode(mode))
        job['h3_models'] = dict(models)
        prompt_text = str(job.get("prompt") or "").strip()
        if job.get("continue_from") and first and "CONTINUATION LOCK" not in prompt_text:
            if job.get("motion_long_id"):
                prompt_text = (
                    "CONTINUATION LOCK: Begin on the exact first-frame guide, the final frame of the "
                    "previous part. Keep the same identity, face, outfit, scene, lighting and camera "
                    "framing, and continue the movement of <Video 1> from that frame.\n\n"
                    + prompt_text
                )
            elif mode == "face_continue" or face_refs:
                prompt_text = (
                    "CONTINUATION LOCK: Begin on the exact first-frame guide from the previous clip. "
                    "Preserve its composition and ongoing action. Additional references define "
                    "asset appearance only, never the opening pose or camera.\n\n"
                    + prompt_text
                )
            else:
                prompt_text = (
                    "CONTINUATION LOCK: Begin on the exact final frame of the previous clip. "
                    "Preserve its composition, camera position, character placement, lighting, "
                    "and ongoing action at the first moment. Continue forward naturally from that "
                    "instant; do not restart the scene or introduce a new establishing shot.\n\n"
                    + prompt_text
                )
        if mode == 'continuum' and job.get('scene_audio_file'):
            from lib.scene_audio import validate_source
            source = validate_source(job['scene_audio_file'], 'reference', REF_AUDIOS)
            job['continuum_driving_audio'] = await comfy.upload_audio(source, source.name)
            prompt = continuum.build(job)
        elif job.get("scene_audio_file") and job.get("scene_audio_mode") in ("reference", "performance"):
            from lib.scene_audio import validate_source
            source = validate_source(job["scene_audio_file"], job["scene_audio_mode"], REF_AUDIOS)
            audio_name = await comfy.upload_audio(source, source.name)
            refs = list(job.get("ref_images") or [])
            rows = list(job.get("reference_manifest") or [])
            if first:
                refs = [first, *[f for f in refs if f != first]]
            text = asset_references.prompt(prompt_text, rows, start_index=1 if first else 0,
                                           new_scene=not first) if rows else prompt_text
            if first:
                text = enhance_ref_prompt(text, n_images=len(refs), role="asset_continue")
            performance_audio = job["scene_audio_mode"] == "performance"
            if performance_audio:
                text = ("The supplied target soundtrack owns all words, vocals and timing. "
                        "Synchronize the requested performer's lip movements to its audible vocals "
                        "and body movements to its rhythm. Do not invent lyrics, dialogue or music. "
                        "Do not sing during instrumental passages. " + text)
            else:
                text = _scene_audio_reference_lead(text) + text
            prompt = build_ref2va_prompt(
                text=text, ref_image_names=refs, ref_video_names=ref_videos,
                ref_audio_names=[audio_name], width=w, height=h, length=length,
                seed=int(job["seed"]), steps=int(job["steps"]),
                sampler=job.get("sampler") or "res_multistep", scheduler=job.get("scheduler") or "simple",
                ref_image_size=job.get("ref_image_size") or "match",
                models=models, filename_prefix=f"video/H3_Studio/{job['id'][:8]}",
                silent_audio=False, include_video_audio=bool(job.get("include_video_audio", True)),
                lora_name=lora_name, lora_strength=lora_strength, sage_attention=_sage_mode(job),
                post_pass=_normalize_post_pass(job.get("post_pass")),
            )
            if first:
                prompt = add_h3_first_frame_guide(prompt, first)
            if performance_audio:
                prompt["460"] = {"class_type": "LoadAudio", "inputs": {"audio": audio_name}}
                prompt["461"] = {"class_type": "H3StudioSoundtrack", "inputs": {
                    "latent": prompt["14"]["inputs"]["latent_image"],
                    "audio": ["460", 0], "audio_vae": ["24", 0]}}
                prompt["14"]["inputs"]["latent_image"] = ["461", 0]
        elif mode == "continuum":
            prompt = (decode_recovery.build(job) if job.get('decode_only') else
                      native_continuation.build(job) if job.get('continuation_source_key')
                      else continuum.build(job))
        elif mode == "multishot":
            script = (job.get("script") or job.get("prompt") or "").strip()
            if not script:
                raise RuntimeError("No script for the seamless chain")
            prompt = build_multishot_prompt(
                script=script,
                width=w,
                height=h,
                frames_per_shot=length,
                seed=int(job["seed"]),
                steps=int(job["steps"]),
                sampler=job.get("sampler") or "res_multistep",
                scheduler=job.get("scheduler") or "simple",
                shot_count=0,
                models=models,
                filename_prefix=f"video/H3_Studio/{job['id'][:8]}",
                silent_audio=silent,
                lora_name=lora_name,
                lora_strength=lora_strength,
                sage_attention=_sage_mode(job),
                post_pass=_normalize_post_pass(job.get("post_pass")),
                chain_normalize=bool(job.get("chain_normalize", True)),
                voice_names=[str(x) for x in (job.get("voice_refs") or []) if x][:3],
                preview_first_shot=True,
            )
        elif mode in ("ref", "face", "v2v"):
            refs = [str(x) for x in (job.get("ref_images") or []) if x]
            if not refs and not ref_videos:
                raise RuntimeError("Reference image/video is missing")
            anchor = await _motion_long_identity_anchor(job) if mode == "v2v" else None
            if anchor and anchor not in refs and len(refs) < 9:
                refs.append(anchor)
                prompt_text += (
                    f"\n\n<Picture {len(refs)}> is this same person in the first part of this video; "
                    "keep the face identical to it so every part matches."
                )
            size_mode = job.get("ref_image_size") or ("max" if mode == "face" else "match")
            prompt = build_ref2va_prompt(
                text=asset_references.prompt(prompt_text, job["reference_manifest"], new_scene=mode == "ref") if job.get("reference_manifest") else prompt_text,
                ref_image_names=refs,
                ref_video_names=ref_videos,
                width=w,
                height=h,
                length=length,
                seed=int(job["seed"]),
                steps=int(job["steps"]),
                sampler=job.get("sampler") or "res_multistep",
                scheduler=job.get("scheduler") or "simple",
                ref_image_size=size_mode,
                models=models,
                filename_prefix=f"video/H3_Studio/{job['id'][:8]}",
                silent_audio=silent,
                include_video_audio=bool(job.get("include_video_audio", True)),
                lora_name=lora_name,
                lora_strength=lora_strength,
                sage_attention=_sage_mode(job),
                post_pass=_normalize_post_pass(job.get("post_pass")),
                fast_preview_tae=detect_h3_tae(COMFY_ROOT) if job.get("fast_preview") else None,
            )
            if mode == "v2v" and first:
                prompt = add_h3_first_frame_guide(prompt, first)
        elif mode == "audio_continue":
            if not first or not job.get("continue_from"):
                raise RuntimeError("The previous clip has no last frame for audio continue")
            parent = _clip_record(job.get("continue_from"))
            if not parent:
                raise RuntimeError("Source for audio continue not found")
            source_video = await _ensure_job_video(parent)
            tail_path = REF_AUDIOS / f"h3_studio_{parent['id']}_tail.wav"
            extract_audio_tail(source_video, tail_path, seconds=5.0)
            audio_name = await comfy.upload_audio(tail_path, tail_path.name)
            text = (
                "<Picture 1> is the exact last frame of the previous clip: continue its "
                "composition, action, character, and camera naturally. <Audio 1> is the "
                "final audio from that clip: continue its ambience, music rhythm, and speaker "
                "character naturally, without replaying it verbatim.\n\n"
                + prompt_text
            )
            prompt = build_ref2va_prompt(
                text=text,
                ref_image_names=[first],
                ref_audio_names=[audio_name],
                width=w,
                height=h,
                length=length,
                seed=int(job["seed"]),
                steps=int(job["steps"]),
                sampler=job.get("sampler") or "res_multistep",
                scheduler=job.get("scheduler") or "simple",
                ref_image_size="match",
                models=models,
                filename_prefix=f"video/H3_Studio/{job['id'][:8]}",
                silent_audio=silent,
                lora_name=lora_name,
                lora_strength=lora_strength,
                sage_attention=_sage_mode(job),
                post_pass=_normalize_post_pass(job.get("post_pass")),
                fast_preview_tae=detect_h3_tae(COMFY_ROOT) if job.get("fast_preview") else None,
            )
        elif mode == "face_continue" or (
            (mode == "continue" or job.get("continue_from")) and face_refs
        ):
            # Make the previous final frame the primary Ref2VA image as well as
            # the frame-zero guide. A portrait alone can otherwise become the
            # generated scene despite the separate AddGuide conditioning.
            if not face_refs:
                raise RuntimeError("Face lock portraits are missing")
            if not first:
                raise RuntimeError("No last frame to continue from")
            refs = list(dict.fromkeys(x for x in face_refs if x != first))[:8]
            manifest = job.get("reference_manifest")
            manifest_rows = [{**next((r for r in (manifest or []) if r.get("file") == f), {}), "file": f} for f in refs]
            text = enhance_ref_prompt(
                asset_references.prompt(prompt_text, manifest_rows, start_index=1) if manifest else prompt_text,
                n_images=1 + len(refs),
                role="asset_continue" if manifest else "face_continue",
                n_face=len(refs),
            )
            size_mode = "match"
            prompt = build_ref2va_prompt(
                text=text,
                ref_image_names=[first, *refs],
                width=w,
                height=h,
                length=length,
                seed=int(job["seed"]),
                steps=int(job["steps"]),
                sampler=job.get("sampler") or "res_multistep",
                scheduler=job.get("scheduler") or "simple",
                ref_image_size=size_mode,
                models=models,
                filename_prefix=f"video/H3_Studio/{job['id'][:8]}",
                silent_audio=silent,
                lora_name=lora_name,
                lora_strength=lora_strength,
                sage_attention=_sage_mode(job),
                post_pass=_normalize_post_pass(job.get("post_pass")),
                fast_preview_tae=detect_h3_tae(COMFY_ROOT) if job.get("fast_preview") else None,
            )
            prompt = add_h3_first_frame_guide(prompt, first)
            job["mode"] = "face_continue"
            job["ref_role"] = "face"
            job["ref_image_size"] = "match"
        else:
            prompt = build_t2v_prompt(
                text=prompt_text,
                width=w,
                height=h,
                length=length,
                seed=int(job["seed"]),
                steps=int(job["steps"]),
                sampler=job.get("sampler") or "res_multistep",
                scheduler=job.get("scheduler") or "simple",
                first_frame_name=first,
                last_frame_name=last_frame,
                models=models,
                filename_prefix=f"video/H3_Studio/{job['id'][:8]}",
                silent_audio=silent,
                lora_name=lora_name,
                lora_strength=lora_strength,
                sage_attention=_sage_mode(job),
                post_pass=_normalize_post_pass(job.get("post_pass")),
                fast_preview_tae=detect_h3_tae(COMFY_ROOT) if job.get("fast_preview") else None,
            )
        job["progress"] = 10
        job["progress_label"] = "Queued in Comfy"
        _save_jobs()
        # Reference/continuation helpers can prepend text after queue creation.
        # Reapply the final stack's trigger ordering at the actual model input.
        for node in prompt.values():
            inputs = node.get("inputs", {})
            if isinstance(inputs.get("prompt"), str):
                inputs["prompt"] = apply_selected_triggers(inputs["prompt"], file=lora_name or "")
        if job.get("sheet_method") == "look_sheets":
            look_sheets.add_nodes(prompt, job.get("sheet_kind") or "character", f"H3_Studio_Look/{job['id'][:8]}")
        if not job.get('decode_only'):
            prompt = h3_enhancements.patch_graph(prompt, job)
            prompt = local_quality.apply(prompt, job)
        if str(job.get("scheduler") or "") == "beta57":
            try:
                prompt = apply_beta57(prompt, steps=int(job.get("steps") or 20))
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc
        if job.get('save_continuation_tail') and not job.get('decode_only'):
            prompt = native_continuation.capture(prompt, job, length)
        if mode == 'continuum' and 'c_sample' in prompt:
            async with httpx.AsyncClient(timeout=10) as client:
                info = await client.get(COMFY_URL + '/object_info')
                info.raise_for_status()
            if not decode_recovery.REQUIRED_NODES.issubset(info.json()):
                raise RuntimeError('Protected decode nodes are unavailable. Restart Studio/ComfyUI before rendering; no sampling was started.')
            prompt = decode_recovery.protect(prompt, job)
        job['effective_spectrum'] = h3_acceleration.graph_settings(prompt)
        job['effective_sparse'] = h3_acceleration.sparse_graph_settings(prompt)
        # Freeze inputs before output last-frame extraction mutates job fields.
        job['reproduction_snapshot'] = shot_reproduce.snapshot(job)
        await render_control.prepare(COMFY_URL, prompt, job)
        if not _keeps_loaded_weights(job):
            await comfy.free_memory()
        prompt_id = await comfy.queue_job(job, prompt, render_control_token=job.get('render_control_token'))
        if prompt_id is None:
            _save_jobs()
            return
        job["progress"] = 12
        job["progress_label"] = "Comfy is running"
        _save_jobs()
        slog.info_job(
            job,
            "comfy queued",
            prompt=str(prompt_id)[:8],
            size=f"{w}x{h}",
            length=length,
            first_frame=bool(first),
            mode=mode,
            refs=len(job.get("ref_images") or []),
        )

    stop_ws = asyncio.Event()
    saw_running = False
    absent_ticks = 0
    for key in ("continuum_chunk", "_continuum_last_step", "_continuum_step_max"):
        job.pop(key, None)

    async def _on_prog(pct: int, label: str, meta: Optional[dict] = None):
        """Comfy WS progress — always win over soft/fake %."""
        if job["status"] == "cancelled":
            return
        meta = meta or {}
        job["progress"] = max(0, min(99, int(pct)))
        job["progress_label"] = label
        job["_ws_progress_at"] = time.time()
        if meta.get("comfy_step") is not None:
            job["comfy_step"] = int(meta["comfy_step"])
        if meta.get("comfy_step_max") is not None:
            job["comfy_step_max"] = int(meta["comfy_step_max"])
        if meta.get("comfy_step") is not None:
            _track_continuum_chunk(job, int(meta["comfy_step"]), int(meta.get("comfy_step_max") or 0))
        if meta.get("source"):
            job["progress_source"] = meta["source"]
        _save_jobs_throttled(0.8)

    # Progress WS is best-effort only — NEVER cancel/await it in a way that
    # can raise CancelledError into the queue loop (that killed continue chains).
    ws_task = asyncio.create_task(
        comfy.watch_prompt(prompt_id, _on_prog, stop_event=stop_ws),
        name=f"comfy-ws-{str(prompt_id)[:8]}",
    )

    try:
        # There is deliberately no wall-clock failure here. Full HD work may
        # wait in ComfyUI for an arbitrary time; only a real Comfy execution
        # error or a confirmed queue disappearance may mark this job failed.
        # The per-job Stop control remains the escape hatch for a true hang.
        tick = 0
        backend_watch = decode_recovery.BackendWatch()
        while True:
            if job["status"] == "cancelled":
                return
            if tick % 3 == 0:
                await _sync_render_pause(job)
            try:
                hist = await comfy.history(prompt_id)
            except Exception as e:
                if backend_watch.observe(await comfy.healthy()):
                    job['decode_checkpoint_available'] = decode_recovery.available(job)
                    raise RuntimeError('ComfyUI backend is unavailable for 30 seconds; it may have crashed. '
                        + ('Retry will decode the saved AV checkpoint without sampling again.'
                           if job['decode_checkpoint_available'] else 'No completed AV checkpoint was found.')) from e
                if tick % 5 == 0:
                    job["progress_label"] = f"waiting for history ({e})"[:80]
                    _save_jobs_throttled(2.0)
                await asyncio.sleep(1)
                continue
            backend_watch.observe(True)

            if prompt_id in hist:
                entry = hist[prompt_id]
                status = entry.get("status") or {}
                status_str = (status.get("status_str") or "").lower()
                if status_str == "error":
                    msgs = status.get("messages") or []
                    job["status"] = "error"
                    job["error"] = comfy.format_execution_error(msgs)
                    job["progress_label"] = "error"
                    _save_jobs()
                    slog.error_job(job, "comfy execution error", err=job["error"])
                    await _notify_job(job, "error")
                    return
                outputs = entry.get("outputs") or {}
                video_meta = comfy.extract_video_meta(outputs)
                if not video_meta:
                    if status.get("completed") is True or status_str == "success":
                        job["status"] = "error"
                        job["error"] = "no output video (SaveVideo is empty)"
                        job["progress_label"] = "error"
                        _save_jobs()
                        slog.error_job(job, "no video output", status=status_str)
                        await _notify_job(job, "error")
                        return
                    # Completion was reported but the SaveVideo node has not
                    # produced its file yet. Keep the last real sampler %;
                    # never manufacture a near-complete progress value.
                    job["progress_label"] = "preparing output"
                    _save_jobs_throttled(2.0)
                    await asyncio.sleep(1)
                    continue

                job["progress"] = 96
                job["progress_label"] = "downloading video"
                _save_jobs()
                dest = CLIPS / f"{job['id']}.mp4"
                await comfy.download_view(
                    video_meta["filename"],
                    video_meta.get("subfolder") or "",
                    video_meta.get("type") or "output",
                    dest,
                )
                # Silent graph already skipped AudioVAE decode; strip only if a track slipped in
                if (job.get("silent_audio") or job.get("music_id")) and not job.get(
                    "audio_stripped"
                ) and not job.get("continuum_driving_audio"):
                    try:
                        strip_audio(dest)
                        job["audio_stripped"] = True
                    except Exception as e:
                        job["audio_strip_error"] = str(e)[-240:]
                        slog.warn_job(job, "strip audio failed", err=e)
                if job.get("scene_audio_file") and job.get("scene_audio_mode") in ("original", "performance"):
                    from lib.scene_audio import validate_source, replace_audio
                    source = validate_source(job["scene_audio_file"], job["scene_audio_mode"], REF_AUDIOS)
                    await asyncio.to_thread(replace_audio, dest, source)
                    job["original_audio_applied"] = True
                if job.get("motion_original_audio"):
                    from lib.scene_audio import attach_audio_fitted
                    source = _ref_video_path(job["motion_original_audio"])
                    if await asyncio.to_thread(motion_long.has_audio, source):
                        await asyncio.to_thread(attach_audio_fitted, dest, source)
                        job["original_audio_applied"] = True
                if job.get("continuum_driving_audio"):
                    from lib.scene_audio import refit_embedded_audio
                    await asyncio.to_thread(refit_embedded_audio, dest)
                    job["original_audio_applied"] = True
                job["output"] = {
                    "filename": video_meta["filename"],
                    "subfolder": video_meta.get("subfolder") or "",
                    "type": video_meta.get("type") or "output",
                    "url": f"/api/clips/{job['id']}/video",
                }
                job["local_path"] = str(dest)
                if job.get('mode') == 'continuum':
                    job['duration'] = int(job['continuum_chunk_seconds']) * len(job['continuum_prompts'])
                if int(job["duration"]) in (2, 3) and job.get("mode") != "multishot":
                    await asyncio.to_thread(trim_short_clip, dest, int(job["duration"]))
                    job["short_clip_trimmed"] = True
                    job["generation_duration"] = 4
                job["download_name"] = video_download_name(job, item_id=job["id"])
                job["progress"] = 98
                job["progress_label"] = "extracting last frame"
                _save_jobs()
                try:
                    await _prepare_last_frame(job, upload=True)
                except Exception as e:
                    job["last_frame_error"] = str(e)[-300:]
                    slog.exception("last frame prep failed", e, job=job["id"][:8])
                job["status"] = "running" if job.get("sheet_method") == "look_sheets" else "done"
                job["progress"] = 100
                job["progress_label"] = "done"
                job["done_at"] = time.time()
                job.pop("_reattach", None)
                _save_jobs()
                try:
                    _archive_job_to_gallery(job)
                except Exception as e:
                    slog.warn_job(job, "gallery archive failed", err=e)
                slog.info_job(job, "done", file=video_meta.get("filename"))
                try:
                    if job.get("sheet_asset_id"):
                        if job.get("sheet_method") == "look_sheets":
                            job["sheet_view_outputs"] = (outputs.get("look_save_views") or {}).get("images") or []
                            job["sheet_overview_outputs"] = (outputs.get("look_save_sheet") or {}).get("images") or []
                        await _maybe_attach_sheet_still(job)
                        job["status"] = "done"
                        _save_jobs()
                except Exception as e:
                    job["sheet_attach_error"] = str(e)[:300]
                    job["status"] = "error"
                    job["error"] = str(e)[:300]
                    _save_jobs()
                    slog.warn_job(job, "sheet still attach failed", err=e)
                await _notify_job(job, "error" if job.get("status") == "error" else "done")
                try:
                    await _maybe_auto_mux_cinema(job)
                except Exception as e:
                    slog.warn("cinema auto mux skip", err=e)
                await _maybe_finish_motion_long(job)
                return

            # Not in history yet — soft progress by elapsed time
            in_running = False
            in_pending = False
            queue_peek_ok = False
            if tick % 3 == 0:
                try:
                    q = await comfy.queue_status()
                    in_running = _queue_has_prompt(prompt_id, q.get("queue_running") or [])
                    in_pending = _queue_has_prompt(prompt_id, q.get("queue_pending") or [])
                    queue_peek_ok = True
                except Exception:
                    queue_peek_ok = False

            mins, secs = divmod(tick, 60)
            clock = f"{mins}m{secs:02d}s" if mins else f"{secs}s"

            ws_fresh = (time.time() - float(job.get("_ws_progress_at") or 0)) < 8.0
            if job.get('render_pause_requested'):
                job['progress_label'] = ('Paused — memory is kept' if job.get('render_paused')
                                         else 'Will pause when the current step finishes')
                _save_jobs_throttled(2.0)
                await asyncio.sleep(1)
                tick += 1
                continue
            if in_running:
                saw_running = True
                absent_ticks = 0
                # The sampler event is the only source of a real percentage.
                # When WS is quiet, preserve its last value and only update
                # descriptive text / elapsed time.
                if not ws_fresh:
                    step = job.get("comfy_step")
                    step_max = job.get("comfy_step_max")
                    if step is not None and step_max:
                        job["progress_label"] = (
                            f"sampling {int(step)}/{int(step_max)} · {clock}"
                        )
                    else:
                        job["progress_label"] = f"Comfy sampling · {clock}"
                    _save_jobs_throttled(2.0)
            elif in_pending:
                absent_ticks = 0
                if not ws_fresh:
                    job["progress"] = 8
                    job["progress_label"] = f"In Comfy queue · {clock}"
                    job["progress_source"] = "queue"
                    _save_jobs_throttled(2.0)
            else:
                # Only count confirmed absence (peek OK). Peek failures ≠ dropped.
                if queue_peek_ok:
                    absent_ticks += 3
                if saw_running:
                    if not ws_fresh:
                        # Keep last real Comfy %; only refresh the clock in the label
                        base = job.get("progress_label") or "waiting for output"
                        base = re.sub(r"\s·\s\d+m\d{2}s|\s·\s\d+s$", "", str(base))
                        if not any(word in base for word in ("sampling", "output", "örnekleme", "çıktı")):
                            base = "waiting for output"
                        job["progress_label"] = f"{base} · {clock}"
                        _save_jobs_throttled(2.0)
                    # ~3 min confirmed gone from queue with no history
                    if absent_ticks >= 180:
                        job["status"] = "error"
                        job["error"] = (
                            "Left the Comfy queue without output — "
                            "check the Comfy terminal / Retry"
                        )
                        job["progress_label"] = "error"
                        _save_jobs()
                        slog.error_job(job, "dropped from comfy queue", clock=clock)
                        await _notify_job(job, "error")
                        return
                else:
                    job["progress"] = 12
                    job["progress_label"] = f"Waiting for Comfy to pick up the job · {clock}"
                    job["progress_source"] = "queue"
                    _save_jobs_throttled(2.0)
            await asyncio.sleep(1)
            tick += 1
    finally:
        job.update(render_pause_requested=False, render_paused=False, render_control_ready=False)
        # Detach WS quietly — do not cancel()/await (CancelledError killed the queue).
        stop_ws.set()
        if ws_task is not None and not ws_task.done():
            def _silent(_t: asyncio.Task) -> None:
                try:
                    _t.exception()
                except Exception:
                    pass

            ws_task.add_done_callback(_silent)
        try:
            st = str(job.get("status") or "")
            if st in ("done", "error", "cancelled"):
                await _maybe_continue_pending_produce()
        except Exception as e:
            slog.warn("pending produce continue", err=e)


def _clip_record(job_id: Optional[str]) -> Optional[dict]:
    """Queue job, else a gallery archive of the same id (for continue / last-frame)."""
    jid = (job_id or "").strip()
    if not jid:
        return None
    job = next((j for j in _jobs if j.get("id") == jid), None)
    if job:
        return job
    gal = next((g for g in _gallery if g.get("id") == jid), None)
    if not gal:
        return None
    rec = dict(gal)
    rec["id"] = jid
    rec["status"] = "done"
    return rec


def _chain_tip() -> Optional[dict]:
    """Last job to append continue onto: newest queued/running, else newest done."""
    active = [j for j in _jobs if j.get("status") in ("queued", "running")]
    if active:
        active.sort(key=lambda j: float(j.get("created_at") or 0))
        return active[-1]
    done = [j for j in _jobs if j.get("status") == "done"]
    if done:
        done.sort(key=lambda j: float(j.get("created_at") or 0))
        return done[-1]
    gal = [g for g in _gallery if g.get("id")]
    if gal:
        gal.sort(key=lambda j: float(j.get("done_at") or j.get("created_at") or 0))
        return _clip_record(gal[-1].get("id"))
    return None


def _lookup_face_lock(start_job_id: Optional[str] = None) -> tuple[Optional[list], Optional[str]]:
    """Walk continue parents (or tip) for stored face ref images."""
    seen: set[str] = set()
    cur = start_job_id
    if not cur:
        tip = _chain_tip()
        cur = tip["id"] if tip else None
    while cur and cur not in seen:
        seen.add(cur)
        j = next((x for x in _jobs if x.get("id") == cur), None)
        if not j:
            break
        if (j.get("ref_role") == "face" or j.get("mode") in ("face", "face_continue")) and j.get(
            "ref_images"
        ):
            refs = [str(x) for x in (j.get("ref_images") or []) if x]
            if refs:
                return refs, j.get("ref_image_size") or "max"
        cur = j.get("continue_from")
    return None, None


def _pick_next_job() -> Optional[dict]:
    """FIFO queue: first runnable job; if head waits on parent, don't jump ahead."""
    dirty = False
    # Prefer reattach to a live Comfy prompt before starting anything new
    for j in _jobs:
        if j.get("status") == "queued" and j.get("_reattach") and j.get("prompt_id"):
            return j
    for j in _jobs:
        if j.get("status") != "queued":
            continue
        parent_id = j.get("continue_from")
        if not parent_id:
            return j
        parent = _clip_record(parent_id)
        if not parent:
            j["status"] = "error"
            j["error"] = "previous clip not found — continue cancelled"
            j["progress_label"] = "error"
            dirty = True
            continue
        if parent.get("status") == "done":
            return j
        if parent.get("status") in ("error", "cancelled"):
            j["status"] = "error"
            j["error"] = "previous clip failed — continue cancelled"
            j["progress_label"] = "error"
            dirty = True
            continue
        # Head of queue waits on parent — keep order, don't start later jobs
        if dirty:
            _save_jobs()
        return None
    if dirty:
        _save_jobs()
    return None


async def _queue_loop():
    global _running
    slog.info("queue loop aktif")
    while True:
        try:
            job = None
            async with _lock:
                job = None if _queue_paused else _pick_next_job()
            if not job:
                await asyncio.sleep(0.4)
                continue

            _running = True
            slog.info_job(
                job,
                "queue → run",
                continue_from=(job.get("continue_from") or "")[:8] or "-",
            )
            try:
                await _run_job(job)
                slog.info_job(job, "queue ← finished")
            except asyncio.CancelledError:
                # Never let this kill the while-loop — continue chain depends on it
                slog.warn_job(job, "queue ← cancelled-signal")
                if job.get("status") == "running":
                    job["status"] = "queued"
                    job["progress_label"] = "interrupted — queued again"
                    _save_jobs()
            except Exception as e:
                if job.get("status") not in ("cancelled", "done"):
                    job["status"] = "error"
                    err = str(e).strip() or repr(e)
                    job["error"] = err[-800:]
                    job["progress_label"] = "error"
                    _save_jobs()
                slog.exception("queue ← error", e, job=job.get("id", "")[:8])
            finally:
                _running = False
                gpu_gate.set_video_active(False)
                if job.get("mode") == "qwen_sheet" and job.get("status") in ("error", "cancelled"):
                    await _maybe_continue_pending_produce()
            await _free_comfy_if_idle(reason="queue idle after clip")
            # Tight turnaround so continue #2 starts immediately after #1
            await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            _running = False
            gpu_gate.set_video_active(False)
            slog.warn("queue loop cancelled (shutdown)")
            raise
        except Exception as e:
            _running = False
            gpu_gate.set_video_active(False)
            slog.exception("queue loop error", e)
            await asyncio.sleep(2)


@app.websocket("/ws/system")
async def ws_system(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            data = await system_stats()
            await ws.send_json(data)
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        return


@app.get("/")
async def index():
    return FileResponse(
        STATIC / "index.html",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


if __name__ == "__main__":
    import uvicorn

    print(f"http://{HOST}:{PORT}", flush=True)
    print(f"H3 Studio http://{HOST}:{PORT}", flush=True)
    uvicorn.run(app, host=HOST, port=PORT)
