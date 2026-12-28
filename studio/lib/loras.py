"""Known H3 LoRAs + Comfy models/loras path helpers."""
from __future__ import annotations

import re
import json
import hashlib
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote, urlparse

# studio/ → launcher root → app/models/loras (Pinokio drive link)
import os

STUDIO_ROOT = Path(__file__).resolve().parent.parent
LORAS_DIR = (
    Path(os.environ["H3_MODEL_ROOT"]) / "loras"
    if os.environ.get("H3_STUDIO_TEST") == "1" and os.environ.get("H3_MODEL_ROOT")
    else STUDIO_ROOT.parent / "app" / "models" / "loras"
)

CATALOG: list[dict[str, Any]] = [{
  'id': 'erosmax-beta1-fl2v-4step',
  'label': '10Eros Max beta1 Turbo (4 step · 768p)',
  'file': 'minimax_h3_fl2v_turbo_4step_v1.0_768p_10ErosMax_beta1_pruned_compat_v001_T8.safetensors',
  'steps': 4,
  'sampler': 'er_sde',
  'scheduler': 'simple',
  'strength': 1.0,
  'graphs': ['fl2va'],
  'category': 'speed',
  'hint': '4 steps · 768p source · beta1 compatibility build; other bases experimental',
  'size_hint': '~1.82 GiB',
  'expected_bytes': 1956194370,
  'sha256': 'cba6e93a47da5fa4f70a3921c0fada66317113db864a71d5ff2cc58b112ceaf2',
  'validated_unet': '10Eros_Max_h3_fl2va_beta1_pruned.safetensors',
  'validated_unet_sha256': '315541d5dc82da7788091f82f30b67ea230491268fd31e7b148ac474f1d67eab',
  'url': 'https://huggingface.co/t8star/minimax_h3_turbo_4step_10ErosMax_test4_pruned_curveproj1025_T8/resolve/fcd42cc417a6490146331e851fa1ef7d62c12b72/minimax_h3_fl2v_turbo_4step_v1.0_768p_10ErosMax_beta1_pruned_compat_v001_T8.safetensors?download=true',
  'preset': True,
  'preserve_manual_steps': True,
  'experimental': True}, {'id': 'lightx2v-hybrid-r48',
  'label': 'LightX2V Hybrid r48 (8 step)',
  'file': 'lightx2v_hybrid-4to8step-Turbo_r48.safetensors',
  'steps': 8,
  'sampler': 'res_multistep',
  'scheduler': 'simple',
  'strength': 1.0,
  'graphs': ['fl2va', 'ref2va'],
  'category': 'speed',
  'hint': 'Hybrid H3 · 8 steps · experimental',
  'size_hint': '~944 MB',
  'url': 'https://huggingface.co/TenStrip/MinimaxH3-Turbo_Shenanigans/resolve/main/lightx2v_hybrid-4to8step-Turbo_r48.safetensors',
  'preset': True},
 {'id': 'lightx2v-fl2v-4step-v12',
  'label': 'LightX2V FL2V v1.2 (4 step)',
  'file': 'minimax_h3_fl2v_turbo_4step_v1.2_768p_comfyui_bf16.safetensors',
  'steps': 4,
  'sampler': 'er_sde',
  'scheduler': 'simple',
  'strength': 1.0,
  'graphs': ['fl2va'],
  'category': 'speed',
  'hint': '4 steps · automatic preset · fl2va',
  'size_hint': '~1.8 GB',
  'url': 'https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_fl2v_turbo_4step_v1.2_768p_comfyui_bf16.safetensors',
  'preset': True},
 {'id': 'lightx2v-fl2v-8step',
  'label': 'LightX2V FL2V v1.2 (8 step)',
  'file': 'minimax_h3_fl2v_turbo_8step_v1.2_768p_comfyui_bf16.safetensors',
  'steps': 8,
  'sampler': 'er_sde',
  'scheduler': 'simple',
  'strength': 1.0,
  'graphs': ['fl2va'],
  'category': 'speed',
  'hint': '8 steps · automatic preset · fl2va',
  'size_hint': '~2.0 GB',
  'expected_bytes': 2115772012,
  'url': 'https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_fl2v_turbo_8step_v1.2_768p_comfyui_bf16.safetensors',
  'preset': True},
 {'id': 'lightx2v-ref2v-4step',
  'label': 'LightX2V Ref2V (4 step)',
  'file': 'minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors',
  'steps': 4,
  'sampler': 'er_sde',
  'scheduler': 'simple',
  'strength': 1.0,
  'graphs': ['ref2va'],
  'category': 'speed',
  'hint': '4 steps · automatic preset · ref2va',
  'size_hint': '~1.8 GB',
  'url': 'https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors',
  'preset': True},
 {'id': 'pika-flex-fl2va',
  'label': 'Pika H3 Flex FL2VA (6 step)',
  'file': 'pika_h3_flex_fl2va_comfy_bf16.safetensors',
  'aliases': ['pika_h3_flex_fl2va_v1_bf16.safetensors'],
  'steps': 6,
  'sampler': 'lcm',
  'scheduler': 'simple',
  'strength': 1.0,
  'graphs': ['fl2va'],
  'category': 'speed',
  'hint': 'Official Pika · 6 steps · lcm · do not stack with other speed LoRAs',
  'size_hint': '~1.96 GB',
  'expected_bytes': 1956172176,
  'sha256': '68783e6447696ec365d13c0554941e070bee4cfea13c37da52498ec4f9a53f89',
  'url': 'https://huggingface.co/Pika-Labs/Pika-H3-Flex/resolve/ca45d99f9b1d1859ffb9dc1cd6bfaaa994257f56/comfy/loras/pika_h3_flex_fl2va_comfy_bf16.safetensors?download=true',
  'preset': True},
 {'id': 'pika-flex-ref2va',
  'label': 'Pika H3 Flex Ref2VA (6 step)',
  'file': 'pika_h3_flex_ref2va_comfy_bf16.safetensors',
  'aliases': ['pika_h3_flex_ref2va_v1_bf16.safetensors'],
  'steps': 6,
  'sampler': 'lcm',
  'scheduler': 'simple',
  'strength': 1.0,
  'graphs': ['ref2va'],
  'category': 'speed',
  'hint': 'Official Pika · 6 steps · lcm · do not stack with other speed LoRAs',
  'size_hint': '~1.96 GB',
  'expected_bytes': 1956172176,
  'sha256': 'e4d058fbd027377b925a0ee607b514ddd9037873fee3afa05d73b302e6f7f8e1',
  'url': 'https://huggingface.co/Pika-Labs/Pika-H3-Flex/resolve/ca45d99f9b1d1859ffb9dc1cd6bfaaa994257f56/comfy/loras/pika_h3_flex_ref2va_comfy_bf16.safetensors?download=true',
  'preset': True},
 {'id': 'hyperflow-8step',
  'label': 'HyperFlow (8 step · experimental)',
  'file': 'custom_node_hyperflow_8step_v1.0_comfyui_pruned.safetensors',
  'steps': 8,
  'sampler': 'euler',
  'scheduler': 'simple',
  'strength': 1.0,
  'graphs': ['fl2va', 'ref2va'],
  'category': 'speed',
  'hint': '8 steps · Euler + trained sigma grid · pruned model curve fit · experimental',
  'size_hint': '~3.9 GB',
  'url': 'https://huggingface.co/drbaph/Hyperflow-Comfyui/resolve/main/custom_node_hyperflow_8step_v1.0_comfyui_pruned.safetensors',
  'preset': True,
  'storage_folder': 'hyperflow',
  'engine_patch': 'hyperflow',
  'experimental': True}] + [
    {
        "id": "",
        "label": "None (default)",
        "file": "",
        "steps": 20,
        "sampler": "res_multistep",
        "scheduler": "simple",
        "strength": 1.0,
        "graphs": ["fl2va", "ref2va"],
        "hint": "20 steps · res_multistep",
        "url": "",
        "preset": True,
    },
    {
        "id": "lightx2v-turbo",
        "label": "LightX2V Turbo (4 step)",
        "file": "minimax_h3_fl2v_lightx2v_turbo_4step_v0.1_comfy.safetensors",
        "steps": 4,
        "sampler": "er_sde",
        "scheduler": "simple",
        "strength": 0.75,
        "graphs": ["fl2va"],
        "hint": "New video / first-last · 4 steps · strength 0.75 · not used for Ref/V2V",
        "size_hint": "~1.8 GB",
        "url": (
            "https://huggingface.co/Kijai/MiniMax-H3_comfy/resolve/main/"
            "loras/minimax_h3_fl2v_lightx2v_turbo_4step_v0.1_comfy.safetensors"
            "?download=true"
        ),
        "preset": True,
    },
    {
        "id": "turbo-6step",
        "label": "H3 Turbo 6-step EMA",
        "file": "minimax_h3_turbo_6step_ema_fl2va_pruned.safetensors",
        "steps": 6,
        "sampler": "er_sde",
        "scheduler": "simple",
        "strength": 0.8,
        "graphs": ["fl2va"],
        "hint": "6-step turbo · FL2VA · not used for Ref/face/V2V",
        "size_hint": "~0.8 GB",
        "url": (
            "https://huggingface.co/SanDiegoDude/H3-Turbo-6-Step-LoRA-Comfy/resolve/main/"
            "minimax_h3_turbo_6step_ema_fl2va_pruned.safetensors?download=true"
        ),
        "preset": True,
    },
    {
        "id": "turbo-v4",
        "label": "H3 Turbo v4 EMA",
        "file": "minimax_h3_turbo_v4_step600_ema.safetensors",
        "steps": None,
        "sampler": None,
        "scheduler": None,
        "strength": 0.8,
        "graphs": ["fl2va"],
        "hint": "Turbo · trained for 600 steps (not 4 steps) · FL2VA · set steps yourself",
        "size_hint": "~0.7 GB",
        "url": (
            "https://huggingface.co/larryvrh/MiniMax-H3-Turbo-Lora/resolve/main/"
            "minimax_h3_turbo_v4_step600_ema.safetensors?download=true"
        ),
        "preset": False,
    },
    {
        "id": "h3-realism-people",
        "label": "H3 Realism People",
        "file": "h3-realism-people-t2v-i2v-r2v.safetensors",
        "steps": None,
        "sampler": None,
        "scheduler": None,
        "strength": 0.8,
        "graphs": ["fl2va", "ref2va"],
        "hint": "Realistic people · T2V / I2V / Ref · steps/sampler unchanged",
        "size_hint": "~125 MB",
        "url": (
            "https://huggingface.co/fal/MiniMax-H3-Realism-People-LoRA/resolve/main/"
            "h3-realism-people-t2v-i2v-r2v.safetensors?download=true"
        ),
        "preset": False,
    },
    {
        "id": "cinematic-look",
        "label": "Cinematic Look (DY)",
        "file": "minimax_h3_cinematic_look_v01.safetensors",
        "aliases": [
            "Minimax H3真实电影质感V0.1（解决张量报错）.safetensors",
        ],
        "steps": None,
        "sampler": None,
        "scheduler": None,
        "strength": 0.7,
        "graphs": ["fl2va", "ref2va"],
        "hint": "Film texture · trigger DY · strength 0.7 (0.5 in motion)",
        "size_hint": "~148 MB",
        "trigger": "DY",
        "url": (
            "https://huggingface.co/Alex995647/loras-minimax-h3/resolve/main/"
            "minimax-h3-cinematic-look-no-tensor-errors/"
            "Minimax%20H3%E7%9C%9F%E5%AE%9E%E7%94%B5%E5%BD%B1%E8%B4%A8%E6%84%9F"
            "V0.1%EF%BC%88%E8%A7%A3%E5%86%B3%E5%BC%A0%E9%87%8F%E6%8A%A5%E9%94%99"
            "%EF%BC%89.safetensors?download=true"
        ),
        "preset": False,
    },
    {
        "id": "better-motion",
        "label": "Better Motion",
        "file": "mvmt_h3_lora_v1_500.safetensors",
        "steps": None,
        "sampler": None,
        "scheduler": None,
        "strength": 0.6,
        "graphs": ["fl2va", "ref2va"],
        "hint": "Motion quality · strength 0.4–0.8",
        "size_hint": "~296 MB",
        "url": (
            "https://huggingface.co/Alex995647/loras-minimax-h3/resolve/main/"
            "better-motion-ltx-minimax-h3/mvmt_h3_lora_v1_500.safetensors?download=true"
        ),
        "preset": False,
    },
    {
        "id": "spatial-physics",
        "label": "Spatial & Physics",
        "file": "wushu_spatial_physics_clean_3000_pruned.safetensors",
        "steps": None,
        "sampler": None,
        "scheduler": None,
        "strength": 0.85,
        "graphs": ["fl2va", "ref2va"],
        "hint": "Collision / gravity / objects · strength 0.8–1.0 · stacks with turbo",
        "size_hint": "~148 MB",
        "url": (
            "https://huggingface.co/Jojocodex/minimax-h3-spatial-physics-lora/resolve/main/"
            "wushu_spatial_physics_clean_3000_pruned.safetensors?download=true"
        ),
        "preset": False,
    },
    {
        "id": "licon-vbvr",
        "label": "Licon VBVR V2 (I2V consistency)",
        "file": "H3-Licon-VBVR-I2V-V2.safetensors",
        "aliases": ["H3-Licon-VBVR-I2V.safetensors"],
        "steps": None,
        "sampler": None,
        "scheduler": None,
        "strength": 1.0,
        "graphs": ["fl2va"],
        "category": "motion",
        "hint": "I2V / FL2VA · fewer duplicate objects and clipping · stacks with one speed LoRA",
        "size_hint": "~142 MB",
        "expected_bytes": 149233992,
        "sha256": "671d37fe3cdf3f18ff863c51b843627347991a9fde49c4ffbf93cbaf2e48ca24",
        "url": (
            "https://huggingface.co/LiconStudio/Minimax-H3-VBVR/resolve/"
            "a66990d2edd1dbb5861b0ef7be1ba7ab9d2529cb/"
            "H3-Licon-VBVR-I2V-V2.safetensors?download=true"
        ),
        "preset": False,
    },
    {
        "id": "ref2v-turbo-8step",
        "label": "Ref2V Turbo (8 step)",
        "file": "minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_resized_avg_rank_64_bf16.safetensors",
        "steps": 8,
        "sampler": "er_sde",
        "scheduler": "simple",
        "strength": 0.8,
        "graphs": ["ref2va"],
        "hint": "Ref/face 8-step turbo · not used for T2V · er_sde",
        "size_hint": "~933 MB",
        "url": (
            "https://huggingface.co/Alex995647/loras-minimax-h3/resolve/main/"
            "ref2v-turbo-8-step-v1-0-768p-rank-64/"
            "minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_resized_avg_rank_64_bf16"
            ".safetensors?download=true"
        ),
        "preset": True,
    },
    {
        "id": "photoreal-still",
        "label": "Photoreal still (ph0t0r34l)",
        "file": "h3_photoreal_ph0t0r34l_1024-step00003780.safetensors",
        "steps": None,
        "sampler": None,
        "scheduler": None,
        "strength": 1.0,
        "graphs": ["still"],
        "hint": "Character/location stills · not applied to the video queue · trigger ph0t0r34l",
        "size_hint": "~148 MB",
        "trigger": "ph0t0r34l",
        "url": (
            "https://huggingface.co/Alex995647/loras-minimax-h3/resolve/main/"
            "minimax-h3-photorealistic-image-generator-lora-workflow/"
            "h3_photoreal_ph0t0r34l_1024-step00003780.safetensors?download=true"
        ),
        "preset": False,
    },
]

