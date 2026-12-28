"""H3 base model pickers (UNET / CLIP / VAE) — Advanced Settings only."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from lib.comfy import DEFAULT_MODELS, REF2VA_MODELS

import os

STUDIO_ROOT = Path(__file__).resolve().parent.parent
MODELS_ROOT = (
    Path(os.environ["H3_MODEL_ROOT"])
    if os.environ.get("H3_STUDIO_TEST") == "1" and os.environ.get("H3_MODEL_ROOT")
    else STUDIO_ROOT.parent / "app" / "models"
)
SETTINGS_PATH = (
    Path(os.environ["H3_STUDIO_DATA"]) / "h3_models.json"
    if os.environ.get("H3_STUDIO_TEST") == "1" and os.environ.get("H3_STUDIO_DATA")
    else STUDIO_ROOT / "data" / "h3_models.json"
)

# Empty string = use Studio default for that slot
SLOT_KEYS = ("unet", "unet_ref2va", "clip", "vae", "audio_vae", "video_decoder")
AUTO_INT8_VAE = "__auto_int8__"
INT8_VIDEO_VAE = "minimax_h3_video_vae_int8_convrot.safetensors"

FOLDER_MAP: dict[str, tuple[str, ...]] = {
    "unet": ("diffusion_models", "unet"),
    "unet_ref2va": ("diffusion_models", "unet"),
    "clip": ("text_encoders", "clip"),
    "vae": ("vae",),
    "audio_vae": ("vae",),
    "video_decoder": ("vae",),
}

HINT_RE: dict[str, tuple[str, ...]] = {
    "unet": ("fl2va", "h3", "minimax"),
    "unet_ref2va": ("ref2va", "h3", "minimax"),
    "clip": ("qwen", "minimax", "h3"),
    "vae": ("video", "h3", "minimax"),
    "audio_vae": ("audio", "h3", "minimax"),
    "video_decoder": ("lightvae", "video", "h3", "minimax"),
}


def defaults() -> dict[str, str]:
    return {
        "unet": DEFAULT_MODELS["unet"],
        "unet_ref2va": REF2VA_MODELS["unet"],
        "clip": DEFAULT_MODELS["clip"],
        "vae": DEFAULT_MODELS["vae"],
        "audio_vae": DEFAULT_MODELS["audio_vae"],
        "video_decoder": "",
    }


def factory_selection() -> dict[str, str]:
    """Empty slots mean the working MiniMax defaults: INT8, NVFP4, FP16 VAE."""
    return {k: "" for k in SLOT_KEYS}


def _list_dir(*rel: str) -> list[str]:
    names: set[str] = set()
    for r in rel:
        folder = MODELS_ROOT / r
        if not folder.is_dir():
            continue
        for p in folder.rglob('*'):
            if p.is_file() and p.suffix.lower() in (".safetensors", ".sft", ".ckpt", ".pt", ".pth", ".gguf"):
                names.add(p.relative_to(folder).as_posix())
    return sorted(names, key=str.lower)


def _rank(name: str, hints: tuple[str, ...]) -> tuple[int, str]:
    low = name.lower()
    for i, h in enumerate(hints):
        if h in low:
            return (i, low)
    return (len(hints) + 1, low)


def list_catalog() -> dict[str, Any]:
    out: dict[str, Any] = {"defaults": defaults(), "options": {}, "folders": {}}
    for key in SLOT_KEYS:
        folders = FOLDER_MAP[key]
        files = _list_dir(*folders)
        if key == 'video_decoder':
            files = [name for name in files if 'audio' not in name.lower()
                     and 'encoder' not in name.lower()
                     and any(h in name.lower() for h in ('minimax', 'h3', 'lightvae'))]
        hints = HINT_RE.get(key, ())
        files = sorted(files, key=lambda n: _rank(n, hints))
        out["options"][key] = files
        if key == "vae":
            out["options"][key].insert(0, AUTO_INT8_VAE)
        out["folders"][key] = list(folders)
    return out


def load() -> dict[str, str]:
    raw: dict[str, Any] = {}
    if SETTINGS_PATH.is_file():
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                raw = data
        except Exception:
            raw = {}
    cleaned: dict[str, str] = {}
    for k in SLOT_KEYS:
        v = str(raw.get(k) or "").strip()
        cleaned[k] = v
    return cleaned


def save(patch: dict[str, Any]) -> dict[str, str]:
    cur = load()
    for k in SLOT_KEYS:
        if k not in patch:
            continue
        v = patch.get(k)
        if v is None:
            cur[k] = ""
            continue
        s = str(v).strip()
        # Only keep filenames that exist (or empty = default)
        if not s:
            cur[k] = ""
            continue
        opts = set(_list_dir(*FOLDER_MAP[k]))
        cur[k] = s if s in opts or (k == "vae" and s == AUTO_INT8_VAE) else ""
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(
        json.dumps(cur, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return cur


def reset() -> dict[str, str]:
    empty = factory_selection()
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(
        json.dumps(empty, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return empty


def resolve(graph: str = "fl2va", overrides: Optional[dict[str, Any]] = None) -> dict[str, str]:
    """Return Comfy loader names for this graph (unet/clip/vae/audio_vae)."""
    g = (graph or "fl2va").strip().lower()
    base = dict(REF2VA_MODELS if g in ("ref2va", "ref", "face", "v2v", "face_continue", "audio_continue") else DEFAULT_MODELS)
    saved = load()
    if overrides:
        for k, v in overrides.items():
            if k in SLOT_KEYS and v:
                saved[k] = str(v).strip()

    if saved.get("clip"):
        base["clip"] = saved["clip"]
    if saved.get("vae") and saved["vae"] != AUTO_INT8_VAE:
        base["vae"] = saved["vae"]
    if saved.get("audio_vae"):
        base["audio_vae"] = saved["audio_vae"]
    if saved.get("video_decoder"):
        base["video_decoder"] = saved["video_decoder"]

    if g in ("ref2va", "ref", "face", "v2v", "face_continue", "audio_continue"):
        if saved.get("unet_ref2va"):
            base["unet"] = saved["unet_ref2va"]
    else:
        if saved.get("unet"):
            base["unet"] = saved["unet"]
    if saved.get("vae") == AUTO_INT8_VAE and "int8_convrot" in base["unet"].lower():
        if INT8_VIDEO_VAE in _list_dir("vae"):
            base["vae"] = INT8_VIDEO_VAE
    return base


def graph_for_mode(mode: Optional[str]) -> str:
    m = (mode or "t2v").strip().lower()
    if m in ("ref", "face", "v2v", "face_continue", "audio_continue"):
        return "ref2va"
    if m == "multishot":
        return "fl2va"
    return "fl2va"
