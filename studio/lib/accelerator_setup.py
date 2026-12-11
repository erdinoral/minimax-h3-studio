"""Download SageAttention and the Spectrum node when a start is missing them.

The switches default on. This only fills in the files. An explicit off stays off.
"""
from __future__ import annotations

import importlib.util
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

SPECTRUM_REPO = "https://github.com/xmarre/ComfyUI-Spectrum-MiniMax-H3.git"
SPECTRUM_REV = "7df883bb2361b7884ad789e97effd1dc37c8963a"
WIN_SAGE_WHEEL = (
    "https://github.com/woct0rdho/SageAttention/releases/download/v2.2.0-windows.post5/"
    "sageattention-2.2.0+cu130torch2.10.0andhigher.post5-cp310-abi3-win_amd64.whl"
)
LINUX_SAGE_WHEEL = (
    "https://github.com/Comfy-Org/wheels/releases/download/sageattention-latest/"
    "sageattention-2.2.0%2Bcu130torch2.10-cp310-cp310-manylinux_2_34_x86_64.manylinux_2_35_x86_64.whl"
)
ARM_SAGE_WHEEL = (
    "https://huggingface.co/cocktailpeanut/wheels/resolve/main/"
    "sageattention-2.2.0%2Bcu130torch2.10.0andhigher-cp310-abi3-linux_aarch64.whl"
)


def sm_number(compute_cap) -> int | None:
    text = str(compute_cap or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    major, _, minor = text.partition(".")
    if not major.isdigit():
        return None
    return int(major) * 10 + int(minor or "0")


def sage_wheel(system: str, machine: str, compute_cap, gpu_name: str) -> str | None:
    """Same wheel choice as torch.js. GTX 10/16 and non-NVIDIA stay without Sage."""
    sm = sm_number(compute_cap)
    name = gpu_name or ""
    if system == "Windows":
        if re.search(r"gtx\s*1[06]", name, re.I):
            return None
        if sm == 75 and re.search(r"rtx\s*20", name, re.I):
            return WIN_SAGE_WHEEL
        if sm in (86, 89, 90, 120):
            return WIN_SAGE_WHEEL
        return None
    if system == "Linux":
        if machine.lower() in ("aarch64", "arm64") and sm == 121:
            return ARM_SAGE_WHEEL
        if sm == 75 and re.search(r"rtx\s*20", name, re.I):
            return LINUX_SAGE_WHEEL
        if sm in (86, 89, 90, 120):
            return LINUX_SAGE_WHEEL
    return None


def parse_nvidia_smi(text: str) -> tuple[str, str | None]:
    line = next((row.strip() for row in text.splitlines() if row.strip()), "")
    if "," not in line:
        return "", None
    name, cap = line.rsplit(",", 1)
    return name.strip(), cap.strip() or None


def ensure_spectrum(custom_nodes: Path, run=subprocess.run) -> bool:
    """Clone the pinned Spectrum node. Returns True when this call downloaded it."""
    dest = custom_nodes / "ComfyUI-Spectrum-MiniMax-H3"
    if (dest / "__init__.py").is_file():
        return False
    if dest.exists():
        shutil.rmtree(dest)
    custom_nodes.mkdir(parents=True, exist_ok=True)
    print("[H3] Spectrum node is missing; downloading it.", flush=True)
    run(["git", "clone", SPECTRUM_REPO, str(dest)], check=True, timeout=180)
    run(["git", "-C", str(dest), "checkout", SPECTRUM_REV], check=True, timeout=60)
    return (dest / "__init__.py").is_file()


def ensure_sage(run=subprocess.run, gpu=None) -> bool:
    """Install the SageAttention wheel when this GPU has one and the package is absent."""
    if importlib.util.find_spec("sageattention"):
        return False
    if gpu is None:
        try:
            probed = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,compute_cap", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=10, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        name, cap = parse_nvidia_smi(probed.stdout or "")
    else:
        name, cap = gpu
    url = sage_wheel(platform.system(), platform.machine(), cap, name)
    if not url:
        return False
    print("[H3] SageAttention is missing; downloading it.", flush=True)
    if shutil.which("uv"):
        command = ["uv", "pip", "install", "--python", sys.executable, url, "--no-deps"]
    else:
        command = [sys.executable, "-m", "pip", "install", url, "--no-deps"]
    run(command, check=True, timeout=180)
    importlib.invalidate_caches()
    return True


def ensure_default_accelerators(app_dir: Path, run=subprocess.run, gpu=None) -> None:
    """Best-effort. A failed download must not stop ComfyUI from starting."""
    try:
        ensure_spectrum(app_dir / "custom_nodes", run)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[H3] Spectrum download skipped: {exc}", file=sys.stderr, flush=True)
    try:
        ensure_sage(run, gpu)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[H3] SageAttention download skipped: {exc}", file=sys.stderr, flush=True)