CATALOG.extend(json.loads((Path(__file__).with_name("film_lora_catalog.json")).read_text(encoding="utf-8")))


def valid_safetensors(path: Path) -> bool:
    """Check the container and tensor bounds, including legitimate tiny sliders."""
    try:
        size = path.stat().st_size
        with path.open("rb") as stream:
            raw = stream.read(8)
            if len(raw) != 8:
                return False
            length = int.from_bytes(raw, "little")
            if not 2 <= length <= min(size - 8, 16 * 1024 * 1024):
                return False
            header = json.loads(stream.read(length))
        tensors = [v for k, v in header.items() if k != "__metadata__"]
        return bool(tensors) and all(isinstance(v, dict) and v.get("dtype") and
            isinstance(v.get("shape"), list) and isinstance(v.get("data_offsets"), list) and
            len(v["data_offsets"]) == 2 and 0 <= v["data_offsets"][0] <= v["data_offsets"][1] <= size - length - 8
            for v in tensors)
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def verify_download(path: Path, spec: dict) -> None:
    if not valid_safetensors(path):
        raise ValueError("Invalid safetensors file")
    if spec.get("expected_bytes") and path.stat().st_size != spec["expected_bytes"]:
        raise ValueError("LoRA download size mismatch")
    if spec.get("sha256"):
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest().lower() != spec["sha256"].lower():
            raise ValueError("LoRA SHA256 mismatch")


