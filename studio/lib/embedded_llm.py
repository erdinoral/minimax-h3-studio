"""Embedded GGUF director LLM — no Ollama / no cloud API.

Three hardware tiers aimed at ~2B / ~5B / ~9B (max ~9B class):
  light — Qwen3 1.7B Q4 (~1.1 GB) · ≈2B · CPU / 4 GB VRAM
  mid   — Qwen3 4B   Q4 (~2.5 GB) · ≈5B · 6–8 GB VRAM
  high  — Qwen3 8B   Q4 (~5.0 GB) · ≈9B · 8 GB+ VRAM

Downloads GGUF into the Studio data llm folder only after an explicit user action.
Chat never downloads. Unknown model ids never fall back to another file.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from .llm_runtime import GpuBusy, gpu_gate

STUDIO_ROOT = Path(__file__).resolve().parent.parent


def llm_dir() -> Path:
    data = (os.environ.get("H3_STUDIO_DATA") or "").strip()
    if data:
        return Path(data) / "llm"
    return STUDIO_ROOT / "data" / "llm"


LLM_DIR = llm_dir()

# Instruct-capable Qwen3 GGUFs — Q4_K_M sweet spot. No true public 2B/5B/9B;
# 1.7≈2, 4≈5, 8≈9. (Compressed 14B multi-file skipped — download/load pain.)
EMBEDDED_CATALOG: dict[str, dict[str, Any]] = {
    "qwen3-1.7b-q4_k_m": {
        "repo": "unsloth/Qwen3-1.7B-GGUF",
        "file": "Qwen3-1.7B-Q4_K_M.gguf",
        "label": "Light · Qwen3 1.7B Q4 (≈2B, ~1.1 GB)",
        "tier": "light",
        "params_b": 1.7,
        "params_kind": "total",
        "approx_gb": 1.1,
        "chat_format": "chatml",
        "no_think": True,
        "installable": True,
        "verified": True,
        "comparison_group": False,
    },
    "qwen3-4b-q4_k_m": {
        "repo": "Qwen/Qwen3-4B-GGUF",
        "file": "Qwen3-4B-Q4_K_M.gguf",
        "label": "Orta · Qwen3 4B Q4 (≈5B, ~2.5 GB)",
        "tier": "mid",
        "params_b": 4.0,
        "params_kind": "total",
        "approx_gb": 2.5,
        "chat_format": "chatml",
        "no_think": True,
        "installable": True,
        "verified": True,
        "comparison_group": True,
        "comparison_role": "standard",
    },
    "qwen3-8b-q4_k_m": {
        "repo": "Qwen/Qwen3-8B-GGUF",
        "file": "Qwen3-8B-Q4_K_M.gguf",
        "label": "Strong · Qwen3 8B Q4 (≈9B, ~5 GB)",
        "tier": "high",
        "params_b": 8.0,
        "params_kind": "total",
        "approx_gb": 5.0,
        "chat_format": "chatml",
        "no_think": True,
        "installable": True,
        "verified": True,
        "comparison_group": True,
        "comparison_role": "advanced",
    },
}

# Candidates are not an install list. They stay unverified until card, license,
# exact GGUF name, size, template, quantization, llama_cpp fit, and a real load
# are checked. Total parameters, not active parameters, stay at or under 9B.
CANDIDATE_MODELS: list[dict[str, Any]] = [
    {
        "id": "qwen3-4b-instruct-2507",
        "name": "Qwen3-4B-Instruct-2507",
        "family": "Qwen3",
        "params_b": 4.0,
        "params_kind": "total",
        "verified": False,
        "installable": False,
        "recommended_default": False,
        "reason": "Official card, license, exact GGUF filename, size, template, quantization, llama_cpp compatibility, and a real load are not verified.",
    },
    {
        "id": "qwen3.5-4b",
        "name": "Qwen3.5-4B",
        "family": "Qwen3.5",
        "params_b": 4.0,
        "params_kind": "total",
        "verified": False,
        "installable": False,
        "recommended_default": False,
        "reason": "Official card, license, exact GGUF filename, size, template, quantization, llama_cpp compatibility, and a real load are not verified.",
    },
    {
        "id": "qwen3.5-9b",
        "name": "Qwen3.5-9B",
        "family": "Qwen3.5",
        "params_b": 9.0,
        "params_kind": "total",
        "verified": False,
        "installable": False,
        "recommended_default": False,
        "reason": "Total parameter count is at the 9B cap. Card, license, GGUF file, template, and a real load are not verified.",
    },
    {
        "id": "gemma-4-e4b",
        "name": "Gemma 4 E4B",
        "family": "Gemma",
        "params_b": None,
        "params_kind": "total_unverified",
        "verified": False,
        "installable": False,
        "recommended_default": False,
        "reason": "E4B may describe an effective size. Total parameters, license, GGUF file, template, and a real load are not verified, so this stays off the install list.",
    },
]

COMPARISON_GROUP = ("qwen3-4b-q4_k_m", "qwen3-8b-q4_k_m")

LOCAL_TIERS: dict[str, dict[str, Any]] = {
    "light": {
        "id": "light",
        "label": "Light ≈2B",
        "hint": "Qwen3 1.7B · CPU / low VRAM (≈4 GB)",
        "embedded": "qwen3-1.7b-q4_k_m",
        "min_chars": 600,
        "n_ctx": 4096,
        "num_predict": 2048,
        "ollama_prefer": (
            "qwen3:1.7b",
            "qwen2.5:1.5b",
            "qwen3:4b",
            "qwen2.5:3b",
            "llama3.2:3b",
            "phi3:mini",
        ),
        "max_params_b": 2.5,
        "target_params_b": 1.7,
    },
    "mid": {
        "id": "mid",
        "label": "Orta ≈5B",
        "hint": "Qwen3 4B · mid-range GPU (≈6–8 GB VRAM)",
        "embedded": "qwen3-4b-q4_k_m",
        "min_chars": 750,
        "n_ctx": 6144,
        "num_predict": 3072,
        "ollama_prefer": (
            "qwen3:4b",
            "qwen3:4b-instruct",
            "qwen2.5:7b",
            "qwen3:8b",
            "qwen2.5:3b",
        ),
        "max_params_b": 5.5,
        "target_params_b": 4.0,
    },
    "high": {
        "id": "high",
        "label": "Strong ≈9B",
        "hint": "Qwen3 8B · better quality (≈8 GB+ VRAM) — nothing above 9B",
        "embedded": "qwen3-8b-q4_k_m",
        "min_chars": 900,
        "n_ctx": 8192,
        "num_predict": 4096,
        "ollama_prefer": (
            "qwen3:8b",
            "qwen2.5:7b",
            "qwen3:9b",
            "qwen2.5:9b",
            "llama3.1:8b",
        ),
        "max_params_b": 9.0,
        "target_params_b": 8.0,
    },
}

DEFAULT_LOCAL_TIER = "mid"
DEFAULT_EMBEDDED_MODEL = LOCAL_TIERS[DEFAULT_LOCAL_TIER]["embedded"]
MIN_READY_BYTES = 1_000_000
Downloader = Callable[[dict[str, Any], Path, Callable[[], bool], Callable[[dict[str, Any]], None]], Path]


class ModelError(RuntimeError):
    def __init__(self, message: str, *, code: str = "model_error"):
        super().__init__(message)
        self.code = code


def normalize_local_tier(tier: Optional[str]) -> str:
    t = (tier or DEFAULT_LOCAL_TIER).strip().lower()
    if t in ("light", "hafif", "low", "1.5b", "1.7b", "2b", "small"):
        return "light"
    if t in ("high", "guclu", "güçlü", "strong", "7b", "8b", "9b", "max"):
        return "high"
    if t in ("mid", "orta", "medium", "3b", "4b", "5b", "default"):
        return "mid"
    return DEFAULT_LOCAL_TIER if t not in LOCAL_TIERS else t


def tier_for_embedded_model(model_id: str) -> str:
    meta = EMBEDDED_CATALOG.get(model_id) or {}
    t = str(meta.get("tier") or "")
    return t if t in LOCAL_TIERS else DEFAULT_LOCAL_TIER


def embedded_id_for_tier(tier: str) -> str:
    t = normalize_local_tier(tier)
    return str(LOCAL_TIERS[t]["embedded"])


def min_chars_for_tier(tier: Optional[str]) -> int:
    t = normalize_local_tier(tier)
    return int(LOCAL_TIERS[t].get("min_chars") or 750)


def num_predict_for_tier(tier: Optional[str]) -> int:
    t = normalize_local_tier(tier)
    return int(LOCAL_TIERS[t].get("num_predict") or 3072)


def local_director_addendum(tier: Optional[str] = None) -> str:
    """Compact rules so small local models still produce usable director JSON / SCENE."""
    t = normalize_local_tier(tier)
    mc = min_chars_for_tier(t)
    common = (
        f"\n\n## LOCAL LLM · DIRECTOR ({t.upper()} · ≈2B/5B/9B class)\n"
        "Be concise but complete.\n"
        "- Reply with ONE JSON object when the brief is ready (ready:true).\n"
        "- No markdown fences unless wrapping that JSON.\n"
        f"- Each h3Prompt SCENE body ≥{mc} English characters; include camera, subject, action, light.\n"
        "- music_video + silentAudio=true: NO dialogue, NO singing, NO SFX, NO score — silent visual only.\n"
        "- Keep 1–2 characters with FIXED wardrobe; location stays consistent across shots.\n"
        "- Shot 1 standalone; shot 2+ start with Continue directly from the previous shot.\n"
    )
    if t == "light":
        return common + (
            "- Prefer outline first: shotOutline[] with title/beat/camera, then fill shots[] "
            "(expand step can write full SCENE).\n"
            "- Shorter logline/reply OK. Prioritize valid JSON structure over prose.\n"
            "- You are the DIRECTOR, not the analyst — never write 'as the analyst'.\n"
        )
    if t == "high":
        return common + (
            "- Aim for richer lighting, camera verbs, and beat-synced action per energy window.\n"
            "- Still stay under verbose chat — JSON brief is the product.\n"
        )
    return common + (
        "- If context is long, prioritize shotOutline + characters + first shots; expand fills the rest.\n"
    )


def local_music_analyst_addendum(tier: Optional[str] = None) -> str:
    """Rules for song-analysis turns — Analyst identity, not Director chat."""
    t = normalize_local_tier(tier)
    mc = min_chars_for_tier(t)
    common = (
        f"\n\n## LOCAL LLM · MUSIC ANALYST ({t.upper()} · ≈2B/5B/9B class)\n"
        "- Read energy windows + lyrics; plan shotOutline aligned to the song timeline.\n"
        "- Output ONE JSON FilmBrief (ready:true). User-facing `reply` as Analyst.\n"
        f"- Prefer solid shotOutline + characters[]; fill shots[] with SCENE ≥{mc} chars when possible.\n"
        "- silentAudio music_video: silent visual only — no lip-sync, no invented score/SFX.\n"
        "- Continuity: one wardrobe, one primary location; shot 2+ continue.\n"
        "- You are the ANALYST, not the director — never write 'as the director'; "
        "say you completed the song analysis.\n"
    )
    if t == "light":
        return common + (
            "- Context is tight: characters + full shotOutline first; partial shots OK "
            "(Director expand will write missing SCENE bodies).\n"
            "- JSON validity > long prose.\n"
        )
    if t == "high":
        return common + (
            "- Match energy=high windows with bigger camera/light moves; energy=low with intimate micro-action.\n"
            "- Still keep reply short; the brief is the deliverable.\n"
        )
    return common + (
        "- If the song is long, outline every window; write as many full shots as context allows.\n"
    )


def public_tiers() -> list[dict[str, Any]]:
    out = []
    for tid in ("light", "mid", "high"):
        meta = LOCAL_TIERS[tid]
        emb = meta["embedded"]
        cat = EMBEDDED_CATALOG.get(emb) or {}
        out.append(
            {
                "id": tid,
                "label": meta["label"],
                "hint": meta["hint"],
                "embedded_model": emb,
                "ollama_model": str((meta.get("ollama_prefer") or ("",))[0] or ""),
                "approx_gb": cat.get("approx_gb"),
                "params_b": cat.get("params_b"),
                "min_chars": meta.get("min_chars"),
            }
        )
    return out


def public_candidates() -> list[dict[str, Any]]:
    return [dict(item) for item in CANDIDATE_MODELS]


def _vram_gb() -> float:
    try:
        import torch

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            return float(props.total_memory) / (1024**3)
    except Exception:
        pass
    return 0.0


def _parse_params_b(name: str) -> Optional[float]:
    import re

    low = (name or "").lower()
    m = re.search(r"(?:[:\-_/]|^)(\d+(?:\.\d+)?)\s*b\b", low)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


def pick_ollama_for_tier(names: list[str], tier: str) -> Optional[str]:
    """Pick an installed Ollama model for tier; never above ~9B."""
    if not names:
        return None
    t = normalize_local_tier(tier)
    meta = LOCAL_TIERS[t]
    max_b = float(meta.get("max_params_b") or 9.0)
    prefer = tuple(meta.get("ollama_prefer") or ())

    def allowed(n: str) -> bool:
        pb = _parse_params_b(n)
        if pb is not None and pb > max_b + 0.05:
            return False
        low = n.lower()
        if any(x in low for x in ("14b", "32b", "70b", "72b", "405b")):
            return False
        return True

    pool = [n for n in names if allowed(n)]
    if not pool:
        pool = list(names)

    for p in prefer:
        if p in pool:
            return p
    for p in prefer:
        token = p.split(":")[0]
        for n in pool:
            if token in n.lower() and allowed(n):
                return n
    scored: list[tuple[float, str]] = []
    for n in pool:
        pb = _parse_params_b(n)
        if pb is None:
            scored.append((3.0, n))
        elif pb <= max_b:
            scored.append((pb, n))
    if not scored:
        return pool[0]
    scored.sort(key=lambda x: x[0])
    if t == "light":
        return scored[0][1]
    if t == "high":
        return scored[-1][1]
    target = float(meta.get("target_params_b") or 4.0)
    return min(scored, key=lambda x: abs(x[0] - target))[1]


def _looks_like_gguf(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(4) == b"GGUF"
    except OSError:
        return False


class EmbeddedLlm:
    def __init__(self, models_dir: Optional[Path] = None):
        self._models_dir = Path(models_dir) if models_dir else None
        self._llm = None
        self._loaded_id: str = ""
        self._loaded_device: str = ""
        self._lock = threading.Lock()
        self._download_lock = threading.Lock()
        self._download: dict[str, Any] = {"state": "idle"}
        self._cancel_download = threading.Event()
        self._downloader: Optional[Downloader] = None
        self.device = "gpu"
        self.wait_for_gpu = False

    @property
    def models_dir(self) -> Path:
        return Path(self._models_dir) if self._models_dir else llm_dir()

    @models_dir.setter
    def models_dir(self, value: Path) -> None:
        self._models_dir = Path(value)

    def set_downloader(self, downloader: Optional[Downloader]) -> None:
        self._downloader = downloader

    def model_ids(self) -> list[str]:
        return list(EMBEDDED_CATALOG.keys())

    def model_labels(self) -> dict[str, str]:
        return {k: v.get("label") or k for k, v in EMBEDDED_CATALOG.items()}

    def catalog_meta(self, model_id: str) -> dict[str, Any]:
        mid = (model_id or "").strip()
        if mid not in EMBEDDED_CATALOG:
            raise ModelError(f"Unknown embedded model id: {mid or '(empty)'}", code="unknown_model")
        return EMBEDDED_CATALOG[mid]

    def path_for(self, model_id: str) -> Path:
        meta = self.catalog_meta(model_id)
        return self.models_dir / str(meta["file"])

    def file_status(self, model_id: str) -> dict[str, Any]:
        meta = self.catalog_meta(model_id)
        path = self.models_dir / str(meta["file"])
        exists = path.is_file()
        size = path.stat().st_size if exists else 0
        corrupt = bool(exists and (size < MIN_READY_BYTES or not _looks_like_gguf(path)))
        ready = bool(exists and not corrupt)
        return {
            "id": model_id,
            "label": meta.get("label") or model_id,
            "file": meta.get("file"),
            "installed": ready,
            "missing": not exists,
            "corrupt": corrupt,
            "bytes": size,
            "approx_gb": meta.get("approx_gb"),
            "params_b": meta.get("params_b"),
            "params_kind": meta.get("params_kind") or "total",
            "chat_format": meta.get("chat_format"),
            "no_think": bool(meta.get("no_think")),
            "comparison_group": bool(meta.get("comparison_group")),
            "comparison_role": meta.get("comparison_role") or "",
            "installable": True,
        }

    def is_ready(self, model_id: Optional[str] = None) -> bool:
        mid = (model_id or DEFAULT_EMBEDDED_MODEL).strip() or DEFAULT_EMBEDDED_MODEL
        if mid not in EMBEDDED_CATALOG:
            return False
        return bool(self.file_status(mid)["installed"])

    def public_models(self) -> list[dict[str, Any]]:
        return [self.file_status(mid) for mid in self.model_ids()]

    def ensure_llama_cpp(self) -> None:
        if os.name == "nt":
            # PyTorch registers the bundled CUDA runtime DLLs on Windows.
            try:
                import torch
            except (ImportError, OSError):
                pass
        try:
            import llama_cpp  # noqa: F401
        except ImportError as e:
            raise ModelError(
                "llama-cpp-python is missing. The embedded director cannot load a GGUF until that dependency is present.",
                code="missing_dependency",
            ) from e

    def ensure_model(self, model_id: str) -> Path:
        """Return an installed file. Never downloads."""
        mid = (model_id or "").strip()
        status = self.file_status(mid)
        if status["missing"]:
            raise ModelError(
                f"Model {mid} is not installed. Download it from Settings.",
                code="missing_model",
            )
        if status["corrupt"]:
            raise ModelError(
                f"Model file for {mid} is incomplete or not a GGUF. Download it again.",
                code="corrupt_model",
            )
        return self.path_for(mid)

    def download_status(self) -> dict[str, Any]:
        with self._download_lock:
            return dict(self._download)

    def cancel_download(self) -> dict[str, Any]:
        self._cancel_download.set()
        with self._download_lock:
            if self._download.get("state") == "running":
                self._download["state"] = "cancelling"
            return dict(self._download)

    def start_download(self, model_id: str) -> dict[str, Any]:
        mid = (model_id or "").strip()
        if mid not in EMBEDDED_CATALOG:
            raise ModelError(f"Unknown embedded model id: {mid or '(empty)'}", code="unknown_model")
        if os.environ.get("H3_STUDIO_TEST") == "1" and self._downloader is None:
            raise ModelError("Test mode does not download models.", code="test_no_download")
        with self._download_lock:
            if self._download.get("state") in ("running", "cancelling"):
                raise ModelError("A model download is already running.", code="download_busy")
            self._cancel_download.clear()
            self._download = {
                "state": "running",
                "model_id": mid,
                "bytes": 0,
                "total": 0,
                "detail": "starting",
            }
        thread = threading.Thread(target=self._download_worker, args=(mid,), daemon=True)
        thread.start()
        return self.download_status()

    def _set_download(self, **fields: Any) -> None:
        with self._download_lock:
            self._download.update(fields)

    def _download_worker(self, model_id: str) -> None:
        try:
            path = self._download_now(model_id)
            self._set_download(state="done", detail="ok", path_name=path.name, bytes=path.stat().st_size)
        except ModelError as exc:
            state = "cancelled" if exc.code == "cancelled" else "error"
            self._set_download(state=state, detail=str(exc), code=exc.code)
        except Exception as exc:
            self._set_download(state="error", detail=str(exc)[:240], code="download_failed")

    def _download_now(self, model_id: str) -> Path:
        meta = self.catalog_meta(model_id)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        need = int(float(meta.get("approx_gb") or 1.0) * (1024**3) * 1.15)
        free = shutil.disk_usage(self.models_dir).free
        if free < need:
            raise ModelError(
                f"Not enough disk space for {model_id}. Need about {meta.get('approx_gb')} GB free.",
                code="disk_full",
            )
        dest = self.path_for(model_id)

        def cancelled() -> bool:
            return self._cancel_download.is_set()

        def progress(info: dict[str, Any]) -> None:
            self._set_download(
                bytes=int(info.get("bytes") or 0),
                total=int(info.get("total") or 0),
                detail=str(info.get("detail") or "downloading"),
            )

        if self._downloader is not None:
            return self._downloader(meta, dest, cancelled, progress)
        try:
            from huggingface_hub import hf_hub_download
        except ImportError as exc:
            raise ModelError(
                "huggingface_hub is missing. Install the studio dependencies before downloading.",
                code="missing_dependency",
            ) from exc
        if cancelled():
            raise ModelError("Download cancelled.", code="cancelled")
        try:
            path = hf_hub_download(
                repo_id=meta["repo"],
                filename=meta["file"],
                local_dir=str(self.models_dir),
            )
        except Exception as exc:
            text = str(exc).lower()
            if "connect" in text or "network" in text or "timed out" in text or "resolve" in text:
                raise ModelError(f"Network error while downloading {model_id}: {exc}", code="network") from exc
            raise ModelError(f"Download failed for {model_id}: {exc}", code="download_failed") from exc
        if cancelled():
            raise ModelError("Download cancelled.", code="cancelled")
        return Path(path)

    def _n_gpu_layers(self, model_id: str, device: str) -> int:
        if device == "cpu":
            return 0
        try:
            import torch

            if not torch.cuda.is_available():
                return 0
        except Exception:
            return 0
        vram = _vram_gb()
        meta = EMBEDDED_CATALOG.get(model_id) or {}
        need = float(meta.get("approx_gb") or 2.0)
        if vram < 3.5:
            return 0
        if vram < need + 1.5:
            return 8
        if vram < need + 3.0:
            return 20
        if vram < 10:
            return 28
        return -1  # Offload all layers, including the output layer.

    def _n_ctx(self, model_id: str) -> int:
        tier = tier_for_embedded_model(model_id)
        return int(LOCAL_TIERS.get(tier, {}).get("n_ctx") or 6144)

    def _load_locked(self, model_id: str, device: str):
        self.ensure_llama_cpp()
        from llama_cpp import Llama

        mid = (model_id or "").strip()
        path = self.ensure_model(mid)
        if self._llm is not None and self._loaded_id == mid and self._loaded_device == device:
            return self._llm
        self._unload_locked()
        meta = self.catalog_meta(mid)
        chat_fmt = str(meta.get("chat_format") or "chatml")
        self._llm = Llama(
            model_path=str(path),
            n_ctx=self._n_ctx(mid),
            n_gpu_layers=self._n_gpu_layers(mid, device),
            verbose=False,
            chat_format=chat_fmt,
        )
        self._loaded_id = mid
        self._loaded_device = device
        return self._llm

    def _unload_locked(self) -> list[str]:
        freed: list[str] = []
        if self._llm is not None:
            freed.append(self._loaded_id or "embedded")
            try:
                del self._llm
            except Exception:
                pass
            self._llm = None
            self._loaded_id = ""
            self._loaded_device = ""
            try:
                import gc

                gc.collect()
            except Exception:
                pass
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
        return freed

    def unload(self) -> list[str]:
        with self._lock:
            return self._unload_locked()

    def loaded(self) -> bool:
        return self._llm is not None

    def chat_sync(
        self,
        model_id: str,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.7,
        format_json: bool = False,
        num_predict: int = 4096,
        device: Optional[str] = None,
        wait_for_gpu: Optional[bool] = None,
    ) -> str:
        cleaned: list[dict[str, str]] = []
        for m in messages or []:
            role = str(m.get("role") or "user").strip().lower()
            if role not in ("system", "user", "assistant"):
                role = "user"
            content = str(m.get("content") or "").strip()
            if not content:
                continue
            cleaned.append({"role": role, "content": content})
        if not cleaned:
            raise RuntimeError("Empty message")
        mid = (model_id or DEFAULT_EMBEDDED_MODEL).strip()
        meta = self.catalog_meta(mid)
        if meta.get("no_think"):
            cleaned = list(cleaned)
            if cleaned and cleaned[0]["role"] == "system":
                cleaned[0] = {
                    "role": "system",
                    "content": cleaned[0]["content"] + "\n/no_think",
                }
            else:
                cleaned.insert(
                    0,
                    {
                        "role": "system",
                        "content": "You are a concise director assistant. /no_think",
                    },
                )
        grammar = None
        if format_json:
            self.ensure_llama_cpp()
            cleaned = list(cleaned)
            suffix = "Respond with valid JSON only. No markdown fences."
            if meta.get("no_think"):
                suffix += " /no_think"
            cleaned.append({"role": "user", "content": suffix})
            try:
                from llama_cpp import LlamaGrammar

                grammar = LlamaGrammar.from_string(
                    'root ::= object\n'
                    'object ::= "{" ws members? ws "}"\n'
                    'members ::= pair (ws "," ws pair)*\n'
                    'pair ::= string ws ":" ws value\n'
                    'value ::= string | number | object | array | "true" | "false" | "null"\n'
                    'array ::= "[" ws (value (ws "," ws value)*)? ws "]"\n'
                    'string ::= "\\"" ([^"\\\\] | "\\\\" .)* "\\""\n'
                    'number ::= "-"? [0-9]+ ("." [0-9]+)?\n'
                    'ws ::= [ \\t\\n\\r]*\n'
                )
            except Exception:
                grammar = None
        chosen = (device or self.device or "gpu").lower()
        wait = self.wait_for_gpu if wait_for_gpu is None else bool(wait_for_gpu)
        held = ""
        try:
            held = gpu_gate.acquire_llm(chosen, wait=wait)
            with self._lock:
                llm = self._load_locked(mid, held)
                tier = tier_for_embedded_model(mid)
                cap = 2048 if tier == "light" else 3072 if tier == "mid" else 4096
                kwargs = {
                    "messages": cleaned,
                    "temperature": float(temperature),
                    "max_tokens": max(256, min(int(num_predict or 1024), cap)),
                }
                if grammar is not None:
                    kwargs["grammar"] = grammar
                out = llm.create_chat_completion(**kwargs)
        except GpuBusy:
            raise
        finally:
            if held:
                gpu_gate.release_llm(held)
        try:
            text = (out["choices"][0]["message"]["content"] or "").strip()
        except Exception as e:
            raise RuntimeError(f"embedded LLM empty reply: {e}") from e
        if "<think>" in text.lower():
            raise RuntimeError("Model reply included thinking text.")
        return text

    async def chat(
        self,
        model_id: str,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.7,
        format_json: bool = False,
        num_predict: int = 4096,
        device: Optional[str] = None,
        wait_for_gpu: Optional[bool] = None,
    ) -> str:
        return await asyncio.to_thread(
            self.chat_sync,
            model_id,
            messages,
            temperature=temperature,
            format_json=format_json,
            num_predict=num_predict,
            device=device,
            wait_for_gpu=wait_for_gpu,
        )

    async def probe(self, model_id: Optional[str] = None) -> dict[str, Any]:
        mid = (model_id or DEFAULT_EMBEDDED_MODEL).strip() or DEFAULT_EMBEDDED_MODEL
        if mid not in EMBEDDED_CATALOG:
            return {
                "online": False,
                "provider": "embedded",
                "models": self.model_ids(),
                "detail": f"Unknown embedded model id: {mid}",
                "default_model": DEFAULT_EMBEDDED_MODEL,
                "code": "unknown_model",
            }
        try:
            self.ensure_llama_cpp()
        except Exception as e:
            return {
                "online": False,
                "provider": "embedded",
                "models": self.model_ids(),
                "detail": str(e)[:200],
                "default_model": mid,
                "code": "missing_dependency",
                "model_ready": self.is_ready(mid),
            }
        status = self.file_status(mid)
        ready = bool(status["installed"])
        detail = "ok" if ready else ("corrupt_model" if status["corrupt"] else "missing_model")
        return {
            "online": ready,
            "provider": "embedded",
            "models": self.model_ids(),
            "detail": detail,
            "default_model": mid,
            "model_ready": ready,
            "local_tier": tier_for_embedded_model(mid),
            "vram_gb": round(_vram_gb(), 1),
            "bytes": status["bytes"],
            "device": self.device,
            "loaded": self.loaded(),
        }

    def test_connection(self, model_id: Optional[str] = None) -> dict[str, Any]:
        mid = (model_id or DEFAULT_EMBEDDED_MODEL).strip() or DEFAULT_EMBEDDED_MODEL
        try:
            self.ensure_llama_cpp()
            self.ensure_model(mid)
        except ModelError as exc:
            return {"ok": False, "detail": str(exc), "code": exc.code, "model_id": mid}
        return {
            "ok": True,
            "detail": "installed file is present; load happens on the next director request",
            "model_id": mid,
            "bytes": self.file_status(mid)["bytes"],
            "device": self.device,
        }


embedded_llm = EmbeddedLlm()
