"""
ComfyUI boot shim for Pinokio on Windows.

tqdm progress bars write \\r to stderr; under redirected/non-TTY stderr that
raises OSError [Errno 22] and kills sampling mid-job. Force-disable tqdm
before main.py loads. Studio already tracks progress via its own API.
"""
from __future__ import annotations

import atexit
import gc
import importlib
import importlib.util
import runpy
import shutil
import sys
import time
from pathlib import Path

MANAGER_NAME = "ComfyUI-Manager"
MANAGER_DISABLED = "ComfyUI-Manager.disabled"


def _disable_tqdm() -> None:
    try:
        import tqdm.std as tqdm_std

        _orig_init = tqdm_std.tqdm.__init__

        def _init(self, *args, **kwargs):
            kwargs["disable"] = True
            return _orig_init(self, *args, **kwargs)

        tqdm_std.tqdm.__init__ = _init  # type: ignore[method-assign]
    except Exception:
        pass


def disable_manager_for_session(custom_nodes: Path) -> Path | None:
    """Skip ComfyUI-Manager for this Studio start without deleting it.

    Comfy ignores folders whose path ends with ``.disabled``. Pinokio Update/sync
    still use the live folder name, so the rename is restored on process exit.
    Returns the disabled path that should be restored, or None.
    """
    custom_nodes = Path(custom_nodes)
    active = custom_nodes / MANAGER_NAME
    disabled = custom_nodes / MANAGER_DISABLED
    if not custom_nodes.is_dir():
        return None
    if disabled.is_dir() and not active.exists():
        # Previous crash left Manager skipped; keep it skipped this session
        # and restore on exit so Update/sync paths keep working.
        return disabled
    if not active.is_dir():
        return None
    if disabled.exists():
        print("[H3] ComfyUI-Manager.disabled already present; leaving Manager active",
              file=sys.stderr, flush=True)
        return None
    active.rename(disabled)
    print("[H3] ComfyUI-Manager skipped for Studio start (faster boot)", flush=True)
    return disabled


def restore_manager(disabled_path: Path | None) -> None:
    """Put ComfyUI-Manager back under its Update/sync path."""
    if disabled_path is None:
        return
    disabled_path = Path(disabled_path)
    if not disabled_path.is_dir():
        return
    active = disabled_path.parent / MANAGER_NAME
    if active.exists():
        return
    try:
        disabled_path.rename(active)
        print("[H3] ComfyUI-Manager restored after session", flush=True)
    except OSError as exc:
        print(f"[H3] could not restore ComfyUI-Manager: {exc}", file=sys.stderr, flush=True)


def prefer_comfy_server(app_dir: Path) -> None:
    """Make ``import server`` resolve to ComfyUI's PromptServer module.

    Launchers put the repo root (and historically Studio) on ``sys.path``. An empty
    or Studio ``server.py`` there shadows ``app/server.py`` and crashes Start with
    ``module 'server' has no attribute 'PromptServer'``. Keep ``app`` first and drop
    any cached wrong module. Do not put Studio on ``sys.path`` during Comfy boot.
    """
    app_dir = Path(app_dir).resolve()
    app_s = str(app_dir)
    while app_s in sys.path:
        sys.path.remove(app_s)
    sys.path.insert(0, app_s)

    cached = sys.modules.get("server")
    if cached is None:
        return
    origin = Path(getattr(cached, "__file__", "") or "").resolve()
    try:
        under_app = origin.is_relative_to(app_dir)
    except (OSError, ValueError):
        under_app = False
    if under_app and hasattr(cached, "PromptServer"):
        return
    del sys.modules["server"]