# Shared Comfy loras/ often has SDXL/Pony/Wan/Flux files. H3 cannot use them.
# ClipProj is a text-encoder MLP, not a video LoRA — LoraLoader would break.
_SKIP_LORA = re.compile(
    r"(sdxl|sd[_\- ]?xl|pony|flux|wan[\-_]?2|stable[\-_]?diffusion|clipproj|clip[_-]?proj)",
    re.I,
)


def is_h3_lora_name(filename: str) -> bool:
    name = Path(filename or "").name
    if not name or name.endswith(".part"):
        return False
    return _SKIP_LORA.search(name) is None


def disk_spec(filename: str, bytes_n: int = 0) -> dict[str, Any]:
    name = Path(filename).name
    low = name.lower()
    steps = None
    sampler = None
    scheduler = None
    preset = False
    graphs = ["fl2va", "ref2va"]
    hint = "Added from folder · steps/sampler unchanged · MiniMax H3 LoRAs only"
    if re.search(r"4[\-_]?step", low):
        steps, sampler, scheduler, preset = 4, "er_sde", "simple", True
        graphs = ["fl2va"]
        hint = "4-step turbo · FL2VA · not used for Ref/face/V2V"
    elif re.search(r"6[\-_]?step", low):
        steps, sampler, scheduler, preset = 6, "er_sde", "simple", True
        graphs = ["fl2va"]
        hint = "6-step turbo · FL2VA · not used for Ref/face/V2V"
    elif "fl2v" in low or "fl2va" in low:
        graphs = ["fl2va"]
        hint = "FL2VA LoRA · Yeni video / first-last"
    return {
        "id": f"file:{name}",
        "label": Path(name).stem,
        "file": name,
        "steps": steps,
        "sampler": sampler,
        "scheduler": scheduler,
        "strength": 0.8,
        "graphs": graphs,
        "hint": hint,
        "url": "",
        "preset": preset,
        "ready": True,
        "bytes": bytes_n,
        "downloadable": False,
        "size_hint": "",
    }


