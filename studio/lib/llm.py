"""Multi-provider LLM client for H3 Director.

Providers: embedded | ollama | lmstudio | llamacpp | openai | nvidia | gemini | grok | claude
API keys live in studio/data/llm_settings.json (gitignored).
A saved local provider never falls through to a cloud provider.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

import httpx

from lib.ollama import OllamaClient, OLLAMA_URL

PROVIDERS = (
    "embedded",
    "ollama",
    "lmstudio",
    "llamacpp",
    "openai",
    "nvidia",
    "gemini",
    "grok",
    "claude",
)
LOCAL_COMPAT_PROVIDERS = ("lmstudio", "llamacpp")
LMSTUDIO_DEFAULT_URL = "http://127.0.0.1:1234/v1"
LLAMACPP_DEFAULT_URL = "http://127.0.0.1:8080/v1"
NVIDIA_API_BASE = "https://integrate.api.nvidia.com/v1"

# Prefer current AI Studio models — gemini-2.5-* is closed to many new keys (404).
GEMINI_MODELS = (
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
)
GEMINI_MODEL_ALIASES = {
    "gemini-2.5-flash": "gemini-3.6-flash",
    "gemini-2.5-flash-lite": "gemini-3.1-flash-lite",
    "gemini-2.0-flash": "gemini-3.6-flash",
    "gemini-2.0-flash-lite": "gemini-3.1-flash-lite",
    "gemini-1.5-flash": "gemini-3.6-flash",
    "gemini-1.5-pro": "gemini-3.5-flash",
}
GROK_MODELS = (
    "grok-3-mini",
    "grok-3",
    "grok-2-latest",
)
OPENAI_MODELS = (
    "gpt-4o-mini",
    "gpt-4o",
    "gpt-4.1-mini",
    "gpt-4.1",
    "o4-mini",
)
NVIDIA_MODELS = (
    "minimaxai/minimax-m3",
    "meta/llama-3.3-70b-instruct",
    "meta/llama-3.1-70b-instruct",
    "meta/llama-3.1-8b-instruct",
    "google/gemma-2-9b-it",
    "mistralai/mistral-nemo-12b-instruct",
    "nvidia/nemotron-4-340b-instruct",
)
CLAUDE_MODELS = (
    "claude-sonnet-4-20250514",
    "claude-3-5-haiku-latest",
    "claude-3-5-sonnet-latest",
    "claude-opus-4-20250514",
)

KEY_FIELDS = (
    "openai_api_key",
    "nvidia_api_key",
    "gemini_api_key",
    "grok_api_key",
    "claude_api_key",
)


def _is_nvidia_key(key: str) -> bool:
    return (key or "").strip().lower().startswith("nvapi-")


def _migrate_provider_keys(cfg: dict[str, Any]) -> bool:
    """Move misplaced keys (e.g. nvapi in openai slot) to the right provider."""
    changed = False
    oa = (cfg.get("openai_api_key") or "").strip()
    nv = (cfg.get("nvidia_api_key") or "").strip()
    if oa and _is_nvidia_key(oa):
        if not nv:
            cfg["nvidia_api_key"] = oa
        cfg["openai_api_key"] = ""
        if (cfg.get("provider") or "").lower() == "openai":
            cfg["provider"] = "nvidia"
        changed = True
    prov = (cfg.get("provider") or "").lower()
    if prov == "openai" and not oa and nv:
        cfg["provider"] = "nvidia"
        changed = True
    return changed


DEFAULT_SETTINGS: dict[str, Any] = {
    "provider": "ollama",
    "ollama_base_url": "",
    "lmstudio_base_url": "",
    "llamacpp_base_url": "",
    "openai_api_key": "",
    "nvidia_api_key": "",
    "gemini_api_key": "",
    "grok_api_key": "",
    "claude_api_key": "",
    "ollama_model": "",
    "lmstudio_model": "",
    "llamacpp_model": "",
    "embedded_model": "qwen3-4b-q4_k_m",
    "embedded_device": "gpu",
    "embedded_wait": False,
    "openai_model": OPENAI_MODELS[0],
    "nvidia_model": NVIDIA_MODELS[0],
    "gemini_model": GEMINI_MODELS[0],
    "grok_model": GROK_MODELS[0],
    "claude_model": CLAUDE_MODELS[0],
}


def _normalize_openai_compat_base(url: str, default: str) -> str:
    raw = (url or "").strip() or default
    raw = raw.rstrip("/")
    if raw.endswith("/v1"):
        return raw
    return f"{raw}/v1"


def _mask(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "••••"
    return f"{k[:4]}…{k[-4:]}"


def _normalize_gemini_model(model: Optional[str]) -> str:
    name = (model or "").strip().replace("models/", "")
    if not name:
        return GEMINI_MODELS[0]
    return GEMINI_MODEL_ALIASES.get(name, name)


class LlmRouter:
    def __init__(self, settings_path: Path, ollama: Optional[OllamaClient] = None):
        self.settings_path = settings_path
        self.ollama = ollama or OllamaClient(OLLAMA_URL)
        self._settings = self.load()

    def load(self) -> dict[str, Any]:
        cfg = dict(DEFAULT_SETTINGS)
        env_map = {
            "openai_api_key": ("OPENAI_API_KEY",),
            "nvidia_api_key": ("NVIDIA_API_KEY", "NVAPI_API_KEY"),
            "gemini_api_key": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
            "grok_api_key": ("XAI_API_KEY", "GROK_API_KEY"),
            "claude_api_key": ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY"),
        }
        for field, envs in env_map.items():
            for e in envs:
                val = os.environ.get(e)
                if val:
                    cfg[field] = val
                    break
        migrated = False
        try:
            if self.settings_path.exists():
                raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    cfg.update({k: raw[k] for k in DEFAULT_SETTINGS if k in raw})
        except Exception:
            pass
        old_g = (cfg.get("gemini_model") or "").strip()
        new_g = _normalize_gemini_model(old_g)
        if new_g != old_g:
            cfg["gemini_model"] = new_g
            migrated = True
        if _migrate_provider_keys(cfg):
            migrated = True
        self._settings = cfg
        self._sync_ollama_url(cfg)
        if migrated:
            try:
                self.settings_path.parent.mkdir(parents=True, exist_ok=True)
                self.settings_path.write_text(
                    json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            except Exception:
                pass
        return cfg

    def _sync_ollama_url(self, cfg: dict[str, Any]) -> None:
        base = (cfg.get("ollama_base_url") or "").strip().rstrip("/")
        if base:
            self.ollama.base_url = base
        else:
            self.ollama.base_url = OLLAMA_URL

    def save(self, patch: dict[str, Any]) -> dict[str, Any]:
        cfg = self.load()
        for k, v in patch.items():
            if k not in DEFAULT_SETTINGS:
                continue
            if k in KEY_FIELDS and (
                v is None or str(v).strip() in ("", "••••", "keep", "__keep__")
            ):
                continue
            cfg[k] = v if not isinstance(v, str) else v.strip()
        provider = (cfg.get("provider") or "ollama").lower()
        if provider not in PROVIDERS:
            provider = "ollama"
        cfg["provider"] = provider
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self._settings = cfg
        self._sync_ollama_url(cfg)
        return cfg

    @property
    def settings(self) -> dict[str, Any]:
        return self._settings

    def public_settings(self) -> dict[str, Any]:
        cfg = self.load()
        return {
            "provider": cfg.get("provider") or "ollama",
            "providers": list(PROVIDERS),
            "ollama_base_url": cfg.get("ollama_base_url") or "",
            "lmstudio_base_url": cfg.get("lmstudio_base_url") or "",
            "llamacpp_base_url": cfg.get("llamacpp_base_url") or "",
            "ollama_model": cfg.get("ollama_model") or "",
            "lmstudio_model": cfg.get("lmstudio_model") or "",
            "llamacpp_model": cfg.get("llamacpp_model") or "",
            "embedded_model": cfg.get("embedded_model") or "qwen3-4b-q4_k_m",
            "embedded_device": cfg.get("embedded_device") or "gpu",
            "embedded_wait": bool(cfg.get("embedded_wait")),
            "openai_model": cfg.get("openai_model") or OPENAI_MODELS[0],
            "nvidia_model": cfg.get("nvidia_model") or NVIDIA_MODELS[0],
            "gemini_model": _normalize_gemini_model(cfg.get("gemini_model")),
            "grok_model": cfg.get("grok_model") or GROK_MODELS[0],
            "claude_model": cfg.get("claude_model") or CLAUDE_MODELS[0],
            "openai_api_key_set": bool((cfg.get("openai_api_key") or "").strip()),
            "nvidia_api_key_set": bool((cfg.get("nvidia_api_key") or "").strip()),
            "gemini_api_key_set": bool((cfg.get("gemini_api_key") or "").strip()),
            "grok_api_key_set": bool((cfg.get("grok_api_key") or "").strip()),
            "claude_api_key_set": bool((cfg.get("claude_api_key") or "").strip()),
            "openai_api_key_masked": _mask(cfg.get("openai_api_key") or ""),
            "nvidia_api_key_masked": _mask(cfg.get("nvidia_api_key") or ""),
            "gemini_api_key_masked": _mask(cfg.get("gemini_api_key") or ""),
            "grok_api_key_masked": _mask(cfg.get("grok_api_key") or ""),
            "claude_api_key_masked": _mask(cfg.get("claude_api_key") or ""),
            "openai_models": list(OPENAI_MODELS),
            "nvidia_models": list(NVIDIA_MODELS),
            "gemini_models": list(GEMINI_MODELS),
            "grok_models": list(GROK_MODELS),
            "claude_models": list(CLAUDE_MODELS),
        }

    def provider(self) -> str:
        return (self.load().get("provider") or "ollama").lower()

    async def healthy(self) -> bool:
        p = await self.probe()
        return bool(p.get("online"))

    async def probe(self) -> dict[str, Any]:
        cfg = self.load()
        provider = (cfg.get("provider") or "ollama").lower()
        if provider == "openai":
            return await self._probe_openai(cfg)
        if provider == "nvidia":
            return await self._probe_nvidia(cfg)
        if provider == "gemini":
            return await self._probe_gemini(cfg)
        if provider == "grok":
            return await self._probe_grok(cfg)
        if provider == "claude":
            return await self._probe_claude(cfg)
        if provider in LOCAL_COMPAT_PROVIDERS:
            return await self._probe_local_compat(cfg, provider)
        if provider == "embedded":
            return await self._probe_embedded(cfg)
        return await self._probe_ollama(cfg)

    async def list_models_for(
        self,
        provider: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
    ) -> dict[str, Any]:
        """List models for a provider without changing the saved active provider."""
        cfg = dict(self.load())
        provider = (provider or cfg.get("provider") or "ollama").lower()
        if provider not in PROVIDERS:
            provider = "ollama"
        extra = (base_url or "").strip()
        if extra:
            if provider == "ollama":
                cfg["ollama_base_url"] = extra
            elif provider == "lmstudio":
                cfg["lmstudio_base_url"] = extra
            elif provider == "llamacpp":
                cfg["llamacpp_base_url"] = extra

        static = {
            "openai": list(OPENAI_MODELS),
            "nvidia": list(NVIDIA_MODELS),
            "gemini": list(GEMINI_MODELS),
            "grok": list(GROK_MODELS),
            "claude": list(CLAUDE_MODELS),
        }
        preferred = {
            "openai": (cfg.get("openai_model") or OPENAI_MODELS[0]),
            "nvidia": (cfg.get("nvidia_model") or NVIDIA_MODELS[0]),
            "gemini": _normalize_gemini_model(cfg.get("gemini_model")),
            "grok": (cfg.get("grok_model") or GROK_MODELS[0]),
            "claude": (cfg.get("claude_model") or CLAUDE_MODELS[0]),
            "ollama": (cfg.get("ollama_model") or ""),
            "lmstudio": (cfg.get("lmstudio_model") or ""),
            "llamacpp": (cfg.get("llamacpp_model") or ""),
            "embedded": (cfg.get("embedded_model") or "qwen3-4b-q4_k_m"),
        }.get(provider, "")
        preferred = str(preferred or "").strip()

        if provider in static:
            models = list(static[provider])
            online = False
            detail = "catalog"
            try:
                key_field = {
                    "openai": "openai_api_key",
                    "nvidia": "nvidia_api_key",
                    "gemini": "gemini_api_key",
                    "grok": "grok_api_key",
                    "claude": "claude_api_key",
                }[provider]
                key = str(cfg.get(key_field) or "").strip()
                live: list[str] = []
                if key:
                    if provider == "openai":
                        live = await self._openai_list_models(key)
                    elif provider == "nvidia":
                        live = await self._nvidia_list_models(key)
                    elif provider == "gemini":
                        live = await self._gemini_list_models(key)
                    elif provider == "grok":
                        live = await self._grok_list_models(key)
                    elif provider == "claude":
                        live = list(CLAUDE_MODELS)
                if live:
                    models = live
                    online = True
                    detail = "ok"
                elif key:
                    detail = "api_key_set"
            except Exception as e:
                detail = str(e)[:160]
            if preferred and preferred not in models:
                models = [preferred] + [m for m in models if m != preferred]
            return {
                "ok": True,
                "provider": provider,
                "models": models,
                "preferred": preferred or (models[0] if models else ""),
                "online": online,
                "detail": detail,
            }

        if provider == "embedded":
            probe = await self._probe_embedded(cfg)
            models = list(probe.get("models") or [])
            picked = str(probe.get("default_model") or preferred or "").strip()
            return {
                "ok": True,
                "provider": provider,
                "models": models,
                "preferred": picked or (models[0] if models else ""),
                "online": bool(probe.get("online")),
                "detail": probe.get("detail") or ("ok" if models else "offline"),
            }

        prev_ollama = self.ollama.base_url
        try:
            if provider == "ollama":
                self._sync_ollama_url(cfg)
                probe = await self._probe_ollama(cfg)
            else:
                probe = await self._probe_local_compat(cfg, provider)
        finally:
            self.ollama.base_url = prev_ollama
        models = list(probe.get("models") or [])
        picked = str(probe.get("default_model") or preferred or "").strip()
        if picked and picked not in models:
            models = [picked] + models
        return {
            "ok": True,
            "provider": provider,
            "models": models,
            "preferred": picked or (models[0] if models else ""),
            "online": bool(probe.get("online")),
            "detail": probe.get("detail") or ("ok" if models else "offline"),
        }

    async def _probe_ollama(self, cfg: dict[str, Any]) -> dict[str, Any]:
        probe = await self.ollama.probe()
        models = list(probe.get("models") or [])
        default = self.ollama.pick_default_model(models) or cfg.get("ollama_model")
        return {
            "online": bool(probe.get("online")),
            "provider": "ollama",
            "models": models,
            "detail": probe.get("detail") or ("ok" if probe.get("online") else "offline"),
            "default_model": default,
            "ollama_url": self.ollama.base_url,
        }

    def _local_compat_base(self, cfg: dict[str, Any], provider: str) -> str:
        if provider == "lmstudio":
            return _normalize_openai_compat_base(
                str(cfg.get("lmstudio_base_url") or ""),
                LMSTUDIO_DEFAULT_URL,
            )
        return _normalize_openai_compat_base(
            str(cfg.get("llamacpp_base_url") or ""),
            LLAMACPP_DEFAULT_URL,
        )

    def _local_compat_key(self, provider: str) -> str:
        return "lm-studio" if provider == "lmstudio" else "local"

    async def _compat_list_models(self, base_url: str, key: str) -> list[str]:
        headers = {
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
        }
        async with httpx.AsyncClient(timeout=8.0) as c:
            r = await c.get(f"{base_url.rstrip('/')}/models", headers=headers)
            if r.status_code >= 400:
                raise RuntimeError(self._http_err(r, label="local"))
            data = r.json()
        out: list[str] = []
        for m in data.get("data") or []:
            if not isinstance(m, dict):
                continue
            mid = str(m.get("id") or "").strip()
            if mid:
                out.append(mid)
        return out

    async def _probe_local_compat(
        self, cfg: dict[str, Any], provider: str
    ) -> dict[str, Any]:
        base = self._local_compat_base(cfg, provider)
        key = self._local_compat_key(provider)
        saved = str(cfg.get(f"{provider}_model") or "").strip()
        try:
            models = await self._compat_list_models(base, key)
        except httpx.ConnectError:
            return {
                "online": False,
                "provider": provider,
                "models": [saved] if saved else [],
                "detail": "connect_refused",
                "default_model": saved,
                f"{provider}_url": base,
            }
        except httpx.TimeoutException:
            return {
                "online": False,
                "provider": provider,
                "models": [saved] if saved else [],
                "detail": "timeout",
                "default_model": saved,
                f"{provider}_url": base,
            }
        except Exception as e:
            return {
                "online": False,
                "provider": provider,
                "models": [saved] if saved else [],
                "detail": str(e)[:160] or "offline",
                "default_model": saved,
                f"{provider}_url": base,
            }
        picked = saved if saved and saved in models else (models[0] if models else saved)
        return {
            "online": bool(models),
            "provider": provider,
            "models": models,
            "detail": "ok" if models else "no models loaded",
            "default_model": picked,
            f"{provider}_url": base,
        }

    async def _probe_openai(self, cfg: dict[str, Any]) -> dict[str, Any]:
        key = (cfg.get("openai_api_key") or "").strip()
        default = cfg.get("openai_model") or OPENAI_MODELS[0]
        if not key:
            return {
                "online": False,
                "provider": "openai",
                "models": list(OPENAI_MODELS),
                "detail": "api_key_missing",
                "default_model": default,
            }
        try:
            models = await self._openai_list_models(key)
            if not models:
                models = list(OPENAI_MODELS)
            if default not in models:
                default = models[0]
            return {
                "online": True,
                "provider": "openai",
                "models": models,
                "detail": "ok",
                "default_model": default,
            }
        except Exception as e:
            return {
                "online": False,
                "provider": "openai",
                "models": list(OPENAI_MODELS),
                "detail": str(e)[:160],
                "default_model": default,
            }

    async def _probe_nvidia(self, cfg: dict[str, Any]) -> dict[str, Any]:
        key = (cfg.get("nvidia_api_key") or "").strip()
        default = (cfg.get("nvidia_model") or NVIDIA_MODELS[0]).strip()
        if not key:
            return {
                "online": False,
                "provider": "nvidia",
                "models": list(NVIDIA_MODELS),
                "detail": "api_key_missing",
                "default_model": default,
                "default_model_ok": False,
            }
        try:
            models = await self._nvidia_list_models(key)
            if not models:
                models = list(NVIDIA_MODELS)
            if default and default not in models:
                models = [default] + [m for m in models if m != default]
            default_ok = False
            default_err = ""
            any_ok = False
            # Fast probe: default once, then one lightweight fallback (avoid 8×45s hangs).
            ping_order = [default] if default else []
            for fb in ("meta/llama-3.1-8b-instruct", "google/gemma-2-9b-it"):
                if fb in models and fb not in ping_order:
                    ping_order.append(fb)
                    break
            for ping_model in ping_order[:2]:
                try:
                    await self._openai_compat_ping(
                        NVIDIA_API_BASE, key, ping_model, label="NVIDIA", timeout=12.0
                    )
                    any_ok = True
                    if ping_model == default:
                        default_ok = True
                        break
                except Exception as e:
                    err = str(e)[:200]
                    if ping_model == default:
                        default_err = err
                    continue

            if not any_ok:
                raise RuntimeError(default_err or "NVIDIA chat probe failed")

            detail = "ok"
            if not default_ok and default_err:
                detail = f"default_model_unavailable:{default_err}"

            return {
                "online": True,
                "provider": "nvidia",
                "models": models,
                "detail": detail,
                "default_model": default,
                "default_model_ok": default_ok,
            }
        except Exception as e:
            return {
                "online": False,
                "provider": "nvidia",
                "models": list(NVIDIA_MODELS),
                "detail": str(e)[:200],
                "default_model": default,
                "default_model_ok": False,
            }

    async def _probe_gemini(self, cfg: dict[str, Any]) -> dict[str, Any]:
        key = (cfg.get("gemini_api_key") or "").strip()
        default = _normalize_gemini_model(cfg.get("gemini_model"))
        if not key:
            return {
                "online": False,
                "provider": "gemini",
                "models": list(GEMINI_MODELS),
                "detail": "api_key_missing",
                "default_model": default,
            }
        try:
            models = await self._gemini_list_models(key)
            if not models:
                models = list(GEMINI_MODELS)
            if default and default not in models:
                models = [default] + [m for m in models if m != default]
            return {
                "online": True,
                "provider": "gemini",
                "models": models,
                "detail": "ok",
                "default_model": default,
            }
        except Exception as e:
            return {
                "online": False,
                "provider": "gemini",
                "models": list(GEMINI_MODELS),
                "detail": str(e)[:160],
                "default_model": default,
            }

    async def _probe_grok(self, cfg: dict[str, Any]) -> dict[str, Any]:
        key = (cfg.get("grok_api_key") or "").strip()
        default = cfg.get("grok_model") or GROK_MODELS[0]
        if not key:
            return {
                "online": False,
                "provider": "grok",
                "models": list(GROK_MODELS),
                "detail": "api_key_missing",
                "default_model": default,
            }
        try:
            models = await self._grok_list_models(key)
            if not models:
                models = list(GROK_MODELS)
            if default not in models:
                default = models[0]
            return {
                "online": True,
                "provider": "grok",
                "models": models,
                "detail": "ok",
                "default_model": default,
            }
        except Exception as e:
            return {
                "online": False,
                "provider": "grok",
                "models": list(GROK_MODELS),
                "detail": str(e)[:160],
                "default_model": default,
            }

    async def _probe_claude(self, cfg: dict[str, Any]) -> dict[str, Any]:
        key = (cfg.get("claude_api_key") or "").strip()
        default = cfg.get("claude_model") or CLAUDE_MODELS[0]
        if not key:
            return {
                "online": False,
                "provider": "claude",
                "models": list(CLAUDE_MODELS),
                "detail": "api_key_missing",
                "default_model": default,
            }
        # Anthropic has no cheap list-models for free keys — treat key presence + ping as online
        try:
            await self._claude_ping(key)
            return {
                "online": True,
                "provider": "claude",
                "models": list(CLAUDE_MODELS),
                "detail": "ok",
                "default_model": default,
            }
        except Exception as e:
            # Still offer models; key may work for chat even if ping fails
            err = str(e)[:160]
            online = "authentication" not in err.lower() and "invalid" not in err.lower()
            # If we got 401, offline offline; for 404 on models endpoint, still online
            if "401" in err or "403" in err or "api_key" in err.lower():
                online = False
            else:
                online = True
            return {
                "online": online,
                "provider": "claude",
                "models": list(CLAUDE_MODELS),
                "detail": "ok" if online else err,
                "default_model": default,
            }

    async def resolve_model(self, preferred: Optional[str] = None) -> str:
        cfg = self.load()
        provider = self.provider()
        if preferred and preferred.strip():
            return preferred.strip()
        if provider == "openai":
            return (cfg.get("openai_model") or OPENAI_MODELS[0]).strip()
        if provider == "nvidia":
            return (cfg.get("nvidia_model") or NVIDIA_MODELS[0]).strip()
        if provider == "gemini":
            return _normalize_gemini_model(cfg.get("gemini_model"))
        if provider == "grok":
            return (cfg.get("grok_model") or GROK_MODELS[0]).strip()
        if provider == "claude":
            return (cfg.get("claude_model") or CLAUDE_MODELS[0]).strip()
        if provider == "embedded":
            saved = (preferred or cfg.get("embedded_model") or "qwen3-4b-q4_k_m").strip()
            from lib.embedded_llm import EMBEDDED_CATALOG, embedded_llm

            if saved not in EMBEDDED_CATALOG:
                raise RuntimeError(f"Unknown embedded model id: {saved}")
            embedded_llm.device = str(cfg.get("embedded_device") or "gpu")
            embedded_llm.wait_for_gpu = bool(cfg.get("embedded_wait"))
            return saved
        if provider in LOCAL_COMPAT_PROVIDERS:
            saved = str(cfg.get(f"{provider}_model") or "").strip()
            if saved:
                return saved
            names = await self._compat_list_models(
                self._local_compat_base(cfg, provider),
                self._local_compat_key(provider),
            )
            if not names:
                raise RuntimeError(f"{provider}: no model loaded — load a model on the server")
            return names[0]
        if cfg.get("ollama_model"):
            return str(cfg["ollama_model"]).strip()
        names = await self.ollama.list_models()
        picked = self.ollama.pick_default_model(names)
        if not picked:
            raise RuntimeError("No model in Ollama")
        return picked

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.7,
        format_json: bool = False,
        keep_alive: str | int = "5m",
        think: bool = False,
        retries: int = 3,
        num_predict: int = 4096,
        on_progress=None,
    ) -> str:
        provider = self.provider()
        if on_progress:
            try:
                on_progress({"type": "status", "text": f"{provider} yanıt hazırlıyor…"})
            except Exception:
                pass
        if provider == "openai":
            return await self._openai_chat(
                model, messages, temperature=temperature, format_json=format_json,
                num_predict=num_predict, retries=retries,
            )
        if provider == "nvidia":
            return await self._nvidia_chat(
                model, messages, temperature=temperature, format_json=format_json,
                num_predict=num_predict, retries=retries,
            )
        if provider == "gemini":
            return await self._gemini_chat(
                model, messages, temperature=temperature, format_json=format_json,
                num_predict=num_predict, retries=retries, think=think,
                on_progress=on_progress,
            )
        if provider == "grok":
            return await self._grok_chat(
                model, messages, temperature=temperature, format_json=format_json,
                num_predict=num_predict, retries=retries,
            )
        if provider == "claude":
            return await self._claude_chat(
                model, messages, temperature=temperature, format_json=format_json,
                num_predict=num_predict, retries=retries,
            )
        if provider in LOCAL_COMPAT_PROVIDERS:
            return await self._local_compat_chat(
                model, messages, temperature=temperature, format_json=format_json,
                num_predict=num_predict, retries=retries,
            )
        if provider == "embedded":
            return await self._embedded_chat(
                model, messages, temperature=temperature, format_json=format_json,
                num_predict=num_predict,
            )
        return await self.ollama.chat(
            model, messages, temperature=temperature, format_json=format_json,
            keep_alive=keep_alive, think=think, retries=retries, num_predict=num_predict,
        )

    async def unload_for_production(self) -> list[str]:
        from lib.embedded_llm import embedded_llm
        from lib.llm_runtime import gpu_gate

        freed: list[str] = []
        gpu_gate.wait_llm_idle()
        if embedded_llm.loaded():
            freed.extend(embedded_llm.unload())
        if self.provider() == "ollama":
            freed.extend(await self.ollama.unload_all())
        return freed

    async def _probe_embedded(self, cfg: dict[str, Any]) -> dict[str, Any]:
        from lib.embedded_llm import embedded_llm

        embedded_llm.device = str(cfg.get("embedded_device") or "gpu")
        embedded_llm.wait_for_gpu = bool(cfg.get("embedded_wait"))
        return await embedded_llm.probe(cfg.get("embedded_model") or "qwen3-4b-q4_k_m")

    async def _embedded_chat(
        self, model, messages, *, temperature, format_json, num_predict
    ) -> str:
        from lib.embedded_llm import embedded_llm

        cfg = self.load()
        picked = (model or cfg.get("embedded_model") or "qwen3-4b-q4_k_m").strip()
        return await embedded_llm.chat(
            picked,
            messages,
            temperature=temperature,
            format_json=format_json,
            num_predict=num_predict,
            device=str(cfg.get("embedded_device") or "gpu"),
            wait_for_gpu=bool(cfg.get("embedded_wait")),
        )

    async def _local_compat_chat(
        self, model, messages, *, temperature, format_json, num_predict, retries
    ) -> str:
        cfg = self.load()
        provider = self.provider()
        base = self._local_compat_base(cfg, provider)
        key = self._local_compat_key(provider)
        picked = (model or cfg.get(f"{provider}_model") or "").strip()
        if not picked:
            names = await self._compat_list_models(base, key)
            picked = names[0] if names else ""
        if not picked:
            raise RuntimeError(f"{provider}: no model — load a model in LM Studio / llama.cpp")
        label = "LM Studio" if provider == "lmstudio" else "llama.cpp"
        try:
            return await self._openai_compat_chat(
                base_url=base,
                key=key,
                model=picked,
                messages=messages,
                temperature=temperature,
                format_json=format_json,
                num_predict=num_predict,
                retries=retries,
                label=label,
            )
        except RuntimeError:
            if not format_json:
                raise
            # Older llama.cpp / some LM Studio builds reject response_format.
            return await self._openai_compat_chat(
                base_url=base,
                key=key,
                model=picked,
                messages=messages,
                temperature=temperature,
                format_json=False,
                num_predict=num_predict,
                retries=retries,
                label=label,
            )

    # ── OpenAI ─────────────────────────────────────────────────────

    async def _openai_list_models(self, key: str) -> list[str]:
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {key}"},
            )
            if r.status_code >= 400:
                raise RuntimeError(self._http_err(r))
            data = r.json()
        out = []
        for m in data.get("data") or []:
            mid = m.get("id") or ""
            if mid.startswith(("gpt-", "o1", "o3", "o4")):
                out.append(mid)
        prefer = [n for n in OPENAI_MODELS if n in out]
        rest = sorted(n for n in out if n not in prefer)
        return prefer + rest or list(OPENAI_MODELS)

    async def _openai_chat(
        self, model, messages, *, temperature, format_json, num_predict, retries
    ) -> str:
        cfg = self.load()
        key = (cfg.get("openai_api_key") or "").strip()
        if not key:
            raise RuntimeError("No OpenAI API key — add it in Settings")
        return await self._openai_compat_chat(
            base_url="https://api.openai.com/v1",
            key=key,
            model=model or cfg.get("openai_model") or OPENAI_MODELS[0],
            messages=messages,
            temperature=temperature,
            format_json=format_json,
            num_predict=num_predict,
            retries=retries,
            label="OpenAI",
        )

    async def _openai_compat_ping(
        self,
        base_url: str,
        key: str,
        model: str,
        *,
        label: str = "LLM",
        timeout: float = 12.0,
    ) -> None:
        """Tiny chat call — list-models alone is not enough (NVIDIA keys may 403 on chat)."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 4,
            "temperature": 0,
            "stream": False,
        }
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers=headers,
                json=payload,
            )
            if r.status_code >= 400:
                raise RuntimeError(self._http_err(r, label=label))

    async def _nvidia_list_models(self, key: str) -> list[str]:
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.get(
                NVIDIA_API_BASE + "/models",
                headers={"Authorization": f"Bearer {key}"},
            )
            if r.status_code >= 400:
                raise RuntimeError(self._http_err(r))
            data = r.json()
        out = [m.get("id") for m in (data.get("data") or []) if m.get("id")]
        prefer = [n for n in NVIDIA_MODELS if n in out]
        rest = [n for n in out if n not in prefer]
        return prefer + rest or list(NVIDIA_MODELS)

    async def _nvidia_chat(
        self, model, messages, *, temperature, format_json, num_predict, retries
    ) -> str:
        cfg = self.load()
        key = (cfg.get("nvidia_api_key") or "").strip()
        if not key:
            raise RuntimeError("No NVIDIA API key — add an nvapi-… key in Settings")
        return await self._openai_compat_chat(
            base_url=NVIDIA_API_BASE,
            key=key,
            model=model or cfg.get("nvidia_model") or NVIDIA_MODELS[0],
            messages=messages,
            temperature=temperature,
            format_json=format_json,
            num_predict=num_predict,
            retries=retries,
            label="NVIDIA",
        )

    async def _openai_compat_chat(
        self,
        *,
        base_url: str,
        key: str,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        format_json: bool,
        num_predict: int,
        retries: int,
        label: str,
        extra_headers: Optional[dict[str, str]] = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": m.get("role") or "user", "content": m.get("content") or ""}
                for m in messages
                if m.get("content")
            ],
            "temperature": temperature,
            "max_tokens": max(512, min(int(num_predict), 8192)),
            "stream": False,
        }
        if format_json:
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            **(extra_headers or {}),
        }
        last_err: Exception | None = None
        for attempt in range(max(1, retries)):
            try:
                async with httpx.AsyncClient(timeout=180.0) as c:
                    r = await c.post(
                        f"{base_url.rstrip('/')}/chat/completions",
                        headers=headers,
                        json=payload,
                    )
                    if r.status_code >= 400:
                        raise RuntimeError(self._http_err(r, label=label))
                    data = r.json()
                choices = data.get("choices") or []
                if choices:
                    msg = choices[0].get("message") or {}
                    text = (msg.get("content") or "").strip()
                    if text:
                        return text
                last_err = RuntimeError(f"{label} empty reply")
            except Exception as e:
                last_err = e
            payload["temperature"] = max(0.2, temperature - 0.15 * (attempt + 1))
        raise RuntimeError(f"{label} chat failed: {last_err}")

    # ── Gemini ─────────────────────────────────────────────────────

    async def _gemini_list_models(self, key: str) -> list[str]:
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.get(url, params={"key": key})
            if r.status_code >= 400:
                raise RuntimeError(self._http_err(r))
            data = r.json()
        out: list[str] = []
        for m in data.get("models") or []:
            name = (m.get("name") or "").replace("models/", "")
            methods = m.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            low = name.lower()
            if "embed" in low or "image" in low or "tts" in low:
                continue
            if "gemini" in low:
                out.append(name)
        prefer = [n for n in GEMINI_MODELS if n in out]
        rest = [n for n in out if n not in prefer]
        return prefer + rest

    async def _gemini_chat(
        self,
        model,
        messages,
        *,
        temperature,
        format_json,
        num_predict,
        retries,
        think: bool = False,
        on_progress=None,
    ) -> str:
        cfg = self.load()
        key = (cfg.get("gemini_api_key") or "").strip()
        if not key:
            raise RuntimeError("No Gemini API key — add it in Settings")
        model = _normalize_gemini_model(model or cfg.get("gemini_model"))
        system_bits = [
            m["content"]
            for m in messages
            if m.get("role") == "system" and m.get("content")
        ]
        contents: list[dict[str, Any]] = []
        for m in messages:
            role = m.get("role") or "user"
            text = (m.get("content") or "").strip()
            if not text or role == "system":
                continue
            grole = "model" if role == "assistant" else "user"
            if contents and contents[-1]["role"] == grole:
                contents[-1]["parts"][0]["text"] += "\n\n" + text
            else:
                contents.append({"role": grole, "parts": [{"text": text}]})
        if not contents:
            contents = [{"role": "user", "parts": [{"text": "Merhaba"}]}]
        if contents[0]["role"] != "user":
            contents.insert(0, {"role": "user", "parts": [{"text": "(devam)"}]})

        # JSON / structured writes must NOT enable Gemini "thinking" — thoughts
        # eat the stream for minutes and often leave answer empty → endless retries.
        use_thoughts = bool(think) and not format_json
        gen_cfg: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max(512, min(int(num_predict), 8192)),
        }
        if use_thoughts:
            gen_cfg["thinkingConfig"] = {"includeThoughts": True}
        if format_json:
            gen_cfg["responseMimeType"] = "application/json"

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        if system_bits:
            payload["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_bits)}]
            }

        # Chat UI: allow model fallbacks. FAZ A/B JSON: stick to requested model
        # (+ one lite alt) so a hung/empty stream cannot walk the whole catalog.
        candidates: list[str] = []
        seed = (model,) if format_json else (model, *GEMINI_MODELS)
        if format_json and model != "gemini-3.1-flash-lite":
            seed = (model, "gemini-3.1-flash-lite")
        for m in seed:
            m = _normalize_gemini_model(m)
            if m and m not in candidates:
                candidates.append(m)

        def _prog(ev: dict[str, Any]) -> None:
            if not on_progress:
                return
            try:
                on_progress(ev)
            except Exception:
                pass

        # Structured calls: shorter stream budget so FAZ B can't wedgie for 3min/shot
        stream_timeout = 55.0 if format_json else (120.0 if use_thoughts else 90.0)

        last_err: Exception | None = None
        for cand in candidates:
            for attempt in range(max(1, retries)):
                try:
                    label = "JSON yazıyor" if format_json else "düşünüyor"
                    _prog({"type": "status", "text": f"Gemini · {cand} {label}…"})
                    text = await self._gemini_stream_once(
                        key,
                        cand,
                        payload,
                        on_progress=on_progress if use_thoughts else None,
                        timeout=stream_timeout,
                    )
                    if text:
                        if cand != model:
                            try:
                                self.save({"gemini_model": cand})
                            except Exception:
                                pass
                        return text
                    last_err = RuntimeError("Gemini returned an empty reply")
                except Exception as e:
                    last_err = e
                    msg = str(e).lower()
                    if "no longer available" in msg or "http 404" in msg:
                        break
                    # Some models reject thinkingConfig — retry without it once
                    if "thinking" in msg and "thinkingConfig" in payload.get(
                        "generationConfig", {}
                    ):
                        payload["generationConfig"].pop("thinkingConfig", None)
                        continue
                    if "timeout" in msg or "timed out" in msg:
                        # Don't burn remaining candidates on a soft hang — fail fast
                        if format_json:
                            raise RuntimeError(f"Gemini timeout ({cand}): {e}") from e
                    payload["generationConfig"]["temperature"] = max(
                        0.2, temperature - 0.15 * (attempt + 1)
                    )
        raise RuntimeError(f"Gemini chat failed: {last_err}")

    async def _gemini_stream_once(
        self,
        key: str,
        model: str,
        payload: dict[str, Any],
        *,
        on_progress=None,
        timeout: float = 180.0,
    ) -> str:
        """streamGenerateContent — emit thought deltas via on_progress, return answer text."""
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:streamGenerateContent"
        )
        answer_parts: list[str] = []
        thought_buf = ""
        async with httpx.AsyncClient(timeout=timeout) as c:
            async with c.stream(
                "POST",
                url,
                params={"key": key, "alt": "sse"},
                json=payload,
            ) as r:
                if r.status_code >= 400:
                    body = (await r.aread()).decode("utf-8", errors="replace")
                    raise RuntimeError(self._http_err_raw(r.status_code, body))
                async for line in r.aiter_lines():
                    if not line:
                        continue
                    if line.startswith("data:"):
                        raw = line[5:].strip()
                    elif line.startswith("{"):
                        raw = line.strip()
                    else:
                        continue
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        data = json.loads(raw)
                    except Exception:
                        continue
                    if data.get("error"):
                        raise RuntimeError(
                            data["error"].get("message")
                            or json.dumps(data["error"])[:200]
                        )
                    thought, answer = self._gemini_chunk_parts(data)
                    if thought:
                        thought_buf += thought
                        if on_progress:
                            try:
                                on_progress(
                                    {
                                        "type": "thinking",
                                        "text": thought,
                                        "full": thought_buf[-1200:],
                                    }
                                )
                            except Exception:
                                pass
                    if answer:
                        answer_parts.append(answer)
                        if on_progress:
                            try:
                                on_progress({"type": "answer", "text": answer})
                            except Exception:
                                pass
        text = "".join(answer_parts).strip()
        if text:
            return text
        # No answer parts — let caller retry / fallback (don't leak raw thoughts as reply)
        return ""

    @staticmethod
    def _http_err_raw(status: int, body: str) -> str:
        try:
            data = json.loads(body)
            msg = (data.get("error") or {}).get("message") or body
        except Exception:
            msg = body
        return f"http {status}: {str(msg)[:400]}"

    @staticmethod
    def _gemini_chunk_parts(data: dict[str, Any]) -> tuple[str, str]:
        thought = ""
        answer = ""
        for cand in data.get("candidates") or []:
            parts = ((cand.get("content") or {}).get("parts")) or []
            for p in parts:
                # Stream deltas may begin/end with whitespace or be a single space.
                # Stripping each delta merges words and can break exact asset names in JSON.
                t = p.get("text") or ""
                if not t:
                    continue
                if p.get("thought"):
                    thought += t
                else:
                    answer += t
        return thought, answer

    @staticmethod
    def _gemini_extract_text(data: dict[str, Any]) -> str:
        cands = data.get("candidates") or []
        if not cands:
            pf = data.get("promptFeedback") or {}
            br = pf.get("blockReason") or data.get("error", {}).get("message")
            if br:
                raise RuntimeError(f"Gemini blocked the request: {br}")
            return ""
        parts = ((cands[0].get("content") or {}).get("parts")) or []
        # Prefer non-thought parts (final answer); fall back to any text
        chunks = [p.get("text") for p in parts if p.get("text") and not p.get("thought")]
        if not chunks:
            chunks = [p.get("text") for p in parts if p.get("text")]
        return "\n".join(chunks).strip()

    # ── Grok ───────────────────────────────────────────────────────

    async def _grok_list_models(self, key: str) -> list[str]:
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.get(
                "https://api.x.ai/v1/models",
                headers={"Authorization": f"Bearer {key}"},
            )
            if r.status_code >= 400:
                raise RuntimeError(self._http_err(r))
            data = r.json()
        out = [m.get("id") for m in (data.get("data") or []) if m.get("id")]
        prefer = [n for n in GROK_MODELS if n in out]
        rest = [n for n in out if n not in prefer]
        return prefer + rest or list(GROK_MODELS)

    async def _grok_chat(
        self, model, messages, *, temperature, format_json, num_predict, retries
    ) -> str:
        cfg = self.load()
        key = (cfg.get("grok_api_key") or "").strip()
        if not key:
            raise RuntimeError("No Grok (xAI) API key — add it in Settings")
        return await self._openai_compat_chat(
            base_url="https://api.x.ai/v1",
            key=key,
            model=model or cfg.get("grok_model") or GROK_MODELS[0],
            messages=messages,
            temperature=temperature,
            format_json=format_json,
            num_predict=num_predict,
            retries=retries,
            label="Grok",
        )

    # ── Claude (Anthropic) ─────────────────────────────────────────

    async def _claude_ping(self, key: str) -> None:
        """Tiny messages call to validate key (1 token)."""
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": CLAUDE_MODELS[1],
                    "max_tokens": 8,
                    "messages": [{"role": "user", "content": "hi"}],
                },
            )
            if r.status_code in (401, 403):
                raise RuntimeError(self._http_err(r))
            # 400/429 still means key is recognized
            if r.status_code >= 500:
                raise RuntimeError(self._http_err(r))

    async def _claude_chat(
        self, model, messages, *, temperature, format_json, num_predict, retries
    ) -> str:
        cfg = self.load()
        key = (cfg.get("claude_api_key") or "").strip()
        if not key:
            raise RuntimeError("No Claude API key — add it in Settings")
        model = model or cfg.get("claude_model") or CLAUDE_MODELS[0]
        system = "\n\n".join(
            m["content"]
            for m in messages
            if m.get("role") == "system" and m.get("content")
        )
        contents = []
        for m in messages:
            role = m.get("role") or "user"
            text = (m.get("content") or "").strip()
            if not text or role == "system":
                continue
            crole = "assistant" if role == "assistant" else "user"
            if format_json and crole == "user" and m is messages[-1]:
                text += "\n\nRespond with valid JSON only."
            if contents and contents[-1]["role"] == crole:
                contents[-1]["content"] += "\n\n" + text
            else:
                contents.append({"role": crole, "content": text})
        if not contents:
            contents = [{"role": "user", "content": "Merhaba"}]
        if contents[0]["role"] != "user":
            contents.insert(0, {"role": "user", "content": "(devam)"})

        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": max(512, min(int(num_predict), 8192)),
            "temperature": temperature,
            "messages": contents,
        }
        if system:
            payload["system"] = system

        last_err: Exception | None = None
        for attempt in range(max(1, retries)):
            try:
                async with httpx.AsyncClient(timeout=180.0) as c:
                    r = await c.post(
                        "https://api.anthropic.com/v1/messages",
                        headers={
                            "x-api-key": key,
                            "anthropic-version": "2023-06-01",
                            "content-type": "application/json",
                        },
                        json=payload,
                    )
                    if r.status_code >= 400:
                        raise RuntimeError(self._http_err(r, label=label))
                    data = r.json()
                parts = data.get("content") or []
                text = "".join(
                    p.get("text", "") for p in parts if p.get("type") == "text"
                ).strip()
                if text:
                    return text
                last_err = RuntimeError("Claude returned an empty reply")
            except Exception as e:
                last_err = e
            payload["temperature"] = max(0.2, temperature - 0.15 * (attempt + 1))
        raise RuntimeError(f"Claude chat failed: {last_err}")

    @staticmethod
    def _http_err(r: httpx.Response, *, label: str = "") -> str:
        prefix = f"{label} " if label else ""
        try:
            data = r.json()
            err = data.get("error")
            if isinstance(err, dict):
                return f"{prefix}http {r.status_code}: {err.get('message') or err}"[:400]
            if isinstance(err, str):
                return f"{prefix}http {r.status_code}: {err}"[:400]
            # NVIDIA NIM: {"status":403,"title":"Forbidden","detail":"..."}
            if data.get("detail") and not err:
                title = data.get("title") or data.get("status") or r.status_code
                return f"{prefix}http {r.status_code}: {title} — {data.get('detail')}"[:400]
            return f"{prefix}http {r.status_code}: {str(data)[:300]}"
        except Exception:
            return f"{prefix}http {r.status_code}: {(r.text or '')[:300]}"