def load_accelerator_setup(studio_lib: Path):
    """Load accelerator helpers by file path so Studio stays off ``sys.path``."""
    path = Path(studio_lib) / "accelerator_setup.py"
    spec = importlib.util.spec_from_file_location("h3_accelerator_setup", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load accelerator setup from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_WEIGHT_READ_ERRORS = (
    "hostbuf_file_reader_read failed",
    "HostBuffer.read_file_slice failed",
)


def _retry_weight_read(call):
    """Retry one Comfy weight read when Windows drops it with a transient aimdo error."""
    for attempt in range(4):
        try:
            return call()
        except RuntimeError as exc:
            text = str(exc)
            if not any(marker in text for marker in _WEIGHT_READ_ERRORS) or attempt == 3:
                raise
            print(f"[H3] weight read retry {attempt + 1}/3 after {text}", flush=True)
            time.sleep(0.4 * (attempt + 1))
            gc.collect()
    return None


def _wrap_weight_reads(host_buffer) -> bool:
    """Retry the two aimdo read entry points. host_buffer must already see a live lib."""
    read_file = host_buffer.read_file_to_device
    if not getattr(read_file, "_h3_weight_read_retry", False):
        def read_file_to_device(*args, **kwargs):
            return _retry_weight_read(lambda: read_file(*args, **kwargs))

        read_file_to_device._h3_weight_read_retry = True
        host_buffer.read_file_to_device = read_file_to_device

    read_slice = host_buffer.HostBuffer.read_file_slice
    if not getattr(read_slice, "_h3_weight_read_retry", False):
        def read_file_slice(self, *args, **kwargs):
            return _retry_weight_read(lambda: read_slice(self, *args, **kwargs))

        read_file_slice._h3_weight_read_retry = True
        host_buffer.HostBuffer.read_file_slice = read_file_slice
    print("[H3] weight read retry installed", flush=True)
    return True


def _ensure_live_host_buffer():
    """Return host_buffer bound to the native library loaded by aimdo init.

    ``host_buffer`` copies ``control.lib`` at import time. An import before
    ``control.init`` leaves that copy as None, and HostBuffer then crashes
    with ``'NoneType' object has no attribute 'hostbuf_allocate'``.
    """
    import comfy_aimdo.control as control

    live = getattr(control, "lib", None)
    if live is None:
        return None
    try:
        import comfy_aimdo.host_buffer as host_buffer
    except Exception as exc:
        print(f"[H3] weight read retry skipped: {exc}", file=sys.stderr, flush=True)
        return None
    if getattr(host_buffer, "lib", None) is not None:
        return host_buffer
    spec = getattr(host_buffer, "__spec__", None)
    if spec is not None and getattr(spec, "loader", None) is not None:
        host_buffer = importlib.reload(host_buffer)
    else:
        host_buffer.lib = live
    if getattr(host_buffer, "lib", None) is None:
        print("[H3] weight read retry skipped: aimdo host buffer stayed unloaded",
              file=sys.stderr, flush=True)
        return None
    print("[H3] aimdo host buffer rebound after init", flush=True)
    return host_buffer


def _install_weight_read_retry_after_aimdo() -> bool:
    """Wrap aimdo reads only after the native library is live."""
    host_buffer = _ensure_live_host_buffer()
    if host_buffer is None:
        print("[H3] weight read retry skipped: aimdo library is not loaded",
              file=sys.stderr, flush=True)
        return False
    return _wrap_weight_reads(host_buffer)


def install_weight_read_retry() -> bool:
    """Wrap aimdo reads after Comfy loads the native library. Survives Comfy git pull."""
    try:
        import comfy_aimdo.control as control
    except Exception as exc:
        print(f"[H3] weight read retry skipped: {exc}", file=sys.stderr, flush=True)
        return False

    if getattr(control.init, "_h3_weight_read_retry", False):
        return True

    original_init = control.init

    def init(*args, **kwargs):
        ok = original_init(*args, **kwargs)
        if ok:
            _install_weight_read_retry_after_aimdo()
        return ok

    init._h3_weight_read_retry = True
    control.init = init
    loaded = sys.modules.get("comfy_aimdo.host_buffer")
    if loaded is not None and getattr(loaded, "lib", None) is not None:
        return _wrap_weight_reads(loaded)
    return True


def main() -> None:
    root = Path(__file__).resolve().parent
    app_dir = root / "app"
    # Ship Studio-owned Comfy nodes; no external node/core patch.
    for pack in ("h3_studio_render_control", "h3_soundtrack"):
        source = root / "studio" / "comfy_nodes" / pack
        if not source.is_dir():
            continue
        destination = app_dir / "custom_nodes" / pack
        destination.mkdir(parents=True, exist_ok=True)
        for module in source.glob("*.py"):
            shutil.copy2(module, destination / module.name)
    # Manager is for Comfy's own UI installs; Studio uses Pinokio Update.
    # Skipping it removes ~5s+ prestartup and network fetches on every Start.
    manager_disabled = disable_manager_for_session(app_dir / "custom_nodes")
    atexit.register(restore_manager, manager_disabled)
    prefer_comfy_server(app_dir)
    install_weight_read_retry()
    sys.argv[0] = str(app_dir / "main.py")
    # Sage and Spectrum default on. Download them before ComfyUI scans custom nodes
    # and before the Sage flag is decided. A failed download still starts ComfyUI.
    try:
        accel = load_accelerator_setup(root / "studio" / "lib")
        accel.ensure_default_accelerators(app_dir)
    except Exception as exc:
        print(f"[H3] accelerator setup skipped: {exc}", file=sys.stderr, flush=True)
    # torch.js installs SageAttention 2 only where it has kernels (RTX 20 and newer);
    # ComfyUI exits at startup if the flag is passed without the package.
    if importlib.util.find_spec("sageattention") and "--use-sage-attention" not in sys.argv:
        sys.argv.append("--use-sage-attention")
    _disable_tqdm()
    # Re-assert after accelerator / imports in case anything poisoned ``server``.
    prefer_comfy_server(app_dir)
    runpy.run_path(str(app_dir / "main.py"), run_name="__main__")


if __name__ == "__main__":
    main()