def candidates(spec: dict[str, Any]) -> list[str]:
    names: list[str] = []
    fname = Path(spec.get("file") or "").name
    if fname:
        names.append(fname)
    for alias in spec.get("aliases") or []:
        a = Path(alias or "").name
        if a and a not in names:
            names.append(a)
    return names


def file_ready(filename: str) -> bool:
    name = Path(filename or "").name
    if not name:
        return True
    spec = next((row for row in CATALOG if name in candidates(row)), None)
    folder = spec.get("storage_folder") if spec else None
    path = (LORAS_DIR.parent / folder if folder else LORAS_DIR) / name
    if not path.is_file() or not valid_safetensors(path):
        return False
    expected = int((spec or {}).get("expected_bytes") or 0)
    return not expected or path.stat().st_size == expected


def spec_ready(spec: dict[str, Any]) -> bool:
    names = candidates(spec)
    if not names:
        return True
    return any(file_ready(n) for n in names)


def resolved_file(spec: dict[str, Any]) -> str:
    for name in candidates(spec):
        if file_ready(name):
            return name
    return Path(spec.get("file") or "").name


def _copy_spec(spec: dict[str, Any]) -> dict[str, Any]:
    item = dict(spec)
    item["aliases"] = list(spec.get("aliases") or [])
    item["file"] = resolved_file(spec) or spec.get("file") or ""
    return item


