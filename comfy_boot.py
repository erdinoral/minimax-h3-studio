"""
ComfyUI boot shim for Pinokio on Windows.

tqdm progress bars write \\r to stderr; under redirected/non-TTY stderr that
raises OSError [Errno 22] and kills sampling mid-job. Force-disable tqdm
before main.py loads. Studio already tracks progress via its own API.
"""
from __future__ import annotations

import importlib.util
import runpy
import shutil
import sys
from pathlib import Path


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


def main() -> None:
    app_dir = Path(__file__).resolve().parent / "app"
    # Ship our own small control node with Studio; no external node/core patch.
    source = app_dir.parent / 'studio' / 'comfy_nodes' / 'h3_studio_render_control'
    destination = app_dir / 'custom_nodes' / 'h3_studio_render_control'
    destination.mkdir(parents=True, exist_ok=True)
    for module in source.glob('*.py'):
        shutil.copy2(module, destination / module.name)
    sys.path.insert(0, str(app_dir.parent / "studio"))
    # ComfyUI's `import server` must resolve app/server.py, not Studio's API.
    sys.path.insert(0, str(app_dir))
    sys.argv[0] = str(app_dir / "main.py")
    # Sage and Spectrum default on. Download them before ComfyUI scans custom nodes
    # and before the Sage flag is decided. A failed download still starts ComfyUI.
    try:
        from lib.accelerator_setup import ensure_default_accelerators
        ensure_default_accelerators(app_dir)
    except Exception as exc:
        print(f"[H3] accelerator setup skipped: {exc}", file=sys.stderr, flush=True)
    # torch.js installs SageAttention 2 only where it has kernels (RTX 20 and newer);
    # ComfyUI exits at startup if the flag is passed without the package.
    if importlib.util.find_spec("sageattention") and "--use-sage-attention" not in sys.argv:
        sys.argv.append("--use-sage-attention")
    _disable_tqdm()
    runpy.run_path(str(app_dir / "main.py"), run_name="__main__")


if __name__ == "__main__":
    main()
