"""Face Swap / Character Swap target-to-reference mapping.

Zero or one binding keeps the existing single-target path. Two or more
bindings assign each source person to its own Picture, in list order.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

MAX_BINDINGS = 9
_LABEL = re.compile(r"^[A-Za-z0-9 ,.'/-]+$")


def clean_label(value: Any) -> str:
    text = " ".join(str(value or "").split())
    if not text or len(text) > 80 or not _LABEL.fullmatch(text):
        return ""
    return text


def parse_bindings(raw: Any, ref_images: Optional[list[str]] = None) -> list[dict[str, str]]:
    """Validate swap_bindings. Empty input means the caller sent no mapping."""
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        raise ValueError("swap_bindings must be a list")
    if len(raw) > MAX_BINDINGS:
        raise ValueError("At most 9 swap bindings")
    refs = [Path(str(name)).name for name in (ref_images or []) if str(name or "").strip()]
    seen_ids: set[str] = set()
    seen_labels: set[str] = set()
    seen_refs: set[str] = set()
    out: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each swap binding must be an object")
        target_id = str(item.get("target_id") or "").strip()
        label = clean_label(item.get("target_label"))
        ref_name = Path(str(item.get("ref_name") or "")).name
        if not target_id or not label or not ref_name:
            raise ValueError("swap binding needs target_id, target_label and ref_name")
        if target_id in seen_ids:
            raise ValueError("swap binding targets must be unique")
        if label.lower() in seen_labels:
            raise ValueError("swap binding labels must be unique")
        if ref_name in seen_refs:
            raise ValueError("each swap binding needs its own reference image")
        if refs and ref_name not in refs:
            raise ValueError("swap binding reference is not in ref_images")
        seen_ids.add(target_id)
        seen_labels.add(label.lower())
        seen_refs.add(ref_name)
        out.append({"target_id": target_id, "target_label": label, "ref_name": ref_name})
    if len(out) >= 2:
        if not refs:
            raise ValueError("two or more swap bindings need matching ref_images")
        if set(refs) != seen_refs or len(refs) != len(out):
            raise ValueError("with two or more swap bindings, each reference image must belong to one target")
    return out


def ordered_ref_images(bindings: list[dict[str, str]], ref_images: list[str]) -> list[str]:
    if len(bindings) < 2:
        return list(ref_images or [])
    return [item["ref_name"] for item in bindings]


def rewrite_ref_names(bindings: list[dict[str, str]], ref_images: list[str]) -> list[dict[str, str]]:
    """Keep binding order after Face Swap crops rename the uploaded stills."""
    if len(bindings) < 2:
        return list(bindings)
    names = [Path(str(name)).name for name in ref_images]
    if len(names) != len(bindings):
        return list(bindings)
    return [
        {**item, "ref_name": names[index]}
        for index, item in enumerate(bindings)
    ]


def mapping_lines(bindings: list[dict[str, str]], *, kind: str) -> str:
    lines = []
    for index, item in enumerate(bindings, start=1):
        label = item["target_label"]
        if kind == "face_swap":
            lines.append(
                f"<Picture {index}> supplies facial identity only for the {label}."
            )
        else:
            lines.append(
                f"Replace the {label} with the character in <Picture {index}>."
            )
    return " ".join(lines)
