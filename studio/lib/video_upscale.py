"""Gallery clip upscale: RVE-style pixel restore/SR via Comfy spandrel nodes."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from lib import h3_models

RVE_MODELS = "https://github.com/TNTwise/real-video-enhancer-models/releases/download/models"

# Quality tiers for H3 outputs (already fairly clean generative video):
#   light  — faithful 2× only (OpenProteus Compact; made for HD live-action)
#   medium — encode cleanup then 2× (DeH264-SPAN is fast H.264 artifact fix)
#   full   — cleanup + denoise + 2× (DnCNN; DRUNet-class denoise without the heavy DRUNet weight)
QUALITIES = {
    "light": {
        "id": "light",
        "label_tr": "Hafif",
        "label_en": "Light",
        "note_tr": "Sadece 2× OpenProteus. Temiz H3 klipleri için hızlı ve doğal.",
        "note_en": "2× OpenProteus only. Fast and natural for clean H3 clips.",
        "models": ["openproteus"],
        "scale": 2,
    },
    "medium": {
        "id": "medium",
        "label_tr": "Orta",
        "label_en": "Medium",
        "note_tr": "DeH264-SPAN temizliği + 2× OpenProteus. MP4 sıkıştırma izlerini azaltır.",
        "note_en": "DeH264-SPAN cleanup + 2× OpenProteus. Reduces MP4 compression marks.",
        "models": ["deh264_span", "openproteus"],
        "scale": 2,
    },
    "full": {
        "id": "full",
        "label_tr": "Tam",
        "label_en": "Full",
        "note_tr": "DeH264-SPAN + DnCNN gürültü azaltma + 2× OpenProteus. En yavaş, en temiz.",
        "note_en": "DeH264-SPAN + DnCNN denoise + 2× OpenProteus. Slowest, cleanest.",
        "models": ["deh264_span", "dncnn", "openproteus"],
        "scale": 2,
    },
}

MODELS = {
    "openproteus": {
        "id": "openproteus",
        "file": "2x_OpenProteus_Compact_i2_70K.pth",
        "bytes": 2_400_000,
        "label_tr": "OpenProteus 2×",
        "label_en": "OpenProteus 2×",
        "note_tr": "Gerçekçi HD kaynak için 2× yükseltme (Compact).",
        "note_en": "Realistic 2× upscale for HD sources (Compact).",
        "url": f"{RVE_MODELS}/2x_OpenProteus_Compact_i2_70K.pth",
        "required_by": ("light", "medium", "full"),
    },
    "deh264_span": {
        "id": "deh264_span",
        "file": "1x_DeH264_SPAN.safetensors",
        "bytes": 10_400_000,
        "label_tr": "DeH264-SPAN",
        "label_en": "DeH264-SPAN",
        "note_tr": "1× H.264 sıkıştırma artefakt temizliği (hızlı).",
        "note_en": "1× H.264 compression cleanup (fast).",
        "url": f"{RVE_MODELS}/1x_DeH264_SPAN.safetensors",
        "required_by": ("medium", "full"),
    },
    "dncnn": {
        "id": "dncnn",
        "file": "dncnn_color_blind.pth",
        "bytes": 2_700_000,
        "label_tr": "DnCNN Denoise",
        "label_en": "DnCNN Denoise",
        "note_tr": "1× renkli gürültü azaltma (Tam kalite).",
        "note_en": "1× color denoise (Full quality).",
        "url": f"{RVE_MODELS}/dncnn_color_blind.pth",
        "required_by": ("full",),
    },
}


def models_dir() -> Path:
    return h3_models.MODELS_ROOT / "upscale_models"


def model_path(model_id: str) -> Path:
    return models_dir() / MODELS[model_id]["file"]


def is_installed(model_id: str) -> bool:
    path = model_path(model_id)
    return path.is_file() and path.stat().st_size > 1024


def quality_spec(quality: str) -> dict[str, Any]:
    key = str(quality or "light").strip().lower()
    if key in ("hafif", "light", "l"):
        return QUALITIES["light"]
    if key in ("orta", "medium", "med", "m"):
        return QUALITIES["medium"]
    if key in ("tam", "full", "f"):
        return QUALITIES["full"]
    raise ValueError("quality must be light, medium or full")


def missing_models(quality: str) -> list[str]:
    spec = quality_spec(quality)
    return [MODELS[mid]["file"] for mid in spec["models"] if not is_installed(mid)]


def catalog() -> dict[str, Any]:
    qualities = []
    for spec in QUALITIES.values():
        missing = [mid for mid in spec["models"] if not is_installed(mid)]
        qualities.append({
            **{k: spec[k] for k in ("id", "label_tr", "label_en", "note_tr", "note_en", "scale")},
            "models": list(spec["models"]),
            "pack_ids": [pack_id(mid) for mid in spec["models"]],
            "missing_pack_ids": [pack_id(mid) for mid in missing],
            "ready": not missing,
            "missing": [MODELS[mid]["file"] for mid in missing],
        })
    models = []
    for mid, spec in MODELS.items():
        path = model_path(mid)
        installed = is_installed(mid)
        models.append({
            "id": mid,
            "pack_id": pack_id(mid),
            "file": spec["file"],
            "label_tr": spec["label_tr"],
            "label_en": spec["label_en"],
            "note_tr": spec["note_tr"],
            "note_en": spec["note_en"],
            "bytes": path.stat().st_size if installed else spec["bytes"],
            "installed": installed,
            "required_by": list(spec["required_by"]),
        })
    return {"qualities": qualities, "models": models, "folder": str(models_dir())}


def pack_id(model_id: str) -> str:
    return f"upscale-{model_id}"


def download_packs() -> list[dict[str, Any]]:
    """Packs for Settings → Models downloads (group=upscale)."""
    packs = []
    for mid, spec in MODELS.items():
        packs.append({
            "id": pack_id(mid),
            "group": "upscale",
            "bytes": int(spec["bytes"]),
            "label": (spec["label_tr"], spec["label_en"]),
            "note": (spec["note_tr"], spec["note_en"]),
            "files": [("upscale_models", spec["file"], spec["url"])],
        })
    return packs


def build_graph(video_file: str, quality: str, filename_prefix: str) -> dict[str, Any]:
    """LoadVideo → restore/SR chain → CreateVideo (keep audio) → SaveVideo."""
    spec = quality_spec(quality)
    missing = missing_models(quality)
    if missing:
        raise FileNotFoundError("Missing upscale models: " + ", ".join(missing))

    g: dict[str, Any] = {
        "1": {"class_type": "LoadVideo", "inputs": {"file": video_file}},
        "2": {"class_type": "GetVideoComponents", "inputs": {"video": ["1", 0]}},
    }
    images = ["2", 0]
    nid = 10
    for mid in spec["models"]:
        loader = str(nid)
        apply = str(nid + 1)
        g[loader] = {
            "class_type": "UpscaleModelLoader",
            "inputs": {"model_name": MODELS[mid]["file"]},
        }
        g[apply] = {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": [loader, 0], "image": images},
        }
        images = [apply, 0]
        nid += 2
    g["90"] = {
        "class_type": "CreateVideo",
        "inputs": {
            "images": images,
            "audio": ["2", 1],
            "fps": ["2", 2],
        },
    }
    g["91"] = {
        "class_type": "SaveVideo",
        "inputs": {
            "video": ["90", 0],
            "filename_prefix": filename_prefix,
            "format": "auto",
            "codec": "auto",
        },
    }
    return g