def is_still_lora(spec: Optional[dict[str, Any]]) -> bool:
    graphs = (spec or {}).get("graphs") or []
    return "still" in graphs


def still_catalog_spec() -> Optional[dict[str, Any]]:
    for spec in CATALOG:
        if is_still_lora(spec):
            return _copy_spec(spec)
    return None


def apply_trigger(text: str, spec: Optional[dict[str, Any]] = None) -> str:
    """Prepend a LoRA trigger word when the prompt does not already include it."""
    trig = str((spec or {}).get("trigger") or "").strip()
    if (spec or {}).get("file"):
        from .lora_guidance import guidance
        try:
            trig = guidance(spec["file"])["triggers"]
        except (ValueError, OSError):
            pass
    body = text or ""
    if not trig:
        return body
    if (spec or {}).get("trigger_position") == "start" and not body.lstrip().lower().startswith(trig.lower()):
        return f"{trig}, {body}".strip()
    missing = [word.strip() for word in re.split(r"[,\n]+", trig)
               if word.strip() and word.strip().lower() not in body.lower()]
    return f"{', '.join(missing)}, {body}".strip() if missing else body


def find_spec(lora_id: str = "", file: str = "") -> Optional[dict[str, Any]]:
    lid = (lora_id or "").strip()
    fname = Path(file or "").name
    if lid.startswith("file:"):
        fname = lid[5:].strip() or fname
    for spec in CATALOG:
        if lid and spec["id"] == lid:
            return _copy_spec(spec)
        if fname and fname in candidates(spec):
            return _copy_spec(spec)
    if fname:
        path = LORAS_DIR / fname
        if path.is_file():
            return disk_spec(fname, path.stat().st_size)
    return None


