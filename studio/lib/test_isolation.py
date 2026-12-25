"""Preflight checks for an isolated Studio test process.

Call this before importing the server. A different port is not isolation:
data, gallery, Comfy input/output, temp files, and models must all resolve
inside the test root, and the Comfy URL must not be the live backend.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

STUDIO_ROOT = Path(__file__).resolve().parents[1]
LIVE_DATA = (STUDIO_ROOT / "data").resolve()
LIVE_APP = (STUDIO_ROOT.parent / "app").resolve()
LIVE_LOGS = (STUDIO_ROOT / "logs").resolve()


def _resolved(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def require_isolated_paths() -> dict[str, Path | str]:
    if os.environ.get("H3_STUDIO_TEST") != "1":
        raise RuntimeError("H3_STUDIO_TEST=1 is required before an isolated start")
    root_raw = os.environ.get("H3_STUDIO_ROOT") or ""
    if not root_raw:
        raise RuntimeError("H3_STUDIO_ROOT is required")
    root = _resolved(root_raw)
    required = {
        "data": "H3_STUDIO_DATA",
        "gallery": "H3_STUDIO_GALLERY",
        "input": "H3_COMFY_INPUT",
        "output": "H3_COMFY_OUTPUT",
        "tmp": "H3_STUDIO_TMP",
        "models": "H3_MODEL_ROOT",
        "logs": "H3_STUDIO_LOGS",
    }
    paths: dict[str, Path | str] = {"root": root}
    for key, env_name in required.items():
        raw = os.environ.get(env_name) or ""
        if not raw:
            raise RuntimeError(f"{env_name} is required")
        path = _resolved(raw)
        if not _inside(path, root):
            raise RuntimeError(f"{env_name} is outside the test root")
        if path == LIVE_DATA or _inside(path, LIVE_DATA) or _inside(LIVE_DATA, path):
            raise RuntimeError(f"{env_name} overlaps live Studio data")
        if path == LIVE_APP or _inside(path, LIVE_APP):
            raise RuntimeError(f"{env_name} overlaps the live Comfy app folder")
        if path == LIVE_LOGS or _inside(path, LIVE_LOGS):
            raise RuntimeError(f"{env_name} overlaps live Studio logs")
        paths[key] = path
    comfy = (os.environ.get("COMFY_URL") or "").strip()
    parsed = urlparse(comfy)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise RuntimeError("COMFY_URL must be a loopback test URL")
    if parsed.port in (None, 8188, 42003, 42000):
        raise RuntimeError("COMFY_URL must not use the live Comfy or Studio port")
    paths["comfy_url"] = comfy
    for path in paths.values():
        if isinstance(path, Path) and path != root:
            path.mkdir(parents=True, exist_ok=True)
    root.mkdir(parents=True, exist_ok=True)
    return paths


def test_mode() -> bool:
    return os.environ.get("H3_STUDIO_TEST") == "1"
