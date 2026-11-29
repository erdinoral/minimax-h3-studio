"""Studio update numbers for the player thank-you banner.

Each published update bumps `studio/update_manifest.json` → `number`.
Older installs fetch the remote manifest and show "Güncelleme var" when behind.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx

STUDIO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = STUDIO_ROOT / "update_manifest.json"
REMOTE_URL = (
    "https://raw.githubusercontent.com/erdinoral/minimax-h3-studio/main/studio/update_manifest.json"
)
CACHE_SEC = 900
_REMOTE_CACHE: dict[str, Any] = {"at": 0.0, "payload": None}


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"number": 0, "label_tr": "Güncelleme var", "label_en": "Update available"}
    if not isinstance(raw, dict):
        return {"number": 0, "label_tr": "Güncelleme var", "label_en": "Update available"}
    try:
        number = int(raw.get("number") or 0)
    except (TypeError, ValueError):
        number = 0
    return {
        "number": max(0, number),
        "label_tr": str(raw.get("label_tr") or "Güncelleme var").strip() or "Güncelleme var",
        "label_en": str(raw.get("label_en") or "Update available").strip() or "Update available",
        "notes": str(raw.get("notes") or "").strip(),
    }


def local_manifest() -> dict[str, Any]:
    return _read_manifest(MANIFEST_PATH)


def parse_remote_payload(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = raw.decode("utf-8")
        except Exception:
            return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return None
    if not isinstance(raw, dict):
        return None
    try:
        number = int(raw.get("number") or 0)
    except (TypeError, ValueError):
        return None
    if number < 1:
        return None
    return {
        "number": number,
        "label_tr": str(raw.get("label_tr") or "Güncelleme var").strip() or "Güncelleme var",
        "label_en": str(raw.get("label_en") or "Update available").strip() or "Update available",
        "notes": str(raw.get("notes") or "").strip(),
    }


async def fetch_remote_manifest(*, force: bool = False) -> dict[str, Any] | None:
    now = time.time()
    if (
        not force
        and _REMOTE_CACHE["payload"] is not None
        and _REMOTE_CACHE["at"]
        and now - float(_REMOTE_CACHE["at"]) < CACHE_SEC
    ):
        return dict(_REMOTE_CACHE["payload"])
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
            res = await client.get(REMOTE_URL)
            res.raise_for_status()
            payload = parse_remote_payload(res.text)
    except Exception:
        return dict(_REMOTE_CACHE["payload"]) if _REMOTE_CACHE["payload"] else None
    if payload:
        _REMOTE_CACHE["at"] = now
        _REMOTE_CACHE["payload"] = payload
    return payload


def compare(local: dict[str, Any], remote: dict[str, Any] | None) -> dict[str, Any]:
    local_n = int(local.get("number") or 0)
    remote_n = int((remote or {}).get("number") or 0)
    available = bool(remote and remote_n > local_n)
    return {
        "local_number": local_n,
        "latest_number": remote_n or local_n,
        "update_available": available,
        "label_tr": str((remote or local).get("label_tr") or "Güncelleme var"),
        "label_en": str((remote or local).get("label_en") or "Update available"),
    }


async def status(*, force: bool = False) -> dict[str, Any]:
    local = local_manifest()
    remote = await fetch_remote_manifest(force=force)
    info = compare(local, remote)
    return {
        **info,
        "local": local,
        "remote": remote,
        "remote_url": REMOTE_URL,
    }