def public_list() -> list[dict[str, Any]]:
    known_files: set[str] = set()
    for spec in CATALOG:
        known_files.update(candidates(spec))
    out = []
    for spec in CATALOG:
        item = {k: spec[k] for k in spec if k not in ("url", "aliases")}
        item["ready"] = spec_ready(spec)
        item["downloadable"] = bool(spec.get("url"))
        item["size_hint"] = spec.get("size_hint") or ""
        item["bytes"] = 0
        on_disk = resolved_file(spec) if spec.get("file") else ""
        if on_disk:
            item["file"] = on_disk
            p = (LORAS_DIR.parent / spec["storage_folder"] if spec.get("storage_folder") else LORAS_DIR) / on_disk
            if p.is_file():
                item["bytes"] = p.stat().st_size
        # Local-only entries (no download URL) stay hidden until the file exists.
        if spec.get("file") and not item["ready"] and not spec.get("url"):
            continue
        out.append(item)
    if LORAS_DIR.is_dir():
        for p in sorted(LORAS_DIR.glob("*.safetensors")):
            if p.name in known_files or p.name.endswith(".part"):
                continue
            if not is_h3_lora_name(p.name):
                continue
            if not file_ready(p.name):
                continue
            out.append(disk_spec(p.name, p.stat().st_size))
    return out


def dest_for(spec: dict[str, Any]) -> Path:
    folder = LORAS_DIR.parent / spec["storage_folder"] if spec.get("storage_folder") else LORAS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    lid = spec.get("id") or ""
    for row in CATALOG:
        if lid and row.get("id") == lid and row.get("file"):
            return folder / row["file"]
    return folder / Path(spec.get("file") or "lora.safetensors").name


def filename_from_url(url: str, fallback: str = "") -> str:
    """Last path segment if it is a .safetensors file (Hugging Face resolve URLs work)."""
    raw = (url or "").strip()
    name = Path(unquote(urlparse(raw).path)).name
    if name.lower().endswith(".safetensors") and is_h3_lora_name(name):
        return name
    fb = Path(fallback or "").name
    if fb.lower().endswith(".safetensors") and is_h3_lora_name(fb):
        return fb
    return ""


def apply_selected_triggers(text: str, lora_id: str = "", file: str = "") -> str:
    """Apply every loaded adapter's trigger, including secondary adapters."""
    names = [name.strip() for name in (file or "").split("|") if name.strip()]
    specs = [find_spec(file=name) for name in names] if names else [find_spec(lora_id=lora_id)]
    specs.sort(key=lambda spec: bool((spec or {}).get("trigger_position") == "start"))
    for spec in specs:
        text = apply_trigger(text, spec)
    return text
